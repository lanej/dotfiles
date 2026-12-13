#!/usr/bin/env python3
"""Install locked Markdown plugins and language parsers for native theme review."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def checkout(url, revision, path):
    if not (path / ".git").is_dir():
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "fetch", "-q", "--depth=1", url, revision], check=True)
    subprocess.run(["git", "-C", str(path), "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)
    return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    locks = json.loads((ROOT / "nvim/lazy-lock.json").read_text())
    plugins = {
        "nvim-treesitter": "nvim-treesitter/nvim-treesitter",
        "markview.nvim": "OXY2DEV/markview.nvim",
    }
    manifest = {"plugins": {}, "parsers": {}}
    for name, repository in plugins.items():
        path = destination / "plugins" / name
        manifest["plugins"][name] = checkout(
            "https://github.com/" + repository, locks[name]["commit"], path)
    treesitter = destination / "plugins/nvim-treesitter"
    site = destination / "site"
    (site / "parser").mkdir(parents=True, exist_ok=True)
    shutil.copytree(treesitter / "runtime/queries", site / "queries", dirs_exist_ok=True)
    # Read the parser revisions from the locked plugin itself; do not maintain
    # another set of grammar versions independent of the editor configuration.
    with tempfile.TemporaryDirectory(prefix="theme-parsers-") as directory:
        spec = Path(directory) / "parsers.json"
        script = Path(directory) / "parsers.lua"
        script.write_text(
            "vim.opt.runtimepath:prepend(" + json.dumps(str(treesitter)) + ")\n"
            "vim.fn.writefile({vim.json.encode(require('nvim-treesitter.parsers'))}, "
            + json.dumps(str(spec)) + ")\n")
        subprocess.run(["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n",
                        "-c", "luafile " + str(script), "-c", "qa!"], check=True)
        definitions = json.loads(spec.read_text())
    languages = set(tomllib.loads((ROOT / "design-system/native-review-contract.toml").read_text())["languages"])
    languages.update(tomllib.loads((ROOT / "design-system/syntax-cases.toml").read_text())["languages"])
    languages.update({"markdown_inline", "javascript", "tsx", "c", "cpp", "zsh"})
    revisions = {}
    for language in sorted(languages):
        info = definitions[language]["install_info"]
        key = (info["url"], info["revision"])
        path = destination / "sources" / (info["url"].rsplit("/", 1)[-1] + "-" + info["revision"])
        if key not in revisions:
            revisions[key] = checkout(info["url"], info["revision"], path)
        source = path / info.get("location", "") / "src"
        files = [source / "parser.c"]
        if (source / "scanner.c").is_file():
            files.append(source / "scanner.c")
        if (source / "scanner.cc").is_file() or not files[0].is_file():
            raise RuntimeError(f"{language}: locked parser needs a different build recipe")
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-I", str(source),
                        *map(str, files), "-o", str(site / "parser" / (language + ".so"))], check=True)
        manifest["parsers"][language] = {"url": info["url"], "commit": revisions[key]}
        print("INSTALLED", language, revisions[key], flush=True)
    (site / "theme-parser-lock.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("Tree-sitter runtime:", site)
    print("Markview plugin:", destination / "plugins/markview.nvim")


if __name__ == "__main__":
    main()
