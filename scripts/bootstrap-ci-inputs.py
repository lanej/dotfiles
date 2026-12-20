#!/usr/bin/env python3
"""Project catalog recipes into narrow, generated CI path-filter inputs."""

import argparse
import json
from pathlib import Path
import tomllib

from runtime_requirements import catalog_install_version

ROOT = Path(__file__).resolve().parents[1]
# Only recipes directly consumed by a feature's independent CI fixtures.
CI_TOOLS = (
    "atuin", "codex", "direnv", "fzf", "git-worktree-hooks", "go", "lumis",
    "mergiraf", "neovim", "pi", "rasterminal", "ripgrep", "shfmt",
    "skim", "stagehand", "stylua", "tree-sitter-cli", "zsh-lint",
)


def projections(catalog):
    tools = tomllib.loads(catalog.read_text())["tools"]
    return {f"{name}.json": json.dumps({**tools[name], "version": catalog_install_version(tools[name], name)}, sort_keys=True, indent=2) + "\n"
            for name in CI_TOOLS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--catalog", type=Path, default=ROOT / "bootstrap/tools.toml")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "bootstrap/ci")
    args = parser.parse_args()
    expected = projections(args.catalog)
    stale = set(path.name for path in args.output_dir.glob("*.json")) - expected.keys()
    if args.check:
        stale.update(name for name, data in expected.items()
                     if not (args.output_dir / name).is_file()
                     or (args.output_dir / name).read_text() != data)
    else:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, data in expected.items():
            path = args.output_dir / name
            if not path.exists() or path.read_text() != data:
                path.write_text(data)
    if stale:
        parser.exit(1, "Stale bootstrap CI projections: " + ", ".join(sorted(stale)) + "\n")


if __name__ == "__main__":
    main()
