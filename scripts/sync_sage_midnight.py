#!/usr/bin/env python3
"""Vendor Headland release assets and renderers for offline builds."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/lanej/sage-midnight.git"
RELEASE = "v0.3.0"
# Verify the entire release tree before copying executable source.
TREE = "8baff2c47e26c2b2d6fb436b407331fccbf1415f"
FILES = (
    "scripts/sage_core.py",
    "scripts/sage_native.py",
    "design-system/palette-glyphs.toml",
    "scripts/theme_palette_variants.py",
    "scripts/theme_semantic_matrix.py",
    "design-system/themes/sage.toml",
    "design-system/tokens.toml",
    "design-system/components.toml",
    "design-system/semantic-matrix.toml",
    "design-system/semantic-states.toml",
    "design-system/fixtures/languages/review.md",
    *(f"design-system/adapters/{name}.toml" for name in (
        "atuin", "btop", "xresources", "eza", "pi", "lumis", "fuzzy", "jq",
        "neovim", "zellij", "glow", "syntax", "claude-code", "mermaid", "chrome",
    )),
)


def sync(checkout, check):
    def git(*args):
        return subprocess.check_output(["git", "-C", checkout, *args])

    ref = f"refs/tags/{RELEASE}"
    tree = git("rev-parse", f"{ref}^{{tree}}").decode().strip()
    if tree != TREE:
        raise ValueError(f"unexpected Headland tree for {RELEASE}: {tree}")

    def read(path):
        return git("show", f"{ref}:{path}")

    # Use the released artifacts for the default profile. The vendored renderer
    # remains available for isolated custom presets and native regression tests.
    compatibility = "design-system/generated/compat/dotfiles/"
    native = git("ls-tree", "-r", "--name-only", ref, compatibility).decode().splitlines()
    if not native:
        raise ValueError("release has no native compatibility artifacts")
    destinations = {name: name for name in FILES}
    destinations["design-system/generated/colors.json"] = "design-system/generated/colors.json"
    for name in native:
        relative = name.removeprefix(compatibility)
        if relative != "jq-colors.txt":  # the local shell wrapper embeds this option
            destinations[name] = "design-system/generated/" + relative

    stale = []
    for name, destination in destinations.items():
        path, data = ROOT / destination, read(name)
        if check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(destination)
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
            raise ValueError("Headland drift: " + ", ".join(stale))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headland", "--sage-midnight", dest="sage_midnight", type=Path, help="local checkout containing the release tag")
    parser.add_argument("--check", action="store_true", help="verify pinned sources and prebuilt native artifacts without writing")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        checkout = args.sage_midnight
        if checkout is None:
            checkout = Path(tmp) / "headland"
            subprocess.run(["git", "clone", "--quiet", "--branch", RELEASE, "--depth=1",
                            "--no-checkout", REPOSITORY, checkout], check=True)
        try:
            sync(checkout, args.check)
        except ValueError as error:
            parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
