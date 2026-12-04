"""Test the installed launcher without Chromium or npm."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MermaidCLI(unittest.TestCase):
    def test_installed_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / "custom-config"
            bin_dir = home / ".local/bin"
            upstream = home / ".local/share/mermaid-cli/bin/mmdc"
            upstream.parent.mkdir(parents=True)
            upstream.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "print(json.dumps(sys.argv[1:]))\n"
            )
            upstream.chmod(0o755)
            env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config))
            env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
            for _ in range(2):
                subprocess.run(
                    [sys.executable, ROOT / "scripts/mermaid-cli.py", ROOT],
                    env=env, check=True,
                )
            theme = config / "mermaid/config.json"
            self.assertTrue(theme.is_symlink())
            color = json.loads(theme.read_text())["themeVariables"]["background"]

            def invoke(*args):
                return json.loads(subprocess.check_output(
                    [bin_dir / "mmdc", *args], env=env, text=True,
                ))

            self.assertEqual(invoke("-i", "a.mmd"), [
                "-c", str(theme), "-b", color, "-i", "a.mmd",
            ])
            self.assertEqual(invoke("-b", "transparent"), [
                "-c", str(theme), "-b", "transparent",
            ])
            self.assertEqual(invoke("--theme=default"), ["--theme=default"])
            self.assertEqual(invoke("--version"), ["--version"])
            self.assertEqual(invoke("-c", str(theme)), [
                "-b", color, "-c", str(theme),
            ])


if __name__ == "__main__":
    unittest.main()
