"""Preserve child-command evidence in installer diagnostics."""

import shlex
import subprocess


def describe_error(error):
    if not isinstance(error, subprocess.CalledProcessError):
        return str(error)
    command = shlex.join(map(str, error.cmd)) if isinstance(error.cmd, (list, tuple)) else str(error.cmd)
    details = [f"command failed (exit {error.returncode}): {command}"]
    for label, output in (("stdout", error.stdout), ("stderr", error.stderr)):
        if output:
            if isinstance(output, bytes):
                output = output.decode(errors="replace")
            details.append(f"{label}:\n{output.rstrip()}")
    return "\n".join(details)
