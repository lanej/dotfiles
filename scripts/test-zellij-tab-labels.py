#!/usr/bin/env python3
"""Exercise zero-based tab labels and directory titles through the installed UI."""

import base64
import codecs
import errno
import fcntl
import importlib
import json
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time

workflow = importlib.import_module("test-zellij")
native = importlib.import_module("test-theme-native")
ROOT, Terminal, PROMPT = workflow.ROOT, workflow.Terminal, workflow.PROMPT


def fixed_title_controls(terminal, env, name, home, top_line, lock_mark, native_bar=False):
    lock = " " if native_bar else lock_mark

    def label(position, title):
        return title if native_bar else f"{position}:{title}"

    first = next(tab for tab in terminal.tabs() if tab["active"])["tab_id"]
    terminal.send(b"printf '\\033]2;first project\\007'; read title_done\r")
    terminal.until("first pane supplies an automatic title", lambda:
                   label(0, "first project") in top_line() and lock not in top_line())
    terminal.prefix(b"r")
    terminal.until("rename field remains unlocked", lambda:
                   next(tab for tab in terminal.tabs() if tab["tab_id"] == first)["name"] == ""
                   and lock not in top_line())
    terminal.send(b"review\r")
    terminal.until("fixed title shows its lock", lambda: lock + label(0, "review") in top_line())
    first_pane = next(p for p in terminal.terminals() if p["tab_id"] == first)["id"]
    terminal.send(b"done\rprintf '\\033]2;review\\007'; read title_done\r")
    terminal.until("manual title already matches its pane title", lambda:
                   next(p for p in terminal.terminals() if p["id"] == first_pane)["title"] == "review"
                   and lock + label(0, "review") in top_line())

    def clear(pane, *args):
        result = subprocess.run([str(home / ".local/bin/zellij-auto-title"), "--clear", *args],
                                env={**env, "ZELLIJ_SESSION_NAME": name, "ZELLIJ_PANE_ID": str(pane)},
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, f"Clear failed: {result.stderr}"

    clear(first_pane)
    terminal.until("clearing removes the lock even when the name stays the same", lambda:
                   label(0, "review") in top_line() and lock not in top_line()
                   and next(tab for tab in terminal.tabs() if tab["tab_id"] == first)["name"] == "review")
    terminal.prefix(b"c")
    terminal.until("second tab is ready", lambda: len(terminal.tabs()) == 2)
    second = next(tab for tab in terminal.tabs() if tab["active"])["tab_id"]
    terminal.send(b"printf '\\033]2;second project\\007'; read title_done\r")
    terminal.until("second pane supplies its title", lambda: label(1, "second project") in top_line())
    terminal.action("rename-tab-by-id", str(first), "first review")
    terminal.action("rename-tab-by-id", str(second), "second review")
    terminal.until("both fixed titles are locked", lambda:
                   lock + label(0, "first review") in top_line()
                   and lock + label(1, "second review") in top_line())
    second_pane = next(p for p in terminal.terminals() if p["tab_id"] == second)["id"]
    clear(second_pane)
    terminal.until("current clear preserves another fixed title", lambda:
                   lock + label(0, "first review") in top_line()
                   and label(1, "second project") in top_line()
                   and lock + label(1, "second project") not in top_line())
    clear(second_pane, "--all")
    terminal.until("session clear restores both automatic names", lambda:
                   label(0, "review") in top_line() and label(1, "second project") in top_line()
                   and lock not in top_line())
    print("PASS: real terminal shows fixed-title locks; current and session clearing restore names without taking another tab's title.")


def main(fixed_titles=False, native_bar=False):
    for name in ("zellij", "cargo", "fzf", "zsh", "git"):
        assert shutil.which(name), f"Install {name} before testing tab labels"
    palette = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    symbols = json.loads((ROOT / "design-system/generated/terminal-ui.json").read_text())["symbols"]
    lock_mark = symbols["sandbox.enabled"] + " "
    ssh = symbols["terminal.ssh"]
    fullscreen = symbols["ui.fullscreen"]
    roles = {name: color[1:].lower() for name, color in palette.items()}
    scratch = tempfile.TemporaryDirectory(prefix="zj-labels-", dir="/tmp")
    with scratch as directory:
        work = Path(directory).resolve()
        home, runtime, temporary = work / "home", work / "run", work / "tmp"
        for path in (home, runtime, temporary):
            path.mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(home), "SHELL": "/bin/sh", "PS1": PROMPT.decode(),
               "TERM": "xterm-256color", "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_STATE_HOME": str(work / "state"), "XDG_RUNTIME_DIR": str(runtime),
               "ZELLIJ_SOCKET_DIR": str(runtime), "TMPDIR": str(temporary),
               "PATH": str(home / ".local/bin") + os.pathsep + os.environ["PATH"]}
        workflow.preserve_rust_homes(env)
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_CONFIG_DIR",
                    "ZELLIJ_CONFIG_FILE", "TMUX", "TMUX_PANE", "ENV", "BASH_ENV",
                    "FZF_DEFAULT_OPTS", "FZF_DEFAULT_OPTS_FILE", "FZF_DEFAULT_COMMAND",
                    "SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"):
            env.pop(key, None)
        if fixed_titles:
            env.pop("ZELLIJ_SOCKET_DIR", None)
        data = (home / "Library/Application Support/org.Zellij-Contributors.Zellij"
                if sys.platform == "darwin" else work / "data/zellij")
        data.mkdir(parents=True)
        (data / "desktop_integration.json").write_text('{"flags":["SetupNeverShow"]}\n')
        subprocess.run(["make", "--no-print-directory", "zellij-status", "zellij"], cwd=ROOT,
                       env=env, check=True, capture_output=True, text=True)
        if native_bar:
            layout = home / ".config/zellij/layouts/tmux.kdl"
            layout.unlink()
            layout.symlink_to(ROOT / "zellij/layouts/tmux-native.kdl")
        project = home / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "topic", str(project)], check=True)
        subprocess.run(["git", "-C", str(project), "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid", "commit", "-qm", "Initial",
                        "--allow-empty"], check=True)
        binary = shutil.which("zellij")
        name = "labels-" + work.name
        terminal = Terminal(binary, env, name)
        other = None
        screen, decoder = native.ZellijScreen(480, 32), codecs.getincrementaldecoder("utf-8")("replace")
        stream, offset = native.NativeStream(screen), 0

        def top_line():
            nonlocal offset
            stream.feed(decoder.decode(bytes(terminal.output[offset:])))
            offset = len(terminal.output)
            return screen.display[0]

        def active():
            return next(tab for tab in terminal.tabs() if tab["active"])

        def picker_screen():
            pane = next((pane for pane in terminal.terminals() if pane["is_floating"]), None)
            return terminal.action("dump-screen", "--pane-id", f"terminal_{pane['id']}") if pane else ""

        try:
            if not native_bar:
                terminal.grant_status_permissions()
            terminal.until("first tab is ready", lambda:
                           PROMPT in terminal.output and
                           ("Tab #1" if native_bar else "0:Tab #0") in top_line())
            if native_bar:
                terminal.prefix(b"v")
                terminal.until("split before zooming", lambda: len(terminal.terminals()) == 2)
                terminal.prefix(b"z")
                terminal.until("native tab shows the zoom glyph beside its title", lambda:
                               fullscreen + " Tab #1" in top_line() and "FULLSCREEN" not in top_line())
                terminal.prefix(b"z")
                terminal.until("native tab clears the zoom glyph when the split returns", lambda:
                               "Tab #1" in top_line() and fullscreen not in top_line()
                               and len(terminal.terminals()) == 2)
                terminal.prefix(b"x")
                terminal.until("restore one pane for title controls", lambda: len(terminal.terminals()) == 1)
            if fixed_titles:
                fixed_title_controls(terminal, env, name, home, top_line, lock_mark, native_bar)
                return
            # Resize after startup (Terminal sets its initial PTY size in the
            # child), keeping all eleven full labels visible for this workflow.
            fcntl.ioctl(terminal.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 480, 0, 0))
            # One session crosses the direct-key boundary, rather than separate
            # cases that repeat the same labeling workflow.
            for count in range(2, 12):
                terminal.prefix(b"c")
                terminal.until("create tabs through the eleventh", lambda:
                               len(terminal.tabs()) == count)
            eleventh = active()["tab_id"]
            terminal.until("eleventh tab displays position ten", lambda: "10:Tab #10" in top_line())
            terminal.prefix(b"0")
            terminal.until("zero key selects first tab", lambda: active()["position"] == 0)
            terminal.prefix(b"9")
            terminal.until("nine key selects tenth tab", lambda: active()["position"] == 9)
            terminal.prefix(b"\x06")
            terminal.until("tab picker opens", lambda: "Tabs (attention" in picker_screen())
            terminal.send(b"10:")
            terminal.until("picker exposes tab ten", lambda:
                           "1/11" in picker_screen() and "10: Tab #10" in picker_screen())
            terminal.send(b"\r")
            terminal.until("picker selects stable eleventh tab", lambda: active()["tab_id"] == eleventh
                           and not any(pane["is_floating"] for pane in terminal.terminals()))
            terminal.action("move-tab", "left", "--tab-id", str(eleventh))
            terminal.until("reordered fallback follows position rather than stable ID", lambda:
                           active()["tab_id"] == eleventh and active()["position"] == 9 and "9:Tab #9" in top_line())

            terminal.prefix(b"0")
            terminal.until("leave the reordered tab", lambda: active()["position"] == 0)
            terminal.prefix(b"\x06")
            terminal.until("reordered picker opens", lambda: "Tabs (attention" in picker_screen())
            terminal.send(b"9:")
            terminal.until("picker exposes the new position", lambda:
                           "1/11" in picker_screen() and "9: Tab #9" in picker_screen())
            terminal.send(b"\r")
            terminal.until("reordered selection retains the stable ID", lambda:
                           active()["tab_id"] == eleventh
                           and not any(pane["is_floating"] for pane in terminal.terminals()))
            terminal.prefix(b"v")
            terminal.until("split has two tiled terminals", lambda:
                           len([pane for pane in terminal.terminals() if pane["tab_id"] == eleventh]) == 2)
            hook = home / ".local/share/zsh/zellij-auto-title.zsh"
            terminal.send(("cd " + shlex.quote(str(project)) + "; exec zsh -f\rsource "
                           + shlex.quote(str(hook)) + "\r").encode())
            terminal.until("directory/git hook titles the generated split tab", lambda:
                           active()["name"] == "project  topic" and "9:project  topic" in top_line())
            terminal.send(b"printf '\\033]2;application work\\007'; read application_done\r")
            terminal.until("application title appears in its pane while the tab keeps the project", lambda:
                           any(p["title"] == "application work" for p in terminal.terminals())
                           and active()["name"] == "project  topic" and "9:project  topic" in top_line())
            terminal.send(b"done\r")
            terminal.until("prompt restores the directory pane title", lambda:
                           "9:project  topic" in top_line())
            ownership_probe = home / "ownership.json"
            terminal.send(('zellij-status view "$ZELLIJ_SESSION_NAME" > '
                           + shlex.quote(str(ownership_probe)) + "\r").encode())
            terminal.until("session socket override identifies title ownership", lambda:
                           ownership_probe.exists() and json.loads(ownership_probe.read_text())
                           ["auto_titles"].get(str(eleventh)) == "project  topic")
            missing_override_probe = home / "ownership-without-override.json"
            terminal.send(('env -u ZELLIJ_SOCKET_DIR zellij-status view "$ZELLIJ_SESSION_NAME" > '
                           + shlex.quote(str(missing_override_probe)) + "\r").encode())
            terminal.until("missing custom socket override grants no ownership", lambda:
                           missing_override_probe.exists()
                           and json.loads(missing_override_probe.read_text())["auto_titles"] == {})
            token = base64.urlsafe_b64encode(name.encode()).decode()
            preview = subprocess.run([str(home / ".local/bin/zellij-picker"), "--preview-session", token],
                                     env={**env, "ZELLIJ_SESSION_NAME": name}, check=True,
                                     capture_output=True, text=True, timeout=10)
            assert "9: project  topic" in preview.stdout, preview.stdout
            source = next(pane for pane in terminal.terminals()
                          if pane["tab_id"] == eleventh and pane["is_focused"])
            terminal.action("rename-pane", "agent work", "--pane-id", f"terminal_{source['id']}")
            terminal.send(b"cd ..\r")
            terminal.until("shell hook preserves explicit pane title", lambda: any(p["title"] == "agent work" for p in terminal.terminals()) and "9:project  topic" in top_line())

            def frame_text():
                top_line()  # Feed the latest terminal output into the screen.
                row, left = source["pane_y"], source["pane_x"]
                return screen.display[row][left:left + source["pane_columns"]]

            def frame_glyph_color():
                text = frame_text()
                if "❯" not in text or "agent work" in text or "SCROLL" in text:
                    return None
                return screen.buffer[source["pane_y"]][source["pane_x"] + text.index("❯")].fg

            def frame_border_colors():
                top_line()
                row, left = source["pane_y"], source["pane_x"]
                return {screen.buffer[row][column].fg
                        for column in range(left, left + source["pane_columns"])
                        if screen.buffer[row][column].data in "─┌┐╭╮"}

            terminal.until("focused shell glyph and full border use the focus color", lambda:
                           frame_glyph_color() == roles["focus"] and frame_border_colors() == {roles["focus"]})
            for glyph in ("󰚩", "✳"):
                terminal.action("rename-pane", glyph + " project")
                terminal.until("the frame shows only the agent glyph", lambda:
                               glyph in frame_text() and "project" not in frame_text())
            terminal.action("rename-pane", "agent work")
            terminal.send(b"seq 100; sleep 30\r")
            terminal.until("a foreground command replaces the shell glyph", lambda: "◆" in frame_text())
            terminal.send(b"\x03")
            terminal.until("the shell glyph returns", lambda: "❯" in frame_text())

            def first_content_line():
                top_line()
                left = source["pane_x"] + 1
                return screen.display[source["pane_y"] + 1][left:left + source["pane_columns"] - 2].strip()

            live = first_content_line()
            assert live.isdigit(), live
            terminal.action("scroll-up")
            terminal.until("scrollback keeps the glyph without a counter", lambda:
                           "❯" in frame_text() and "SCROLL" not in frame_text()
                           and first_content_line().isdigit() and int(first_content_line()) < int(live))
            terminal.action("scroll-to-bottom")
            terminal.until("live output returns", lambda: first_content_line() == live)
            terminal.prefix(b"h")
            terminal.until("unfocused glyph stays readable with a passive border", lambda:
                           frame_glyph_color() == roles["text"] and frame_border_colors() == {roles["border.passive"]})
            terminal.prefix(b"l")
            terminal.until("returning to the pane restores the focus color", lambda:
                           frame_glyph_color() == roles["focus"] and frame_border_colors() == {roles["focus"]})
            terminal.prefix(b"z")
            terminal.until("zoom uses the expand glyph on a warning-colored tab", lambda:
                           (fullscreen + " 9:") in top_line() and "FULLSCREEN" not in top_line()
                           and screen.buffer[0][top_line().index(fullscreen)].bg == roles["status.warning"])
            terminal.prefix(b"z")
            terminal.until("restoring the split clears the zoom glyph", lambda: fullscreen not in top_line())
            other = Terminal(binary, {**env, "SSH_CONNECTION": "192.0.2.2 4000 192.0.2.1 22"}, name)
            other.grant_status_permissions()
            other.until("remote client sees the SSH mark", lambda: ssh.encode() in other.output)
            assert ssh not in top_line(), "Remote attachment marked the local client as SSH"
            other.prefix(b"9")
            other.until("second attachment shows the project tab", lambda: "9:project  topic".encode() in other.output)
            other.prefix(b"h")
            terminal.until("both clients retain the same automatic tab title", lambda:
                           len([pane for pane in terminal.terminals()
                                if pane["tab_id"] == eleventh and pane["is_focused"]]) == 2
                           and "9:project  topic" in top_line())
            preview = subprocess.run([str(home / ".local/bin/zellij-picker"), "--preview-session", token],
                                     env={**env, "ZELLIJ_SESSION_NAME": name}, check=True,
                                     capture_output=True, text=True, timeout=10)
            assert "9: project  topic" in preview.stdout, preview.stdout
            # Use the real chooser's complete-snapshot read, including its
            # lifecycle ownership payload and attachment-readiness handling.
            # Caller stdin must not become a second, ownership-free request.
            clients = subprocess.run([str(home / ".local/bin/zellij-picker"), "client-snapshot"],
                                     env={**env, "ZELLIJ_SESSION_NAME": name}, check=False,
                                     input="\n", capture_output=True, text=True, timeout=10)
            assert clients.returncode == 0, f"Client snapshot read failed:\n{clients.stderr}\n{clients.stdout}"
            rows = list(json.loads(clients.stdout).values())
            assert {row.get("tab") for row in rows} == {"9: project  topic"}, rows
            other.prefix(b"d")
            peer = next(p for p in terminal.terminals() if p["tab_id"] == eleventh and p["id"] != source["id"])
            terminal.action("rename-pane", "--pane-id", f"terminal_{peer['id']}", "oldest survivor")
            terminal.action("new-pane", "--direction", "right", "--name", "project  topic", "--", "/bin/sh")
            duplicate = terminal.until("second project pane opens", lambda: next(
                (p for p in terminal.terminals() if p["tab_id"] == eleventh and p["title"] == "project  topic"), None))
            terminal.action("close-pane", "--pane-id", f"terminal_{source['id']}")
            terminal.until("remaining project pane keeps the label", lambda:
                           all(p["id"] != source["id"] for p in terminal.terminals()) and active()["name"] == "project  topic")
            terminal.action("close-pane", "--pane-id", f"terminal_{duplicate['id']}")
            terminal.until("last provider exits and oldest pane supplies the title", lambda:
                           active()["name"] == "oldest survivor" and "9:oldest survivor" in top_line())
            terminal.prefix(b"r")
            terminal.until("rename field is empty", lambda: active()["name"] == "" and "9: " in top_line())
            subprocess.run([str(home / ".local/bin/zellij-status"), "refresh-view", name],
                           env=env, check=True, capture_output=True, timeout=10)
            assert active()["name"] == "", "A background refresh filled in the manual rename field"
            terminal.send(b"manual work\r")
            terminal.send(("cd " + shlex.quote(str(project)) + "\r").encode())
            terminal.until("directory change preserves explicit tab title", lambda:
                           active()["name"] == "manual work" and lock_mark + "9:manual work" in top_line())
            target = next(p for p in terminal.terminals()
                          if p["tab_id"] == eleventh and not p["is_floating"])
            subprocess.run([str(home / ".local/bin/zellij-auto-title"), "--clear"],
                           env={**env, "ZELLIJ_SESSION_NAME": name, "ZELLIJ_PANE_ID": str(target["id"])},
                           check=True, capture_output=True, timeout=10)
            terminal.until("clear restores the pane title and removes its lock", lambda:
                           active()["name"] == "oldest survivor" and "9:oldest survivor" in top_line()
                           and lock_mark + "9:" not in top_line())
            print("PASS: tab positions, direct keys, picker, reorder, directory/git titles, fixed-title locks, and clearing agree.")
        finally:
            subprocess.run([binary, "kill-session", name], env=env, capture_output=True, timeout=5)
            if other is not None:
                other.close()
            terminal.close()
            # Native shutdown acknowledges before every shell/helper finishes
            # writing. Retry only that teardown race, with a strict bound;
            # permission errors and persistent writers must still fail.
            deadline = time.monotonic() + 5
            while True:
                try:
                    scratch.cleanup()
                    break
                except OSError as error:
                    if error.errno != errno.ENOTEMPTY or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)


if __name__ == "__main__":
    assert sys.argv[1:] in ([], ["--fixed-titles"], ["--fixed-titles", "--native-bar"]), (
        "Usage: test-zellij-tab-labels.py [--fixed-titles [--native-bar]]")
    main(fixed_titles="--fixed-titles" in sys.argv, native_bar="--native-bar" in sys.argv)
