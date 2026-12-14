"""Retire the managed compatibility launcher after installing Publisher."""

import os
from pathlib import Path
import plistlib
import re
import shlex


def retire_legacy_launcher(home):
    home = Path(home)
    legacy = home / ".local/bin/octo-manager"
    if not legacy.exists() and not legacy.is_symlink():
        return
    canonical = home / ".local/bin/publisher"
    if not canonical.is_file() or not os.access(canonical, os.X_OK):
        raise ValueError("Install the Publisher launcher before retiring its compatibility command")
    if legacy.is_symlink():
        managed = legacy.resolve() == canonical.resolve()
    else:
        lines = legacy.read_text().splitlines() if legacy.is_file() else []
        managed = (len(lines) == 2 and lines[0] == "#!/bin/sh"
                   and shlex.split(lines[1]) == ["exec", str(canonical), "$@"])
    if not managed:
        raise ValueError(f"Preserve unrecognized compatibility launcher: {legacy}")
    config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    unit = config / "systemd/user/octo-manager.service"
    definitions = [unit, home / "Library/LaunchAgents/com.lanej.octo-manager.plist",
                   *unit.with_name(unit.name + ".d").glob("*.conf")]
    references = (str(legacy), "$HOME/.local/bin/octo-manager", "${HOME}/.local/bin/octo-manager")
    for definition in definitions:
        if not definition.is_file():
            continue
        if definition.suffix == ".plist":
            service = plistlib.loads(definition.read_bytes())
            commands = [service.get("Program", ""), *service.get("ProgramArguments", [])]
            text = " ".join(commands)
        else:
            text = definition.read_text().replace("\\\n", "")
            commands = [command.lstrip(" \t-+!:@") for line in text.splitlines()
                        for key, separator, command in [line.partition("=")]
                        if separator and key.strip() in {"ExecStart", "ExecStartPre", "ExecStartPost",
                                                        "ExecReload", "ExecStop", "ExecStopPost"}]
        if (any(value in text for value in references)
                or any(re.search(r"(?<![\w/.-])octo-manager(?![\w/.-])", command) for command in commands)):
            raise ValueError(f"Update the service command to Publisher before retiring its compatibility launcher: {definition}")
    legacy.unlink()
