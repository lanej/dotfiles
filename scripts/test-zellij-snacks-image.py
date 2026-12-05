"""Verify that Snacks displays and clears an inline Markdown image in a real Kitty window."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageDraw, ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SWATCHES = [(239, 103, 126), (105, 209, 187)]


def wait_for_image(visible, app, capture):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if app.poll() is not None:
            raise AssertionError(f"Kitty exited with status {app.returncode}")
        screen = ImageGrab.grab().convert("RGB")
        colors = {color: count for count, color in screen.getcolors(screen.width * screen.height)}
        counts = [colors.get(color, 0) for color in SWATCHES]
        if (visible and min(counts) > 300) or (not visible and max(counts) == 0):
            if capture and visible:
                screen.save(capture)
            return
        time.sleep(0.1)
    if capture:
        screen.save(capture.with_stem(capture.stem + "-failure"))
    raise AssertionError(f"Expected image visible={visible}; observed swatch counts {counts}")


def diagnostic(command, env):
    try:
        result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=3)
        print(f"{command[0]} diagnostics:\n{result.stdout}{result.stderr}", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)


def exercise(work, snacks, direct, capture):
    home = work / "home"
    home.mkdir()
    runtime = work / "run"
    runtime.mkdir(mode=0o700)
    env = {**os.environ, "HOME": str(home), "XDG_RUNTIME_DIR": str(runtime),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
           "XDG_DATA_HOME": str(home / ".local/share"), "ZELLIJ_SOCKET_DIR": str(runtime)}
    for key in ("TMUX", "ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID"):
        env.pop(key, None)
    picture = Image.new("RGB", (144, 72), SWATCHES[0])
    ImageDraw.Draw(picture).rectangle((72, 0, 143, 71), fill=SWATCHES[1])
    picture.save(work / "swatches.png")
    document = work / "fixture.md"
    document.write_text("# Inline preview\n\n![Image](swatches.png)\n\nText below the image.\n")
    init = work / "init.lua"
    server_file = work / "nvim-server"
    init.write_text(
        f"vim.fn.writefile({{vim.v.servername}}, {json.dumps(str(server_file))})\n"
        "vim.g.graphics_replies = {}\n"
        "vim.api.nvim_create_autocmd('TermResponse', {callback = function(ev)\n"
        "  if ev.data.sequence:sub(1, 3) == '\\27_G' then\n"
        "    local replies = vim.g.graphics_replies\n"
        "    table.insert(replies, ev.data.sequence)\n"
        "    vim.g.graphics_replies = replies\n"
        "  end\n"
        "end})\n"
        f"vim.opt.runtimepath:prepend({json.dumps(str(ROOT / 'nvim'))})\n"
        f"vim.opt.runtimepath:prepend({json.dumps(str(snacks))})\n"
        "vim.o.termguicolors = true\n"
        "require('zellij-snacks-image').setup()\n"
        "require('snacks').setup({ image = require('mermaid').image_options() })\n"
    )
    session = work.name
    editor = ["nvim", "-u", str(init), "-i", "NONE", str(document)]
    if direct:
        child = editor
    else:
        config = Path(env["XDG_CONFIG_HOME"]) / "zellij/config.kdl"
        config.parent.mkdir(parents=True)
        config.write_text('show_startup_tips false\nshow_release_notes false\npane_frames false\n')
        child = ["zellij", "--config", str(config), "attach", "--create", session, "--", *editor]

    app = subprocess.Popen(["kitty", "--config", "NONE", "-o", "linux_display_server=x11",
                            "-o", "background=#12171a", *child], cwd=work, env=env)
    try:
        wait_for_image(True, app, capture)
        xid = subprocess.check_output(["xdotool", "search", "--onlyvisible", "--class", "^kitty$"],
                                      env=env, text=True).splitlines()[-1]
        subprocess.run(["xdotool", "windowfocus", "--sync", xid], env=env, check=True, timeout=5)
        subprocess.run(["xdotool", "type", "--clearmodifiers", ":bwipeout"], env=env, check=True)
        subprocess.run(["xdotool", "key", "Return"], env=env, check=True)
        wait_for_image(False, app, capture)
    except Exception:
        if not direct:
            for action in (["list-panes", "--json"], ["dump-screen"]):
                diagnostic(["zellij", "--session", session, "action", *action], env)
        address = server_file.read_text().strip() if server_file.exists() else ""
        if address:
            diagnostic(["nvim", "--server", address, "--remote-expr",
                        """luaeval("vim.inspect({buffer=vim.api.nvim_buf_get_name(0), """
                        """filetype=vim.bo.filetype, TERM=vim.env.TERM, ZELLIJ=vim.env.ZELLIJ, """
                        """graphics_replies=vim.g.graphics_replies, """
                        """environment=Snacks.image.terminal.env(), size=Snacks.image.terminal.size(), """
                        """messages=vim.fn.execute('messages')})")"""], env)
        else:
            print("Neovim's test init did not report an RPC address.", file=sys.stderr)
        raise
    finally:
        try:
            if not direct:
                subprocess.run(["zellij", "delete-session", session, "--force"], env=env,
                               capture_output=True, timeout=5)
        finally:
            app.terminate()
            try:
                app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snacks", type=Path, help="checkout of the locked Snacks plugin")
    parser.add_argument("--direct", action="store_true", help="use direct Kitty as a control")
    parser.add_argument("--capture", type=Path, help="save an X11 screen capture")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="snacks-image-") as directory:
        exercise(Path(directory), args.snacks.resolve(), args.direct, args.capture)
