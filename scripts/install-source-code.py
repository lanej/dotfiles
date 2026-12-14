#!/usr/bin/env python3
"""Link the Source Code checkout and expose its Project Update status."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from installer_errors import describe_error
import sys

from dotfiles_project_config import project_installation
from project_update_runner import ensure_checkout, remote_for


ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ("source-code", "repo-bootstrap")


def link_commands(source, home):
    subprocess.run(["bash", str(ROOT / "scripts/make/config.sh"), "source-code-config",
                    str(ROOT), str(home), "", "", str(source)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "configure", "build", "status", "inventory",
                                           "checkpoint", "restart", "restore", "verify"))
    action = parser.parse_args().action
    home = Path.home()
    if action in ("install", "configure"):
        project, build = project_installation("source-code", "workstation")
        source = project["path"]
        if action == "install":
            ensure_checkout(source, project)
            remote_for(source, project)
            subprocess.run(build, check=True)
        else:
            if source.is_dir():
                remote_for(source, project)
            link_commands(source, home)
        return 0

    source = Path.cwd()
    if action == "build":
        link_commands(source, home)
        return 0

    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    commands = home / ".local/bin"
    expected = {name: source / "bin" / name for name in COMMANDS}
    expected["source-code-worktree-hook"] = ROOT / "bin/source-code-worktree-hook"
    ready = all((link := commands / name).is_symlink() and link.resolve() == target
                and target.is_file() and os.access(target, os.X_OK) for name, target in expected.items())
    hooks = home / ".config/dotfiles/source-code.gitconfig"
    if ready:
        hook = subprocess.run(["git", "config", "--file", str(hooks), "--bool", "--get",
                               "hook.source-code-worktree.enabled"], text=True, capture_output=True)
        ready = hook.returncode == 0 and hook.stdout.strip() == "true"
    installed = revision if ready else None
    if action == "status":
        print(json.dumps({"installed_revision": installed, "selected_revision": revision,
                          "running_revision": None}))
        return 0
    print(json.dumps({"schema_version": 1, "targets": [{
        "target": "local", "expected_identity": revision, "running_identity": installed,
        "ready": ready, "process": None, "sessions": [],
        "reason": ("Source Code commands and worktree hook are linked" if ready
                   else "Build Source Code to link its commands and worktree hook"),
    }]}))
    return 0 if ready or action == "inventory" else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"source-code: {describe_error(error)}")
