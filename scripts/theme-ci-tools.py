#!/usr/bin/env python3
"""Install pinned native fixture tools into a disposable CI directory."""

import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--tools", nargs="+", help="Install only these binaries and skip editor plugin setup.")
    args = parser.parse_args()
    destination = args.destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    system, machine = platform.system(), platform.machine()
    targets = {("Linux", "x86_64"): ("x86_64-unknown-linux-gnu", "linux_amd64", "Linux_x86_64", "linux-x86_64"), ("Darwin", "arm64"): ("aarch64-apple-darwin", "darwin_arm64", "Darwin_arm64", "macos-arm64"), ("Darwin", "x86_64"): ("x86_64-apple-darwin", "darwin_amd64", "Darwin_x86_64", "macos-x86_64")}
    triple, fzf_platform, glow_platform, nvim_platform = targets[system, machine]
    catalog = {name: json.loads((ROOT / f"bootstrap/ci/{name}.json").read_text())
               for name in ("atuin", "skim", "ripgrep", "shfmt", "fzf")}
    atuin_version = catalog["atuin"]["version"]
    skim_version = catalog["skim"]["version"]
    ripgrep_version = catalog["ripgrep"]["version"]
    fzf_version = catalog["fzf"]["version"]
    musl_triple = triple.replace("-gnu", "-musl")
    releases = [
        ("atuinsh/atuin", f"v{atuin_version}", f"atuin-{triple}.tar.gz", "atuin"),
        ("sharkdp/bat", "v0.26.1", f"bat-v0.26.1-{triple}.tar.gz", "bat"),
        ("dandavison/delta", "0.20.1", f"delta-0.20.1-{triple}.tar.gz", "delta"),
        ("ClementTsang/bottom", "0.15.0", f"bottom_{triple}.tar.gz", "btm"),
        ("charmbracelet/glow", "v3.0.0", f"glow_3.0.0_{glow_platform}.tar.gz", "glow"),
        ("junegunn/fzf", f"v{fzf_version}", f"fzf-{fzf_version}-{fzf_platform}.tar.gz", "fzf"),
        ("BurntSushi/ripgrep", ripgrep_version, f"ripgrep-{ripgrep_version}-{musl_triple}.tar.gz", "rg"),
        ("skim-rs/skim", f"v{skim_version}", f"skim-{musl_triple}.tgz", "sk"),
        ("neovim/neovim", "v0.12.6", f"nvim-{nvim_platform}.tar.gz", "nvim"),
        ("starship/starship", "v1.27.0", f"starship-{triple}.tar.gz", "starship"),
    ]
    if args.tools:
        unknown = set(args.tools) - {release[3] for release in releases} - {"shfmt"}
        if unknown:
            parser.error("unknown tools: " + ", ".join(sorted(unknown)))
        releases = [release for release in releases if release[3] in args.tools]
    binaries = destination / "bin"
    binaries.mkdir(exist_ok=True)
    for repo, tag, asset, executable in releases:
        with tempfile.TemporaryDirectory(prefix="download-", dir=destination) as directory:
            work = Path(directory)
            archive = work / "release.tar.gz"
            urllib.request.urlretrieve(f"https://github.com/{repo}/releases/download/{tag}/{asset}", archive)
            with tarfile.open(archive) as package:
                package.extractall(work, filter="data")
            if executable == "nvim":
                installation = destination / "neovim"
                shutil.copytree(work / f"nvim-{nvim_platform}", installation, dirs_exist_ok=True)
                (binaries / "nvim").symlink_to(installation / "bin/nvim")
            else:
                binary = next(p for p in work.rglob(executable) if p.is_file())
                shutil.copy2(binary, binaries / executable)
                (binaries / executable).chmod(0o755)
    if not args.tools or "shfmt" in args.tools:
        shfmt_tag = "v" + catalog["shfmt"]["version"]
        shfmt = binaries / "shfmt"
        urllib.request.urlretrieve(
            f"https://github.com/mvdan/sh/releases/download/{shfmt_tag}/shfmt_{shfmt_tag}_{fzf_platform}", shfmt)
        shfmt.chmod(0o755)
    if args.tools:
        return
    locks = json.loads((ROOT / "nvim/lazy-lock.json").read_text())
    for plugin, repo in {"gitsigns.nvim": "lewis6991/gitsigns.nvim", "lualine.nvim": "nvim-lualine/lualine.nvim", "fzf-lua": "ibhagwan/fzf-lua"}.items():
        path = destination / "plugins" / plugin
        path.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        subprocess.run(["git", "-C", str(path), "fetch", "-q", "--depth=1", f"https://github.com/{repo}", locks[plugin]["commit"]], check=True)
        subprocess.run(["git", "-C", str(path), "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)


if __name__ == "__main__":
    main()
