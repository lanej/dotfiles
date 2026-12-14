#!/usr/bin/env python3
"""Exercise submission rewriting and preservation through the hook entrypoint."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOOK = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "bin/codex-publisher-submit"


def main():
    with tempfile.TemporaryDirectory(prefix="octo-hook-") as folder:
        home = Path(folder)
        (home / ".codex").mkdir()
        binary = home / ".local/bin/publisher"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
        binary.chmod(0o755)
        env = {**os.environ, "HOME": str(home), "CODEX_HOME": str(home / ".codex")}
        hooks = home / ".codex/hooks.json"
        existing = {"matcher": "Bash", "hooks": [{"type": "command", "command": "my-hook", "timeout": 3}], "custom": True}
        peer = {"type": "command", "command": "other-hook"}
        legacy = {"matcher": "Bash", "hooks": [{"type": "command", "command": '\"$HOME/.files/bin/codex-octo-submit\"'}, peer], "custom": "retained"}
        survivor = {**legacy, "hooks": [peer]}
        hooks.write_text(json.dumps({"hooks": {"PreToolUse": [existing, legacy]}, "custom": {"preserve": True}}))
        def run(args, data=None):
            result = subprocess.run(["python3", str(HOOK), *args], input=None if data is None else json.dumps(data), text=True, capture_output=True, env=env, timeout=10)
            assert result.returncode == 0, result.stderr
            return result.stdout
        run(["--install"])
        installed = hooks.read_bytes()
        run(["--install"])
        assert hooks.read_bytes() == installed
        document = json.loads(installed)
        assert document["hooks"]["PreToolUse"][0] == existing
        assert document["hooks"]["PreToolUse"][1] == survivor
        assert "codex-octo-submit" not in hooks.read_text(), hooks.read_text()
        assert document["custom"] == {"preserve": True}
        event = {"hook_event_name": "PreToolUse", "session_id": "session-123", "cwd": str(home), "tool_use_id": "call-456", "tool_input": {"command": "gh pr create --title 'fix: preserve spaces' --body 'Observed outcome.' --draft", "timeout_ms": 1000}}
        # Global hooks leave unconfigured repositories alone, including malformed publication commands.
        assert run([], event) == ""
        subprocess.run(["git", "init", "-q", str(home)], check=True)
        assert run([], event) == ""
        (home / ".octo").mkdir()
        (home / ".octo/pr-contract.json").write_text('{"schemaVersion":1,"template":".github/pull_request_template.md"}')
        output = json.loads(run([], event))["hookSpecificOutput"]
        assert output["permissionDecision"] == "allow"
        changed = output["updatedInput"]
        assert changed["timeout_ms"] == 1000
        command = shlex.split(changed["command"])
        received = subprocess.check_output(command, text=True).splitlines()
        assert received == ["pr", "publish", "--title", "fix: preserve spaces", "--body", "Observed outcome.", "--draft", "--thread-id", "session-123", "--cwd", str(home), "--endpoint", "local", "--request-id", "session-123:call-456"]
        # Canonical Publisher contracts enroll the same hook after legacy migration.
        (home / ".octo").rename(home / ".publisher")
        assert json.loads(run([], event))["hookSpecificOutput"] == output
        def response(command):
            event["tool_input"]["command"] = command
            text = run([],event)
            return json.loads(text)["hookSpecificOutput"] if text else None
        heredoc = "cat <<'TEXT'\nit's fine\nTEXT\n"
        assert response(heredoc) is None
        actual = subprocess.run(["bash", "-c", heredoc], capture_output=True, text=True, check=True)
        assert actual.stdout == "it's fine\n"
        assert response("gh pr create --body 'unterminated")["permissionDecision"] == "deny"
        assert response("git status --short") is None
        assert response("echo gh pr create") is None
        assert response("gh-pr-create-from --check description.md")["permissionDecision"] == "deny"
        assert response("gh pr create --fill")["permissionDecision"] == "deny"
        assert response("cd repo && gh pr create --title a --body b")["permissionDecision"] == "deny"
        assert response("gh pr create --title '$TITLE' --body body")["permissionDecision"] == "deny"
        assert response("publisher submit-pr --intent-file intent.json --thread-id stale --cwd /stale")["permissionDecision"] == "deny"
        assert response("publisher submit-pr --title done --body body --thread-id stale --cwd /stale")["permissionDecision"] == "allow"
        grouped = response("publisher pr publish --title done --body body --track --thread-id stale --cwd /stale")
        forwarded = shlex.split(grouped["updatedInput"]["command"])
        assert forwarded[1:3] == ["pr", "publish"]
        assert "--track" in forwarded and "stale" not in forwarded and "/stale" not in forwarded
        selected = response("publisher pr publish --title done --body body")
        assert shlex.split(selected["updatedInput"]["command"])[0] == str(binary)
        retired = response("gh-pr-create-from description.md --base main")
        assert retired["permissionDecision"] == "deny"
        assert "publisher pr publish" in retired["permissionDecisionReason"]
        assert response("/old/bin/gh-pr-create-from description.md")["permissionDecision"] == "deny"
        assert response("echo gh-pr-create-from") is None
        run(["--uninstall"])
        removed = hooks.read_bytes()
        run(["--uninstall"])
        assert hooks.read_bytes() == removed
        document = json.loads(removed)
        assert document["hooks"]["PreToolUse"] == [existing, survivor]
        assert document["custom"] == {"preserve": True}
        binary.unlink()
        assert response("gh pr create --title a --body b")["permissionDecision"] == "deny"
    print("Codex Publisher submission hook: passed")


if __name__ == "__main__":
    main()
