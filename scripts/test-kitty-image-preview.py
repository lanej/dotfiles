"""Drive the actual Kitty shortcut, Zellij split, and icat pixels on an X11 display."""
import json
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import sys
import tempfile
import time
import zlib

from PIL import ImageChops, ImageGrab

ROOT = Path(__file__).resolve().parents[1]
IMAGE = Path("docs/screenshots/plan-viewer/fixture-running-overview.png")
URL = "https://example.invalid/release?q=exact"


def png(path, color, width=120, height=96):
    def chunk(kind, contents):
        return struct.pack(">I", len(contents)) + kind + contents + struct.pack(">I", zlib.crc32(kind + contents))
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = (b"\0" + bytes(color) * width) * height
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def pallet_stl():
    """An asymmetric stack with visible gaps. The exact ASCII mesh also renders in GitHub Markdown."""
    boxes = [
        # Three runners and a deck, then cartons at different heights.
        (2, 0, 0, 8, 80, 6), (47, 0, 0, 53, 80, 6), (92, 0, 0, 98, 80, 6),
        (0, 0, 6, 100, 80, 9),
        (2, 2, 9, 37, 37, 37), (39, 2, 9, 70, 37, 27), (72, 2, 9, 98, 37, 52),
        (2, 39, 9, 61, 78, 44), (63, 39, 9, 98, 78, 35),
        (4, 41, 44, 30, 76, 72), (32, 41, 44, 59, 76, 62),
        (65, 41, 35, 96, 76, 64),
    ]
    lines = ["solid pallet"]
    for x, y, z, X, Y, Z in boxes:
        corners = [(x, y, z), (X, y, z), (X, Y, z), (x, Y, z),
                   (x, y, Z), (X, y, Z), (X, Y, Z), (x, Y, Z)]
        for normal, (a, b, c, d) in [
            ("0 0 -1", (0, 3, 2, 1)), ("0 0 1", (4, 5, 6, 7)),
            ("0 -1 0", (0, 1, 5, 4)), ("0 1 0", (3, 7, 6, 2)),
            ("-1 0 0", (0, 4, 7, 3)), ("1 0 0", (1, 2, 6, 5)),
        ]:
            for triangle in ((a, b, c), (a, c, d)):
                lines.extend([f"  facet normal {normal}", "    outer loop"])
                lines.extend("      vertex %d %d %d" % corners[i] for i in triangle)
                lines.extend(["    endloop", "  endfacet"])
    return "\n".join([*lines, "endsolid pallet", ""])


def until(label, predicate, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except (subprocess.SubprocessError, FileNotFoundError, json.JSONDecodeError):
            pass
        time.sleep(0.1)
    raise AssertionError(f"Timed out waiting for {label}")


def configuration():
    source = (ROOT / "zellij/config.kdl").read_text()
    binding = re.search(r'(?ms)^        bind "Ctrl Alt F12" \{.*?^        \}', source)
    if binding is None:
        raise AssertionError("The production image-hint binding is missing")
    return ('default_mode "locked"\nshow_startup_tips false\nshow_release_notes false\n'
            'pane_frame_style "full"\nkeybinds clear-defaults=true {\n shared {\n'
            + binding.group() + '\n }\n}\n')


def exercise(work):
    home = work / "home"
    home.mkdir()
    session = "image-hints-test"
    repo, source = work / "checkout", work / "treehouse-14"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "fixture", "--allow-empty"], check=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(source)], check=True)
    png(repo / IMAGE, (20, 60, 240))
    png(source / IMAGE, (245, 35, 40))
    reference = source / "src/reference.rs"
    reference.parent.mkdir()
    reference.write_text("fn reference_line() {}\n" * 60)
    scratch = source / "scratch.rs"
    scratch.write_text("original\n")
    editor_init = work / "editor.lua"
    editor_init.write_text("vim.opt.runtimepath:prepend(" + json.dumps(str(ROOT / "nvim")) + ")\n"
                           "vim.opt.hidden = true\nrequire('file-opener').setup()\n")
    env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_CACHE_HOME": str(home / ".cache"), "XDG_DATA_HOME": str(home / ".local/share"),
           "XDG_RUNTIME_DIR": str(work / "run"), "ZELLIJ_SOCKET_DIR": str(work / "run"),
           "PATH": str(work / "bin") + os.pathsep + os.environ["PATH"]}
    env.pop("WAYLAND_DISPLAY", None)
    (work / "run").mkdir(mode=0o700)
    (work / "bin").mkdir()
    (work / "bin/hint-native").symlink_to(Path(os.environ["KITTY_NATIVE_HINTS_BIN"]).resolve())
    release_receiver = work / "release-receiver"
    receiver = work / "bin/zellij-image-hints"
    receiver.write_text(
        "#!/bin/sh\n"
        f"while [ ! -f {shlex.quote(str(release_receiver))} ]; do sleep .05; done\n"
        f'exec {shlex.quote(str(ROOT / "bin/zellij-image-hints"))} "$@"\n'
    )
    receiver.chmod(0o755)
    (work / "bin/zellij-helper").symlink_to(ROOT / "bin/zellij-helper")
    subprocess.run(["make", "-s", "kitty-config", "zellij-config"], cwd=ROOT, env=env, check=True)
    palette = dict(line.split() for line in (ROOT / "design-system/generated/kitty.conf").read_text().splitlines()
                   if line and not line.startswith("#"))
    config = work / "config.kdl"
    # Keep the real image-hint binding independent of unrelated runtime/plugin modes.
    config.write_text(configuration())
    checked = subprocess.run(["zellij", "--config", str(config), "setup", "--check"],
                             env=env, capture_output=True, text=True)
    if checked.returncode:
        raise AssertionError("Invalid preview configuration:\n" + checked.stdout + checked.stderr)
    fixture = work / "source.py"
    fixture.write_text('''import os, signal, time
time.sleep(.4)
width = os.get_terminal_size().columns
print("Kitty hint selection")
print()
print("Choose a link with asdfghjkl. Escape returns to the terminal.")
print()
print("Ignore missing/example.png and docs/screenshots here")
print("Preview (docs/screenshots/plan-viewer/fixture-".rjust(width - 2))
print("  running-overview.png).")
print("\\033]8;;''' + URL + '''\\033\\\\release notes\\033]8;;\\033\\\\", flush=True)
print("\\033]8;;https://sw.kovidgoyal.net/kitty/\\033\\\\Kitty documentation\\033]8;;\\033\\\\", flush=True)
print("src/reference.rs:42:7", flush=True)
print("\\033[33mwarning\\033[0m  \\033[36mhttps://example.invalid/\\033[32mreference\\033[0m", flush=True)
# Keep the hint targets intact underneath the review notes.
while not os.path.exists("pallet.stl"):
    time.sleep(.05)
print("\\033[?1049h\\033[2J\\033[H")
print("  \\033[1;32mPallet review\\033[0m")
print("  8 cartons on 2 layers")
print()
print("  \\033[36mzellij-pane preview pallet.stl\\033[0m")
print()
print("  \\033[1;32mCamera\\033[0m")
print("  h / l     Orbit left / right")
print("  j / k     Orbit down / up")
print("  + / -     Zoom in / out")
print("  r         Reset view")
print()
print("  \\033[1;32mDisplay\\033[0m")
print("  1         Wireframe")
print("  2         Flat")
print("  3         Phong")
print("  Space     Toggle spin")
print("  q         Quit", flush=True)
while os.path.exists("pallet.stl"):
    time.sleep(.05)
print("\\033[?1049l", end="", flush=True)
signal.pause()
''')
    layout = work / "layout.kdl"
    layout.write_text('layout {\n    pane name="Workspace" command="python3" cwd=' + json.dumps(str(source)) +
                      ' { args ' + json.dumps(str(fixture)) + '; }\n}\n')
    opener = work / "bin/open-hint"
    opener.write_text('#!/bin/sh\nprintf "%s" "$1" > "$HOME/opened-url"\n')
    opener.chmod(0o755)
    desktop_opener = work / "bin/xdg-open"
    desktop_opener.write_text('#!/bin/sh\n[ "$#" = 1 ] || exit 1\nprintf "%s" "$1" > "$HOME/opened-target"\n')
    desktop_opener.chmod(0o755)
    socket = "unix:" + str(work / "kitty.sock")
    def command(*args):
        return subprocess.check_output(args, env=env, text=True, stderr=subprocess.DEVNULL, timeout=6)
    def remote(*args):
        return command("kitten", "@", "--to", socket, *args)
    def panes():
        return json.loads(command("zellij", "--session", session, "action", "list-panes", "--json"))
    def key(name):
        command("xdotool", "key", "--clearmodifiers", name)
    def hint(fragment, label, url_mode=False, check_receiver_hidden=False, copy_mode=False):
        title = "Copy hint" if copy_mode else ("Choose URL" if url_mode else "Choose text")
        badge_rgb = bytes.fromhex(palette["selection_background"].lstrip("#"))
        badge = re.compile(r"\x1b\[[\d:;]*48:2:" + ":".join(map(str, badge_rgb)) + r"[;m]")
        def find():
            for os_window in json.loads(remote("ls")):
                for tab in os_window["tabs"]:
                    for window in tab["windows"]:
                        if window["title"] == title and window["is_active"]:
                            output = remote("get-text", "--ansi", "--match", f'id:{window["id"]}')
                            plain = re.sub(r"\x1b\[[\d:;]*m", "", output)
                            if fragment in plain and badge.search(output):
                                return window["id"]
            return None
        key("super+shift+y" if copy_mode else ("ctrl+shift+e" if url_mode else "super+shift+u"))
        if check_receiver_hidden:
            until("the Zellij receiver pane", lambda: any(p["title"] == "Kitty hints" for p in panes()))
            visible = remote("get-text")
            if "Kitty hints" in visible or "Kitty hint selection" not in visible:
                raise AssertionError("The receiver interrupted the source view before the hints appeared")
            release_receiver.touch()
        overlay_id = until("a native Kitty hint for " + fragment, find)
        expected_helper = os.environ.get("KITTY_NATIVE_HINTS_BIN")
        if expected_helper:
            active = next(w for ow in json.loads(remote("ls")) for tab in ow["tabs"]
                          for w in tab["windows"] if w["id"] == overlay_id)
            if not active.get("cmdline") or Path(active["cmdline"][0]).resolve() != Path(expected_helper).resolve():
                raise AssertionError(f"Expected native Go picker, found {active.get('cmdline')}")
        # The overlay dims individual cells rather than changing the window palette.
        colors = remote("get-colors", "--match", f"id:{overlay_id}")
        if not re.search(r"^background\s+" + palette["background"] + r"$", colors, re.I | re.M):
            raise AssertionError("The overlay changed the source theme")
        artifacts = os.environ.get("KITTY_HINT_ARTIFACTS")
        if artifacts and not copy_mode and (url_mode or fragment in ("screenshots/plan-viewer", "reference.rs")):
            image = ImageGrab.grab().convert("RGB")
            colors = dict((color, count) for count, color in image.getcolors(image.width * image.height))
            keys = ["selection_background", "color0"]
            if url_mode:
                keys += ["url_color", "color2"]
            expected = [tuple(bytes.fromhex(palette[key].lstrip("#"))) for key in keys]
            for color in expected:
                if colors.get(color, 0) < 5:
                    raise AssertionError(f"Missing rendered hint color {color}")
            destination = Path(artifacts)
            destination.mkdir(parents=True, exist_ok=True)
            geometry = dict(line.split("=", 1) for line in command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
            x, y, width, height = (int(geometry[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))
            image.crop((x, y, x + width, y + height)).save(destination / (
                "url-hints.png" if url_mode else ("file-hints.png" if fragment == "reference.rs" else "hints.png")))
        key(label)

    log = work / "kitty.log"
    with log.open("w") as output:
        app = subprocess.Popen(["kitty", "--dump-bytes", str(work / "terminal.bin"),
                                "--listen-on", socket, "-o", "allow_remote_control=socket-only",
                                "-o", "linux_display_server=x11", "-o", "allow_hyperlinks=yes",
                                "-o", "open_url_with=" + str(opener), "-o", "initial_window_width=100c",
                                "-o", "initial_window_height=32c", "-o", "remember_window_size=no",
                                "--directory", str(repo), "zellij", "--config", str(config),
                                "--session", session, "--new-session-with-layout", str(layout)],
                               env=env, stdout=output, stderr=output)
        try:
            until("the source pane", lambda: any(p.get("pane_cwd") == str(source) for p in panes()))
            until("the original preview", lambda: "running-overview.png" in remote("get-text"))
            # Xvfb has no window manager to assign keyboard focus.
            xid = command("xdotool", "search", "--onlyvisible", "--class", "kitty").splitlines()[-1]
            command("xdotool", "windowfocus", "--sync", xid)
            source_colors = remote("get-colors")
            hint("example.invalid/reference", "Escape", url_mode=True)
            until("URL hint cancellation restores the source window", lambda:
                  all(window["title"] != "Choose URL" for os_window in json.loads(remote("ls"))
                      for tab in os_window["tabs"] for window in tab["windows"]))
            if remote("get-colors") != source_colors:
                raise AssertionError("Cancelling URL hints changed the source pane colors")
            hint("screenshots/plan-viewer", "a", check_receiver_hidden=True)
            def preview_has_focus():
                current = panes()
                original = next((p for p in current if str(fixture) in (p.get("terminal_command") or "")), None)
                return original and any(
                    "image-view --slot" in (p.get("terminal_command") or "") and p["is_focused"]
                    and not p["is_floating"] and p["tab_id"] == original["tab_id"]
                    and p["pane_x"] >= original["pane_x"] + original["pane_columns"] for p in current)
            until("the focused icat split beside the originating worktree", preview_has_focus)
            def pixel_count(image, color):
                return sum(count for count, pixel in image.getcolors(image.width * image.height) if pixel == color)

            def screenshot():
                return ImageGrab.grab().convert("RGB")

            red, green = (245, 35, 40), (21, 231, 37)
            until("the source worktree's red image pixels", lambda: pixel_count(screenshot(), red) >= 200)
            until("the image viewer controls", lambda: "+/- zoom" in remote("get-text"))
            until("the source image dimensions", lambda: "120×96 px" in remote("get-text"))
            # Inspect actual Kitty pixels, not merely an icat exit status. The
            # solid-color source is 120x96 and must never be auto-upscaled.
            def image_bounds():
                image = ImageGrab.grab().convert("RGB")
                pixels = image.load()
                matches = [(x, y) for y in range(image.height) for x in range(image.width)
                           if pixels[x, y] == (245, 35, 40)]
                if len(matches) < 200:
                    return None
                xs, ys = zip(*matches)
                return min(xs), min(ys), max(xs) + 1, max(ys) + 1

            def bounded(bounds):
                x0, y0, x1, y1 = bounds
                if x1 - x0 > 120 or y1 - y0 > 96:
                    raise AssertionError(f"Image exceeded its 120x96 native pixels: {bounds}")
                return bounds

            before = bounded(until("bounded image pixels", image_bounds))

            def image_size():
                bounds = image_bounds()
                if bounds:
                    x0, y0, x1, y1 = bounds
                    return x1 - x0, y1 - y0

            key("equal")
            until("125% image pixels", lambda: image_size() == (150, 120))
            key("c")
            until("absolute preview path on the clipboard", lambda: command(
                "xclip", "-selection", "clipboard", "-out") == str((source / IMAGE).resolve()))
            key("o")
            until("the containing folder at the system opener", lambda: (
                home / "opened-target").read_text() == str((source / IMAGE).resolve().parent))
            key("shift+o")
            until("the image file at the system opener", lambda: (
                home / "opened-target").read_text() == str((source / IMAGE).resolve()))
            if not preview_has_focus() or image_size() != (150, 120):
                raise AssertionError("Preview actions changed focus or zoom")
            key("minus")
            until("native pixels after zooming out", lambda: image_bounds() == before)
            key("f")
            until("image fitted across the pane", lambda: (image_size() or (0, 0))[0] > 150)
            key("0")
            until("native size and position after reset", lambda: image_bounds() == before)
            geometry = dict(line.split("=", 1) for line in command(
                "xdotool", "getwindowgeometry", "--shell", xid).splitlines())
            original_width, original_height = (int(geometry[k]) for k in ("WIDTH", "HEIGHT"))
            resized_width = original_width - 100 if original_width > 700 else original_width + 100
            resized_height = original_height - 80 if original_height > 500 else original_height + 80
            command("xdotool", "windowsize", xid, str(resized_width), str(resized_height))

            def recentered():
                bounds = image_bounds()
                if not bounds:
                    return False
                x0, y0, x1, y1 = bounds
                return (x1 - x0, y1 - y0) == (120, 96) and x0 != before[0] and y0 != before[1]

            until("image to recenter after terminal resize", recentered)
            # Subsequent hint labels depend on line wrapping. Restore the Kitty
            # window before testing hyperlink selection and editor integration.
            command("xdotool", "windowsize", xid, str(original_width), str(original_height))
            until("original image bounds after restoring terminal dimensions", lambda: image_bounds() == before)
            initial = panes()
            original = next(p for p in initial if str(fixture) in (p.get("terminal_command") or ""))
            preview = next(p for p in initial if "image-view --slot" in (p.get("terminal_command") or ""))
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{original['id']}")

            def update_preview(path, operation="image"):
                result = command("zellij-helper", "pane", operation, "--session", session,
                                 "--tab", str(original["tab_id"]), str(path)).strip()
                if result != f"terminal_{preview['id']}":
                    raise AssertionError(f"CLI returned {result} instead of reusing pane {preview['id']}")
                current = panes()
                if {p["id"] for p in current} != {p["id"] for p in initial}:
                    raise AssertionError("Updating the preview changed the set of panes")
                if not any(p["id"] == original["id"] and p["is_focused"] for p in current):
                    raise AssertionError("Updating the preview stole source pane focus")

            def frame_with(color):
                frame = screenshot()
                return frame if pixel_count(frame, color) >= 200 else None

            before = until("the red preview with source focus", lambda: frame_with(red))
            # Regenerate the same path and keep the existing pane ID and geometry.
            revised = (38, 207, 223)
            registry = home / ".config/dotfiles/keybindings.toml"
            routes = home / ".config/zellij/file-routes.toml"
            # Detach setup's links before writing any fixture overrides.
            for link, source_file in [(registry, ROOT / "config/keybindings.toml"),
                                      (routes, ROOT / "zellij/file-routes.toml")]:
                if not link.is_symlink() or not link.samefile(source_file):
                    raise AssertionError(f"Missing managed configuration link: {link}")
                link.unlink()
            custom = work / "bin/custom-open"
            custom.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/custom-target"\n')
            custom.chmod(0o755)
            registry.write_text("[image_view]\nopen_file=['v']\nclose=['q']\n")
            routes.write_text("routes=[]\n[image_view.linux]\nopen_file=['custom-open', '--view']\n")
            png(source / IMAGE, revised)
            update_preview(source / IMAGE)

            def revised_frame():
                frame = frame_with(revised)
                return frame if frame is not None and not pixel_count(frame, red) else None

            after = until("new pixels in the same preview", revised_frame)
            artifacts = os.environ.get("KITTY_HINT_ARTIFACTS")
            if artifacts:
                geometry = dict(line.split("=", 1) for line in
                                command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
                x, y, width, height = (int(geometry[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))
                bounds = (x, y, x + width, y + height)
                frames = [frame.crop(bounds) for frame in (before, after)]
                frames[0].save(Path(artifacts) / "preview-reuse.gif", save_all=True,
                               append_images=frames[1:], duration=1500, loop=0)

            until("configured preview controls", lambda: "v file" in remote("get-text"))
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{preview['id']}")
            until("the updated preview to gain focus", preview_has_focus)
            key("v")
            until("custom viewer arguments", lambda: (home / "custom-target").read_text().splitlines()
                  == ["--view", str((source / IMAGE).resolve())])
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{original['id']}")
            registry.unlink()
            routes.unlink()

            model = source / "pallet.stl"
            model.write_text(pallet_stl(), encoding="ascii")
            update_preview(model, "preview")
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{preview['id']}")
            until("the model viewer", lambda: "phong" in remote("get-text"))
            geometry = dict(line.split("=", 1) for line in
                            command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
            x, y, width, height = (int(geometry[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
            # Exclude pane borders, status, and FPS. Only compare the model itself.
            body = (x + width * 55 // 100, y + height // 5, x + width * 95 // 100, y + height * 4 // 5)
            def model_frame():
                frame = screenshot().crop(body).convert("L")
                return frame if frame.getextrema()[1] > 80 else None

            start = until("visible model pixels", model_frame)
            def rotated_frame():
                frame = model_frame()
                if frame and sum(ImageChops.difference(start, frame).histogram()[32:]) > 300:
                    return frame
                return None

            for movement in "hjkl":
                key(movement)
                rotated = until(f"model movement from {movement}", rotated_frame)
                if artifacts:
                    rotated.save(Path(artifacts) / f"orbit-{movement}.png")
                key("r")
                until("the original camera angle", lambda: model_frame() and not rotated_frame())

            if artifacts:
                # Keep both render modes at the same camera angle for visual comparison.
                output = Path(artifacts)
                (output / model.name).write_bytes(model.read_bytes())
                for stroke in ("minus", "h", "h", "h", "j"):
                    key(stroke)
                    time.sleep(.25)
                screenshot().crop(bounds).save(output / "pallet-shaded.png")
                key("1")
                time.sleep(.35)
                screenshot().crop(bounds).save(output / "pallet-wireframe.png")
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{original['id']}")

            tiny = source / "tiny-4px.png"
            png(tiny, green, width=4, height=4)
            update_preview(tiny)
            model.unlink()
            until("the tiny image viewer", lambda:
                  "tiny-4px.png" in remote("get-text")
                  and "4×4 px" in remote("get-text"))

            def tiny_pixels():
                return pixel_count(screenshot(), green)

            def tiny_replacement():
                frame = screenshot()
                return 0 < pixel_count(frame, green) <= 16 and not pixel_count(frame, revised)

            until("the replacement image and removal of the previous image", tiny_replacement)
            original_geometry = dict(line.split("=", 1) for line in
                                     command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
            original_size = (original_geometry["WIDTH"], original_geometry["HEIGHT"])
            original_columns = next(window["columns"] for os_window in json.loads(remote("ls"))
                                    for tab in os_window["tabs"] for window in tab["windows"])
            command("xdotool", "windowsize", xid, "800", "480")
            until("the resized Kitty terminal", lambda: any(
                window["columns"] != original_columns for os_window in json.loads(remote("ls"))
                for tab in os_window["tabs"] for window in tab["windows"]))
            until("the four-pixel image after resize", lambda: 0 < tiny_pixels() <= 16)
            command("xdotool", "windowsize", xid, *original_size)
            until("the original terminal width", lambda: any(
                window["columns"] == original_columns for os_window in json.loads(remote("ls"))
                for tab in os_window["tabs"] for window in tab["windows"]))
            until("the unscaled image after restoring size", lambda: 0 < tiny_pixels() <= 16)
            command("zellij", "--session", session, "action", "focus-pane-id", f"terminal_{preview['id']}")
            key("Return")
            until("the preview pane to close", lambda: not any(p["id"] == preview["id"] for p in panes()))

            hint("lease notes", "Escape")
            until("hint cancellation restores the source window", lambda:
                  all(window["title"] != "Choose text" for os_window in json.loads(remote("ls"))
                      for tab in os_window["tabs"] for window in tab["windows"]))
            if remote("get-colors") != source_colors:
                raise AssertionError("Cancelling hints changed the source pane colors")
            # Copy modes must update the local X11 clipboard without opening a URL,
            # spawning a preview/editor, or leaving the receiver active.
            def clipboard():
                return command("xclip", "-selection", "clipboard", "-out")

            until("the prior receiver closed", lambda: all(p["title"] != "Kitty hints" for p in panes()))
            before_copy = {p["id"] for p in panes()}
            hint("lease notes", "s", copy_mode=True)
            until("exact URL copied to clipboard", lambda: clipboard() == URL)
            until("copy receiver released", lambda: {p["id"] for p in panes()} == before_copy)
            if (home / "opened-url").exists():
                raise AssertionError("Copying a URL launched the desktop opener")
            hint("screenshots/plan-viewer", "a", copy_mode=True)
            until("wrapped image path copied to clipboard", lambda: clipboard() == str(IMAGE))
            until("no preview created by copying", lambda: {p["id"] for p in panes()} == before_copy)
            hint("lease notes", "Escape", copy_mode=True)
            until("copy cancellation restores source", lambda: {p["id"] for p in panes()} == before_copy
                  and all(w["title"] != "Copy hint" for ow in json.loads(remote("ls"))
                          for tab in ow["tabs"] for w in tab["windows"]))
            if clipboard() != str(IMAGE):
                raise AssertionError("Cancelling copy mode changed the clipboard")
            hint("lease notes", "s")
            until("the exact hyperlink at the desktop opener", lambda: (home / "opened-url").read_text() == URL)
            editor_socket = work / "editor.sock"
            editor_id = command("zellij", "--session", session, "action", "new-pane", "--direction", "right",
                                "--cwd", str(source), "--", "nvim", "-u", str(editor_init),
                                "--listen", str(editor_socket), str(scratch)).strip()
            registry = work / "run" / f"lane-zellij-editors-{os.getuid()}"
            until("the existing Neovim registration", lambda: registry.exists() and list(registry.glob("*.json")))
            def editor(expression):
                return command("nvim", "--server", str(editor_socket), "--remote-expr", expression).strip()
            editor("luaeval(\"vim.api.nvim_buf_set_lines(0, 0, -1, false, {'unsaved work'}) or true\")")
            agent_id = next(p["id"] for p in panes() if str(fixture) in (p.get("terminal_command") or ""))
            command("zellij", "--session", session, "action", "focus-pane-id", str(agent_id))
            before_copy = {p["id"] for p in panes()}
            hint("reference.rs", "f", copy_mode=True)
            until("source reference copied with position", lambda: clipboard() == "src/reference.rs:42:7")
            until("copy restored the source pane", lambda: {p["id"] for p in panes()} == before_copy
                  and any(p["id"] == agent_id and p["is_focused"] for p in panes()))
            if editor('expand("%:p")') != str(scratch):
                raise AssertionError("Copying a file reference changed the Neovim buffer")
            hint("reference.rs", "f")
            until("the existing editor receives focus", lambda: any(
                f'terminal_{p["id"]}' == editor_id and p["is_focused"] for p in panes()))
            observed = json.loads(editor('json_encode([expand("%:p"), getcurpos()[1:2]])'))
            if observed != [str(reference), [42, 7]]:
                raise AssertionError(f"Wrong editor target: {observed}")
            retained = json.loads(editor('json_encode([getbufline(' + json.dumps(str(scratch)) +
                                         ', 1), getbufvar(' + json.dumps(str(scratch)) + ', "&modified")])'))
            if retained != [["unsaved work"], 1] or len([p for p in panes() if not p["is_plugin"]]) != 2:
                raise AssertionError("Opening a source file lost unsaved work or created another editor")
            artifacts = os.environ.get("KITTY_HINT_ARTIFACTS")
            if artifacts:
                until("the opened file is rendered", lambda: "reference_line" in remote("get-text"))
                geometry = dict(line.split("=", 1) for line in command("xdotool", "getwindowgeometry", "--shell", xid).splitlines())
                x, y, width, height = (int(geometry[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))
                ImageGrab.grab().crop((x, y, x + width, y + height)).save(Path(artifacts) / "file-opened.png")
            print("PASS: Cmd+Shift+U previews worktree images, opens web links, and reuses the right-hand Neovim at the selected source position.")
        except Exception:
            print(log.read_text()[-3200:], file=sys.stderr)
            stream = work / "terminal.bin"
            if stream.is_file():
                # Keep only placement and transfer headers, never graphics payloads.
                data = stream.read_bytes()
                headers = re.findall(rb"\x1b_G([^;\x1b]+)", data)
                print("Kitty graphics commands:", headers[-30:], file=sys.stderr)
                placements = re.findall(rb"\x1b_Ga=p,[^;\x1b]*?i=(\d+)", data)
                if placements:
                    probe = work / "graphics_state.py"
                    probe.write_text("""
from kittens.tui.handler import result_handler

def main(args):
    pass

@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    screen = boss.window_id_map[target_window_id].screen
    manager = screen.grman
    count = manager.image_count
    image = manager.image_for_client_id(int(args[1]))
    if image:
        pixels = image.pop('data')
        return str((count, image['width'], image['height'], image['refs.count'], image['texture_id'], len(pixels), pixels[:4]))
    return f'{count} images, placement target missing'
""")
                    try:
                        print("Kitty image state:", remote("kitten", str(probe), placements[-1].decode()), file=sys.stderr)
                    except subprocess.SubprocessError as error:
                        print("Cannot inspect Kitty image state:", error, file=sys.stderr)
            try:
                if destination := os.environ.get("KITTY_HINT_ARTIFACTS"):
                    Path(destination).mkdir(parents=True, exist_ok=True)
                    ImageGrab.grab().save(Path(destination) / "preview-failure.png")
            except OSError as error:
                print("Unable to capture the preview:", error, file=sys.stderr)
            try:
                print("Zellij panes:", command("zellij", "--session", session, "action", "list-panes", "--json"), file=sys.stderr)
            except subprocess.SubprocessError:
                pass
            try:
                for os_window in json.loads(remote("ls")):
                    for tab in os_window["tabs"]:
                        for window in tab["windows"]:
                            print("Kitty window:", window["title"], file=sys.stderr)
                            print(remote("get-text", "--match", f'id:{window["id"]}'), file=sys.stderr)
            except (subprocess.SubprocessError, ValueError):
                pass
            raise
        finally:
            subprocess.run(["zellij", "delete-session", session, "--force"], env=env, capture_output=True)
            app.terminate()
            try: app.wait(timeout=3)
            except subprocess.TimeoutExpired: app.kill(); app.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="image-hints-") as directory:
        exercise(Path(directory))
