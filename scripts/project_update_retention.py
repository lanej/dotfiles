"""Retire only operations with no outstanding native recovery obligations."""

from contextlib import nullcontext
import os
import shutil
import sys
import tempfile
import time
import uuid

from project_update_activation import IncompleteActivation, evidence, live_checkpoint, verified
from project_update_operations import (HISTORY_SECONDS, history_root, interrupted_result, maintenance_lock,
                                       private_directory, read_json, state_root, state_root_path, write_json)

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


def refused_checkpoint(attempt, run_id):
    response = attempt.get("response", {}).get("targets", [])
    return (attempt.get("state") == "observed" and attempt.get("action") == "checkpoint"
            and attempt.get("exit_code") == 3 and len(response) == 1
            and response[0].get("target") == attempt.get("target")
            and response[0].get("checkpoint", {}).get("state") == "refused"
            and response[0]["checkpoint"].get("run_id") == run_id)


def recorded_targets(values):
    try:
        return evidence({"schema_version": 1, "targets": values})
    except (IncompleteActivation, KeyError, TypeError, AttributeError):
        return []


def settled_targets(directory, name, row):
    # Recheck the recorded evidence, including legacy results whose verification
    # did not explicitly require release of a live checkpoint.
    final = {value["target"] for value in recorded_targets(row.get("targets", []))
             if verified([value])[0]}
    settled = {value["target"] for value in row.get("target_results", [])
               if (value.get("phase") == "verified" and value["target"] in final)
               or value.get("recovered_original") is True}
    reconciled = directory / f"{name}-reconciled.json"
    if reconciled.is_file():
        values = recorded_targets(read_json(reconciled)["targets"])
        settled.update(value["target"] for value in values
                       if not live_checkpoint(value) and value["ready"] is True
                       and (value.get("recovered_original") is True or verified([value])[0]))
    return settled


def retirement_result(directory):
    """Return the diagnostic result only when every issued effect is settled.

    Missing/invalid recovery metadata is not proof of safety. A known interrupted
    preflight with no native mutation is safe, without a successful exit code.
    """
    private_directory(directory, create=False)
    intent = read_json(directory / "intent.json")
    result_path = directory / "result.json"
    result = read_json(result_path) if result_path.exists() else interrupted_result(directory)
    if type(result["exit_code"]) is not int or not isinstance(result["results"], list):
        raise ValueError("Invalid operation result")
    rows = {row["project"]: row for row in result["results"]}
    if (not rows or len(rows) != len(result["results"])
            or not set(intent["names"]) <= rows.keys() or not rows.keys() <= intent["projects"].keys()):
        raise ValueError("Operation result does not cover its selection")
    settled = {name: settled_targets(directory, name, row) for name, row in rows.items()}
    journal = directory / "evidence"
    effects = set()
    if journal.exists():
        private_directory(journal, create=False)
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
            if target not in settled[name] and not refused_checkpoint(attempt, directory.name):
                return None
    for name, row in rows.items():
        for target in row.get("target_results", []):
            if MUTATIONS.intersection(target.get("completed", [])) and (name, target["target"]) not in effects:
                return None
    # Do not follow or remove unfamiliar symlinked entries during migration.
    if any(path.is_symlink() for path in directory.rglob("*")):
        return None
    # Checkpoint files without a journaled mutation indicate missing evidence.
    checkpoints = directory / "checkpoints"
    if checkpoints.exists() and any(checkpoints.iterdir()) and not effects:
        return None
    return result


def archive(directory, result, completed, *, keep_history):
    """Publish a private diagnostic copy before removing the settled state.

    State and cache may be on different filesystems. The state copy remains
    authoritative until the diagnostic copy is complete.
    """
    if keep_history:
        history = private_directory(history_root())
        destination = history / directory.name
        with tempfile.TemporaryDirectory(prefix=".archive-", dir=history) as temporary:
            staging = private_directory(os.path.join(temporary, directory.name))
            shutil.copytree(directory, staging, dirs_exist_ok=True)
            for row in result["results"]:
                row["recovery_path"] = str(destination)
            write_json(staging / "result.json", result)
            if destination.exists() or destination.is_symlink():
                private_directory(destination, create=False)
                shutil.rmtree(destination)
            os.utime(staging, (completed, completed))
            staging.rename(destination)
    # Atomically remove the run from the recovery namespace first. A crash
    # during recursive deletion cannot leave a half-deleted pending operation.
    retired = directory.with_name(f".retired-{directory.name}")
    directory.rename(retired)
    shutil.rmtree(retired)


def entry(path, action, reason):
    return {"path": str(path), "action": action, "reason": reason}


def error_entry(path, error):
    print(f"project-update: retaining {path.name}: {error}", file=sys.stderr)
    return entry(path, "error", str(error))


def retire(directory, *, current, dry_run, cutoff, projected):
    try:
        private_directory(directory, create=False)
        # A live coordinator owns its journal; reconciliation owns its
        # observations. Never classify either while it is being mutated.
        coordinator_lock = (nullcontext() if directory == current
                            else maintenance_lock(directory / "coordinator.lock", dry_run=dry_run))
        with coordinator_lock:
            with maintenance_lock(directory / "reconciliation.lock", dry_run=dry_run):
                result = retirement_result(directory)
                if result is None:
                    return entry(directory, "keep", "unresolved-or-unproven-recovery")
                result_path = directory / "result.json"
                completed = (result_path if result_path.exists() else directory / "progress.json").stat().st_mtime
                keep_history = completed >= cutoff
                if dry_run and keep_history:
                    history = history_root()
                    if history.exists() or history.is_symlink():
                        private_directory(history, create=False)
                    destination = history / directory.name
                    if destination.exists() or destination.is_symlink():
                        private_directory(destination, create=False)
                    projected[destination] = completed
                if not dry_run:
                    archive(directory, result, completed, keep_history=keep_history)
                return entry(directory, "archive" if keep_history else "remove",
                             "settled" if keep_history else "settled-diagnostics-expired")
    except BlockingIOError:
        return entry(directory, "keep", "active-coordinator-or-reconciliation")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return error_entry(directory, error)


def remove_directory(path, reason, *, dry_run, projected=False):
    try:
        if not projected:
            private_directory(path, create=False)
        if not dry_run:
            shutil.rmtree(path)
        return entry(path, "remove", reason)
    except (OSError, ValueError) as error:
        return error_entry(path, error)


def maintain_history(current=None, *, dry_run=False):
    """Observe or apply retention under the catalog lock.

    The current coordinator already holds its own run lock. A dry run only
    probes existing locks, and projects the cache after the planned archives.
    """
    root = state_root_path() if dry_run else state_root()
    rows = []
    projected = {}
    cutoff = time.time() - HISTORY_SECONDS
    if root.exists() or root.is_symlink():
        private_directory(root, create=False)
        for path in sorted(root.glob(".retired-*")):
            name = path.name.removeprefix(".retired-")
            try:
                if str(uuid.UUID(name)) != name:
                    continue
            except ValueError:
                continue
            rows.append(remove_directory(path, "interrupted-retirement", dry_run=dry_run))
        for directory in sorted(operation_directories(root)):
            rows.append(retire(directory, current=current, dry_run=dry_run, cutoff=cutoff,
                               projected=projected))

    history = history_root()
    entries = {}
    if history.exists() or history.is_symlink():
        try:
            private_directory(history, create=False)
            # All archive writers use the catalog lock; staging directories
            # therefore belong to interrupted copies, never a live writer.
            for staging in sorted(history.glob(".archive-*")):
                rows.append(remove_directory(staging, "interrupted-archive", dry_run=dry_run))
            for path in operation_directories(history):
                entries[path] = path.stat().st_mtime
        except (OSError, ValueError) as error:
            rows.append(error_entry(history, error))
            return rows
    entries.update(projected)
    for index, (path, completed) in enumerate(sorted(entries.items(), key=lambda item: (item[1], item[0]), reverse=True)):
        if completed < cutoff or index >= HISTORY_LIMIT:
            reason = "diagnostics-expired" if completed < cutoff else "history-limit"
            rows.append(remove_directory(path, reason, dry_run=dry_run, projected=path in projected))
    return rows
