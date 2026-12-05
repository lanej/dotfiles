"""Exercise the installed launcher against a renderer with observable arguments and I/O."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RENDERER = """#!/usr/bin/env python3
import json, os, sys
print(json.dumps([sys.argv[1:], sys.stdin.read()]))
sys.exit(int(os.environ.get("RENDERER_STATUS", "0")))
"""


class MermaidCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.wrapper = self.home / ".local/bin/mmdc"
        self.prefix_cli = self.home / ".local/share/mermaid-cli/bin/mmdc"
        self.legacy = self.home / ".local/lib/node_modules/@mermaid-js/mermaid-cli/src/cli.js"
        self.config_home = self.home / "custom-config"
        self.theme = self.config_home / "mermaid/config.json"
        self.env = dict(
            os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.config_home),
            PATH=os.pathsep.join([str(self.wrapper.parent), os.environ["PATH"]]),
        )

    def renderer(self, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(RENDERER)
        dest.chmod(0o755)

    def install(self, check=True):
        return subprocess.run([sys.executable, ROOT / "scripts/mermaid-cli.py", ROOT],
                              env=self.env, check=check, capture_output=True, text=True)

    def invoke(self, *args, stdin=""):
        return subprocess.run([self.wrapper, *args], input=stdin, env=self.env, timeout=5,
                              text=True, capture_output=True)

    def test_cli_defaults_and_overrides(self):
        self.renderer(self.prefix_cli)
        self.install()
        self.install()
        self.assertEqual(self.theme.resolve(), ROOT / "design-system/generated/sage-midnight.mermaid.json")
        color = json.loads(self.theme.read_text())["themeVariables"]["background"]
        defaults = ["-c", str(self.theme), "-b", color]
        config_only = defaults[:2]
        cases = [
            (["-i", "-", "-o", "-"], defaults),
            (["--svgId", "-t", "-a", "--version"], defaults),
            (["--", "--help"], defaults),
            (["-b", "transparent"], config_only),
            (["-qbtransparent"], config_only),
            (["--backgroundColor=red"], config_only),
            (["-qtdefault"], []),
            (["--theme=default"], []),
            (["-c", "/dev/stdin"], []),
            (["--configFile=custom.json"], []),
            (["-V"], []),
            (["--help"], []),
        ]
        self.env["RENDERER_STATUS"] = "23"
        for args, prefix in cases:
            with self.subTest(args=args):
                result = self.invoke(*args, stdin='{"theme":"default"}')
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual(json.loads(result.stdout), [prefix + args, '{"theme":"default"}'])

    def test_migrate_legacy_npm_and_keep_user_config(self):
        self.renderer(self.legacy)
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.symlink_to(os.path.relpath(self.legacy, self.wrapper.parent))
        self.theme.parent.mkdir(parents=True)
        original = '{"themeVariables":{"background":"#112233"}}\n'
        self.theme.write_text(original)
        self.install()
        self.install()
        self.assertFalse(self.wrapper.is_symlink())
        self.assertEqual(self.prefix_cli.resolve(), self.legacy)
        self.assertTrue(self.legacy.is_file())
        self.assertEqual(self.theme.read_text(), original)
        self.assertEqual(json.loads(self.invoke().stdout), [["-c", str(self.theme), "-b", "#112233"], ""])

    def test_migrate_with_newer_managed_renderer(self):
        self.renderer(self.prefix_cli)
        self.legacy.parent.mkdir(parents=True)
        self.legacy.write_text("#!/bin/sh\nexit 81\n")
        self.legacy.chmod(0o755)
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.symlink_to(self.legacy)
        self.install()
        self.assertFalse(self.prefix_cli.is_symlink())
        self.assertEqual(self.invoke("--version").returncode, 0)

    def test_unmanaged_launcher_survives_setup(self):
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text("user script")
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                if symlink:
                    self.wrapper.unlink()
                    self.wrapper.symlink_to("user-launcher")
                result = self.install(check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unmanaged launcher", result.stderr)
                self.assertFalse(self.theme.is_symlink())
                if symlink:
                    self.assertEqual(self.wrapper.readlink(), Path("user-launcher"))
                else:
                    self.assertEqual(self.wrapper.read_text(), "user script")

    def test_path_renderer_with_orphaned_npm_package_and_xdg_override(self):
        external = self.home / "external/bin/mmdc"
        self.renderer(external)
        self.legacy.parent.mkdir(parents=True)
        self.legacy.write_text("#!/bin/sh\nexit 82\n")
        self.legacy.chmod(0o755)
        self.env["PATH"] = os.pathsep.join([str(self.wrapper.parent), str(external.parent), os.environ["PATH"]])
        self.theme.parent.mkdir(parents=True)
        self.theme.symlink_to("user-theme.json")
        self.install()
        self.assertEqual(self.theme.readlink(), Path("user-theme.json"))
        self.assertEqual(json.loads(self.invoke("-i", "-").stdout), [["-c", str(self.theme), "-i", "-"], ""])
        self.env["XDG_CONFIG_HOME"] = str(self.home / "service-config")
        self.assertEqual(json.loads(self.invoke("-i", "-").stdout), [["-i", "-"], ""])


if __name__ == "__main__":
    unittest.main()
