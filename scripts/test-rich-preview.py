#!/usr/bin/env python3
"""Verify preview routing and actual static document renders; simulate Kitty transport."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "bin/dotfiles-preview"
PNG = b"\x89PNG\r\n\x1a\n"


class RichPreview(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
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
        self.markdown.write_text("# Preview heading\n\nA **bold** paragraph.\n\n<em>Raw HTML</em>\n")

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

    def test_takumi_failure_preserves_source(self):
        self.stub("takumi", "raise SystemExit(2)\n")
        result = self.run_preview("path", "--", self.markdown)
        self.assertIn(b"Preview heading", result.stdout)
        self.assertFalse((self.work / "calls").exists())


if __name__ == "__main__":
    unittest.main()
