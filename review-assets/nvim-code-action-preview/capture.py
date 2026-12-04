#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pynvim==0.6.0", "pillow==12.0.0"]
# ///
"""Capture actual Neovim grids for the code-action preview regression."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

import pynvim

ASSETS = Path(__file__).resolve().parent
ROOT = ASSETS.parents[1]
BASELINE = "550938c117cdd7db8b0e2fcd543bac2e7bd666b6"
DIRECTIVE = "---@diagnostic disable: duplicate-set-field"


def environment(work, name, plugins, site):
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("GIT_") or key in (
            "FZF_DEFAULT_OPTS", "FZF_DEFAULT_OPTS_FILE", "SKIM_DEFAULT_OPTIONS",
            "NVIM", "NVIM_LISTEN_ADDRESS", "DELTA_FEATURES", "BAT_THEME",
        ):
            env.pop(key)
    for kind in ("CONFIG", "DATA", "CACHE", "STATE", "RUNTIME"):
        path = work / name / kind.lower()
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        env[f"XDG_{kind}_HOME" if kind != "RUNTIME" else "XDG_RUNTIME_DIR"] = str(path)
    env.update(
        TERM="xterm-256color", COLORTERM="truecolor", LANG="C.UTF-8", LC_ALL="C.UTF-8",
        REVIEW_REPO=str(ROOT), REVIEW_PLUGINS=str(plugins),
        NVIM_TEST_PLUGIN_ROOT=str(plugins), NVIM_TEST_SITE=str(site),
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
        DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"),
    )
    return env


def capture(mode, width, height, env, fixture, fonts, output, screen_class, background):
    before = mode.startswith("before")
    line_action = mode.endswith("-line")
    directive = "---@diagnostic disable-next-line: duplicate-set-field" if line_action else DIRECTIVE
    env["REVIEW_CONFIG"] = str(
        ASSETS / "fzfconfig-before.lua" if before else ROOT / "nvim/lua/fzfconfig.lua"
    )
    env["REVIEW_SOURCE"] = str(fixture / "nvim/init.lua")
    previous_env, previous_cwd = dict(os.environ), Path.cwd()
    os.environ.clear()
    os.environ.update(env)
    os.chdir(fixture)
    screen = screen_class(width, height, background)
    disk_source = (fixture / "nvim/init.lua").read_bytes()
    nvim = pynvim.attach("child", argv=["nvim", "--embed", "-u", "NONE", "-i", "NONE", "-n"])
    ready = False

    def notification(name, data):
        nonlocal ready
        if name == "code_action_capture_ready":
            ready = True
            nvim.stop_loop()
        else:
            screen.notification(name, data)

    def setup():
        nvim.ui_attach(width, height, rgb=True, ext_linegrid=True)
        nvim.exec_lua("dofile(...)", str(ASSETS / "setup.lua"))
        assert nvim.exec_lua(r"""
            return vim.wait(10000, function()
                local win = require('fzf-lua').utils.fzf_winobj()
                if not win or not win.fzf_winid or not vim.api.nvim_win_is_valid(win.fzf_winid) then return false end
                local text = table.concat(vim.api.nvim_buf_get_lines(win.fzf_bufnr, 0, -1, false), '\n')
                return text:find('Disable diagnostics', 1, true) ~= nil
            end, 10)
        """), "Code-action choices did not appear"
        nvim.exec_lua(r"""
            local query = ...
            local win = require('fzf-lua').utils.fzf_winobj()
            vim.api.nvim_chan_send(vim.b[win.fzf_bufnr].terminal_job_id, query)
        """, "'on 'this 'line" if line_action else "in this file")
        settled = nvim.exec_lua(r"""
            local before, line_action, directive = ...
            return vim.wait(10000, function()
                local win = require('fzf-lua').utils.fzf_winobj()
                if not win then return false end
                local text = table.concat(vim.api.nvim_buf_get_lines(win.fzf_bufnr, 0, -1, false), '\n')
                if not text:find('1/3', 1, true) then return false end
                if win.preview_winid and vim.api.nvim_win_is_valid(win.preview_winid) then
                    local buf = vim.api.nvim_win_get_buf(win.preview_winid)
                    local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
                    if before then
                        return vim.bo[buf].filetype == 'git'
                            and table.concat(lines, '\n'):find(directive, 1, true) ~= nil
                    end
                    local expected = vim.deepcopy(_G.review_source_lines)
                    table.insert(expected, line_action and _G.review_target_line or 1, directive)
                    return vim.deep_equal(lines, expected)
                        and vim.b[buf]._ft == 'lua'
                        and vim.treesitter.highlighter.active[buf] ~= nil
                        and not vim.bo[buf].modifiable
                end
                return false
            end, 10)
        """, before, line_action, directive)
        if not settled:
            diagnostic = nvim.exec_lua(r"""
                local result = { messages = vim.fn.execute('messages') }
                local win = require('fzf-lua').utils.fzf_winobj()
                if not win then return result end
                if win.fzf_bufnr and vim.api.nvim_buf_is_valid(win.fzf_bufnr) then
                    result.choices = vim.api.nvim_buf_get_lines(win.fzf_bufnr, 0, -1, false)
                end
                if win.preview_winid and vim.api.nvim_win_is_valid(win.preview_winid) then
                    local buf = vim.api.nvim_win_get_buf(win.preview_winid)
                    result.preview = vim.api.nvim_buf_get_lines(buf, 0, math.min(30, vim.api.nvim_buf_line_count(buf)), false)
                    result.filetype = vim.bo[buf].filetype
                    result.native_filetype = vim.b[buf]._ft
                    result.treesitter = vim.treesitter.highlighter.active[buf] ~= nil
                    result.modifiable = vim.bo[buf].modifiable
                end
                return result
            """)
            detail = json.dumps(diagnostic, indent=2, ensure_ascii=False)
            (output / f"{mode}-error.json").write_text(detail + "\n")
            raise AssertionError("Selected edit did not finish native highlighting: " + detail)
        assert nvim.exec_lua(r"""
            return vim.deep_equal(vim.api.nvim_buf_get_lines(_G.review_source_buf, 0, -1, false), _G.review_source_lines)
        """), "Preview modified the source buffer"
        assert (fixture / "nvim/init.lua").read_bytes() == disk_source, "Preview modified source on disk"
        nvim.exec_lua(r"""
            local channel = ...
            vim.defer_fn(function()
                vim.cmd.redraw()
                vim.rpcnotify(channel, 'code_action_capture_ready')
            end, 300)
        """, nvim.channel_id)

    # The workflow also bounds the entire process, including child shutdown.
    timer = threading.Timer(35, lambda: nvim.async_call(nvim.stop_loop))
    timer.daemon = True
    timer.start()
    try:
        nvim.run_loop(None, notification, setup_cb=setup)
        destination = output / mode
        rows = ["".join(cell[0] for cell in row) for row in screen.cells]
        destination.with_suffix(".txt").write_text("\n".join(rows) + "\n")
        assert ready, "Capture timed out before the selected preview settled"
        screen.save(destination, fonts)
        assert any(directive in row for row in rows), "Actual edit is absent from the visible grid"
        print(f"{mode} {width}x{height}: " + ("native git patch" if before else "native Lua Tree-sitter source"), flush=True)
    finally:
        timer.cancel()
        try:
            nvim.command("qa!")
        except (EOFError, OSError):
            pass
        nvim.close()
        os.chdir(previous_cwd)
        os.environ.clear()
        os.environ.update(previous_env)


def sensitivity(env, output):
    config = ROOT / "nvim/lua/fzfconfig.lua"
    current = config.read_bytes()
    command = ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l", "nvim/tests/code-actions.lua"]
    try:
        config.write_bytes((ASSETS / "fzfconfig-before.lua").read_bytes())
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
        transcript = result.stdout + result.stderr
        (output / "sensitivity-before.txt").write_text(transcript)
        assert result.returncode != 0, "Regression detector accepted the patch-only configuration"
        assert "Preview lost the source language" in transcript, "Baseline failed before the source-language assertion: " + transcript
    finally:
        config.write_bytes(current)
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
    (output / "sensitivity-after.txt").write_text(f"returncode={result.returncode}\n" + result.stdout + result.stderr)
    print(f"Current acceptance returncode={result.returncode}", flush=True)

    # These temporary variants diagnose shutdown only; the unmodified acceptance
    # result below still determines whether this workflow passes.
    source = (ROOT / "nvim/tests/code-actions.lua").read_text()
    def replace_function(text, name, following, body):
        start = text.index(f"local function {name}(")
        end = text.index(f"local function {following}(", start)
        return text[:start] + body + "\n" + text[end:]
    no_grid = replace_function(source, "token_cell", "captures", """local function token_cell(...)
    return { foreground = 1, background = 2 }
end
""")
    no_grid = replace_function(no_grid, "source_colors", "close", """local function source_colors(...)
    -- Diagnostic variant: no grid inspection or color assertion.
end
""")
    stop_client = "vim.lsp.stop_client(client, true)"
    quit_command = 'vim.cmd("qa!")'
    assert source.count(stop_client) == 1 and source.count(quit_command) == 1, "Diagnostic cleanup anchors changed"
    drain_callbacks = source.replace(stop_client, stop_client + """
local client_removed = vim.wait(3000, function()
    return vim.lsp.get_client_by_id(client) == nil
end, 10)
print("Diagnostic client removed: " .. tostring(client_removed))
""").replace(quit_command, """vim.wait(100, function() return false end, 10)
""" + quit_command)
    stop_treesitter = source.replace(quit_command, """for _, buf in ipairs(vim.tbl_keys(vim.treesitter.highlighter.active)) do
    pcall(vim.treesitter.stop, buf)
end
""" + quit_command)
    with tempfile.TemporaryDirectory(prefix="ca-shutdown-", dir="/tmp") as temporary:
        for name, text in (("no-grid", no_grid), ("drain-callbacks", drain_callbacks), ("stop-treesitter", stop_treesitter)):
            script = Path(temporary) / f"{name}.lua"
            script.write_text(text)
            diagnostic = subprocess.run(command[:-1] + [str(script)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
            (output / f"diagnostic-{name}.txt").write_text(
                f"Diagnostic only; returncode={diagnostic.returncode}\n" + diagnostic.stdout + diagnostic.stderr
            )
            print(f"Shutdown diagnostic {name}: returncode={diagnostic.returncode}", flush=True)
    diagnostic = subprocess.run(
        command[:-2] + ["-c", "lua dofile('nvim/tests/code-actions.lua')"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=45,
    )
    (output / "diagnostic-startup-command.txt").write_text(
        f"Diagnostic only; returncode={diagnostic.returncode}\n" + diagnostic.stdout + diagnostic.stderr
    )
    print(f"Shutdown diagnostic startup-command: returncode={diagnostic.returncode}", flush=True)
    if shutil.which("gdb") and result.returncode < 0:
        diagnostic = subprocess.run(
            ["gdb", "--batch", "-q", "-ex", "set pagination off", "-ex", "run", "-ex", "thread apply all bt", "--args", *command],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
        )
        (output / "diagnostic-gdb.txt").write_text(
            f"Diagnostic only; gdb returncode={diagnostic.returncode}\n" + diagnostic.stdout + diagnostic.stderr
        )
        print(f"Shutdown diagnostic gdb: returncode={diagnostic.returncode}", flush=True)
    assert result.returncode == 0, f"Current acceptance exited with returncode={result.returncode}\n" + result.stdout + result.stderr
    print("Regression sensitivity: patch-only config fails source-language check; native source config passes", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fonts", type=Path, required=True)
    parser.add_argument("--plugins", type=Path, required=True)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=ASSETS / "images")
    parser.add_argument("--sensitivity", action="store_true")
    args = parser.parse_args()
    fonts, plugins, site, output = args.fonts.resolve(), args.plugins.resolve(), args.site.resolve(), args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("capture_grid", ROOT / "scripts/capture-nvim-beads.py")
    capture_grid = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capture_grid)
    palette = json.loads((ROOT / "design-system/generated/colors.json").read_text())
    background = int(palette["roles"]["surface"].lstrip("#"), 16)
    with tempfile.TemporaryDirectory(prefix="ca-proof-", dir="/tmp") as temporary:
        work = Path(temporary)
        fixture = work / "fixture"
        (fixture / "nvim").mkdir(parents=True)
        shutil.copyfile(ROOT / "nvim/init.lua", fixture / "nvim/init.lua")
        print(f"Before configuration: {BASELINE}; after configuration: current checkout", flush=True)
        captures = (("before", 140, 44), ("after", 140, 44), ("after-narrow", 80, 24),
                    ("before-line", 140, 44), ("after-line", 140, 44))
        for mode, width, height in captures:
            env = environment(work, mode, plugins, site)
            capture(mode, width, height, env, fixture, fonts, output, capture_grid.Screen, background)
        if args.sensitivity:
            env = environment(work, "sensitivity", plugins, site)
            sensitivity(env, output)


if __name__ == "__main__":
    main()
