#!/usr/bin/env python3
"""Vendor the shared Sage Midnight compiler and design inputs for offline builds."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/lanej/sage-midnight.git"
RELEASE = "v0.1.0"
# Verify the entire release tree before copying executable source.
TREE = "efe2c353c384b654b518046d9486e6355d4d46fa"
FILES = (
    "scripts/sage_core.py",
    "scripts/theme_palette_variants.py",
    "scripts/theme_semantic_matrix.py",
    "design-system/themes/sage.toml",
    "design-system/tokens.toml",
    "design-system/components.toml",
    "design-system/semantic-matrix.toml",
    "design-system/semantic-states.toml",
    "design-system/fixtures/languages/review.md",
)


def sync(checkout, check):
    def git(*args):
        return subprocess.check_output(["git", "-C", checkout, *args])

    ref = f"refs/tags/{RELEASE}"
    tree = git("rev-parse", f"{ref}^{{tree}}").decode().strip()
    if tree != TREE:
        raise ValueError(f"unexpected Sage Midnight tree for {RELEASE}: {tree}")

    def read(path):
        return git("show", f"{ref}:{path}")

    stale = []
    for name in FILES:
        path, data = ROOT / name, read(name)
        if check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    if check:
        # The native build adds adapter usage and Git state metadata to tokens.
        for filename in ("colors.json", "tokens.json"):
            name = "design-system/generated/" + filename
            expected = json.loads(read(name))
            actual = json.loads((ROOT / name).read_bytes())
            if filename == "tokens.json":
                actual.pop("git_states")
                for token in actual["presentation"].values():
                    token.pop("consumers")
            if actual != expected:
                stale.append(name)
        if stale:
            raise ValueError("Sage Midnight drift: " + ", ".join(stale))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sage-midnight", type=Path, help="local checkout containing the release tag")
    parser.add_argument("--check", action="store_true", help="verify inputs and generated output without writing")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        checkout = args.sage_midnight
        if checkout is None:
            checkout = Path(tmp) / "sage-midnight"
            subprocess.run(["git", "clone", "--quiet", "--branch", RELEASE, "--depth=1",
                            "--no-checkout", REPOSITORY, checkout], check=True)
        try:
            sync(checkout, args.check)
        except ValueError as error:
            parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
