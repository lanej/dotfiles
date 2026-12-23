"""Shared Sage Midnight definitions and compiler used by native adapters."""

from collections import namedtuple
import json
import re
import tomllib
import unicodedata

from theme_palette_variants import expand_palette_variants, palette_names
from theme_semantic_matrix import validate_matrix

HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")


def read(path):
    if path.suffix == ".toml":
        data = tomllib.loads(path.read_text())
        return data["items"] if set(data) == {"items"} else data
    return json.loads(path.read_text())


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


# Keep the resolver and presentation registry available to native adapters.
DesignSystem = namedtuple("DesignSystem", "colors states presentation value")


def compile_system(source, theme_name, symbols="unicode"):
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
    palette = expand_palette_variants(theme)
    validate_matrix(read(source / "semantic-matrix.toml"), colors, palette, theme_name)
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
    states = compile_semantic_states(read(source / "semantic-states.toml"), colors, symbols)
    export = {"theme": theme_name, "symbols": symbols, "palette": palette,
              "palette_names": palette_names(theme, palette),
              "roles": colors, "components": components, "ansi": ansi}
    return DesignSystem(export, states, tokens, value)
