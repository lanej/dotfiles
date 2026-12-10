#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Capture and verify the real Neovim TUI with rust-analyzer semantic tokens.

This is deliberately not a syntax-only fixture or an image of palette labels.
The native editor runs with rust-analyzer and the checked-in Rust Tree-sitter
queries. Recorded terminal cells must prove type/variant, method, function,
annotation, macro, receiver and control-flow colors in the same code specimen.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("theme_native", ROOT / "scripts/test-theme-native.py")
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)


def observed_color(rows, anchor, word):
    matching = [row for row in rows if anchor in "".join(c["data"] for c in row)]
    if len(matching) != 1:
        raise AssertionError(f"{anchor!r}: expected one visible source line; observed {len(matching)}")
    row = matching[0]
    line = "".join(c["data"] for c in row)
    start = line.index(anchor) + anchor.index(word)
    cells = row[start:start + len(word)]
    if "".join(c["data"] for c in cells) != word:
        raise AssertionError(f"{word}: source-to-cell alignment failed")
    colors = {c["fg"].lower().lstrip("#") for c in cells}
    if len(colors) != 1:
        raise AssertionError(f"{word}: multiple foregrounds: {sorted(colors)}")
    return colors.pop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    dest = args.output_dir.resolve()
    dest.mkdir(parents=True, exist_ok=True)

    theme = json.loads((ROOT / "design-system/generated/colors.json").read_text())
    roles = theme["roles"]
    colors = {
        "type": roles["syntax.type"],
        "variant": roles["syntax.variant"],
        "member": roles["syntax.member"],
        "receiver": roles["syntax.receiver"],
        "function": roles["syntax.function"],
        "annotation": roles["syntax.annotation"],
        "exit": roles["syntax.exit"],
        "branch": roles["syntax.branch"],
        "abort": roles["syntax.abort"],
        "interpolation": roles["syntax.interpolation"],
        "reference": roles["syntax.variable.reference"],
        "string": roles["syntax.string"],
    }
    expected = {k: color.lower().lstrip("#") for k, color in colors.items()}
    independent = ("type", "variant", "member", "receiver", "function", "exit", "branch", "abort")
    if len({expected[k] for k in independent}) != len(independent):
        raise AssertionError(f"independent Rust roles must be distinguishable: {colors}")

    # Keep the complete fixture in-frame. The old fixed 25-row window let
    # Neovim's statusline hide the closing brace when the fixture grew.
    fixture_lines = (ROOT / "design-system/fixtures/semantic/rust/src/lib.rs").read_text().splitlines()
    columns = max(112, max(map(len, fixture_lines)) + 12)
    screen_lines = max(30, len(fixture_lines) + 5)

    with tempfile.TemporaryDirectory(prefix="rust-semantic-native-") as tmp:
        work = Path(tmp)
        home = work / "home"
        home.mkdir()
        ready = work / "rust-preview-ready"
        raw = dest / "rust-lsp-native.ansi"
        json_output = dest / "rust-lsp-native.json"
        env = {**os.environ,
               "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
               "TERM": "xterm-256color", "COLORTERM": "truecolor",
               "DOTFILES_THEME_DIR": str(ROOT / "design-system/generated"),
               "SEMANTIC_PROVIDER": "rust-analyzer",
               "SEMANTIC_PROJECT_DIR": str(ROOT / "design-system/fixtures/semantic/rust"),
               "SEMANTIC_PROJECT_FILE": str(ROOT / "design-system/fixtures/semantic/rust/src/lib.rs"),
               "SEMANTIC_THEME_FILE": str(ROOT / "design-system/generated/neovim.lua"),
               "SEMANTIC_QUERY_ROOT": str(ROOT / "nvim"),
               "SEMANTIC_OUTPUT": str(json_output),
               "SEMANTIC_REVIEW_READY": str(ready)}
        cmd = ["nvim", "-u", "NONE", "-i", "NONE", "-n",
               "-c", "luafile " + str(ROOT / "scripts/theme-semantic-capture.lua")]
        rows = native.terminal(
            cmd, env,
            lambda screen: ready.is_file()
            and "pub enum PackError" in "\n".join(screen.display)
            and "NoSolution" in "\n".join(screen.display)
            and "panic!" in "\n".join(screen.display)
            and "Ok(total)" in "\n".join(screen.display),
            columns=columns, lines=screen_lines, capture_lines=screen_lines,
            raw_path=raw, timeout=50)

    # A semantically correct but cropped screenshot is still a broken preview.
    # Verify actual displayed cells, not only buffer length or configured size.
    displayed = ["".join(cell["data"] for cell in row).rstrip() for row in rows]
    final_line = fixture_lines[-1].strip()
    final_number = len(fixture_lines)
    if not any(line.lstrip().startswith(f"{final_number} ")
               and line.rstrip().endswith(final_line) for line in displayed):
        raise AssertionError(
            f"Rust screenshot clipped source line {final_number} ({final_line!r}); "
            f"terminal {columns}x{screen_lines}")

    if not json_output.exists():
        raise AssertionError("rust-analyzer did not provide recorded live semantic tokens")
    captured = json.loads(json_output.read_text())
    if captured["provider"] != "rust-analyzer":
        raise AssertionError("not a rust-analyzer capture")
    token = next((t for t in captured["tokens"]
                  if t["text"] == "NoSolution" and t["type"] == "enumMember"), None)
    if token is None:
        raise AssertionError("enum variant declaration not classified by rust-analyzer")
    receiver_line = next(i for i, line in enumerate(
        (ROOT / "design-system/fixtures/semantic/rust/src/lib.rs").read_text().splitlines()
    ) if "self.count + value" in line)
    receiver_token = next((t for t in captured["tokens"] if t["text"] == "self"
                           and t["line"] == receiver_line
                           and "variable.builtin" in t.get("treesitter_captures", [])), None)
    if receiver_token is None:
        raise AssertionError("Rust expression `self` missing precise Tree-sitter receiver capture")
    debug = next((t for t in captured["tokens"] if t["text"] == "Debug"
                  and t["type"] == "generic" and "attribute" in t["modifiers"]), None)
    if debug is None:
        raise AssertionError("rust-analyzer must classify derive(Debug) as generic+attribute")
    for attribute in ("derive", "inline"):
        native_attribute = next((t for t in captured["tokens"] if t["text"] == attribute
                                 and t["type"] == "namespace"
                                 and "attribute" in t.get("modifiers", [])), None)
        if native_attribute is None:
            raise AssertionError(f"Rust outer attribute {attribute} missing namespace+attribute classification")
        foregrounds = {x.get("foreground", "").lower().lstrip("#")
                       for x in native_attribute.get("highlight_groups", [])
                       if x.get("group") == "@lsp.typemod.namespace.attribute.rust"}
        if expected["annotation"] not in foregrounds:
            raise AssertionError(f"Rust attribute {attribute} missing annotation ink: {foregrounds}")
    debug_colors = {item.get("foreground", "").lower().lstrip("#")
                    for item in debug.get("highlight_groups", [])
                    if item.get("group") == "@lsp.typemod.generic.attribute.rust"}
    if expected["annotation"] not in debug_colors:
        raise AssertionError(f"Debug attribute modifier not rendered as annotation: {debug_colors}")
    native_colors = [c.get("foreground") for c in token.get("highlight_groups", [])
                     if c.get("group") == "@lsp.type.enumMember.rust"]
    if expected["variant"] not in {c.lower().lstrip("#") for c in native_colors if c}:
        raise AssertionError(f"rust-analyzer enum member extmark has wrong color: {native_colors}")

    observed = {
        "type": ("pub enum PackError", "PackError", "type"),
        "variant": ("NoSolution { rejection_counts: usize }", "NoSolution", "variant"),
        "member": ("NoSolution { rejection_counts: usize }", "rejection_counts", "member"),
        "receiver": ("self.count + value", "self", "receiver"),
        "derive_macro": ("#[derive(Debug)]", "derive", "annotation"),
        "derive_trait": ("#[derive(Debug)]", "Debug", "annotation"),
        "inline_attribute": ("#[inline]", "inline", "annotation"),
        "inline_definition": ("fn double(value: usize)", "double", "function"),
        "inline_usage": ("let total = double(", "double", "function"),
        "return": ("if total == 0 { return Err(", "return", "exit"),
        "Err": ("return Err(PackError", "Err", "variant"),
        "Ok": ("Ok(total)", "Ok", "variant"),
        "panic": ('panic!("unexpected total")', "panic", "abort"),
        "panic_bang": ('panic!("unexpected total")', "!", "abort"),
        "panic_full": ('panic!("unexpected total")', "panic!", "abort"),
        "format": ('format!("value={total}")', "format", "function"),
        "format_prefix": ('format!("value={total}")', "value=", "string"),
        "format_interpolation_open": ('format!("value={total}")', "{", "interpolation"),
        "format_interpolation_reference": ('format!("value={total}")', "total", "reference"),
        "format_interpolation_close": ('format!("value={total}")', "}", "interpolation"),
        "format_interpolation_spec": ('format!("shown={total:>4}")', ":>4", "interpolation"),
        "format_escaped": ('format!("{{total}}")', "{{total}}", "string"),
        "ordinary_string": ('let _ordinary = "value={total}"', "{total}", "string"),
        "if": ("if total > 1000 { panic!", "if", "branch"),
        "else": ("else { Ok(double(total)) }", "else", "branch"),
    }
    actual = {name: observed_color(rows, anchor, word)
              for name, (anchor, word, _) in observed.items()}
    for name, (_, _, role) in observed.items():
        if actual[name] != expected[role]:
            raise AssertionError(
                f"native Rust {name}: observed #{actual[name]}, expected #{expected[role]} "
                f"({role}); inspect the saved grid and ANSI for highlight precedence")

    (dest / "rust-lsp-native.grid.json").write_text(json.dumps(rows, separators=(",", ":")) + "\n")
    (dest / "rust-lsp-native.svg").write_text(
        native.svg("Rust LSP: enum, derive, inline, control flow", rows))
    (dest / "rust-lsp-native.assertions.json").write_text(
        json.dumps({"engine": "Neovim terminal, rust-analyzer and Tree-sitter",
                    "provider_version": captured["version"],
                    "visible": {k: "#" + v.upper() for k, v in actual.items()},
                    "expected": {k: colors[role] for k, (_, _, role) in observed.items()},
                    "head": os.environ.get("GITHUB_SHA", "local")}, indent=2) + "\n")
    print("Native Rust LSP screenshot PASS: " + ", ".join(
        f"{kind}=#{value}" for kind, value in actual.items()))


if __name__ == "__main__":
    main()
