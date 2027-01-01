#!/usr/bin/env python3
"""Bounded static document exports and fzf image previews."""
import argparse
import codecs
from dataclasses import dataclass
from enum import Enum
import hashlib
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import tempfile

from preview_style import read_colors, safe
import preview_worker

MAX_DOCUMENT = 1024 * 1024
MAX_MEDIA = 24 * 1024 * 1024
MAX_OUTPUT = 32 * 1024 * 1024
TIMEOUT = 3
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".ico", ".heic", ".jxl"}


class Kind(Enum):
    IMAGE = "image"
    SVG = "svg"
    HTML = "html"
    MARKDOWN = "markdown"
    PDF = "pdf"


def kind(path):
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return Kind.IMAGE
    if suffix == ".svg":
        return Kind.SVG
    if suffix in {".html", ".htm", ".xhtml"}:
        return Kind.HTML
    if suffix in {".md", ".markdown"}:
        return Kind.MARKDOWN
    if suffix == ".pdf":
        return Kind.PDF
    return None


def read_bounded(path, limit):
    # The file may have changed after the picker generated its candidates.
    # Non-blocking open prevents a replaced FIFO from stalling the preview.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("not a regular file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file exceeds preview size limit")
    return data


def program(name):
    executable = shutil.which(name)
    if executable is None:
        raise ValueError(f"{name} is not installed")
    return executable


def takumi_program():
    executable = Path(program("takumi")).resolve(strict=True)
    # The pinned npm CLI uses spawnSync with inherited stdio. Killing that
    # launcher on a Python timeout does not kill the native renderer. Resolve
    # its platform binary directly, keeping it in fzf's cancellation group.
    if (executable.name != "takumi.js" or executable.parent.parent.name != "cli"
            or executable.parent.parent.parent.name != "@takumi-rs"):
        return str(executable)
    arch = {"x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    if not arch or sys.platform not in {"darwin", "linux"}:
        raise ValueError("unsupported Takumi npm platform")
    relative = Path("@takumi-rs") / f"cli-{sys.platform}-{arch}" / "takumi"
    # npm can install platform dependencies locally or hoist them into an
    # ancestor node_modules directory, just as the launcher resolves them.
    for parent in executable.parents:
        candidate = parent / "node_modules" / relative
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.resolve(strict=True))
    raise ValueError("Takumi native CLI is not installed")


def child_limits():
    # Renderer output is written to files so the kernel can enforce the limit.
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))


def invoke(argv, data=None, timeout=TIMEOUT):
    # fzf cancels superseded previews. Keep children in the preview process
    # group and collect or kill them on timeout; never invoke a shell.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run(argv, input=data, stdout=output, stderr=errors,
                                timeout=timeout, preexec_fn=child_limits)
        if result.returncode:
            errors.seek(0)
            detail = errors.read(2048).decode("utf-8", "replace")
            raise ValueError(f"{Path(argv[0]).name} failed: {detail}")
        output.seek(0)
        return output.read(MAX_OUTPUT)


def markdown_template(mono):
    colors = read_colors()
    code_font = '"Geist Mono", monospace' if mono else "sans-serif"

    def color(role):
        value = colors.get(role)
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError(f"active theme missing {role}")
        return value

    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<style>
html {{ color: {color("text")}; background: {color("surface")}; font-family: sans-serif; }}
body {{ margin: 0; padding: 24px; font-size: 18px; line-height: 1.45; overflow-wrap: break-word; }}
h1,h2,h3,h4 {{ color: {color("text")}; line-height: 1.2; margin: 0.8em 0 0.4em; }}
h1 {{ font-size: 30px; }} h2 {{ font-size: 24px; }}
a {{ color: {color("syntax.function")}; }}
pre,code {{ background: {color("surface.raised")}; font-family: {code_font}; }}
pre {{ padding: 12px; white-space: pre-wrap; }}
blockquote {{ border-left: 3px solid {color("border")}; margin: 12px 0; padding-left: 12px; }}
table {{ border-collapse: collapse; }} th,td {{ border: 1px solid {color("border")}; padding: 5px; }}
img {{ max-width: 100%; }}
</style><body><!-- DOTFILES_MARKDOWN --></body></html>"""


def markdown_html(data, mono):
    body = invoke([program("markdown-it"), "--no-html"], data).decode("utf-8")
    return markdown_template(mono).replace("<!-- DOTFILES_MARKDOWN -->", body, 1).encode()


def html_content(path, data, mono=None):
    if kind(path) is Kind.MARKDOWN:
        return markdown_html(data, mono)
    if kind(path) is Kind.HTML:
        return data
    raise ValueError("render accepts HTML and Markdown")


def render(data, fmt, width, height=None, fonts=()):
    if fmt == "html":
        return data
    # stdin has no resource root: local and remote assets are unavailable.
    # Do not grant document-selected directories or run document scripts.
    takumi = takumi_program()
    font_args = [arg for font in fonts for arg in ("--font", str(font.resolve(strict=True)))]
    if fmt == "pdf":
        return invoke([takumi, "pdf", "-", "-o", "-", "--deny-warnings", *font_args], data, timeout=15)
    args = [takumi, "image", "-", "-o", "-", "--format", fmt, "--width", str(width),
            "--color-scheme", "dark", "--deny-warnings", *font_args]
    if height is not None:
        args.extend(["--height", str(height)])
    return invoke(args, data)


@dataclass(frozen=True)
class Viewport:
    columns: int
    lines: int

    @property
    def dimensions(self):
        return min(self.columns * 10, 1600), min(self.lines * 20, 1600)

    @property
    def placement(self):
        return f"{self.columns}x{self.lines}@0x0"

    @classmethod
    def from_env(cls):
        # Reserve a row/column for fzf wrapping and scroll indicators.
        cols = int(os.environ.get("FZF_PREVIEW_COLUMNS", "0"))
        lines = int(os.environ.get("FZF_PREVIEW_LINES", "0"))
        if cols < 5 or lines < 3:
            raise ValueError("preview window too small")
        return cls(min(cols - 1, 200), min(lines - 1, 100))


def graphics():
    mode = os.environ.get("DOTFILES_PREVIEW_GRAPHICS", "auto")
    if os.environ.get("NO_COLOR") or mode == "off":
        return None
    # Auto is deliberately conservative for multiplexers and remote sessions:
    # their graphics support cannot be inferred from the parent Kitty variable.
    if mode != "kitty" and (not os.environ.get("KITTY_WINDOW_ID")
                           or any(os.environ.get(name) for name in ("ZELLIJ", "TMUX", "SSH_CONNECTION"))):
        return None
    if shutil.which("kitten"):
        return ["kitten", "icat"]
    if shutil.which("kitty"):
        return ["kitty", "+kitten", "icat"]
    return None


def kitty_preview(command, viewport, image):
    output = invoke([*command, "--clear", "--transfer-mode=stream", "--unicode-placeholder",
                     "--stdin=no", f"--place={viewport.placement}", str(image)])
    # icat emits an ANSI reset without a final newline. Keep it attached to
    # the previous row to avoid an extra fzf scroll indicator.
    if output.endswith(b"\n\x1b[m"):
        output = output[:-4] + b"\x1b[m\n"
    sys.stdout.buffer.write(output)


def cached_png(data, identity, produce):
    directory = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "dotfiles" / "rich-preview"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("preview cache must be private")
    key = hashlib.sha256(repr(identity).encode() + data).hexdigest()
    target = directory / (key + ".png")
    if target.is_file() and not target.is_symlink() and target.stat().st_size <= MAX_OUTPUT:
        os.utime(target, None)
        return target
    result = produce()
    if not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("renderer did not return PNG")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(result)
            stream.close()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    # Bound old cache entries, including from previous tool or theme versions.
    entries = []
    for entry in directory.glob("*.png"):
        try:
            entries.append((entry.stat().st_mtime, entry))
        except FileNotFoundError:
            pass
    for _, entry in sorted(entries, reverse=True)[64:]:
        entry.unlink(missing_ok=True)
    return target


def binary_identity(name):
    return preview_worker.file_identity(program(name))


def text_preview(path, source=False, language=None):
    # Preserve the existing file preview contract: bounded sample, original
    # basename for syntax detection, and full explicit source views.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("not a regular file")
        data = stream.read(65536)
    if len(data) == 65536:
        decoder = codecs.getincrementaldecoder("utf-8")("surrogateescape")
        decoder.decode(data)
        pending, _ = decoder.getstate()
        data = data[:len(data) - len(pending)]
    controls = bytes(range(9)) + b"\x0b" + bytes(range(14, 32)) + b"\x7f"
    binary = data.translate(None, controls) != data
    viewer = Path(__file__).resolve().parents[1] / "bin/dotfiles-view"
    with tempfile.TemporaryDirectory(prefix="dotfiles-preview.") as scratch:
        sample = Path(scratch) / path.name
        sample.write_bytes(data)
        if binary:
            try:
                mime = invoke([program("file"), "-b", "--mime-type", "--", str(sample)]).decode().strip()
            except (OSError, ValueError, subprocess.SubprocessError):
                mime = ""
            print("Binary file" + ("  " + safe(mime) if mime else ""))
        elif source:
            args = [str(viewer), "--preview"]
            if language:
                args.extend(["--language", language])
            return subprocess.run([*args, "--", str(path.absolute())]).returncode
        elif not os.environ.get("NO_COLOR") and shutil.which("lumis"):
            return subprocess.run([str(viewer), "--preview", "--line-numbers", "--line-range=:200",
                                   "--", str(sample)]).returncode
        else:
            # head counts newline-delimited lines, not all Unicode separators.
            lines = data.split(b"\n", 200)
            if len(lines) > 200:
                data = b"\n".join(lines[:200]) + b"\n"
            sys.stdout.buffer.write(data)
    return 0


def pdf_text(data):
    content = invoke([program("pdftotext"), "-f", "1", "-l", "1", "-", "-"], data)
    try:
        metadata = invoke([program("pdfinfo"), "-"], data).decode("utf-8", "replace")
        for line in metadata.splitlines():
            if line.startswith(("Pages:", "Page size:", "Title:")):
                print(safe(line))
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    for line in content[:65536].decode("utf-8", "replace").splitlines()[:200]:
        print(safe(line))


def preview(path):
    file_kind = kind(path)
    if file_kind is None:
        raise ValueError("not a visual file")
    command = graphics()
    if not command:
        raise ValueError("graphics unavailable")
    viewport = Viewport.from_env()
    width, height = viewport.dimensions
    if file_kind is Kind.IMAGE:
        resolved = path.resolve(strict=True)
        if not resolved.is_file() or resolved.stat().st_size > MAX_MEDIA:
            raise ValueError("image exceeds preview size limit")
        # The transport decodes existing images without an intermediate render.
        kitty_preview(command, viewport, resolved)
        return
    if file_kind is Kind.PDF:
        data = read_bounded(path, MAX_MEDIA)
        args = [program("pdftoppm"), "-f", "1", "-l", "1", "-scale-to", str(min(width, height)), "-png", "-"]
        image = cached_png(data, ("pdf", binary_identity("pdftoppm"), width, height), lambda: invoke(args, data))
    elif file_kind in (Kind.SVG, Kind.HTML, Kind.MARKDOWN):
        data = read_bounded(path, MAX_DOCUMENT)
        # Assets are blocked. Cache the source and theme before invoking the
        # Markdown parser so a warm preview does not start another Node process.
        worker = preview_worker.worker_resources()
        mono = (worker[2] if worker else preview_worker.markdown_font()) if file_kind is Kind.MARKDOWN else None
        template = markdown_template(mono) if file_kind is Kind.MARKDOWN else ""
        identity = (2, file_kind.value, width, height, template)
        if mono:
            identity += (preview_worker.file_identity(mono),)
        if worker:
            identity += ("worker", preview_worker.worker_identity(worker))
            image = cached_png(data, identity,
                               lambda: preview_worker.request(worker, data, file_kind.value,
                                                              width, height, template))
        else:
            identity += ("cli", preview_worker.file_identity(takumi_program()))
            if file_kind is Kind.MARKDOWN:
                identity += (binary_identity("markdown-it"),)
            image = cached_png(data, identity,
                               lambda: render(data if file_kind is Kind.SVG else html_content(path, data, mono),
                                              "png", width, height, (mono,) if mono else ()))
    else:
        raise ValueError("not a visual file")
    kitty_preview(command, viewport, image)


def dimension(value):
    result = int(value)
    if not 1 <= result <= 2400:
        raise argparse.ArgumentTypeError("dimension must be between 1 and 2400")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    show = actions.add_parser("preview")
    show.add_argument("--source", action="store_true")
    show.add_argument("--language")
    show.add_argument("path", type=Path)
    export = actions.add_parser("render")
    export.add_argument("path", type=Path)
    export.add_argument("-o", "--output", type=Path, required=True)
    export.add_argument("--width", type=dimension, default=1200)
    export.add_argument("--height", type=dimension, default=630)
    export.add_argument("--font", type=Path, action="append", default=[])
    args = parser.parse_args()
    try:
        if args.action == "preview":
            if not args.source:
                try:
                    preview(args.path)
                    return 0
                except (OSError, ValueError, subprocess.SubprocessError):
                    if kind(args.path) is Kind.PDF:
                        try:
                            pdf_text(read_bounded(args.path, MAX_MEDIA))
                            return 0
                        except (OSError, ValueError, subprocess.SubprocessError):
                            pass
            return text_preview(args.path, args.source, args.language)
        else:
            fmt = args.output.suffix.lower().removeprefix(".")
            if fmt not in {"html", "png", "svg", "pdf"}:
                raise ValueError("output extension must be .html, .png, .svg or .pdf")
            mono = preview_worker.markdown_font() if kind(args.path) is Kind.MARKDOWN else None
            html = html_content(args.path, read_bounded(args.path, MAX_DOCUMENT), mono)
            result = render(html, fmt, args.width, args.height,
                            ([mono] if mono else []) + args.font)
            with args.output.open("xb") as stream:
                stream.write(result)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if args.action == "render":
            print(f"dotfiles-preview: {safe(str(error))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # fzf kills the preview process group. For a direct SIGTERM, raise
    # through subprocess.run's cleanup rather than abandoning its child.
    def cancelled(_signum, _frame):
        raise SystemExit(130)

    signal.signal(signal.SIGTERM, cancelled)
    sys.exit(main())
