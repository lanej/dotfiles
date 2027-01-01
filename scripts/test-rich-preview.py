#!/usr/bin/env python3
"""Verify preview routing and actual static document renders; simulate Kitty transport."""
import json
import os
import platform
from pathlib import Path
import shlex
import shutil
import socket
import select
import time
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest

import preview_worker

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "bin/dotfiles-preview"
PNG = b"\x89PNG\r\n\x1a\n"


class RichPreview(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name).resolve()
        self.tools = self.work / "bin"
        self.tools.mkdir()
        self.env = dict(os.environ, HOME=str(self.work), XDG_CACHE_HOME=str(self.work / "cache"),
                        XDG_STATE_HOME=str(self.work / "state"), DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"),
                        PATH=f"{self.tools}{os.pathsep}{os.environ['PATH']}", DOTFILES_PREVIEW_GRAPHICS="kitty",
                        FZF_PREVIEW_COLUMNS="70", FZF_PREVIEW_LINES="24", CALLS=str(self.work / "calls"))
        self.env.pop("NO_COLOR", None)
        self.stub("kitten", """import json, os, sys
from pathlib import Path
path = Path(sys.argv[-1])
assert path.read_bytes().startswith(b'\\x89PNG\\r\\n\\x1a\\n')
with open(os.environ['CALLS'], 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
print('visual transport')
""")
        self.markdown = self.work / "notes two words.md"
        self.markdown.write_text("# Preview heading\n\nA **bold** paragraph.\n\n<em>Raw HTML</em>\n\n"
                                 "Inline `code`.\n\n```sh\ngit status\n```\n")
        self.addCleanup(self.stop_worker)

    def stop_worker(self):
        with patch.dict(os.environ, self.env):
            resources = preview_worker.worker_resources()
            if resources:
                preview_worker.stop(resources)

    def stub(self, name, source):
        path = self.tools / name
        path.write_text(f"#!{sys.executable}\n{source}")
        path.chmod(0o755)

    def run_preview(self, *args, **changes):
        return subprocess.run([PREVIEW, *args], env={**self.env, **changes}, cwd=self.work,
                              capture_output=True, timeout=30)

    def export(self, suffix):
        path = self.work / f"out.{suffix}"
        result = self.run_preview("render", "--width", "600", "--height", "400", "-o", path, "--", self.markdown)
        self.assertEqual(result.returncode, 0, result.stderr)
        return path

    def calls(self):
        return [json.loads(line) for line in (self.work / "calls").read_text().splitlines()]

    def test_real_static_exports_and_pdf_fallback(self):
        html = self.export("html")
        self.assertIn("&lt;em&gt;Raw HTML&lt;/em&gt;", html.read_text())
        self.assertTrue(self.export("png").read_bytes().startswith(PNG))
        self.assertIn(b"<svg", self.export("svg").read_bytes()[:500])
        pdf = self.export("pdf")
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        plain = self.run_preview("path", "--", pdf, DOTFILES_PREVIEW_GRAPHICS="off")
        self.assertIn(b"Pages:", plain.stdout)
        self.assertIn(b"Preview heading", plain.stdout)
        self.assertIn(b"git status", plain.stdout)
        visual = self.run_preview("path", "--", pdf)
        self.assertEqual(visual.stdout, b"visual transport\n", visual.stderr)
        self.assertIn("--unicode-placeholder", self.calls()[-1])

    def test_cache_resize_and_source_route(self):
        first = self.run_preview("path", "--", self.markdown)
        self.assertEqual(first.stdout, b"visual transport\n", first.stderr)
        original = Path(self.calls()[-1][-1])
        self.assertTrue(original.read_bytes().startswith(PNG))
        mtime = original.stat().st_mtime_ns
        second = self.run_preview("selection", "--", self.markdown)
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual(Path(self.calls()[-1][-1]), original)
        self.assertGreaterEqual(original.stat().st_mtime_ns, mtime)
        resized = self.run_preview("path", "--", self.markdown, FZF_PREVIEW_COLUMNS="45")
        self.assertEqual(resized.stdout, first.stdout)
        self.assertNotEqual(Path(self.calls()[-1][-1]), original)
        source = self.run_preview("source", "--", self.markdown, NO_COLOR="1")
        self.assertEqual(source.stdout, self.markdown.read_bytes())
        self.assertEqual(len(self.calls()), 3)
        self.markdown.write_text("# Updated\n")
        self.assertEqual(self.run_preview("path", "--", self.markdown).stdout, first.stdout)
        self.assertNotEqual(Path(self.calls()[-1][-1]), original)

    def test_existing_images_do_not_need_takumi(self):
        png = self.export("png")
        self.stub("takumi", "raise SystemExit('broken renderer')\n")
        result = self.run_preview("path", "--", png)
        self.assertEqual(result.stdout, b"visual transport\n")
        self.assertEqual(Path(self.calls()[-1][-1]), png)

    def test_svg_is_rasterized_without_granting_file_access(self):
        svg = self.work / "figure.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40">'
                       '<rect width="60" height="40" fill="#0D1513"/></svg>')
        result = self.run_preview("path", "--", svg)
        self.assertEqual(result.stdout, b"visual transport\n")
        self.assertTrue(Path(self.calls()[-1][-1]).read_bytes().startswith(PNG))

    def test_unsafe_resources_and_graphics_fallback(self):
        secret = self.work / "secret.png"
        secret.write_bytes(self.export("png").read_bytes())
        html = self.work / "unsafe.html"
        html.write_text(f'<img src="{secret.as_uri()}">')
        rejected = self.run_preview("render", "-o", self.work / "unsafe.png", "--", html)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse((self.work / "unsafe.png").exists())
        self.assertIn(b"img src", self.run_preview("path", "--", html).stdout)
        self.assertIn(b"# Preview heading", self.run_preview("path", "--", self.markdown, NO_COLOR="1").stdout)
        self.assertFalse((self.work / "calls").exists())

    def test_frecent_selects_with_shared_path_preview(self):
        history = ROOT / "scripts/file-history.py"
        # A previously opened file is enough for the global picker; no fd scan needed.
        subprocess.run([sys.executable, history, "record", "--", self.markdown],
                       env=self.env, check=True)
        self.stub("fzf", """import json, os, sys
with open(os.environ['CALLS'], 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
sys.stdout.buffer.write(sys.stdin.buffer.read())
""")
        result = subprocess.run([sys.executable, history, "pick", "--global", "--print0"],
                                env=self.env, capture_output=True, check=True)
        self.assertEqual(result.stdout, os.fsencode(self.markdown) + b"\0")
        args = self.calls()[0]
        command = args[args.index("--preview") + 1]
        # Expand a candidate as fzf would, preserving spaces.
        preview = command.replace("{}", shlex.quote(str(self.markdown)))
        rendered = subprocess.run(["sh", "-c", preview], env=self.env, capture_output=True)
        self.assertEqual(rendered.stdout, b"visual transport\n")

    def test_ctrl_t_preview_with_no_lumis(self):
        (self.work / ".files").symlink_to(ROOT, target_is_directory=True)
        self.stub("fzf", "raise SystemExit(0)\n")
        # No optional renderer is discoverable at shell setup: file preview
        # routing should nevertheless be configured.
        shell = shutil.which("zsh")
        result = subprocess.run([shell, "-f", "-c",
                                 'source "$HOME/.files/zsh/fzf-options.zsh"; '
                                 'print -r -l -- ${(Q)${(z)FZF_CTRL_T_OPTS}}'],
                                env={**self.env, "PATH": str(self.tools)},
                                capture_output=True, text=True, check=True)
        command = next(arg.removeprefix("--preview=") for arg in result.stdout.splitlines()
                       if arg.startswith("--preview="))
        preview = command.replace("{}", shlex.quote(str(self.markdown)))
        rendered = subprocess.run(["sh", "-c", preview], env=self.env, capture_output=True)
        self.assertEqual(rendered.stdout, b"visual transport\n")

    def test_npm_cli_invokes_native_binary_without_wrapper(self):
        # Simulate a hoisted npm platform package. The launcher must never
        # start; a timeout can then kill the actual renderer, not its parent.
        scope = self.work / "node_modules/@takumi-rs"
        launcher = scope / "cli/bin/takumi.js"
        launcher.parent.mkdir(parents=True)
        launcher.write_text(f"#!{sys.executable}\nraise SystemExit('launcher invoked')\n")
        launcher.chmod(0o755)
        (self.tools / "takumi").symlink_to(launcher)
        arch = {"x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}[platform.machine()]
        native = scope / f"cli-{sys.platform}-{arch}/takumi"
        native.parent.mkdir()
        native.write_text(f"#!{sys.executable}\nimport sys\nsys.stdout.buffer.write({PNG!r})\n")
        native.chmod(0o755)
        result = self.run_preview("path", "--", self.markdown, DOTFILES_PREVIEW_WORKER="off")
        self.assertEqual(result.stdout, b"visual transport\n", result.stderr)
        self.assertTrue(Path(self.calls()[-1][-1]).read_bytes().startswith(PNG))
        pidfile = self.work / "renderer-pid"
        native.write_text(f"#!{sys.executable}\nimport os, time\nfrom pathlib import Path\n"
                          f"Path({str(pidfile)!r}).write_text(str(os.getpid()))\ntime.sleep(30)\n")
        self.markdown.write_text("# Slow document\n")
        result = self.run_preview("path", "--", self.markdown, DOTFILES_PREVIEW_WORKER="off")
        self.assertEqual(result.stdout, self.markdown.read_bytes())
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pidfile.read_text()), 0)
        native.unlink()
        self.markdown.write_text("# Uncached document\n")
        result = self.run_preview("path", "--", self.markdown, DOTFILES_PREVIEW_WORKER="off")
        self.assertEqual(result.stdout, self.markdown.read_bytes())
        self.assertEqual(len(self.calls()), 1)

    def test_takumi_failure_preserves_source(self):
        self.stub("takumi", "raise SystemExit(2)\n")
        result = self.run_preview("path", "--", self.markdown, DOTFILES_PREVIEW_WORKER="off")
        self.assertIn(b"Preview heading", result.stdout)
        self.assertFalse((self.work / "calls").exists())

    def test_persistent_worker_lifecycle(self):
        if os.environ.get("DOTFILES_PREVIEW_TEST_SOCKETPAIR") == "1":
            self.skipTest("named Unix sockets unavailable; socketpair tests cover the worker protocol")
        with patch.dict(os.environ, {**self.env, "DOTFILES_PREVIEW_WORKER": "auto"}):
            resources = preview_worker.worker_resources()
            self.assertIsNotNone(resources, "CI must install the native renderer and font")
            path = preview_worker.socket_path(resources)
            # A dead worker leaves a socket node; the next request recovers.
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
                stale.bind(str(path))
            for index in range(2):
                self.markdown.write_text(f"# Live worker {index}\n\n```sh\ngit status\n```\n")
                result = self.run_preview("path", "--", self.markdown, DOTFILES_PREVIEW_WORKER="auto")
                self.assertEqual(result.stdout, b"visual transport\n", result.stderr)
                inode = path.stat().st_ino
                if index == 0:
                    original = inode
                else:
                    self.assertEqual(inode, original, "worker restarted for the second uncached document")
            preview_worker.stop(resources)
            deadline = time.monotonic() + 2
            while path.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertFalse(path.exists(), "worker socket not removed on orderly stop")
            self.markdown.write_text("# New worker after stop\n")
            self.assertEqual(self.run_preview("path", "--", self.markdown,
                                             DOTFILES_PREVIEW_WORKER="auto").stdout,
                             b"visual transport\n")
            preview_worker.stop(resources)


class WorkerProtocol(unittest.TestCase):
    """Exercise the real connection handler over inherited Unix socketpairs.

    This also runs on hosts that restrict binding named Unix sockets; the
    separate lifecycle test covers production bind/connect, locking and restart.
    """

    def start(self, count, program):
        with patch.dict(os.environ, {"DOTFILES_PREVIEW_WORKER": "auto"}):
            resources = preview_worker.worker_resources()
        self.assertIsNotNone(resources, "install the native renderer and font")
        node, modules, font = resources
        pairs = [socket.socketpair() for _ in range(count)]
        clients, children = zip(*pairs)
        for client in clients:
            client.settimeout(10)
        script = f"""
import net from 'node:net';
import {{createWorker, createDocumentRenderer}} from {json.dumps((ROOT / 'scripts/preview-worker.mjs').as_uri())};
const [modules, font, ...fds] = process.argv.slice(1);
{program}
for (const fd of fds) server.emit('connection', new net.Socket({{fd: Number(fd), readable: true, writable: true}}));
console.log('ready');
"""
        process = subprocess.Popen([node, "--input-type=module", "-e", script, str(modules), str(font),
                                    *(str(child.fileno()) for child in children)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   pass_fds=tuple(child.fileno() for child in children))
        for child in children:
            child.close()

        def cleanup():
            for client in clients:
                client.close()
            process.terminate()
            process.communicate(timeout=5)
        self.addCleanup(cleanup)
        self.assertTrue(select.select([process.stdout], [], [], 10)[0], "worker did not start")
        self.assertEqual(process.stdout.readline(), b"ready\n")
        return clients, process

    def send(self, client, data, **options):
        request = {"kind": "html", "data": data, "width": 320, "height": 200, **options}
        client.sendall(json.dumps(request).encode() + b"\n")

    def receive(self, client):
        result = bytearray()
        while chunk := client.recv(65536):
            result.extend(chunk)
        return bytes(result)

    def test_native_worker_renders_and_rejects_resources(self):
        clients, _ = self.start(4, "const server = createWorker(await createDocumentRenderer(modules, font));")
        self.send(clients[0], "# Code\n\n```sh\ngit status\n```", kind="markdown",
                  template='<style>code{font-family:"Geist Mono"}</style><!-- DOTFILES_MARKDOWN -->')
        self.assertTrue(self.receive(clients[0]).startswith(PNG))
        self.send(clients[1], '<img src="file:///etc/passwd">')
        self.assertTrue(self.receive(clients[1]).startswith(b"ERR "))
        self.send(clients[2], '<img src="https://example.invalid/remote.png">')
        self.assertTrue(self.receive(clients[2]).startswith(b"ERR "))
        self.send(clients[3], '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
                  '<rect width="20" height="20" fill="#123456"/></svg>', kind="svg")
        self.assertTrue(self.receive(clients[3]).startswith(PNG))

    def test_native_worker_preserves_sans_and_monospace(self):
        clients, _ = self.start(3, "const server = createWorker(await createDocumentRenderer(modules, font));")
        images = []
        for client, family in zip(clients, ("sans-serif", "Geist", "Geist Mono")):
            self.send(client, f'<p style="color:white;font:18px {family}">Preview body text</p>')
            image = self.receive(client)
            self.assertTrue(image.startswith(PNG))
            images.append(image)
        self.assertEqual(images[0], images[1], "generic sans-serif must use Geist, not the registered mono face")
        self.assertNotEqual(images[0], images[2], "Geist Mono must remain a distinct code font")

    def test_disconnected_selection_cancels_and_advances_queue(self):
        clients, process = self.start(3, """
const server = createWorker(async ({data}, signal) => {
  if (data === 'slow') {
    console.log('started');
    await new Promise((resolve, reject) => {
      signal.addEventListener('abort', () => { console.log('canceled'); reject(new Error('aborted')); }, {once: true});
    });
  }
  return Buffer.from(data);
});
""")
        self.send(clients[0], "slow")
        self.assertTrue(select.select([process.stdout], [], [], 5)[0])
        self.assertEqual(process.stdout.readline(), b"started\n")
        self.send(clients[1], "next")
        clients[0].close()
        self.assertEqual(self.receive(clients[1]), b"next")
        self.assertTrue(select.select([process.stdout], [], [], 5)[0])
        self.assertEqual(process.stdout.readline(), b"canceled\n")
        self.send(clients[2], "after")
        self.assertEqual(self.receive(clients[2]), b"after")


if __name__ == "__main__":
    unittest.main()
