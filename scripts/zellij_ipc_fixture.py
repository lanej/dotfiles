"""Independent wire helpers for the small Action/Log socket fixtures."""
import socket
import struct
import threading
from contextlib import contextmanager


def varint(value):
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    return bytes(result + bytes([value]))


def message(tag, value):
    return varint(tag * 8 + 2) + varint(len(value)) + value


def fields(data, repeated=None):
    position = 0

    def integer():
        nonlocal position
        result, shift = 0, 0
        while True:
            byte = data[position]
            position += 1
            result |= (byte & 127) << shift
            if byte < 128:
                return result
            shift += 7

    result = {}
    while position < len(data):
        key = integer()
        if key % 8 == 0:
            result[key >> 3] = integer()
        else:
            assert key % 8 == 2, key
            length = integer()
            if key >> 3 == repeated:
                result.setdefault(repeated, []).append(data[position:position + length])
            else:
                result[key >> 3] = data[position:position + length]
            position += length
    return result


@contextmanager
def action_server(listener, reply):
    """Pass decoded ActionMsg fields to reply; None simulates a lost acknowledgement."""
    stopped, errors = threading.Event(), []
    listener.listen()
    listener.settimeout(0.05)

    def serve():
        try:
            while not stopped.is_set():
                try:
                    connection, _ = listener.accept()
                except socket.timeout:
                    continue
                with connection:
                    connection.settimeout(1)

                    def receive(length):
                        data = b""
                        while len(data) < length:
                            part = connection.recv(length - len(data))
                            assert part, "Incomplete request"
                            data += part
                        return data

                    length = struct.unpack("<I", receive(4))[0]
                    assert length <= 4 * 1024 * 1024
                    response = reply(fields(fields(receive(length))[9]))
                    if response is not None:
                        connection.sendall(struct.pack("<I", len(response)) + response)
        except Exception as error:
            errors.append(error)

    worker = threading.Thread(target=serve)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join(timeout=2)
        assert not worker.is_alive(), "Fixture server failed to stop"
        assert not errors, errors


def decode_action(request):
    """Return wire-level fields needed by the helper and notification tests."""
    [(tag, data)] = fields(request[1]).items()
    args = fields(data)
    if tag in (98, 104):
        assert args[6] == 1
        return {"action": "panes" if tag == 98 else "tabs", "all": bool(args.get(5))}
    if tag == 86:
        return {"action": "clients"}
    if tag == 197:
        assert request[2] == args[1]
        return {"action": "navigate", "source": args[1], "direction": args.get(2)}
    if tag == 34:
        command = fields(args[2], repeated=2)
        return {"action": "new-pane", "tab": args[9], "no_focus": bool(args.get(10)),
                "argv": [command[1].decode(), *(v.decode() for v in command[2])]}
    if tag == 15:
        assert args[4] == 1
        return {"action": "dump", "pane": fields(args[3])[1],
                "ansi": bool(args.get(5)), "full": bool(args.get(2))}
    if tag == 126:
        return {"action": "rename", "pane": fields(args[1])[1], "title": args.get(2, b"").decode()}
    if tag == 84:
        assert args[5] == b"existing-plugin:file:~/.config/zellij/plugins/lane-status.wasm"
        assert not args.get(7)
        return {"action": "pipe", "payload": args[3].decode()}
    if tag == 92:
        return {"action": "switch", "target": args[1].decode(), "pane": fields(args[3])[1]}
    if tag == 135:
        return {"action": "focus", "pane": fields(args[1])[1]}
    raise AssertionError(tag)


@contextmanager
def planned_sessions(root, env, names, plan="plan"):
    import hashlib
    import json
    import sqlite3
    import sys
    import tempfile
    from contextlib import ExitStack
    from pathlib import Path

    def reply(name, request):
        action = dict(decode_action(request), session=name)
        with (root / "calls").open("a") as log:
            print(json.dumps(action), file=log)
        replies = json.loads((root / plan).read_text())
        value = replies.pop(0)
        (root / plan).write_text(json.dumps(replies))
        if action["action"] == "switch" and value == "disconnect":
            return message(3, b"\x08\x05")
        if isinstance(value, dict) and "error" in value:
            return message(6, message(1, value["error"].encode()))
        if isinstance(value, dict) and value.get("acknowledge_notification"):
            value = json.loads(action["payload"])["id"] + "\n"
        if not isinstance(value, str):
            value = json.dumps(value)
        return message(5, message(1, value.encode()))

    with ExitStack() as stack:
        runtime = stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp"))
        env.update(HOME=str(root), XDG_CACHE_HOME=str(root / "cache"), ZELLIJ_SOCKET_DIR=runtime)
        namespace = Path(runtime) / "contract_version_1"
        namespace.mkdir()
        cache = (root / "Library/Caches/org.Zellij-Contributors.Zellij" if sys.platform == "darwin"
                 else root / "cache/zellij") / "contract_version_1"
        cache.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(str(namespace).encode()).hexdigest()[:12]
        with sqlite3.connect(cache / f"session_index-{digest}.sqlite") as db:
            db.execute("CREATE TABLE sessions (name TEXT, id TEXT)")
            for i, name in enumerate(names):
                identifier = f"test-{i}"
                db.execute("INSERT INTO sessions VALUES (?, ?)", (name, identifier))
                listener = stack.enter_context(socket.socket(socket.AF_UNIX))
                listener.bind(str(namespace / identifier))
                stack.enter_context(action_server(listener, lambda request, n=name: reply(n, request)))
                if name == env.get("ZELLIJ_SESSION_NAME"):
                    env.update(ZELLIJ_SOCKET_PATH=str(namespace / identifier), ZELLIJ_SESSION_ID=identifier)
        yield
