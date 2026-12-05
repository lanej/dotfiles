"""Run native Zsh parsing and the pinned semantic linter on the shell configuration."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTOSUGGESTIONS = Path("zsh/zsh-autosuggestions")
HIGHLIGHTING = Path("zsh/zsh-syntax-highlighting")


def main():
    if not (ROOT / AUTOSUGGESTIONS / "zsh-autosuggestions.zsh").is_file():
        sys.exit(f"Initialize the pinned plugin: git submodule update --init -- {AUTOSUGGESTIONS}")

    sources = [
        Path(name)
        for name in (
            "zsh/zlogin", "zsh/zlogout", "zsh/zshenv", "zsh/zshrc",
            "sh/alias", "sh/functions", "sh/profile", "bin/fix-ssh", ".env.template",
            "design-system/generated/shell.sh", "design-system/generated/shell-symbols.sh",
            "design-system/generated/zsh-prompt.sh", "share/z.sh",
        )
    ]
    for pattern in (
        "zsh/*.zsh", "zsh/interactive/*.zsh", "sh/interactive/*.sh",
        f"{HIGHLIGHTING}/*.zsh", f"{HIGHLIGHTING}/highlighters/*/*-highlighter.zsh",
        f"{AUTOSUGGESTIONS}/*.zsh",
    ):
        sources.extend(sorted(path.relative_to(ROOT) for path in ROOT.glob(pattern)))

    for path in sources:
        check = subprocess.run(
            ["zsh", "-f", "-n", "--", path], cwd=ROOT, stderr=subprocess.PIPE, text=True
        )
        # NO_EXEC can return 1 without a diagnostic for a valid final negated command.
        if check.stderr or check.returncode not in (0, 1):
            sys.exit(f"{path}: native Zsh check failed (exit {check.returncode})\n{check.stderr}")

    with (ROOT / "bootstrap/tools.toml").open("rb") as catalog:
        tool = tomllib.load(catalog)["tools"]["zsh-lint"]
    package = f"{tool['fallback']['package']}@v{tool['version']}"
    lint = subprocess.run(
        ["go", "run", package, "--format=json", *sources], cwd=ROOT, stdout=subprocess.PIPE, text=True
    )
    if not lint.stdout:
        sys.exit(lint.returncode or "zsh-lint returned no diagnostics document")
    diagnostics = json.loads(lint.stdout)["diagnostics"]
    blocking = [item for item in diagnostics if item["severity"] in ("warning", "error")]
    for item in blocking:
        start = item["range"]["start"]
        print(f"{item['file']}:{start['line']}:{start['column']}: {item['severity']} [{item['rule']}] {item['message']}")
    print(f"Checked {len(sources)} Zsh inputs: {len(blocking)} blocking findings, {len(diagnostics) - len(blocking)} advisories.")
    return lint.returncode


if __name__ == "__main__":
    sys.exit(main())
