import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class HeadlandSyncTests(unittest.TestCase):
    def test_remote_clone_rejects_retagged_tree_before_writing(self):
        script = Path(__file__).with_name("sync_sage_midnight.py")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*arguments):
                subprocess.run(["git", "-C", root, *arguments], check=True, capture_output=True)

            git("init")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "--allow-empty", "-m", "Wrong release tree")
            git("tag", "v0.3.0")
            copy = root / "consumer/scripts/sync_sage_midnight.py"
            copy.parent.mkdir(parents=True)
            copy.write_bytes(script.read_bytes())
            # Only the future GitHub URL has an offline route.
            env = os.environ | {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"url.{root.as_uri()}.insteadOf",
                "GIT_CONFIG_VALUE_0": "https://github.com/lanej/headland.git",
                "GIT_ALLOW_PROTOCOL": "file",
            }
            result = subprocess.run([sys.executable, copy], env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unexpected Headland tree", result.stderr)
            self.assertEqual(list(copy.parents[1].iterdir()), [copy.parent])


if __name__ == "__main__":
    unittest.main()
