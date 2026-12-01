#!/usr/bin/env python3
"""Build the curated Zellij runtime as an immutable installation."""

import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


def main():
    revision, toolchain, host, patch = sys.argv[1:]
    patch_bytes = Path(patch).read_bytes()
    patch_digest = hashlib.sha256(patch_bytes).hexdigest()
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "dotfiles/zellij"
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "activation-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        source = Path.home() / "src/zellij"
        exists = subprocess.run(["git", "-C", str(source), "cat-file", "-e", revision + "^{commit}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if not exists:
            source = cache / "sources.git"
            if not source.exists():
                subprocess.run(["git", "clone", "--bare", "--filter=blob:none",
                                "https://github.com/lanej/zellij.git", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "fetch", "--no-tags", "origin", revision], check=True)
        with tempfile.TemporaryDirectory(prefix="activation-build-", dir=cache) as temporary:
            work = Path(temporary)
            exported = work / "source"
            exported.mkdir()
            archive = work / "source.tar"
            with archive.open("wb") as output:
                subprocess.run(["git", "-C", str(source), "archive", revision],
                               stdout=output, check=True)
            with tarfile.open(archive) as content:
                content.extractall(exported, filter="data")
            subprocess.run(["git", "apply", "--whitespace=error", "-"], input=patch_bytes,
                           cwd=exported, check=True)
            stage = work / "installed"
            target = cache / "target" / f"{revision}-{patch_digest}"
            environment = {**os.environ, "CARGO_TARGET_DIR": str(target)}
            environment.pop("ZELLIJ_ACTIVATION_BUILD_ID", None)
            cargo = ["rustup", "run", toolchain, "cargo"]
            subprocess.run([*cargo, "build", "--locked", "--release", "--target", "wasm32-wasip1",
                            "-p", "bars"], cwd=exported, env=environment, check=True)
            shutil.copyfile(target / "wasm32-wasip1/release/bars.wasm",
                            exported / "zellij-utils/assets/plugins/bars.wasm")
            subprocess.run([*cargo, "install", "--path", str(exported),
                            "--locked", "--root", str(stage), "--target", host,
                            "--no-default-features",
                            "--features", "plugins_from_target,vendored_curl,web_server_capability",
                            "--bin", "zellij"], env=environment, check=True)
            helper = Path(__file__).with_name("zellij-artifacts.py")
            subprocess.run([sys.executable, str(helper), "runtime", str(stage / "bin/zellij"),
                            revision, toolchain, host, patch_digest], check=True)


if __name__ == "__main__":
    main()
