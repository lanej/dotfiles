#!/usr/bin/env python3
"""Export the verified native review capture to the static website gallery.

This deliberately reuses the PR preview's source-to-terminal-cell verification.
There is no independent syntax highlighter or manually recolored sample.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from itertools import groupby

from theme_review import palette_lookup

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/publish-theme-pr-preview.py"
spec = importlib.util.spec_from_file_location("native_preview", SCRIPT)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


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


def export_code(source, review_dir, semantic_dir, output_dir):
    samples = {}
    for capture in source["captures"]:
        preset = capture["preset"]
        colors = json.loads((review_dir / preset / "colors.json").read_text())
        if capture["id"] == "rust-lsp":
            # Prove the semantic grid replays the same audited SVG as the PNG source.
            preview.verify_lsp_screen(semantic_dir, colors)
            grid = (semantic_dir / "rust-lsp-native.grid.json").read_bytes()
        else:
            surface = f"neovim-code-{capture['language'].lower()}"
            _, manifest = preview.verify_capture(review_dir, preset, surface)
            entry = manifest["surfaces"][surface]
            grid_name = surface + ".grid.json"
            grid = (review_dir / preset / grid_name).read_bytes()
            if hashlib.sha256(grid).hexdigest() != entry["sha256"].get(grid_name):
                raise ValueError(f"{preset}/{surface}: terminal grid differs from the verified capture")
        fixture = (ROOT / capture["fixture"]).read_text()
        samples[capture["id"]] = {
            "background": colors["roles"]["surface"],
            "png_sha256": hashlib.sha256((output_dir / capture["image"]).read_bytes()).hexdigest(),
            "lines": code_lines(json.loads(grid), fixture, colors),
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


def export(review_dir, semantic_dir, output_dir, manifest_path, sha, run_id):
    if not re.fullmatch(r"[a-f0-9]{40}", sha) or not str(run_id).isdigit():
        raise ValueError("native gallery provenance requires a full SHA and numeric CI run")
    source = json.loads((ROOT / "website/theme-gallery-source.json").read_text())
    if source.get("schema_version") != 1 or len(source.get("captures", [])) != 7:
        raise ValueError("gallery source definition lacks the seven native samples")
    with tempfile.TemporaryDirectory(prefix="native-gallery-") as temp:
        generated = preview.render(Path(review_dir), Path(semantic_dir), Path(temp))
        output_dir.mkdir(parents=True, exist_ok=True)
        for capture in source["captures"]:
            name = capture["image"]
            if name not in generated:
                raise ValueError(f"missing verified gallery capture: {name}")
            target = output_dir / name
            shutil.copyfile(generated[name], target)
            if target.stat().st_size < 1000:
                raise ValueError(f"empty exported gallery capture: {name}")
    source["source_commit"] = sha
    source["ci_run"] = f"https://github.com/lanej/dotfiles/actions/runs/{run_id}"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(source, indent=2) + "\n")
    write_code(manifest_path.with_name("theme-gallery-code.json"),
               export_code(source, Path(review_dir), Path(semantic_dir), output_dir))
    print(f"Generated {len(source['captures'])} verified native gallery images: {sha}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review-dir", type=Path, required=True)
    p.add_argument("--semantic-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, default=ROOT / "website/public/theme-gallery")
    p.add_argument("--manifest", type=Path, default=ROOT / "website/theme-gallery-source.json")
    p.add_argument("--source-sha", required=True)
    p.add_argument("--run-id", required=True)
    args = p.parse_args()
    export(args.review_dir, args.semantic_dir, args.output_dir, args.manifest,
           args.source_sha, args.run_id)


if __name__ == "__main__":
    main()
