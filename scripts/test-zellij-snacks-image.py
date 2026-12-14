"""Verify that Markdown images and equations follow text through a real Kitty window."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageChops, ImageDraw, ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SWATCHES = [(239, 103, 126), (105, 209, 187)]
ANCHOR_COLOR = (241, 197, 108)


def color_bounds(channels, rgb):
    red, green, blue = [channel.point(lambda value, target=target: 255 if value == target else 0)
                        for channel, target in zip(channels, rgb)]
    mask = ImageChops.darker(ImageChops.darker(red, green), blue)
    bounds = mask.getbbox()
    return (*bounds, mask.histogram()[255]) if bounds else None


def wait_for_frame(app, capture, stage, matches, colors):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if app.poll() is not None:
            raise AssertionError(f"Kitty exited with status {app.returncode} during {stage}")
        screen = ImageGrab.grab().convert("RGB")
        channels = screen.split()
        boxes = tuple(color_bounds(channels, rgb) for rgb in colors)
        if matches(boxes):
            if capture and stage in ("initial", "scrolled"):
                path = capture if stage == "initial" else capture.with_stem(capture.stem + "-scrolled")
                screen.save(path)
            return boxes
        time.sleep(0.1)
    if capture:
        screen.save(capture.with_stem(f"{capture.stem}-{stage}-failure"))
    raise AssertionError(f"Timed out during {stage}; bounding boxes = {boxes}")


def initially_visible(boxes):
    if not all(boxes):
        return False
    left, right, anchor = boxes
    return (min(left[4], right[4]) > 300
            and left[1] == right[1] and left[3] == right[3]
            and left[2] <= right[0] and left[3] <= anchor[1])


def equation_visible(boxes):
    equation, anchor = boxes
    return bool(equation and anchor and equation[4] > 50 and equation[3] <= anchor[1])


def follows_text(boxes, original):
    if not all(boxes):
        return False
    dy = boxes[-1][1] - original[-1][1]
    return dy < 0 and boxes == tuple((x1, y1 + dy, x2, y2 + dy, count)
                                     for x1, y1, x2, y2, count in original)


def ex_command(env, command):
    subprocess.run(["xdotool", "type", "--clearmodifiers", ":" + command], env=env, check=True)
    subprocess.run(["xdotool", "key", "Return"], env=env, check=True)


def diagnostic(command, env):
    try:
        result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=3)
        print(f"{command[0]} diagnostics:\n{result.stdout}{result.stderr}", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)


def exercise(work, snacks, direct, capture, latex_site):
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
    content = "![Image](swatches.png)"
    colors = (*SWATCHES, ANCHOR_COLOR)
    visible = initially_visible
    if latex_site:
        content = r"""$$
\begin{aligned}
r &= \textcolor[HTML]{EF677E}{\frac{1}{2}} \\
Q &= \textcolor[HTML]{EF677E}{\sum_{i=1}^{n} r_i}
\end{aligned}
$$"""
        colors = (SWATCHES[0], ANCHOR_COLOR)
        visible = equation_visible
    document.write_text("# Inline preview\n\nScroll the document to move the image.\n\n"
                        + content + "\n\nText below the image.\n\n"
                        + "\n".join(f"Body line {i}" for i in range(1, 81)) + "\n")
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
        f"vim.opt.runtimepath:append({json.dumps(str(ROOT / 'nvim/after'))})\n"
        f"vim.opt.runtimepath:prepend({json.dumps(str(snacks))})\n"
        + (f"vim.opt.runtimepath:prepend({json.dumps(str(latex_site))})\n" if latex_site else "")
        + "vim.o.termguicolors = true\n"
        # Trace actual document text independently of the image placements.
        f"vim.api.nvim_set_hl(0, 'ImageAnchor', {{fg = '#{bytes(ANCHOR_COLOR).hex()}'}})\n"
        "vim.fn.matchadd('ImageAnchor', 'Text below the image', 100)\n"
        "require('zellij-snacks-image').setup()\n"
        "require('snacks').setup({ image = require('mermaid').image_options() })\n"
        "require('mermaid-sizing').setup()\n"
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
        initial = wait_for_frame(app, capture, "initial", visible, colors)
        xid = subprocess.check_output(["xdotool", "search", "--onlyvisible", "--class", "^kitty$"],
                                      env=env, text=True).splitlines()[-1]
        subprocess.run(["xdotool", "windowfocus", "--sync", xid], env=env, check=True, timeout=5)
        ex_command(env, "normal! 3Gzt")
        wait_for_frame(app, capture, "scrolled", lambda boxes: follows_text(boxes, initial), colors)
        ex_command(env, "normal! G")
        wait_for_frame(app, capture, "offscreen", lambda boxes: not any(boxes), colors)
        ex_command(env, "normal! ggzt")
        wait_for_frame(app, capture, "restored", lambda boxes: boxes == initial, colors)
        ex_command(env, "bwipeout")
        wait_for_frame(app, capture, "cleared", lambda boxes: not any(boxes), colors)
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
    parser.add_argument("--latex-site", type=Path, help="test display math using this Tree-sitter runtime")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="snacks-image-") as directory:
        exercise(Path(directory), args.snacks.resolve(), args.direct, args.capture,
                 args.latex_site.resolve() if args.latex_site else None)
