#!/usr/bin/env python3
"""Install Publisher releases and control their native macOS and Linux services."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from installer_errors import describe_error
import sys
import tempfile
import tomllib
from bun_runtime import ensure_runtime, host_target
from runtime_requirements import project_requirements, register_requirements
from publisher_installation import retire_legacy_launcher

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/lanej/publisher.git"
PREVIOUS_REPOSITORY = "https://github.com/lanej/octo-manager.git"


def run(argv, *, cwd=None, env=None):
    return subprocess.run(argv, cwd=cwd, env=env, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def source_checkout(cache, revision):
    source = cache / revision
    if source.is_symlink():
        raise ValueError(f"Preserve symlinked source cache: {source}")
    if not source.exists():
        with tempfile.TemporaryDirectory(prefix=".source-", dir=cache) as temporary:
            stage = Path(temporary) / "checkout"
            run(["git", "init", "--quiet", str(stage)])
            run(["git", "remote", "add", "origin", REPOSITORY], cwd=stage)
            run(["git", "fetch", "--quiet", "--depth", "1", "origin", revision], cwd=stage)
            run(["git", "checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=stage)
            stage.rename(source)
    if (run(["git", "rev-parse", "HEAD"], cwd=source) != revision or
            run(["git", "remote", "get-url", "origin"], cwd=source) not in (REPOSITORY, PREVIOUS_REPOSITORY) or
            run(["git", "status", "--porcelain"], cwd=source)):
        raise ValueError(f"Preserve modified or unrecognized Publisher source cache: {source}")
    return source



def prepare_source(root=ROOT, home=None, revision=None):
    """Resolve source before provisioning any runtime or activating the release."""
    _, target = host_target()
    home = home or Path.home()
    if revision is None:
        recipe = tomllib.loads((root / "bootstrap/tools.toml").read_text())["tools"]["publisher"]
        revision = recipe["revision"]
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Publisher requires a full source revision")
    cache = Path(os.environ.get("XDG_CACHE_HOME", home / ".cache")) / "dotfiles/octo-manager" / target
    if cache.is_symlink():
        raise ValueError(f"Preserve symlinked install cache: {cache}")
    cache.mkdir(parents=True, mode=0o700, exist_ok=True)
    return source_checkout(cache, revision)



def latest_revision():
    fields = run(["git", "ls-remote", "--exit-code", REPOSITORY, "refs/heads/main"]).split()
    if len(fields) != 2 or fields[1] != "refs/heads/main" or not re.fullmatch(r"[a-f0-9]{40}", fields[0]):
        raise ValueError("Could not identify the exact Publisher main revision")
    return fields[0]


def installed_revision(home):
    metadata = home / ".local/share/octo-manager/current/release.json"
    if not metadata.is_file():
        raise ValueError("Publisher is not installed; run make publisher-install")
    release = json.loads(metadata.read_text())
    revision = release.get("revision") if isinstance(release, dict) else None
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError(f"Installed Publisher revision is invalid: {metadata}")
    return revision


def manage_service(action, home):
    system = platform.system()
    if system == "Darwin":
        label = "com.lanej.octo-manager"
        definition = home / "Library/LaunchAgents" / f"{label}.plist"
    elif system == "Linux":
        label = "octo-manager.service"
        config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        definition = config / "systemd/user" / label
    else:
        raise ValueError(f"Unsupported Publisher service platform: {system}")
    if not definition.is_file():
        raise ValueError(f"Missing Publisher service definition: {definition}; run make publisher-install")
    if system == "Darwin":
        domain = f"gui/{os.getuid()}"
        target = f"{domain}/{label}"
        run(["launchctl", "enable", target])
        loaded = subprocess.run(["launchctl", "print", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if not loaded:
            run(["launchctl", "bootstrap", domain, str(definition)])
        run(["launchctl", "kickstart", *(["-k"] if action == "restart" and loaded else []), target])
    else:
        run(["systemctl", "--user", "daemon-reload"])
        run(["systemctl", "--user", "enable", str(definition.resolve())])
        run(["systemctl", "--user", action, label])
    print(f"Publisher service {action} requested: {label}")


def checkpointed_install(source, home, receipt, env):
    from publisher_activation import activate

    return activate(source, home, receipt, env)


def install(root=ROOT, home=None, revision=None, *, force_restart=False):
    home = home or Path.home()
    source = prepare_source(root, home, revision)
    cache = source.parent
    lock = cache / ".install-lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError(f"Publisher installation already locked: {lock}") from None
    try:
        bun = ensure_runtime(source, home)
        env = {**os.environ, "PATH": str(bun.parent) + os.pathsep + os.environ.get("PATH", ""),
               "DOTFILES_PUBLISHER_FORCE_RESTART": "1" if force_restart else "0"}
        run([str(bun), "install", "--frozen-lockfile", "--ignore-scripts"], cwd=source, env=env)
        arguments = [str(bun), "scripts/install-local.ts", "--home", str(home), "--codex"]
        try:
            result = run(arguments, cwd=source, env=env)
        except subprocess.CalledProcessError as error:
            try:
                receipt = json.loads(error.stdout)
            except (TypeError, ValueError):
                raise error
            # Only a confirmed refusal before promotion can enter checkpointed activation.
            if (error.returncode != 3 or not isinstance(receipt, dict)
                    or receipt.get("reason") != "native-service-checkpoint-binding-required"
                    or receipt.get("staged") is not True or receipt.get("promoted") is not False
                    or receipt.get("promotion_state") != "not-attempted"):
                raise
            result = checkpointed_install(source, home, receipt, env)
        retire_legacy_launcher(home)
        register_requirements("publisher", project_requirements(source), home, source=str(source / "package.json"))
        print(result)
        print("Publisher installation verified. Review hook definitions in Codex /hooks if the host requests trust approval.")
    finally:
        lock.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="install", choices=("install", "reinstall", "pull-latest", "start", "restart"))
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args(argv)
    if args.action in ("start", "restart"):
        manage_service(args.action, args.home)
    else:
        revision = None
        if args.action == "pull-latest":
            revision = latest_revision()
        elif args.action == "reinstall":
            revision = installed_revision(args.home)
        install(ROOT, args.home, revision, force_restart=args.action == "reinstall")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(f"install-publisher: {describe_error(error)}", file=sys.stderr)
        sys.exit(error.returncode if error.returncode > 0 else 1)
    except (ValueError, OSError) as error:
        sys.exit(f"install-publisher: {describe_error(error)}")
