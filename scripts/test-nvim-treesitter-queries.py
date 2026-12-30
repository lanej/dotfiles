#!/usr/bin/env python3
"""Compile repository-managed queries against the locked editor parser installer."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    for executable in ("nvim", "tree-sitter", "git", "cc"):
        if not shutil.which(executable):
            raise SystemExit(f"Install {executable} before running the Tree-sitter query check.")
    revision = json.loads((ROOT / "nvim/lazy-lock.json").read_text())["nvim-treesitter"]["commit"]
    with tempfile.TemporaryDirectory(prefix="nvim-queries-") as temporary:
        work = Path(temporary)
        config = work / "config/nvim"
        shutil.copytree(ROOT / "nvim", config,
                        ignore=shutil.ignore_patterns("src", "parser.so", "__pycache__"))
        plugin = work / "nvim-treesitter"
        subprocess.run(["git", "init", "-q", str(plugin)], check=True)
        subprocess.run(["git", "-C", str(plugin), "fetch", "-q", "--depth=1",
                        "https://github.com/nvim-treesitter/nvim-treesitter", revision], check=True)
        subprocess.run(["git", "-C", str(plugin), "checkout", "-q", "--detach", revision], check=True)
        env = dict(os.environ, HOME=str(work), NVIM_QUERY_CONFIG=str(config), NVIM_QUERY_PLUGIN=str(plugin),
                   DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"))
        for kind in ("CONFIG", "DATA", "STATE", "CACHE"):
            env[f"XDG_{kind}_HOME"] = str(work / kind.lower())
        for name in ("NVIM", "NVIM_LISTEN_ADDRESS", "NVIM_APPNAME"):
            env.pop(name, None)
        command = ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l",
                   str(config / "tests/treesitter-queries.lua")]
        subprocess.run(command, cwd=ROOT, env=env, check=True, timeout=360)

        # Prove the gate rejects an invalid managed query, not merely missing tools.
        query = config / "queries/vim/highlights.scm"
        original = query.read_bytes()
        try:
            query.write_bytes(original + b"\n(dotfiles_invalid_query_node) @keyword\n")
            result = subprocess.run(command, cwd=ROOT, env=env, text=True,
                                    capture_output=True, timeout=60)
            diagnostic = result.stdout + result.stderr
            assert result.returncode != 0, "Invalid query unexpectedly passed"
            assert "vim/highlights" in diagnostic and "dotfiles_invalid_query_node" in diagnostic, diagnostic
            print("PASS: invalid Vim query rejected with language, query and node diagnostics")
        finally:
            query.write_bytes(original)


if __name__ == "__main__":
    main()
