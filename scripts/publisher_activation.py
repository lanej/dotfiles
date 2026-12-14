"""Activate an installer's exact staged Publisher release through Project Update."""

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

from installer_errors import describe_error


def activate(source, home, receipt, env):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(source)],
        input=json.dumps(receipt), text=True, stdout=subprocess.PIPE, check=True,
        env={**env, "HOME": str(home), "DOTFILES_PUBLISHER_CONFIGURE_CODEX": "1"},
    )
    return result.stdout.strip()


def main():
    from project_update_runner import detached

    source = Path(sys.argv[1]).resolve()
    receipt = json.load(sys.stdin)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if not isinstance(receipt, dict) or receipt.get("revision") != revision:
        raise ValueError("Publisher staging receipt differs from the selected source revision")
    service = importlib.import_module("service-project-activation")
    service.record_selection(receipt)
    project = {"name": "octo-manager", "path": source, "lifecycle": "service",
               "force_restart": os.environ.get("DOTFILES_PUBLISHER_FORCE_RESTART") == "1", "command": [
        sys.executable, str(Path(__file__).with_name("project-lifecycle.py")), "octo-manager",
    ]}
    result, directory = detached("restart", ["octo-manager"], {"octo-manager": project}, False, 1)
    if result["exit_code"]:
        reason = next((row.get("reason") or row.get("error") for row in result["results"]
                       if row.get("outcome") != "ok"), "activation unconfirmed")
        print(f"Publisher activation incomplete: {reason}. "
              f"Inspect recovery details with project-update wait {directory.name}.", file=sys.stderr)
        return result["exit_code"]
    print(json.dumps({**result, "recovery_path": str(directory)}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Publisher checkpointed activation: {describe_error(error)}")
