#!/usr/bin/env python3
"""Configure Zellij's setup state and grants for dotfiles-managed plugins."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile


MANAGED_PERMISSIONS = {
    ".config/zellij/plugins/lane-status.wasm": (
        "ReadApplicationState", "RunCommands", "ChangeApplicationState", "WriteToStdin",
        "Reconfigure", "MessageAndLaunchOtherPlugins", "ReadCliPipes",
    ),
    ".local/share/zellij/plugins/pane-navigation.wasm": (
        "ReadApplicationState", "ChangeApplicationState", "WriteToStdin", "Reconfigure",
    ),
    ".local/share/zellij/plugins/command-prompt.wasm": (
        "ReadApplicationState", "ChangeApplicationState", "OpenTerminalsOrPlugins",
        "RunActionsAsUser", "Reconfigure", "MessageAndLaunchOtherPlugins", "FullHdAccess",
    ),
    ".local/share/zellij/plugins/copy-hop.wasm": (
        "Reconfigure", "ReadPaneContents", "ChangeApplicationState", "InterceptInput",
        "ReadApplicationState", "ReadCliPipes",
    ),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("--permissions-only", action="store_true")
    args = parser.parse_args()
    setup_home = args.home
    configure_plugin_permissions(setup_home)
    if args.permissions_only:
        return
    if sys.platform == "darwin":
        data_dir = setup_home / "Library/Application Support/org.Zellij-Contributors.Zellij"
    else:
        data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
        if not data_home.is_absolute():
            data_home = setup_home / ".local/share"
        data_dir = data_home / "zellij"
    path = data_dir / "desktop_integration.json"
    try:
        state = json.loads(path.read_text())
    except FileNotFoundError:
        state = {}
    flags = state.setdefault("flags", [])
    if not isinstance(flags, list):
        raise ValueError(f"Expected a flag list in {path}")
    if "SetupApproved" in flags or "SetupNeverShow" in flags:
        return
    # Upstream's native "never show again" choice; retain all desktop settings.
    flags.append("SetupNeverShow")
    data_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".desktop-integration-", dir=data_dir)
    try:
        with os.fdopen(descriptor, "w") as output:
            json.dump(state, output)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def permission_nodes(contents, path):
    """Read the native cache's name/block/name-list shape; reject unknown syntax."""
    token = re.compile(r'[ \t\r]+|//[^\n]*|/\*|"(?:[^"\\\n]|\\["\\/bfnrt])*"|'
                       r'[^\s\x00-\x1f\\/"(){}<>;\[\]=,\ufeff]+|[{};\n]')
    tokens = []
    offset = 0

    def invalid():
        return ValueError(f"Invalid or unsupported permission cache {path}; left unchanged")

    def identifier(value):
        if value.startswith('"'):
            try:
                return json.loads(value)
            except ValueError as error:
                raise invalid() from error
        if value in ("true", "false", "null") or value[0].isnumeric():
            raise invalid()
        return value

    while offset < len(contents):
        match = token.match(contents, offset)
        if not match:
            raise invalid()
        value = match[0]
        offset = match.end()
        if value == "/*":
            depth = 1
            for delimiter in re.finditer(r"/\*|\*/", contents[offset:]):
                depth += 1 if delimiter[0] == "/*" else -1
                if depth == 0:
                    offset += delimiter.end()
                    break
            else:
                raise invalid()
        elif value == "\n" or not (value.isspace() or value.startswith("//")):
            tokens.append(value)
    nodes = {}
    index = 0
    while index < len(tokens):
        if tokens[index] == "\n":
            index += 1
            continue
        if tokens[index] in ("{", "}", ";") or tokens[index + 1:index + 2] != ["{"]:
            raise invalid()
        name = identifier(tokens[index])
        index += 2
        permissions = set()
        while index < len(tokens) and tokens[index] != "}":
            if tokens[index] == "\n":
                index += 1
                continue
            permission = identifier(tokens[index])
            if permission in ("true", "false", "null") or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", permission):
                raise invalid()
            permissions.add(permission)
            index += 1
            if tokens[index:index + 1] not in ([";"], ["\n"]):
                raise invalid()
            index += 1
        if index == len(tokens):
            raise invalid()
        index += 1
        if index < len(tokens) and tokens[index] not in (";", "\n"):
            raise invalid()
        if tokens[index:index + 1] == [";"]:
            index += 1
        nodes[name] = permissions
    return nodes


def configure_plugin_permissions(setup_home):
    if sys.platform == "darwin":
        cache = setup_home / "Library/Caches/org.Zellij-Contributors.Zellij"
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME", ""))
        if not cache.is_absolute():
            cache = setup_home / ".cache"
        cache /= "zellij"
    path = cache / "permissions.kdl"
    cache.mkdir(parents=True, exist_ok=True)
    # Share the runtime's stable sibling lock, then read its latest grants.
    # Locking the replaced permissions.kdl inode would not protect native writers.
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            existing = path.read_text()
        except FileNotFoundError:
            existing = ""
        nodes = permission_nodes(existing, path)
        entries = []
        # These are the repository's installed paths, not arbitrary configured URLs.
        # Zellij's built-in plugins already receive their requested permissions.
        for relative, required in MANAGED_PERMISSIONS.items():
            plugin = str(setup_home / relative)
            granted = nodes.get(plugin, set())
            if granted.issuperset(required):
                continue
            name = json.dumps(plugin, ensure_ascii=False)
            permissions = "".join(f"    {value}\n" for value in sorted(granted | set(required)))
            entries.append(f"{name} {{\n{permissions}}}\n")
        if not entries:
            return
        descriptor, temporary = tempfile.mkstemp(prefix=".plugin-permissions-", dir=cache)
        try:
            with os.fdopen(descriptor, "w") as output:
                output.write(existing)
                if existing and not existing.endswith("\n"):
                    output.write("\n")
                output.write("".join(entries))
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"zellij-config: {error}")
