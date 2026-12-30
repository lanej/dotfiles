#!/usr/bin/env python3
"""Exercise the public command with real local Git remotes and bounded adapters."""

import json
import errno
import fcntl
import hashlib
import importlib
import io

import os
import pty
import re
import select
import shutil
import shlex
import struct
from pathlib import Path
import subprocess
import sys
import tempfile
import termios
import time
import tomllib
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
COMMAND = ROOT / "bin/project-update"
ADAPTER = ROOT / "scripts/project-lifecycle.py"


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="project-update-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.env = {**os.environ, "HOME": str(self.base), "XDG_CACHE_HOME": str(self.base / "cache"),
                    "XDG_CONFIG_HOME": str(self.base / ".config"),
                    "XDG_STATE_HOME": str(self.base / ".local/state"),
                    "ZELLIJ_SOCKET_DIR": str(self.base / "zellij-sockets"),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.test",
                    "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.test"}
        self.env.pop("DOTFILES_CONFIG", None)
        tools = self.base / "fixture-bin"
        tools.mkdir()
        go = tools / "go"
        go.write_text(f"#!{sys.executable}\n"
                      "import os, sys\n"
                      "if sys.argv[1:] != ['env', 'CGO_ENABLED']: sys.exit('unexpected Go invocation')\n"
                      "print(os.environ.get('CGO_ENABLED', '1'))\n")
        go.chmod(0o755)
        self.env["PATH"] = str(tools) + os.pathsep + self.env["PATH"]
        self.origin, self.source, self.checkout = [self.base / name for name in ("remote.git", "source", "checkout with spaces")]
        self.git(self.base, "init", "--bare", str(self.origin))
        self.git(self.base, "init", "--initial-branch=trunk", str(self.source))
        self.commit("first")
        self.git(self.source, "remote", "add", "origin", str(self.origin))
        self.git(self.source, "push", "-u", "origin", "trunk")
        self.git(self.origin, "symbolic-ref", "HEAD", "refs/heads/trunk")
        self.git(self.base, "clone", str(self.origin), str(self.checkout))
        self.log = self.base / "actions.jsonl"
        hook = self.base / "hook.py"
        hook.write_text("import hashlib, json, os, pathlib, sys, time\n"
                        f"log = pathlib.Path({str(self.log)!r})\n"
                        "with log.open('a') as out: out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                        "if sys.argv[-1] == 'status': print('{\"running_revision\": null}')\n"
                        "if pathlib.Path('fail-build').exists() and sys.argv[-1] == 'build': sys.exit(9)\n"
                        "action=sys.argv[-1]\n"
                        "if action=='build' and pathlib.Path('pause-build').exists():\n"
                        " pathlib.Path('build-started').touch()\n"
                        " while not pathlib.Path('continue-build').exists(): time.sleep(0.02)\n"
                        "expected=hashlib.sha256(pathlib.Path('content').read_bytes()).hexdigest()\n"
                        "runtime=pathlib.Path('runtime')\n"
                        "if action=='restart': runtime.write_text(expected)\n"
                        "if action in ('inventory','checkpoint','restart','restore','verify'):\n"
                        " target={'target':'local','expected_identity':expected,'running_identity':runtime.read_text() if runtime.exists() else None,'ready':runtime.exists(),'process':None,'sessions':[]}\n"
                        " if action=='checkpoint': target['checkpoint']={'state':'refused' if pathlib.Path('pending').exists() else 'confirmed','run_id':os.environ['PROJECT_UPDATE_RUN_ID']}\n"
                        " if pathlib.Path('process-change').exists():\n"
                        "  target['process']={'pid':100 if action=='inventory' else 200,'start_identity':'start','native_id':'native','owner_verified':True}\n"
                        " if pathlib.Path('final-process-swap').exists():\n"
                        "  pid=200 if action=='verify' else 100\n"
                        "  target['process']={'pid':pid,'start_identity':str(pid),'native_id':str(pid),'owner_verified':True}\n"
                        " if pathlib.Path('pause-mismatch').exists(): target['scheduler_paused']=action not in ('restore','verify')\n"
                        " if action=='verify' and pathlib.Path('drift').exists(): target.update(expected_identity='different',running_identity='different')\n"
                        " if action=='restore' and pathlib.Path('restore-failure').exists(): target['reason']='conversation-restoration-failed'\n"
                        " print(json.dumps({'schema_version':1,'targets':[target]}))\n"
                        " if action=='restore' and pathlib.Path('restore-failure').exists(): sys.exit(3)\n"
                        " if action=='checkpoint' and pathlib.Path('pending').exists(): sys.exit(3)\n")
        self.config = self.base / "projects.toml"
        self.config.write_text(f'[projects.fixture]\npath = {json.dumps(str(self.checkout))}\ncommand = {json.dumps([sys.executable, str(hook)])}\n')

    def git(self, path, *args):
        return subprocess.run(["git", "-C", str(path), *args], env=self.env,
                              text=True, capture_output=True, check=True).stdout.strip()

    def commit(self, value):
        (self.source / "content").write_text(value)
        self.git(self.source, "add", "content")
        self.git(self.source, "commit", "-m", value)

    def invoke(self, *args, code=0):
        configuration = [] if args[0] in ("wait", "prune") else ["--config", str(self.config)]
        result = subprocess.run([sys.executable, str(COMMAND), *args, *configuration],
                                text=True, capture_output=True, env=self.env)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_prune_without_state_does_not_load_registry_or_create_directories(self):
        self.env["DOTFILES_CONFIG"] = str(self.base / "missing.toml")
        preview = self.invoke("prune", "--dry-run")
        self.assertEqual(preview, {"dry_run": True, "entries": []})
        self.assertFalse(Path(self.env["XDG_STATE_HOME"]).exists())
        self.assertFalse(Path(self.env["XDG_CACHE_HOME"]).exists())
        self.assertFalse(self.log.exists())
        for options in (("--all",), ("fixture",), ("--fetch",), ("--jobs", "1"),
                        ("--config", str(self.config)), ("--restart-zellij",)):
            result = subprocess.run([sys.executable, str(COMMAND), "prune", *options],
                                    env=self.env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)

    def test_prune_dry_run_matches_retirement_without_invoking_adapters(self):
        first = self.invoke("restart", "fixture")[0]
        expired = self.invoke("restart", "fixture")[0]
        cached = self.invoke("restart", "fixture")[0]
        (self.checkout / "runtime").unlink()
        (self.checkout / "restore-failure").touch()
        pending = self.invoke("restart", "fixture", code=3)[0]
        state = Path(pending["recovery_path"]).parent
        history = Path(first["recovery_path"]).parent
        recent = state / first["run_id"]
        old_record = state / expired["run_id"]
        shutil.move(first["recovery_path"], recent)
        shutil.move(expired["recovery_path"], old_record)
        # Legacy records may not have all of the modern lock files.
        (recent / "coordinator.lock").unlink()
        (recent / "reconciliation.lock").unlink()
        old = time.time() - 8 * 24 * 60 * 60
        os.utime(old_record / "result.json", (old, old))
        cached_path = Path(cached["recovery_path"])
        os.utime(cached_path, (old, old))
        for index in range(10):
            path = history / f"11111111-2222-4333-8444-{index:012x}"
            path.mkdir(mode=0o700)
            # One future archive displaces the oldest of these entries.
            stamp = time.time() - 100 - index
            os.utime(path, (stamp, stamp))
        receipt = state / "selected-octo-manager.json"
        receipt.write_text("selected")
        receipt.chmod(0o600)
        active = state / "22222222-2222-4333-8444-555555555555"
        active.mkdir(mode=0o700)
        tombstone = state / ".retired-33333333-2222-4333-8444-555555555555"
        tombstone.mkdir(mode=0o700)
        staging = history / ".archive-interrupted"
        staging.mkdir(mode=0o700)
        external = self.base / "untouched"
        external.mkdir()
        symlink = state / "44444444-2222-4333-8444-555555555555"
        symlink.symlink_to(external, target_is_directory=True)
        log = self.log.read_bytes()
        self.env["DOTFILES_CONFIG"] = str(self.base / "missing.toml")

        def snapshot():
            return {str(path): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
                    for root in (state, history) for path in root.rglob("*") if not path.is_symlink()}

        with (active / "coordinator.lock").open("w") as lock:
            (active / "coordinator.lock").chmod(0o600)
            fcntl.flock(lock, fcntl.LOCK_EX)
            before = snapshot()
            preview = self.invoke("prune", "--dry-run")
            self.assertTrue(preview["dry_run"])
            self.assertEqual(before, snapshot())
            human = subprocess.run([sys.executable, str(COMMAND), "prune", "--dry-run", "--format", "human"],
                                   env=self.env, text=True, capture_output=True, check=True)
            self.assertIn("would archive", human.stdout)
            self.assertIn("active-coordinator-or-reconciliation", human.stdout)
            self.assertEqual(before, snapshot())
            plan = {row["path"]: row for row in preview["entries"]}
            self.assertEqual(plan[str(recent)]["action"], "archive")
            self.assertEqual(plan[str(old_record)]["action"], "remove")
            self.assertEqual(plan[str(cached_path)]["reason"], "diagnostics-expired")
            self.assertEqual(plan[str(Path(pending["recovery_path"]))]["action"], "keep")
            self.assertEqual(plan[str(active)]["reason"], "active-coordinator-or-reconciliation")
            self.assertEqual(plan[str(tombstone)]["reason"], "interrupted-retirement")
            self.assertEqual(plan[str(staging)]["reason"], "interrupted-archive")
            self.assertEqual(sum(row["reason"] == "history-limit" for row in preview["entries"]), 1)
            actual = self.invoke("prune")
            self.assertFalse(actual["dry_run"])
            self.assertEqual(actual["entries"], preview["entries"])
            self.assertTrue(active.exists())
        self.assertEqual(self.log.read_bytes(), log)
        self.assertFalse(recent.exists())
        self.assertFalse(old_record.exists())
        self.assertTrue(Path(pending["recovery_path"]).exists())
        self.assertTrue(symlink.is_symlink())
        self.assertTrue(external.exists())
        self.assertEqual(receipt.read_text(), "selected")
        self.assertEqual(len(list(history.iterdir())), 10)
        self.assertEqual(self.invoke("wait", first["run_id"])[0]["recovery_path"], str(history / first["run_id"]))

    def test_prune_reports_invalid_record_and_preserves_it(self):
        state = Path(self.env["XDG_STATE_HOME"]) / "dotfiles/project-update"
        state.mkdir(parents=True, mode=0o700)
        invalid = state / "55555555-2222-4333-8444-555555555555"
        invalid.mkdir(mode=0o700)
        intent = invalid / "intent.json"
        intent.write_text("{")
        intent.chmod(0o600)
        for options in (("--dry-run",), ()):
            report = self.invoke("prune", *options, code=1)
            self.assertEqual(report["entries"][0]["action"], "error")
            self.assertEqual(report["entries"][0]["path"], str(invalid))
            self.assertEqual(intent.read_text(), "{")
        self.assertFalse(self.log.exists())

    def test_settled_runs_retire_and_history_is_bounded(self):
        state = self.base / ".local/state/dotfiles/project-update"
        history = self.base / "cache/dotfiles/project-update/history"
        first = self.invoke("update", "fixture")[0]
        self.assertEqual(Path(first["recovery_path"]).parent, history)
        self.assertEqual(self.invoke("wait", first["run_id"]), [first])
        # Emulate old settled state left by the previous updater.
        legacy = state / first["run_id"]
        shutil.move(first["recovery_path"], legacy)
        receipt = state / "selected-octo-manager.json"
        receipt.write_text("selected")
        receipt.chmod(0o600)
        for _ in range(11):
            latest = self.invoke("restart", "fixture")[0]
        self.assertEqual(latest["activation"], "already-current")
        self.assertEqual(list(state.glob("????????-????-????-????-????????????")), [])
        self.assertEqual(len(list(history.iterdir())), 10)
        self.assertEqual(receipt.read_text(), "selected")
        self.assertEqual(self.invoke("wait", latest["run_id"]), [latest])
        expired = Path(latest["recovery_path"])
        old = time.time() - 8 * 24 * 60 * 60
        os.utime(expired, (old, old))
        missing = subprocess.run([sys.executable, str(COMMAND), "wait", latest["run_id"]],
                                 env=self.env, text=True, capture_output=True)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("expired", missing.stderr)
        (self.checkout / "fail-build").touch()
        failed = self.invoke("update", "fixture", code=1)[0]
        self.assertEqual(Path(failed["recovery_path"]).parent, history)
        self.assertEqual(self.invoke("wait", failed["run_id"], code=1), [failed])
        self.assertFalse(expired.exists())

    def test_interrupted_preflight_retires_but_corrupt_journal_is_preserved(self):
        state = self.base / ".local/state/dotfiles/project-update"
        self.invoke("restart", "fixture")
        preflight = self.invoke("restart", "fixture")[0]
        pending = state / preflight["run_id"]
        shutil.move(preflight["recovery_path"], pending)
        (pending / "result.json").unlink()
        # This is a no-op run with only read-only native calls.
        self.invoke("restart", "fixture")
        self.assertFalse(pending.exists())
        recovered = self.invoke("wait", preflight["run_id"], code=3)[0]
        self.assertEqual(recovered["reason"], "coordinator-exited-before-verification")

        corrupt = self.invoke("restart", "fixture")[0]
        pending = state / corrupt["run_id"]
        shutil.move(corrupt["recovery_path"], pending)
        entry = next((pending / "evidence").iterdir())
        entry.write_text("{")
        self.invoke("restart", "fixture", code=1)
        self.assertTrue(pending.is_dir())
        self.assertEqual(entry.read_text(), "{")

    def test_live_checkpoint_prevents_retirement_and_reconciliation(self):
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace("'process':None", "'process':{'pid':123,"
                        "'native_id':'owner','start_identity':'start','owner_verified':True}").replace(
            " print(json.dumps({'schema_version':1,'targets':[target]}))",
            " if action!='checkpoint' and pathlib.Path('runtime').exists() and pathlib.Path('fenced').exists():\n"
            "  target['checkpoint']={'state':'confirmed','run_id':'legacy'}\n"
            " print(json.dumps({'schema_version':1,'targets':[target]}))"))
        # Reproduce an old updater reporting a settled, live but fenced target.
        old = self.invoke("restart", "fixture")[0]
        state = self.base / ".local/state/dotfiles/project-update"
        legacy = state / old["run_id"]
        shutil.move(old["recovery_path"], legacy)
        result_path = legacy / "result.json"
        result = json.loads(result_path.read_text())
        result["results"][0]["targets"][0]["checkpoint"] = {"state": "confirmed", "run_id": old["run_id"]}
        result_path.write_text(json.dumps(result))
        (self.checkout / "fenced").touch()
        blocked = self.invoke("restart", "fixture", code=3)[0]
        self.assertIn("native-checkpoint-not-released", blocked["reason"])
        self.assertTrue(legacy.exists())
        self.assertEqual([json.loads(x)[0] for x in self.log.read_text().splitlines()].count("restart"), 1)
        (self.checkout / "fenced").unlink()
        self.invoke("restart", "fixture")
        self.assertFalse(legacy.exists())

    def test_checkpoint_refusal_must_match_operation_and_target(self):
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace(
            "'run_id':os.environ['PROJECT_UPDATE_RUN_ID']",
            "'run_id':'different-operation'"))
        (self.checkout / "pending").touch()
        first = self.invoke("restart", "fixture", code=3)[0]
        pending = Path(first["recovery_path"])
        self.assertTrue(pending.is_dir())
        second = self.invoke("restart", "fixture", code=3)[0]
        self.assertIn("previous-update-not-restored", second["reason"])
        self.assertTrue(pending.is_dir())

    def test_expired_settled_legacy_record_does_not_create_cache_copy(self):
        first = self.invoke("restart", "fixture")[0]
        state = self.base / ".local/state/dotfiles/project-update"
        legacy = state / first["run_id"]
        shutil.move(first["recovery_path"], legacy)
        old = time.time() - 8 * 24 * 60 * 60
        os.utime(legacy / "result.json", (old, old))
        # An unavailable cache must not pin diagnostics already outside retention.
        history = Path(first["recovery_path"]).parent
        history.rmdir()
        history.write_text("cache unavailable")
        self.invoke("restart", "fixture")
        self.assertFalse(legacy.exists())
        self.assertFalse(Path(first["recovery_path"]).exists())

    def test_native_reconciliation_does_not_hold_catalog_lock(self):
        (self.checkout / "restore-failure").touch()
        other = self.base / "other"
        shutil.copytree(self.checkout, other)
        (other / "restore-failure").unlink()
        with self.config.open("a") as output:
            output.write(f'\n[projects.other]\npath={json.dumps(str(other))}\n'
                         f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n')
        first = self.invoke("restart", "fixture", code=3)[0]
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace(
            "expected=hashlib.sha256",
            "if action=='inventory' and os.environ.get('PROJECT_UPDATE_TARGET') and pathlib.Path('pause-reconcile').exists():\n"
            " pathlib.Path('reconcile-started').touch()\n"
            " while not pathlib.Path('reconcile-continue').exists(): time.sleep(0.02)\n"
            "expected=hashlib.sha256"))
        (self.checkout / "pause-reconcile").touch()
        process = subprocess.Popen([sys.executable, str(COMMAND), "restart", "fixture",
                                    "--config", str(self.config)], env=self.env, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 8
            while not (self.checkout / "reconcile-started").exists():
                if time.monotonic() > deadline:
                    self.fail("native reconciliation never began")
                time.sleep(0.02)
            prior = subprocess.run([sys.executable, str(COMMAND), "wait", first["run_id"]],
                                   env=self.env, capture_output=True, text=True, timeout=5)
            self.assertEqual(prior.returncode, 3, prior.stderr)
            independent = subprocess.run([sys.executable, str(COMMAND), "restart", "other",
                                          "--config", str(self.config)], env=self.env,
                                         capture_output=True, text=True, timeout=5)
            self.assertEqual(independent.returncode, 0, independent.stderr)
        finally:
            (self.checkout / "reconcile-continue").touch()
            _, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, stderr)
        self.assertFalse(Path(first["recovery_path"]).exists())

    def test_verified_live_process_does_not_pin_operation(self):
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace("'process':None", "'process':{'pid':123,"
                        "'native_id':'owner','start_identity':'start','owner_verified':True}"))
        row = self.invoke("restart", "fixture")[0]
        self.assertEqual(row["phase"], "verified")
        self.assertEqual(row["targets"][0]["process"]["pid"], 123)
        self.assertEqual(Path(row["recovery_path"]).parent, self.base / "cache/dotfiles/project-update/history")
        self.assertFalse((self.base / ".local/state/dotfiles/project-update" / row["run_id"]).exists())

    def test_retention_preserves_unknown_and_active_operations(self):
        state = self.base / ".local/state/dotfiles/project-update"
        (self.checkout / "restore-failure").touch()
        first = self.invoke("restart", "fixture", code=3)[0]
        operation = Path(first["recovery_path"])
        self.assertEqual(operation.parent, state)
        old = time.time() - 365 * 24 * 60 * 60
        os.utime(operation, (old, old))
        active = state / "11111111-2222-4333-8444-555555555555"
        active.mkdir(mode=0o700)
        for filename, value in (
                ("intent.json", {"names": ["fixture"], "projects": {"fixture": {"path": str(self.checkout)}}}),
                ("result.json", {"exit_code": 0, "results": [{"project": "fixture", "outcome": "ok"}]})):
            path = active / filename
            path.write_text(json.dumps(value))
            path.chmod(0o600)
        lock = active / "coordinator.lock"
        with lock.open("w") as stream:
            lock.chmod(0o600)
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            # A different project does not reconcile the outstanding effect.
            other = self.base / "other"
            shutil.copytree(self.checkout, other)
            (other / "restore-failure").unlink()
            with self.config.open("a") as output:
                output.write(f'\n[projects.other]\npath={json.dumps(str(other))}\n'
                             f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n')
            self.invoke("restart", "other")
            self.assertTrue(active.is_dir())
        self.assertTrue(operation.is_dir())
        self.assertEqual(self.invoke("wait", first["run_id"], code=3), [first])

    def test_update_default_branch_and_sequence(self):
        self.commit("newest")
        self.git(self.source, "push")
        rows = self.invoke("update", "--all")
        self.assertEqual(rows[0]["completed"], ["pull", "build", "inventory", "checkpoint", "restart", "restore", "verify"])
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.git(self.source, "rev-parse", "HEAD"))
        self.assertEqual([json.loads(line) for line in self.log.read_text().splitlines()],
                         [[action] for action in ("build", "inventory", "checkpoint", "restart", "restore", "verify")])

    def test_terminal_update_shows_live_progress_then_human_summary(self):
        (self.checkout / "pause-build").touch()
        terminal, streams = pty.openpty()
        try:
            fcntl.ioctl(streams, termios.TIOCSWINSZ, struct.pack("HHHH", 12, 62, 0, 0))
            command = [sys.executable, str(COMMAND), "update", "fixture", "--config", str(self.config)]
            env = {**self.env, "TERM": "xterm-256color", "PYTHONIOENCODING": "utf-8"}
            env.pop("NO_COLOR", None)
            with subprocess.Popen(command, stdout=streams, stderr=streams, env=env) as process:
                output = bytearray()
                deadline = time.monotonic() + 12
                try:
                    while time.monotonic() < deadline:
                        if not select.select([terminal], [], [], 0.2)[0]:
                            if process.poll() is not None:
                                break
                            continue
                        try:
                            chunk = os.read(terminal, 4096)
                        except OSError as error:
                            if error.errno != errno.EIO:
                                raise
                            break
                        if not chunk:
                            break
                        output.extend(chunk)
                        if b"Building" in output:
                            (self.checkout / "continue-build").touch()
                        if process.poll() is not None and b"1 completed" in output:
                            break
                finally:
                    (self.checkout / "continue-build").touch()
                    if process.poll() is None and time.monotonic() >= deadline:
                        process.terminate()
                transcript = output.decode(errors="replace")
                self.assertEqual(process.wait(timeout=5), 0, transcript)
                self.assertIn("\x1b[36m▸\x1b[0m", transcript)
                plain = re.sub(r"\x1b\[[0-9;]*m", "", transcript)
                self.assertIn("▸ fixture", plain)
                self.assertIn("Overall", plain)
                self.assertIn("1/4 milestones", plain)
                self.assertIn("Building", plain)
                self.assertIn("1 completed", transcript)
                self.assertLess(transcript.index("\x1b[?1049l"), transcript.index("1 completed"))
        finally:
            os.close(streams)
            os.close(terminal)

    def test_parallel_builds_serialize_shared_checkouts_and_prerequisites(self):
        linked = self.base / "linked"
        self.git(self.checkout, "worktree", "add", "--detach", str(linked))
        second, dependent = self.base / "second", self.base / "dependent"
        for path in (second, dependent):
            self.git(self.base, "clone", str(self.origin), str(path))
        gate = self.base / "release-first"
        adapter = self.base / "build-order.py"
        adapter.write_text(
            "from pathlib import Path\nimport os, sys, time\n"
            f"state = Path({str(self.base)!r})\n"
            "name, action = sys.argv[1:]\n"
            "assert action == 'build'\n"
            "(state / (name + '.started')).touch()\n"
            "if name == 'first':\n"
            "    while not (state / 'release-first').exists(): time.sleep(0.02)\n"
            "    (state / 'first.completed').touch()\n"
            "if name != 'second' and name != 'first':\n"
            "    assert (state / 'first.completed').exists()\n"
            "if name == 'second' and os.environ.get('FAIL_SECOND'):\n"
            "    print('second project needs its runtime', file=sys.stderr); sys.exit(5)\n")
        projects = (("first", self.checkout), ("linked", linked), ("second", second), ("dependent", dependent))
        self.config.write_text("\n".join(
            f"[projects.{name}]\npath = {json.dumps(str(path))}\nparallel_build = true\n"
            f"command = {json.dumps([sys.executable, str(adapter), name])}\n"
            + ('depends_on = ["first"]\n' if name == "dependent" else "") for name, path in projects))
        command = [sys.executable, str(COMMAND), "build", "--config", str(self.config)]
        with subprocess.Popen([*command, "--all", "--jobs", "2"], env=self.env,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                deadline = time.monotonic() + 8
                while not all((self.base / f"{name}.started").exists() for name in ("first", "second")):
                    self.assertIsNone(process.poll(), "Independent builds did not reach the barrier")
                    self.assertLess(time.monotonic(), deadline, "Independent builds did not overlap")
                    time.sleep(0.02)
                self.assertFalse((self.base / "linked.started").exists())
                self.assertFalse((self.base / "dependent.started").exists())
                conflicting = subprocess.run([*command, "linked", "--jobs", "1"], env=self.env,
                                             capture_output=True, text=True, timeout=5)
                self.assertNotEqual(conflicting.returncode, 0)
                self.assertFalse((self.base / "linked.started").exists())
            finally:
                gate.touch()
            output, errors = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, errors)
            self.assertEqual([row["project"] for row in json.loads(output)], [name for name, _ in projects])
        # One available CPU must not turn caller order into dependency order.
        (self.base / "first.completed").unlink()
        self.invoke("build", "dependent", "first", "--jobs", "1")
        failed = subprocess.run([*command, "first", "second", "--jobs", "2"],
                                env={**self.env, "FAIL_SECOND": "1"}, capture_output=True, text=True, timeout=8)
        self.assertEqual(failed.returncode, 1, failed.stderr)
        first, second = json.loads(failed.stdout)
        self.assertEqual(first["outcome"], "ok")
        self.assertIn("see grouped stderr", second["error"])
        self.assertIn("second: build output\nsecond project needs its runtime", failed.stderr)
        self.assertNotIn("second project needs its runtime", failed.stdout)

    def test_human_update_points_to_captured_git_error(self):
        second = self.base / "second"
        self.git(self.base, "clone", str(self.origin), str(second))
        missing = self.base / "missing.git"
        self.git(second, "remote", "set-url", "origin", str(missing))
        self.config.write_text("\n".join(
            f"[projects.{name}]\npath = {json.dumps(str(path))}\nbranch = 'trunk'\n"
            f"command = {json.dumps([sys.executable, str(self.base / 'hook.py')])}\n"
            for name, path in (("fixture", self.checkout), ("second", second))))
        result = subprocess.run([sys.executable, str(COMMAND), "update", "--all", "--jobs", "2",
                                 "--config", str(self.config), "--format", "human"],
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("Pull failed (exit 128). See pull-02.log", result.stdout)
        directory = next(line.removeprefix("Run details: ") for line in result.stdout.splitlines()
                         if line.startswith("Run details: "))
        self.assertIn(str(missing), (Path(directory) / "pull-02.log").read_text())

    def test_tracks_configured_branch_when_remote_default_differs(self):
        self.git(self.source, "switch", "-c", "main")
        self.commit("main content")
        self.git(self.source, "push", "-u", "origin", "main")
        main = self.git(self.source, "rev-parse", "HEAD")
        with self.config.open("a") as output:
            output.write(f'branch = "main"\nrepository = {json.dumps(str(self.origin))}\n')
        status = self.invoke("status", "fixture", "--fetch")[0]
        self.assertEqual(status["upstream_ref"], "refs/remotes/origin/main")
        self.assertEqual(status["upstream_revision"], main)
        refused = self.invoke("pull", "fixture", code=1)[0]
        self.assertIn("switch to main explicitly", refused["error"])
        self.assertEqual(self.git(self.checkout, "symbolic-ref", "--short", "HEAD"), "trunk")
        new_checkout = self.base / "main checkout"
        self.config.write_text(self.config.read_text().replace(str(self.checkout), str(new_checkout)))
        self.invoke("pull", "fixture")
        self.assertEqual(self.git(new_checkout, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git(new_checkout, "rev-parse", "HEAD"), main)
        self.commit("next main revision")
        self.git(self.source, "push")
        self.invoke("pull", "fixture")
        self.assertEqual((new_checkout / "content").read_text(), "next main revision")

    def test_update_clones_missing_checkout_from_registered_repository(self):
        shutil.rmtree(self.checkout)
        self.checkout = self.base / "new parent" / "checkout with spaces"
        self.config.write_text(f'[projects.fixture]\npath={json.dumps(str(self.checkout))}\n'
                               f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n')
        self.invoke("update", "fixture", "--dry-run")
        self.invoke("status", "fixture", code=1)
        self.assertFalse(self.checkout.exists())
        missing = self.invoke("pull", "fixture", code=1)
        self.assertIn("configure repository", missing[0]["error"])
        self.assertFalse(self.checkout.exists())
        with self.config.open("a") as output:
            output.write(f'repository={json.dumps(str(self.origin))}\nremote="upstream"\n')
        self.commit("latest remote content")
        self.git(self.source, "push")
        rows = self.invoke("update", "fixture")
        self.assertEqual(rows[0]["outcome"], "ok")
        self.assertEqual(self.git(self.checkout, "symbolic-ref", "--short", "HEAD"), "trunk")
        self.assertEqual(self.git(self.checkout, "remote", "get-url", "upstream"), str(self.origin))
        self.assertEqual((self.checkout / "content").read_text(), "latest remote content")
        self.assertEqual(rows[0]["completed"],
                         ["pull", "build", "inventory", "checkpoint", "restart", "restore", "verify"])
        self.invoke("pull", "fixture")

    def test_clone_preserves_existing_non_checkout_directory(self):
        shutil.rmtree(self.checkout)
        self.checkout.mkdir()
        valuable = self.checkout / "valuable.txt"
        valuable.write_text("preserve me")
        with self.config.open("a") as output:
            output.write(f'repository={json.dumps(str(self.origin))}\n')
        rows = self.invoke("update", "fixture", code=1)
        self.assertEqual(rows[0]["completed"], [])
        self.assertEqual(valuable.read_text(), "preserve me")
        self.assertFalse((self.checkout / ".git").exists())
        self.assertFalse(self.log.exists())

    def test_clone_rejects_dangling_checkout_symlinks(self):
        for ancestor in (False, True):
            with self.subTest(ancestor=ancestor):
                target = self.base / ("missing-parent" if ancestor else "missing-checkout")
                link = self.base / ("parent-link" if ancestor else "checkout-link")
                link.symlink_to(target, target_is_directory=True)
                configured = link / "checkout" if ancestor else link
                self.config.write_text(f'[projects.fixture]\npath={json.dumps(str(configured))}\n'
                                       f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
                                       f'repository={json.dumps(str(self.origin))}\n')
                rows = self.invoke("update", "fixture", code=1)
                self.assertIn("dangling symlink", rows[0]["error"])
                self.assertTrue(link.is_symlink())
                self.assertFalse(target.exists())
                self.assertFalse(self.log.exists())

    def test_pull_preserves_live_checkout_symlink(self):
        link = self.base / "checkout-link"
        link.symlink_to(self.checkout, target_is_directory=True)
        self.config.write_text(f'[projects.fixture]\npath={json.dumps(str(link))}\n'
                               f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n')
        self.invoke("pull", "fixture")
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.git(link, "rev-parse", "HEAD"), self.git(self.source, "rev-parse", "HEAD"))

    def test_clone_failure_stops_before_build(self):
        shutil.rmtree(self.checkout)
        with self.config.open("a") as output:
            output.write(f'repository={json.dumps(str(self.base / "unavailable.git"))}\n')
        rows = self.invoke("update", "fixture", code=1)
        self.assertIn("Clone failed", rows[0]["error"])
        self.assertFalse(self.log.exists())

    def test_zellij_update_is_deferred_until_explicitly_requested(self):
        self.config.write_text(
            f'[projects.zellij]\npath={json.dumps(str(self.checkout))}\n'
            f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
            'lifecycle="terminal"\nautomatic_restart=false\n')
        runtime = self.checkout / "runtime"
        runtime.write_text("old-runtime")
        rows = self.invoke("update", "--all")
        self.assertEqual(rows[0]["activation"], "deferred")
        self.assertFalse(rows[0]["activation_verified"])
        self.assertEqual(rows[0]["staging"], "deferred")
        self.assertEqual(rows[0]["completed"], ["pull", "inventory"])
        self.assertEqual(runtime.read_text(), "old-runtime")
        self.assertNotEqual(rows[0]["targets"][0]["expected_identity"],
                            rows[0]["targets"][0]["running_identity"])
        self.assertEqual([json.loads(line) for line in self.log.read_text().splitlines()], [["inventory"]])
        self.invoke("verify", "--all", code=3)
        requested = self.invoke("restart", "zellij", "--restart-zellij")
        self.assertEqual(requested[0]["outcome"], "ok")
        self.assertEqual(requested[0]["completed"],
                         ["inventory", "checkpoint", "restart", "restore", "verify"])
        self.assertNotEqual(runtime.read_text(), "old-runtime")

    def test_routine_update_keeps_linked_zellij_worktree_on_its_branch(self):
        linked = self.base / "linked-zellij"
        self.git(self.checkout, "-c", "core.hooksPath=/dev/null", "worktree", "add", "-b", "task", str(linked))
        self.config.write_text(
            f'[projects.zellij]\npath={json.dumps(str(linked))}\nbranch="trunk"\n'
            f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
            'lifecycle="terminal"\nautomatic_restart=false\n')
        self.assertEqual(self.invoke("update", "--all", "--dry-run")[0]["steps"], ["inventory"])
        row = self.invoke("update", "--all")[0]
        self.assertEqual(row["completed"], ["inventory"])
        self.assertEqual(row["activation"], "deferred")
        self.assertEqual(self.git(linked, "branch", "--show-current"), "task")
        self.assertIn("switch to trunk explicitly", self.invoke("update", "zellij", code=1)[0]["error"])

    def test_deferred_terminal_preserves_its_application_before_checkpoint(self):
        hook = self.base / "hook.py"
        code = hook.read_text().replace(
            "if action=='checkpoint': target['checkpoint']",
            "if pathlib.Path('terminal-owned').exists(): target['sessions']=["
            "{'session_id':'conversation','restoration':'unchanged',"
            "'restoration_owner':{'project':'zellij','target':'local','pane_id':1}}]\n"
            " if action=='checkpoint': target['checkpoint']")
        hook.write_text(code)
        application = self.base / "application"
        shutil.copytree(self.checkout, application)
        (application / "terminal-owned").touch()
        (application / "runtime").write_text("old-application")
        (self.checkout / "runtime").write_text("old-terminal")
        self.config.write_text(
            f'[projects.application]\npath={json.dumps(str(application))}\n'
            f'command={json.dumps([sys.executable, str(hook)])}\nlifecycle="consumer"\n'
            f'[projects.zellij]\npath={json.dumps(str(self.checkout))}\n'
            f'command={json.dumps([sys.executable, str(hook)])}\nlifecycle="terminal"\n'
            'automatic_restart=false\ndepends_on=["application"]\n')
        rows = self.invoke("restart", "--all", code=3)
        app = next(row for row in rows if row["project"] == "application")
        self.assertEqual(app["reason"], "terminal-session-restart-deferred: zellij")
        self.assertEqual((application / "runtime").read_text(), "old-application")
        self.assertEqual((self.checkout / "runtime").read_text(), "old-terminal")
        actions = [json.loads(line)[-1] for line in self.log.read_text().splitlines()]
        self.assertTrue(set(actions) <= {"inventory", "verify"}, actions)

    def test_unsupported_terminal_request_refuses_before_dependent_checkpoint(self):
        self.config.write_text(
            f'[projects.zellij]\npath={json.dumps(str(self.checkout))}\n'
            f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
            'lifecycle="terminal"\nautomatic_restart=false\n')
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace(
            "if action=='checkpoint': target['checkpoint']",
            "target['session_replacement_supported']=False\n"
            " if action=='checkpoint': target['checkpoint']"))
        rows = self.invoke("restart", "zellij", "--restart-zellij", code=3)
        self.assertEqual(rows[0]["reason"], "zellij-session-restoration-not-supported")
        self.assertTrue(set(json.loads(line)[-1] for line in self.log.read_text().splitlines())
                        <= {"inventory", "verify"})

    def test_nonconflicting_local_changes_survive_update(self):
        self.git(self.checkout, "config", "merge.autoStash", "true")
        (self.checkout / "content").write_text("local edit")
        (self.checkout / "valuable").write_text("keep")
        (self.source / "new-file").write_text("upstream addition")
        self.git(self.source, "add", "new-file")
        self.git(self.source, "commit", "-m", "unrelated upstream change")
        self.git(self.source, "push")
        rows = self.invoke("update", "fixture")
        self.assertEqual(rows[0]["completed"], ["pull", "build", "inventory", "checkpoint", "restart", "restore", "verify"])
        self.assertEqual((self.checkout / "content").read_text(), "local edit")
        self.assertEqual((self.checkout / "valuable").read_text(), "keep")
        self.assertEqual((self.checkout / "new-file").read_text(), "upstream addition")
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.git(self.source, "rev-parse", "HEAD"))

    def test_conflicting_local_edit_blocks_update(self):
        self.git(self.checkout, "config", "merge.autoStash", "true")
        (self.checkout / "content").write_text("local edit")
        head = self.git(self.checkout, "rev-parse", "HEAD")
        self.commit("upstream edit")
        self.git(self.source, "push")
        self.invoke("update", "fixture", code=1)
        self.assertEqual((self.checkout / "content").read_text(), "local edit")
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), head)
        self.assertEqual(self.git(self.checkout, "stash", "list"), "")
        self.assertFalse(self.log.exists())

    def test_conflicting_untracked_file_blocks_update(self):
        (self.checkout / "valuable").write_text("keep")
        head = self.git(self.checkout, "rev-parse", "HEAD")
        (self.source / "valuable").write_text("upstream addition")
        self.git(self.source, "add", "valuable")
        self.git(self.source, "commit", "-m", "add valuable")
        self.git(self.source, "push")
        self.invoke("update", "fixture", code=1)
        self.assertEqual((self.checkout / "valuable").read_text(), "keep")
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), head)
        self.assertFalse(self.log.exists())

    def test_ahead_checkout_is_preserved(self):
        self.git(self.checkout, "commit", "--allow-empty", "-m", "local work")
        head = self.git(self.checkout, "rev-parse", "HEAD")
        self.invoke("update", "fixture", code=1)
        self.assertEqual(head, self.git(self.checkout, "rev-parse", "HEAD"))
        self.assertFalse(self.log.exists())

    def test_topic_branch_and_detached_head_are_preserved(self):
        self.git(self.checkout, "checkout", "-b", "work")
        self.invoke("pull", "fixture", code=1)
        self.assertEqual(self.git(self.checkout, "branch", "--show-current"), "work")
        self.git(self.checkout, "checkout", "--detach")
        self.invoke("pull", "fixture", code=1)
        self.assertFalse(self.log.exists())

    def test_unfinished_operation_blocks_pull(self):
        marker = self.checkout / self.git(self.checkout, "rev-parse", "--git-path", "CHERRY_PICK_HEAD")
        marker.write_text(self.git(self.checkout, "rev-parse", "HEAD"))
        rows = self.invoke("update", "fixture", code=1)
        self.assertIn("unfinished Git operation", rows[0]["error"])
        self.assertFalse(self.log.exists())

    def test_executable_entrypoint(self):
        installed = self.base / "project-update"
        installed.symlink_to(COMMAND)
        for executable in (COMMAND, installed):
            with self.subTest(executable=executable):
                result = subprocess.run([str(executable), "status", "fixture", "--config", str(self.config)],
                                        cwd=self.base, env=self.env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)[0]["outcome"], "ok")

    def test_make_update_targets_propagate_incomplete_activation(self):
        fixture = self.base / "make fixture"
        (fixture / "bin").mkdir(parents=True)
        command = fixture / "bin/project-update"
        command.write_text(f"#!{sys.executable}\n"
                           "import json, os, sys\n"
                           "print(json.dumps(sys.argv[1:]))\n"
                           "sys.exit(int(os.environ['UPDATE_RESULT']))\n")
        command.chmod(0o755)
        for target, selection in (("update-zellij", "zellij"), ("update-projects", "--all"),
                                  ("project-updates", "--all")):
            for code in (0, 3, 1, 2):
                with self.subTest(target=target, code=code):
                    result = subprocess.run(
                        ["make", "--no-print-directory", "-f", str(ROOT / "Makefile"),
                         f"DOTFILES={fixture}", target],
                        env={**self.env, "UPDATE_RESULT": str(code), "PROJECT_UPDATE_FORMAT": ""},
                        text=True, capture_output=True)
                    self.assertEqual(json.loads(result.stdout), ["update", selection, "--format", "human"])
                    self.assertEqual(result.returncode == 0, code == 0, result.stderr)
                    if code:
                        self.assertIn(f"Error {code}", result.stderr)

    def test_default_make_reports_project_updates_after_partial_install(self):
        fixture = self.base / "make fixture"
        (fixture / "bin").mkdir(parents=True)
        (fixture / "scripts/make").mkdir(parents=True)
        shutil.copyfile(ROOT / "bootstrap.sh", fixture / "bootstrap-real.sh")
        shutil.copytree(ROOT / "bootstrap", fixture / "bootstrap")
        shutil.copyfile(ROOT / "scripts/make/project-update.sh", fixture / "scripts/make/project-update.sh")
        (fixture / "bootstrap.sh").write_text(r'''source "$(dirname "$0")/bootstrap-real.sh"
prepare_bootstrap_environment() { :; }
install_config_runtime() { test "$RUNTIME_RESULT" = 0; }
load_dotfiles_config() {
    DOTFILES_TOOLS=first,dependent,independent
    DOTFILES_INSTALL_PLAN=$'first\tpackage\tfirst\t1\ndependent\tpackage\tdependent\t1\nindependent\tpackage\tindependent\t1'
    DOTFILES_INSTALL_STEPS=$'first:::first-config:\ndependent:first::dependent-config:\nindependent:::independent-config:lumis-queries'
}
install_package_version() {
    printf 'install %s\n' "$1" >> "$SYNC_LOG"
    printf 'installer output for %s\n' "$1"
    if [ "$1" = first ] && [ "$INSTALL_RESULT" != 0 ]; then
        for ((line = 1; line <= 50; line++)); do
            printf 'compiler progress %s\n' "$line"
        done
        printf 'fixture compiler error\n' >&2
        printf 'fixture receipt:%0700d:end of fixture receipt\n' 0
        return "$INSTALL_RESULT"
    fi
}
make() { printf 'configure %s\n' "${4#SELECTED_TARGETS=}" >> "$SYNC_LOG"; }
run_install_hook() { printf 'hook %s\n' "$1" >> "$SYNC_LOG"; }
bootstrap_dotfiles "$@"
''')
        update = fixture / "bin/project-update"
        update.write_text('''#!/bin/sh
test "$1 $2 $3" = "update --all --format" || exit 8
printf 'update\n' >> "$SYNC_LOG"
case "$4" in
  human) printf 'Project update\n  fixture\n' ;;
  json) printf '[{"project":"fixture"}]\n' ;;
  *) exit 8 ;;
esac
exit "$UPDATE_RESULT"
''')
        update.chmod(0o755)
        command = ["make", "--no-print-directory", "-j4", "-f", str(ROOT / "Makefile"), f"DOTFILES={fixture}"]
        log = self.base / "sync.log"
        complete = ["install first", "install dependent", "install independent",
                    "configure first-config dependent-config independent-config", "hook lumis-queries", "update"]
        partial = ["install first", "install independent", "configure independent-config", "hook lumis-queries", "update"]
        for runtime, install, update_code, expected, arguments in (
            (0, 0, 0, [], ["-n"]), (0, 0, 0, complete, []), (0, 17, 0, partial, []),
            (0, 0, 3, complete, []), (1, 0, 0, [], []),
            (0, 17, 0, partial, ["PROJECT_UPDATE_FORMAT=json"]),
            (0, 0, 0, complete, ["install", "sync"]), (0, 0, 0, complete[:-1], ["install"]),
        ):
            with self.subTest(runtime=runtime, install=install, update=update_code, arguments=arguments):
                log.unlink(missing_ok=True)
                env = {**self.env, "SYNC_LOG": str(log), "INSTALL_RESULT": str(install),
                       "RUNTIME_RESULT": str(runtime), "UPDATE_RESULT": str(update_code),
                       "TMPDIR": str(self.base), "DOTFILES_BOOTSTRAP_VERBOSE": "0", "PROJECT_UPDATE_FORMAT": ""}
                result = subprocess.run([*command, *arguments], env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode == 0, runtime == install == update_code == 0,
                                 result.stdout + result.stderr)
                self.assertEqual(log.read_text().splitlines() if log.exists() else [], expected,
                                 result.stdout + result.stderr)
                if "PROJECT_UPDATE_FORMAT=json" in arguments:
                    self.assertEqual(json.loads(result.stdout), [{"project": "fixture"}])
                elif arguments == ["install", "sync"]:
                    self.assertIn("Project update\n  fixture\n", result.stdout)
                elif "update" in expected:
                    self.assertEqual(result.stdout, "Project update\n  fixture\n")
                if install:
                    self.assertIn("Failed to install first", result.stderr)
                    self.assertIn("fixture compiler error", result.stderr)
                    self.assertNotIn("installer output for independent", result.stderr)
                    self.assertNotIn("compiler progress 1\n", result.stderr)
                    self.assertNotIn("end of fixture receipt", result.stderr)
                    full_log = next(line.removeprefix("Full log: ") for line in result.stderr.splitlines()
                                    if line.startswith("Full log: "))
                    details = Path(full_log).read_text()
                    self.assertIn("compiler progress 1\n", details)
                    self.assertIn("end of fixture receipt", details)
                    self.assertIn("Skipped dependent: prerequisite first did not install", result.stderr)
                    self.assertIn("Dotfiles installation incomplete", result.stderr)
                if runtime:
                    self.assertIn("Project updates skipped", result.stderr)
                if update_code:
                    self.assertIn(f"Error {update_code}", result.stderr)

    def test_status_tracks_declared_and_checked_out_semantic_versions(self):
        self.git(self.checkout, "tag", "v1.2.3")
        self.git(self.checkout, "tag", "-am", "candidate", "2.0.0-rc.1+build.5")
        self.git(self.checkout, "tag", "nightly")
        configuration = self.config.read_text()
        self.config.write_text(configuration + 'version = "2.0.0"\n')
        status = self.invoke("status", "fixture")[0]
        self.assertEqual(status["version"], "2.0.0")
        self.assertEqual(status["checkout_versions"], ["1.2.3", "2.0.0-rc.1+build.5"])
        self.config.write_text(configuration + 'version = "2.0.0-rc.01"\n')
        result = subprocess.run([sys.executable, str(COMMAND), "status", "fixture", "--config", str(self.config)],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("version must be a semantic version", result.stderr)

    def test_concurrent_mutation_is_rejected(self):
        cache = self.base / "cache/dotfiles/project-update"
        cache.mkdir(parents=True)
        key = hashlib.sha256(os.fsencode(self.checkout.resolve())).hexdigest()
        with (cache / f"{key}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run([sys.executable, str(COMMAND), "build", "fixture", "--config", str(self.config)],
                                    env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_failure_stops_restart_and_other_projects_continue(self):
        (self.checkout / "fail-build").touch()
        with self.config.open("a") as out:
            out.write(self.config.read_text().replace("projects.fixture", "projects.second"))
        rows = self.invoke("build", "--all", code=1)
        self.assertEqual([r["outcome"] for r in rows], ["failed", "failed"])
        self.assertEqual(len(self.log.read_text().splitlines()), 2)
        self.log.unlink()
        self.git(self.checkout, "add", "fail-build")
        self.git(self.checkout, "commit", "-m", "failure fixture")
        self.git(self.checkout, "push")
        self.invoke("update", "fixture", code=1)
        self.assertEqual(self.log.read_text().strip(), '["build"]')

    def test_dry_run_and_status_freshness(self):
        self.invoke("update", "fixture", "--dry-run")
        self.assertFalse(self.log.exists())
        cached = self.invoke("status", "fixture")[0]
        self.assertEqual(cached["upstream_freshness"], "cached-or-unknown")
        self.commit("latest")
        self.git(self.source, "push")
        fresh = self.invoke("status", "fixture", "--fetch")[0]
        self.assertEqual(fresh["upstream_revision"], self.git(self.source, "rev-parse", "HEAD"))
        self.assertNotEqual(fresh["checkout_revision"], fresh["upstream_revision"])

    def test_pending_restart_and_individual_actions(self):
        (self.checkout / "pending").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertEqual(rows[0]["outcome"], "incomplete")
        self.invoke("clean", "fixture")
        self.assertEqual([json.loads(line) for line in self.log.read_text().splitlines()],
                         [["inventory"], ["checkpoint"], ["verify"], ["clean"]])

    def test_current_runtime_skips_checkpoint_and_relaunch(self):
        (self.checkout / "runtime").write_text(hashlib.sha256((self.checkout / "content").read_bytes()).hexdigest())
        rows = self.invoke("restart", "fixture")
        self.assertEqual(rows[0]["activation"], "already-current")
        self.assertEqual([json.loads(line)[0] for line in self.log.read_text().splitlines()], ["inventory", "verify"])

    def test_lost_original_restore_ack_reconciles_without_repeating_effects(self):
        hook = self.base / "original-owner.py"
        state = self.base / "original-owner.json"
        selected = self.base / "select-original"
        process = {"pid": 123, "start_identity": "original-start",
                   "native_id": "original-native", "owner_verified": True}
        state.write_text(json.dumps({"process": process, "ready": True}))
        hook.write_text(f'''import json, os, pathlib, sys
actor, action = sys.argv[1:]
log = pathlib.Path({str(self.log)!r})
with log.open('a') as out:
    out.write(json.dumps([actor, action]) + '\\n')
state = pathlib.Path({str(state)!r})
value = json.loads(state.read_text())
target = {{**value,'target':'local','expected_identity':'original-image' if pathlib.Path({str(selected)!r}).exists() else 'selected-image',
          'running_identity':'original-image','sessions':[],'scheduler_paused':False}}
if actor == 'prerequisite':
    target.update(ready=False, running_identity=None, process=None)
else:
    if action == 'checkpoint':
        target.update(ready=False, checkpoint={{'state':'confirmed','run_id':os.environ['PROJECT_UPDATE_RUN_ID']}})
        state.write_text(json.dumps(target))
    if action == 'restore':
        assert os.environ.get('PROJECT_UPDATE_RECOVER_ORIGINAL') == '1'
        target.pop('checkpoint', None)
        target['ready'] = True
        state.write_text(json.dumps(target))
        print('restore acknowledgement lost')
        sys.exit(0)
print(json.dumps({{'schema_version':1,'targets':[target]}}))
if action == 'verify' and (not target['ready'] or target['running_identity'] != target['expected_identity']):
    sys.exit(3)
''')
        command = [sys.executable, str(hook)]
        self.config.write_text(
            f'[projects.fixture]\npath={json.dumps(str(self.checkout))}\n'
            f'command={json.dumps([*command, "fixture"])}\ndepends_on=["prerequisite"]\n'
            f'[projects.prerequisite]\npath={json.dumps(str(self.checkout))}\n'
            f'command={json.dumps([*command, "prerequisite"])}\n')
        first = self.invoke("restart", "fixture", code=3)[0]
        self.assertEqual(first["target_results"][0]["phase"], "original-restoration-requested")
        self.assertNotIn("recovered_original", first["target_results"][0])
        self.assertTrue(json.loads(state.read_text())["ready"])
        self.invoke("verify", "fixture", code=3)
        selected.touch()

        # A healthy different owner cannot prove release of the frozen owner.
        changed = json.loads(state.read_text())
        changed["process"] = {**process, "native_id": "different-owner"}
        state.write_text(json.dumps(changed))
        blocked = self.invoke("restart", "fixture", code=3)[0]
        self.assertIn("previous-update-not-restored", blocked["reason"])
        changed["process"] = process
        state.write_text(json.dumps(changed))

        # Even an exact original is insufficient after an unknown launch.
        operation = Path(first["recovery_path"])
        unknown = operation / "evidence/unknown-restart.json"
        unknown.write_text(json.dumps({"project": "fixture", "target": "local",
                                      "action": "restart", "state": "outcome-unknown"}))
        unknown.chmod(0o600)
        blocked = self.invoke("restart", "fixture", code=3)[0]
        self.assertIn("previous-update-not-restored", blocked["reason"])
        unknown.unlink()

        completed = self.invoke("restart", "fixture")[0]
        self.assertEqual(completed["activation"], "already-current")
        self.assertFalse(operation.exists())
        archived = Path(self.invoke("wait", first["run_id"], code=3)[0]["recovery_path"])
        reconciled = json.loads((archived / "fixture-reconciled.json").read_text())
        self.assertTrue(reconciled["targets"][0]["recovered_original"])
        actions = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(actions.count(["fixture", "checkpoint"]), 1)
        self.assertEqual(actions.count(["fixture", "restore"]), 1)
        self.assertNotIn(["fixture", "restart"], actions)

    def test_changed_process_blocks_replacement(self):
        (self.checkout / "process-change").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertIn("checkpoint-process-or-artifact-identity-changed", rows[0]["reason"])
        self.assertFalse((self.checkout / "runtime").exists())

    def test_selected_identity_drift_blocks_verified_completion(self):
        (self.checkout / "drift").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertIn("selected-artifact-changed", rows[0]["reason"])

    def test_final_same_image_process_swap_is_incomplete(self):
        (self.checkout / "final-process-swap").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertIn("final-process-incarnation-changed", rows[0]["reason"])

    def test_restored_scheduler_pause_must_match_checkpoint_baseline(self):
        (self.checkout / "pause-mismatch").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertIn("restored-scheduler-pause-differs", rows[0]["reason"])
        launches = [json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart")
        self.invoke("restart", "fixture", code=3)
        self.assertEqual([json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart"), launches)

    def test_restoration_failure_retains_native_evidence(self):
        (self.checkout / "restore-failure").touch()
        rows = self.invoke("restart", "fixture", code=3)
        self.assertEqual(rows[0]["reason"], "conversation-restoration-failed")
        operation = Path(rows[0]["recovery_path"])
        responses = [json.loads(path.read_text()) for path in (operation / "evidence").iterdir()]
        self.assertTrue(any(response.get("exit_code") == 3 and response["response"]["targets"][0]["reason"]
                            == "conversation-restoration-failed" for response in responses))
        self.assertEqual(self.invoke("wait", rows[0]["run_id"], code=3), rows)
        # A second invocation reconciles the first result through inspection
        # and does not repeat the already observed launch.
        before = [json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart")
        self.invoke("restart", "fixture", code=0)
        after = [json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart")
        self.assertEqual(before, after)
        self.assertFalse(operation.exists())
        archived = self.invoke("wait", rows[0]["run_id"], code=3)[0]
        self.assertNotEqual(archived["recovery_path"], str(operation))
        self.assertTrue((Path(archived["recovery_path"]) / "fixture-reconciled.json").is_file())

    def test_unselected_consumer_refusal_blocks_service(self):
        consumer = self.base / "consumer"
        shutil.copytree(self.checkout, consumer)
        (consumer / "pending").touch()
        with self.config.open("a") as output:
            output.write(f'\n[projects.consumer]\npath={json.dumps(str(consumer))}\n'
                         f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
                         'lifecycle="consumer"\ndepends_on=["fixture"]\n')
        rows = self.invoke("restart", "fixture", code=3)
        self.assertEqual({row["project"] for row in rows}, {"fixture", "consumer"})
        self.assertFalse((self.checkout / "runtime").exists())
        self.assertFalse((consumer / "runtime").exists())
        self.assertTrue(any(row.get("participation") == "dependent-recovery" for row in rows))
        (consumer / "pending").unlink()
        retried = self.invoke("restart", "fixture")
        self.assertTrue(all(row["outcome"] == "ok" for row in retried))

    def test_current_consumer_checkpoints_without_replacement(self):
        consumer = self.base / "consumer"
        shutil.copytree(self.checkout, consumer)
        (consumer / "runtime").write_text(hashlib.sha256((consumer / "content").read_bytes()).hexdigest())
        with self.config.open("a") as output:
            output.write(f'\n[projects.consumer]\npath={json.dumps(str(consumer))}\n'
                         f'command={json.dumps([sys.executable, str(self.base / "hook.py")])}\n'
                         'lifecycle="consumer"\ndepends_on=["fixture"]\n')
        rows = self.invoke("restart", "fixture")
        current = next(row for row in rows if row["project"] == "consumer")
        self.assertEqual(current["target_results"][0]["completed"], ["checkpoint", "restore", "verify"])
        self.assertEqual([json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart"), 1)

    def stateless_approval_consumer(self, project="keylease"):
        installed = self.base / ".local/bin" / project
        installed.parent.mkdir(parents=True)
        calls = self.base / "approval-native-calls.jsonl"
        owner = self.base / "approval-owner"
        installed.write_text(f"""#!{sys.executable}
import hashlib,json,pathlib,sys
binary=pathlib.Path(__file__)
with pathlib.Path({str(calls)!r}).open('a') as log:
    log.write(json.dumps(sys.argv[1:])+'\\n')
action=sys.argv[-1]
if action=='artifact':
    print(json.dumps({{'expected_identity':'build:idle-'+binary.name,'sha256':hashlib.sha256(binary.read_bytes()).hexdigest()}}))
elif action=='backends':
    print(json.dumps(['mock'] if pathlib.Path({str(owner)!r}).exists() else []))
elif action=='profiles':
    print('[]')
elif action=='inventory':
    print(json.dumps({{'schema_version':1,'targets':[{{
        'target':'broker:mock','expected_identity':'build:idle-keylease',
        'running_identity':'build:idle-keylease','ready':True,'sessions':[],
        'process':{{'pid':12345,'start_identity':'new-owner','native_id':'broker-id','owner_verified':True}}
    }}]}}))
else:
    raise SystemExit('unexpected native lifecycle effect')
""")
        installed.chmod(0o755)
        source = self.base / f"idle-{project}-source"
        source.mkdir()
        with self.config.open("a") as output:
            output.write(f'\n[projects.{project}]\npath={json.dumps(str(source))}\n'
                         f'command={json.dumps([sys.executable, str(ADAPTER), project])}\n'
                         'lifecycle="consumer"\ndepends_on=["fixture"]\n')
        return source, calls, owner

    def test_stateless_approval_consumer_recovers_without_a_process_binding(self):
        self.assert_stateless_approval_recovery("keylease")

    def test_stateless_intent_consumer_recovers_without_a_process_binding(self):
        self.assert_stateless_approval_recovery("intent")

    def assert_stateless_approval_recovery(self, project):
        source, calls, _ = self.stateless_approval_consumer(project)
        rows = self.invoke("restart", "fixture")
        idle = next(row for row in rows if row["project"] == project)
        self.assertEqual(idle["target_results"][0]["completed"], ["checkpoint", "restore", "verify"])
        self.assertEqual(idle["phase"], "verified")
        operation = Path(idle["recovery_path"])
        observations = [json.loads(path.read_text()) for path in (operation / "evidence").iterdir()]
        checkpoint = next(value["response"]["targets"][0]["checkpoint"] for value in observations
                          if value.get("project") == project and value.get("action") == "checkpoint"
                          and value.get("state") == "observed")
        self.assertEqual(checkpoint, {"state": "confirmed", "run_id": idle["run_id"]})
        env = {**self.env, "PROJECT_UPDATE_OPERATION_DIR": str(operation),
               "PROJECT_UPDATE_RUN_ID": idle["run_id"], "PROJECT_UPDATE_TARGET": f"{project}-cli"}
        env.pop("PROJECT_UPDATE_EXPECTED_PROCESS", None)
        env.pop("PROJECT_UPDATE_RECOVER_ORIGINAL", None)
        restored = subprocess.run([sys.executable, str(ADAPTER), project, "restore"],
                                  cwd=source, env=env, text=True, capture_output=True)
        self.assertEqual(restored.returncode, 0, restored.stdout + restored.stderr)
        target = json.loads(restored.stdout)["targets"][0]
        self.assertIsNone(target["process"])
        self.assertNotIn("checkpoint", target)
        self.assertEqual([json.loads(line)[0] for line in self.log.read_text().splitlines()].count("restart"), 1)
        self.assertTrue(all(json.loads(line)[-1] in ("artifact", "backends", "profiles")
                            for line in calls.read_text().splitlines()))

    def test_observed_empty_restore_clears_older_update_without_a_live_process(self):
        from project_update_runner import reconcile_previous

        run_id = "11111111-2222-4333-8444-555555555555"
        previous = self.base / run_id
        previous.mkdir(mode=0o700)
        journal = previous / "evidence"
        journal.mkdir(mode=0o700)

        def save(path, data):
            path.write_text(json.dumps(data))
            path.chmod(0o600)

        target = {"target": "local", "process": None, "sessions": [], "ready": True,
                  "expected_identity": "previous", "running_identity": "previous",
                  "checkpoint": {"state": "confirmed", "run_id": run_id}}
        project = {"path": self.checkout}
        save(previous / "intent.json", {"projects": {"studio": {"path": str(self.checkout)}}})
        save(previous / "result.json", {"results": [{"project": "studio", "outcome": "incomplete"}]})
        original = {key: value for key, value in target.items() if key != "checkpoint"}
        save(previous / "studio-inventory.json", {"targets": [original]})
        save(previous / "restoration-plan.json", {"studio": {"targets": [target]}})
        restore = {"project": "studio", "target": "local", "action": "restore",
                   "state": "observed", "exit_code": 0}
        for mismatch in ({"process": {"pid": 123}}, {"sessions": [{"session_id": "new"}]},
                         {"checkpoint": {"state": "confirmed", "run_id": "other"}},
                         {"expected_identity": "new"}, {"ready": False}, {"scheduler_paused": True}):
            with self.subTest(mismatch=mismatch), patch("project_update_runner.state_root", return_value=self.base), \
                    patch("project_update_runner.native", side_effect=OSError("unavailable")):
                save(journal / "restore.json", {**restore, "response": {"targets": [{**target, **mismatch}]}})
                self.assertIn("local", reconcile_previous("studio", project, self.base / "next"))
        save(journal / "restore.json", {**restore, "response": {"targets": [target]}})
        for action in ("restart", "restore"):
            with self.subTest(uncertain=action), patch("project_update_runner.state_root", return_value=self.base), \
                    patch("project_update_runner.native", side_effect=OSError("unavailable")):
                save(journal / "unknown.json", {"project": "studio", "target": "local", "action": action,
                                               "state": "outcome-unknown"})
                self.assertIn("local", reconcile_previous("studio", project, self.base / "next"))
                (journal / "unknown.json").unlink()
        with patch("project_update_runner.state_root", return_value=self.base), \
                patch("project_update_runner.native", side_effect=AssertionError("no owner to restore")):
            self.assertEqual(reconcile_previous("studio", project, self.base / "next"), {})
        reconciled = json.loads((previous / "studio-reconciled.json").read_text())
        self.assertTrue(reconciled["targets"][0]["recovered_original"])

    def test_stateless_approval_recovery_refuses_an_owner_appearing_after_checkpoint(self):
        _, calls, owner = self.stateless_approval_consumer()
        hook = self.base / "hook.py"
        hook.write_text(hook.read_text().replace(
            "if action=='restart': runtime.write_text(expected)",
            f"if action=='restart': runtime.write_text(expected);pathlib.Path({str(owner)!r}).touch()"))
        rows = self.invoke("restart", "fixture", code=3)
        idle = next(row for row in rows if row["project"] == "keylease")
        self.assertIn("stateless-approval-target-is-no-longer-idle", idle["reason"])
        self.assertTrue(owner.exists())
        self.assertEqual(idle["outcome"], "incomplete")
        self.assertNotIn("verify", idle["target_results"][0]["completed"])
        self.assertTrue(all(json.loads(line)[-1] in ("artifact", "backends", "inventory")
                            for line in calls.read_text().splitlines()))

    def test_terminal_owns_current_application_restore_and_final_process_binding(self):
        helper = self.base / "terminal-fixture.py"
        helper.write_text('''import hashlib,json,os,pathlib,sys
root=pathlib.Path(os.environ['HOME'])
name=pathlib.Path.cwd().name
app=name=='app'
action=sys.argv[-1]
with (root/'terminal-actions').open('a') as out: out.write(json.dumps([name,action])+'\\n')
old={'pid':101,'start_identity':'app-old','native_id':'app-old','owner_verified':True}
new={'pid':202,'start_identity':'app-new','native_id':'app-new','owner_verified':True}
terminal_old={'pid':303,'start_identity':'terminal-old','native_id':'terminal-old','owner_verified':True}
terminal_new={'pid':404,'start_identity':'terminal-new','native_id':'terminal-new','owner_verified':True}
session={'session_id':'conversation','transcript_path':str(root/'transcript.jsonl'),
         'branch_id':'checkpoint-leaf','cwd':str(root/'app')}
owner={'project':'terminal','target':'native-terminal-uuid','pane_id':7}
launched=(root/'terminal-launched').exists()
expected=hashlib.sha256(pathlib.Path('content').read_bytes()).hexdigest()
target={'target':'application' if app else 'main','expected_identity':expected,
        'running_identity':expected if app or launched else 'previous-terminal-image',
        'ready':True,'process':new if app and launched else old if app else terminal_new if launched else terminal_old,
        'sessions':[{**session,'restoration':'restored' if launched else 'unchanged','restoration_owner':owner}]
                   if app else [{'session_id':'native-terminal-uuid','layout_identity':'layout','restoration':'restored' if launched else 'unchanged'}]}
if not app: target['native_session_id']='native-terminal-uuid'
if action=='checkpoint': target['checkpoint']={'state':'confirmed','run_id':os.environ['PROJECT_UPDATE_RUN_ID']}
if action=='restart':
 if app: raise AssertionError('A current app must launch only through terminal restoration')
 (root/'terminal-launched').touch()
 target.update(process=terminal_new,running_identity=expected)
 target['sessions'][0]['restoration']='restored'
if app and action=='restore':
 assert os.environ.get('PROJECT_UPDATE_DEFER_RESTORATION')=='1'
 (root/'app-stopped-once').write_text('stopped')
 target['ready']=False
 target['sessions'][0]['restoration']='pending'
if not app and action in ('restart','restore'):
 target['restored_applications']=[{'project':'app','target':'application','original_process':old,
   'process':new,'wrapper_process':{'pid':new['pid'],'start_identity':new['start_identity']},
   'session':session,'terminal_session_id':'native-terminal-uuid','pane_id':7}]
if app and action=='verify' and (root/'swap-after-terminal').exists():
 target['process']={'pid':505,'start_identity':'foreign','native_id':'foreign','owner_verified':True}
print(json.dumps({'schema_version':1,'targets':[target]}))
''')
        for path in (self.base / "app", self.base / "terminal"):
            shutil.copytree(self.checkout, path)
        self.config.write_text(
            f'[projects.app]\npath={json.dumps(str(self.base / "app"))}\n'
            f'command={json.dumps([sys.executable, str(helper)])}\nlifecycle="consumer"\n'
            f'[projects.terminal]\npath={json.dumps(str(self.base / "terminal"))}\n'
            f'command={json.dumps([sys.executable, str(helper)])}\nlifecycle="terminal"\ndepends_on=["app"]\n')
        rows = self.invoke("restart", "terminal")
        self.assertEqual({row["project"] for row in rows}, {"app", "terminal"})
        app = next(row for row in rows if row["project"] == "app")
        self.assertEqual(app["target_results"][0]["completed"], ["checkpoint", "restore", "verify"])
        self.assertEqual(app["target_results"][0]["restored_process"]["native_id"], "app-new")
        actions = [json.loads(line) for line in (self.base / "terminal-actions").read_text().splitlines()]
        self.assertEqual(actions.count(["terminal", "restart"]), 1)
        self.assertNotIn(["app", "restart"], actions)
        # Repeat the isolated update with a same-image foreign owner at final verification.
        (self.base / "terminal-launched").unlink()
        (self.base / "swap-after-terminal").touch()
        rows = self.invoke("restart", "terminal", code=3)
        app = next(row for row in rows if row["project"] == "app")
        self.assertIn("final-process-incarnation-changed", app["reason"])

    def test_coordinator_survives_invoking_process_replacement(self):
        (self.checkout / "pause-build").touch()
        parent = subprocess.Popen([sys.executable, str(COMMAND), "update", "fixture", "--config", str(self.config)],
                                  env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True)
        try:
            deadline = time.monotonic() + 10
            while not (self.checkout / "build-started").exists():
                if time.monotonic() > deadline:
                    self.fail("detached coordinator never reached the build")
                time.sleep(0.02)
            parent.terminate()
            _, error = parent.communicate(timeout=5)
            run_id = error.split("project-update: run ", 1)[1].split(";", 1)[0]
            (self.checkout / "continue-build").touch()
            rows = self.invoke("wait", run_id)
            self.assertEqual(rows[0]["outcome"], "ok")
            self.assertIn("verify", rows[0]["completed"])
        finally:
            (self.checkout / "continue-build").touch()
            if parent.poll() is None:
                parent.terminate()
                parent.wait(timeout=5)

    def test_wait_invalid_usage(self):
        result = subprocess.run([sys.executable, str(COMMAND), "wait", "partial-id"],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)

    def test_unknown_target_is_not_replayed_and_other_target_can_update_again(self):
        hook = self.base / "multi-target.py"
        hook.write_text('''import json, os, pathlib, sys
action=sys.argv[-1]
selected=os.environ.get('PROJECT_UPDATE_TARGET')
targets=['remote-a','remote-b'] if selected is None else [selected]
expected=pathlib.Path('content').read_text()
values=[]
for name in targets:
    with pathlib.Path('native-actions').open('a') as out:
        out.write(json.dumps([action,name])+'\\n')
    runtime=pathlib.Path(name)
    target={'target':name,'expected_identity':expected,
            'running_identity':runtime.read_text() if runtime.exists() else 'old',
            'ready':True,'process':None,'sessions':[]}
    if action=='checkpoint':
        target['checkpoint']={'state':'confirmed','run_id':os.environ['PROJECT_UPDATE_RUN_ID']}
    if action=='restart':
        if name=='remote-a': sys.exit(3)  # unknown post-request outcome
        runtime.write_text(expected)
        target['running_identity']=expected
    values.append(target)
print(json.dumps({'schema_version':1,'targets':values}))
''')
        self.config.write_text(f'[projects.fixture]\npath={json.dumps(str(self.checkout))}\n'
                               f'command={json.dumps([sys.executable, str(hook)])}\n')
        first = self.invoke("restart", "fixture", code=3)[0]
        self.assertEqual([value["outcome"] for value in first["target_results"]], ["incomplete", "ok"])
        log = self.checkout / "native-actions"
        issued = log.read_text().splitlines()
        (self.checkout / "content").write_text("second")
        second = self.invoke("restart", "fixture", code=3)[0]
        self.assertEqual([value["outcome"] for value in second["target_results"]], ["incomplete", "ok"])
        later = [json.loads(line) for line in log.read_text().splitlines()[len(issued):]]
        self.assertFalse(any(target == "remote-a" and action in ("checkpoint", "restart", "restore")
                             for action, target in later))
        self.assertIn(["checkpoint", "remote-b"], later)
        self.assertIn(["restart", "remote-b"], later)
        self.assertEqual((self.checkout / "remote-b").read_text(), "second")

    def test_zellij_build_includes_plugins_for_selected_runtime(self):
        make = self.base / "tools/make"
        make.parent.mkdir()
        log = self.base / "make-actions"
        make.write_text(f"#!{sys.executable}\nimport json, sys\nwith open({str(log)!r}, 'a') as out: out.write(json.dumps(sys.argv[1:]) + '\\n')\n")
        make.chmod(0o755)
        # The build boundary controls Make; stage still needs a selected image.
        binary = self.base / ".local/bin/zellij"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o755)
        (self.base / ".local/.dotfiles-zellij-install").write_text("controlled-build-image\n")
        config = self.base / "machine.toml"
        env = {**self.env, "DOTFILES_CONFIG": str(config),
               "PATH": str(make.parent) + os.pathsep + self.env["PATH"],
               "ZELLIJ_SOCKET_DIR": str(self.base / "zellij-sockets"),
               "XDG_CACHE_HOME": str(self.base / "zellij-cache")}
        expected = {"patched": ["zellij-runtime", "zellij-status", "zellij-config", "zellij-copy-hop"],
                    "main": ["zellij-runtime", "zellij-status", "zellij-config"],
                    "release": ["zellij-runtime", "zellij-config"]}
        for source, targets in expected.items():
            with self.subTest(source=source):
                config.write_text(f'sets = []\n[zellij]\nsource = "{source}"\n')
                result = subprocess.run([sys.executable, str(ADAPTER), "zellij", "build"],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                arguments = json.loads(log.read_text().splitlines()[-1])
                self.assertEqual(arguments, ["-C", str(ROOT.resolve()), *targets])

    def test_stagehand_pulls_sources_then_builds_and_activates(self):
        scripts = self.checkout / "scripts"
        scripts.mkdir()
        adapter = scripts / "stagehand-update.sh"
        shutil.copyfile(ROOT / "scripts/stagehand-update.sh", adapter)
        shutil.copyfile(ROOT / "scripts/stagehand-activation.py",
                        scripts / "stagehand-activation.py")
        catalog = self.checkout / "bootstrap/tools.toml"
        catalog.parent.mkdir()
        library = scripts / "lib/git-worktree-runtime.sh"
        library.parent.mkdir()
        shutil.copyfile(ROOT / "scripts/lib/git-worktree-runtime.sh", library)
        catalog.write_text('[tools.stagehand]\nversion="0.2.0"\n'
                           '[tools.git-worktree-hooks]\nversion="2.57.0"\nruntime_version="2.57.0.worktree-hooks.1"\n')
        self.git(self.source, "tag", "v2.57.0")
        (scripts / "pull-git-worktree-source.sh").write_text(
            'cache="$XDG_CACHE_HOME/dotfiles/git-worktree-hooks"\nmkdir -p "$cache"\n'
            f'printf \'%s\\n\' {shlex.quote(str(self.source))} > "$cache/selected-source"\n'
            'touch "$HOME/pulled-git"\n')
        actual_git = shutil.which("git")
        self.env["PATH"] = str(self.base / ".local/bin") + os.pathsep + self.env["PATH"]
        (scripts / "install-git-worktree-hooks.sh").write_text('''#!/bin/sh
set -eu
[ -f "$HOME/pulled-git" ]
mkdir -p "$HOME/.local/bin"
''' + f'''cat > "$HOME/.local/bin/git" <<'GIT'
#!/bin/sh
if [ "$1" = --version ]; then
  echo "git version 2.57.0.worktree-hooks.1"
else
  exec {shlex.quote(actual_git)} "$@"
fi
GIT
chmod +x "$HOME/.local/bin/git"
''')
        (scripts / "install-stagehand").write_text('''#!/bin/sh
set -eu
[ "$1" = 0.2.0 ]
[ -x "$HOME/.local/bin/git" ]
printf '#!/bin/sh\\necho "stagehand 0.2.0"\\n' > "$HOME/.local/bin/stagehand"
chmod +x "$HOME/.local/bin/stagehand"
''')
        (self.checkout / "Makefile").write_text("git:\n\t@touch configured\n")
        self.git(self.checkout, "add", ".")
        self.git(self.checkout, "commit", "-m", "Worktree adapter fixture")
        self.git(self.checkout, "push")
        self.config.write_text(f'[projects.stagehand]\npath={json.dumps(str(self.checkout))}\n'
                               f'command={json.dumps(["bash", str(adapter)])}\npull_sources=true\n')
        self.invoke("restart", "stagehand", code=3)
        self.invoke("build", "stagehand", code=1)
        self.invoke("update", "stagehand")
        self.assertTrue((self.checkout / "configured").is_file())
        status = self.invoke("status", "stagehand")[0]["runtime"]
        self.assertEqual(status["installed_versions"]["git"], "git version 2.57.0.worktree-hooks.1")
        self.assertEqual(status["installed_versions"]["stagehand"], "stagehand 0.2.0")
        self.assertIsNone(status["running_revision"])
        (scripts / "pull-git-worktree-source.sh").write_text('exit 9\n')
        (self.checkout / "configured").unlink()
        self.invoke("update", "stagehand", code=1)
        self.assertFalse((self.checkout / "configured").exists())

    def test_component_summary_identifies_verified_and_blocked_tools(self):
        output = importlib.import_module("project_update_output")
        reason = "active-octo-work-has-no-confirmed-native-checkpoint-or-image-is-unmanaged"
        row = {"project": "studio", "completed": ["pull", "build", "inventory"],
               "outcome": "incomplete", "reason": reason, "target_results": [
                   {"target": "stagehand/local", "outcome": "ok", "completed": ["verify"],
                    "activation": "already-current"},
                   {"target": "publisher/local", "outcome": "incomplete", "completed": [], "reason": reason},
                   {"target": "local", "outcome": "ok", "completed": ["verify"], "activation": "already-current"},
                   {"target": "producer/local", "outcome": "ok", "completed": ["verify"]},
                   {"target": "copydesk/local", "outcome": "ok", "completed": ["verify"]},
               ]}
        result = output.summary("update", [row])
        for name in ("stagehand/local", "publisher/local", "indie/local", "producer/local", "copydesk/local"):
            self.assertIn(name, result)
        self.assertRegex(result, r"OK\s+stagehand/local\s+Already current")
        self.assertRegex(result, r"INCOMPLETE\s+publisher/local\s+Publisher replacement refused")
        self.assertIn("1 incomplete", result)
        self.assertNotIn("octo", result.lower())

    def test_zellij_restart_preserves_live_sessions(self):
        binary = self.base / ".local/bin/zellij"
        binary.parent.mkdir(parents=True)
        stamp = self.base / ".local/.dotfiles-zellij-install"
        stamp.write_text("controlled-selected-image\n")
        env = {**self.env, "PATH": str(binary.parent) + os.pathsep + self.env["PATH"],
               "ZELLIJ_SOCKET_DIR": str(self.base / "zellij-sockets"),
               "XDG_CACHE_HOME": str(self.base / "zellij-cache")}
        # Formatted titles and exit annotations are never native checkpoint evidence.
        for output in ("main [Created 1h ago]", "main [Created 1h ago] (EXITED - attach to resurrect)",
                       "No active zellij sessions found."):
            with self.subTest(output=output):
                binary.write_text(f"#!/bin/sh\nprintf '%s\\n' '{output}'\n")
                binary.chmod(0o755)
                result = subprocess.run([sys.executable, str(ADAPTER), "zellij", "restart"],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 3, result.stderr)
                target = json.loads(result.stdout)["targets"][0]
                self.assertFalse(target["ready"])
                self.assertEqual(target["reason"], "zellij-session-restoration-not-supported")
                self.assertFalse(target["session_replacement_supported"])
                self.assertEqual(target["sessions"], [])
        permissions = self.base / ("Library/Caches/org.Zellij-Contributors.Zellij/permissions.kdl"
                                   if sys.platform == "darwin" else "zellij-cache/zellij/permissions.kdl")
        grants = permissions.read_text()
        for plugin in ("lane-status.wasm", "pane-navigation.wasm", "command-prompt.wasm", "copy-hop.wasm"):
            self.assertIn(plugin, grants)
        self.assertIn("FullHdAccess", grants)
        permissions.write_text('"broken" {')
        result = subprocess.run([sys.executable, str(ADAPTER), "zellij", "restart"],
                                env=env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("left unchanged", result.stderr)
        self.assertEqual(result.stdout, "", "Activation ran after permission setup failed")
        self.assertEqual(permissions.read_text(), '"broken" {')

    def test_octo_staging_preserves_legacy_cli_and_requires_native_activation(self):
        (self.checkout / "package.json").write_text(json.dumps({"engines": {"bun": ">=1.4.4"}}))
        binary = self.base / ".local/bin/bun"
        binary.parent.mkdir(parents=True)
        log = self.base / "bun-args"
        binary.write_text(f'#!{sys.executable}\n'
                          'import json, os, pathlib, sys\n'
                          'if sys.argv[1:]==["--version"]: print("1.10.0");sys.exit(0)\n'
                          f'with open({str(log)!r}, "a") as out: out.write(json.dumps(sys.argv[1:]) + "\\n")\n'
                          'if "lifecycle" in sys.argv:\n'
                          ' if sys.argv[-1]=="artifact": print(json.dumps({"expected_identity":"managed-fixture"}))\n'
                          ' elif os.environ.get("PROJECT_UPDATE_OPERATION_DIR"):\n'
                          '  operation=pathlib.Path(os.environ["PROJECT_UPDATE_OPERATION_DIR"])\n'
                          '  observed=operation/"octo-observed.json"\n'
                          '  value=json.loads((observed if observed.exists() else operation/"octo-manager-inventory.json").read_text())\n'
                          '  if sys.argv[-1]=="restore":\n'
                          '   value["targets"][0].pop("checkpoint",None);value["targets"][0]["ready"]=True\n'
                          '   observed.write_text(json.dumps(value))\n'
                          '  print(json.dumps(value))\n'
                          'if "scripts/install-local.ts" in sys.argv:\n'
                          ' if "--stage-only" in sys.argv:\n'
                          '  import shutil, subprocess\n'
                          '  revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()\n'
                          '  release=(pathlib.Path(os.environ["HOME"])/".local/share/octo-manager/releases"/revision).resolve()\n'
                          '  (release/"dist").mkdir(parents=True,exist_ok=True)\n'
                          '  (release/"dist/cli.js").write_text("fixture")\n'
                          '  (release/"release.json").write_text(json.dumps({"revision":revision}))\n'
                          '  shutil.copyfile("package.json",release/"package.json")\n'
                          '  print(json.dumps({"schema_version":1,"staged":True,"promoted":False,"release_path":str(release),"revision":revision,"expected_identity":"managed-fixture","bun_requirement":">=1.4.4","platform":"darwin","architecture":"arm64"}));sys.exit(0)\n'
                          ' if os.environ.get("OCTO_NATIVE_REFUSAL"):\n'
                          '  print(json.dumps({"incomplete_activation":True,"reason":"native-service-owner-differs"}));sys.exit(3)\n'
                          ' print(json.dumps({"started":False,"manualCommand":"foreground"}))\n')
        binary.chmod(0o755)
        env = {**self.env, "PATH": str(binary.parent) + os.pathsep + self.env["PATH"]}
        def invoke(action):
            return subprocess.run([sys.executable, str(ADAPTER), "octo-manager", action],
                                  cwd=self.checkout, env=env, text=True, capture_output=True)
        self.assertEqual(invoke("restart").returncode, 1)
        self.assertFalse(log.exists())
        metadata = self.base / ".local/share/octo-manager/current/release.json"
        metadata.parent.mkdir(parents=True)
        metadata.write_text(json.dumps({"revision": "legacy-v1"}))
        legacy_cli = metadata.parent / "dist/cli.js"
        legacy_cli.parent.mkdir()
        legacy_cli.write_text("working legacy CLI")
        before = {path: path.read_bytes() for path in (metadata, legacy_cli)}
        result = invoke("build")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(calls[:2],
                         [["install", "--frozen-lockfile", "--ignore-scripts"], ["scripts/install-local.ts", "--stage-only"]])
        selected = json.loads((self.base / ".local/state/dotfiles/project-update/selected-octo-manager.json").read_text())
        self.assertFalse(selected["promoted"])
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertEqual(Path(calls[2][0]), Path(selected["release_path"]) / "dist/cli.js")
        result = invoke("restart")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("detached update checkpoint", json.loads(result.stdout)["targets"][0]["reason"])
        self.assertEqual(len(log.read_text().splitlines()), 5)  # staged artifact/inventory only; no service mutation
        operation = self.base / "octo-operation"
        operation.mkdir(mode=0o700)
        run_id = "11111111-2222-4333-8444-555555555555"
        target = {"target": "local", "expected_identity": "managed-fixture",
                  "running_identity": "old-image", "ready": False,
                  "process": {"pid": 123, "start_identity": "original-start",
                              "native_id": "original-native", "owner_verified": True}, "sessions": [],
                  "checkpoint": {"state": "confirmed", "run_id": run_id}}
        (operation / "octo-manager-inventory.json").write_text(json.dumps({"schema_version": 1, "targets": [target]}))
        (operation / "octo-manager-inventory.json").chmod(0o600)
        env.update(PROJECT_UPDATE_OPERATION_DIR=str(operation), PROJECT_UPDATE_RUN_ID=run_id,
                   OCTO_NATIVE_REFUSAL="1")
        result = invoke("restart")
        self.assertEqual(result.returncode, 3, result.stderr)
        refused = json.loads(result.stdout)["targets"][0]
        self.assertEqual(refused["reason"], "native-service-owner-differs")
        self.assertIn("do not repeat", refused["replacement_outcome"])
        env["PROJECT_UPDATE_RECOVER_ORIGINAL"] = "1"
        released = invoke("restore")
        self.assertEqual(released.returncode, 0, released.stderr)
        restored = json.loads(released.stdout)["targets"][0]
        self.assertTrue(restored["ready"])
        self.assertFalse(restored["selected_cli_ready"])
        self.assertEqual(restored["running_identity"], "old-image")
        self.assertEqual(restored["process"], target["process"])
        self.assertNotIn("checkpoint", restored)
        self.assertEqual(invoke("verify").returncode, 3,
                         "Releasing the original was incorrectly reported as selected-version completion")
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        env.pop("PROJECT_UPDATE_RECOVER_ORIGINAL")
        # A runnable host below the shared minimum cannot establish identity or issue a checkpoint.
        binary.write_text(binary.read_text().replace('print("1.10.0")', 'print("1.4.4")'))
        before = log.read_bytes()
        for action in ("verify", "checkpoint"):
            result = invoke(action)
            self.assertEqual(result.returncode, 3, result.stderr)
            unavailable = json.loads(result.stdout)["targets"][0]
            self.assertIsNone(unavailable["expected_identity"])
            self.assertIn("required-shared-runtime-unavailable", unavailable["reason"])
            if action == "checkpoint":
                self.assertEqual(unavailable["checkpoint"]["state"], "refused")
        self.assertEqual(log.read_bytes(), before, "An incompatible host received a native lifecycle request")

    def test_source_code_project_links_and_verifies_a_fresh_checkout(self):
        for name in ("source-code", "repo-bootstrap"):
            entry = self.source / "bin" / name
            entry.parent.mkdir(exist_ok=True)
            entry.write_text(f"#!/bin/sh\necho {name}\n")
            entry.chmod(0o755)
        registry = self.source / "ai/skills/source-code-versions.json"
        registry.parent.mkdir(parents=True)
        registry.write_text("{}\n")
        self.git(self.source, "add", "bin", "ai")
        self.git(self.source, "commit", "-m", "Package Source Code")
        self.git(self.source, "push")
        checkout = self.base / "fresh source code"
        adapter = ROOT / "scripts/install-source-code.py"
        self.config.write_text(f"""[projects.source-code]
path = {json.dumps(str(checkout))}
repository = {json.dumps(str(self.origin))}
branch = "trunk"
verify_remote = true
lifecycle = "stateless"
command = {json.dumps([sys.executable, str(adapter)])}
""")
        row, = self.invoke("update", "source-code")
        self.assertEqual(row["completed"], ["pull", "build", "inventory", "verify"])
        row, = self.invoke("status", "source-code")
        self.assertEqual(row["runtime"]["installed_revision"], self.git(self.source, "rev-parse", "HEAD"))
        commands = self.base / ".local/bin"
        for name in ("source-code", "repo-bootstrap"):
            self.assertEqual((commands / name).resolve(), (checkout / "bin" / name).resolve())
        (commands / "repo-bootstrap").unlink()
        row, = self.invoke("verify", "source-code", code=3)
        self.assertFalse(row["targets"][0]["ready"])

    def test_update_all_includes_registered_projects(self):
        machine = self.base / "machine.toml"
        env = {**self.env, "DOTFILES_CONFIG": str(machine)}
        workstation = {"zellij", "intent", "keylease", "studio", "source-code"}
        easypost = {"bedrock-router"}
        for sets, expected in (([], set()), (["studio"], {"studio"}), (["workstation"], workstation), (["easypost"], easypost),
                               (["workstation", "easypost"], workstation | easypost)):
            with self.subTest(sets=sets):
                machine.write_text(f"sets = {json.dumps(sets)}\n")
                result = subprocess.run([sys.executable, str(COMMAND), "update", "--all", "--dry-run"],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                plan = {row["project"]: row for row in json.loads(result.stdout)}
                self.assertEqual(set(plan), expected)
                for name, row in plan.items():
                    branch = "master" if name == "zellij" else "main"
                    self.assertEqual(row["branch"], branch, name)
                resolved = subprocess.run([sys.executable, str(ROOT / "scripts/dotfiles-config.py"), "--format", "json"],
                                          env=env, text=True, capture_output=True)
                self.assertEqual(resolved.returncode, 0, resolved.stderr)
                self.assertEqual(set(json.loads(resolved.stdout)["projects"]), expected)
                if "workstation" in sets:
                    terminal = plan["zellij"]
                    self.assertEqual(terminal["activation"], "deferred")
                    self.assertIn(terminal["steps"], (["pull", "inventory"], ["inventory"]))

    def test_replacement_adapter_needs_its_own_parallel_build_opt_in(self):
        machine = self.base / "machine.toml"
        common = 'sets = ["workstation"]\n[projects.studio]\npath = "~/src/custom-studio"\n'
        replacement = 'command = ["custom-studio-adapter"]\n'
        command = [sys.executable, str(ROOT / "scripts/dotfiles-config.py"), "--config", str(machine),
                   "--format", "json"]
        for fields, parallel in (("", True), (replacement, False),
                                 (replacement + "parallel_build = true\n", True)):
            with self.subTest(fields=fields):
                machine.write_text(common + fields)
                result = subprocess.run(command, env=self.env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                entry = json.loads(result.stdout)["projects"]["studio"]
                self.assertIs(entry.get("parallel_build", False), parallel)

    def test_paseo_opt_in_controls_project_selection(self):
        machine = self.base / "machine.toml"
        env = {**self.env, "DOTFILES_CONFIG": str(machine)}
        machine.write_text('sets = ["workstation", "firstmate-mobile"]\n')

        def invoke(*args):
            return subprocess.run([sys.executable, str(COMMAND), *args], env=env,
                                  text=True, capture_output=True)

        blocked = invoke("build", "paseo")
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertIn("project_updates.paseo = true", blocked.stderr)
        plan = invoke("update", "--all", "--dry-run")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertNotIn("paseo", {row["project"] for row in json.loads(plan.stdout)})

        with machine.open("a") as config:
            config.write("\n[project_updates]\npaseo = true\n")
        plan = invoke("update", "--all", "--dry-run")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertIn("paseo", {row["project"] for row in json.loads(plan.stdout)})
        resolved = subprocess.run([sys.executable, str(ROOT / "scripts/dotfiles-config.py"), "--format", "json"],
                                  env=env, text=True, capture_output=True)
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        config = json.loads(resolved.stdout)
        self.assertTrue(config["settings"]["project_updates.paseo"])
        self.assertIn("paseo", config["projects"])
        self.assertNotIn("paseo", {row["name"] for row in config["tools"]})
        private = self.base / "sets"
        private.mkdir()
        machine.write_text('sets = ["private-paseo"]\n[project_updates]\npaseo = true\n')
        for content in ("[project_updates]\npaseo = true\n", "[projects.paseo]\npath = 'checkout'\n"):
            (private / "private-paseo.toml").write_text(content)
            rejected = invoke("update", "--all", "--dry-run")
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("outside sets", rejected.stderr)
        machine.write_text("[tools]\npaseo = true\n")
        self.assertEqual(invoke("build", "paseo", "--dry-run").returncode, 0)
        with machine.open("a") as config:
            config.write("[project_updates]\npaseo = false\n")
        self.assertEqual(invoke("build", "paseo", "--dry-run").returncode, 2)
        with machine.open("a") as config:
            config.write('[projects.paseo]\npath = "~/src/retained-paseo"\n')
        self.assertEqual(json.loads(invoke("update", "--all", "--dry-run").stdout), [])


    def test_paseo_opt_in_allows_cloning_and_building_an_external_project(self):
        machine = self.base / "machine.toml"
        machine.write_text("[project_updates]\npaseo = true\n")
        self.env["DOTFILES_CONFIG"] = str(machine)
        checkout = self.base / "paseo projects/paseo-tasks"
        (self.source / "adapter.py").write_text(
            "import pathlib, sys\n"
            "assert sys.argv[1] == 'build'\n"
            "pathlib.Path('built').write_text('standalone project')\n"
        )
        self.git(self.source, "add", "adapter.py")
        self.git(self.source, "commit", "-m", "Project-owned adapter")
        self.git(self.source, "push")
        with machine.open("a") as config:
            config.write(
                f'[projects.paseo]\npath = {json.dumps(str(checkout))}\n'
                f'repository = {json.dumps(str(self.origin))}\n'
                'branch = "trunk"\nhydrate_checkout = false\n'
                'command = ["{python}", "adapter.py"]\n'
            )
        for action in ("pull", "build"):
            result = subprocess.run([sys.executable, str(COMMAND), action, "paseo"],
                                    env=self.env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual((checkout / "built").read_text(), "standalone project")

    def test_copydesk_skips_a_machine_with_neovim_disabled(self):
        machine = self.base / ".config/dotfiles/config.toml"
        machine.parent.mkdir(parents=True)
        configuration = ('sets = ["workstation"]\n\n[tools]\nneovim = false\n\n[projects.copydesk]\n'
                         f"path = {json.dumps(str(self.checkout))}\n"
                         f"command = {json.dumps([sys.executable, str(ROOT / 'scripts/project_update_copydesk.py')])}\n")
        machine.write_text(configuration)
        data = self.base / "editor-data"
        env = {**self.env, "XDG_DATA_HOME": str(data)}
        resolved = subprocess.run([sys.executable, str(ROOT / "scripts/dotfiles-config.py"), "--format", "json"],
                                  env=env, text=True, capture_output=True)
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        settings = json.loads(resolved.stdout)
        self.assertFalse(settings["settings"]["tools.neovim"])
        self.assertEqual(settings["projects"]["copydesk"]["path"], str(self.checkout))
        plan = subprocess.run([sys.executable, str(COMMAND), "build", "copydesk", "--dry-run"],
                              env=env, text=True, capture_output=True)
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertEqual(json.loads(plan.stdout)[0]["path"], str(self.checkout.resolve()))
        for action in ("build", "verify"):
            result = subprocess.run([sys.executable, str(COMMAND), action, "copydesk"],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[0]["outcome"], "ok")
        self.assertEqual(machine.read_text(), configuration)
        self.assertFalse(data.exists(), "Disabled Neovim still created editor data")

    def test_copydesk_uses_studio_runtime_with_https_and_ssh_origins(self):
        machine = self.base / "machine.toml"
        machine.write_text('sets = ["workstation"]\n\n[tools]\nneovim = true\n\n'
                           '[projects.copydesk]\npath = "~/src/studio"\n'
                           f"command = {json.dumps([sys.executable, str(ROOT / 'scripts/project_update_copydesk.py')])}\n")
        data = self.base / "editor-data"
        env = {**self.env, "DOTFILES_CONFIG": str(machine), "XDG_DATA_HOME": str(data)}
        source = self.base / "src/custom-studio"
        machine.write_text(machine.read_text().replace("~/src/studio", "~/src/custom-studio"))
        source.parent.mkdir()
        self.checkout.rename(source)
        runtime = source / "copydesk"
        (runtime / "lua").mkdir(parents=True)
        (runtime / "lua/copydesk.lua").write_text("return {}\n")
        (runtime / "copydesk_schema.json").write_text("{}\n")
        self.git(source, "add", "copydesk")
        self.git(source, "commit", "-m", "add collection Copydesk runtime")
        selected = self.git(source, "rev-parse", "HEAD")
        for origin in ("https://github.com/lanej/studio.git", "git@github.com:lanej/studio.git"):
            with self.subTest(origin=origin):
                self.git(source, "remote", "set-url", "origin", origin)
                for action in ("build", "verify"):
                    result = subprocess.run([sys.executable, str(COMMAND), action, "copydesk"],
                                            env=env, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual((data / "dotfiles/copydesk").resolve(), runtime.resolve())
                result = subprocess.run([sys.executable, str(COMMAND), "status", "copydesk"],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                status = json.loads(result.stdout)[0]["runtime"]
                self.assertEqual(status["selected_revision"], selected)
                self.assertEqual(status["installed_revision"], selected)
                self.assertEqual(Path(status["runtime"]).resolve(), runtime.resolve())

    def test_studio_pulls_registered_ssh_origin(self):
        self.git(self.checkout, "remote", "set-url", "origin", "git@github.com:lanej/studio.git")
        self.commit("second")
        self.git(self.source, "push", "origin", "trunk")
        transport = self.base / "ssh-fixture"
        transport.write_text('#!/bin/sh\nexec git upload-pack "$STUDIO_FIXTURE_REMOTE"\n')
        transport.chmod(0o755)
        self.env.pop("GIT_SSH_COMMAND", None)
        self.env.update(GIT_SSH=str(transport), GIT_SSH_VARIANT="simple", STUDIO_FIXTURE_REMOTE=str(self.origin))
        self.config.write_text(self.config.read_text().replace("[projects.fixture]", "[projects.studio]") +
                               'repository="https://github.com/lanej/studio.git"\nverify_remote=true\nbranch="trunk"\n')
        self.assertEqual(self.invoke("pull", "studio")[0]["completed"], ["pull"])
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.git(self.source, "rev-parse", "HEAD"))

    def test_studio_refuses_to_pull_an_unrelated_checkout(self):
        machine = self.base / "machine.toml"
        machine.write_text('sets = ["workstation"]\n')
        env = {**self.env, "DOTFILES_CONFIG": str(machine)}
        source = self.base / "src/studio"
        source.parent.mkdir()
        self.checkout.rename(source)
        before = self.git(source, "rev-parse", "HEAD")
        self.commit("second")
        self.git(self.source, "push", "origin", "trunk")
        for args in (("pull", "studio"), ("status", "studio", "--fetch")):
            result = subprocess.run([sys.executable, str(COMMAND), *args],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("does not match the registered repository URL", result.stdout + result.stderr)
        self.assertEqual(self.git(source, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(source, "rev-parse", "origin/trunk"), before)

    def test_dotfiles_install_clones_and_preserves_both_tools(self):
        self.git(self.source, "switch", "-c", "main")
        for project, directory in (("intent", "intent"), ("keylease", "1password-agent")):
            with self.subTest(project=project):
                fixture = (f"#!{sys.executable}\n"
                           "import hashlib, json, pathlib, sys\n"
                           f"project = {project!r}\n"
                           "if sys.argv[-1:] == ['artifact']:\n"
                           " print(json.dumps({'expected_identity':'build:fixture-'+project,'sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()}))\n"
                           "elif sys.argv[-1:] == ['profiles']: print('[]')\n"
                           "else: sys.exit('unsupported fixture command')\n")
                (self.source / "payload").write_text(fixture)
                (self.source / ".gitignore").write_text("bin/\n")
                (self.source / "Makefile").write_text(
                    "install:\n\tmkdir -p bin $(PREFIX)/bin\n"
                    f"\tcp payload bin/{project}\n\tcp bin/{project} $(PREFIX)/bin/{project}\n\tchmod +x bin/{project} $(PREFIX)/bin/{project}\n")
                self.git(self.source, "add", ".")
                self.git(self.source, "commit", "-m", project)
                self.git(self.source, "push", "-u", "origin", "main")
                env = {**self.env, "GIT_CONFIG_COUNT": "1",
                       "GIT_CONFIG_KEY_0": f"url.{self.origin}.insteadOf",
                       "GIT_CONFIG_VALUE_0": f"https://github.com/lanej/{project}.git"}
                def install():
                    return subprocess.run([sys.executable, str(ROOT / "scripts/install-approval-cli.py"), project],
                                          env=env, text=True, capture_output=True)
                result = install()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                checkout = self.base / "src" / directory
                self.assertEqual(self.git(checkout, "symbolic-ref", "--short", "HEAD"), "main")
                head = self.git(checkout, "rev-parse", "HEAD")
                self.git(self.source, "commit", "--allow-empty", "-m", "new remote source")
                self.git(self.source, "push")
                self.assertEqual(install().returncode, 0)
                self.assertEqual(self.git(checkout, "rev-parse", "HEAD"), head)
                if project == "keylease":
                    disabled = subprocess.run([sys.executable, str(ROOT / "scripts/install-approval-cli.py"), project],
                                              env={**env, "CGO_ENABLED": "0"}, text=True, capture_output=True)
                    self.assertNotEqual(disabled.returncode, 0)
                    self.assertIn("CGO_ENABLED=1", disabled.stdout + disabled.stderr)
                valuable = checkout / "active-state"
                valuable.write_text("preserve")
                self.assertNotEqual(install().returncode, 0)
                self.assertEqual(valuable.read_text(), "preserve")
                self.assertEqual((self.base / ".local/bin" / project).read_text(), fixture)

    def test_approval_install_retries_refuse_tag_in_place_of_branch(self):
        self.git(self.source, "tag", "main")
        self.git(self.source, "push", "origin", "refs/tags/main")
        env = {**self.env, "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": f"url.{self.origin}.insteadOf",
               "GIT_CONFIG_VALUE_0": "https://github.com/lanej/intent.git"}
        for _ in range(2):
            result = subprocess.run([sys.executable, str(ROOT / "scripts/install-approval-cli.py"), "intent"],
                                    env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("switch to branch main before building", result.stderr)
            self.assertNotIn("intent: build", result.stderr)

    def test_studio_collection_routes_component_targets_through_one_project(self):
        adapter = importlib.import_module("studio-collection-update")
        registry = ROOT / "config/sets/studio.toml"
        from dotfiles_project_config import load_projects

        projects = load_projects(registry)
        studio = projects["studio"]
        self.assertEqual(studio["command"], [
            sys.executable, str(ROOT / "scripts/studio-collection-update.py"), "--source", str(studio["path"]),
        ])
        self.assertTrue(projects["studio"]["pull_sources"])
        self.assertTrue({"octo-manager", "copydesk", "worktree-manager", "producer", "indie"}.isdisjoint(projects))
        for component in adapter.INSTALL_COMPONENTS:
            (self.checkout / component).mkdir()

        def component_result(_, component, action, __, target):
            self.assertIn(action, ("inventory", "restart"))
            if action == "restart":
                self.assertEqual((component, target), ("publisher", "local"))
            return (3 if action == "restart" else 0), {
                "schema_version": 1, "targets": [{
                    "target": "local", "expected_identity": component,
                    "running_identity": None, "ready": False, "process": None, "sessions": [],
                }],
            }

        with patch.object(adapter, "invoke", side_effect=component_result) as invoked, \
             patch.dict(os.environ, {"PROJECT_UPDATE_TARGET": ""}):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(adapter.main("inventory", self.checkout), 0)
            self.assertEqual([target["target"] for target in json.loads(output.getvalue())["targets"]],
                             ["local" if component == "indie" else f"{component}/local"
                              for component in adapter.INSTALL_COMPONENTS])
            invoked.reset_mock()
            output = io.StringIO()
            with patch.dict(os.environ, {"PROJECT_UPDATE_TARGET": "publisher/local"}), redirect_stdout(output):
                self.assertEqual(adapter.main("restart", self.checkout), 3)
            self.assertEqual(invoked.call_count, 1)
            self.assertEqual(json.loads(output.getvalue())["targets"][0]["target"], "publisher/local")

    def test_studio_collection_uses_registered_checkout_from_another_checkout(self):
        for source in (self.checkout, self.source):
            for component in ("stagehand", "publisher", "indie", "producer", "copydesk"):
                (source / component).mkdir()
            (source / "producer/identity").write_text(source.name)
            self.git(source, "add", "producer")
            self.git(source, "commit", "-m", "Identify Producer source")
        selected = self.git(self.checkout, "rev-parse", "HEAD:producer")
        machine = self.base / "machine.toml"
        machine.write_text(
            'sets = ["studio"]\n[projects.studio]\nbranch = "trunk"\n'
            f'path = {json.dumps(str(self.checkout))}\n'
        )
        command = [sys.executable, str(ROOT / "scripts/studio-collection-update.py"), "status"]
        env = {**self.env, "DOTFILES_CONFIG": str(machine), "PROJECT_UPDATE_TARGET": "producer/local",
               "STUDIO_COLLECTION_DIR": str(self.source)}
        result = subprocess.check_output(command, cwd=self.source, env=env, text=True)
        self.assertEqual(json.loads(result)["components"]["producer"]["selected_revision"], selected)
        result = subprocess.check_output([*command, "--source", str(self.source)],
                                         cwd=self.checkout, env=env, text=True)
        other = self.git(self.source, "rev-parse", "HEAD:producer")
        self.assertEqual(json.loads(result)["components"]["producer"]["selected_revision"], other)
        registry = self.base / "standalone.toml"
        registry.write_text(
            '[projects.studio]\nbranch = "trunk"\n'
            f'path = {json.dumps(str(self.source))}\n'
            'command = ["{python}", "{dotfiles}/scripts/studio-collection-update.py"]\n'
        )
        result = subprocess.check_output(
            [sys.executable, str(COMMAND), "--config", str(registry), "status", "studio", "--format", "json"],
            cwd=self.checkout, env=env, text=True,
        )
        self.assertEqual(json.loads(result)[0]["runtime"]["components"]["producer"]["selected_revision"], other)
        result = subprocess.run([*command, "--source", "."], cwd=self.source, env=env,
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Studio checkout path must be absolute", result.stderr)
        machine.write_text('sets = ["studio"]\n[projects.studio]\npath = "source"\n')
        result = subprocess.run(command, cwd=self.base, env=env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires an absolute checkout path", result.stderr)

    def test_studio_collection_binds_publisher_replacement_to_frozen_process(self):
        adapter = importlib.import_module("studio-collection-update")
        from project_update_operations import read_json, write_json

        operation = self.base / "operation"
        operation.mkdir(mode=0o700)
        observed = {"target": "publisher/local", "expected_identity": "publisher-build",
                    "running_identity": "old-build", "process": {"pid": 123}, "scheduler_paused": False}
        write_json(operation / "studio-inventory.json",
                   {"schema_version": 1, "targets": [{"target": "local"}, observed]})

        def restart(command, **kwargs):
            self.assertEqual(command[-2:], ["octo-manager", "restart"])
            self.assertEqual(kwargs["env"]["PROJECT_UPDATE_TARGET"], "local")
            inventory = read_json(operation / "octo-manager-inventory.json")
            self.assertEqual(inventory, {"schema_version": 1, "targets": [{**observed, "target": "local"}]})
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(inventory))

        with patch.object(adapter.subprocess, "run", side_effect=restart):
            code, evidence = adapter.invoke(
                self.checkout, "publisher", "restart", {"PROJECT_UPDATE_OPERATION_DIR": str(operation)}, "local"
            )
        self.assertEqual(code, 0)
        self.assertEqual(evidence["targets"][0]["process"], observed["process"])

    def test_studio_collection_build_installs_full_selection_and_seeds_indie(self):
        adapter = importlib.import_module("studio-collection-update")
        config = self.base / ".config/studio/config.toml"
        machine = self.base / "machine.toml"
        machine.write_text('sets = ["studio"]\n')
        for component in (*adapter.INSTALL_COMPONENTS, "one-sheet"):
            (self.checkout / component).mkdir()
        stagehand = self.checkout / "stagehand/VERSION"
        stagehand.write_text("0.1.0\n")
        (self.checkout / "one-sheet/Cargo.toml").touch()
        (self.checkout / "indie/config.example.toml").write_text("[integrations.publisher]\n[ integrations.oneSheet ]\n")
        components = []

        def install(_, component, action, env, target):
            self.assertEqual((action, target), ("build", None))
            if component == "indie" and not config.exists():
                self.assertEqual(env["STUDIO_CONFIG"], str(config))
            components.append(component)
            return 0, None

        expected_config = {"integrations": {
            name: {"enabled": True} for name in ("neovim", "zellij", "publisher", "worktrees", "oneSheet")
        }}
        env = {**self.env, "DOTFILES_CONFIG": str(machine)}
        env.pop("STUDIO_CONFIG", None)
        env.pop("PROJECT_UPDATE_TARGET", None)
        command = ["cargo", "install", "--locked", "--path", str(self.checkout / "one-sheet"),
                   "--root", str(self.base / ".local")]
        real_run = subprocess.run
        fail_cargo = True

        def run(args, **kwargs):
            if args != command:
                return real_run(args, **kwargs)
            if fail_cargo:
                raise subprocess.CalledProcessError(1, command)

        with patch.dict(os.environ, env, clear=True), \
             patch.object(adapter, "invoke", side_effect=install), patch.object(adapter.subprocess, "run", side_effect=run):
            with self.assertRaisesRegex(ValueError, "project-update pull studio"):
                adapter.main("build", self.checkout)
            self.assertEqual(components, [])
            version = tomllib.loads((ROOT / "bootstrap/tools.toml").read_text())["tools"]["stagehand"]["version"]
            stagehand.write_text(version + "\n")
            with self.assertRaises(subprocess.CalledProcessError):
                adapter.main("build", self.checkout)
            self.assertFalse(config.exists())
            fail_cargo = False
            components.clear()
            self.assertEqual(adapter.main("build", self.checkout), 0)
            self.assertEqual(components, ["stagehand", "publisher", "indie", "producer", "copydesk"])
            self.assertEqual(tomllib.loads(config.read_text()), expected_config)
            config.write_text("[integrations.publisher]\nenabled = false\n")
            self.assertEqual(adapter.main("build", self.checkout), 0)
            self.assertEqual(config.read_text(), "[integrations.publisher]\nenabled = false\n")

    def test_studio_collection_initializes_only_a_fresh_publisher(self):
        adapter = importlib.import_module("studio-collection-update")
        binary = self.base / ".local/bin/publisher"

        def install(command, **kwargs):
            self.assertEqual(command[1:], ["scripts/install-local.ts", "--home", str(self.base), "--codex"])
            self.assertEqual(kwargs["cwd"], self.checkout / "publisher")
            binary.parent.mkdir(parents=True)
            binary.write_text("publisher")
            return subprocess.CompletedProcess(command, 0)

        with patch.object(adapter.Path, "home", return_value=self.base), \
             patch.object(adapter, "ensure_runtime", return_value=self.base / "bun"), \
             patch.object(adapter.subprocess, "run", side_effect=install) as run_install:
            adapter.initialize_publisher(self.checkout)
            adapter.initialize_publisher(self.checkout)
        self.assertEqual(run_install.call_count, 1)

    def test_publisher_staging_accepts_current_and_existing_release_stores(self):
        activation = importlib.import_module("service-project-activation")
        os.makedirs(self.base / ".local/share")
        with patch.object(activation.Path, "home", return_value=self.base):
            for name in ("octo-manager", "publisher"):
                store = self.base / ".local/share" / name
                release = store / "releases" / "fixture"
                release.mkdir(parents=True)
                (release / "release.json").write_text('{"revision": "fixture"}')
                receipt = {"schema_version": 1, "staged": True, "promoted": False,
                           "release_path": str(release), "revision": "fixture", "expected_identity": "fixture"}
                self.assertEqual(activation.validate_selection(receipt)["release_path"], str(release.resolve()))
                self.assertEqual(activation.publisher_store(self.base), store)
                current = store / "current"
                current.symlink_to(release)
                observed = subprocess.check_output(
                    [sys.executable, str(ADAPTER), "octo-manager", "status"], env=self.env, text=True,
                )
                self.assertEqual(json.loads(observed)["installed"], {"revision": "fixture"})

    def test_studio_bootstrap_installs_selected_source_with_shared_runtime(self):
        self.git(self.source, "switch", "-c", "main")
        (self.source / "package.json").write_text(json.dumps({"engines": {"bun": ">=1.4.5"}}))
        (self.source / "scripts").mkdir()
        (self.source / "scripts/lifecycle.mjs").write_text("// Controlled Studio boundary\n")
        self.git(self.source, "add", ".")
        self.git(self.source, "commit", "-m", "Studio fixture")
        self.git(self.source, "push", "-u", "origin", "main")
        runtime = self.base / ".local/bin/bun"
        runtime.parent.mkdir(parents=True)
        calls = self.base / "studio-calls"
        runtime.write_text(f"#!{sys.executable}\n" + f'''import json, os, sys
from pathlib import Path
args=sys.argv[1:]
if args == ["--version"]:
    print("1.10.0"); sys.exit(0)
assert args[0] == "scripts/lifecycle.mjs", args
with open({str(calls)!r}, "a") as out: out.write(json.dumps([str(Path.cwd()), *args])+"\\n")
if args[1] == "build":
    if Path("fail-build").exists(): sys.exit(12)
    installed=Path.home()/".local/bin/indie"
    installed.parent.mkdir(parents=True,exist_ok=True)
    installed.write_text("installed Indie")
elif args[1] == "status": print(json.dumps({{"installed":True,"running_revision":None}}))
elif args[1] in ("inventory", "verify", "checkpoint"):
    target={{"target":"fixture","expected_identity":"fixture-bundle","running_identity":None,"ready":False,"process":None,"sessions":[],"reason":"legacy-studio-checkpoint-unavailable"}}
    if args[1] == "checkpoint":
        target["checkpoint"]={{"state":"refused","run_id":os.environ.get("PROJECT_UPDATE_RUN_ID")}}
    print(json.dumps({{"schema_version":1,"targets":[target]}}))
    if args[1] != "inventory": sys.exit(3)
elif args[1] == "restart": sys.exit(3)
else: raise AssertionError(args)
''')
        runtime.chmod(0o755)
        env = {**self.env, "PATH": str(runtime.parent) + os.pathsep + self.env["PATH"], "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": f"url.{self.origin}.insteadOf",
               "GIT_CONFIG_VALUE_0": "https://github.com/lanej/studio.git"}
        script = '''source "$1"
install_config_runtime() { :; }
load_dotfiles_config() { DOTFILES_TOOLS=studio; DOTFILES_INSTALL_PLAN=$'studio\\tstudio\\tstudio\\t-'; }
install_dependencies
'''
        def install():
            return subprocess.run(["bash", "-c", script, "test", str(ROOT / "bootstrap.sh")],
                                  env=env, text=True, capture_output=True, timeout=20)
        source=(self.base/"src/studio").resolve()
        self.config.write_text(
            f'[projects.studio]\npath = {json.dumps(str(source))}\n'
            'repository = "https://github.com/lanej/studio.git"\nbranch = "main"\n'
            f'command = {json.dumps([sys.executable, str(ROOT / "scripts/install-studio.py")])}\n')
        env["DOTFILES_CONFIG"] = str(self.config)
        first=install()
        self.assertEqual(first.returncode, 0, first.stdout+first.stderr)
        self.config.write_text(
            f'[projects.studio]\npath = {json.dumps(str(source))}\n'
            f'command = {json.dumps([sys.executable, str(ROOT / "scripts/install-studio.py")])}\n')
        studio_command = [sys.executable, str(COMMAND), "--config", str(self.config)]
        self.assertEqual((self.base/".local/bin/indie").read_text(),"installed Indie")
        declaration = self.base / ".config/dotfiles/runtime-requirements.d/indie.json"
        self.assertEqual(json.loads(declaration.read_text())["engines"], {"bun": ">=1.4.5"})
        self.assertFalse((self.base / ".local/share/studio/runtime").exists())
        selected=self.git(source,"rev-parse","HEAD")
        self.commit("new upstream")
        self.git(self.source,"push")
        (source/"local-work").write_text("preserve")
        again=install()
        self.assertEqual(again.returncode,0,again.stdout+again.stderr)
        self.assertEqual(self.git(source,"rev-parse","HEAD"),selected)
        self.assertEqual((source/"local-work").read_text(),"preserve")
        self.assertEqual([json.loads(line) for line in calls.read_text().splitlines()],
                         [[str(source),"scripts/lifecycle.mjs","build"]]*2)
        status=subprocess.run([*studio_command,"status","studio"],env=env,text=True,capture_output=True)
        self.assertEqual(status.returncode,0,status.stderr)
        self.assertTrue(json.loads(status.stdout)[0]["runtime"]["installed"])
        restart=subprocess.run([*studio_command,"restart","studio"],env=env,text=True,capture_output=True)
        self.assertEqual(restart.returncode,3,restart.stderr + "\n" + restart.stdout)
        (source/"fail-build").touch()
        failed=install()
        self.assertNotEqual(failed.returncode,0)
        self.assertEqual((self.base/".local/bin/indie").read_text(),"installed Indie")
        self.git(source,"remote","set-url","origin","https://github.com/example/unrelated.git")
        before=calls.read_bytes()
        runtime.rename(runtime.with_name("retained-bun"))
        unexpected=self.base/"unexpected-download"
        curl=self.base/"fixture-bin/curl"
        curl.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nPath({str(unexpected)!r}).touch()\nraise SystemExit(99)\n")
        curl.chmod(0o755)
        for action in ("build", "status", "restart"):
            rejected=subprocess.run([*studio_command,action,"studio"],env=env,text=True,capture_output=True)
            self.assertEqual(rejected.returncode,1,rejected.stderr)
            self.assertIn("Preserve unrecognized Studio checkout",rejected.stdout+rejected.stderr)
        self.assertEqual(calls.read_bytes(),before)
        self.assertFalse(unexpected.exists())

    def test_approval_projects_install_and_preserve_active_sessions(self):
        make = self.base / "tools/make"
        make.parent.mkdir()
        log = self.base / "native-installs"
        fixture = (f"#!{sys.executable}\n"
                   "import hashlib, json, pathlib, sys\n"
                   "project = pathlib.Path(__file__).name\n"
                   "action = sys.argv[-1]\n"
                   "if action == 'artifact':\n"
                   " print(json.dumps({'expected_identity':'build:fixture-'+project,'sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()}))\n"
                   "elif action == 'profiles': print('[]')\n"
                   "elif action == 'backends': print('[\"mock\"]')\n"
                   "else: sys.exit('legacy fixture has no activation control')\n")
        make.write_text(f"#!{sys.executable}\n"
                        "import json, os, pathlib, sys\n"
                        f"with open({str(log)!r}, 'a') as out: out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                        "project = pathlib.Path('selected-project').read_text()\n"
                        "prefix = pathlib.Path(sys.argv[2].split('=', 1)[1])\n"
                        "built = pathlib.Path('bin') / project\n"
                        "built.parent.mkdir(exist_ok=True)\n"
                        f"built.write_text({fixture!r})\n"
                        "built.chmod(0o755)\n"
                        "installed = prefix / 'bin' / project\n"
                        "installed.parent.mkdir(parents=True, exist_ok=True)\n"
                        "installed.write_bytes(built.read_bytes())\n"
                        "installed.chmod(0o755)\n"
                        "if os.environ.get('APPROVAL_REPLACEMENT_MARKER'): pathlib.Path(os.environ['APPROVAL_REPLACEMENT_MARKER']).write_text(str(installed))\n")
        make.chmod(0o755)
        (self.checkout / ".gitignore").write_text("bin/\n")
        (self.checkout / "selected-project").write_text("intent")
        self.git(self.checkout, "add", ".gitignore", "selected-project")
        self.git(self.checkout, "commit", "-m", "Native build fixture")
        env = {**self.env, "PATH": str(make.parent) + os.pathsep + self.env["PATH"]}
        for project in ("intent", "keylease"):
            with self.subTest(project=project):
                (self.checkout / "selected-project").write_text(project)
                self.git(self.checkout, "add", "selected-project")
                self.git(self.checkout, "commit", "--allow-empty", "-m", project)
                def invoke(action):
                    return subprocess.run([sys.executable, str(ADAPTER), project, action],
                                          cwd=self.checkout, env=env, text=True, capture_output=True)
                self.assertIsNone(json.loads(invoke("status").stdout)["installed_revision"])
                self.assertEqual(invoke("restart").returncode, 3)
                valuable = self.checkout / "active-session-state"
                valuable.write_text("preserve")
                self.assertEqual(invoke("build").returncode, 1)
                self.assertEqual(valuable.read_text(), "preserve")
                valuable.unlink()
                result = invoke("build")
                self.assertEqual(result.returncode, 0, result.stderr)
                revision = self.git(self.checkout, "rev-parse", "HEAD")
                status = json.loads(invoke("status").stdout)
                self.assertEqual(status["installed_revision"], revision)
                self.assertIsNone(status["running_revision"])
                self.assertEqual(invoke("restart").returncode, 3)
                self.git(self.checkout, "commit", "--allow-empty", "-m", "advance source")
                self.assertEqual(json.loads(invoke("status").stdout)["installed_revision"], revision)
                self.assertEqual(invoke("restart").returncode, 3)
                installed = self.base / ".local/bin" / project
                installed.write_text("replaced externally")
                self.assertIsNone(json.loads(invoke("status").stdout)["installed_revision"])
                self.assertEqual(invoke("clean").returncode, 1)
        self.assertEqual([json.loads(line) for line in log.read_text().splitlines()],
                         [["install", f"PREFIX={self.base / '.local'}"]] * 2)
        # Another installer replaces the file after verification, while the
        # adapter checks that source did not move before publishing its receipt.
        marker = self.base / "replace-after-verification"
        real_git = shutil.which("git")
        git = make.parent / "git"
        git.write_text(f"#!{sys.executable}\n"
                       "import os, pathlib, sys\n"
                       f"marker = pathlib.Path({str(marker)!r})\n"
                       "if sys.argv[1:] == ['rev-parse', 'HEAD'] and marker.exists():\n"
                       " pathlib.Path(marker.read_text()).write_text('foreign replacement')\n"
                       " marker.unlink()\n"
                       f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n")
        git.chmod(0o755)
        env["APPROVAL_REPLACEMENT_MARKER"] = str(marker)
        result = invoke("build")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(json.loads(invoke("status").stdout)["installed_revision"])

    def test_router_preserves_settings_and_requires_staged_binary(self):
        go = self.base / "tools/go"
        go.parent.mkdir()
        log = self.base / "router-actions"
        installer = (f"#!{sys.executable}\n"
                     "import json, os, pathlib, shutil, sys\n"
                     "if sys.argv[1:]==['lifecycle','identity']:\n"
                     " print(json.dumps({'identity':'build:fixture'}));sys.exit(0)\n"
                     "if sys.argv[1]=='lifecycle':\n"
                     " operation=os.environ.get('PROJECT_UPDATE_OPERATION_DIR')\n"
                     " if operation:\n"
                     "  value=json.loads((pathlib.Path(operation)/'bedrock-router-inventory.json').read_text())\n"
                     "  if (pathlib.Path(os.environ['HOME'])/'router-native-running').exists(): value['targets'][0].update(running_identity='build:fixture',ready=True)\n"
                     "  print(json.dumps(value));sys.exit(0)\n"
                     " sys.exit(3)\n"
                     "if os.environ.get('ROUTER_NATIVE_REFUSAL') and '--no-start' not in sys.argv:\n"
                     " print('Registered router owner differs',file=sys.stderr);sys.exit(3)\n"
                     f"with open({str(log)!r}, 'a') as out: out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                     "installed = pathlib.Path(os.environ.get('CODEX_HOME') or pathlib.Path(os.environ['HOME']) / '.codex') / 'bedrock-router/bedrock-router'\n"
                     "installed.parent.mkdir(parents=True, exist_ok=True)\n"
                     "shutil.copyfile(__file__, installed)\n"
                     "installed.chmod(0o700)\n"
                     "if '--no-start' not in sys.argv: (pathlib.Path(os.environ['HOME'])/'router-native-running').touch()\n"
                     "print('Installed Bedrock router. Original Codex config: fixture')\n")
        go.write_text(f"#!{sys.executable}\nimport pathlib, sys\np = pathlib.Path(sys.argv[sys.argv.index('-o') + 1])\np.write_text({installer!r})\np.chmod(0o755)\n")
        go.chmod(0o755)
        builder = self.checkout / "scripts/build-lifecycle.py"
        builder.parent.mkdir()
        builder.write_text("import hashlib, json, pathlib, sys\n"
                           f"p=pathlib.Path(sys.argv[sys.argv.index('--output')+1]);p.write_text({installer!r});p.chmod(0o755)\n"
                           "manifest=pathlib.Path(sys.argv[sys.argv.index('--manifest')+1])\n"
                           "manifest.write_text(json.dumps({'expected_identity':'build:fixture','sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))\n")
        self.git(self.checkout, "add", "scripts/build-lifecycle.py")
        self.git(self.checkout, "commit", "-m", "Native builder fixture")
        codex_home = self.base / "custom-codex"
        env = {**self.env, "CODEX_HOME": str(codex_home), "PATH": str(go.parent) + os.pathsep + self.env["PATH"]}
        def invoke(action):
            return subprocess.run([sys.executable, str(ADAPTER), "bedrock-router", action],
                                  cwd=self.checkout, env=env, text=True, capture_output=True)
        self.assertEqual(invoke("restart").returncode, 1)
        self.assertFalse(log.exists())
        result = invoke("build")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = invoke("restart")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("detached update checkpoint", json.loads(result.stdout)["targets"][0]["reason"])
        staged, = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(staged, ["install", "--config", str(self.checkout.resolve() / "config.json"),
                                  "--keep-env", "--preserve-mcp", "--no-start"])
        operation = self.base / "router-operation"
        operation.mkdir(mode=0o700)
        target = {"target": "local", "expected_identity": "build:fixture",
                  "running_identity": "build:previous", "ready": False, "process": None, "sessions": [],
                  "checkpoint": {"state": "confirmed", "run_id": "11111111-2222-4333-8444-555555555555"}}
        (operation / "bedrock-router-inventory.json").write_text(json.dumps({"schema_version": 1, "targets": [target]}))
        (operation / "bedrock-router-inventory.json").chmod(0o600)
        env.update(PROJECT_UPDATE_OPERATION_DIR=str(operation),
                   PROJECT_UPDATE_RUN_ID=target["checkpoint"]["run_id"], ROUTER_NATIVE_REFUSAL="1")
        refused = invoke("restart")
        self.assertEqual(refused.returncode, 3, refused.stderr)
        refused_target = json.loads(refused.stdout)["targets"][0]
        self.assertIn("Registered router owner differs", refused_target["reason"])
        self.assertIn("do not repeat", refused_target["replacement_outcome"])
        env.pop("ROUTER_NATIVE_REFUSAL")
        successful = invoke("restart")
        self.assertEqual(successful.returncode, 0, successful.stderr)
        self.assertTrue(json.loads(successful.stdout)["targets"][0]["ready"])
        for name in ("PROJECT_UPDATE_OPERATION_DIR", "PROJECT_UPDATE_RUN_ID", "ROUTER_NATIVE_REFUSAL"):
            env.pop(name, None)
        installed = codex_home / "bedrock-router/bedrock-router"
        config = installed.parent / "config.json"
        config.write_text('{"port":18088}\n')
        self.assertEqual(invoke("build").returncode, 0)
        custom = json.loads(log.read_text().splitlines()[-1])
        self.assertEqual(custom[custom.index("--config") + 1], str(config))
        self.assertEqual(config.read_text(), '{"port":18088}\n')
        revision = self.git(self.checkout, "rev-parse", "HEAD")
        self.assertEqual(json.loads(invoke("status").stdout)["installed_revision"], revision)
        self.git(self.checkout, "commit", "--allow-empty", "-m", "next source revision")
        advanced = json.loads(invoke("status").stdout)
        self.assertEqual(advanced["installed_revision"], revision)
        self.assertNotEqual(revision, self.git(self.checkout, "rev-parse", "HEAD"))
        self.assertEqual(advanced["installed_binary"], str(installed))
        self.assertEqual(invoke("restart").returncode, 1)
        self.git(self.checkout, "checkout", "--detach", revision)
        installed.write_text("different binary")
        self.assertIsNone(json.loads(invoke("status").stdout)["installed_revision"])
        self.assertEqual(invoke("restart").returncode, 1)
        self.assertEqual(len(log.read_text().splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
