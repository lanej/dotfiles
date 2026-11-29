#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Verify notices, inbox and history through the installed Zellij keybindings."""
import codecs
import importlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile

workflow = importlib.import_module("test-zellij")
native = importlib.import_module("test-theme-native")
ROOT, Terminal, PROMPT = workflow.ROOT, workflow.Terminal, workflow.PROMPT


def main():
    for name in ("zellij", "fzf", "cargo", "python3"):
        assert shutil.which(name), f"Install {name} before testing notifications"
    palette = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    theme = json.loads((ROOT / "design-system/generated/terminal-ui.json").read_text())
    states = theme["states"]
    pending_counts = states["execution.blocked"] + "?"
    selection = theme["symbols"]["ui.selection"]
    roles = {name: color[1:].lower() for name, color in palette.items()}
    with tempfile.TemporaryDirectory(prefix="zj-notify-", dir="/tmp") as directory:
        work = Path(directory)
        home, runtime, temporary = work / "home", work / "run", work / "tmp"
        for path in (home, runtime, temporary):
            path.mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(home), "SHELL": "/bin/sh", "PS1": PROMPT.decode(),
               "TERM": "xterm-256color",
               "DOTFILES_THEME_DIR": str(ROOT / "design-system/generated"),
               "FZF_DEFAULT_OPTS": "--color=dark,fg:#d8dee9,bg:#2e3440,bg+:#434c5e",
               "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_STATE_HOME": str(work / "state"), "XDG_RUNTIME_DIR": str(runtime),
               "ZELLIJ_SOCKET_DIR": str(runtime),
               "TMPDIR": str(temporary),
               "PATH": str(home / ".local/bin") + os.pathsep + os.environ["PATH"]}
        workflow.preserve_rust_homes(env)
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_CONFIG_DIR",
                    "ZELLIJ_CONFIG_FILE", "TMUX", "TMUX_PANE", "ENV", "BASH_ENV", "NO_COLOR",
                    "FZF_DEFAULT_OPTS_FILE"):
            env.pop(key, None)
        subprocess.run(["make", "--no-print-directory", "zellij-status", "zellij"],
                       cwd=ROOT, env=env, check=True, capture_output=True, text=True)
        program = work / "agent.py"
        program.write_text(r'''import os
from pathlib import Path
import sys
import termios

settings = termios.tcgetattr(0)
settings[3] &= ~termios.ECHO
termios.tcsetattr(0, termios.TCSANOW, settings)
Path(sys.argv[1]).write_text(str(os.getpid()))
def report(value):
    print("\x1b]7501;state=" + value + ":app=fixture\x07", end="", flush=True)
report("working")
title = sys.argv[2] if len(sys.argv) > 2 else "Release checks"
print(f"\x1b]2;{title}\x07\x1b[2J\x1b[H{title}\n\nRunning integration tests…", flush=True)
for line in sys.stdin:
    value = line.strip()
    report(value)
    if value.startswith("blocked"):
        print("\n\x1b[38;2;235;203;139mDeploy this build?\x1b[0m\n  1  Deploy\n  2  Keep staging", flush=True)
    elif value == "done":
        print("\n\x1b[38;2;163;190;140mBuild passed. Ready to deploy.\x1b[0m", flush=True)
''')
        name = "notifications-" + work.name
        client = Terminal(shutil.which("zellij"), env, name)
        clients = [client]
        screen = native.ZellijScreen(120, 32)
        stream = native.NativeStream(screen)
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        offset = 0

        def view():
            nonlocal offset
            stream.feed(decoder.decode(bytes(client.output[offset:])))
            offset = len(client.output)
            return "\n".join(screen.display)

        def history():
            result = subprocess.run([str(ROOT / "bin/zellij-notify"), "list"],
                                    env=env, check=True, capture_output=True, text=True)
            return json.loads(result.stdout)

        def capture(label):
            destination = os.environ.get("ZELLIJ_NOTIFICATION_SCREENSHOTS")
            if destination:
                view()
                path = Path(destination)
                path.mkdir(parents=True, exist_ok=True)
                (path / (label + ".json")).write_text(json.dumps([
                    [{"char": screen.buffer[y][x].data, "fg": screen.buffer[y][x].fg,
                      "bg": screen.buffer[y][x].bg, "bold": screen.buffer[y][x].bold}
                     for x in range(screen.columns)] for y in range(screen.lines)]))

        try:
            running = states["execution.running"] + "1"
            attention = states["execution.blocked"] + "1"
            completed = states["execution.succeeded"] + "1"
            question_mark = states["execution.input"] + " 0:"
            client.grant_status_permissions()
            client.until("notification bar ready", lambda: "0:Tab #0" in view() and pending_counts not in screen.display[0])
            client.prefix(b"B")
            client.until("empty history remains readable", lambda:
                         "No attention or notifications" in view() and selection in view())
            capture("empty-history")
            client.send(b"\x1b")
            client.until("empty history closes", lambda: "Attention & notifications" not in view())
            agent = client.terminals()[0]["id"]
            pid = work / "agent-pid"
            client.send((shlex.join(["python3", str(program), str(pid)]) + "\r").encode())
            client.until("agent working", lambda: pid.exists() and running in view())
            original_pid = pid.read_text()
            client.prefix(b"c")
            client.until("background the agent", lambda: len(client.tabs()) == 2)
            client.until("the new tab has initialized its notification bar", lambda:
                         "1:Tab #1" in view() and running in screen.display[0])
            def focused_pane():
                active = next(tab["tab_id"] for tab in client.tabs() if tab["active"])
                return next(p["id"] for p in client.terminals()
                            if p["is_focused"] and p["tab_id"] == active)
            focused = focused_pane()
            client.action("paste", "--pane-id", f"terminal_{agent}", "blocked:kind=question\n")
            client.until("background question enters history", lambda:
                         any(row["level"] == "warn" for row in history()))
            client.until("urgent count and a notice are visible", lambda:
                         f" │ {attention}" in view().splitlines()[0] and question_mark in screen.display[0])
            question = screen.buffer[0][screen.display[0].index(question_mark)]
            assert (question.fg, question.bg, question.bold) == (roles["surface"], roles["status.attention"], True)
            capture("notice")
            assert focused_pane() == focused
            client.send(b"echo notice-kept-keyboard-focus\r")
            client.until("notice left application input alone", lambda:
                         "notice-kept-keyboard-focus" in view())
            client.send(b"zellij-notify send --title Deploy 'Version ready'\r")
            client.until("script notifications enter the same journal", lambda:
                         any(row["title"] == "Deploy" and row["message"] == "Version ready"
                             for row in history()))
            client.action("paste", "--pane-id", f"terminal_{agent}", "blocked:kind=question\n")
            client.until("the source repeats the same pending question", lambda:
                         client.action("dump-screen", "--pane-id", f"terminal_{agent}").count("Keep staging") >= 2)
            client.prefix(b"B")
            client.until("pending question and script notice share the inbox", lambda:
                         "Pending" in view() and "Version ready" in view()
                         and "Keep staging" in view())
            pane = next(p for p in client.terminals() if p["is_floating"])
            combined = client.action("dump-screen", "--pane-id", f"terminal_{pane['id']}")
            release_rows = [line.split("│", 1)[0] for line in combined.splitlines()
                            if "Release checks" in line.split("│", 1)[0]]
            assert len(release_rows) == 1 and "Pending" in release_rows[0], combined
            for text, expected in (("Version ready", "surface"), ("Pending", "selection.bg"),
                                   ("Keep staging", "surface")):
                y, line = next((y, line) for y, line in enumerate(screen.display) if text in line)
                cell = screen.buffer[y][line.index(text)]
                assert cell.bg == roles[expected], (text, cell.bg, roles[expected])
            capture("combined-inbox")
            client.drain(0.6)
            client.send(b"\x1b")
            client.until("closing the preview preserves the pending count and original focus", lambda:
                         "Attention & notifications" not in view()
                         and attention in screen.display[0] and focused_pane() == focused)
            client.action("paste", "--pane-id", f"terminal_{agent}", "done\n")
            client.until("completion is separate from urgency", lambda: completed in view().splitlines()[0] and attention not in screen.display[0])
            client.until("completion retained in history", lambda:
                         any(row["level"] == "success" for row in history()))
            before = len(history())
            client.action("paste", "--pane-id", f"terminal_{agent}", "done\n")
            client.drain(0.3)
            assert len(history()) == before, "Same state produced duplicate history"
            client.prefix(b"B")
            client.until("history opens through its real key", lambda:
                         "Attention & notifications" in view() and "Build passed. Ready to deploy." in view())
            picker = next(p for p in client.terminals() if p["is_floating"])
            picker_screen = client.action("dump-screen", "--pane-id", f"terminal_{picker['id']}")
            for row in history():
                assert row["id"] not in picker_screen, "Internal notification ID is visible"
                assert row["session"] not in picker_screen, "Internal session name is visible"
                assert row["pane_id"] not in picker_screen, "Internal pane ID is visible"
            assert "Pane #" not in picker_screen, "Generated pane label is visible"
            capture("history")
            glyphs = [(cell.data, cell.fg) for y in range(3, screen.lines)
                      for cell in screen.buffer[y].values()]
            assert (states["execution.succeeded"], roles["status.success"]) in glyphs, "Completion glyph lost its history color"
            assert (states["severity.info"], roles["status.info"]) in glyphs, "Info glyph lost its history color"
            assert (theme["symbols"]["diagnostic.warning"], roles["status.warning"]) in glyphs, "Warning glyph lost its history color"
            assert ("B", "a3be8c") in glyphs, "Pane preview lost its source text color"
            client.send(b"Version ready")
            client.until("history search finds a script notice", lambda:
                         "Version ready" in view() and "zellij-ready>" in view())
            client.send(b"\x15Release")
            client.until("source title is searchable", lambda:
                         "Release checks" in view() and "Keep staging" in view())
            client.send(b"\r")
            client.until("history selection visits the original pane", lambda:
                         focused_pane() == agent)
            assert pid.read_text() == original_pid, "History jump restarted the source process"
            external = [str(ROOT / "bin/zellij-notify"), "send", "--session", name,
                        "--level", "error", "--title", "External build", "Report ready"]
            subprocess.run(external, env=env, check=True, capture_output=True, text=True, timeout=5)
            client.until("external notification reaches the bar", lambda:
                         "External build: Report ready" in view().splitlines()[0])
            client.until("external notification reaches history without a pane", lambda:
                         any(row["title"] == "External build" and row["pane_id"] == ""
                             for row in history()))
            client.prefix(b"B")
            client.until("external notification previews its message", lambda:
                         "Attention & notifications" in view()
                         and any("Report ready" in line[50:] for line in screen.display[2:-1]))
            capture("external-notification")
            client.send(b"\r")
            client.until("opening a source-free notice returns to the same pane", lambda:
                         focused_pane() == agent)
            assert not any(p["is_floating"] for p in client.terminals())

            split = client.action("new-pane", "--direction", "right").strip()
            client.until("the second split has keyboard focus", lambda:
                         f"terminal_{focused_pane()}" == split)
            client.action("paste", "--pane-id", f"terminal_{agent}", "blocked:kind=question\n")
            client.until("the visible, nonfocused split has an unresolved blocker", lambda:
                         any(pane["id"] == agent and pane["attention"]["status"] == "NeedsYou"
                             and pane["attention"]["seen"] for pane in client.terminals()))
            client.prefix(b"B")
            client.until("the visible blocker still appears as Pending", lambda:
                         "Pending" in view() and "Keep staging" in view())
            capture("inbox-visible-blocker")
            client.send(b"\x1b")
            client.until("dismissal returns to the second split", lambda:
                         "Attention & notifications" not in view() and f"terminal_{focused_pane()}" == split)
            client.action("paste", "--pane-id", f"terminal_{agent}", "working\n")
            client.action("close-pane", "--pane-id", split)

            client.prefix(b"b")
            client.until("native inbox is exposed", lambda: "Inbox (" in view())
            capture("inbox")
            client.send(b"\x1b")
            client.until("native inbox has closed", lambda: "Inbox (" not in view())
            client.prefix(b"c")
            client.until("open a separate tab for the stale peer fixture", lambda: len(client.tabs()) == 3)
            stale = focused_pane()
            stale_pane = f"terminal_{stale}"
            stale_pid = work / "stale-pid"
            client.send((shlex.join(["python3", str(program), str(stale_pid), "Abandoned build"]) + "\r").encode())
            client.until("the stale peer fixture is running", lambda: stale_pid.exists())
            client.action("focus-pane-id", f"terminal_{focused}")
            client.action("paste", "--pane-id", stale_pane, "blocked:kind=question\n")
            client.until("the second peer has raised its blocker", lambda:
                         any(pane["id"] == stale and pane["attention"]["status"] == "NeedsYou"
                             for pane in client.terminals()))
            client.action("paste", "--pane-id", f"terminal_{agent}", "blocked:kind=question\n")
            client.until("peer question is pending", lambda:
                                any(pane["id"] == agent
                                    and pane["attention"]["status"] == "NeedsYou"
                                    and not pane["attention"]["seen"]
                                    for pane in client.terminals()))
            source_client = client
            client = Terminal(shutil.which("zellij"), env, name + "-narrow", columns=80)
            clients.append(client)
            screen = native.ZellijScreen(80, 32)
            stream = native.NativeStream(screen)
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            offset = 0
            client.grant_status_permissions()
            client.until("narrow bar is ready", lambda: "0:Tab #0" in view() and pending_counts not in screen.display[0])
            client.settle_ordinary_navigation()
            client.prefix(b"B")
            client.until("narrow inbox shows the pending item from the other session", lambda:
                         "Attention & notifications" in view()
                         and "Pending" in view() and "Keep staging" in view()
                         and f"Session: {name}" in view())
            capture("combined-inbox-peer")
            source_client.action("close-pane", "--pane-id", stale_pane)
            client.send(b"Abandoned")
            client.until("a peer pane that closed during browsing reports unavailable", lambda:
                         "Pane unavailable" in view())
            client.send(b"\r")
            client.until("selecting the closed pane returns to the inbox in the original session", lambda:
                         "Could not open pane" in view() and "0:Tab #0" in screen.display[0]
                         and "Attention & notifications" in view())
            capture("inbox-unavailable")
            client.send(b"Release")
            client.until("narrow search keeps the chosen source preview", lambda:
                         "Version ready" not in view()
                         and "Keep staging" in view() and f"Session: {name}" in view())
            capture("history-narrow")
            client.send(b"\r")
            client.until("enter visits the pending pane in the other session", lambda:
                         "Attention & notifications" not in view()
                         and "0:Release checks" in screen.display[0]
                         and "Keep staging" in view())
            assert pid.read_text() == original_pid, "Peer inbox jump restarted the source process"
            print("PASS: installed notices preserve keyboard focus, urgency excludes completions, repeated state is deduplicated, history jumps without restarting the source, the inbox combines pending items with script notices, and peer attention previews work.")
        finally:
            for session in (name, name + "-narrow"):
                subprocess.run([client.binary, "kill-session", session], env=env,
                               capture_output=True, timeout=5)
            for terminal in clients:
                terminal.close()


if __name__ == "__main__":
    main()
