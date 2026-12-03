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
BASELINE = "041f6c6ad12f640a1134daf8e370b10f88721fa2"
DIRECTIVE = "---@diagnostic disable: duplicate-set-field"


def environment(work, name, plugins, gitconfig, bat_config, bat_cache):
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
        NVIM_TEST_PLUGIN_ROOT=str(plugins),
        GIT_CONFIG_GLOBAL=str(gitconfig), GIT_CONFIG_NOSYSTEM="1",
        BAT_CONFIG_DIR=str(bat_config), BAT_CACHE_PATH=str(bat_cache),
        DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"),
    )
    return env


def capture(mode, width, height, env, fixture, fonts, output, screen_class, background):
    env["REVIEW_CONFIG"] = str(
        ASSETS / "fzfconfig-before.lua" if mode == "before" else ROOT / "nvim/lua/fzfconfig.lua"
    )
    env["REVIEW_SOURCE"] = str(fixture / "nvim/init.lua")
    previous_env, previous_cwd = dict(os.environ), Path.cwd()
    os.environ.clear()
    os.environ.update(env)
    os.chdir(fixture)
    screen = screen_class(width, height, background)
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
            local win = require('fzf-lua').utils.fzf_winobj()
            vim.api.nvim_chan_send(vim.b[win.fzf_bufnr].terminal_job_id, 'in this file')
        """)
        assert nvim.exec_lua(r"""
            return vim.wait(10000, function()
                local win = require('fzf-lua').utils.fzf_winobj()
                if not win then return false end
                local text = table.concat(vim.api.nvim_buf_get_lines(win.fzf_bufnr, 0, -1, false), '\n')
                if not text:find('1/3', 1, true) then return false end
                if win.preview_winid and vim.api.nvim_win_is_valid(win.preview_winid) then
                    local buf = vim.api.nvim_win_get_buf(win.preview_winid)
                    text = table.concat(vim.api.nvim_buf_get_lines(buf, 0, -1, false), '\n')
                    return text:find('---@diagnostic disable: duplicate-set-field', 1, true) ~= nil
                end
                return text:find('nvim/init.lua', 1, true) ~= nil
            end, 10)
        """), "Selected file edit did not finish rendering"
        assert nvim.exec_lua(r"""
            return vim.deep_equal(vim.api.nvim_buf_get_lines(_G.review_source_buf, 0, -1, false), _G.review_source_lines)
        """), "Preview modified the source buffer"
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
        changed = any(DIRECTIVE in row for row in rows)
        if mode == "before":
            assert not changed, "Baseline did not reproduce the clipped edit"
        else:
            assert changed, "Actual edit is absent from the visible grid"
        print(f"{mode} {width}x{height}: " + ("clipped edit reproduced" if mode == "before" else "edit visible"), flush=True)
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
        assert result.returncode != 0, "Regression detector accepted the original configuration"
        assert "Actual edit is not visible" in transcript, "Baseline failed before the visibility assertion: " + transcript
    finally:
        config.write_bytes(current)
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
    (output / "sensitivity-after.txt").write_text(result.stdout + result.stderr)
    assert result.returncode == 0, result.stdout + result.stderr
    print("Regression sensitivity: original config fails visibility; corrected config passes", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fonts", type=Path, required=True)
    parser.add_argument("--plugins", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=ASSETS / "images")
    parser.add_argument("--sensitivity", action="store_true")
    args = parser.parse_args()
    fonts, plugins, output = args.fonts.resolve(), args.plugins.resolve(), args.output_dir.resolve()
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
        bat_config, bat_cache = work / "bat-config", work / "bat-cache"
        (bat_config / "themes").mkdir(parents=True)
        shutil.copyfile(ROOT / "design-system/generated/Dotfiles.tmTheme", bat_config / "themes/Dotfiles.tmTheme")
        gitconfig = work / "gitconfig"
        gitconfig.write_text(
            '[delta]\n features = default dotfiles\n[delta "default"]\n'
            ' line-numbers = true\n zero-style = dim syntax\n navigate = true\n true-color = always\n'
            '[include]\n path = ' + json.dumps(str(ROOT / "design-system/generated/delta.gitconfig")) + '\n'
        )
        env = environment(work, "prepare", plugins, gitconfig, bat_config, bat_cache)
        subprocess.run(["bat", "cache", "--build"], env=env, check=True, timeout=30)
        print(f"Before configuration: {BASELINE}; after configuration: current checkout", flush=True)
        for mode, width, height in (("before", 140, 44), ("after", 140, 44), ("after-narrow", 80, 24)):
            env = environment(work, mode, plugins, gitconfig, bat_config, bat_cache)
            capture(mode, width, height, env, fixture, fonts, output, capture_grid.Screen, background)
        if args.sensitivity:
            env = environment(work, "sensitivity", plugins, gitconfig, bat_config, bat_cache)
            sensitivity(env, output)


if __name__ == "__main__":
    main()
