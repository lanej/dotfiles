"""Pure native theme renderers. No home-directory writes or app setup."""

import json
from itertools import product
import xml.etree.ElementTree as ET

from sage_core import Presentation, expand, read, resolve, validate_style
from theme_palette_variants import contrast
from theme_semantic_matrix import distance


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


def lua(value):
    if isinstance(value, dict):
        return "{\n" + "".join(f"[{json.dumps(k)}] = {lua(v)},\n" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ", ".join(lua(v) for v in value) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False)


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


def render_native(source, system, *, profile="sage-midnight"):
    """Render native assets, retaining an explicit legacy identifier profile."""
    if profile not in ("sage-midnight", "dotfiles"):
        raise ValueError("unknown native profile")
    theme_name, symbols = system.colors["theme"], system.colors["symbols"]
    value, tokens = system.value, system.presentation
    c, components, ansi = (system.colors[k] for k in ("roles", "components", "ansi"))
    semantic_states = system.states
    state_symbols = {
        name: state.get("octicon", state["symbol"]) if theme_name == "sage" and symbols == "unicode"
        else state["symbol"] for name, state in semantic_states.items()
    }
    ui_symbols = {name.removeprefix("symbol."): symbol for name, symbol in tokens.values.items()
                  if name.startswith("symbol.")}
    outputs = {}

    def output(name, content):
        if profile == "sage-midnight":
            content = content.replace("Generated by scripts/theme.py.", "Generated by Sage Midnight.")
        outputs[name] = content.rstrip() + "\n"

    native_name = "Dotfiles" if profile == "dotfiles" else "Sage Midnight (bat)"
    bat_file = "Dotfiles.tmTheme" if profile == "dotfiles" else "sage-midnight-bat.tmTheme"

    ui = {"roles": c, "ansi": ansi, "symbols": ui_symbols, "states": state_symbols,
          "ascii_symbols": {name: tokens.definitions["symbol." + name]["ascii"] for name in ui_symbols},
          "ascii_states": {name: state["ascii"] for name, state in semantic_states.items()}}
    output("terminal-ui.json", json.dumps(ui, indent=2, ensure_ascii=False))
    output("terminal-ui.lua", "-- Generated by scripts/theme.py.\n-- stylua: ignore\nreturn " + lua(ui))
    atuin = read(source / "adapters/atuin.toml")
    output("atuin.toml", '# Generated by scripts/theme.py.\n[theme]\nname = "' + profile + '"\nparent = "default"\n\n[colors]\n' +
           "\n".join(f'{meaning} = "{c[role]}"' for meaning, role in atuin.items()))
    btop = expand(read(source / "adapters/btop.toml"), value)
    output("btop.theme", "# Generated by scripts/theme.py.\n" +
           "\n".join(f'theme[{name}]="{color}"' for name, color in btop.items()))
    xresources = expand(read(source / "adapters/xresources.toml"), value)
    output("Xresources", "! Generated by scripts/theme.py.\n" +
           "\n".join(f"{name}: {setting}" for name, setting in xresources.items()) + "\n" +
           "\n".join(f"*.color{index}: {color}" for index, color in enumerate(ansi)))
    output("eza.yml", "# Generated by scripts/theme.py.\n" +
           json.dumps(expand(read(source / "adapters/eza.toml"), value, tokens, "eza"), indent=2, ensure_ascii=False))
    pi = expand(read(source / "adapters/pi.toml"), value)
    pi["name"] = profile
    pi["colors"] = {name: "" if color == "default" else color for name, color in pi["colors"].items()}
    pi["export"] = {name: "" if color == "default" else color for name, color in pi["export"].items()}
    output("pi.json", json.dumps(pi, indent=2))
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
    kitty = {"foreground": "text", "background": "surface", "selection_foreground": "selection.solid.fg", "selection_background": "selection.solid.bg", "cursor": "accent", "cursor_text_color": "surface", "active_tab_foreground": "tab.active.fg", "active_tab_background": "tab.active.bg", "inactive_tab_foreground": "tab.inactive.fg", "inactive_tab_background": "tab.inactive.bg", "active_border_color": "focus", "inactive_border_color": "border", "url_color": "link"}
    output("kitty.conf", "# Generated by scripts/theme.py.\n" + "\n".join(f"{k} {value('@' + v)}" for k, v in kitty.items()) + "\n" + "\n".join(f"color{i} {v}" for i, v in enumerate(ansi)))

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
    kdl = ["// Generated by scripts/theme.py.", "themes {", "    " + profile + " {"]
    for name, fields in styles.items():
        kdl += [f"        {name} {{"] + [f"            {field} {rgb(role)}" for field, role in fields.items()] + ["        }"]
    kdl += ["    }", "}"]
    output("zellij.kdl", "\n".join(kdl))
    glow = expand(read(source / "adapters/glow.toml"), value, tokens, "glow")
    if type(glow["heading"]["bold"]) is not bool or type(glow["h1"]["bold"]) is not bool:
        raise ValueError("Glow heading emphasis must be boolean")
    output("glow.json", json.dumps(glow, indent=2, ensure_ascii=False))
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
[delta "{profile}"]
    syntax-theme = {json.dumps(native_name) if profile != "dotfiles" else native_name}{marker_option}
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
    output(bat_file, textmate_theme(
        native_name, c, scopes, gutter=tokens.get("gutter.explicit", "bat", "boolean"), diff_backgrounds={},
    ))

    # Named Sage exports stay stable even when the terminal uses another preset.
    if theme_name == "sage":
        sage, sage_value, sage_tokens = c, value, tokens
    else:
        shared = read(source / "tokens.toml")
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
        "description": ("Sage Midnight colors for Chrome, generated by the dotfiles theme compiler."
                        if profile == "dotfiles" else "Sage Midnight colors for Chrome."),
        "theme": {
            "colors": {name: list(bytes.fromhex(color[1:])) for name, color in chrome_colors.items()},
        },
    }, indent=2))
    lualine = {}
    mode_fill = tokens.get("statusline.mode.fill", "neovim", "boolean")
    for mode, role in {"normal": "accent", "insert": "status.success", "visual": "focus", "replace": "status.error", "command": "status.warning", "inactive": "text.muted"}.items():
        mode_fg, mode_bg = (c["text.inverse"], c[role]) if mode_fill else (c[role], c["statusline.active.bg"])
        lualine[mode] = {"a": {"fg": mode_fg, "bg": mode_bg, "gui": "bold"}, "b": {"fg": c["text"], "bg": c["surface.selected"]}, "c": {"fg": c["text"], "bg": c["surface"]}}
    output("lualine.lua", "-- Generated by scripts/theme.py.\n-- stylua: ignore\nreturn " + lua(lualine))
    output("jq-colors.txt", jq_colors(read(source / "adapters/jq.toml"), c, ansi))
    if profile == "sage-midnight":
        data = outputs["neovim.lua"].replace("return {", "local theme = {", 1)
        output("colors/sage-midnight.lua", data + """
vim.opt.background = "dark"
vim.cmd("highlight clear")
if vim.g.syntax_on then vim.cmd("syntax reset") end
vim.g.colors_name = "sage-midnight"
for name, style in pairs(theme.highlights) do
  vim.api.nvim_set_hl(0, name, style)
end
for index, color in ipairs(theme.ansi) do
  vim.g["terminal_color_" .. (index - 1)] = color
end
""")
    return outputs
