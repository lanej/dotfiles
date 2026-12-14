#!/usr/bin/env python3
"""Update the tools installed from one Studio checkout."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from bun_runtime import ensure_runtime
from project_update_operations import read_json, write_json
from publisher_installation import retire_legacy_launcher


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
INSTALL_COMPONENTS = ("stagehand", "publisher", "indie", "producer", "copydesk")
ACTIONS = ("pull", "build", "status", "inventory", "checkpoint", "restart", "restore", "verify")


def adapter(component):
    programs = {
        "stagehand": ["bash", str(SCRIPTS / "worktree-manager-update.sh")],
        "publisher": [sys.executable, str(SCRIPTS / "project-lifecycle.py"), "octo-manager"],
        "indie": [sys.executable, str(SCRIPTS / "install-studio.py")],
        "copydesk": [sys.executable, str(SCRIPTS / "project_update_copydesk.py"), "--branch", "main"],
    }
    return programs[component]


def git(source, *args):
    return subprocess.check_output(["git", *args], cwd=source)


def producer_locations():
    prefix = Path.home() / ".local"
    return prefix / "lib/studio-collection/producer", prefix / "bin/producer"


def producer_revision(source):
    return git(source, "rev-parse", "HEAD:producer").decode().strip()


def installed_producer():
    store, binary = producer_locations()
    if not binary.is_symlink():
        return None
    candidate = binary.resolve()
    if candidate.parent.name != "scripts" or candidate.name != "producer":
        return None
    package = candidate.parent.parent
    return package.name if package.parent == store and candidate.is_file() else None


def legacy_producer(binary):
    source = Path.home() / "src/producer"
    launcher = source / "scripts/producer"
    if not binary.is_symlink() or binary.resolve() != launcher or not launcher.is_file():
        return False
    origin = git(source, "remote", "get-url", "origin").decode().strip()
    return origin in {
        "https://github.com/lanej/producer.git", "https://github.com/lanej/producer",
        "git@github.com:lanej/producer.git", "ssh://git@github.com/lanej/producer.git",
    } and git(source, "show", "HEAD:scripts/producer") == launcher.read_bytes()


def verify_producer_launcher():
    _, binary = producer_locations()
    if (binary.exists() or binary.is_symlink()) and installed_producer() is None and not legacy_producer(binary):
        raise ValueError(f"Preserving existing Producer launcher: {binary}")


def publisher_inventory(directory):
    operation = Path(directory)
    frozen = read_json(operation / "studio-inventory.json")
    if frozen.get("schema_version") != 1 or not isinstance(frozen.get("targets"), list):
        raise ValueError("Invalid Studio collection inventory")
    targets = [{**target, "target": "local"} for target in frozen["targets"] if target["target"] == "publisher/local"]
    if len(targets) != 1:
        raise ValueError("The Publisher target must be present exactly once in the Studio inventory")
    path = operation / "octo-manager-inventory.json"
    evidence = {"schema_version": 1, "targets": targets}
    if path.exists() or path.is_symlink():
        if read_json(path) != evidence:
            raise ValueError("The frozen Publisher inventory changed")
    else:
        write_json(path, evidence)


def install_producer(source):
    store, binary = producer_locations()
    verify_producer_launcher()
    revision = producer_revision(source)
    if installed_producer() == revision:
        return
    store.mkdir(parents=True, exist_ok=True)
    package = store / revision
    bun = ensure_runtime(source / "indie")
    env = {**os.environ, "PATH": str(bun.parent) + os.pathsep + os.environ.get("PATH", "")}
    with tempfile.TemporaryDirectory(prefix=".producer-", dir=store) as directory:
        stage = Path(directory) / "source"
        stage.mkdir()
        archive = git(source, "archive", revision)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(stage, filter="data")
        indie = Path.home() / ".local/lib/indie"
        subprocess.run([str(bun), "run", "link:indie", "--", str(indie)], cwd=stage, env=env, check=True)
        subprocess.run([str(bun), "run", "check:build"], cwd=stage, env=env, check=True)
        subprocess.run([str(stage / "scripts/producer"), "--help"], cwd=stage, env=env,
                       stdout=subprocess.DEVNULL, check=True)
        if package.exists():
            if not (package / "scripts/producer").is_file():
                raise ValueError(f"Preserving unrecognized Producer package: {package}")
        else:
            stage.rename(package)
        binary.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".producer-", dir=binary.parent) as switch:
            replacement = Path(switch) / "producer"
            replacement.symlink_to(package / "scripts/producer")
            verify_producer_launcher()
            replacement.replace(binary)


def initialize_publisher(source):
    home = Path.home()
    launchers = [home / ".local/bin" / name for name in ("publisher", "octo-manager")]
    current = home / ".local/share/octo-manager/current"
    if any(path.exists() or path.is_symlink() for path in [*launchers, current]):
        retire_legacy_launcher(home)
        return
    publisher = source / "publisher"
    bun = ensure_runtime(publisher, home)
    env = {**os.environ, "PATH": str(bun.parent) + os.pathsep + os.environ.get("PATH", "")}
    subprocess.run([str(bun), "scripts/install-local.ts", "--home", str(home), "--codex"],
                   cwd=publisher, env=env, check=True)
    if not (home / ".local/bin/publisher").is_file():
        raise ValueError("The Publisher installer did not create its launcher")
    retire_legacy_launcher(home)


def invoke(source, component, action, env, target):
    if component == "producer":
        if action == "build":
            install_producer(source)
            return 0, None
        expected, current = producer_revision(source), installed_producer()
        if action == "status":
            return 0, {"selected_revision": expected, "installed_revision": current}
        ready = current == expected
        return (0 if action == "inventory" or ready else 3), {"schema_version": 1, "targets": [{
            "target": "local", "expected_identity": expected, "running_identity": current,
            "ready": ready, "process": None, "sessions": [],
            "reason": "Producer launcher selects the built package" if ready else "Build the selected Producer package",
        }]}
    cwd = ROOT if component == "stagehand" else source
    local_env = dict(env)
    if target is None:
        local_env.pop("PROJECT_UPDATE_TARGET", None)
    else:
        local_env["PROJECT_UPDATE_TARGET"] = target
    if component == "publisher" and action in ("restart", "restore") and local_env.get("PROJECT_UPDATE_OPERATION_DIR"):
        publisher_inventory(local_env["PROJECT_UPDATE_OPERATION_DIR"])
    result = subprocess.run([*adapter(component), action], cwd=cwd, env=local_env,
                            text=True, stdout=None if action == "build" else subprocess.PIPE)
    if action == "build":
        if component == "publisher" and result.returncode == 0:
            initialize_publisher(source)
        return result.returncode, None
    value = json.loads(result.stdout) if result.returncode in (0, 3) and result.stdout.strip() else None
    return result.returncode, value


def main(action):
    if action not in ACTIONS:
        raise ValueError(f"Unknown Studio collection action: {action}")
    source = Path.cwd()
    env = {**os.environ, "STUDIO_COLLECTION_DIR": str(source)}
    if action == "pull":
        return subprocess.call([*adapter("stagehand"), "pull"], cwd=ROOT, env=env)

    if not all((source / component).is_dir() for component in INSTALL_COMPONENTS):
        raise ValueError("The Studio checkout does not contain the five collection projects")

    if action == "build":
        verify_producer_launcher()
    selection = env.get("PROJECT_UPDATE_TARGET")
    components = INSTALL_COMPONENTS
    target = None
    if selection:
        component, separator, target = selection.partition("/")
        if not separator:
            component, target = "indie", selection
        elif not target or component not in INSTALL_COMPONENTS or component == "indie":
            raise ValueError(f"Unknown Studio collection target: {selection}")
        components = (component,)

    targets, statuses = [], {}
    outcome = 0
    for component in components:
        code, value = invoke(source, component, action, env, target)
        if code not in (0, 3) or (code and action == "build"):
            return code
        if action == "build":
            continue
        if value is None:
            raise ValueError(f"{component} returned no {action} evidence")
        if action == "status":
            statuses[component] = value
        elif value.get("schema_version") == 1 and isinstance(value.get("targets"), list):
            targets.extend(
                row if component == "indie" else {**row, "target": f"{component}/{row['target']}"}
                for row in value["targets"]
            )
        else:
            raise ValueError(f"{component} returned invalid {action} evidence")
        outcome = max(outcome, code)

    if action == "status":
        print(json.dumps({"components": statuses}))
    elif action != "build":
        print(json.dumps({"schema_version": 1, "targets": targets}))
    return outcome


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"studio collection: {error}")
