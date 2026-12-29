"""Private, durable results for detached workstation updates."""

import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import uuid

HISTORY_SECONDS = 7 * 24 * 60 * 60


def private_directory(path, *, create=True):
    path = Path(path)
    if create:
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError(f"Operation directory must be private and owned: {path}")
    return path


def state_root():
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return private_directory(root / "dotfiles/project-update")


def history_root():
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "dotfiles/project-update/history"


def catalog_lock():
    return acquire(state_root() / ".catalog.lock", blocking=True)


def operation_path(run_id):
    try:
        if str(uuid.UUID(run_id)) != run_id:
            raise ValueError()
    except (ValueError, AttributeError) as error:
        raise ValueError("RUN_ID must be a complete operation UUID") from error
    path = state_root() / run_id
    if path.exists() or path.is_symlink():
        return private_directory(path)
    history = history_root()
    if history.exists():
        private_directory(history)
        path = history / run_id
        if path.exists() or path.is_symlink():
            private_directory(path)
            if time.time() - path.stat().st_mtime <= HISTORY_SECONDS:
                return path
    raise ValueError(f"Unknown or expired update operation: {run_id}")


def read_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError(f"Operation file must be private and owned: {path}")
        return json.load(stream)


def write_json(path, value):
    private_directory(path.parent)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".result-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def acquire(path, private=True, blocking=False, shared=False):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or (private and info.st_mode & 0o077)):
            raise ValueError(f"Operation lock must be private and owned: {path}")
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (0 if blocking else fcntl.LOCK_NB))
    except BaseException:
        os.close(fd)
        raise
    return os.fdopen(fd, "w")


def interrupted_result(directory):
    state = read_json(directory / "progress.json")
    rows = state["results"]
    for row in rows:
        if row["outcome"] == "ok":
            row.update(outcome="incomplete", reason="coordinator-exited-before-verification")
        row["recovery_path"] = str(directory)
    return {"exit_code": 3, "results": rows}


def wait_result(directory, on_progress=None):
    """Resolve the UUID again after retirement, never recreate a moved lock."""
    while True:
        snapshot = None
        with catalog_lock():
            directory = operation_path(directory.name)
            if directory.parent == history_root():
                return read_json(directory / "result.json"), directory
            try:
                with acquire(directory / "coordinator.lock"):
                    if (directory / "result.json").exists():
                        return read_json(directory / "result.json"), directory
                    return interrupted_result(directory), directory
            except BlockingIOError:
                if on_progress is not None:
                    try:
                        snapshot = read_json(directory / "progress.json")
                    except FileNotFoundError:
                        pass
        if snapshot is not None:
            on_progress(snapshot)
        time.sleep(0.1)
