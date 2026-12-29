"""Run project updates and coordinate activation and recovery."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

from dotfiles_project_config import SEMVER, STUDIO_REPOSITORY_URLS, clone_project
from project_update_activation import (IncompleteActivation, empty_restore, native, original_restored,
                                       reconcile_sessions, verified)
from project_update_operations import (acquire, catalog_lock, private_directory,
                                      read_json, state_root, wait_result, write_json)
from project_update_output import terminal_progress
from project_update_retention import maintain_history, operation_directories, refused_checkpoint, settled_targets

LAUNCHER = Path(__file__).resolve().parents[1] / "bin/project-update"


def run(args, cwd, capture=False, log=None):
    result = subprocess.run(args, cwd=cwd, text=True, check=True,
                            stdout=subprocess.PIPE if capture else (sys.stderr if log is None else log),
                            stderr=subprocess.PIPE if capture else (None if log is None else subprocess.STDOUT))
    return result.stdout.strip() if capture else ""


def git(path, *args):
    return run(["git", "-C", str(path), *args], path, capture=True)


def result_code(results):
    return 1 if any(row["outcome"] == "failed" for row in results) else (
        3 if any(row["outcome"] != "ok" for row in results) else 0)


def failure(row, error):
    pending = isinstance(error, (IncompleteActivation, subprocess.TimeoutExpired))
    row.update(outcome="incomplete" if pending else "failed",
               reason="checkpoint-or-effect-outcome-unknown" if isinstance(error, subprocess.TimeoutExpired) else str(error))
    row["error"] = row["reason"]
    if isinstance(error, IncompleteActivation) and error.targets is not None:
        row["targets"] = error.targets
    if isinstance(error, subprocess.CalledProcessError) and error.stderr:
        row["error"] += ": " + error.stderr.strip()[-2000:]


def ordered(names, projects):
    """Respect prerequisites within the service/consumer/terminal ordering."""
    result, visiting = [], set()
    rank = {"stateless": 0, "service": 1, "consumer": 2, "terminal": 3}
    def visit(name):
        if name in visiting:
            raise ValueError(f"Activation dependency cycle at {name}")
        if name in result:
            return
        visiting.add(name)
        for dependency in projects[name].get("depends_on", []):
            if dependency not in projects:
                raise ValueError(f"{name}: unknown prerequisite {dependency}")
            if dependency in names:
                visit(dependency)
        visiting.remove(name)
        result.append(name)
    for name in sorted(names, key=lambda name: rank[projects[name].get("lifecycle", "service")]):
        visit(name)
    return result


def affected_projects(names, projects):
    affected = list(names)
    while True:
        consumers = [name for name, project in projects.items() if name not in affected
                     and any(dependency in affected for dependency in project.get("depends_on", []))]
        terminal_owners = [dependency for name in affected
                           if projects[name].get("lifecycle") == "terminal"
                           and not projects[name].get("activation_deferred")
                           for dependency in projects[name].get("depends_on", [])
                           if dependency not in affected and projects[dependency].get("lifecycle") == "consumer"]
        additions = list(dict.fromkeys([*consumers, *terminal_owners]))
        if not additions:
            return affected
        affected.extend(additions)


def reconcile_previous(name, project, directory):
    """Reconcile issued effects without holding a global lock during native IO."""
    blockers = {}
    for previous in operation_directories(state_root()):
        if previous == directory:
            continue
        try:
            private_directory(previous, create=False)
            # Filter immutable intent before acquiring the per-operation lock,
            # so an unrelated project can progress during remote recovery.
            if not (previous / "intent.json").is_file():
                continue
            owner = read_json(previous / "intent.json").get("projects", {}).get(name)
            if owner is None or Path(owner["path"]) != project["path"]:
                continue
            # Shared readers pin the operation without blocking independent
            # projects reconciling different targets. Checkout locks serialize
            # reconciliations of the same project. Retirement takes exclusive.
            with acquire(previous / "reconciliation.lock", blocking=True, shared=True):
                if not (previous / "intent.json").is_file():
                    continue
                reconcile_operation(previous, name, project, directory, blockers)
        except FileNotFoundError:
            if previous.exists():
                raise
    return blockers


def reconcile_operation(previous, name, project, directory, blockers):
    intent = read_json(previous / "intent.json")
    owner = intent.get("projects", {}).get(name)
    if owner is None or Path(owner["path"]) != project["path"]:
        return
    state_path = previous / ("result.json" if (previous / "result.json").exists() else "progress.json")
    if not state_path.exists() and not (previous / "evidence").exists():
        # The coordinator has not begun native work yet.
        return
    state = read_json(state_path)
    row = next((value for value in state["results"] if value["project"] == name), None)
    if row is None:
        return
    settled = settled_targets(previous, name, row)
    reconciled = previous / f"{name}-reconciled.json"
    journal = previous / "evidence"
    unresolved, restart_requested = set(), set()
    observed_restores = {}
    if journal.is_dir():
        for path in journal.iterdir():
            attempt = read_json(path)
            if attempt.get("project") != name or attempt.get("action") not in ("checkpoint", "restart", "restore"):
                continue
            target = attempt.get("target")
            if attempt.get("action") == "restart":
                restart_requested.add(target)
            if attempt.get("action") == "restore":
                observed_restores.setdefault(target, []).append(attempt)
            if target in settled:
                continue
            if refused_checkpoint(attempt, previous.name):
                continue
            unresolved.add(target)
    if not unresolved:
        return
    frozen_path = previous / f"{name}-inventory.json"
    if not frozen_path.is_file():
        blockers[None] = f"previous-update-outcome-unknown: {previous.name}"
        return
    before = read_json(frozen_path)["targets"]
    restoration_path = previous / "restoration-plan.json"
    if restoration_path.is_file():
        before = read_json(restoration_path).get(name, {"targets": before})["targets"]
    if not before:
        blockers[None] = f"previous-update-outcome-unknown: {previous.name}"
        return
    missing = unresolved - {value["target"] for value in before}
    for target in missing - {None}:
        blockers[None] = f"previous-update-outcome-unknown: {previous.name}: {target}"
    observed = []
    phases = {value["target"]: value.get("phase") for value in row.get("target_results", [])}
    for target in before:
        if None not in unresolved and target["target"] not in unresolved:
            continue
        try:
            # The adapter already restored an empty checkpoint. A newer
            # selected installation cannot invalidate the observed result.
            attempts = observed_restores.get(target["target"], [])
            restore = attempts[0] if len(attempts) == 1 else {}
            restored = restore.get("response", {}).get("targets", [])
            if (None not in unresolved and target["target"] not in restart_requested
                    and restore.get("state") == "observed" and restore.get("exit_code") == 0
                    and len(restored) == 1 and empty_restore(target, restored[0], previous.name)):
                observed.append({**restored[0], "recovered_original": True})
                continue
            after = native({**project, "target": target["target"]}, "inventory", directory)
            try:
                reconcile_sessions([target], after, restored=True)
                complete, reason = verified(after)
                if not complete:
                    raise IncompleteActivation(reason, after)
            except IncompleteActivation:
                if (phases.get(target["target"]) != "original-restoration-requested"
                        or None in restart_requested or target["target"] in restart_requested
                        or len(after) != 1 or after[0]["target"] != target["target"]):
                    raise
                original_restored(target, after[0], previous.name)
                after[0]["recovered_original"] = True
            observed.extend(after)
        except (OSError, ValueError, IncompleteActivation, subprocess.SubprocessError) as error:
            blockers[target["target"]] = f"previous-update-not-restored: {previous.name}: {error}"
    if observed:
        old = read_json(reconciled)["targets"] if reconciled.is_file() else []
        combined = {target["target"]: target for target in [*old, *observed]}
        write_json(reconciled, {"targets": list(combined.values()), "observed_by": directory.name})


def activate(names, projects, rows, directory, save):
    from project_update_coordinator import activate_targets
    activate_targets(names, projects, rows, directory, save, ordered(names, projects), failure)


def shared_git_directory(path):
    if not path.is_dir():
        return None
    try:
        return Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    except (OSError, subprocess.CalledProcessError):
        return None


def linked_worktree(path):
    if not (path / ".git").is_file() or (common := shared_git_directory(path)) is None:
        return False
    try:
        return common != Path(git(path, "rev-parse", "--absolute-git-dir")).resolve()
    except (OSError, subprocess.CalledProcessError):
        return False


def stage_batches(step, names, projects, git_directories, jobs):
    """Schedule independent checkouts and keep unclassified adapter effects exclusive."""
    pending = list(names)
    while pending:
        batch = []
        for name in pending:
            project = projects[name]
            if step == "build" and any(dep in pending for dep in project.get("depends_on", [])):
                continue
            exclusive = (jobs == 1 or (step == "pull" and project.get("pull_sources"))
                         or (step == "build" and not (project.get("parallel_build") or project.get("build_deferred"))))
            if exclusive:
                if not batch:
                    batch.append(name)
                break
            path = project["path"]
            for other in batch:
                candidate = projects[other]["path"]
                common = git_directories[path]
                if (path == candidate or path in candidate.parents or candidate in path.parents
                        or (common is not None and common == git_directories[candidate])):
                    break
            else:
                batch.append(name)
            if len(batch) == jobs:
                break
        if not batch:
            raise ValueError("Unable to schedule project build prerequisites")
        yield batch
        pending = [name for name in pending if name not in batch]


def execute_step(step, project, row, fetch, pulled, log=None):
    path, name = project["path"], row["project"]
    deferred = step in ("pull", "build") and project.get(f"{step}_deferred")
    try:
        if step == "pull":
            ensure_checkout(path, project, log)
        if not path.is_dir():
            raise ValueError(f"Checkout not found: {path}")
        if deferred:
            row["staging"] = "deferred"
            return
        if log is None:
            print(f"{name}: {step}", file=sys.stderr, flush=True)
        if step == "status":
            row.update(status(path, project, fetch))
        elif step == "verify":
            row["targets"] = native(project, "verify")
            complete, reason = verified(row["targets"])
            if not complete:
                raise IncompleteActivation(reason)
        elif step == "pull":
            # A batch contains at most one worker for each checkout.
            key = (path, project.get("remote"), project.get("branch"))
            if key not in pulled:
                try:
                    pull(path, project)
                    pulled[key] = None
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    pulled[key] = error
            if pulled[key] is not None:
                raise pulled[key]
            if project.get("pull_sources", False):
                run([*project["command"], "pull"], path, log=log)
        else:
            run([*project["command"], step], path, log=log)
        row["completed"].append(step)
    except (OSError, ValueError, IncompleteActivation, subprocess.SubprocessError) as error:
        failure(row, error)
        if isinstance(error, subprocess.CalledProcessError):
            row["failed_step"] = step
            row["step_exit_code"] = error.returncode
        if log is not None:
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                log.write(error.stderr.encode("utf-8", errors="replace"))
                log.flush()
            detail = Path(log.name).name if isinstance(log.name, str) else "grouped stderr"
            row["error"] += f" (see {detail})"
            if isinstance(log.name, str):
                row["step_log"] = detail


def prepare_projects(action, names, projects, *, select_all, restart_zellij):
    if action in ("update", "restart"):
        for name, project in projects.items():
            project["activation_deferred"] = (
                not project.get("automatic_restart", True)
                and not (name == "zellij" and restart_zellij))
            project["build_deferred"] = (
                select_all and name == "zellij" and project["activation_deferred"])
            project["pull_deferred"] = (
                action == "update" and project["build_deferred"] and linked_worktree(project["path"]))
        if restart_zellij and "zellij" not in affected_projects(names, projects):
            raise ValueError("--restart-zellij requires Zellij in the affected selection")
    ordered(names, projects)


def preview(action, names, projects):
    activation_steps = ["inventory", "checkpoint", "restart", "restore", "verify"]
    steps = {
        "update": ["pull", "build", *activation_steps],
        "restart": activation_steps,
    }.get(action, [action])
    plan = []
    for name in names:
        project = projects[name]
        row = {"project": name, "path": str(project["path"]), "steps": steps.copy()}
        if project.get("activation_deferred"):
            row["steps"] = ["inventory"]
            if action == "update":
                stage_steps = [step for step in ("pull", "build") if not project.get(f"{step}_deferred")]
                row["steps"] = [*stage_steps, *row["steps"]]
            row["activation"] = "deferred"
        for field in ("version", "branch"):
            if field in project:
                row[field] = project[field]
        row["command"] = project["command"]
        plan.append(row)
    return plan


def execute(action, names, projects, fetch=False, directory=None, jobs=1):
    rows = {name: {"project": name, "completed": [], "outcome": "ok"} for name in names}
    affected = affected_projects(names, projects) if action in ("update", "restart") else names
    for name in affected:
        if name not in rows:
            rows[name] = {"project": name, "completed": [], "outcome": "ok",
                          "participation": "dependent-recovery"}
        if "version" in projects[name]:
            rows[name]["version"] = projects[name]["version"]
    if directory is not None:
        for row in rows.values():
            row.update(run_id=directory.name, recovery_path=str(directory))
    active_steps = {}

    def save():
        if directory is not None:
            write_json(directory / "progress.json", {"results": list(rows.values()), "active_steps": active_steps})
    save()
    pulled = {}
    with ExitStack() as locks:
        if action not in ("status", "verify") or fetch:
            cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "dotfiles/project-update"
            cache.mkdir(parents=True, exist_ok=True)
            paths = {projects[name]["path"] for name in affected}
            git_directories = {path: shared_git_directory(path) for path in paths}
            for path in sorted(paths | {common for common in git_directories.values() if common is not None}):
                key = hashlib.sha256(os.fsencode(path)).hexdigest()
                locks.enter_context(acquire(cache / f"{key}.lock", private=False))
        if directory is not None:
            with catalog_lock():
                maintain_history()
            for name in affected:
                try:
                    rows[name]["previous_target_blockers"] = reconcile_previous(name, projects[name], directory)
                except (OSError, ValueError, KeyError, TypeError, AttributeError,
                        IncompleteActivation, subprocess.SubprocessError) as error:
                    failure(rows[name], error)
            save()
        steps = ("pull", "build") if action == "update" else (() if action == "restart" else (action,))
        # Stage the whole selection before any checkpoint or replacement.
        for step in steps:
            selected = [name for name in names if rows[name]["outcome"] == "ok"]
            batches = (stage_batches(step, selected, projects, git_directories, jobs)
                       if step in ("pull", "build") else ([name] for name in selected))
            for batch in batches:
                active_steps.update({name: step for name in batch
                                     if not projects[name].get(f"{step}_deferred")})
                save()
                if len(batch) == 1:
                    name, = batch
                    execute_step(step, projects[name], rows[name], fetch, pulled)
                    active_steps.pop(name, None)
                    save()
                    continue
                with ExitStack() as logs, ThreadPoolExecutor(max_workers=len(batch)) as workers:
                    futures = {}
                    for name in batch:
                        log_path = directory / f"{step}-{names.index(name) + 1:02}.log" if directory else None
                        log = logs.enter_context(log_path.open("x+b") if log_path else tempfile.TemporaryFile())
                        detail = f" ({log_path.name})" if log_path else ""
                        print(f"{name}: {step}{detail}", file=sys.stderr, flush=True)
                        row = {**rows[name], "completed": rows[name]["completed"].copy()}
                        future = workers.submit(execute_step, step, projects[name], row, fetch, pulled, log)
                        futures[future] = (name, row, log)
                    for future in as_completed(futures):
                        future.result()
                        name, row, log = futures[future]
                        if directory is None and log.seek(0, os.SEEK_END):
                            print(f"{name}: {step} output", file=sys.stderr, flush=True)
                            log.seek(0)
                            shutil.copyfileobj(log, sys.stderr.buffer)
                            sys.stderr.buffer.flush()
                        rows[name] = row
                        active_steps.pop(name, None)
                        save()
        if action in ("update", "restart"):
            activate(affected, projects, rows, directory, save)
    return {"exit_code": result_code(rows.values()), "results": list(rows.values())}


def coordinator(directory, lock_fd):
    with os.fdopen(lock_fd, "w"):
        os.umask(0o077)
        intent = read_json(directory / "intent.json")
        projects = intent["projects"]
        for project in projects.values():
            project["path"] = Path(project["path"])
        try:
            result = execute(intent["action"], intent["names"], projects, directory=directory, jobs=intent.get("jobs", 1))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            rows = read_json(directory / "progress.json")["results"]
            for row in rows:
                failure(row, error)
            result = {"exit_code": result_code(rows), "results": rows}
        write_json(directory / "result.json", result)
        with catalog_lock():
            maintain_history(current=directory)
    return result["exit_code"]


def watch(directory, action, projects, human):
    with terminal_progress(action, projects, human) as on_progress:
        return wait_result(directory, on_progress)


def detached(action, names, projects, human, jobs):
    run_id = str(uuid.uuid4())
    with catalog_lock():
        directory = private_directory(state_root() / run_id)
        lock = acquire(directory / "coordinator.lock")
    try:
        write_json(directory / "intent.json", {
            "action": action, "names": names, "jobs": jobs,
            "projects": {name: {**project, "path": str(project["path"])} for name, project in projects.items()}})
        write_json(directory / "progress.json", {"results": [
            {"project": name, "completed": [], "outcome": "ok", "run_id": run_id,
             "recovery_path": str(directory)} for name in names]})
        private_directory(directory / "checkpoints")
        with (directory / "coordinator.log").open("x") as log:
            os.chmod(directory / "coordinator.log", 0o600)
            child = subprocess.Popen([sys.executable, str(LAUNCHER),
                                      "--coordinate", str(directory), str(lock.fileno())],
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     start_new_session=True, pass_fds=(lock.fileno(),))
        print(f"project-update: run {run_id}; recover with project-update wait {run_id}", file=sys.stderr, flush=True)
    finally:
        lock.close()
    result, directory = watch(directory, action, projects, human)
    child.wait()
    return result, directory


def remote_for(path, project):
    remotes = git(path, "remote").splitlines()
    remote = project.get("remote", "upstream" if "upstream" in remotes else "origin")
    if remote not in remotes:
        raise ValueError(f"No {remote} remote in {path}")
    if project.get("verify_remote"):
        fetch_url = git(path, "remote", "get-url", remote)
        repository = project["repository"]
        studio_match = (project["name"] == "studio"
                        and repository in STUDIO_REPOSITORY_URLS
                        and fetch_url in STUDIO_REPOSITORY_URLS)
        if fetch_url != repository and not studio_match:
            raise ValueError(f"{path}: remote {remote} does not match the registered repository URL")
    return remote


def refresh(path, remote, branch):
    if branch is None:
        head = git(path, "ls-remote", "--symref", remote, "HEAD")
        refs = [line.split()[1] for line in head.splitlines() if line.startswith("ref: refs/heads/")]
        if len(refs) != 1:
            raise ValueError(f"Cannot resolve default branch of {remote}")
        branch = refs[0].removeprefix("refs/heads/")
    target = f"refs/remotes/{remote}/{branch}"
    git(path, "fetch", remote, f"refs/heads/{branch}:{target}")
    return branch, target


def ensure_checkout(path, project, log=None):
    configured = Path(project.get("configured_path", str(path)))
    for component in (configured, *configured.parents):
        if component.is_symlink() and not component.exists():
            raise ValueError(f"Preserving dangling symlink in configured checkout path: {component}")
    if path.exists() or path.is_symlink():
        if not path.is_dir() or Path(git(path, "rev-parse", "--show-toplevel")).resolve() != path:
            raise ValueError(f"Preserving existing path that is not a checkout: {path}")
        return
    repository = project.get("repository")
    if repository is None:
        raise ValueError(f"Checkout not found: {path}; configure repository to allow cloning")
    # Reserve the destination before Git writes; a concurrent creator must win
    # without its files being replaced. Failed clones remain available to inspect.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()
    print(f"{project['name']}: clone {repository} into {path}", file=sys.stderr, flush=True)
    try:
        clone_project(project, path, log=log)
    except subprocess.SubprocessError as error:
        raise ValueError(f"Clone failed; inspect reserved checkout before retrying: {path}") from error


def pull(path, project):
    for operation in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_START"):
        location = Path(git(path, "rev-parse", "--git-path", operation))
        if not location.is_absolute():
            location = path / location
        if location.exists():
            raise ValueError(f"{path}: unfinished Git operation ({operation}); reconcile manually")
    remote = remote_for(path, project)
    branch, target = refresh(path, remote, project.get("branch"))
    current = git(path, "symbolic-ref", "--quiet", "--short", "HEAD")
    if current != branch:
        raise ValueError(f"{path}: switch to {branch} explicitly; current branch is {current}")
    ancestor = subprocess.run(["git", "-C", str(path), "merge-base", "--is-ancestor", "HEAD", target])
    if ancestor.returncode:
        raise ValueError(f"{path}: local commits or diverged history; reconcile manually")
    git(path, "merge", "--ff-only", "--no-autostash", target)


def status(path, project, fetch):
    remote = remote_for(path, project)
    target = None
    branch = project.get("branch")
    if fetch:
        _, target = refresh(path, remote, branch)
    elif branch is not None:
        target = f"refs/remotes/{remote}/{branch}"
    else:
        result = subprocess.run(["git", "-C", str(path), "symbolic-ref", "--quiet", f"refs/remotes/{remote}/HEAD"], text=True, capture_output=True)
        if result.returncode == 0:
            target = result.stdout.strip()
    revision = None
    if target:
        observed = subprocess.run(["git", "-C", str(path), "rev-parse", "--verify", "--quiet", target],
                                  text=True, capture_output=True)
        if observed.returncode == 0:
            revision = observed.stdout.strip()
    checkout_revision = git(path, "rev-parse", "HEAD")
    tags = git(path, "tag", "--points-at", checkout_revision).splitlines()
    checkout_versions = sorted({version for tag in tags
                                if SEMVER.fullmatch(version := tag.removeprefix("v"))})
    runtime = json.loads(run([*project["command"], "status"], path, capture=True))
    return {"path": str(path), "checkout_revision": checkout_revision, "checkout_versions": checkout_versions,
            "dirty": bool(git(path, "status", "--porcelain", "--untracked-files=all")),
            "upstream_ref": target, "upstream_revision": revision,
            "upstream_freshness": "fetched-now" if fetch else "cached-or-unknown",
            "runtime": runtime}
