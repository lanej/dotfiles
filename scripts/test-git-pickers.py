#!/usr/bin/env python3
"""Exercise the Git shortcuts against a real worktree and controlled fzf/hub boundaries."""

import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

FZF = r'''import os, shlex, subprocess, sys
from pathlib import Path
args = sys.argv[1:]
rows = sys.stdin.read().splitlines()
if os.environ.get("CANDIDATES"): Path(os.environ["CANDIDATES"]).write_text("\n".join(rows))
if os.environ.get("CANCEL"): sys.exit(130)
row = next(row for row in rows if os.environ["MATCH"] in row.split("\t")[1])
fields = row.split("\t")
preview = args[args.index("--preview") + 1]
for i in range(len(fields), 0, -1):
    preview = preview.replace("{" + str(i) + "}", shlex.quote(fields[i-1]))
result = subprocess.run(["sh", "-c", preview], capture_output=True, check=True)
Path(os.environ["CAPTURE"]).write_bytes(result.stdout)
print(row)
'''

HUB = r'''import json, os, sys
from pathlib import Path
with open(os.environ["HUB_CALLS"], "a") as stream: print(json.dumps(sys.argv[1:]), file=stream)
if sys.argv[1] == "api": print(os.environ["PRS"])
'''


class GitPickers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.home = self.work / "home with spaces"
        self.home.mkdir()
        (self.home / ".files").symlink_to(ROOT, target_is_directory=True)
        self.bin = self.work / "bin"
        self.bin.mkdir()
        for name, content in (("fzf", FZF), ("hub", HUB)):
            script = self.bin / name
            script.write_text(f"#!{sys.executable}\n" + content)
            script.chmod(0o755)
        self.repo = self.work / "repo"
        self.repo.mkdir()
        self.capture = self.work / "preview"
        self.calls = self.work / "calls"
        self.env = {**os.environ, "HOME": str(self.home), "PATH": os.pathsep.join(
            (str(self.bin), str(ROOT / "bin"), os.environ["PATH"])), "GIT_CONFIG_NOSYSTEM": "1",
            "DOTFILES_THEME_DIR": str(ROOT / "design-system/generated"), "NO_COLOR": "1",
            "CAPTURE": str(self.capture), "HUB_CALLS": str(self.calls), "GIT_PAGER": "cat"}
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "git@example.test")
        self.git("config", "user.name", "Dev")
        (self.repo / "base.txt").write_text("base\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Initial commit")
        self.git("switch", "-qc", "topic")
        (self.repo / "report 2.md").write_text("Reconcile cases 24 and 56.\n\x1b[31mcolored\x1b[0m\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Resolve case 24 and case 56")
        self.git("switch", "-q", "main")

    def git(self, *args):
        return subprocess.check_output(["git", *args], env=self.env, cwd=self.repo, text=True)

    def pick(self, shell, shortcut, match, **extra):
        return subprocess.run([shell, "-fc", 'source "$HOME/.files/sh/alias"; '
                               'fzf_preview_window() { echo right; }; "$1"', "_", shortcut],
                              cwd=self.repo, env={**self.env, "MATCH": match, **extra},
                              text=True, capture_output=True)

    def test_switch_branch_and_show_commit(self):
        for shell in ("bash", "zsh"):
            with self.subTest(shell=shell):
                selected = self.pick(shell, "git_checkout_branch", "topic")
                self.assertEqual(selected.returncode, 0, selected.stderr)
                self.assertEqual(self.git("branch", "--show-current").strip(), "topic")
                preview = self.capture.read_text()
                self.assertTrue(preview.startswith("topic\n"))
                self.assertIn("Changes since main", preview)
                self.assertLess(preview.index("report 2.md"), preview.index("+Reconcile"))
                self.assertNotIn("\x1b", preview)
                selected = self.pick(shell, "git_search_log", "case 56")
                self.assertEqual(selected.returncode, 0, selected.stderr)
                self.assertEqual(selected.stdout, self.git("show", "HEAD", "--"))
                preview = self.capture.read_text()
                self.assertTrue(preview.startswith("Resolve case 24 and case 56\n"))
                self.assertLess(preview.index("report 2.md"), preview.index("+Reconcile"))
                self.assertNotIn("\x1b", preview)
                self.git("switch", "-q", "main")

    def test_short_previews_keep_file_changes_visible_and_literal(self):
        example = self.repo / "00.patch"
        example.write_text("-- old source line\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Before")
        example.write_text("++ new source line\n")
        self.git("mv", "base.txt", "renamed.txt")
        (self.repo / "binary.dat").write_bytes(b"\0binary fixture")
        (self.repo / "empty").touch()
        self.git("add", ".")
        self.git("commit", "-qm", "Files with different change types")
        key = self.git("rev-parse", "HEAD").strip()
        for mode in ("plain", "delta") if shutil.which("delta") else ("plain",):
            with self.subTest(renderer=mode):
                env = {**self.env, "NO_COLOR": "1" if mode == "plain" else "",
                       "XDG_CACHE_HOME": str(self.home / ".cache"), "FZF_PREVIEW_LINES": "7"}
                result = subprocess.run([ROOT / "bin/dotfiles-preview", "git", "commit", key],
                                        env=env, cwd=self.repo, text=True, capture_output=True, check=True)
                text = re.sub(r"\x1b\[[0-9;]*[mK]", "", result.stdout)
                rows = text.splitlines()
                self.assertIn("4 files  +1 −1  1 binary", rows)
                self.assertLess(rows.index("+++ new source line"), 7, text)
                self.assertIn("--- old source line", rows)
                for name in ("renamed.txt", "binary.dat", "empty"):
                    self.assertIn(name, text)
                self.assertNotIn("Unknown theme", result.stderr)
                if mode == "plain":
                    self.assertNotIn("\x1b", result.stdout)
                else:
                    self.assertNotIn("─", text)
                    self.assertNotIn("\n\n", text)

    def test_pr_number_is_independent_of_title_and_preview_uses_list_data(self):
        pr = {"number": 72, "draft": True, "title": "Fix 500 and 404 $(touch marker)",
              "user": None, "head": {"label": "dev:topic"},
              "base": {"ref": "main"}, "body": "Use the cached PR description."}
        first_page = [{**pr, "number": 71, "title": "Another PR", "user": {"login": "dev"}}]
        prs = json.dumps(first_page) + "\n" + json.dumps([pr])
        for shell in ("bash", "zsh"):
            with self.subTest(shell=shell):
                self.calls.unlink(missing_ok=True)
                selected = self.pick(shell, "prco", "404", PRS=prs)
                self.assertEqual(selected.returncode, 0, selected.stderr)
                calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
                self.assertEqual([call[0] for call in calls], ["api", "pr"])
                self.assertEqual(calls[-1], ["pr", "checkout", "72"])
                preview = self.capture.read_text()
                self.assertIn("dev:topic → main", preview)
                self.assertNotIn("@", preview)
                self.assertIn("Use the cached PR description.", preview)
                self.assertFalse((self.repo / "marker").exists())
                self.calls.unlink()
                cancelled = self.pick(shell, "prco", "", PRS=prs, CANCEL="1")
                self.assertEqual(cancelled.returncode, 130)
                self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_branch_compares_to_advertised_default_and_handles_a_deleted_upstream(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.git("switch", "-q", "topic")
        self.git("tag", "topic", "main")
        selected = self.pick("zsh", "git_checkout_branch", "topic")
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertIn("Changes since origin/main", self.capture.read_text())
        self.assertIn("+Reconcile cases", self.capture.read_text())
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        selected = self.pick("zsh", "git_checkout_branch", "topic")
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertIn("Changes since main", self.capture.read_text())
        self.assertIn("+Reconcile cases", self.capture.read_text())

    def test_cancelling_branch_or_commit_keeps_the_worktree_and_prints_nothing(self):
        for shell in ("bash", "zsh"):
            for shortcut in ("git_checkout_branch", "git_search_log"):
                with self.subTest(shell=shell, shortcut=shortcut):
                    cancelled = self.pick(shell, shortcut, "", CANCEL="1")
                    self.assertEqual(cancelled.returncode, 130)
                    self.assertEqual(cancelled.stdout, "")
                    self.assertEqual(self.git("branch", "--show-current").strip(), "main")

    def test_bpr_tracks_the_selected_remote_ref_and_ignores_merged_and_symbolic_refs(self):
        self.git("remote", "add", "origin", ".")
        self.git("update-ref", "refs/remotes/origin/done", "main")
        self.git("update-ref", "refs/remotes/origin/feature/scan", "topic")
        self.git("tag", "origin/feature/scan", "main")
        self.git("switch", "-qc", "release")
        self.git("commit", "--allow-empty", "-qm", "Scheduled release")
        self.git("update-ref", "refs/remotes/origin/release", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release")
        self.git("switch", "-q", "main")
        candidates = self.work / "candidates"
        env = {**self.env, "MATCH": "origin/feature/scan", "CANDIDATES": str(candidates)}
        command = ["git", "-c", f"include.path={ROOT / 'git/gitconfig'}", "bpr"]
        cancelled = subprocess.run(command, env={**env, "CANCEL": "1"}, cwd=self.repo,
                                   text=True, capture_output=True)
        self.assertEqual(cancelled.returncode, 130, cancelled.stderr)
        self.assertEqual(self.git("branch", "--show-current").strip(), "main")
        selected = subprocess.run(command, env=env, cwd=self.repo, text=True, capture_output=True)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertEqual(self.git("branch", "--show-current").strip(), "feature/scan")
        self.assertEqual(self.git("rev-parse", "--symbolic-full-name", "@{upstream}").strip(),
                         "refs/remotes/origin/feature/scan")
        refs = {line.split("\t")[0] for line in candidates.read_text().splitlines()}
        self.assertEqual(refs, {"refs/remotes/origin/release", "refs/remotes/origin/feature/scan"})
        self.assertTrue(self.capture.read_text().startswith("origin/feature/scan\n"))
        self.assertIn("Changes since origin/release", self.capture.read_text())
        self.assertIn("+Reconcile cases", self.capture.read_text())


if __name__ == "__main__":
    unittest.main()
