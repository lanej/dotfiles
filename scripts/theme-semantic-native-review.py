#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Capture and verify the real Neovim TUI with rust-analyzer semantic tokens.

This is deliberately not a syntax-only fixture or an image of palette labels.
The native editor is launched in a PTY, the same renderer used by the existing
terminal theme review records its displayed cells, and three named symbol
colors must match the Sage theme on those observed cells.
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
    colors = {"type": roles["syntax.type"], "variant": roles["syntax.variant"],
              "member": roles["syntax.member"], "receiver": roles["syntax.receiver"]}
    expected = {k: color.lower().lstrip("#") for k, color in colors.items()}
    if len(set(expected.values())) != 4:
        raise AssertionError(f"type/variant/member palette must be distinguishable: {colors}")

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
               "SEMANTIC_OUTPUT": str(json_output),
               "SEMANTIC_REVIEW_READY": str(ready)}
        cmd = ["nvim", "-u", "NONE", "-i", "NONE", "-n",
               "-c", "luafile " + str(ROOT / "scripts/theme-semantic-capture.lua")]
        rows = native.terminal(
            cmd, env,
            lambda screen: ready.is_file()
            and "pub enum PackError" in "\n".join(screen.display)
            and "NoSolution" in "\n".join(screen.display),
            columns=104, lines=25, capture_lines=25, raw_path=raw, timeout=50)

    if not json_output.exists():
        raise AssertionError("rust-analyzer did not provide recorded live semantic tokens")
    captured = json.loads(json_output.read_text())
    if captured["provider"] != "rust-analyzer":
        raise AssertionError("not a rust-analyzer capture")
    token = next((t for t in captured["tokens"]
                  if t["text"] == "NoSolution" and t["type"] == "enumMember"), None)
    if token is None:
        raise AssertionError("enum variant declaration not classified by rust-analyzer")
    receiver_token = next((t for t in captured["tokens"] if t["text"] == "self"
                           and t["line"] == 12 and "variable.builtin" in t.get("treesitter_captures", [])), None)
    if receiver_token is None:
        raise AssertionError("Rust expression `self` missing precise Tree-sitter receiver capture")
    native_colors = [c.get("foreground") for c in token.get("highlight_groups", [])
                     if c.get("group") == "@lsp.type.enumMember.rust"]
    if expected["variant"] not in {c.lower().lstrip("#") for c in native_colors if c}:
        raise AssertionError(f"rust-analyzer enum member extmark has wrong color: {native_colors}")

    actual = {
        "receiver": observed_color(rows, "self.count + value", "self"),
        "type": observed_color(rows, "pub enum PackError", "PackError"),
        "variant": observed_color(rows, "NoSolution { rejection_counts: usize }", "NoSolution"),
        "member": observed_color(rows, "NoSolution { rejection_counts: usize }", "rejection_counts"),
    }
    for kind, color in expected.items():
        if actual[kind] != color:
            raise AssertionError(
                f"native TUI {kind}: observed #{actual[kind]}, expected #{color}; "
                "the saved grid/ANSI captures can diagnose the active highlight priority")

    (dest / "rust-lsp-native.grid.json").write_text(json.dumps(rows, separators=(",", ":")) + "\n")
    (dest / "rust-lsp-native.svg").write_text(
        native.svg("Rust LSP highlighting: type / variant / field", rows))
    (dest / "rust-lsp-native.assertions.json").write_text(
        json.dumps({"engine": "Neovim terminal, rust-analyzer and Tree-sitter",
                    "provider_version": captured["version"],
                    "visible": {k: "#" + v.upper() for k, v in actual.items()},
                    "expected": colors,
                    "head": os.environ.get("GITHUB_SHA", "local")}, indent=2) + "\n")
    print("Native rust-analyzer screenshot: type #{type}, variant #{variant}, field #{member}, receiver #{receiver}".format(**actual))


if __name__ == "__main__":
    main()
