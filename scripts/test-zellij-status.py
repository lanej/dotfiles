#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Exercise prefix waiting, native attention and triage through the installed bar.

Local protocol emitters stand in for Claude/Codex; no model/account is used.
Requires Rust, Python with pyte 0.8.2, and the pinned Zellij runtime. State stays in private sessions.
"""

import codecs
import fcntl
import importlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import struct
import tempfile
import termios
import time
import uuid

native = importlib.import_module("test-theme-native")
workflow = importlib.import_module("test-zellij")
ROOT, Terminal, PROMPT = workflow.ROOT, workflow.Terminal, workflow.PROMPT


EMITTER = r'''
import os
from pathlib import Path
import sys

Path(sys.argv[1]).write_text(str(os.getpid()))
def status(value):
    print("\x1b]7501;state=" + value + ":app=fixture\x07", end="", flush=True)
status("working")
print("native-agent-ready", flush=True)
for line in sys.stdin:
    value = line.strip()
    if value == "exit":
        status("clear")
        break
    status(value)
    print("native-state:" + value, flush=True)
'''


def main():
    for name in ("zellij", "cargo", "python3"):
        assert shutil.which(name), f"Install {name} before testing native attention"
    palette = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    theme = json.loads((ROOT / "design-system/generated/terminal-ui.json").read_text())
    states = theme["states"]
    running = states["execution.running"]
    attention_mark = states["execution.blocked"]
    question_mark = states["execution.input"]
    pending_counts = attention_mark + "?"
    roles = {name: color[1:].lower() for name, color in palette.items()}
    with tempfile.TemporaryDirectory(prefix="zj-status-", dir="/tmp") as directory:
        work = Path(directory).resolve()
        home, runtime, temporary = work / "home", work / "run", work / "tmp"
        for path in (home, runtime, temporary):
            path.mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(home), "SHELL": "/bin/sh", "PS1": PROMPT.decode(),
               "TERM": "xterm-256color", "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_STATE_HOME": str(work / "state"), "XDG_RUNTIME_DIR": str(runtime),
               "ZELLIJ_SOCKET_DIR": str(runtime), "TMPDIR": str(temporary),
               "ZELLIJ_PEER_SCAN_INTERVAL_MS": "50",
               "PATH": str(home / ".local/bin") + os.pathsep + os.environ["PATH"]}
        workflow.preserve_rust_homes(env)
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_NESTED_ATTACH", "ZELLIJ_CONFIG_DIR",
                    "ZELLIJ_CONFIG_FILE", "SSH_CONNECTION", "SSH_TTY",
                    "TMUX", "TMUX_PANE", "ENV", "BASH_ENV"):
            env.pop(key, None)
        subprocess.run(["make", "--no-print-directory", "zellij-status", "zellij"], cwd=ROOT,
                       env=env, check=True, capture_output=True, text=True)
        program = work / "agent.py"
        program.write_text(EMITTER)
        binary = shutil.which("zellij")
        first, second = "status-first-" + work.name, "status-second-" + work.name
        clients = []
        screens = {}

        class StatusTerminal(Terminal):
            def remember_sole_client(self):
                ids = {client_id for tab in self.tabs()
                       for client_id in tab["other_focused_clients"]}
                assert len(ids) == 1, f"Expected one client in {self.name}, got {ids}"
                self.focus_client_id = next(iter(ids))

            def focused_tab(self):
                # `active` means any attached client is on this tab, not that
                # the PTY which sent the shortcut is there. Cache identity
                # while alone, before another attachment makes it ambiguous.
                return next(tab["tab_id"] for tab in self.tabs()
                            if self.focus_client_id in tab["other_focused_clients"])

            def startup_diagnostics(self):
                details = super().startup_diagnostics()
                if hasattr(self, "focus_client_id"):
                    details.append(f"Target client: {self.focus_client_id}; tab focus: "
                                   + repr([(tab["tab_id"], tab["other_focused_clients"])
                                           for tab in self.tabs()]))
                return details

            def drain(self, duration=0.08):
                # Every attached client must consume renders, including while
                # another client or the installed reload helper awaits a reply.
                for peer in clients:
                    if peer is not self:
                        Terminal.drain(peer, 0.001)
                super().drain(duration)

        def reload_policy(session=first, *, valid=True):
            args = [str(home / ".local/bin/zellij-status"), "reload", "--session", session]
            with subprocess.Popen(args, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as command:
                deadline = time.monotonic() + 10
                while command.poll() is None:
                    for client in clients:
                        client.drain(0.01)
                    if time.monotonic() >= deadline:
                        command.kill()
                        stdout, stderr = command.communicate()
                        raise AssertionError(f"Reload timed out: {stdout} {stderr}")
                stdout, stderr = command.communicate()
            assert (command.returncode == 0) == valid, (
                f"Unexpected reload result {command.returncode}: {stdout} {stderr}")

        def display(client):
            if client not in screens:
                screen = native.ZellijScreen(120, 32)
                screens[client] = [screen, native.NativeStream(screen), codecs.getincrementaldecoder("utf-8")("replace"), 0]
            screen, stream, decoder, offset = screens[client]
            stream.feed(decoder.decode(bytes(client.output[offset:])))
            screens[client][3] = len(client.output)
            return screen

        def top_line(client):
            return display(client).display[0]

        def resize(client, cols):
            display(client).resize(lines=32, columns=cols)
            fcntl.ioctl(client.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 32, cols, 0, 0))

        attention = roles["status.attention"]

        def window_frame(client, *, split=False):
            screen = display(client)
            right, bottom = screen.columns - 1, screen.lines - 1
            def underlined(row):
                return all(screen.buffer[row][x].underscore and screen.buffer[row][x].underline_color == attention
                           for x in range(screen.columns))
            sides = [screen.buffer[y][x] for y in range(2, bottom) for x in (0, right)]
            if split:
                return (underlined(0) and all(cell.fg == attention for cell in sides)
                        and all(screen.buffer[bottom][x].fg == attention for x in range(screen.columns)))
            return underlined(0) and underlined(bottom) and all(cell.bg == attention for cell in sides)

        terminal = StatusTerminal(binary, env, first)
        clients.append(terminal)
        try:
            terminal.grant_status_permissions()
            terminal.until("first shell is ready", lambda:
                           PROMPT in terminal.output and len(terminal.terminals()) == 1)
            terminal.until("session badge and zero-based active tab are visible", lambda:
                           first[:18] in top_line(terminal) and "0:Tab #0" in top_line(terminal)
                           and pending_counts not in top_line(terminal))
            assert attention_mark + "0" not in top_line(terminal) and running + "0" not in top_line(terminal)
            session_cell = display(terminal).buffer[0][top_line(terminal).index(first[:18])]
            assert (session_cell.fg, session_cell.bg, session_cell.bold) == (roles["text"], roles["surface"], True)
            active_cell = display(terminal).buffer[0][top_line(terminal).index("0:Tab #0")]
            assert (active_cell.fg, active_cell.bg, active_cell.bold) == (roles["tab.active.fg"], roles["tab.active.bg"], True)
            terminal.send(b"\x06")
            terminal.until("prefix outlines the window and keeps the selected tab readable", lambda:
                           window_frame(terminal) and first[:18] in top_line(terminal)
                           and "0:Tab #0" in top_line(terminal))
            resize(terminal, 28)
            terminal.until("narrowing the window moves the frame and preserves the tab", lambda:
                           window_frame(terminal) and "0:Tab #0" in top_line(terminal))
            if os.environ.get("THEME_CAPTURE_DIR"):
                capture = Path(os.environ["THEME_CAPTURE_DIR"])
                capture.mkdir(parents=True, exist_ok=True)
                screen = display(terminal)
                cells = [[screen.buffer[y][x]._asdict() for x in range(screen.columns)]
                         for y in range(screen.lines)]
                (capture / "zellij-prefix.json").write_text(json.dumps(cells, indent=2) + "\n")
            terminal.send(b"\x1b")
            terminal.until("Escape clears the frame", lambda:
                           not display(terminal).buffer[0][5].underscore
                           and display(terminal).buffer[8][0].bg != attention
                           and display(terminal).display[1].startswith(PROMPT.decode())
                           and "0:Tab #0" in top_line(terminal))
            resize(terminal, 120)
            terminal.prefix(b"/")
            terminal.send(b"zellij")
            terminal.until("the search prompt and first-row match remain visible together", lambda:
                           "SEARCHING: zellij" in display(terminal).display[1]
                           and display(terminal).display[2].startswith(PROMPT.decode()))
            terminal.send(b"\r")
            terminal.send(b"q")
            terminal.until("leaving search returns the prompt row to the shell", lambda:
                           display(terminal).display[1].startswith(PROMPT.decode()))
            terminal.prefix(b"[")
            terminal.send(b"0vll")
            terminal.until("copy navigation keeps the selection label above the first row", lambda:
                           "VISUAL" in display(terminal).display[1]
                           and display(terminal).display[2].startswith(PROMPT.decode()))
            terminal.send(b"q")
            terminal.until("leaving copy returns the prompt row to the shell", lambda:
                           display(terminal).display[1].startswith(PROMPT.decode()))
            terminal.send(b"\x06")
            terminal.until("prefix waiting can be entered again", lambda: window_frame(terminal))
            terminal.send(b"\x12")
            terminal.until("a command consumes the prefix and labels the resulting mode", lambda:
                           "RESIZE" in top_line(terminal) and not window_frame(terminal)
                           and display(terminal).buffer[0][top_line(terminal).index("RESIZE")].bg == roles["accent"]
                           and first[:18] in top_line(terminal)
                           and display(terminal).buffer[0][top_line(terminal).index(first[:18])].bg == roles["surface"]
                           and display(terminal).buffer[0][top_line(terminal).index(first[:18])].bold)
            terminal.send(b"\r")
            terminal.until("leaving resize restores the ordinary bar", lambda:
                           "RESIZE" not in top_line(terminal) and "0:Tab #0" in top_line(terminal))

            terminal.prefix(b"v")
            terminal.until("two panes visible", lambda: len(terminal.terminals()) == 2)
            split = max(pane["pane_x"] for pane in terminal.terminals())
            terminal.send(b"\x06")
            terminal.until("prefix surrounds both panes and leaves the divider alone", lambda:
                           window_frame(terminal, split=True) and display(terminal).buffer[8][split].fg != attention)
            terminal.send(b"[")
            terminal.until("copy frames only the right-hand pane", lambda:
                           display(terminal).buffer[8][split].fg == attention
                           and display(terminal).buffer[8][119].fg == attention
                           and display(terminal).buffer[8][0].fg != attention
                           and not display(terminal).buffer[0][5].underscore)
            terminal.send(b"q")
            terminal.until("leaving copy restores the focused pane color", lambda:
                           display(terminal).buffer[8][split].fg == roles["focus"])
            terminal.prefix(b"x")
            terminal.until("original pane focused again", lambda: len(terminal.terminals()) == 1)
            terminal.until("closing the split returns the top left cell to the shell", lambda:
                           display(terminal).display[1].startswith(PROMPT.decode()))
            first_pane = terminal.terminals()[0]["id"]
            first_pid = home / "first-agent-pid"
            terminal.send((shlex.join(["python3", str(program), str(first_pid)]) + "\r").encode())

            def pane(session, pane_id):
                return next(p for p in terminal.panes(session=session)
                            if not p["is_plugin"] and p["id"] == pane_id)

            def state(session, pane_id, expected):
                return any(record.get("state") == expected
                           for record in pane(session, pane_id).get("program_status", []))

            terminal.until("first native program is working", lambda:
                           first_pid.exists() and state(first, first_pane, "Working"))
            original_pid = first_pid.read_text()
            other = StatusTerminal(binary, env, second)
            clients.append(other)
            other.until("second shell is ready", lambda:
                        PROMPT in other.output and len(other.terminals()) == 1)
            second_pane = other.terminals()[0]["id"]
            other.remember_sole_client()
            second_working_tab = other.focused_tab()
            other.send((shlex.join(["python3", str(program), str(home / "second-agent-pid")]) + "\r").encode())
            other.until("second native program is working", lambda:
                        state(second, second_pane, "Working"))

            # The native runtime keeps tracking state after every status-bar
            # instance in the first session has lost its attached client.
            terminal.prefix(b"d")
            other.until("first session is detached", lambda:
                        not other.action("list-clients", session=first).strip().splitlines()[1:])
            other.action("paste", "--pane-id", f"terminal_{first_pane}",
                         "blocked:kind=question\n", session=first)
            other.until("detached program reports a question", lambda:
                        state(first, first_pane, "Blocked") and
                        pane(first, first_pane)["attention"]["detail"]["kind"] == "Question")
            other.until("visible bar counts a detached question and the working program", lambda:
                        f"{states['execution.blocked']}1 {states['execution.running']}1" in top_line(other))
            # The familiar key stays local. Native global triage remains an
            # explicit action rather than changing tmux's selection policy.
            other.prefix(b"\x01")
            other.until("attention key completes without leaving the current session", lambda:
                        not window_frame(other)
                        and bool(other.action("list-clients", session=second).strip().splitlines()[1:]))
            other.settle_ordinary_navigation()
            other.action("go-to-next-attention")
            other.until("native triage enters the detached session", lambda:
                        any(f"terminal_{first_pane}" in row for row in
                            other.action("list-clients", session=first).splitlines()[1:]))
            assert first_pid.read_text() == original_pid, "Triage restarted the program"
            assert state(second, second_pane, "Working"), "Triage changed the other program"
            other.name = first
            try:
                other.until("native question glyph renders after reattachment", lambda:
                            question_mark in top_line(other) and pending_counts not in top_line(other))
            except AssertionError as error:
                details = f"Decoded top row: {top_line(other)!r}"
                try:
                    details += f"\nNative pane: {pane(first, first_pane)!r}"
                except Exception as diagnostic_error:
                    details += f"\nCould not inspect native pane: {diagnostic_error}"
                raise AssertionError(f"{error}\n{details}") from error
            other.send(b"exit\r")
            other.until("program exit clears its native status", lambda:
                        not pane(first, first_pane).get("program_status"))
            # A realistic local triage round: two requests beat work, cycle
            # numerically and wrap. Once answered, quiet completions are skipped.
            other.remember_sole_client()
            origin = other.focused_tab()

            def focused_tab(client=other):
                return client.focused_tab()

            def agent_tab(name, client=other):
                previous = {pane["id"] for pane in client.terminals()}
                client.prefix(b"c")
                pane_id = client.until("new triage tab has a terminal", lambda:
                    next((pane["id"] for pane in client.terminals() if pane["id"] not in previous), None))
                pid_file = home / (name + "-pid")
                client.send((shlex.join(["python3", str(program), str(pid_file)]) + "\r").encode())
                client.until("triage agent is working", lambda:
                             pid_file.exists() and state(client.name, pane_id, "Working"))
                return focused_tab(client), pane_id

            busy_tab, busy_pane = agent_tab("busy")
            done_tab, done_pane = agent_tab("done")
            question_tab, question_pane = agent_tab("question")
            other.send(b"blocked:kind=question\r")
            other.until("question needs an answer", lambda: state(first, question_pane, "Blocked"))
            approval_tab, approval_pane = agent_tab("approval")
            other.send(b"blocked:kind=permission\r")
            other.until("approval needs an answer", lambda: state(first, approval_pane, "Blocked"))
            other.action("paste", "--pane-id", f"terminal_{done_pane}", "done\n")
            other.until("background work completes", lambda: state(first, done_pane, "Done"))
            other.until("both requests reach the attention bar", lambda:
                        running + "2" in top_line(other) and question_mark in top_line(other))

            origin_position = next(tab["position"] for tab in other.tabs() if tab["tab_id"] == origin)
            output_badge = re.compile(rf"·\s*{origin_position}(?!\d)")
            other.action("paste", "--pane-id", f"terminal_{first_pane}", "printf 'new output\\n'\n")
            other.until("unfocused shell records unread output", lambda:
                        any(tab["tab_id"] == origin and tab["attention"]["counts"]["new_output"] > 0
                            for tab in other.tabs()))
            other.until("unread output marks the unfocused tab number", lambda:
                        output_badge.search(top_line(other)))
            other.prefix(b"0")
            other.until("triage starts on the original tab", lambda: focused_tab() == origin)
            other.until("viewing output clears the tab's unread mark", lambda:
                        not output_badge.search(top_line(other)))
            positions = {tab["tab_id"]: tab["position"] for tab in other.tabs()}
            status_labels = {
                busy_tab: (running, roles["accent"]),
                done_tab: (states["execution.succeeded"], roles["status.success"]),
                question_tab: (question_mark, roles["status.attention"]),
            }

            def numbered_statuses():
                screen = display(other)
                row = screen.display[0]
                for tab, (mark, background) in status_labels.items():
                    match = re.search(rf"{re.escape(mark)}\s*{positions[tab]}(?!\d)", row)
                    if not match or screen.buffer[0][match.start()].bg != background:
                        return False
                return True

            other.until("unfocused tabs show their status and number", numbered_statuses)
            resize(other, 28)
            other.until("compact unfocused tabs keep their status and number", numbered_statuses)
            if os.environ.get("THEME_CAPTURE_DIR"):
                capture = Path(os.environ["THEME_CAPTURE_DIR"])
                screen = display(other)
                cells = [[screen.buffer[y][x]._asdict() for x in range(screen.columns)]
                         for y in range(screen.lines)]
                (capture / "zellij-compact-status.json").write_text(json.dumps(cells, indent=2) + "\n")
            other.prefix(b"\x12")
            other.until("crowded compact bar keeps the resize mode and selected tab number", lambda:
                        "RESIZE" in top_line(other)
                        and re.search(rf"[>]\s*{positions[origin]}(?!\d)", top_line(other)))
            other.send(b"\r")
            other.until("leaving resize brings back the compact tab badges", lambda:
                        "RESIZE" not in top_line(other) and numbered_statuses())
            resize(other, 120)
            other.prefix(b"a")
            other.until("direct jump chooses the first request over activity and completed work", lambda:
                        focused_tab() == question_tab)
            other.send(b"\x06")
            other.until("direct jump can be repeated from the highest-ranked tab", lambda:
                        window_frame(other))
            other.send(b"a")
            other.until("direct jump stays on the highest-ranked tab", lambda:
                        not window_frame(other) and focused_tab() == question_tab)
            other.prefix(b"\x01")
            other.until("next request follows tab order", lambda: focused_tab() == approval_tab)
            other.prefix(b"\x01")
            other.until("requests wrap without revisiting the current tab", lambda: focused_tab() == question_tab)
            other.send(b"working\r")
            other.action("paste", "--pane-id", f"terminal_{approval_pane}", "working\n")
            other.until("answered requests resume work in the global stream", lambda:
                        running + "4" in top_line(other))
            other.send(b"done\r")
            other.action("paste", "--pane-id", f"terminal_{approval_pane}", "done\n")
            other.until("both requests have completed", lambda:
                        state(first, question_pane, "Done") and state(first, approval_pane, "Done")
                        and running + "2" in top_line(other))
            other.prefix(b"a")
            other.until("activity is selected after requests clear", lambda: focused_tab() == busy_tab)
            assert state(second, second_pane, "Working"), "Local triage modified another session"
            viewer = StatusTerminal(binary, env, first)
            clients.append(viewer)
            viewer.until("second attachment is usable", lambda:
                         pending_counts not in top_line(viewer) and running in top_line(viewer))
            viewer.prefix(b"0")

            def client_panes():
                viewer.drain()
                return {row.split()[1] for row in other.action("list-clients").splitlines()[1:]
                        if len(row.split()) > 1}

            other.until("clients have separate focused tabs", lambda:
                        client_panes() == {f"terminal_{first_pane}", f"terminal_{busy_pane}"})
            other.action("paste", "--pane-id", f"terminal_{question_pane}", "working\n")
            other.until("new work reaches the global stream", lambda: running + "3" in top_line(other))
            other.action("paste", "--pane-id", f"terminal_{question_pane}", "blocked:kind=question\n")
            other.until("new request reaches the global stream", lambda:
                        state(first, question_pane, "Blocked") and running + "2" in top_line(other))
            other.prefix(b"a")
            other.until("only the invoking client's tab changes", lambda:
                        client_panes() == {f"terminal_{first_pane}", f"terminal_{question_pane}"})
            untouched = StatusTerminal(binary, env, second)
            clients.append(untouched)
            untouched.until("untouched session reattaches", lambda: running in top_line(untouched))
            untouched.remember_sole_client()
            untouched_question, untouched_pane = agent_tab("untouched-question", untouched)
            untouched.send(b"blocked:kind=question\r")
            untouched.until("untouched session has a question", lambda:
                            state(second, untouched_pane, "Blocked"))

            # A cached policy is shared by both shortcuts and every attached
            # client in this session. Reload itself must never move their focus.
            config = home / ".config/zellij/lane-status.toml"
            config.write_text('[attention]\npriority = [["working"], ["needs_you"]]\n')
            expected_focus = client_panes()
            for _ in range(2):
                reload_policy()
                assert client_panes() == expected_focus, "Reload moved a client's focus"
            other.prefix(b"a")
            other.until("reloaded direct jump prefers work to an unanswered question", lambda:
                        client_panes() == {f"terminal_{first_pane}", f"terminal_{busy_pane}"})
            viewer.prefix(b"a")
            viewer.until("reload reaches the other attached client", lambda:
                         client_panes() == {f"terminal_{busy_pane}"})
            other.prefix(b"0")
            other.until("cycling starts away from working tab", lambda: focused_tab() == origin)
            other.prefix(b"\x01")
            other.until("cycling uses the same reloaded priority", lambda: focused_tab() == busy_tab)

            # The file alone has no effect on another running session.
            untouched.prefix(b"0")
            untouched.prefix(b"a")
            untouched.until("un-reloaded session retains default priority", lambda:
                            focused_tab(untouched) == untouched_question)

            # A new client must read today's file, not replay the older
            # attachment's cached startup command result in this same session.
            existing_client_ids = {client_id for tab in untouched.tabs()
                                   for client_id in tab["other_focused_clients"]}
            assert len(existing_client_ids) == 1, "Expected one existing second-session client"
            existing_client_id = next(iter(existing_client_ids))
            startup = StatusTerminal(binary, env, second)
            clients.append(startup)
            startup.until("new attachment loads the status bar", lambda:
                          running in top_line(startup))
            new_client_ids = startup.until("new attachment has a distinct client id", lambda:
                {client_id for tab in startup.tabs() for client_id in tab["other_focused_clients"]}
                - existing_client_ids)
            assert len(new_client_ids) == 1, "Expected one new second-session client"
            new_client_id = next(iter(new_client_ids))
            startup.focus_client_id = new_client_id

            def client_tab(client_id):
                return next(tab["tab_id"] for tab in untouched.tabs()
                            if client_id in tab["other_focused_clients"])

            # The visible bar and suppressed receiver initialize separately.
            # Probe this clone without mutating its policy, then press exactly
            # once; a reload, repeated key, or sleep would hide startup defects.
            receiver_url = "file:" + str(home / ".config/zellij/plugins/lane-status.wasm")
            receivers = [pane for pane in json.loads(startup.action("list-panes", "--all", "--json"))
                         if pane.get("is_plugin") and pane.get("is_suppressed")
                         and pane.get("plugin_url") == receiver_url]
            assert len(receivers) == 1, receivers
            request = {"request": uuid.uuid4().hex, "plugin_id": receivers[0]["id"]}
            readiness = []

            def receiver_ready():
                response = subprocess.run([binary, "--session=" + second, "pipe", "--name",
                    "lane-attention-ready", "--", json.dumps(request)], env=env,
                    capture_output=True, text=True, timeout=5, check=True)
                readiness[:] = [json.loads(line) for line in response.stdout.splitlines() if line.strip()]
                return any(reply.get("request") == request["request"]
                           and reply.get("plugin_id") == request["plugin_id"]
                           and reply.get("client_id") == new_client_id
                           and all(reply.get(field) is True for field in
                                   ("config_ready", "attention_ready", "bindings_installed"))
                           for reply in readiness)

            try:
                startup.until("new attachment's attention receiver is ready", receiver_ready)
            except AssertionError as error:
                raise AssertionError(f"{error}\nReceiver readiness: {readiness}") from error
            startup.prefix(b"a")
            startup.until("new attachment reads configured priority without reload", lambda:
                          client_tab(new_client_id) == second_working_tab)
            untouched.prefix(b"0")
            untouched.prefix(b"a")
            untouched.until("existing attachment keeps default priority after new client joins", lambda:
                            client_tab(existing_client_id) == untouched_question
                            and client_tab(new_client_id) == second_working_tab)

            config.write_text('[attention]\npriority = [\n')
            reload_policy(valid=False)
            other.prefix(b"0")
            other.prefix(b"a")
            other.until("invalid TOML preserves the last applied priority", lambda:
                        focused_tab() == busy_tab)
            config.unlink()
            reload_policy()
            other.prefix(b"a")
            other.until("removing the file restores default priority", lambda:
                        focused_tab() == question_tab)
            viewer.prefix(b"a")
            viewer.until("default restoration reaches both attached clients", lambda:
                         client_panes() == {f"terminal_{question_pane}"})
            # Reload must not launch a replacement when its receiver is gone.
            def all_panes():
                return json.loads(other.action("list-panes", "--all", "--json"))

            receiver = next(p for p in all_panes() if p["is_plugin"]
                            and p["is_suppressed"]
                            and p["plugin_url"] == "file:" + str(home / ".config/zellij/plugins/lane-status.wasm"))
            other.action("close-pane", "--pane-id", f"plugin_{receiver['id']}")
            other.until("suppressed receiver is closed", lambda:
                        not any(p["is_plugin"] and p["id"] == receiver["id"] for p in all_panes()))
            remaining = {(p["is_plugin"], p["id"]) for p in all_panes()}
            reload_policy(valid=False)
            assert {(p["is_plugin"], p["id"]) for p in all_panes()} == remaining, (
                "Reload changed panes after its receiver was closed")
            # Requests are not plugin launchers, even when every visible bar
            # disappeared. Cover both the CLI and direct IPC helper transports.
            for pane in all_panes():
                if pane["is_plugin"] and pane.get("plugin_url") == receiver_url:
                    other.action("close-pane", "--pane-id", f"plugin_{pane['id']}")
            other.until("all status instances are closed", lambda:
                        not any(p["is_plugin"] and p.get("plugin_url") == receiver_url
                                for p in all_panes()))
            remaining = {(p["is_plugin"], p["id"]) for p in all_panes()}
            helper_env = {**env, "ZELLIJ_SESSION_NAME": other.name}
            for command in (
                [str(ROOT / "bin/zellij-notify"), "send", "--session", other.name, "No status bar"],
                [str(ROOT / "bin/zellij-picker"), "clients"],
            ):
                result = subprocess.run(command, env=helper_env, stdin=subprocess.DEVNULL,
                                        capture_output=True, text=True, timeout=10)
                assert result.returncode != 0, (command, result.stdout, result.stderr)
                assert {(p["is_plugin"], p["id"]) for p in all_panes()} == remaining, (
                    "A helper launched a replacement status pane", command)
            print("PASS: installed status preserves prefix display and detached native state; direct and cycling attention use session-scoped reloadable priority, invalid TOML preserves policy, and reload preserves client focus.")
        finally:
            for name in (first, second):
                subprocess.run([binary, "kill-session", name], env=env,
                               capture_output=True, timeout=5)
            for client in reversed(clients):
                client.close()


if __name__ == "__main__":
    main()
