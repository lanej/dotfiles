#!/usr/bin/env python3
"""Check the first screen of the installed git bp alias in an 80×16 terminal."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("native", ROOT / "scripts/test-theme-native.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def check(work):
    env = native.native_environment(work, [])
    home = Path(env["HOME"])
    (home / ".files").symlink_to(ROOT)
    (home / ".gitconfig").write_text(f'[include]\npath = "{ROOT}/git/gitconfig"\n')
    # The real alias starts a Bash login shell. Retain the pinned fixture tools there.
    env["PICKER_TEST_PATH"] = os.pathsep.join((str(ROOT / "bin"), env["PATH"]))
    (home / ".bash_profile").write_text('export PATH="$PICKER_TEST_PATH"\n'
                                       '. "$HOME/.files/sh/functions"\n. "$HOME/.files/sh/interactive/git.sh"\n')
    for tool in ("fzf", "lumis"):
        if not shutil.which(tool, path=env["PATH"]):
            raise RuntimeError(f"{tool} is required for the live picker fixture")
    repo = home / "fixture"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, check=True)

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.test")
    file = repo / "parcel.py"
    file.write_text('def state():\n    return "waiting"\n')
    git("add", ".")
    git("commit", "-qm", "Initial parcel state")
    for branch in ("scan-next", "scan-retry", "scan-test"):
        git("branch", branch)
    git("switch", "-qc", "scan")
    file.write_text('def state():\n    return "ready"\n')
    git("commit", "-qam", "Update parcel state")
    git("switch", "-q", "main")

    command = ["zsh", "-fc", 'source "$DOTFILES_THEME_DIR/shell.sh"; '
               'source "$HOME/.files/zsh/fzf-options.zsh"; exec git -C "$HOME/fixture" bp']
    expected = ("Switch branch > scan", "scan-next", "scan-retry", "scan-test", 'return "waiting"', 'return "ready"')
    rows = native.terminal(command, env, lambda screen: all(
        token in "\n".join(screen.display) for token in expected
    ), columns=80, lines=16, capture_lines=16, raw_path=work / "picker.ansi",
       input_when=lambda screen: "Switch branch" in "\n".join(screen.display), input_bytes=b"scan")

    def colors(token, row_text, attribute):
        for row in rows:
            text = "".join(cell["data"] for cell in row)
            if row_text in text:
                start = text.index(token)
                return {cell[attribute] for cell in row[start:start + len(token)]}
        raise AssertionError(f"Missing {row_text!r} in the captured terminal")

    roles = json.loads((native.GENERATED / "colors.json").read_text())["roles"]
    for token, row_text, attr, role in [
        ("parcel.py", "parcel.py", "fg", "heading"),
        ("scan", "scan-retry", "fg", "match"),
        ("return", 'return "ready"', "fg", "syntax.exit"),
        ("ready", 'return "ready"', "bg", "diff.add.emph.bg"),
        ("waiting", 'return "waiting"', "bg", "diff.delete.emph.bg"),
        ('return', 'return "ready"', "bg", "diff.add.bg"),
        ('return', 'return "waiting"', "bg", "diff.delete.bg"),
    ]:
        observed = colors(token, row_text, attr)
        assert observed == {roles[role][1:].lower()}, (row_text, role, observed)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="git-picker-screen-") as directory:
        check(Path(directory))
    print("PASS: git bp shows the branch choices and both sides of the replacement at 80×16.")
