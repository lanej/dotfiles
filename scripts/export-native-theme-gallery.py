#!/usr/bin/env python3
"""Export the verified native review capture to the static website gallery.

This deliberately reuses the PR preview's source-to-terminal-cell verification.
There is no independent syntax highlighter or manually recolored sample.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/publish-theme-pr-preview.py"
spec = importlib.util.spec_from_file_location("native_preview", SCRIPT)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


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
