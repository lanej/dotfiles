"""Exercise the installed Git pager, patch filter and native Lumis in a real repository."""

import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import struct
import subprocess
import tempfile
import termios
import unittest

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "bin/dotfiles-diff"
ROLES = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
SGR = re.compile(rb"\033\[[0-9;]*m")


class GitDiff(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = Path(work.name)
        self.env = dict(os.environ, HOME=work.name, GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=str(ROOT / "git/gitconfig"),
                        DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"),
                        COLUMNS="80", PATH=f"{ROOT}/bin:{os.environ['PATH']}", TERM="xterm-256color")
        for key in ("NO_COLOR", "GIT_PAGER", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
            self.env.pop(key, None)
        # Git only starts the configured pager on a terminal. Capture its input
        # without making the test depend on the terminal height or less version.
        less = self.repo / "less"
        less.write_text("#!/bin/sh\ncat\n")
        less.chmod(0o755)
        self.env["PATH"] = work.name + ":" + self.env["PATH"]
        self.git("init", "-q")
        self.file = self.repo / "parcel.py"
        self.file.write_text('def state():\n    return "waiting"\n')
        self.git("add", "parcel.py")
        self.git("commit", "-qm", "Initial")
        self.file.write_text('def state():\n    return "ready"\n')

    def git(self, *args, **options):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env, **options)

    def terminal(self, *args):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        with os.fdopen(master, "rb", buffering=0) as stream:
            with os.fdopen(slave, "wb") as output:
                subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                               stdout=output, stderr=output, check=True, timeout=15)
            result = bytearray()
            while True:
                try:
                    chunk = stream.read(4096)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                result.extend(chunk)
            return bytes(result)

    def test_git_integration(self):
        self.assertNotIn(b"\033", self.git("diff"))
        for args in [("diff",), ("d",), ("show", "HEAD"), ("log", "-1", "-p")]:
            if args[0] == "show":
                self.git("commit", "-qam", "Ready")
            data = self.terminal(*args)
            plain = SGR.sub(b"", data)
            self.assertNotIn("⋮".encode(), plain)
            self.assertIn('  2 │-    return "waiting"'.encode(), plain)
            self.assertIn('  2 │+    return "ready"'.encode(), plain)
            self.assertEqual(plain.count(b"parcel.py"), 1)
            self.assertIn(b"parcel.py  L1", plain)
            self.assertNotIn(b"diff --git ", plain)
            self.assertNotIn(b"index ", plain)
            changed = [row.decode() for row in plain.splitlines() if b"return" in row]
            self.assertEqual([len(row) for row in changed], [80, 80])
            for color in (b"38;2;221;167;131", b"48;2;37;50;37", b"48;2;49;40;40",
                          b"48;2;44;58;41", b"48;2;59;45;45"):
                self.assertIn(color, data)

    def assert_role(self, row, token, role):
        # Check the foreground at the token, independent of diff backgrounds and weight.
        rgb = bytes.fromhex(ROLES[role][1:])
        foreground = b"38;2;%d;%d;%d" % tuple(rgb)
        self.assertRegex(row, rb"\033\[" + foreground + rb"m(?:\033\[(?:48;2;[0-9;]+|1|4)m)*" + re.escape(token))

    def test_source_diff(self):
        patch = (b"diff --git a/cache.py b/cache.py\n--- a/cache.py\n+++ b/cache.py\n"
                 b"@@ -1,4 +1,4 @@\n"
                 b" def refresh(cache):\n"
                 b"     # Synchronize cached entries\n"
                 b'-    cache.sync("local", retries=2)\n'
                 b'+    cache.sync("remote", retries=3)\n'
                 b"     return True\n")
        data = subprocess.check_output([VIEWER], env=self.env, input=patch)
        _, definition, comment, removed, added, result = data.splitlines()
        self.assert_role(definition, b"def", "syntax.keyword")
        self.assert_role(definition, b"refresh", "syntax.function")
        self.assert_role(comment, b"# Synchronize", "syntax.comment")
        for row, value, count in ((removed, b"local", b"2"), (added, b"remote", b"3")):
            self.assert_role(row, b"sync", "syntax.function")
            self.assert_role(row, value, "syntax.string")
            self.assert_role(row, count, "syntax.number")
        self.assert_role(result, b"return", "syntax.exit")
        self.assert_role(result, b"True", "syntax.boolean.true")

    def test_markdown_diff(self):
        patch = (b"diff --git a/guide.md b/guide.md\n--- a/guide.md\n+++ b/guide.md\n"
                 b"@@ -1,3 +1,3 @@\n"
                 b" Read [the guide](guide.md) before running `sync`.\n"
                 b"-Run `sync --old` to refresh the cache.\n"
                 b"+Run `sync --all` to refresh the cache.\n"
                 b" Check `status` for results.\n")
        data = subprocess.check_output([VIEWER], env=self.env, input=patch)
        _, before, removed, added, after = data.splitlines()
        self.assert_role(before, b"the guide", "markup.link")
        for row in (before, removed, added, after):
            self.assert_role(row, b"`", "markup.code")
            self.assertIn(b"\033[1m`", row)
        for row in (removed, added):
            self.assert_role(row, b"Run", "text")

    def test_gutter_per_hunk(self):
        patch = (b"@@ -5,2 +5,3 @@\n before\n+added\n after\n"
                 b"@@ -20,2 +21 @@\n shifted\n-removed\n"
                 b"@@ -172,2 +172,3 @@\n same\n context\n+tail\n")
        data = subprocess.check_output([VIEWER], env=self.env, input=patch)
        rows = [row.rstrip() for row in SGR.sub(b"", data).decode().splitlines()]
        self.assertEqual(rows, [
            "L5", "  5⋮  5 │ before", "   ⋮  6 │+added", "  6⋮  7 │ after",
            "L21", " 20⋮ 21 │ shifted", " 21⋮    │-removed",
            "L172", "172 │ same", "173 │ context", "174 │+tail",
        ])

    def test_compact_headers(self):
        patch = (b"diff --git a/a b.py b/a b.py\nindex 1234567..abcdef0 100644\n"
                 b"--- a/a b.py\n+++ b/a b.py\n@@ -2 +2 @@ def load():\n--- old\n+++ new\n"
                 b"@@ -20 +20 @@ def save():\n-a\n+b\n"
                 b"diff --git old new\nsimilarity index 100%\nrename from old\nrename to new\n"
                 b"diff --git task task\nold mode 100644\nnew mode 100755\n"
                 b"diff --git icon icon\nindex abcdef0..1234567 100644\nBinary files icon and icon differ\n")
        data = subprocess.check_output([VIEWER, "--preview"], input=patch, env=self.env)
        plain = SGR.sub(b"", data)
        self.assertEqual(plain, b"a b.py  L2  def load():\n--- old\n+++ new\n"
                         b"L20  def save():\n-a\n+b\nsimilarity index 100%\n"
                         b"rename from old\nrename to new\ntask\nold mode 100644\n"
                         b"new mode 100755\nicon\nBinary change\n")

    def test_staging(self):
        patch = self.git("diff", "--color=always")
        colored = subprocess.check_output([VIEWER, "--color-only"], input=patch, env=self.env)
        self.assertEqual(SGR.sub(b"", colored), self.git("diff", "--no-color"))
        self.assertIn(b"48;2;44;58;41", colored)
        self.git("-c", "color.ui=always", "add", "-p", input=b"y\n")
        self.assertEqual(self.git("diff"), b"")
        self.assertIn(b'+    return "ready"', self.git("diff", "--cached"))

    def test_fallback_and_ranges(self):
        patch = b"@@ -7,0 +8 @@\n+first\n@@ -2000 +2001,0 @@\n-last\n\\ No newline at end of file"
        broken = self.repo / "lumis"
        broken.write_text("#!/bin/sh\necho partial\nexit 1\n")
        broken.chmod(0o755)
        data = subprocess.check_output([VIEWER], env=self.env, input=patch)
        self.assertNotIn("⋮".encode(), SGR.sub(b"", data))
        self.assert_role(data, b"+first", "text")
        self.assert_role(data, b"-last", "text")
        self.assertIn("  8 │+first".encode(), SGR.sub(b"", data))
        self.assertIn("2000 │-last".encode(), SGR.sub(b"", data))
        filtered = subprocess.check_output([VIEWER, "--color-only"], env=self.env, input=patch)
        self.assertEqual(SGR.sub(b"", filtered), patch)
        self.env["NO_COLOR"] = "1"
        self.assertEqual(subprocess.check_output([VIEWER], env=self.env, input=patch), patch)


if __name__ == "__main__":
    unittest.main()
