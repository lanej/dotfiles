"""Exercise the installed Git pager, patch filter and native Lumis in a real repository."""

import errno
import os
from pathlib import Path
import pty
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "bin/dotfiles-diff"
SGR = re.compile(rb"\033\[[0-9;]*m")


class GitDiff(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = Path(work.name)
        self.env = dict(os.environ, HOME=work.name, GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=str(ROOT / "git/gitconfig"),
                        DOTFILES_THEME_DIR=str(ROOT / "design-system/generated"),
                        PATH=f"{ROOT}/bin:{os.environ['PATH']}", TERM="xterm-256color")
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
        with os.fdopen(master, "rb", buffering=0) as stream:
            with os.fdopen(slave, "wb") as output:
                subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                               stdout=output, check=True, timeout=15)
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
            self.assertIn('  2     │ -    return "waiting"'.encode(), plain)
            self.assertIn('      2 │ +    return "ready"'.encode(), plain)
            for color in (b"38;2;221;167;131", b"48;2;37;50;37", b"48;2;49;40;40",
                          b"48;2;44;58;41", b"48;2;59;45;45"):
                self.assertIn(color, data)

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
        self.assertIn("      8 │ +first".encode(), SGR.sub(b"", data))
        self.assertIn("2000      │ -last".encode(), SGR.sub(b"", data))
        filtered = subprocess.check_output([VIEWER, "--color-only"], env=self.env, input=patch)
        self.assertEqual(SGR.sub(b"", filtered), patch)
        self.env["NO_COLOR"] = "1"
        self.assertEqual(subprocess.check_output([VIEWER], env=self.env, input=patch), patch)


if __name__ == "__main__":
    unittest.main()
