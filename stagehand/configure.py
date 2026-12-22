"""Seed Stagehand settings or supply the missing archive default in place."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile


def unique_fields(pairs):
    # Stagehand decodes fields case-insensitively. Ambiguous settings could hide an opt-out.
    if len({key.lower() for key, _ in pairs}) != len(pairs):
        raise ValueError("Duplicate Stagehand settings")
    return dict(pairs)


def upgrade(path, info, enabled):
    original = path.read_bytes()
    settings = json.loads(original, object_pairs_hook=unique_fields)
    if not isinstance(settings, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    key = next((k for k in settings if k.lower() == "archive_cleanup"), "archive_cleanup")
    archive = settings.setdefault(key, {})
    if not isinstance(archive, dict) or any(k.lower() == "enabled" for k in archive):
        return
    archive["enabled"] = enabled
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write((json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode())
            output.flush()
            os.fchmod(output.fileno(), stat.S_IMODE(info.st_mode))
            if not os.path.samestat(path.lstat(), info) or path.read_bytes() != original:
                raise ValueError(f"Settings changed during configuration: {path}")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def configure(root):
    defaults = Path(__file__).with_name("config.json").read_bytes()
    current = root / "stagehand/config.json"
    legacy = root / "worktree-manager/config.json"
    for path in (current, legacy):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        # Preserve user-managed links, including dangling ones, without shadowing them.
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            upgrade(path, info, json.loads(defaults)["archive_cleanup"]["enabled"])
        return

    current.parent.mkdir(parents=True, exist_ok=True)
    with current.open("xb") as output:
        output.write(defaults)


if __name__ == "__main__":
    try:
        configure(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot configure Stagehand: {error}")
