#!/usr/bin/env python3
"""Install and run the user-level Mermaid CLI theme adapter."""
import json
import os
from pathlib import Path
import tempfile
import sys

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "mermaid"
BIN = HOME / ".local/bin"
PREFIX = HOME / ".local/share/mermaid-cli"
WRAPPER = BIN / "mmdc"


def fail(message):
    raise SystemExit(message)


def install(root):
    CONFIG.mkdir(parents=True, exist_ok=True)
    BIN.mkdir(parents=True, exist_ok=True)
    theme = CONFIG / "config.json"
    source = root / "design-system/generated/sage-midnight.mermaid.json"
    if not theme.exists() and not theme.is_symlink():
        theme.symlink_to(source)
    if WRAPPER.is_symlink():
        target = WRAPPER.resolve()
        # Preserve the old npm launcher without moving its package.
        if target != HOME / ".local/lib/node_modules/@mermaid-js/mermaid-cli/src/cli.js":
            fail(f"Refusing to replace unmanaged launcher: {WRAPPER}")
        legacy = CONFIG / "upstream"
        if not legacy.exists() and not legacy.is_symlink():
            legacy.symlink_to(target)
    elif WRAPPER.exists() and not WRAPPER.read_bytes().startswith(b'#!/usr/bin/env python3\n"""Install and run the user-level Mermaid CLI theme adapter.'):
        fail(f"Refusing to replace unmanaged launcher: {WRAPPER}")
    with tempfile.NamedTemporaryFile(dir=BIN, delete=False) as stream:
        stage = Path(stream.name)
        stream.write(Path(__file__).read_bytes())
    try:
        stage.chmod(0o755)
        stage.replace(WRAPPER)
    finally:
        stage.unlink(missing_ok=True)


def upstream():
    candidates = [PREFIX / "bin/mmdc", CONFIG / "upstream"]
    candidates.extend(Path(p or ".") / "mmdc" for p in os.get_exec_path())
    for candidate in candidates:
        if candidate.resolve() != Path(__file__).resolve() and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    fail("Mermaid CLI is not installed; run make install.")


def options(args):
    config = None
    explicit_theme = False
    background = False
    values = iter(args)
    for arg in values:
        if arg == "--":
            break
        if arg in ("-c", "--configFile"):
            config = next(values, None)
            if config is None:
                return args
        elif arg.startswith("--configFile="):
            config = arg.split("=", 1)[1]
        elif arg.startswith("-c") and not arg.startswith("--"):
            config = arg[2:]
        elif arg in ("-t", "--theme") or arg.startswith(("--theme=", "-t")):
            explicit_theme = True
            if arg in ("-t", "--theme"):
                next(values, None)
        elif arg in ("-b", "--backgroundColor") or arg.startswith(("--backgroundColor=", "-b")):
            background = True
            if arg in ("-b", "--backgroundColor"):
                next(values, None)
        elif arg in ("-i", "--input", "-o", "--output", "-p", "--puppeteerConfigFile", "-C", "--cssFile", "-w", "--width", "-H", "--height", "-s", "--scale", "-e", "--outputFormat", "-I", "--iconPacks", "--iconPacksNamesAndUrls"):
            next(values, None)
    if any(arg in ("-h", "--help", "-V", "--version") for arg in args):
        return args
    extra = []
    if config is None and not explicit_theme:
        config = str(CONFIG / "config.json")
        extra.extend(["-c", config])
    if config is not None and not background and not explicit_theme:
        try:
            color = json.loads(Path(config).read_text()).get("themeVariables", {}).get("background")
        except (OSError, ValueError, AttributeError):
            color = None
        if isinstance(color, str) and color:
            extra.extend(["-b", color])
    return extra + args


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "mermaid-cli.py":
        install(Path(sys.argv[1]).resolve())
    else:
        executable = upstream()
        os.execv(executable, [str(executable), *options(sys.argv[1:])])
