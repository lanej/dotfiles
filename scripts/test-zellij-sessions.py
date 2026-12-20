#!/usr/bin/env python3
"""Observe popup state, selected-client detach, and shutdown through installed keys."""

import argparse
import importlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parent.parent
workflow = runpy.run_path(str(ROOT / "scripts/test-zellij.py"))
Terminal = workflow["Terminal"]
POPUP = "pop-up"
# Leave room for full popup tab titles alongside long CI runner hostnames.
SESSION_COLUMNS = 240


def prove_popup_startup(binary, env, runtime):
    """A discovery connection must not kill a guest before its first client."""
    name = "starting-" + runtime.parent.name
    path = runtime / "contract_version_1" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    log = Path(env["TMPDIR"]) / f"zellij-{os.getuid()}" / "zellij-log" / "zellij.log"
    try:
        subprocess.run([binary, "--server", str(path)], env=env, check=True,
                       capture_output=True, text=True, timeout=5)
        deadline = time.monotonic() + 5
        while not path.exists():
            assert time.monotonic() < deadline, "uninitialized guest socket did not appear"
            time.sleep(0.01)
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(5)
            probe.connect(str(path))
            probe.shutdown(socket.SHUT_WR)
            # EOF acknowledges that native removal released its connection;
            # keep the first real client absent throughout this controlled gap.
            while probe.recv(4096):
                pass
        result = subprocess.run([binary, "list-sessions", "--short", "--no-formatting"],
                                env=env, capture_output=True, text=True, timeout=5)
        assert result.returncode == 0 and name in result.stdout.splitlines(), "\n".join([
            "Guest server did not survive a connection closing before its first client",
            result.stdout, result.stderr,
            log.read_text()[-4000:] if log.exists() else "No native log",
        ])
    finally:
        # This name is scoped to the workflow's private socket directory.
        subprocess.run([binary, "kill-session", "--", name], env=env,
                       capture_output=True, timeout=5)
    print("Popup startup: a native server survives an acknowledged early IPC disconnect.")


def tab_is_dimmed(terminal, name, offset):
    """Read the native tab bar's latest focus rendition from actual PTY output."""
    output = bytes(terminal.output[offset:])
    title = output.rfind(name.encode())
    if title < 0:
        return None
    italic = None
    for match in re.finditer(rb"\x1b\[([0-9;]*)m", output[:title]):
        codes = [int(code or b"0") for code in match[1].split(b";")]
        index = 0
        while index < len(codes):
            code = codes[index]
            if code in (38, 48, 58) and index + 1 < len(codes):
                # RGB/indexed color components are not SGR style operations.
                index += 5 if codes[index + 1] == 2 else 3
                continue
            if code in (0, 23):
                italic = False
            elif code == 3:
                italic = True
            index += 1
    return italic


def floating_screen(terminal):
    pane = next((p for p in terminal.terminals() if p["is_floating"]), None)
    return terminal.action("dump-screen", "--pane-id", str(pane["id"])) if pane else ""


def name_host_tab(terminal, name):
    terminal.action("rename-tab", name)
    terminal.until("distinct host tab name", lambda:
                   any(tab["active"] and tab["name"] == name for tab in terminal.tabs()))


def open_popup(terminal):
    # Fixture host names differ from guest names; both bars can share index 0.
    tab = next(tab for tab in terminal.tabs() if tab["active"])
    host_tab = tab["name"]
    rendered = len(terminal.output)
    log = Path(terminal.env["TMPDIR"]) / f"zellij-{os.getuid()}" / "zellij-log" / "zellij.log"
    offset = log.stat().st_size if log.exists() else 0
    terminal.prefix(b"P")
    # Observe this guest's ready shell before querying its session metadata.
    terminal.until("popup renders its ready shell", lambda:
                   f"{POPUP}:zellij-ready> ".encode() in terminal.output[rendered:])
    # Confirm the guest through the CLI, then its host's nesting-focus indication.
    try:
        terminal.until("popup client attaches to its ready shell", lambda:
                       bool(terminal.action("list-clients", session=POPUP).strip().splitlines()[1:])
                       and "zellij-ready>" in terminal.action("dump-screen", session=POPUP))
    except AssertionError as error:
        # Keep the failing predicate intact. Snapshot both halves separately,
        # then compare the default dump with explicit terminal panes before
        # cleanup removes the isolated session.
        def snapshot(*args):
            try:
                return terminal.action(*args, session=POPUP)
            except Exception as diagnostic_error:
                return f"Diagnostic failed: {diagnostic_error!r}"

        observations = {
            "list-clients": snapshot("list-clients"),
            "default dump-screen": snapshot("dump-screen"),
            "list-panes": snapshot("list-panes", "--json"),
        }
        try:
            panes = json.loads(observations["list-panes"])
            observations["terminal dumps"] = {
                str(pane["id"]): snapshot("dump-screen", "--pane-id", str(pane["id"]))
                for pane in panes if not pane["is_plugin"]
            }
        except Exception as diagnostic_error:
            observations["terminal dumps error"] = repr(diagnostic_error)
        raise AssertionError(f"{error}\nPopup readiness snapshot:\n"
                             f"{json.dumps(observations, indent=2)}") from error
    # The shell can render before native nesting registration finishes. Wait
    # for its acknowledged host before sending keys intended for the guest.
    def nested_ready():
        if not log.exists():
            return False
        with log.open("rb") as handle:
            handle.seek(offset)
            output = handle.read().decode(errors="replace")
        return ("nested session handshake complete: this session is nested inside ancestry "
                f'["{terminal.name}"]') in output
    terminal.until("popup registers its containing session", nested_ready)
    terminal.until("host tab shows keyboard focus in the popup", lambda:
                   tab_is_dimmed(terminal, host_tab, rendered) is True)
    pane = next(p for p in terminal.terminals() if p["is_floating"])
    check_frame(pane, 1)
    return pane


def check_frame(pane, inset):
    content = tuple(pane["pane_content_" + key] for key in ("x", "y", "columns", "rows"))
    expected = (pane["pane_x"] + inset, pane["pane_y"] + inset,
                pane["pane_columns"] - 2 * inset, pane["pane_rows"] - 2 * inset)
    assert content == expected, f"Pane {pane['id']} expected {inset}-cell frame, got {content} vs {expected}"


def check_popup_colors(terminal, pane):
    native = importlib.import_module("test-theme-native")
    screen = native.ZellijScreen(SESSION_COLUMNS, 32)
    native.NativeStream(screen).feed(terminal.output.decode(errors="replace"))
    row = screen.buffer[pane["pane_y"] + pane["pane_rows"] // 2]
    # The new split on the right has focus.
    right = pane["pane_x"] + pane["pane_columns"] - 1
    outer, inner = row[right], row[right - 1]
    generated = ROOT / "design-system/generated"
    focus = json.loads((generated / "colors.json").read_text())["roles"]["focus"].lstrip("#").lower()
    theme = (generated / "zellij.kdl").read_text()
    popup_rgb = re.search(r"\bframe_selected\s*\{[^}]*\bemphasis_3\s+(\d+)\s+(\d+)\s+(\d+)", theme)
    assert popup_rgb, "Missing shared popup shade in the generated Zellij theme"
    shade = bytes(map(int, popup_rgb.groups())).hex()
    assert outer.data == inner.data == "│", (outer, inner)
    assert shade != focus and (outer.fg, inner.fg) == (shade, focus), \
        f"Expected distinct popup and pane borders ({shade}, {focus}), got ({outer.fg}, {inner.fg})"


def hide_popup(terminal, key=b"P"):
    terminal.prefix(key)
    terminal.until("popup client closes while its shell stays alive", lambda:
                   not any(p["is_floating"] for p in terminal.terminals())
                   and not terminal.action("list-clients", session=POPUP).strip().splitlines()[1:])


def prove_popup(terminal, home, expected, filename):
    proof = home / filename
    terminal.send((f"printf '%s|%s|%s\\n' \"$popup_token\" \"$$\" \"$PWD\" > \"$HOME/{filename}\"\r").encode())
    terminal.until("same popup PID, shell memory and cwd", lambda:
                   proof.exists() and proof.read_text().strip() == expected)


def detach_workflow(clients):
    first, unrelated = clients[:2]

    # An unrelated permission dialog must not hold the status plugin's replies
    # hostage, including acknowledgement of an already-completed detach.
    home = Path(first.env["HOME"])
    pending = home / "unrelated-navigation.wasm"
    shutil.copyfile(home / ".local/share/zellij/plugins/pane-navigation.wasm", pending)
    origin = next(pane for pane in first.terminals() if pane["is_focused"])
    rendered = len(first.output)
    # A no-focus floating launch stays hidden, including its permission prompt.
    # Observe the actual request, then leave it unanswered behind the shell.
    pending_id = first.action("launch-plugin", "--floating", "file:" + str(pending)).strip()
    first.until("unrelated plugin requests permission", lambda:
                b"unrelated-navigation.wasm" in first.output[rendered:]
                and b"(y/n)" in first.output[rendered:].lower())
    first.action("focus-pane-id", f"terminal_{origin['id']}")
    first.until("original shell regains focus with permission unanswered", lambda:
                any(pane["id"] == origin["id"] and pane["is_focused"]
                    for pane in first.terminals()))
    plugins = {pane["id"] for pane in first.panes() if pane["is_plugin"]}

    def attached_ids():
        return {client for tab in first.tabs() for client in tab["other_focused_clients"]}

    def exited(terminal):
        try:
            waited, status = os.waitpid(terminal.pid, os.WNOHANG)
        except ChildProcessError:
            return True
        if waited:
            assert os.waitstatus_to_exitcode(status) == 0
        return bool(waited)

    def until(description, predicate):
        def observed():
            for terminal in clients[1:]:
                terminal.drain(0.01)
            return predicate()
        return first.until(description, observed)

    original = attached_ids()
    assert len(original) == 1
    panes = {pane["id"] for pane in first.terminals()}

    def attach():
        terminal = Terminal(first.binary, first.env, first.name, columns=SESSION_COLUMNS)
        clients.append(terminal)
        until("second attachment uses the live session", lambda:
              b"zellij-ready> " in terminal.output and len(attached_ids()) == 2)
        return terminal

    target = attach()
    target_id = (attached_ids() - original).pop()

    def choose(invoker=first):
        selected_id = (attached_ids() - original).pop()
        invoker.prefix(b"D")
        until("client chooser lists both real attachments", lambda:
              "Detach one client" in floating_screen(first)
              and f"Client {selected_id}" in floating_screen(first))
        # The two rows are sorted by native ID; select the second attachment.
        invoker.send(b"\x1b[B")

    choose()
    first.send(b"\x1b")
    until("cancel closes only the chooser", lambda:
          not any(p["is_floating"] for p in first.terminals()))
    assert attached_ids() == original | {target_id}
    assert not exited(target) and not exited(unrelated)
    choose()
    first.send(b"\r")
    until("only the selected client detaches", lambda:
          exited(target) and attached_ids() == original
          and not any(p["is_floating"] for p in first.terminals()))
    assert not exited(first) and not exited(unrelated)
    assert {pane["id"] for pane in first.terminals()} == panes

    old_attachment = attach()
    old_id = (attached_ids() - original).pop()
    assert old_id > target_id, "the pinned runtime must allocate a fresh attachment ID"
    choose()
    old_attachment.prefix(b"d")
    until("ordinary detach closes its own attachment", lambda:
          exited(old_attachment) and attached_ids() == original)
    replacement = attach()
    replacement_id = (attached_ids() - original).pop()
    assert replacement_id > old_id, "the reconnect must have a new native attachment ID"
    first.send(b"\r")
    until("old chooser entry rejects the replacement attachment", lambda:
          "selected attachment changed" in floating_screen(first))
    assert not exited(replacement) and not exited(first) and not exited(unrelated)
    assert attached_ids() == original | {replacement_id}
    first.send(b"\r")
    until("stale selection closes without side effects", lambda:
          not any(p["is_floating"] for p in first.terminals()))
    choose(replacement)
    replacement.send(b"\r")
    until("self-selection detaches and its acknowledged helper exits", lambda:
          exited(replacement) and attached_ids() == original
          and not any(p["is_floating"] for p in first.terminals()))
    reattached = attach()
    assert {pane["id"] for pane in first.terminals()} == panes
    reattached.prefix(b"d")
    until("ordinary detach remains unchanged after rejection", lambda:
          exited(reattached) and attached_ids() == original)
    assert {pane["id"] for pane in first.terminals()} == panes
    assert unrelated.action("list-clients").strip().splitlines()[1:]
    assert {pane["id"] for pane in first.panes() if pane["is_plugin"]} == plugins, \
        "Chooser requests must address existing status plugins without launching another"
    first.action("close-pane", "--pane-id", pending_id)
    print("Client detach: cancel preserves both attachments; selection closes exactly one; "
          "a stale entry cannot detach a replacement attachment with a new native ID; "
          "self-selection closes its helper and reattaches to the original panes; "
          "ordinary detach and another session survive; an unrelated pending permission "
          "does not block snapshots or detach acknowledgement.")


def popup_workflow(first, second, home):
    def popup_panes(terminal):
        # Native metadata also includes the suppressed built-in bars plugin.
        return [pane for pane in terminal.panes(POPUP) if not pane["is_plugin"]]

    first.prefix(b"r")
    first.send(b"popup-origin\r")
    first.until("distinct host tab label", lambda: first.tabs()[0]["name"] == "popup-origin")
    first.send(b"outer_token=untouched\r")
    check_frame(first.terminals()[0], 0)
    popup = open_popup(first)
    check_frame(popup_panes(first)[0], 0)
    first.send(b"mkdir -p \"$HOME/scratch\"; cd \"$HOME/scratch\"; popup_token=live-memory; "
               b"printf '%s\\n' \"$$\" > \"$HOME/popup-pid\"\r")
    first.until("record scratch shell PID", lambda: (home / "popup-pid").exists())
    pid = (home / "popup-pid").read_text().strip()
    expected = f"live-memory|{pid}|{home / 'scratch'}"
    popup_ids = {p["id"] for p in popup_panes(first)}
    assert len(popup_ids) == 1
    original = next(iter(popup_ids))
    first.prefix(b"v")
    first.until("popup splits into two tiled panes", lambda:
                len(popup_panes(first)) == 2)
    left, right = sorted(popup_panes(first), key=lambda pane: pane["pane_x"])
    assert left["id"] == original and left["pane_x"] < right["pane_x"]
    assert not left["is_floating"] and not right["is_floating"]
    check_frame(left, 1)
    check_frame(right, 1)
    first.until("split shell is ready", lambda:
                "zellij-ready>" in first.action("dump-screen", "--pane-id", str(right["id"]),
                                              session=POPUP))
    check_popup_colors(first, popup)
    first.send(b"popup_token=split-memory; printf '%s|%s|%s\\n' \"$popup_token\" \"$$\" \"$PWD\" "
               b"> \"$HOME/popup-split-state\"\r")
    first.until("split inherits scratch cwd", lambda:
                (home / "popup-split-state").exists())
    split_expected = (home / "popup-split-state").read_text().strip()
    assert split_expected.split("|")[0] == "split-memory"
    assert split_expected.split("|")[1] != pid
    assert split_expected.split("|")[2] == str(home / "scratch")
    first.prefix(b"s")
    first.until("popup also splits downward", lambda: len(popup_panes(first)) == 3)
    bottom = next(pane for pane in popup_panes(first)
                  if pane["id"] not in (original, right["id"]))
    assert bottom["pane_y"] > right["pane_y"] and bottom["pane_x"] == right["pane_x"]
    first.prefix(b"x")
    popup_ids.add(right["id"])
    first.until("close removes only the temporary popup split", lambda:
                {pane["id"] for pane in popup_panes(first)} == popup_ids)
    first.send(b"\x08")
    first.until("bare Ctrl-h navigation returns to the original popup shell", lambda:
                next(pane for pane in popup_panes(first) if pane["is_focused"])["id"] == original)
    # A real scrollback journey: the target is outside the viewport before the
    # keys run, so a key sent through to the shell cannot accidentally pass.
    first.send(b"printf 'popup-history-%03d\\n' $(seq 1 160)\r")
    def screen():
        return first.action("dump-screen", "--pane-id", str(original), session=POPUP)
    first.until("history fills the popup viewport", lambda: "popup-history-160" in screen())
    assert "popup-history-001" not in screen()
    first.action("switch-mode", "scroll", session=POPUP)
    first.send(b"g")
    first.until("scroll mode reaches old popup output", lambda: "popup-history-001" in screen())
    first.send(b"/")
    first.send(b"popup-history-080\r")
    first.until("search finds output outside the initial viewport", lambda:
                "popup-history-080" in screen())
    first.send(b"q")
    first.until("leaving search returns to live output", lambda: "popup-history-160" in screen())
    first.action("edit-scrollback", "--ansi", session=POPUP)
    def editor_ready():
        for pane in popup_panes(first):
            if pane["id"] in popup_ids:
                continue
            contents = first.action("dump-screen", "--pane-id", str(pane["id"]), session=POPUP)
            # The PTY is not a terminal emulator replying to Neovim's DSR
            # probe. Acknowledge its startup notice before inspecting the file.
            if "Press ENTER or type command" in contents:
                first.send(b"\r")
            elif "popup-history" in contents:
                return True
        return False
    first.until("scrollback opens in the configured editor", editor_ready)
    # Ask the actual editor to save its buffer: this proves it received the
    # history, rather than just observing another terminal pane being created.
    first.send(b":w! ~/popup-history.txt\r")
    first.until("editor receives the popup history", lambda:
                (home / "popup-history.txt").exists()
                and "popup-history-001" in (home / "popup-history.txt").read_text()
                and "popup-history-160" in (home / "popup-history.txt").read_text())
    first.send(b":q!\r")
    first.until("closing the editor restores the live popup panes", lambda:
                {pane["id"] for pane in popup_panes(first)} == popup_ids)
    # Tab controls need the shared layout's visible bar, not just bindings.
    first.prefix(b"c")
    first.until("popup creates an ordinary tab", lambda:
                len(json.loads(first.action("list-tabs", "--json", session=POPUP))) == 2)
    first.prefix(b"r")
    first.send(b"popup-controls\r")
    first.until("popup tab bar renders its renamed tab", lambda:
                any(tab["name"] == "popup-controls" and tab["active"]
                    for tab in json.loads(first.action("list-tabs", "--json", session=POPUP)))
                and b"1:popup-controls" in first.output)
    first.prefix(b"x")
    first.until("closing the temporary tab preserves both scratch panes", lambda:
                {pane["id"] for pane in popup_panes(first)} == popup_ids)
    prove_popup(first, home, expected, "popup-after-controls")
    rendered = len(first.output)
    first.prefix(b"u")
    # FocusHostSession queues a frame; its completion is not the host's
    # completed handoff. Observe the fresh, non-italic host tab before keys.
    first.until("host tab regains keyboard focus", lambda:
                tab_is_dimmed(first, "popup-origin", rendered) is False)
    first.prefix(b"r")
    first.send(b"host-controls\r")
    first.until("nested escape returns control to the host", lambda: first.tabs()[0]["name"] == "host-controls")
    rendered = len(first.output)
    first.prefix(b"i")
    first.until("host tab shows returned guest focus", lambda:
                tab_is_dimmed(first, "host-controls", rendered) is True)
    prove_popup(first, home, expected, "popup-after-focus-return")
    hide_popup(first, b"D")

    first.prefix(b"c")
    first.until("second outer tab", lambda: len(first.tabs()) == 2)
    name_host_tab(first, "popup-other-host-tab")
    open_popup(first)
    prove_popup(first, home, expected, "popup-other-tab")
    hide_popup(first, b"d")
    name_host_tab(second, "popup-other-host-session")
    open_popup(second)
    prove_popup(second, home, expected, "popup-other-session")
    assert {p["id"] for p in popup_panes(second)} == popup_ids
    second.prefix(b"l")
    # Native focus metadata can retain other client focus; the following shell
    # proof establishes which live pane actually receives this client's keys.
    second.until("reopened popup can focus its surviving split", lambda:
                 any(pane["id"] == right["id"] and pane["is_focused"]
                     for pane in popup_panes(second)))
    prove_popup(second, home, split_expected, "popup-split-other-session")
    second.prefix(b"x")
    second.until("closing a surviving split keeps the original shell", lambda:
                 {pane["id"] for pane in popup_panes(second)} == {original})
    check_frame(popup_panes(second)[0], 0)
    prove_popup(second, home, expected, "popup-after-split-close")
    hide_popup(second)
    print("Popup: native splits, bare navigation, scroll/search, scrollback editing and tab keys "
          "work inside the floating view; both shells retain "
          "their PID, unexported state and cwd across hiding, another tab, and another "
          "outer session. Closing a split preserves the original shell.")
    return expected


def shutdown_workflow(clients, names, home, popup_expected):
    first, second = clients[:2]
    def confirmation(terminal):
        terminal.prefix(b"\x11")
        terminal.until("shutdown displays its explicit target", lambda:
                       "Type SHUTDOWN" in floating_screen(terminal)
                       and terminal.name in "".join(floating_screen(terminal).split()))
        return next(p for p in terminal.terminals() if p["is_floating"])

    original = {p["id"] for p in second.terminals()}
    confirmation(second)
    second.send(b"\r")
    second.until("cancel keeps original session attached", lambda:
                 {p["id"] for p in second.terminals()} == original
                 and bool(second.action("list-clients").strip().splitlines()[1:]))
    stale_pane = confirmation(second)
    original_name = second.name
    renamed = original_name + "-renamed"
    names.append(renamed)
    second.action("rename-session", renamed)
    second.name = renamed
    replacement = Terminal(first.binary, first.env, original_name, columns=SESSION_COLUMNS)
    clients.append(replacement)
    replacement.until("replacement session starts", lambda: b"zellij-ready> " in replacement.output)
    # Recreate the same visible workspace and command IDs. The old tuple-only
    # guard matched this new server and killed it after a stale confirmation.
    name_host_tab(replacement, "popup-replacement-host")
    open_popup(replacement)
    hide_popup(replacement)
    confirmation(replacement)
    replacement.send(b"\r")
    replacement.until("replacement cancellation completes", lambda:
                      not any(p["is_floating"] for p in replacement.terminals()))
    new_pane = confirmation(replacement)
    weak_identity = ("id", "tab_id", "terminal_command", "pane_cwd")
    assert [stale_pane.get(k) for k in weak_identity] == [new_pane.get(k) for k in weak_identity]
    second.send(b"SHUTDOWN\r")
    second.until("renamed/replaced target rejects stale confirmation", lambda:
                 "renamed or replaced" in floating_screen(second))
    assert replacement.action("list-clients").strip().splitlines()[1:]
    assert second.action("list-clients").strip().splitlines()[1:]
    second.send(b"\r")
    second.until("stale confirmation closes", lambda:
                 not any(p["is_floating"] for p in second.terminals()))
    replacement.send(b"SHUTDOWN\r")
    def target_stopped():
        replacement.drain()
        waited, status = os.waitpid(replacement.pid, os.WNOHANG)
        if waited:
            assert os.waitstatus_to_exitcode(status) == 0
        return bool(waited)
    first.until("only the confirmed session stops", target_stopped)
    sessions = subprocess.run([first.binary, "list-sessions", "--no-formatting"], env=first.env,
                              capture_output=True, text=True, check=True).stdout.splitlines()
    assert any(line.startswith(first.name + " [Created ") for line in sessions)
    assert not any(line.startswith(original_name + " [Created ") and "EXITED" not in line
                   for line in sessions)
    assert second.action("list-clients").strip().splitlines()[1:]
    assert first.action("list-clients").strip().splitlines()[1:]
    first.action("go-to-tab", "1")
    first.send(b"printf '%s\\n' \"$outer_token\" > \"$HOME/outer-proof\"\r")
    first.until("other session retains its shell state", lambda:
                (home / "outer-proof").exists() and (home / "outer-proof").read_text().strip() == "untouched")
    open_popup(first)
    prove_popup(first, home, popup_expected, "popup-after-shutdown")
    hide_popup(first)
    print("Shutdown: cancellation and stale rename/recreate confirmation preserve clients; "
          "valid confirmation ends only its original target while other sessions and the popup survive.")


def ancestor_navigation_workflow(binary):
    """Selecting an outer attention item must preserve the nested attachment."""
    with tempfile.TemporaryDirectory(prefix="zj-ancestor-", dir="/tmp") as directory:
        base = Path(directory).resolve()
        home = base / "home"
        home.mkdir()
        runtime = base / "run"
        runtime.mkdir(mode=0o700)
        temp = base / "tmp"
        temp.mkdir()
        config = base / "config.kdl"
        config.write_text(
            'default_shell "/bin/sh"\ndefault_mode "locked"\n'
            'nested_session_handling "descend"\nsession_serialization false\n'
            'show_startup_tips false\nshow_release_notes false\n'
            'attention { idle_rule "watched"; startup_card "never"; }\n'
            'keybinds clear-defaults=true {\n'
            '  locked {\n    bind "Ctrl f" { SwitchToMode "Tmux"; }\n  }\n'
            '  tmux {\n'
            '    bind "Esc" { SwitchToMode "Locked"; }\n'
            '    bind "b" { SwitchToMode "Locked"; ToggleSessionCard; }\n'
            '    bind "Q" { SwitchToMode "Locked"; SwitchSession name="fixture-host" close_current=true; }\n'
            '    bind "U" { SwitchToMode "Locked"; SwitchSession name="fixture-other"; }\n'
            '  }\n}\n'
        )
        env = {
            **os.environ, "HOME": str(home), "SHELL": "/bin/sh", "PS1": "fixture-ready> ",
            "TERM": "xterm-256color", "XDG_CONFIG_HOME": str(base / "config"),
            "XDG_CACHE_HOME": str(base / "cache"), "XDG_DATA_HOME": str(base / "data"),
            "XDG_STATE_HOME": str(base / "state"), "ZELLIJ_SOCKET_DIR": str(runtime),
            "TMPDIR": str(temp), "ZELLIJ_PEER_SCAN_INTERVAL_MS": "50",
        }
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_NESTED_ATTACH",
                    "ZELLIJ_CONFIG_DIR", "ZELLIJ_CONFIG_FILE", "TMUX", "TMUX_PANE",
                    "SSH_CONNECTION", "SSH_TTY", "ENV", "BASH_ENV"):
            env.pop(key, None)
        names = ("fixture-host", "fixture-guest", "fixture-other", "fixture-cleanup",
                 "fixture-stale", "fixture-replacement")
        subprocess.run([sys.executable, str(ROOT / "scripts/make/zellij-config.py"),
                        str(home)], env=env, check=True)
        clients = []
        wrapper = None
        log = temp / f"zellij-{os.getuid()}" / "zellij-log/zellij.log"

        def attach(name, attachment_env=None):
            client = Terminal(
                binary, attachment_env or env, name,
                command=[binary, "--config", str(config), "--layout-string", "layout { pane; }",
                         "attach", "--create", name],
                install_navigation=False,
            )
            clients.append(client)
            client.until("fixture shell is ready", lambda: b"fixture-ready> " in client.output)
            return client

        def nested_name(host):
            return next((p.get("nested_session_name") for p in host.panes()
                         if p["id"] == int(wrapper.removeprefix("terminal_"))
                         and not p["is_plugin"]), None)

        try:
            host = attach(names[0])
            host.send(b"printf '\\033]7501;state=blocked:kind=question:app=fixture:msg=cGFyZW50LW5lZWRzLXlvdQ==\\007'\r")
            host.until("host needs attention", lambda: any(
                p.get("attention", {}).get("status") == "NeedsYou" for p in host.panes()))
            wrapper = host.action(
                "new-pane", "--floating", "--", "/usr/bin/env",
                "-u", "ZELLIJ", "-u", "ZELLIJ_SESSION_NAME", "-u", "ZELLIJ_PANE_ID",
                binary, "--config", str(config), "--layout-string", "layout { pane; }",
                "attach", "--create", names[1],
            ).strip().split()[-1]
            host.until("nested guest is acknowledged", lambda:
                       nested_name(host) == names[1]
                       and log.exists()
                       and 'ancestry ["fixture-host"]' in log.read_text(errors="replace"))
            # Registration can precede the first shell render in the nested client.
            host.until("guest shell is ready", lambda:
                       "fixture-ready>" in host.action("dump-screen", session=names[1]))
            host.send(b"navigation_token=preserved; printf '%s|%s\\n' \"$$\" \"$navigation_token\" > \"$HOME/before\"\r")
            host.until("guest shell state is captured", lambda: (home / "before").exists())
            expected = (home / "before").read_text()
            original_clients = host.action("list-clients", session=names[1])
            original_panes = {p["id"] for p in host.panes(session=names[1]) if not p["is_plugin"]}
            host.drain(3.2)
            rendered = len(host.output)
            host.prefix(b"b")
            host.until("attention menu lists the host item", lambda:
                       b"parent-nee" in host.output[rendered:]
                       and b"go" in host.output[rendered:])
            host.send(b"\r")
            host.until("menu rejects the ancestor or exposes the old defect", lambda:
                       b"containing session" in host.output[rendered:]
                       or nested_name(host) == names[0])
            assert nested_name(host) == names[1], "attention menu attached the host inside itself"
            assert host.action("list-clients", session=names[1]) == original_clients
            host.send(b"\r")
            host.send(b"printf '%s|%s\\n' \"$$\" \"$navigation_token\" > \"$HOME/after\"\r")
            host.until("same shell survives rejected navigation", lambda:
                       (home / "after").exists() and (home / "after").read_text() == expected)
            assert {p["id"] for p in host.panes(session=names[1]) if not p["is_plugin"]} == original_panes
            offset = log.stat().st_size
            host.prefix(b"Q")
            host.until("close-current also rejects the ancestor", lambda:
                       "containing session" in log.read_text(errors="replace")[offset:])
            host.until("guest remains registered after close-current rejection", lambda: nested_name(host) == names[1])
            assert host.action("list-clients", session=names[1]) == original_clients
            host.send(b"\r")

            ordinary = attach(names[1])
            ordinary.drain(3.2)
            ordinary.prefix(b"Q")
            ordinary.until("independent client switches to the host", lambda:
                           len(host.action("list-clients", session=names[1]).splitlines()) == 2
                           and len(host.action("list-clients").splitlines()) == 3)
            assert nested_name(host) == names[1]
            other = attach(names[2])
            host.drain(3.2)
            host.prefix(b"U")
            host.until("nested client can switch to an unrelated session", lambda:
                       nested_name(host) == names[2])
            assert {p["id"] for p in host.panes(session=names[1]) if not p["is_plugin"]} == original_panes
            assert (home / "before").read_text() == expected

            cleanup = attach(names[3])
            cleanup.drain(3.2)
            cleanup.prefix(b"Q")
            cleanup.until("confirmed handoff closes only the untouched source", lambda:
                          names[3] not in subprocess.run(
                              [binary, "list-sessions", "--no-formatting", "--short"],
                              env=env, capture_output=True, text=True, timeout=5).stdout.splitlines())
            assert len(host.action("list-clients").splitlines()) == 4

            initial_shell = base / "source-init.sh"
            initial_shell.write_text(
                'navigation_token=preserved; printf "%s|%s\n" "$$" "$navigation_token" > "$HOME/source-before"\n')
            source = attach(names[4], {**env, "ENV": str(initial_shell)})
            source.until("untouched source shell has initial state", lambda: (home / "source-before").exists())
            source_state = (home / "source-before").read_text()
            original_source_panes = {p["id"] for p in source.panes() if not p["is_plugin"]}
            target = attach(names[5])
            source.drain(3.2)
            source.prefix(b"\x1b")
            source.drain(0.1)
            # Pause only this fixture's client so the validated target can be replaced before it reconnects.
            os.kill(source.pid, signal.SIGSTOP)
            try:
                source.action("switch-session", names[5], "--close-current")
                subprocess.run([binary, "kill-session", "--", names[5]], env=env,
                               capture_output=True, timeout=5, check=True)
                replacement = attach(names[5])
                replacement.send(b'replacement_token=alive; printf "%s|%s\\n" "$$" "$replacement_token" > "$HOME/replacement-before"\r')
                replacement.until("replacement shell is captured", lambda: (home / "replacement-before").exists())
                replacement_state = (home / "replacement-before").read_text()
            finally:
                os.kill(source.pid, signal.SIGCONT)
            source.until("changed target is rejected", lambda: b"destination session changed" in source.output)
            assert {p["id"] for p in source.panes() if not p["is_plugin"]} == original_source_panes
            replacement.send(b'printf "%s|%s\\n" "$$" "$replacement_token" > "$HOME/replacement-after"\r')
            replacement.until("replacement shell survives the stale handoff", lambda:
                              (home / "replacement-after").exists()
                              and (home / "replacement-after").read_text() == replacement_state)
            recovered = attach(names[4])
            recovered.send(b'printf "%s|%s\\n" "$$" "$navigation_token" > "$HOME/source-after"\r')
            recovered.until("failed handoff preserves the source shell", lambda:
                            (home / "source-after").exists()
                            and (home / "source-after").read_text() == source_state)
            print("PASS: ancestor-menu and close-current rejection preserve the client, pane and shell; independent/unrelated navigation and confirmed cleanup work; target replacement preserves both sessions' shells.")
        except subprocess.CalledProcessError as error:
            raise AssertionError(f"{error}\n{error.stdout}\n{error.stderr}") from error
        finally:
            if clients and wrapper:
                try:
                    clients[0].action("close-pane", "--pane-id", wrapper)
                except Exception:
                    pass
            for name in names:
                subprocess.run([binary, "kill-session", "--", name], env=env,
                               capture_output=True, timeout=5)
            for client in clients:
                client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--popup-only", action="store_true",
                        help="exercise the shared popup without unrelated client/shutdown checks")
    parser.add_argument("--ancestor-navigation-only", action="store_true",
                        help="check native nested attention navigation without helper plugins")
    parser.add_argument("--binary", help="candidate Zellij runtime to exercise")
    args = parser.parse_args()
    binary = args.binary or shutil.which("zellij")
    if args.ancestor_navigation_only:
        assert binary, "Install Zellij or pass --binary"
        ancestor_navigation_workflow(binary)
        return
    if not args.popup_only:
        assert binary, "Install Zellij or pass --binary"
        ancestor_navigation_workflow(binary)
    assert binary and shutil.which("fzf") and shutil.which("nvim"), \
        "Install the pinned Zellij runtime, fzf and Neovim before make test-zellij-sessions"
    with tempfile.TemporaryDirectory(prefix="zj-session-", dir="/tmp") as directory:
        temporary = Path(directory).resolve()
        home = temporary / "home"
        home.mkdir()
        # Exercise the real editor with private state and no unrelated plugins.
        editor_config = home / ".config/nvim"
        editor_config.mkdir(parents=True)
        (editor_config / "init.lua").write_text(
            'vim.opt.swapfile = false\nvim.opt.shadafile = "NONE"\n')
        runtime = temporary / "run"
        runtime.mkdir(mode=0o700)
        temp_files = temporary / "tmp"
        temp_files.mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(home), "SHELL": "/bin/sh",
               "PS1": "${ZELLIJ_SESSION_NAME}:zellij-ready> ",
               "TERM": "xterm-256color", "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(temporary / "cache"),
               "XDG_STATE_HOME": str(temporary / "state"),
               "XDG_DATA_HOME": str(temporary / "data"), "XDG_RUNTIME_DIR": str(runtime),
               "ZELLIJ_SOCKET_DIR": str(runtime), "TMPDIR": str(temp_files),
               "PATH": str(home / ".local/bin") + os.pathsep + os.environ["PATH"]}
        workflow["preserve_rust_homes"](env)
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_CONFIG_DIR",
                    "ZELLIJ_CONFIG_FILE", "ZELLIJ_NESTED_ATTACH", "SSH_CONNECTION", "SSH_TTY",
                    "TMUX", "TMUX_PANE", "FZF_DEFAULT_OPTS",
                    "FZF_DEFAULT_OPTS_FILE", "FZF_DEFAULT_COMMAND", "ENV", "BASH_ENV"):
            env.pop(key, None)
        configured = subprocess.run(["make", "--no-print-directory", "zellij-status", "zellij"],
                                    cwd=ROOT, env=env, capture_output=True, text=True)
        assert configured.returncode == 0, configured.stdout + configured.stderr
        subprocess.run([binary, "setup", "--check"], env=env, check=True,
                       capture_output=True, text=True)
        names = ["first-" + temporary.name, "second-" + temporary.name]
        clients = []
        try:
            if not args.popup_only:
                prove_popup_startup(binary, env, runtime)
            for name in names:
                terminal = Terminal(binary, env, name, columns=SESSION_COLUMNS)
                clients.append(terminal)
                terminal.grant_status_permissions()
                terminal.until("outer shell starts", lambda:
                               b"zellij-ready> " in terminal.output and len(terminal.terminals()) == 1)
            first, second = clients
            if not args.popup_only:
                detach_workflow(clients)
            expected = popup_workflow(first, second, home)
            if not args.popup_only:
                shutdown_workflow(clients, names, home, expected)
        finally:
            # All names live only in this test's private socket directory.
            for name in [*names, POPUP]:
                subprocess.run([binary, "kill-session", "--", name], env=env,
                               capture_output=True, timeout=5)
            for client in clients:
                client.close()


if __name__ == "__main__":
    main()
