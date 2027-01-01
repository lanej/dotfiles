"""Private, lazy Takumi worker client and optional npm resource discovery."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import time

SCRIPT = Path(__file__).with_name("preview-worker.mjs")
MAX_OUTPUT = 32 * 1024 * 1024
STARTUP_TIMEOUT = 2.0
REQUEST_TIMEOUT = 0.75


def file_identity(path):
    path = Path(path).resolve(strict=True)
    info = path.stat()
    return str(path), info.st_size, info.st_mtime_ns, info.st_ino


def npm_roots():
    # Bootstrap installs into ~/.local; a PATH-resolved global executable
    # also locates npm installations under nvm, Homebrew and CI prefixes.
    for name in ("markdown-it", "takumi"):
        executable = shutil.which(name)
        if executable:
            for parent in Path(executable).resolve().parents:
                if parent.name == "node_modules":
                    yield parent
    yield Path.home() / ".local/lib/node_modules"


def mono_font(root):
    return root / "@fontsource/geist-mono/files/geist-mono-latin-400-normal.woff2"


def markdown_font():
    return next((mono_font(root) for root in npm_roots() if mono_font(root).is_file()), None)


def worker_resources():
    if os.environ.get("DOTFILES_PREVIEW_WORKER") == "off":
        return None
    node = shutil.which("node")
    if not node:
        return None
    for root in npm_roots():
        core = root / "@takumi-rs/core/package.json"
        parser = root / "markdown-it/package.json"
        font = mono_font(root)
        if all(p.is_file() for p in (core, parser, font)):
            return node, root, font
    return None


def worker_identity(resources):
    node, root, font = resources
    return tuple(file_identity(p) for p in (
        node, SCRIPT, root / "@takumi-rs/core/package.json",
        root / "markdown-it/package.json", font,
    ))


def socket_path(resources):
    # macOS Unix sockets have a ~104-byte limit; use a short, private
    # per-user directory, while separating worktrees and cache namespaces.
    directory = Path("/tmp") / f"dotfiles-preview-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("preview worker directory must be private")
    key = hashlib.sha256(repr((worker_identity(resources),
                              os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))).encode()).hexdigest()[:24]
    return directory / (key + ".sock")


def connect(path, timeout):
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(path))
        return client
    except OSError:
        client.close()
        raise


def start(resources, path):
    deadline = time.monotonic() + STARTUP_TIMEOUT
    try:
        return connect(path, REQUEST_TIMEOUT)
    except OSError:
        pass
    # Serialize startup and stale-socket recovery. A killed preview releases
    # its lock automatically, while its detached worker may finish starting.
    lock = os.open(path.parent / "startup.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("preview worker startup busy")
                time.sleep(0.01)
        try:
            return connect(path, REQUEST_TIMEOUT)
        except (ConnectionRefusedError, FileNotFoundError):
            if path.exists():
                if not stat.S_ISSOCK(path.lstat().st_mode):
                    raise ValueError("not a worker socket")
                path.unlink()
        node, root, font = resources
        process = subprocess.Popen([node, str(SCRIPT), str(path), str(root), str(font)],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
        while time.monotonic() < deadline:
            try:
                return connect(path, REQUEST_TIMEOUT)
            except (ConnectionRefusedError, FileNotFoundError):
                if process.poll() is not None:
                    raise ValueError("preview worker failed to start")
                time.sleep(0.015)
        process.terminate()
        raise TimeoutError("preview worker startup timed out")
    finally:
        os.close(lock)


def request(resources, data, kind, width, height, template=""):
    payload = json.dumps({"data": data.decode("utf-8"), "kind": kind, "width": width,
                          "height": height, "template": template}, ensure_ascii=False).encode() + b"\n"
    with start(resources, socket_path(resources)) as client:
        deadline = time.monotonic() + REQUEST_TIMEOUT
        client.sendall(payload)
        result = bytearray()
        while True:
            client.settimeout(max(0.001, deadline - time.monotonic()))
            chunk = client.recv(65536)
            if not chunk:
                break
            result.extend(chunk)
            if len(result) > MAX_OUTPUT or time.monotonic() >= deadline:
                raise ValueError("preview worker exceeded response limit")
    if not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(result[:512].decode("utf-8", "replace") or "preview worker disconnected")
    return bytes(result)


def stop(resources):
    """Stop this cache namespace's worker, if running."""
    try:
        with connect(socket_path(resources), 0.2) as client:
            client.sendall(b'{"stop":true}\n')
            client.recv(16)
    except OSError:
        pass
