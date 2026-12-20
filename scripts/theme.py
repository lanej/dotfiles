#!/usr/bin/env python3
"""Compile shared theme roles into native files; never reload applications."""

import argparse
import json
from itertools import product
from pathlib import Path
import re
import shlex
import sys
import tomllib
import unicodedata
import xml.etree.ElementTree as ET

from theme_palette_variants import contrast, expand_palette_variants
from theme_semantic_matrix import distance, validate_matrix

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "design-system"
HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")


def read(path):
    if path.suffix == ".toml":
        data = tomllib.loads(path.read_text())
        return data["items"] if set(data) == {"items"} else data
    return json.loads(path.read_text())


def render_roles(template, mapping):
    return re.sub(r"\{\{([a-z.]+)\}\}",
                  lambda m: mapping[m[1]], template)


def fuzzy_colors(styles):
    """Translate one picker contract into the supported native color parsers."""
    # Native option names differ, and Skim keeps match backgrounds independent
    # of result backgrounds. An fzf color string is not a Skim 5.x theme.
    mappings = [
        # style, field, fzf, Skim 0.16, embedded Skim 5.9
        ("result", "fg", "fg", "fg", "normal"),
        ("result", "bg", "bg", "bg", "normal_bg"),
        ("preview", "fg", "preview-fg", None, None),
        ("preview", "bg", "preview-bg", None, None),
        ("selection", "fg", "fg+", "current", "current"),
        ("selection", "bg", "bg+", "current_bg", "current_bg"),
        ("match", "fg", "hl", "matched", "matched"),
        ("match", "bg", None, "matched_bg", "matched_bg"),
        ("selection_match", "fg", "hl+", "current_match", "current_match"),
        ("selection_match", "bg", None, "current_match_bg", "current_match_bg"),
        ("query", "fg", "query", "query", "query"),
        ("query", "bg", None, "query_bg", "query_bg"),
        ("pointer", "fg", "pointer", "cursor", "cursor"),
        ("pointer", "bg", None, None, "cursor_bg"),
        ("marker", "fg", "marker", "selected", "selected"),
        ("header", "fg", "header", "header", "header"),
        ("header", "fg", "preview-label", None, None),
        ("prompt", "fg", "prompt", "prompt", "prompt"),
        ("info", "fg", "info", "info", "info"),
        ("border", "fg", "border", "border", "border"),
        ("border", "fg", "preview-border", None, None),
        ("border", "fg", None, None, "separator"),
        ("spinner", "fg", "spinner", "spinner", "spinner"),
    ]
    result = {}
    for index, consumer in enumerate(("fzf", "skim", "skim-5"), start=2):
        colors = ["dark"]
        for entry in mappings:
            style, field, key = styles[entry[0]], entry[1], entry[index]
            if key is None:
                continue
            # fzf supplies its native emphasis; Skim 0.16 has no modifier API.
            weight = ":bold" if consumer == "skim-5" and field == "fg" and style.get("bold") else ""
            colors.append(f"{key}:{style[field]}{weight}")
        result[consumer] = ",".join(colors)
    return result


def jq_colors(adapter, colors, ansi):
    """Encode jq's eight native slots using the themed ANSI palette and xterm colors."""
    slots = ("null", "false", "true", "number", "string", "array", "object", "key")
    if set(adapter) != set(slots):
        raise ValueError("jq adapter: expected eight JQ_COLORS slots")
    # jq 1.7's short SGR buffer rejects ordinary 24-bit RGB sequences.
    # Reuse exact themed ANSI slots; approximate other roles in OKLab using
    # the fixed xterm-256 color cube and grayscale ramp.
    indexed = dict(enumerate(("#%02X%02X%02X" % rgb for rgb in
                              product((0, 95, 135, 175, 215, 255), repeat=3)), 16))
    indexed.update({232 + i: "#%02X%02X%02X" % ((8 + 10 * i,) * 3) for i in range(24)})

    def encode(color):
        if color in ansi:
            index = ansi.index(color)
            return f"0;{30 + index if index < 8 else 90 + index - 8}"
        index = min((i for i in indexed if contrast(indexed[i], colors["surface"]) >= 4.5),
                    key=lambda i: distance(color, indexed[i]))
        return f"0;38;5;{index}"

    return ":".join(encode(colors[adapter[slot]]) for slot in slots)


def resolve(theme, defaults=None):
    palette = expand_palette_variants(theme)
    definitions = {**theme["roles"], **{name: definition for name, definition in (defaults or {}).items() if name not in theme["roles"]}}
    if not palette or any(not isinstance(v, str) or not HEX.fullmatch(v) for v in palette.values()):
        raise ValueError("palette values must be #RRGGBB colors")
    resolved, visiting, visiting_ansi = {}, set(), set()

    def value(spec):
        if isinstance(spec, str):
            if spec.startswith("$"):
                return palette[spec[1:]].upper()
            if spec.startswith("@"):
                return role(spec[1:])
            if spec == "default":
                return spec
        if isinstance(spec, dict) and set(spec) == {"mix", "amount"}:
            if not isinstance(spec["mix"], list) or len(spec["mix"]) != 2:
                raise ValueError("mix requires two color references")
            amount = spec["amount"]
            if type(amount) not in (int, float) or not 0 <= amount <= 1:
                raise ValueError("mix amount must be between zero and one")
            colors = [value(s) for s in spec["mix"]]
            if "default" in colors:
                raise ValueError("cannot blend an inherited background")
            return "#" + "".join(f"{round(int(colors[0][i:i+2], 16) * (1-amount) + int(colors[1][i:i+2], 16) * amount):02X}" for i in (1, 3, 5))
        if isinstance(spec, dict) and set(spec) == {"ansi"}:
            index = spec["ansi"]
            if type(index) is not int or not 0 <= index < 16 or not isinstance(theme.get("ansi"), list) or len(theme["ansi"]) != 16:
                raise ValueError("ANSI color reference requires a slot from zero to fifteen and a sixteen-color palette")
            if index in visiting_ansi:
                raise ValueError(f"cyclic ANSI slot: {index}")
            visiting_ansi.add(index)
            try:
                return value(theme["ansi"][index])
            finally:
                visiting_ansi.remove(index)
        raise ValueError(f"invalid color definition: {spec!r}")

    def role(name):
        if name in visiting:
            raise ValueError(f"cyclic role: {name}")
        if name not in resolved:
            visiting.add(name)
            resolved[name] = value(definitions[name])
            visiting.remove(name)
        return resolved[name]

    for name in definitions:
        role(name)
    return resolved, value


class Presentation:
    def __init__(self, definitions, overrides, symbols="unicode"):
        if symbols not in ("unicode", "ascii"):
            raise ValueError("symbols must be unicode or ascii")
        self.symbols = symbols
        unknown = set(overrides) - set(definitions)
        if unknown:
            raise ValueError("unknown presentation overrides: " + ", ".join(sorted(unknown)))
        self.definitions, self.overrides = definitions, overrides
        self.values, self.visiting, self.consumers = {}, set(), {}
        for name in definitions:
            if name.startswith("symbol."):
                fallback = definitions[name].get("ascii")
                if not isinstance(fallback, str) or len(fallback) > 1 or any(not 32 <= ord(c) <= 126 for c in fallback):
                    raise ValueError(f"{name}: ASCII fallback must be zero or one printable cell")
            self.get(name)

    def get(self, name, consumer=None, expected=None, unit=None):
        definition = self.definitions[name]
        kind = definition["type"]
        if expected is not None and kind != expected:
            raise ValueError(f"{name}: expected {expected}, got {kind}")
        if unit is not None and definition.get("unit") != unit:
            raise ValueError(f"{name}: expected unit {unit}")
        if consumer:
            self.consumers.setdefault(name, set()).add(consumer)
            reference = self.overrides.get(name, definition["value"])
            if isinstance(reference, dict) and set(reference) == {"token"}:
                self.get(reference["token"], consumer, kind, definition.get("unit"))
        if name in self.visiting:
            raise ValueError(f"cyclic presentation token: {name}")
        if name not in self.values:
            self.visiting.add(name)
            result = self.overrides.get(name, definition["value"])
            if isinstance(result, dict) and set(result) == {"token"}:
                result = self.get(result["token"], consumer, kind, definition.get("unit"))
            if kind == "boolean":
                valid = type(result) is bool and "unit" not in definition
            elif kind == "string":
                valid = isinstance(result, str) and not any(unicodedata.category(c) in ("Cc", "Cs") for c in result) and "unit" not in definition
            elif kind == "dimension":
                valid = type(result) is int and result >= 0 and definition.get("unit") in ("cell", "row")
            else:
                valid = False
            if not valid:
                raise ValueError(f"invalid {kind} token {name}: {result!r}")
            if self.symbols == "ascii" and name.startswith("symbol."):
                result = definition["ascii"]
            self.values[name] = result
            self.visiting.remove(name)
        return self.values[name]

    def reference(self, reference, consumer):
        if set(reference) == {"token"}:
            return self.get(reference["token"], consumer)
        if set(reference) == {"token", "as"} and reference["as"] == "spaces":
            return " " * self.get(reference["token"], consumer, "dimension", "cell")
        raise ValueError(f"invalid token reference: {reference!r}")

    def catalog(self):
        return {name: {**definition, "resolved": self.values[name], "override": self.overrides.get(name), "consumers": sorted(self.consumers.get(name, set()))} for name, definition in self.definitions.items()}


def expand(data, value, tokens=None, consumer=None):
    if isinstance(data, dict):
        if "token" in data:
            return tokens.reference(data, consumer)
        return {k: expand(v, value, tokens, consumer) for k, v in data.items()}
    if isinstance(data, list):
        return [expand(v, value, tokens, consumer) for v in data]
    if isinstance(data, str) and data.startswith(("@", "$")):
        return value(data)
    return data


def lua(value):
    if isinstance(value, dict):
        return "{\n" + "".join(f"[{json.dumps(k)}] = {lua(v)},\n" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ", ".join(lua(v) for v in value) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False)


def validate_style(style, symbolic=False):
    if not isinstance(style, dict):
        raise ValueError("style must be an object")
    for key, val in style.items():
        if key in ("fg", "bg", "sp") or (symbolic and key == "dim_fg"):
            if not isinstance(val, str) or (val != "default" and not HEX.fullmatch(val)):
                raise ValueError(f"invalid {key} color: {val!r}")
        elif key in ("bold", "italic", "underline", "undercurl", "strikethrough", "reverse"):
            if type(val) is not bool:
                raise ValueError(f"invalid {key} attribute: {val!r}")
        elif symbolic and key == "symbol":
            if not isinstance(val, str) or any(unicodedata.category(c) in ("Cc", "Cs") for c in val):
                raise ValueError("component symbol must be a string")
        elif symbolic and key == "dim":
            if type(val) is not bool:
                raise ValueError("component dim attribute must be boolean")
        elif key != "link":
            raise ValueError(f"unsupported style attribute: {key}")


def compile_semantic_states(groups, colors, symbols):
    """Resolve the shared state vocabulary to consumable, theme-local tokens."""
    if symbols not in ("unicode", "ascii") or not isinstance(groups, list):
        raise ValueError("invalid semantic state catalog")
    result = {}
    family_ids = set()
    for family in groups:
        family_id = family["id"]
        if not isinstance(family_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", family_id):
            raise ValueError(f"invalid semantic family: {family_id!r}")
        if family_id in family_ids:
            raise ValueError(f"duplicate semantic family: {family_id}")
        family_ids.add(family_id)
        for state in family["states"]:
            state_id = state["id"]
            if not isinstance(state_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", state_id):
                raise ValueError(f"invalid semantic state: {state_id!r}")
            token = f"{family_id}.{state_id}"
            if token in result:
                raise ValueError(f"duplicate semantic state: {token}")
            for field in ("label", "description", "example"):
                value = state[field]
                if not isinstance(value, str) or not value.strip() or any(
                        unicodedata.category(char).startswith("C") for char in value):
                    raise ValueError(f"{token}: invalid {field}")
            glyph, ascii_glyph = state["glyph"], state["ascii"]
            octicon = state.get("octicon")
            if "octicon" in state and (not isinstance(octicon, str) or len(octicon) != 1
                                      or not 0xF400 <= ord(octicon) <= 0xF5FF):
                raise ValueError(f"{token}: expected a Nerd Fonts Octicon codepoint")
            if (not isinstance(glyph, str) or len(glyph) != 1
                    or unicodedata.category(glyph)[0] in ("C", "M", "Z")
                    or unicodedata.east_asian_width(glyph) in ("W", "F")):
                raise ValueError(f"{token}: expected a printable narrow glyph")
            if not isinstance(ascii_glyph, str) or len(ascii_glyph) != 1 or not 33 <= ord(ascii_glyph) <= 126:
                raise ValueError(f"{token}: expected a printable ASCII glyph")
            bold = state.get("bold", False)
            if type(bold) is not bool:
                raise ValueError(f"{token}: invalid bold emphasis")
            role = state["role"]
            if not isinstance(role, str) or "fallback_role" in state:
                raise ValueError(f"{token}: invalid color role; defaults belong to the shared schema")
            fg = colors[role]
            if not HEX.fullmatch(fg):
                raise ValueError(f"{token}: state foreground must be a solid color")
            result[token] = {
                "label": state["label"],
                "symbol": ascii_glyph if symbols == "ascii" else glyph,
                "glyph": glyph,
                "ascii": ascii_glyph,
                **({"octicon": octicon} if octicon is not None else {}),
                "fg": fg,
                "bold": bold,
                "color_role": "@" + role,
                "description": state["description"],
            }
    return result


def textmate_theme(name, colors, scopes, *, gutter, diff_backgrounds):
    syntax = ET.Element("plist", version="1.0")
    dictionary = ET.SubElement(syntax, "dict")

    def entry(parent, key, val):
        ET.SubElement(parent, "key").text = key
        ET.SubElement(parent, "string").text = val

    entry(dictionary, "name", name)
    ET.SubElement(dictionary, "key").text = "settings"
    settings = ET.SubElement(dictionary, "array")
    for scope, definition in {"": "text", **scopes}.items():
        # A scope may bind typography alongside its semantic foreground.
        if isinstance(definition, str):
            role, font_style = definition, None
        else:
            if not isinstance(definition, dict) or not set(definition) <= {"role", "font_style"} or "role" not in definition:
                raise ValueError(f"invalid TextMate style: {scope}")
            role, font_style = definition["role"], definition.get("font_style")
            if font_style is not None and font_style not in ("", "bold", "italic", "underline", "bold italic"):
                raise ValueError(f"invalid TextMate font style: {scope}")
        item = ET.SubElement(settings, "dict")
        if scope:
            entry(item, "scope", scope)
        ET.SubElement(item, "key").text = "settings"
        attributes = ET.SubElement(item, "dict")
        entry(attributes, "foreground", colors[role])
        if font_style is not None:
            entry(attributes, "fontStyle", font_style)
        if not scope:
            entry(attributes, "background", colors["surface"])
            entry(attributes, "selection", colors["selection.bg"])
            if gutter:
                # syntect exposes these TextMate settings to bat's native gutter.
                entry(attributes, "gutter", colors["surface"])
                entry(attributes, "gutterForeground", colors["gutter.text"])
        if scope in diff_backgrounds:
            entry(attributes, "background", colors[diff_backgrounds[scope]])
    ET.indent(syntax)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(syntax, encoding="unicode")


def compile_theme(source, theme_name, symbols="unicode"):
    if not re.fullmatch(r"[a-z][a-z0-9-]*", theme_name):
        raise ValueError("invalid theme name")
    theme = read(source / "themes" / f"{theme_name}.toml")
    if theme["name"] != theme_name:
        raise ValueError("theme name disagrees with filename")
    shared = read(source / "tokens.toml")
    tokens = Presentation(shared["presentation"], theme.get("presentation", {}), symbols)
    required = set(shared["required_roles"])
    allowed = required | set(shared["roles"])
    missing = required - set(theme["roles"])
    unknown = set(theme["roles"]) - allowed
    if missing or unknown:
        raise ValueError(f"theme role schema mismatch: missing={sorted(missing)}, unknown={sorted(unknown)}")
    colors, value = resolve(theme, shared["roles"])
    # The matrix is a compile-time semantic contract, not an adapter-created
    # palette: all role distinctions and precedence claims are checked here.
    validate_matrix(read(source / "semantic-matrix.toml"), colors,
                    expand_palette_variants(theme), theme_name)
    components = expand(read(source / "components.toml"), value, tokens, "components")
    for style in components.values():
        validate_style(style, symbolic=True)
        if style.get("dim"):
            if "dim_fg" not in style:
                raise ValueError("dim components require an explicit dim_fg color role")
            style["fg"] = style["dim_fg"]
    ansi = [value(v) for v in theme["ansi"]]
    if len(ansi) != 16 or "default" in ansi:
        raise ValueError("ANSI palette requires sixteen literal colors")
    states = expand(read(source / "adapters/tmux-states.toml"), value)
    for style in states.values():
        validate_style(style)
    outputs = {}

    def output(name, content):
        outputs[name] = content.rstrip() + "\n"

    c = colors
    semantic_states = compile_semantic_states(read(source / "semantic-states.toml"), c, symbols)
    state_symbols = {
        name: state.get("octicon", state["symbol"]) if theme_name == "sage" and symbols == "unicode"
        else state["symbol"] for name, state in semantic_states.items()
    }
    ui_symbols = {name.removeprefix("symbol."): symbol for name, symbol in tokens.values.items()
                  if name.startswith("symbol.")}
    ui = {"roles": c, "ansi": ansi, "symbols": ui_symbols, "states": state_symbols,
          "ascii_symbols": {name: tokens.definitions["symbol." + name]["ascii"] for name in ui_symbols},
          "ascii_states": {name: state["ascii"] for name, state in semantic_states.items()}}
    output("terminal-ui.json", json.dumps(ui, indent=2, ensure_ascii=False))
    output("terminal-ui.lua", "-- Generated by scripts/theme.py.\n-- stylua: ignore\nreturn " + lua(ui))
    shell_symbols = {name: ui_symbols[token] for name, token in read(source / "adapters/shell-symbols.toml").items()}
    output("shell-symbols.sh", "# Generated by scripts/theme.py.\n" +
           "\n".join(f"{name}={shlex.quote(symbol)}" for name, symbol in shell_symbols.items()))
    zsh_prompt = expand(read(source / "adapters/zsh-prompt.toml"), value, tokens, "zsh")
    output("zsh-prompt.sh", "# Generated by scripts/theme.py.\n" +
           "\n".join(f"{name}={shlex.quote(setting)}" for name, setting in zsh_prompt.items()))
    polybar = (source / "adapters/polybar-modules.ini.in").read_text()
    polybar = re.sub(r"\{\{(symbol\.[a-z_.]+)\}\}",
                     lambda match: tokens.get(match[1], "polybar", "string"), polybar)
    polybar = re.sub(r"\{\{state\.([a-z_.]+)\}\}",
                     lambda match: state_symbols[match[1]], polybar)
    if "{{" in polybar:
        raise ValueError("unresolved Polybar template placeholder")
    output("polybar-modules.ini", polybar)
    atuin = read(source / "adapters/atuin.toml")
    output("atuin.toml", '# Generated by scripts/theme.py.\n[theme]\nname = "dotfiles"\nparent = "default"\n\n[colors]\n' +
           "\n".join(f'{meaning} = "{c[role]}"' for meaning, role in atuin.items()))
    btop = expand(read(source / "adapters/btop.toml"), value)
    output("btop.theme", "# Generated by scripts/theme.py.\n" +
           "\n".join(f'theme[{name}]="{color}"' for name, color in btop.items()))
    xresources = expand(read(source / "adapters/xresources.toml"), value)
    output("Xresources", "! Generated by scripts/theme.py.\n" +
           "\n".join(f"{name}: {setting}" for name, setting in xresources.items()) + "\n" +
           "\n".join(f"*.color{index}: {color}" for index, color in enumerate(ansi)))
    bspwm = expand(read(source / "adapters/bspwm.toml"), value)
    output("bspwm-colors.sh", "# Generated by scripts/theme.py.\n" +
           "\n".join(f"{name}={shlex.quote(color)}" for name, color in bspwm.items()))
    output("eza.yml", "# Generated by scripts/theme.py.\n" +
           json.dumps(expand(read(source / "adapters/eza.toml"), value, tokens, "eza"), indent=2, ensure_ascii=False))
    pi = expand(read(source / "adapters/pi.toml"), value)
    pi["colors"] = {name: "" if color == "default" else color for name, color in pi["colors"].items()}
    pi["export"] = {name: "" if color == "default" else color for name, color in pi["export"].items()}
    output("pi.json", json.dumps(pi, indent=2))
    studio_statusline = expand(read(source / "adapters/studio-statusline.toml"), value, tokens, "studio")
    output("studio-statusline.json", json.dumps(studio_statusline, indent=2, ensure_ascii=False))
    output("colors.json", json.dumps({"theme": theme_name, "symbols": symbols, "palette": expand_palette_variants(theme),
                                      "roles": c, "components": components, "ansi": ansi}, indent=2))
    lumis = read(source / "adapters/lumis.toml")
    output("lumis.json", json.dumps({
        "$schema": "https://lumis.sh/schemas/themes/v1.0.0.json",
        "name": theme_name,
        "appearance": "dark",
        "revision": "1",
        "highlights": {
            "normal": {"fg": c["text"], "bg": c["surface"]},
            **{scope: {"fg": c[style]} if isinstance(style, str) else expand(style, value)
               for scope, style in lumis.items()},
        },
    }, indent=2))
    output("theme.py", '# Generated by scripts/theme.py.\nCOLORS = ' + repr(c) + '\nCOMPONENTS = ' + repr(components) +
           '\nSTATE_STYLES = ' + repr(states) + '\nTOKENS = ' + repr(tokens.values) +
           '\nSTATE_SYMBOLS = ' + repr(state_symbols))
    fuzzy = expand(read(source / "adapters/fuzzy.toml"), value)
    for name, style in fuzzy.items():
        if "component" in style:
            style = fuzzy[name] = {**components[style["component"]],
                                   **{key: val for key, val in style.items() if key != "component"}}
        validate_style(style)
    picker_colors = fuzzy_colors(fuzzy)
    output("fzf.txt", "--color=" + picker_colors["fzf"])
    output("skim.txt", "--color=" + picker_colors["skim"])
    output("skim-5.txt", picker_colors["skim-5"])
    shell = ['# Generated by scripts/theme.py; source after application defaults.']
    for consumer, variable, options in (("fzf", "DOTFILES_FZF_COLOR", "FZF_DEFAULT_OPTS"),
                                       ("skim", "DOTFILES_SKIM_COLOR", "SKIM_DEFAULT_OPTIONS")):
        shell += [f"export {variable}={shlex.quote(picker_colors[consumer])}",
                  f'case " ${{{options}-}}" in',
                  f'    *" --color=${variable}") ;;',
                  f'    *) export {options}="${{{options}:+${options} }}--color=${variable}" ;;',
                  'esac']
    shell.append(f"export JQ_COLORS={shlex.quote(jq_colors(read(source / 'adapters/jq.toml'), c, ansi))}")
    output("shell.sh", "\n".join(shell))
    kitty = {"foreground": "text", "background": "surface", "selection_foreground": "selection.solid.fg", "selection_background": "selection.solid.bg", "cursor": "accent", "cursor_text_color": "surface", "active_tab_foreground": "tab.active.fg", "active_tab_background": "tab.active.bg", "inactive_tab_foreground": "tab.inactive.fg", "inactive_tab_background": "tab.inactive.bg", "active_border_color": "focus", "inactive_border_color": "border", "url_color": "link"}
    output("kitty.conf", "# Generated by scripts/theme.py.\n" + "\n".join(f"{k} {value('@' + v)}" for k, v in kitty.items()) + "\n" + "\n".join(f"color{i} {v}" for i, v in enumerate(ansi)))

    macos_window_colors = expand(read(source / "adapters/macos-window-colors.toml"), value)
    macos_lines = ["# Generated by scripts/theme.py."]
    for name, color in macos_window_colors.items():
        if not HEX.fullmatch(color):
            raise ValueError(f"macOS window color {name}: expected a literal RGB color")
        macos_lines.append(f"{name}=0xff{color[1:].lower()}")
    output("macos-window-colors.sh", "\n".join(macos_lines))

    highlights = read(source / "adapters/neovim.toml")
    for name, style in highlights.items():
        if "component" in style:
            expand(read(source / "components.toml")[style["component"]], value, tokens, "neovim")
            style = {**{k: v for k, v in components[style["component"]].items() if k != "symbol"}, **{k: v for k, v in style.items() if k != "component"}}
        if "link" in style and style["link"] not in highlights:
            raise ValueError(f"unresolved highlight link: {name}")
        highlights[name] = {key: val if key == "link" else expand(val, value, tokens, "neovim") for key, val in style.items()}
        validate_style(highlights[name])
        for key in ("fg", "bg", "sp"):
            if key in highlights[name] and highlights[name][key] == "default":
                highlights[name][key] = "NONE"
    for name in highlights:
        visited, current = set(), name
        while "link" in highlights[current]:
            if current in visited:
                raise ValueError(f"cyclic highlight link: {name}")
            visited.add(current)
            current = highlights[current]["link"]
    for name in tokens.definitions:
        if name.startswith("symbol.git.") and not name.startswith("symbol.git.file."):
            tokens.get(name, "neovim", "string")
    separators = {kind: {side: tokens.get(f"symbol.separator.{kind}.{side}", "neovim", "string") for side in ("left", "right")} for kind in ("section", "component")}
    output("neovim.lua", "-- Generated by scripts/theme.py.\n-- stylua: ignore\nreturn " +
           lua({"highlights": highlights, "ansi": ansi, "roles": c, "tokens": tokens.values,
                "states": state_symbols, "components": components, "separators": separators}))

    def rgb(role):
        color = value("@" + role if isinstance(role, str) else role)
        return " ".join(str(int(color[i:i+2], 16)) for i in (1, 3, 5))

    styles = read(source / "adapters/zellij.toml")
    kdl = ["// Generated by scripts/theme.py.", "themes {", "    dotfiles {"]
    for name, fields in styles.items():
        kdl += [f"        {name} {{"] + [f"            {field} {rgb(role)}" for field, role in fields.items()] + ["        }"]
    kdl += ["    }", "}"]
    output("zellij.kdl", "\n".join(kdl))
    compact_tabs = tokens.get("tmux.tabs.compact", "tmux", "boolean")
    template = (source / "adapters/tmux.conf.in").read_text()
    tab_template = "tmux-tabs-compact.conf.in" if compact_tabs else "tmux-tabs.conf.in"
    template += (source / "adapters" / tab_template).read_text()
    mappings = dict(c)
    for name in tokens.definitions:
        if "{{" + name + "}}" in template:
            if name == "space.inline":
                mappings[name] = " " * tokens.get(name, "tmux", "dimension", "cell")
            else:
                symbol = tokens.get(name, "tmux", "string")
                if any(c in symbol for c in '#[]{}",%\\'):
                    raise ValueError(f"{name}: tmux separator contains native format syntax")
                mappings[name] = symbol
    for field, fallback in {"bg": c["surface.raised"], "fg": c["text"]}.items():
        selected = fallback.replace("#", "##")
        for name, style in reversed(list(states.items())):
            selected = "#{?#{==:#{@claude-state}," + name + "}," + style[field].replace("#", "##") + "," + selected + "}"
        mappings["agent." + field] = selected
    # Resolve broker-owned state at display time, including older brokers
    # that still write their bundled glyph into the tmux window option.
    agent_glyph = "#{@claude-glyph}"
    for name, state in (("approval", "access.approval"), ("question", "execution.input"),
                        ("tool", "execution.running"), ("failed", "execution.failed")):
        agent_glyph = "#{?#{==:#{@claude-state}," + name + "}," + state_symbols[state] + "," + agent_glyph + "}"
    mappings["agent.glyph"] = agent_glyph
    if compact_tabs:
        selected = c["text.muted"].replace("#", "##")
        for name, style in reversed(list(states.items())):
            marker = style["fg"] if name in ("idle", "dormant") else style["bg"]
            selected = "#{?#{==:#{@claude-state}," + name + "}," + marker.replace("#", "##") + "," + selected + "}"
        mappings["agent.marker"] = selected
    rendered = render_roles(template, mappings)
    if "{{" in rendered:
        raise ValueError("unresolved tmux template placeholder")
    output("tmux.conf", rendered)
    glow = expand(read(source / "adapters/glow.toml"), value, tokens, "glow")
    if type(glow["heading"]["bold"]) is not bool or type(glow["h1"]["bold"]) is not bool:
        raise ValueError("Glow heading emphasis must be boolean")
    output("glow.json", json.dumps(glow, indent=2, ensure_ascii=False))
    starship = (source / "adapters/starship.toml.in").read_text()
    git_states = {}
    declarations = read(source / "components.toml")
    for name, style in components.items():
        if name.startswith("git."):
            if not isinstance(declarations[name]["fg"], str) or not declarations[name]["fg"].startswith("@"):
                raise ValueError(f"{name}: foreground must reference a semantic color role")
            foreground = "dim_fg" if style.get("dim") else "fg"
            if not isinstance(declarations[name].get(foreground), str) or not declarations[name][foreground].startswith("@"):
                raise ValueError(f"{name}: {foreground} must reference a semantic color role")
            git_states[name] = {"bold": False, "dim": False, **style, "color_role": declarations[name][foreground], "consumer": "starship" if name.startswith("git.file.") else "neovim"}
        if name.startswith("git.file."):
            if set(style) != {"symbol", "fg", "dim_fg", "bold", "dim"} or not HEX.fullmatch(style["fg"]) or not HEX.fullmatch(style["dim_fg"]):
                raise ValueError(f"{name}: Git file component requires symbol, normal/dim foregrounds, bold and dim")
            expand(declarations[name], value, tokens, "starship")

    def starship_placeholder(match):
        name = match[1]
        if name.startswith("color."):
            return c[name.removeprefix("color.")]
        if name.startswith("git.file."):
            component = name.removesuffix(".style").removesuffix(".diverged").removesuffix(".symbol")
            style = git_states[component]
            native_style = " ".join([style["fg"], *(["bold"] if style["bold"] else [])])
            if name.endswith(".style"):
                return native_style
            count = component.rsplit(".", 1)[1] + "_count" if name.endswith(".diverged") else "count"
            symbol = style["symbol"]
        else:
            symbol = tokens.get(name, "starship", "string")
        escaped = re.sub(r"([\\$\[\]()])", r"\\\1", symbol)
        if name.startswith("git.file.") and not name.endswith(".symbol"):
            escaped = "[${" + count + "}" + escaped + "](" + native_style + ") "
        return json.dumps(escaped, ensure_ascii=False)[1:-1]

    starship = re.sub(r"\{\{([a-z.]+)\}\}", starship_placeholder, starship)
    if "{{" in starship:
        raise ValueError("unresolved Starship template placeholder")
    tomllib.loads(starship)
    output("starship.toml", starship)
    markers = tokens.get("diff.markers", "delta", "boolean")
    marker_option = "\n    keep-plus-minus-markers = true" if markers else ""
    explicit_gutter = tokens.get("gutter.explicit", "delta", "boolean")
    if explicit_gutter:
        marker_option += (
            f'\n    line-numbers-left-style = "{c["gutter.border"]}"'
            f'\n    line-numbers-right-style = "{c["gutter.border"]}"'
            f'\n    line-numbers-zero-style = "{c["gutter.text"]}"'
            f'\n    line-numbers-minus-style = "{c["status.error"]}"'
            f'\n    line-numbers-plus-style = "{c["status.success"]}"'
        )
    gutter_override = ""
    if explicit_gutter:
        # Direct delta settings take precedence over built-in line-numbers
        # feature defaults; keep the named feature usable independently.
        gutter_override = "\n[delta]" + marker_option.replace("\n    keep-plus-minus-markers = true", "")
    output("delta.gitconfig", f'''# Generated by scripts/theme.py.
[delta "dotfiles"]
    syntax-theme = Dotfiles{marker_option}
    file-style = bold "{c['heading']}"
    file-decoration-style = "{c['border']}" ul
    hunk-header-file-style = "{c['heading']}"
    hunk-header-line-number-style = "{c['gutter.text']}"
    hunk-header-decoration-style = "{c['border']}" box
    plus-style = syntax "{c['diff.add.bg']}"
    plus-non-emph-style = syntax "{c['diff.add.bg']}"
    plus-emph-style = bold syntax "{c['diff.add.emph.bg']}"
    plus-empty-line-marker-style = normal "{c['diff.add.bg']}"
    minus-style = syntax "{c['diff.delete.bg']}"
    minus-non-emph-style = syntax "{c['diff.delete.bg']}"
    minus-emph-style = bold syntax "{c['diff.delete.emph.bg']}"
    whitespace-error-style = "{c['status.error']}" reverse{gutter_override}''')
    scopes = read(source / "adapters/syntax.toml")
    output("Dotfiles.tmTheme", textmate_theme(
        "Dotfiles", c, scopes, gutter=tokens.get("gutter.explicit", "bat", "boolean"), diff_backgrounds={},
    ))

    # Named Sage exports stay stable even when the terminal uses another preset.
    if theme_name == "sage":
        sage, sage_value, sage_tokens = colors, value, tokens
    else:
        sage_preset = read(source / "themes/sage.toml")
        sage, sage_value = resolve(sage_preset, shared["roles"])
        sage_tokens = Presentation(shared["presentation"], sage_preset.get("presentation", {}), symbols)
    output("sage-midnight.tmTheme", textmate_theme(
        "Sage Midnight", sage, scopes, gutter=sage_tokens.get("gutter.explicit", "codex-cli", "boolean"),
        diff_backgrounds={"markup.inserted": "diff.add.bg", "markup.deleted": "diff.delete.bg"},
    ))
    claude_colors = read(source / "adapters/claude-code.toml")
    output("sage-midnight.json", json.dumps({
        "name": "Sage Midnight", "base": "dark",
        "overrides": {token: sage_value(role) for token, role in claude_colors.items()},
    }, indent=2))
    output("sage-midnight.mermaid.json", json.dumps(
        expand(read(source / "adapters/mermaid.toml"), sage_value, sage_tokens, "mermaid"), indent=2,
    ))
    chrome_colors = expand(read(source / "adapters/chrome.toml"), sage_value)
    output("chrome-sage-midnight/manifest.json", json.dumps({
        "manifest_version": 3,
        "name": "Sage Midnight",
        "version": "1.0.0",
        "description": "Sage Midnight colors for Chrome, generated by the dotfiles theme compiler.",
        "theme": {
            "colors": {name: list(bytes.fromhex(color[1:])) for name, color in chrome_colors.items()},
        },
    }, indent=2))
    bottom = (source / "adapters/bottom.toml.in").read_text()
    rendered = render_roles(bottom, c)
    if "{{" in rendered:
        raise ValueError("unresolved bottom template placeholder")
    output("bottom.toml", rendered)
    lualine = {}
    mode_fill = tokens.get("statusline.mode.fill", "neovim", "boolean")
    for mode, role in {"normal": "accent", "insert": "status.success", "visual": "focus", "replace": "status.error", "command": "status.warning", "inactive": "text.muted"}.items():
        mode_fg, mode_bg = (c["text.inverse"], c[role]) if mode_fill else (c[role], c["statusline.active.bg"])
        lualine[mode] = {"a": {"fg": mode_fg, "bg": mode_bg, "gui": "bold"}, "b": {"fg": c["text"], "bg": c["surface.selected"]}, "c": {"fg": c["text"], "bg": c["surface"]}}
    output("lualine.lua", "-- Generated by scripts/theme.py.\n-- stylua: ignore\nreturn " + lua(lualine))
    file_symbols = {name: tokens.get(f"symbol.file.{name}", "zellij", "string") for name in ("regular", "directory")}
    file_symbols["branch"] = tokens.get("symbol.git.file.branch", "zellij", "string")
    output("zellij-symbols.rs", "// Generated by scripts/theme.py.\n" + "\n".join(f"pub const {name.upper()}: &str = {json.dumps(symbol, ensure_ascii=False)};" for name, symbol in file_symbols.items()))
    zellij_states = {
        "attention": state_symbols["execution.blocked"],
        "question": state_symbols["execution.input"],
        "approval": state_symbols["access.approval"],
        "failed": state_symbols["execution.failed"],
        "succeeded": state_symbols["execution.succeeded"],
        "running": state_symbols["execution.running"],
        "new_output": ui_symbols["agent.new_output"],
        "info": state_symbols["severity.info"],
        "warning": ui_symbols["diagnostic.warning"],
        "error": ui_symbols["diagnostic.error"],
        "lock": ui_symbols["sandbox.enabled"],
        "fullscreen": ui_symbols["ui.fullscreen"],
    }
    native_tab_patch = (source / "adapters/zellij-fullscreen.patch.in").read_text()
    fullscreen_mark = json.dumps(zellij_states["fullscreen"] + " ", ensure_ascii=False)
    pane_patch = (source / "adapters/zellij-pane-glyph.patch").read_text()
    output("zellij-fullscreen.patch", native_tab_patch.replace("{{fullscreen_mark}}", fullscreen_mark) + pane_patch)
    zellij_modules = {
        **{name: ui_symbols[f"system.{name}"] for name in ("cpu", "ram", "network", "disk", "gpu")},
        "ssh": ui_symbols["terminal.ssh"],
        "prompt": ui_symbols["ui.selection"] + " ",
        "unknown_counts": " ".join(state_symbols[f"execution.{state}"] + "?"
                                   for state in ("blocked", "running", "succeeded")),
        **{f"battery_{name}": ui_symbols[f"battery.{name}"]
           for name in ("full", "high", "half", "low", "empty", "charging")},
    }
    notice_colors = {
        "info": "status.info", "success": "status.success", "warning": "status.warning", "error": "status.error",
    }
    notice_rgb = {
        f"{name}_rgb": ";".join(str(int(c[role][offset:offset + 2], 16)) for offset in (1, 3, 5))
        for name, role in notice_colors.items()
    }
    output("zellij-states.rs", "// Generated by scripts/theme.py.\n" +
           "\n".join(f"pub const {name.upper()}: &str = {json.dumps(symbol, ensure_ascii=False)};"
                     for name, symbol in (zellij_states | zellij_modules | notice_rgb | {f"{name}_mark": symbol + " "
                         for name, symbol in zellij_states.items()}).items()))
    output("tokens.json", json.dumps({"theme": theme_name, "symbols": symbols, "presentation": tokens.catalog(), "git_states": git_states, "semantic_states": semantic_states}, indent=2, ensure_ascii=False))
    validate_catalog(source)
    return outputs


def validate_catalog(source):
    catalog = read(source / "catalog.toml")
    levels = ["foundation", "atom", "molecule", "organism", "template", "interface"]
    by_id = {item["id"]: item for item in catalog}
    if len(by_id) != len(catalog):
        raise ValueError("duplicate catalog id")
    visiting, complete = set(), set()

    def visit(key):
        if key in visiting:
            raise ValueError(f"cyclic composition: {key}")
        if key in complete:
            return
        item = by_id[key]
        visiting.add(key)
        for child in item.get("composes", []):
            if levels.index(by_id[child]["level"]) >= levels.index(item["level"]):
                raise ValueError(f"invalid atomic dependency: {key} -> {child}")
            visit(child)
        for path in item.get("sources", []):
            if not (ROOT / path).is_file() and not (ROOT / path).is_symlink():
                raise ValueError(f"missing catalog source: {path}")
        visiting.remove(key)
        complete.add(key)

    for key in by_id:
        visit(key)
    for integration in read(source / "integrations.toml"):
        for path in integration["sources"]:
            if not (ROOT / path).is_file() and not (ROOT / path).is_symlink():
                raise ValueError(f"missing integration source: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", help="Override the preset selected by source/config.toml")
    parser.add_argument("--symbols", choices=("unicode", "ascii"), help="Override the glyph representation selected by source/config.toml")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output-dir", type=Path, default=SOURCE / "generated")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        config = read(args.source / "config.toml")
        outputs = compile_theme(args.source, args.theme or config["theme"], args.symbols or config.get("symbols", "unicode"))
        stale = []
        for name, content in outputs.items():
            path = args.output_dir / name
            if args.check:
                if not path.exists() or path.read_text() != content:
                    stale.append(name)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
        if stale:
            raise ValueError("stale generated theme files: " + ", ".join(stale))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"theme: {error}\n")


if __name__ == "__main__":
    main()
