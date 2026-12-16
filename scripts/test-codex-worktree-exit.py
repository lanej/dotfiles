#!/usr/bin/env python3
"""Verify SessionEnd keeps lease bookkeeping separate from archive pruning."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="cx-exit-") as name:
        folder = Path(name).resolve()
        home = folder / "codex"
        home.mkdir()
        config = home / "hooks.json"
        original = {"hooks": {"SessionEnd": [{"matcher": "existing", "hooks": [
            {"type": "command", "command": "existing-hook", "timeout": 1},
        ]}]}, "custom": "preserve"}
        config.write_text(json.dumps(original))
        hook = folder / "codex-worktree-exit-hook"
        shutil.copyfile(ROOT / "bin/codex-worktree-exit-hook", hook)
        event_file = folder / "lease-event"
        (folder / "agent-worktree").write_text(
            "import json, os\n"
            "from pathlib import Path\n"
            "def codex_end(event):\n"
            "    Path(os.environ['LEASE_EVENT_FILE']).write_text(json.dumps(event))\n"
            "    return False\n"
        )
        prune_called = folder / "prune-called"
        worktree = folder / "stagehand"
        worktree.write_text('#!/bin/sh\ntouch "$PRUNE_CALLED"\n')
        worktree.chmod(0o755)
        env = {
            **os.environ,
            "CODEX_HOME": str(home),
            "LEASE_EVENT_FILE": str(event_file),
            "PRUNE_CALLED": str(prune_called),
            "PATH": str(folder) + os.pathsep + os.environ["PATH"],
        }
        for _ in range(2):
            subprocess.run([sys.executable, str(hook), "--install"],
                           env=env, check=True, timeout=3)
        installed = json.loads(config.read_text())
        assert installed["custom"] == original["custom"]
        groups = installed["hooks"]["SessionEnd"]
        assert groups[:-1] == original["hooks"]["SessionEnd"]
        command = groups[-1]["hooks"][0]["command"]
        session = {"hook_event_name": "SessionEnd", "reason": "other",
                   "session_id": "fixture", "cwd": str(folder)}
        subprocess.run(["/bin/sh", "-c", command], input=json.dumps(session),
                       text=True, env=env, check=True, timeout=3)
        assert json.loads(event_file.read_text()) == session
        assert not prune_called.exists(), "SessionEnd invoked worktree prune"
        assert not (home / "log/worktree-exit.jsonl").exists(), "SessionEnd scheduled a cleanup worker"

    print("PASS: SessionEnd forwards the lease event and leaves pruning to archive handling.")


if __name__ == "__main__":
    main()
