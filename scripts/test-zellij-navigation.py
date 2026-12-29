#!/usr/bin/env python3
"""Accept smart pane navigation through installed Zsh, Neovim and Zellij.

Uses the pinned Navigator plugin, real terminal keystrokes and a private session.
Requires Neovim 0.12+, Zsh, the pinned Zellij 0.46.0 runtime, git, and public GitHub access.
"""

from contextlib import closing
import hashlib
import importlib
import json
import os
from pathlib import Path
import shlex
import shutil
import socket as ipc
import sqlite3
import subprocess
import tempfile
import tomllib
import urllib.request


workflow = importlib.import_module("test-zellij")
ROOT, Terminal, PROMPT = workflow.ROOT, workflow.Terminal, workflow.PROMPT


def check_client_contract(client, runtime_revision):
    source = json.loads((client / "protocol/source.json").read_text())
    if source["revision"] == runtime_revision:
        return
    files = ("common_types.proto", "client_to_server.proto", "server_to_client.proto",
             "app_control.proto", "pane_mirror.proto")
    for name in files:
        url = (f"https://raw.githubusercontent.com/lanej/zellij/{runtime_revision}/"
               f"zellij-utils/src/client_server_contract/{name}")
        with urllib.request.urlopen(url, timeout=30) as response:
            runtime_contract = response.read()
        assert (client / "protocol" / name).read_bytes() == runtime_contract, (
            f"Lua client protobuf contract differs from the pinned runtime: {name}; "
            "update the pinned client dependency")


def main():
    for name in ("zellij", "nvim", "zsh", "git"):
        assert shutil.which(name), f"Install {name} before testing pane navigation"
    with tempfile.TemporaryDirectory(prefix="zj-nav-", dir="/tmp") as directory:
        work = Path(directory).resolve()
        home, runtime, temporary = work / "home", work / "run", work / "tmp"
        for path in (home, runtime, temporary):
            path.mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(home), "SHELL": shutil.which("zsh"),
               "TERM": "xterm-256color", "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_STATE_HOME": str(work / "state"), "XDG_RUNTIME_DIR": str(runtime),
               "ZELLIJ_SOCKET_DIR": str(runtime), "TMPDIR": str(temporary),
               "PATH": str(home / ".local/bin") + os.pathsep + os.environ["PATH"]}
        workflow.preserve_rust_homes(env)
        for key in ("ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "ZELLIJ_CONFIG_DIR",
                    "ZELLIJ_CONFIG_FILE", "TMUX", "TMUX_PANE", "NVIM", "NVIM_LISTEN_ADDRESS",
                    "ZELLIJ_SESSION_ID", "ZELLIJ_SOCKET_PATH", "ENV", "BASH_ENV", "TERM_PROGRAM"):
            env.pop(key, None)
        subprocess.run(["make", "--no-print-directory", "zsh-config", "vim-config"],
                       cwd=ROOT, env=env, check=True, capture_output=True, text=True)
        # Upgrade an already configured shell: the documented Zellij setup
        # command must install its key bindings as well as its CLI helpers.
        (home / ".local/share/zsh/zellij-navigation.zsh").unlink()
        subprocess.run(["make", "--no-print-directory", "zellij"],
                       cwd=ROOT, env=env, check=True, capture_output=True, text=True)
        config = home / ".config/zellij/config.kdl"
        legacy_config = config.resolve().name == "config-legacy.kdl"
        configuration = config.read_text()
        config.unlink()
        config.write_text(configuration)
        binary = shutil.which("zellij")
        env["NAVIGATION_WORK"] = str(work)
        # The actual installed zshrc activates the integration. Omit unrelated
        # account/profile setup and replace only its prompt in this fixture.
        (home / ".profile").unlink()
        zdot = work / "zdot"
        zdot.mkdir()
        (zdot / ".zshenv").write_text("unsetopt globalrcs\n")
        (zdot / ".zshrc").write_text('DOTFILES_ZSH_PROMPT=""\nsource "$HOME/.zshrc"\nPS1='
                                    + shlex.quote(PROMPT.decode()) + "\n")
        env["ZDOTDIR"] = str(zdot)
        plugin = work / "Navigator.nvim"
        revision = json.loads((ROOT / "nvim/lazy-lock.json").read_text())["Navigator.nvim"]["commit"]
        subprocess.run(["git", "init", "-q", str(plugin)], check=True, env=env)
        subprocess.run(["git", "-C", str(plugin), "fetch", "-q", "--depth=1",
                        "https://github.com/numToStr/Navigator.nvim.git", revision], check=True, env=env)
        subprocess.run(["git", "-C", str(plugin), "checkout", "-q", "--detach", "FETCH_HEAD"], check=True, env=env)
        env["NAVIGATOR_RUNTIME"] = str(plugin)
        client = Path(os.environ["ZELLIJ_CLIENT_RUNTIME"]) if os.environ.get("ZELLIJ_CLIENT_RUNTIME") else work / "zellij-client.nvim"
        if not os.environ.get("ZELLIJ_CLIENT_RUNTIME"):
            client_revision = json.loads((ROOT / "nvim/lazy-lock.json").read_text())["zellij-client.nvim"]["commit"]
            subprocess.run(["git", "init", "-q", str(client)], check=True, env=env)
            subprocess.run(["git", "-C", str(client), "fetch", "-q", "--depth=1",
                            "https://github.com/lanej/zellij-client.nvim.git", client_revision], check=True, env=env)
            subprocess.run(["git", "-C", str(client), "checkout", "-q", "--detach", "FETCH_HEAD"], check=True, env=env)
        runtime_revision = tomllib.loads((ROOT / "bootstrap/tools.toml").read_text())["tools"]["zellij"]["patched_revision"]
        check_client_contract(client, runtime_revision)
        env["ZELLIJ_CLIENT_RUNTIME"] = str(client)
        editing = work / "editing.txt"
        editing.write_text("Navigation fixture\n")
        env["NAVIGATION_FILE"] = str(editing)
        init = work / "init.lua"
        init.write_text('''
vim.opt.runtimepath:prepend(vim.env.HOME .. "/.config/nvim")
vim.opt.runtimepath:append(vim.env.NAVIGATOR_RUNTIME)
vim.opt.runtimepath:append(vim.env.ZELLIJ_CLIENT_RUNTIME)
vim.opt.swapfile = false
local module = require("pane-navigation")
local original_new = module.new
module.new = function(api, ...)
    _G.zellij_acceptance_client = api
    local client = original_new(api, ...)
    local navigate = client.navigate
    client.navigate = function(self, direction)
        local function send()
            local start = vim.uv.hrtime()
            navigate(self, direction, function(result)
                vim.g.navigation_results = (vim.g.navigation_results or 0) + 1
                vim.g.navigation_latency_us = (vim.uv.hrtime() - start) / 1000
            end)
        end
        local work = vim.env.NAVIGATION_WORK
        if vim.uv.fs_stat(work .. "/query-armed") then
            vim.fn.delete(work .. "/query-armed")
            vim.fn.writefile({}, work .. "/query-blocked")
            local function release()
                if vim.uv.fs_stat(work .. "/query-release") then
                    send()
                else
                    vim.defer_fn(release, 10)
                end
            end
            release()
        else
            send()
        end
        return self
    end
    return client
end
vim.system = function() error("Pane navigation launched a subprocess") end
require("pane-navigation").setup()
function _G.test_disconnect(stale)
    local path = vim.env.NAVIGATION_WORK .. "/disconnect"
    local stat = assert(vim.uv.fs_lstat(path))
    local api = require("zellij").new({ path, stat.dev, stale and stat.ino + 1 or stat.ino }, {
        terminal_id = tonumber(vim.env.ZELLIJ_PANE_ID), resolve = require("zellij.session"),
    })
    local backend = original_new(api, function() end)
    backend:navigate("l", function(result)
        vim.g.recovery_result = result
        api:close()
    end)
    return true
end
vim.cmd.edit(vim.env.NAVIGATION_FILE)
vim.cmd("vsplit")
vim.cmd("wincmd h")
''')
        # Keep native scrollback editing isolated from unrelated editor
        # plugins; the editor under test still uses the installed integration.
        env["NVIM_APPNAME"] = "navigation-scrollback"
        scrollback_config = home / ".config" / env["NVIM_APPNAME"]
        scrollback_config.mkdir()
        (scrollback_config / "init.lua").write_text(
            'vim.opt.runtimepath:prepend(vim.env.HOME .. "/.config/nvim")\n'
            'vim.opt.runtimepath:append(vim.env.NAVIGATOR_RUNTIME)\n'
            'vim.opt.runtimepath:append(vim.env.ZELLIJ_CLIENT_RUNTIME)\n'
            'vim.opt.swapfile = false\nrequire("pane-navigation").setup()\n')
        outside = subprocess.run(["zsh", "-d", "-i", "-c", "bindkey -M viins '^H'"],
                                 env=env, text=True, capture_output=True, check=True, timeout=5)
        assert '"^H" backward-delete-char' in outside.stdout, outside
        subprocess.run(["nvim", "--headless", "-u", str(init), "-i", "NONE",
                        '+lua vim.cmd.normal(vim.api.nvim_replace_termcodes("<C-l>", true, false, true)); assert(vim.fn.winnr() == 2)',
                        "+qa!"], env=env, text=True, capture_output=True, check=True, timeout=5)
        socket = work / "nvim.sock"
        name = "navigation-" + work.name
        terminal = Terminal(binary, env, name)
        try:
            if not legacy_config:
                terminal.grant_status_permissions()
            terminal.until("installed Zsh starts", lambda:
                           PROMPT in terminal.output and len(terminal.terminals()) == 1)
            terminal.prefix(b"v")
            terminal.until("two Zellij panes", lambda: len(terminal.terminals()) == 2)
            panes = sorted(terminal.terminals(), key=lambda p: p["pane_x"])
            left, right = panes[0]["id"], panes[1]["id"]
            terminal.until("the new Zsh prompt is ready", lambda:
                           PROMPT.decode().strip() in terminal.action("dump-screen", "--pane-id", f"terminal_{right}"))

            def focused():
                current = json.loads(terminal.action("current-tab-info", "--json"))["tab_id"]
                return next(p["id"] for p in terminal.terminals()
                            if p["tab_id"] == current and p["is_focused"])

            def editor(expression):
                result = subprocess.run(["nvim", "--server", str(socket), "--remote-expr", expression],
                                        env=env, text=True, capture_output=True, timeout=2)
                result.check_returncode()
                return result.stdout.strip()

            for mode_keys in (b"[", b"/Navigation\r"):
                terminal.prefix(mode_keys)
                terminal.send(b"\x08")
                terminal.until("native copy/search navigation reaches the left pane", lambda: focused() == left)
                terminal.send(b"\x0c")
                terminal.until("native navigation returns to application mode", lambda: focused() == right)

            terminal.send(b"\x08")
            terminal.until("bare Ctrl-h moves from the Zsh prompt", lambda: focused() == left)
            terminal.send((shlex.join(["nvim", "-u", str(init), "-i", "NONE", "--listen", str(socket)]) + "\r").encode())
            terminal.until("Neovim opens two splits", lambda: socket.exists() and editor('winnr("$")') == "2")
            first_path = Path(editor("$ZELLIJ_SOCKET_PATH"))
            assert first_path.is_socket() and first_path.name == editor("$ZELLIJ_SESSION_ID")
            assert first_path.parent == runtime / "contract_version_1"
            other_name = name + "-other"
            other = Terminal(binary, {**env, "ZELLIJ_SOCKET_PATH": str(first_path),
                                      "ZELLIJ_SESSION_ID": first_path.name}, other_name)
            try:
                if not legacy_config:
                    other.grant_status_permissions()
                other.until("second session starts", lambda: PROMPT in other.output)
                target = work / "other-endpoint"
                other.send(('print -r -- "$ZELLIJ_SESSION_ID" "$ZELLIJ_SOCKET_PATH" > ' +
                            shlex.quote(str(target)) + "\r").encode())
                other.until("second pane exports its endpoint", lambda:
                            target.exists() and len(target.read_text().split()) == 2)
                other_id, other_path = target.read_text().split()
                assert Path(other_path).is_socket() and Path(other_path).name == other_id
                assert Path(other_path).parent == first_path.parent and other_id != first_path.name
                assert first_path.is_socket()
                baseline = os.environ.get("ZELLIJ_BENCH_BASE", "")
                if baseline or os.environ.get("GITHUB_ACTIONS"):
                    result = work / "bench.json"
                    done = work / "bench.done"
                    command = shlex.join(["python3", str(ROOT / "scripts/benchmark-zellij-client.py"),
                                           baseline, str(ROOT / "zellij/target/release/lane-zellij")])
                    other.send((command + " >" + shlex.quote(str(result)) +
                                " 2>&1; echo $? >" + shlex.quote(str(done)) + "\r").encode())
                    import time
                    deadline = time.monotonic() + 60
                    while not (done.exists() and done.stat().st_size):
                        other.drain()
                        if time.monotonic() >= deadline:
                            raise TimeoutError(result.read_text() if result.exists() else "Benchmark did not start")
                    print("Zellij live IPC benchmark", result.read_text(), flush=True)
                    assert done.read_text().strip() == "0"
                # Reject just the name write in this isolated session index.
                # CLI lookup stays available to verify the original name still works.
                endpoint = Path(other_path)
                before = endpoint.stat()
                setup = subprocess.check_output([binary, "setup", "--check"], env=env, text=True)
                cache = Path(next(line.removeprefix("[CACHE DIR]: ") for line in setup.splitlines()
                                  if line.startswith("[CACHE DIR]: ")))
                digest = hashlib.sha256(os.fsencode(endpoint.parent)).hexdigest()[:12]
                index = cache / "contract_version_1" / f"session_index-{digest}.sqlite"
                assert index.is_file(), index
                with closing(sqlite3.connect(index, isolation_level=None)) as db:
                    db.execute("""CREATE TRIGGER reject_rename BEFORE UPDATE OF name ON sessions
                                  WHEN NEW.name = 'rejected-rename'
                                  BEGIN SELECT RAISE(ABORT, 'injected rename failure'); END""")
                    try:
                        other.action("rename-session", "rejected-rename")
                    except subprocess.CalledProcessError as error:
                        assert "injected rename failure" in error.stderr, error.stderr
                    else:
                        raise AssertionError("Rename succeeded despite index failure")
                    finally:
                        db.execute("DROP TRIGGER reject_rename")
                assert os.path.samestat(before, endpoint.stat())
                assert other.terminals(), "Original name no longer reaches the session"
                other.action("rename-session", "accepted-rename")
                other.name = other_name = "accepted-rename"
                assert other.terminals() and os.path.samestat(before, endpoint.stat())
                print("PASS: failed and successful renames preserve the live socket", flush=True)
                print("PASS: two sessions export distinct owned endpoints in one directory", flush=True)
            finally:
                subprocess.run([binary, "kill-session", other_name], env=env, capture_output=True, timeout=5)
                other.close()
            editor("luaeval('(function() zellij_acceptance_client:request({query_tab_names={}}, {expect_output=true}, function(err, value) vim.g.zellij_public_error=err; vim.g.zellij_public_tabs=value end); return true end)()')")
            terminal.until("the reusable API lists tab names", lambda:
                           "home" in editor("get(g:, 'zellij_public_tabs', '')"))
            assert editor("get(g:, 'zellij_public_error', '')") == ""

            terminal.send(b"\x0c")
            terminal.until("Ctrl-l moves inside Neovim first", lambda: editor("winnr()") == "2")
            assert focused() == left
            terminal.send(b"\x0c")
            terminal.until("Ctrl-l crosses the editor boundary", lambda: focused() == right)
            terminal.until("the server acknowledges direct IPC", lambda:
                           int(editor("get(g:, 'navigation_results', 0)")) > 0)
            print("Direct socket navigation acknowledgement:", editor("g:navigation_latency_us"), "microseconds", flush=True)
            terminal.send(b"\x08")
            terminal.until("Ctrl-h returns from Zsh to Neovim", lambda: focused() == left)
            assert editor('winnr("$")') == "2"
            terminal.send(b"\x08")
            terminal.until("Ctrl-h returns to the editor's left split", lambda: editor("winnr()") == "1")

            # Losing a focus reply is ambiguous. Never replay into the real session.
            with ipc.socket(ipc.AF_UNIX, ipc.SOCK_STREAM) as listener:
                listener.bind(str(work / "disconnect"))
                listener.listen(1)
                listener.settimeout(3)
                editor("luaeval('test_disconnect(false)')")
                with listener.accept()[0] as peer:
                    peer.settimeout(2)
                    length = int.from_bytes(peer.recv(4, ipc.MSG_WAITALL), "little")
                    assert 0 < length <= 4096
                    assert len(peer.recv(length, ipc.MSG_WAITALL)) == length
                terminal.until("lost focus reply is reported", lambda:
                               "outcome may be unknown" in editor("get(g:, 'recovery_result', '')"))
                assert focused() == left
                # A stale inode fails before writing. Re-resolve and move exactly once.
                editor("luaeval('test_disconnect(true)')")
            terminal.until("stale socket recovers into the live session", lambda:
                           focused() == right and editor("get(g:, 'recovery_result', '')") == "ok")
            terminal.action("focus-from-pane", str(left), "left")
            assert focused() == right, "Stale source moved the active terminal"
            terminal.send(b"command zellij-navigate previous\r")
            terminal.until("source-relative previous focus returns to editor", lambda: focused() == left)

            for selection in (b"v", b"V", b"\x16"):
                terminal.send(selection + b"\x0c")
                terminal.until("visual selection moves to the next editor split", lambda: editor("winnr()") == "2")
                terminal.send(b"\x0c")
                terminal.until("visual navigation crosses the editor boundary", lambda: focused() == right)
                terminal.send(b"\x08")
                terminal.until("return from visual boundary", lambda: focused() == left)
                terminal.send(b"\x1b")
                terminal.until("leave visual selection before resetting focus", lambda: editor("mode()") == "n")
                terminal.send(b"\x08")
                terminal.until("restore the left editor split", lambda: editor("winnr()") == "1")

            terminal.send(b"i\x0c")
            terminal.until("insert-mode navigation stays inside the editor first", lambda:
                           editor("winnr()") == "2" and editor("mode()") == "i")
            assert focused() == left
            terminal.send(b"\x0c")
            terminal.until("insert-mode boundary reaches the shell", lambda: focused() == right)
            terminal.send(b"\x08")
            terminal.until("return preserves insert mode", lambda: focused() == left and editor("mode()") == "i")
            terminal.send(b"\x08\x1b")
            terminal.until("return to the left editor split", lambda: editor("winnr()") == "1")
            terminal.send(b":split\r")
            terminal.until("editor has a horizontal split", lambda: editor('winnr("$")') == "3")
            upper = editor("win_getid()")
            terminal.send(b"\x0a")
            terminal.until("Ctrl-j uses the lower editor split", lambda: editor("win_getid()") != upper)
            lower = editor("win_getid()")
            assert focused() == left
            terminal.send(b"\x0b")
            terminal.until("Ctrl-k uses the upper editor split", lambda: editor("win_getid()") == upper)
            terminal.send(b"\x0a")
            terminal.until("return to the lower editor split", lambda: editor("win_getid()") == lower)

            terminal.prefix(b"s")
            terminal.until("create a shell below the editor", lambda: len(terminal.terminals()) == 3)
            below = next(p["id"] for p in terminal.terminals() if p["id"] not in (left, right))
            terminal.until("the lower shell is ready", lambda:
                           PROMPT.decode().strip() in terminal.action("dump-screen", "--pane-id", f"terminal_{below}"))
            terminal.send(b"\x0b")
            terminal.until("Ctrl-k enters the editor from below", lambda: focused() == left)
            terminal.send(b"\x0a")
            terminal.until("Ctrl-j crosses the lower editor boundary", lambda: focused() == below)
            terminal.send(b"\x0b")
            terminal.until("return to the editor", lambda: focused() == left)
            assert editor('winnr("$")') == "3"

            terminal.prefix(b"z")
            terminal.until("zoom the editor", lambda: any(p["id"] == left and p["is_fullscreen"] for p in terminal.terminals()))
            terminal.send(b"\x0a:let g:navigation_settled = 1\r")
            terminal.until("zoomed navigation has finished", lambda: editor("get(g:, 'navigation_settled', 0)") == "1")
            assert focused() == left and any(p["is_fullscreen"] for p in terminal.terminals())
            terminal.send(b"\x0b")
            terminal.until("zoom still permits internal editor movement", lambda: editor("win_getid()") == upper)
            terminal.prefix(b"z")
            terminal.prefix(b"c")
            terminal.until("second tab exists", lambda: len(terminal.tabs()) == 2)
            terminal.prefix(b"\x10")
            terminal.until("back to the editor tab", lambda: focused() == left)
            terminal.send(b"\x08\x0b:let g:navigation_settled = 2\r")
            terminal.until("edge navigation has finished", lambda: editor("get(g:, 'navigation_settled', 0)") == "2")
            assert focused() == left
            assert next(t for t in terminal.tabs() if t["active"])["position"] == 0

            terminal.prefix(b"n")
            terminal.until("second tab becomes active", lambda: terminal.tabs()[1]["active"])
            terminal.prefix(b"v")
            terminal.until("second tab has two panes", lambda:
                           len([p for p in terminal.terminals() if p["tab_id"] == 1]) == 2)
            second = sorted([p for p in terminal.terminals() if p["tab_id"] == 1],
                            key=lambda p: p["pane_x"])
            terminal.prefix(b"h")
            terminal.until("second tab left pane selected", lambda: focused() == second[0]["id"])
            terminal.prefix(b"\x10")
            terminal.until("return to original editor", lambda: focused() == left)
            completed = int(editor("get(g:, 'navigation_results', 0)"))
            (work / "query-armed").touch()
            terminal.send(b"\x08")
            terminal.until("hold the editor request before sending it", lambda:
                           (work / "query-blocked").exists())
            terminal.prefix(b"n")
            terminal.until("change tab while navigation waits", lambda: terminal.tabs()[1]["active"])
            (work / "query-release").touch()
            terminal.until("delayed navigation is acknowledged", lambda:
                           int(editor("get(g:, 'navigation_results', 0)")) > completed)
            assert focused() == second[0]["id"], "Stale navigation moved a different tab"
            terminal.prefix(b"\x10")
            terminal.until("return to the original tab", lambda: focused() == left)

            # A single-client in-place scrollback editor can safely cross its
            # pane boundary even though list-clients omits its focus row.
            terminal.prefix(b"l")
            terminal.until("select the shell for scrollback", lambda: focused() == right)
            known_panes = {p["id"] for p in terminal.terminals()}
            terminal.action("edit-scrollback", "--ansi", "--pane-id", str(right))
            terminal.until("single-client scrollback opens", lambda:
                           any(p["id"] not in known_panes for p in terminal.terminals()))
            scrollback = next(p["id"] for p in terminal.terminals() if p["id"] not in known_panes)
            terminal.send(b"v\x08")
            terminal.until("visual scrollback navigation reaches its neighbor", lambda: focused() == left)
            terminal.prefix(b"l")
            terminal.until("return to the retained scrollback editor", lambda: focused() == scrollback)
            terminal.send(b"\x1b:q!\r")
            terminal.until("close single-client scrollback", lambda:
                           all(p["id"] != scrollback for p in terminal.terminals()))
            terminal.prefix(b"h")
            terminal.until("return to the original editor", lambda: focused() == left)

            # Scrollback editors are omitted from list-clients even though
            # their clients remain connected and can become the CLI target.
            second_client = Terminal(binary, env, name)
            try:
                def attached_clients():
                    return {client_id for tab in terminal.tabs()
                            for client_id in tab["other_focused_clients"]}

                def listed_clients():
                    return [line.split(None, 2) for line in
                            terminal.action("list-clients").splitlines()[1:] if line.strip()]

                terminal.until("second client attaches", lambda: len(attached_clients()) == 2)
                second_client.prefix(b"l")
                terminal.until("second client focuses the right shell", lambda:
                               any(row[1] == f"terminal_{right}" for row in listed_clients()))
                client_focus = {row[0]: row[1] for row in listed_clients()}
                editor("execute('wincmd h')")
                editor("execute('wincmd k')")
                original_window = editor("win_getid()")
                terminal.send(b"\x0c")
                terminal.until("one client's key moves its internal editor split", lambda:
                               editor("win_getid()") != original_window)
                terminal.send(b"\x08")
                terminal.until("the same client returns to its editor split", lambda:
                               editor("win_getid()") == original_window)
                assert {row[0]: row[1] for row in listed_clients()} == client_focus, \
                    "Bare navigation changed another attached client's focus"
                known_panes = {p["id"] for p in terminal.terminals()}
                second_client.action("edit-scrollback", "--ansi", "--pane-id", str(right))
                terminal.until("scrollback editor hides its client from the pane listing", lambda:
                               len(listed_clients()) == 1 and
                               any(p["id"] not in known_panes for p in terminal.terminals()))
                scrollback = next(p["id"] for p in terminal.terminals()
                                  if p["id"] not in known_panes)
                assert len(attached_clients()) == 2
                assert listed_clients()[0][1] == f"terminal_{left}"
                (work / "query-blocked").unlink()
                (work / "query-release").unlink()
                (work / "query-armed").write_text("list-clients")
                terminal.send(b"\x08")
                terminal.until("hold the request while another client edits scrollback", lambda:
                               (work / "query-blocked").exists())
                second_client.send(b"j")
                (work / "query-release").touch()
                terminal.until("ambiguous navigation is rejected", lambda:
                               "needs one attached client" in terminal.action(
                                   "dump-screen", "--pane-id", str(left)))
                terminal.send(b"\r")
                terminal.until("editor dismisses the navigation warning", lambda:
                               editor('winnr("$")') == "3")
                assert len(listed_clients()) == 1, "Navigation moved the omitted scrollback client"
                assert next(p for p in terminal.terminals() if p["id"] == scrollback)["is_focused"]
                second_client.send(b"\x1b:q!\r")
                terminal.until("scrollback closes and restores the shell", lambda:
                               all(p["id"] != scrollback for p in terminal.terminals()) and
                               any(p["id"] == right for p in terminal.terminals()))
                second_client.prefix(b"d")
                terminal.until("second client detaches", lambda: len(attached_clients()) == 1)
            finally:
                (work / "query-release").touch()
                second_client.close()

            # A foreground raw-terminal app stands in for a busy Codex TUI.
            # Zellij must capture navigation before the app receives its keys.
            raw = work / "raw.py"
            ready, received = work / "raw-ready", work / "raw-input"
            raw.write_text('''import os, pathlib, termios, tty
state = termios.tcgetattr(0)
try:
    tty.setraw(0)
    pathlib.Path(os.environ["RAW_READY"]).touch()
    data = b""
    while not data.endswith(b"q"):
        data += os.read(0, 1)
    pathlib.Path(os.environ["RAW_INPUT"]).write_bytes(data)
finally:
    termios.tcsetattr(0, termios.TCSADRAIN, state)
''')
            terminal.send(b":qa!\r")
            terminal.until("the editor returns to its shell", lambda:
                           PROMPT.decode().strip() in terminal.action("dump-screen", "--pane-id", str(left)))
            # Observe the real disk reload before exercising the plugin from
            # a raw-terminal program, where no shell binding can mask a failure.
            config.write_text(configuration.replace(
                '    locked {\n',
                '    locked {\n        bind "Ctrl t" { Write 21; WriteChars "reload-ready"; }\n',
                1))
            def reloaded():
                terminal.send(b"\x14")
                return "reload-ready" in terminal.action("dump-screen", "--pane-id", str(left))
            terminal.until("Zellij applies the configuration reload", reloaded)
            terminal.send(b"\x15")
            command = shlex.join(["env", f"RAW_READY={ready}", f"RAW_INPUT={received}", "python3", str(raw)])
            terminal.send((command + "\r").encode())
            terminal.until("foreground application is reading keys", ready.exists)
            terminal.send(b"\x0c")
            terminal.until("Ctrl-l leaves the foreground application", lambda: focused() == right)
            terminal.send(b"\x08")
            terminal.until("Ctrl-h returns to the running application", lambda: focused() == left)
            terminal.send(b"\x08q")
            terminal.until("Ctrl-h at the edge stays out of the application", lambda:
                           received.exists() and received.read_bytes() == b"q")
            assert focused() == left
            print("PASS: bare navigation works from foreground applications and preserves editor modes/zoom; "
                  "delayed requests cannot use inactive-tab focus or an omitted scrollback client.")
        except Exception:
            print("Neovim messages:", editor("execute('messages')"))
            print("Navigation results:", editor("get(g:, 'navigation_results', 0)"))
            print("Pane state:", terminal.panes())
            print("Focused screen:", terminal.action("dump-screen"))
            raise
        finally:
            (work / "query-release").touch()
            subprocess.run([binary, "kill-session", name], env=env, capture_output=True, timeout=5)
            terminal.close()


if __name__ == "__main__":
    main()
