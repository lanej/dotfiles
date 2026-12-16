#!/usr/bin/env python3
"""Export the verified native review capture to the static website gallery.

Verify the terminal cells before exporting each sample.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from itertools import groupby

from theme_review import palette_lookup, render_svg

ROOT = Path(__file__).resolve().parents[1]


def verify_capture(review_dir, preset, surface):
    folder = review_dir / preset
    manifest = json.loads((folder / "manifest.json").read_text())
    entry = manifest["surfaces"][surface]
    if entry.get("status") != "captured" or entry.get("contract_status") != "pass":
        raise ValueError(f"{preset}/{surface}: not a verified native capture")
    name = surface + ".svg"
    original = folder / name
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    if entry.get("sha256", {}).get(name) != digest:
        raise ValueError(f"{preset}/{surface}: SVG differs from verified native manifest")
    if manifest.get("preset") != preset or manifest.get("mode") != "native-review":
        raise ValueError(f"{preset}/{surface}: invalid manifest")
    return original, manifest


def verify_lsp_screen(semantic_dir, colors):
    """Replay the actual TUI cells; reject palette-only illustrations."""
    source = semantic_dir / "rust-lsp-native.svg"
    grid = json.loads((semantic_dir / "rust-lsp-native.grid.json").read_text())
    assertion = json.loads((semantic_dir / "rust-lsp-native.assertions.json").read_text())
    tokens = json.loads((semantic_dir / "rust-lsp-native.json").read_text())
    roles = colors["roles"]
    mapping = {
        "type": "syntax.type", "variant": "syntax.variant",
        "member": "syntax.member", "receiver": "syntax.receiver",
        "derive_macro": "syntax.annotation",
        "derive_trait": "syntax.annotation", "inline_attribute": "syntax.annotation",
        "inline_definition": "syntax.function", "inline_usage": "syntax.function",
        "return": "syntax.exit", "Err": "syntax.exit", "Ok": "syntax.exit",
        "local_ok": "syntax.variant", "ok_pattern": "syntax.variant", "err_pattern": "syntax.variant",
        "ok_arm": "syntax.exit", "err_arm": "syntax.exit",
        "panic": "syntax.abort", "panic_bang": "syntax.abort", "panic_full": "syntax.abort",
        "format": "syntax.function", "if": "syntax.branch", "else": "syntax.branch",
    }
    expected = {name: roles[role] for name, role in mapping.items()}
    visible = {key: value.upper() for key, value in expected.items()}
    if assertion.get("visible") != visible or assertion.get("expected") != expected:
        raise ValueError("native Rust screenshot did not prove all current semantic colors")
    if tokens.get("provider") != "rust-analyzer" or not any(
        t.get("text") == "NoSolution" and t.get("type") == "enumMember"
        for t in tokens.get("tokens", [])
    ):
        raise ValueError("not a verified rust-analyzer enum-variant capture")
    rendered = render_svg("Rust LSP: enum, derive, inline, control flow", grid, colors)
    if source.read_text() != rendered:
        raise ValueError("Rust screenshot did not replay exactly from native terminal cells")
    return source


def code_lines(rows, source, theme):
    """Extract only matching source cells, not the gutter, diagnostics or terminal chrome."""
    effective, _ = palette_lookup(theme)
    lines = []
    next_row = 0
    for number, text in enumerate(source.splitlines(), 1):
        for idx in range(next_row, len(rows)):
            row = rows[idx]
            gutter = re.match(rf"^[! ]*{number} ", "".join(cell["data"] for cell in row))
            if not gutter:
                continue
            cells = row[gutter.end():gutter.end() + len(text)]
            if "".join(cell["data"] for cell in cells) != text:
                continue
            next_row = idx + 1
            break
        else:
            raise ValueError(f"Native frame does not contain the complete source at line {number}: {text!r}")

        def style(cell):
            fg, bg = effective(cell)
            return (
                fg, None if bg == theme["roles"]["surface"] else bg,
                bool(cell.get("bold")), bool(cell.get("italics")), bool(cell.get("underscore")),
            )

        lines.append([
            {"text": "".join(cell["data"] for cell in run), "color": fg,
             **({"background": bg} if bg else {}), **({"bold": True} if bold else {}),
             **({"italic": True} if italic else {}), **({"underline": True} if underline else {})}
            for (fg, bg, bold, italic, underline), run in groupby(cells, key=style)
        ])
    return lines


def verify_syntax_capture(syntax_dir, consumer, language, colors_path, revision):
    # The conformance harness captures the complete, audited source for longer fixtures.
    audit = json.loads((syntax_dir / "syntax-audit.json").read_text())
    metadata = audit["source"]
    if (audit["preset"] != "sage" or metadata["revision"] != revision
            or metadata["colors_sha256"] != hashlib.sha256(colors_path.read_bytes()).hexdigest()):
        raise ValueError("Syntax and native reviews must share the Sage palette and revision")
    verdict = next((entry for entry in audit["coverage"]
                    if entry["consumer"] == consumer and entry["language"] == language), None)
    if not verdict or not verdict["pass"] or verdict["pass"] != verdict["total"]:
        raise ValueError(f"{consumer}/{language}: syntax conformance did not pass")
    name = f"{consumer}-{language}"
    grid = json.loads((syntax_dir / f"{name}.grid.json").read_text())
    image = syntax_dir / f"{name}.svg"
    if image.read_text() != render_svg(name, grid, json.loads(colors_path.read_text())):
        raise ValueError(f"{name}: SVG differs from the observed cells")
    return image, grid


def export_code(source, review_dir, semantic_dir, syntax_dir, output_dir):
    samples = {}
    colors_path = review_dir / "sage/colors.json"
    colors = json.loads(colors_path.read_text())
    revision = json.loads((review_dir / "sage/manifest.json").read_text())["commit"]
    for capture in source["captures"]:
        language = capture["language"].lower()
        if capture["id"] == "rust-lsp":
            image = verify_lsp_screen(semantic_dir, colors)
            rows = json.loads((semantic_dir / "rust-lsp-native.grid.json").read_text())
            zoom = "2"
        elif consumer := capture.get("syntax_consumer"):
            image, rows = verify_syntax_capture(syntax_dir, consumer, language, colors_path, revision)
            zoom = "1"
        else:
            surface = f"neovim-code-{language}"
            image, manifest = verify_capture(review_dir, "sage", surface)
            entry = manifest["surfaces"][surface]
            grid_name = surface + ".grid.json"
            grid = (review_dir / "sage" / grid_name).read_bytes()
            if hashlib.sha256(grid).hexdigest() != entry["sha256"].get(grid_name):
                raise ValueError(f"sage/{surface}: terminal grid differs from the verified capture")
            rows = json.loads(grid)
            zoom = "1"
        fixture = (ROOT / capture["fixture"]).read_text()
        lines = code_lines(rows, fixture, colors)
        target = output_dir / capture["image"]
        subprocess.run(["rsvg-convert", "--zoom", zoom, "--format", "png", "--output", str(target), str(image)], check=True)
        if target.stat().st_size < 1000:
            raise ValueError(f"empty exported gallery capture: {target.name}")
        samples[capture["id"]] = {
            "background": colors["roles"]["surface"],
            "png_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "lines": lines,
        }
    return {"source_commit": source["source_commit"], "ci_run": source["ci_run"], "samples": samples}


def write_code(destination, data):
    # A single JSON line per source line keeps regeneration diffs readable.
    samples = []
    for name, sample in data["samples"].items():
        rows = ",\n".join("        " + json.dumps(row) for row in sample["lines"])
        samples.append(
            f'    {json.dumps(name)}: {{\n'
            f'      "background": {json.dumps(sample["background"])},\n'
            f'      "png_sha256": {json.dumps(sample["png_sha256"])},\n'
            f'      "lines": [\n{rows}\n      ]\n    }}'
        )
    header = {key: val for key, val in data.items() if key != "samples"}
    destination.write_text(json.dumps(header, indent=2)[:-2] + ',\n  "samples": {\n'
                           + ",\n".join(samples) + "\n  }\n}\n")


def export(review_dir, semantic_dir, syntax_dir, output_dir, manifest_path, sha, run_id):
    if not re.fullmatch(r"[a-f0-9]{40}", sha) or not str(run_id).isdigit():
        raise ValueError("native gallery provenance requires a full SHA and numeric CI run")
    source = json.loads((ROOT / "website/theme-gallery-source.json").read_text())
    if source.get("schema_version") != 1 or not source.get("captures") or any(
        capture["preset"] != "sage" for capture in source["captures"]
    ):
        raise ValueError("gallery source definition must contain only Sage captures")
    output_dir.mkdir(parents=True, exist_ok=True)
    source["source_commit"] = sha
    source["ci_run"] = f"https://github.com/lanej/dotfiles/actions/runs/{run_id}"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(source, indent=2) + "\n")
    write_code(manifest_path.with_name("theme-gallery-code.json"),
               export_code(source, review_dir, semantic_dir, syntax_dir, output_dir))
    print(f"Generated {len(source['captures'])} verified native gallery images: {sha}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review-dir", type=Path, required=True)
    p.add_argument("--semantic-dir", type=Path, required=True)
    p.add_argument("--syntax-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, default=ROOT / "website/public/theme-gallery")
    p.add_argument("--manifest", type=Path, default=ROOT / "website/theme-gallery-source.json")
    p.add_argument("--source-sha", required=True)
    p.add_argument("--run-id", required=True)
    args = p.parse_args()
    export(args.review_dir, args.semantic_dir, args.syntax_dir, args.output_dir, args.manifest,
           args.source_sha, args.run_id)


if __name__ == "__main__":
    main()
