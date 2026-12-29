"""Retire only operations with no outstanding native recovery obligations."""

import os
import shutil
import sys
import tempfile
import time
import uuid

from project_update_operations import (HISTORY_SECONDS, acquire, history_root, interrupted_result, private_directory,
                                       read_json, state_root, write_json)

HISTORY_LIMIT = 10
MUTATIONS = {"checkpoint", "restart", "restore"}


def operation_directories(root):
    for path in root.iterdir():
        try:
            if str(uuid.UUID(path.name)) != path.name:
                continue
        except ValueError:
            continue
        if path.is_dir() and not path.is_symlink():
            yield path


def refused_checkpoint(attempt):
    response = attempt.get("response", {}).get("targets", [])
    return (attempt.get("state") == "observed" and attempt.get("action") == "checkpoint"
            and response and all(value.get("checkpoint", {}).get("state") == "refused"
                                 for value in response))


def settled_targets(directory, name, row):
    settled = {value["target"] for value in row.get("target_results", [])
               if value.get("phase") == "verified" or value.get("recovered_original") is True}
    reconciled = directory / f"{name}-reconciled.json"
    if reconciled.is_file():
        settled.update(value["target"] for value in read_json(reconciled)["targets"])
    return settled


def retirement_result(directory):
    """Return the diagnostic result only when every issued effect is settled.

    Missing/invalid recovery metadata is not proof of safety. A known interrupted
    preflight with no native mutation is safe, without a successful exit code.
    """
    private_directory(directory)
    intent = read_json(directory / "intent.json")
    result_path = directory / "result.json"
    result = read_json(result_path) if result_path.exists() else interrupted_result(directory)
    if type(result["exit_code"]) is not int or not isinstance(result["results"], list):
        raise ValueError("Invalid operation result")
    rows = {row["project"]: row for row in result["results"]}
    if not rows or not set(intent["names"]) <= rows.keys() or not rows.keys() <= intent["projects"].keys():
        raise ValueError("Operation result does not cover its selection")
    settled = {name: settled_targets(directory, name, row) for name, row in rows.items()}
    journal = directory / "evidence"
    effects = set()
    if journal.exists():
        private_directory(journal)
        for path in journal.iterdir():
            attempt = read_json(path)
            action = attempt["action"]
            if action not in MUTATIONS:
                if action not in ("inventory", "verify"):
                    raise ValueError("Unknown native action")
                continue
            name, target = attempt["project"], attempt["target"]
            if name not in rows or not isinstance(target, str):
                return None
            effects.add((name, target))
            if target not in settled[name] and not refused_checkpoint(attempt):
                return None
    for name, row in rows.items():
        for target in row.get("target_results", []):
            if MUTATIONS.intersection(target.get("completed", [])) and (name, target["target"]) not in effects:
                return None
    # Checkpoint files without a journaled mutation indicate missing evidence.
    checkpoints = directory / "checkpoints"
    if checkpoints.exists() and any(checkpoints.iterdir()) and not effects:
        return None
    # Do not follow or remove unfamiliar symlinked entries during migration.
    if any(path.is_symlink() for path in directory.rglob("*")):
        return None
    return result


def archive(directory, result):
    """Publish a private diagnostic copy before removing the settled state.

    State and cache may be on different filesystems. The state copy remains
    authoritative until the diagnostic copy is complete.
    """
    history = private_directory(history_root())
    destination = history / directory.name
    result_path = directory / "result.json"
    completed = (result_path if result_path.exists() else directory / "progress.json").stat().st_mtime
    with tempfile.TemporaryDirectory(prefix=".archive-", dir=history) as temporary:
        staging = private_directory(os.path.join(temporary, directory.name))
        shutil.copytree(directory, staging, dirs_exist_ok=True)
        for row in result["results"]:
            row["recovery_path"] = str(destination)
        write_json(staging / "result.json", result)
        if destination.exists():
            private_directory(destination)
            shutil.rmtree(destination)
        os.utime(staging, (completed, completed))
        staging.rename(destination)
    # Atomically remove the run from the recovery namespace first. A crash
    # during recursive deletion cannot leave a half-deleted pending operation.
    retired = directory.with_name(f".retired-{directory.name}")
    directory.rename(retired)
    shutil.rmtree(retired)


def retire(directory):
    try:
        result = retirement_result(directory)
        if result is not None:
            archive(directory, result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"project-update: retaining {directory.name}: {error}", file=sys.stderr)


def maintain_history(current=None):
    """Called under the catalog lock; current's coordinator lock is already held."""
    root = state_root()
    for path in root.glob(".retired-*"):
        try:
            if str(uuid.UUID(path.name.removeprefix(".retired-"))) == path.name.removeprefix(".retired-"):
                private_directory(path)
                shutil.rmtree(path)
        except (OSError, ValueError) as error:
            print(f"project-update: retired-state cleanup deferred: {error}", file=sys.stderr)
    for directory in operation_directories(root):
        if directory == current:
            retire(directory)
            continue
        try:
            private_directory(directory)
            with acquire(directory / "coordinator.lock"):
                retire(directory)
        except BlockingIOError:
            continue
        except (OSError, ValueError) as error:
            print(f"project-update: retaining {directory.name}: {error}", file=sys.stderr)

    history = history_root()
    if not history.exists():
        return
    try:
        private_directory(history)
        # All archive writers use the catalog lock; leftover staging dirs
        # therefore belong to interrupted copies, never a live writer.
        for staging in history.glob(".archive-*"):
            private_directory(staging)
            shutil.rmtree(staging)
        entries = sorted(operation_directories(history), key=lambda path: path.stat().st_mtime,
                         reverse=True)
        for index, path in enumerate(entries):
            if index >= HISTORY_LIMIT or time.time() - path.stat().st_mtime > HISTORY_SECONDS:
                private_directory(path)
                shutil.rmtree(path)
    except (OSError, ValueError) as error:
        print(f"project-update: history cleanup deferred: {error}", file=sys.stderr)
