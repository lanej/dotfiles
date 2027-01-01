#!/usr/bin/env python3
"""Drive the real Zsh Ctrl-T picker in Kitty and verify rendered pixels."""
import argparse
import contextlib
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import tempfile
import time

from PIL import Image, ImageGrab

ROOT = Path(__file__).resolve().parents[1]
THEME = ROOT / "design-system/generated"
IMAGE = (231, 39, 113)
HTML = (37, 199, 129)
SVG = (89, 107, 229)
PDF = (225, 140, 57)
COLORS = (IMAGE, HTML, SVG, PDF)
SOURCE = "PLAIN_SOURCE_MARKER"
MARKDOWN = "Markdown Preview"


def until(label, predicate, seconds=15):
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        try:
            value = predicate()
            if value:
                print(f"PASS {label} ({(time.monotonic() - start) * 1000:.0f} ms observed)", flush=True)
                return value
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        time.sleep(.08)
    raise AssertionError(f"Timed out waiting for {label}")


def fixtures(directory):
    directory.mkdir()
    Image.new("RGB", (240, 160), IMAGE).save(directory / "image.png")
    (directory / "plain.txt").write_text(SOURCE + "\n")
    (directory / "note.md").write_text(f"# {MARKDOWN}\n\nA themed document.\n\n```sh\ngit status\n```\n")
    (directory / "diagram.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160">'
                                           '<rect width="240" height="160" fill="#596be5"/></svg>')
    (directory / "card.html").write_text('<div style="width:240px;height:160px;background:#25c781">Static HTML</div>')
    # Create an existing PDF with a known colored region independently of Takumi.
    Image.new("RGB", (240, 160), PDF).save(directory / "page.pdf", resolution=72)


def count(image, color, tolerance=4):
    # Pixel assertions use large, deliberately distinctive flat fills, not exact
    # font metrics or full screenshots (which vary with the graphics stack).
    return sum(number for number, pixel in image.getcolors(image.width * image.height)
               if all(abs(x - y) <= tolerance for x, y in zip(pixel, color)))


def exercise(work, candidates, multiplexed=False):
    work.mkdir()
    home = work / "home"
    home.mkdir()
    (home / ".files").symlink_to(ROOT, target_is_directory=True)
    (home / ".zshrc").write_text('source "$HOME/.files/zsh/fzf-options.zsh"\n'
                                 'source <(fzf --zsh)\n'
                                 'PROMPT="PREVIEW_READY> "\n')
    runtime = work / "run"
    runtime.mkdir(mode=0o700)
    cache = home / ".cache"
    env = {**os.environ, "HOME": str(home), "ZDOTDIR": str(home), "XDG_CACHE_HOME": str(cache),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_STATE_HOME": str(home / ".local/state"),
           "XDG_DATA_HOME": str(home / ".local/share"), "XDG_RUNTIME_DIR": str(runtime),
           "DOTFILES_THEME_DIR": str(THEME), "ZELLIJ_SOCKET_DIR": str(runtime)}
    for name in ("WAYLAND_DISPLAY", "ZELLIJ", "ZELLIJ_SESSION_NAME", "ZELLIJ_PANE_ID", "TMUX", "SSH_CONNECTION",
                 "NO_COLOR", "DOTFILES_PREVIEW_GRAPHICS", "DOTFILES_PREVIEW_WORKER"):
        env.pop(name, None)
    socket = "unix:" + str(work / "kitty.sock")
    session = "rich-preview"
    launch = ["zsh", "-d", "-i"]
    if multiplexed:
        config = home / ".config/zellij/config.kdl"
        config.parent.mkdir(parents=True)
        shell = shutil.which("zsh")
        env["SHELL"] = shell
        config.write_text('default_mode "locked"\nshow_setup_screen false\n'
                          'show_startup_tips false\nshow_release_notes false\n'
                          'default_shell ' + json.dumps(shell) + '\n')
        checked = subprocess.run(["zellij", "--config", str(config), "setup", "--check"],
                                 env=env, capture_output=True, text=True)
        if checked.returncode:
            raise AssertionError("Zellij configuration rejected:\n" + checked.stdout + checked.stderr)
        # The explicit command also avoids native desktop onboarding on fresh HOME.
        launch = ["zellij", "--config", str(config), "attach", "--create", session,
                  "--", shell, "-d", "-i"]

    def command(*args):
        return subprocess.check_output(args, env=env, text=True, stderr=subprocess.DEVNULL, timeout=5)

    def visible():
        return command("kitten", "@", "--to", socket, "get-text")

    def key(*args):
        command("xdotool", "key", "--clearmodifiers", *args)

    def query(text):
        key("ctrl+u")
        command("xdotool", "type", "--clearmodifiers", text)

    def frame():
        geom = dict(line.split("=", 1) for line in command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
        x, y, w, h = (int(geom[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
        return ImageGrab.grab().convert("RGB").crop((x, y, x + w, y + h))

    def cache_entries():
        return set((cache / "dotfiles/rich-preview").glob("*.png"))

    def visual(color):
        image = frame()
        return image if count(image, color) > 400 else None

    def clean():
        image = frame()
        return not any(count(image, color) > 50 for color in COLORS)

    def save(image, name):
        directory = os.environ.get("RICH_PREVIEW_CAPTURE")
        if directory:
            target = Path(directory)
            target.mkdir(parents=True, exist_ok=True)
            image.save(target / (name + ".png"))

    log = work / "kitty.log"
    with log.open("w") as output:
        app = subprocess.Popen(["kitty", "--hold", "--config", str(THEME / "kitty.conf"), "--listen-on", socket,
                                "-o", "allow_remote_control=socket-only", "-o", "linux_display_server=x11",
                                "-o", "shell_integration=disabled", "-o", "remember_window_size=no",
                                "-o", "initial_window_width=110c", "-o", "initial_window_height=32c",
                                "--directory", str(candidates), *launch], env=env, stdout=output, stderr=output)
        try:
            xid = until("Kitty window", lambda: command("xdotool", "search", "--onlyvisible", "--class", "kitty").splitlines()[-1])
            until("Zellij shell prompt" if multiplexed else "Kitty shell prompt", lambda: "PREVIEW_READY>" in visible())
            command("xdotool", "windowfocus", "--sync", xid)
            key("ctrl+t")
            until("actual Ctrl-T picker", lambda: "Insert files >" in visible())
            if multiplexed:
                # Auto must not assume Kitty graphics survive an unverified multiplexer.
                query("note.md")
                until("Zellij auto source fallback", lambda: MARKDOWN in visible() and clean())
                assert not cache_entries(), "Zellij auto mode unexpectedly rendered graphics"
                key("Escape")
                until("Zellij picker exits", lambda: "Insert files >" not in visible() and "PREVIEW_READY>" in visible())
                return
            query("image.png")
            save(until("raster pixels through fzf and icat", lambda: visual(IMAGE)), "raster")
            query("plain.txt")
            until("image-to-text clears old pixels", lambda: SOURCE in visible() and clean())
            query("card.html")
            save(until("native Takumi HTML pixels", lambda: visual(HTML)), "html")
            before = cache_entries()
            original = frame().size
            command("xdotool", "windowsize", xid, "520", "520")
            def resized_frame():
                # Wait for the new image, not the old placeholders that fzf first
                # reflows into the smaller pane. They still show a scroll offset.
                if cache_entries() - before and not re.search(r"\b1/\d+\b", visible()):
                    return visual(HTML)
                return None
            save(until("resized HTML rerenders without stale scroll offset", resized_frame), "resized")
            command("xdotool", "windowsize", xid, *map(str, original))
            until("restored terminal size", lambda: frame().size == original)
            # Subsequent selections may cancel renders; the final selected file must win.
            for item in ("diagram.svg", "note.md", "image.png", "plain.txt"):
                query(item)
            until("rapid navigation settles on text", lambda: SOURCE in visible() and clean())
            query("diagram.svg")
            save(until("Takumi SVG pixels", lambda: visual(SVG)), "svg")
            query("page.pdf")
            save(until("Poppler PDF pixels", lambda: visual(PDF)), "pdf")
            # Force a fresh render even if the earlier navigation cached the note.
            with (candidates / "note.md").open("a") as note:
                note.write("\nA second paragraph.\n")
            before = cache_entries()
            query("note.md")
            raised = json.loads((THEME / "colors.json").read_text())["roles"]["surface.raised"]
            mono_background = tuple(bytes.fromhex(raised.removeprefix("#")))
            def markdown_frame():
                image = frame()
                if (cache_entries() - before and MARKDOWN not in visible()
                        and count(image, mono_background) > 400 and clean()):
                    return image
                return None
            save(until("themed Markdown with rendered code block", markdown_frame), "markdown")
            query("image.png")
            until("image active before exit", lambda: visual(IMAGE))
            key("Escape")
            until("exit restores shell and removes image", lambda: "PREVIEW_READY>" in visible() and "Insert files >" not in visible() and clean())
        except Exception:
            print(log.read_text(), flush=True)
            with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
                print(visible(), flush=True)
            if 'xid' in locals():
                with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
                    save(frame(), "failure-zellij" if multiplexed else "failure-kitty")
            raise
        finally:
            if multiplexed:
                subprocess.run(["zellij", "kill-session", session], env=env, capture_output=True, timeout=5)
            app.terminate()
            app.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zellij", action="store_true", help="exercise conservative multiplexer fallback")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rich-preview-live-") as temp:
        work = Path(temp)
        candidates = work / "files"
        fixtures(candidates)
        exercise(work / ("zellij" if args.zellij else "direct"), candidates, multiplexed=args.zellij)


if __name__ == "__main__":
    main()
