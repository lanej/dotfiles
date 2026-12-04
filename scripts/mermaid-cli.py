#!/usr/bin/env python3
"""Install and run the user-level Mermaid CLI theme adapter."""
import json
import os
from pathlib import Path
import sys
import tempfile

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "mermaid/config.json"
WRAPPER = HOME / ".local/bin/mmdc"
MANAGED_CLI = HOME / ".local/share/mermaid-cli/bin/mmdc"
LEGACY_CLI = HOME / ".local/lib/node_modules/@mermaid-js/mermaid-cli/src/cli.js"
MARKER = b'#!/usr/bin/env python3\n"""Install and run the user-level Mermaid CLI theme adapter."""'


def is_launcher(path):
    try:
        with path.open("rb") as stream:
            return stream.read(len(MARKER)) == MARKER
    except PermissionError:
        return False


def install(root):
    if WRAPPER.is_symlink():
        npm_link = Path(os.path.abspath(WRAPPER.parent / WRAPPER.readlink())) == LEGACY_CLI
        if not npm_link:
            raise SystemExit(f"Refusing to replace unmanaged launcher: {WRAPPER}")
        MANAGED_CLI.parent.mkdir(parents=True, exist_ok=True)
        try:
            MANAGED_CLI.symlink_to(LEGACY_CLI)
        except FileExistsError:
            pass  # Bootstrap may already have activated a newer renderer.
    elif WRAPPER.exists() and not (WRAPPER.is_file() and is_launcher(WRAPPER)):
        raise SystemExit(f"Refusing to replace unmanaged launcher: {WRAPPER}")

    WRAPPER.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    try:
        CONFIG.symlink_to(root / "design-system/generated/sage-midnight.mermaid.json")
    except FileExistsError:
        pass  # Keep an existing user config, including a dangling symlink.

    with tempfile.NamedTemporaryFile(dir=WRAPPER.parent, delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(Path(__file__).read_bytes())
            stream.flush()
            stage.chmod(0o755)
            stage.replace(WRAPPER)
        finally:
            stage.unlink(missing_ok=True)


def upstream():
    candidates = [MANAGED_CLI]
    candidates.extend(Path(p or ".") / "mmdc" for p in os.get_exec_path())
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK) and not is_launcher(candidate):
            return candidate
    raise SystemExit("Mermaid CLI is not installed; run make install.")


# Mermaid CLI 12's value-taking options. Their values may themselves look like flags.
VALUE_OPTIONS = {
    "--size", "--input", "--output", "--artefacts", "--jobs", "--outputFormat",
    "--cssFile", "--svgId", "--scale", "--pdf-paper-format", "--puppeteerConfigFile",
    "--iconPacks", "--iconPacksNamesAndUrls",
}
SHORT_VALUE_OPTIONS = "ioajeCIsp"


def options(args):
    if not CONFIG.exists() and not CONFIG.is_symlink():
        return args
    background = False
    tokens = iter(args)
    for arg in tokens:
        if arg == "--":
            break
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            if name in ("--theme", "--configFile", "--help", "--version"):
                return args
            if name == "--backgroundColor":
                background = True
            if not equals and (name == "--backgroundColor" or name in VALUE_OPTIONS):
                next(tokens, None)
        elif arg.startswith("-"):
            # Commander permits combined short flags, such as -qtdefault.
            for index, flag in enumerate(arg[1:], start=1):
                if flag in "tchV":
                    return args
                if flag == "q":
                    continue
                if flag == "b":
                    background = True
                if index == len(arg) - 1 and (flag == "b" or flag in SHORT_VALUE_OPTIONS):
                    next(tokens, None)
                break

    extra = ["-c", str(CONFIG)]
    if not background and CONFIG.is_file():
        try:
            color = json.loads(CONFIG.read_text(encoding="utf-8")).get("themeVariables", {}).get("background")
        except (OSError, ValueError, AttributeError):
            color = None  # Let mmdc report its native config error.
        if isinstance(color, str) and color:
            extra.extend(["-b", color])
    return extra + args


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "mermaid-cli.py":
        install(Path(sys.argv[1]).resolve())
    else:
        executable = upstream()
        os.execv(executable, [str(executable), *options(sys.argv[1:])])
