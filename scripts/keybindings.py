#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Generate owned shortcuts and inventory explicit Kitty, skhd, and Zellij source bindings."""

import argparse
from dataclasses import asdict, dataclass
import itertools
import json
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"kitty": "kitty/kittyconf", "skhd": "yabai/skhdrc"}
ZELLIJ_SOURCES = ("zellij/config.kdl", "zellij/config-legacy.kdl", "zellij/popup.kdl")
BEGIN = "# BEGIN generated keybindings (scripts/keybindings.py)"
END = "# END generated keybindings"
COVERAGE = {
    "included": ["Kitty explicit root-mode maps", "skhd explicit default-mode hotkeys",
                 "Zellij explicit bindings by file and mode", "focused Zellij image viewer"],
    "excluded": ["includes", "application defaults", "macOS system shortcuts", "tmux", "Zellij runtime overrides", "Neovim", "live runtime state"],
    "model": "desired registry bindings plus unmanaged source bindings; skhd may intercept Kitty",
}
ALIASES = {"super": "cmd", "command": "cmd", "opt": "alt", "option": "alt", "control": "ctrl"}
MODIFIERS = ("ctrl", "alt", "shift", "cmd")
KEY_ALIASES = {
    "return": "enter", "esc": "escape", "equal": "=", "minus": "-", "hyphen": "-",
    "pageup": "page_up", "pgup": "page_up", "pagedown": "page_down", "pgdn": "page_down",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "del": "delete", "spc": "space",
}
NAMED_KEYS = {"enter", "tab", "space", "backspace", "escape", "delete", "home", "end",
              "page_up", "page_down", "insert", "left", "right", "up", "down"}
NAMED_KEYS.update(f"f{i}" for i in range(1, 21))
SKHD_KEYS = {"enter": "return", "page_up": "pageup", "page_down": "pagedown"}


@dataclass(frozen=True)
class Binding:
    app: str
    chord: str
    action: str
    source: str
    line: int
    id: str = ""
    description: str = ""
    modes: tuple[str, ...] = ()


class Invalid(ValueError):
    pass


def continues(value, app):
    trailing = len(value) - len(value.rstrip("\\"))
    return bool(trailing % 2) if app == "skhd" else bool(trailing)


def chord(value):
    """Normalize supported physical key names; never infer layout-dependent shifts."""
    parts = [part.strip().lower() for part in value.split("+")]
    if not parts or not all(parts):
        raise Invalid(f"invalid chord {value!r}; use named keys such as plus")
    mods = [ALIASES.get(part, part) for part in parts[:-1]]
    if len(set(mods)) != len(mods) or any(mod not in MODIFIERS for mod in mods):
        raise Invalid(f"unsupported modifiers in {value!r}")
    key = KEY_ALIASES.get(parts[-1], parts[-1])
    if not re.fullmatch(r"[a-z0-9=\-]", key) and key not in NAMED_KEYS:
        raise Invalid(f"unsupported key in {value!r}")
    return "+".join([mod for mod in MODIFIERS if mod in mods] + [key])


IMAGE_ACTIONS = {"copy_path", "open_folder", "open_file", "zoom_in", "zoom_out", "fit",
                 "actual", "reset", "left", "down", "up", "right", "close"}


def image_chord(key):
    if key in ("Esc", "Enter", "Ctrl+C"):
        return chord(key)
    if not isinstance(key, str) or len(key) != 1 or not "!" <= key <= "~":
        raise Invalid(f"invalid image viewer key {key!r}")
    return "shift+" + key.lower() if key.isupper() else key


def image_bindings(text, actions):
    if not isinstance(actions, dict) or not actions.get("close"):
        raise Invalid("image_view needs at least one close key")
    for action, keys in actions.items():
        if action not in IMAGE_ACTIONS or not isinstance(keys, list):
            raise Invalid(f"invalid image_view action or key list: {action}")
        line = next((i for i, row in enumerate(text.splitlines(), 1)
                     if re.match(rf"\s*{action}\s*=", row)), 1)
        for key in keys:
            yield Binding("image_view", image_chord(key), action, "config/keybindings.toml", line)


def registry(text):
    data = tomllib.loads(text)
    image = data.pop("image_view", None)
    if set(data) != {"version", "binding"} or data["version"] != 1:
        raise Invalid("registry requires version = 1 and [[binding]] records")
    bindings, ids = [], set()
    locations = [i for i, line in enumerate(text.splitlines(), 1)
                 if re.fullmatch(r"\s*\[\[\s*binding\s*\]\]\s*(?:#.*)?", line)]
    for record, line in zip(data["binding"], locations, strict=True):
        if set(record) != {"id", "app", "chord", "action", "description"}:
            raise Invalid(f"registry:{line}: expected id, app, chord, action, description")
        for field, value in record.items():
            if not isinstance(value, str) or not value.strip():
                raise Invalid(f"registry:{line}: fields must be nonempty strings")
            for i, character in enumerate(value):
                if ord(character) < 32:
                    continued = character == "\n" and continues(value[:i], record["app"])
                    if field != "action" or not (character == "\t" or continued):
                        raise Invalid(f"registry:{line}: only actions allow tabs and backslash-newline continuations")
        if record["app"] not in SOURCES or record["id"] in ids:
            raise Invalid(f"registry:{line}: unsupported app or duplicate id")
        normalized = chord(record["chord"])
        if record["app"] == "skhd" and normalized.split("+")[-1] in {"=", "-"}:
            raise Invalid(f"registry:{line}: punctuation keys are outside the skhd adapter")
        if continues(record["action"], record["app"]):
            raise Invalid(f"registry:{line}: actions cannot continue onto another generated line")
        ids.add(record["id"])
        bindings.append(Binding(**{**record, "chord": normalized},
                                source="config/keybindings.toml", line=line))
    if image is not None:
        bindings.extend(image_bindings(text, image))
    return bindings


def block_span(text):
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == BEGIN]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == END]
    if not starts and not ends:
        return lines, None
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise Invalid("malformed or repeated generated keybinding markers")
    return lines, (starts[0], ends[0])


def render(text, app, bindings):
    owned = [binding for binding in bindings if binding.app == app]
    lines, span = block_span(text)
    if span is None:
        if owned:
            raise Invalid(f"{SOURCES[app]}: add a generated keybinding marker pair before migrating bindings")
        return text
    generated = [BEGIN + "\n"]
    for binding in owned:
        generated.append(f"# {binding.id}: {binding.description}\n")
        parts = binding.chord.split("+")
        if app == "kitty":
            parts = ["super" if part == "cmd" else part for part in parts[:-1]] + [
                {"=": "equal", "-": "minus"}.get(parts[-1], parts[-1])]
            key = "+".join(parts)
            generated.append(f"map {key} {binding.action}\n")
        else:
            parts[-1] = SKHD_KEYS.get(parts[-1], parts[-1])
            native = " + ".join(parts[:-1]) + " - " + parts[-1] if len(parts) > 1 else parts[0]
            generated.append(f"{native} : {binding.action}\n")
    generated.append(END + "\n")
    return "".join(lines[:span[0]] + generated + lines[span[1] + 1:])


def native(text, app):
    lines, span = block_span(text)
    bindings, pending, start = [], "", 0
    for number, raw in enumerate(lines, 1):
        if span and span[0] <= number - 1 <= span[1]:
            continue
        body = raw.rstrip("\r\n")
        if not pending:
            if not body.strip() or body.lstrip().startswith("#"):
                continue
            start = number
            body = body.lstrip()
        pending += body
        if continues(body, app):
            pending += "\n"
            continue
        entry, pending = pending, ""
        try:
            if app == "kitty":
                if not re.match(r"(?:map|clear_all_shortcuts|action_alias|kitten_alias)\b", entry):
                    continue
                match = re.fullmatch(r"map\s+(\S+)\s+(.+)", entry, flags=re.DOTALL)
                if not match:
                    raise Invalid("unsupported Kitty binding directive")
                key, action = match.groups()
                if key.startswith("--") or ">" in key:
                    raise Invalid("Kitty modes/options/sequences require a new adapter")
            else:
                match = re.fullmatch(r"([^\n:;<>\[\]]+)\s*:\s*(.+)", entry, flags=re.DOTALL)
                if not match:
                    raise Invalid("skhd modes, process maps, includes and forwarding require a new adapter")
                key, action = match.groups()
                key = re.sub(r"\s*-\s*", "+", key.strip(), count=1)
                if re.search(r"(?:^|\+)\s*(?:[A-Z]|0x[0-9a-fA-F]+)\s*$", key):
                    raise Invalid("skhd uppercase literals and hardware keycodes require a new adapter")
                if key.strip().split("+")[-1].strip() in {"=", "-"}:
                    raise Invalid("punctuation keys are outside the skhd adapter")
            bindings.append(Binding(app, chord(key.strip()), action, SOURCES[app], start))
        except Invalid as error:
            raise Invalid(f"{SOURCES[app]}:{start}: {error}") from error
    if pending:
        raise Invalid(f"{SOURCES[app]}:{start}: unterminated continuation")
    return bindings


# Tokenize the KDL forms used by the checked-in files. Strings and comments
# must be opaque so plugin arguments and action bodies cannot create bindings.
KDL_TOKEN = re.compile(
    r'//[^\n]*|/\*|"(?:[^"\\\n]|\\[^\n])*"|\\[ \t]*\r?\n|'
    r'[^\s{};"/\\]+|[{};\n]|[^\s]'
)


def kdl_tokens(text, source):
    offset = 0
    while match := KDL_TOKEN.search(text, offset):
        offset = match.end()
        if match[0] == "/*":
            depth = 1
            for delimiter in re.compile(r"/\*|\*/").finditer(text, offset):
                depth += 1 if delimiter[0] == "/*" else -1
                if depth == 0:
                    offset = delimiter.end()
                    break
            else:
                raise Invalid(f"{source}: unterminated KDL comment")
        elif not match[0].startswith(("//", "\\")):
            yield match


def zellij_bindings(text, source):
    stack, node, bindings = [], [], []
    keybinds = None
    for match in kdl_tokens(text, source):
        token = match[0]
        if token not in {"{", "}", ";", "\n"}:
            node.append(match)
            continue
        if token == "{":
            stack.append(node)
            if len(stack) == 1 and node and node[0][0] == "keybinds":
                keybinds = stack[0]
            elif len(stack) == 3 and stack[0] is keybinds:
                bindings.extend(zellij_bind_node(text, source, stack[1], node, match.end()))
        elif node and len(stack) == 2 and stack[0] is keybinds:
            line = text.count("\n", 0, node[0].start()) + 1
            raise Invalid(f"{source}:{line}: expected Zellij bind with an action block")
        if token == "}":
            if not stack:
                raise Invalid(f"{source}: unmatched KDL brace")
            stack.pop()
        node = []
    if stack or keybinds is None:
        raise Invalid(f"{source}: expected balanced KDL with a keybinds block")
    return bindings


def zellij_bind_node(text, source, scope, node, body_offset):
    line = text.count("\n", 0, node[0].start()) + 1
    if node[0][0] != "bind" or len(node) < 2:
        raise Invalid(f"{source}:{line}: expected Zellij bind with at least one key")
    group = scope[0][0].lower()
    modes = tuple(json.loads(part[0]).lower() for part in scope[1:])
    if group == "shared":
        modes = ("*",)
    elif group == "shared_except":
        modes = ("*", *("!" + mode for mode in modes))
    elif group != "shared_among":
        modes = (group,)
    action_token = next((part for part in kdl_tokens(text[body_offset:], source) if part[0] != "\n"), None)
    action = ""
    if action_token and action_token[0] != "}":
        action_start = body_offset + action_token.start()
        action_end = text.find("\n", action_start)
        action = text[action_start:action_end if action_end != -1 else len(text)].rstrip()
    bindings = []
    for key in node[1:]:
        *mods, name = json.loads(key[0]).split()
        if len(name) == 1 and name.isascii() and name.isupper():
            if "shift" not in [mod.lower() for mod in mods]:
                mods.append("Shift")
        if len(name) == 1 and not name.isalnum() and name not in "=-":
            prefix = chord("+".join([*mods, "a"]))[:-1]
            normalized = prefix + name
        else:
            normalized = chord("+".join([*mods, name]))
        bindings.append(Binding("zellij", normalized, action, source, line, modes=modes))
    return bindings


def same_binding_scope(a, b):
    if "zellij" not in {a.app, b.app}:
        return True
    if a.app != b.app or a.source != b.source:
        return False
    if "*" in a.modes and "*" in b.modes:
        return True
    if "*" in b.modes:
        a, b = b, a
    if "*" in a.modes:
        return any("!" + mode not in a.modes for mode in b.modes)
    return bool(set(a.modes) & set(b.modes))


def conflicts(bindings):
    return [{"chord": a.chord, "kind": "duplicate" if a.app == b.app else "global-overlap",
             "bindings": [asdict(a), asdict(b)]}
            for a, b in itertools.combinations(bindings, 2)
            if a.chord == b.chord and same_binding_scope(a, b)]


def extract(text, app):
    """Return reviewable TOML records for unmanaged native bindings, without writing."""
    bindings = native(text, app)
    if conflicts(bindings):
        raise Invalid("resolve duplicate native chords before extracting registry records")
    records = []
    for binding in bindings:
        slug = "-".join({"=": "equal", "-": "minus"}.get(part, part)
                        for part in binding.chord.split("+"))
        record = {"id": f"{app}.{slug}", "app": app, "chord": binding.chord,
                  "action": binding.action, "description": f"Imported shortcut: {binding.chord}."}
        records.append(f"# Extracted from {binding.source}:{binding.line}\n[[binding]]\n" +
                       "\n".join(f"{key} = {json.dumps(value, ensure_ascii=False)}"
                                 for key, value in record.items()) + "\n")
    result = "\n".join(records)
    if result:
        registry("version = 1\n" + result)
    return result


def inspect(root):
    owned = registry((root / "config/keybindings.toml").read_text())
    bindings, outputs = list(owned), {}
    for app, path in SOURCES.items():
        original = (root / path).read_text()
        outputs[path] = render(original, app, owned)
        bindings.extend(native(original, app))
    for path in ZELLIJ_SOURCES:
        bindings.extend(zellij_bindings((root / path).read_text(), path))
    drift = [path for path, output in outputs.items() if (root / path).read_text() != output]
    return bindings, outputs, drift


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="dotfiles checkout to inspect")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="inventory desired owned and existing unmanaged bindings")
    listing.add_argument("--chord", help="filter by chord, for example cmd+shift+l")
    listing.add_argument("--json", action="store_true")
    check = commands.add_parser("check", help="fail on conflicts or generated drift")
    check.add_argument("--json", action="store_true")
    generate = commands.add_parser("generate", help="update only marked owned sections; no runtime reload")
    generate.add_argument("--check", action="store_true", help="fail on drift without writing")
    extraction = commands.add_parser("extract", help="print unmanaged bindings as TOML records for review")
    extraction.add_argument("app", choices=SOURCES)
    args = parser.parse_args(argv)
    try:
        if args.command == "extract":
            print(extract((args.root / SOURCES[args.app]).read_text(), args.app), end="")
            return 0
        bindings, outputs, drift = inspect(args.root)
        overlaps = conflicts(bindings)
        if args.command == "generate":
            if overlaps:
                raise Invalid("resolve reported conflicts with 'check' before generating")
            if args.check:
                for path in drift:
                    print(f"stale generated bindings: {path}", file=sys.stderr)
                return int(bool(drift))
            for path in drift:
                (args.root / path).write_text(outputs[path])
                print(f"updated {path}")
            return 0
        if args.command == "list" and args.chord:
            wanted = image_chord(args.chord) if len(args.chord) == 1 else chord(args.chord)
            bindings = [binding for binding in bindings if binding.chord == wanted]
            overlaps = conflicts(bindings)
        report = {"coverage": COVERAGE, "bindings": [asdict(binding) for binding in bindings],
                  "conflicts": overlaps, "drift": drift}
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print("Coverage: explicit Kitty, skhd, Zellij and focused image viewer bindings.")
            print("Excluded: " + ", ".join(COVERAGE["excluded"]) + ".")
            for binding in bindings:
                mode = f" [{', '.join(binding.modes)}]" if binding.modes else ""
                print(f"{binding.chord:24} {binding.app:6} {binding.source}:{binding.line}{mode}  {binding.action}")
            for overlap in overlaps:
                locations = ", ".join(f"{b['source']}:{b['line']}" for b in overlap["bindings"])
                print(f"CONFLICT {overlap['chord']}: {overlap['kind']} ({locations})")
            for path in drift:
                print(f"DRIFT {path}")
        return int(args.command == "check" and bool(overlaps or drift))
    except (Invalid, OSError, ValueError, TypeError, KeyError) as error:
        print(f"keybindings: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
