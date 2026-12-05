#!/usr/bin/env python3
"""Exercise the scheduled entrypoint against development caches and releases."""
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path


def artifact_budgets(entrypoint, home, env, config):
    target = home / ".cache/dotfiles/zellij/target"
    releases = home / ".local/share/studio/releases"
    old = time.time() - 3 * 24 * 3600
    for revision, age in (("1", old), ("2", old + 60), ("3", time.time())):
        build = target / (revision * 40)
        build.mkdir(parents=True)
        (build / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n")
        os.utime(build, (age, age))
    unknown = target / ("4" * 40)
    unknown.mkdir()
    (unknown / "source").write_text("user file")

    # This digest comes from Studio's Bun receipt algorithm for the file below.
    for revision in "123456":
        release = releases / (revision * 64 + "-darwin-arm64")
        (release / "scripts").mkdir(parents=True)
        launcher = release / "scripts/studio"
        launcher.write_bytes(b"payload")
        launcher.chmod(0o755)
        (release / "installation.json").write_text(json.dumps({
            "fingerprint": revision * 64, "platform": "darwin", "arch": "arm64",
            "files": ["scripts/studio"],
            "sha256": "37c4f59ad15f0156dec4535c509f9fd1ba8a78ba2235d98ac259f9febba0d79a",
        }))
        os.utime(release, (old + int(revision) * 60,) * 2)
    victim, selected, modified, registered, project_extension, rollback = sorted(releases.iterdir())
    (modified / "scripts/studio").write_bytes(b"user edit")
    launcher = home / ".local/bin/studio"
    launcher.parent.mkdir(parents=True)
    launcher.symlink_to(selected / "scripts/studio")
    agent = home / ".pi/agent"
    agent.mkdir(parents=True)
    (agent / "settings.json").write_text(json.dumps({"packages": [{"source": str(registered)}]}))
    project_agent = home / "project-agent-settings"
    project_agent.mkdir(parents=True)
    (project_agent / "settings.json").write_text(json.dumps({
        "extensions": [str(project_extension / "scripts/studio")],
    }))
    project = home / "src/project"
    project.mkdir(parents=True)
    (project / ".pi").symlink_to(project_agent, target_is_directory=True)

    budgets = json.loads(config.read_text())
    # Process listings can contain actual developers' Pi sessions. Supply a
    # deterministic listing while exercising real filesystem locks and lsof.
    stubs = home / "stubs"
    stubs.mkdir()
    ps = stubs / "ps"
    ps.write_text("#!/bin/sh\nif [ \"${PI_TEST_ACTIVE:-}\" = 1 ]; then name=pi; else name=agent; fi\n"
                  "case \"$*\" in\n"
                  "  *comm=*) printf '1 %s\\n' \"$name\";;\n"
                  "  *args=*) printf '1 0 %s\\n' \"$name\";;\n"
                  "esac\n")
    ps.chmod(0o755)
    test_env = {**env, "HOME": str(home), "PATH": str(stubs) + os.pathsep + env["PATH"],
                "XDG_CACHE_HOME": str(home / ".cache"), "STUDIO_PREFIX": str(home / ".local"),
                "PI_CODING_AGENT_DIR": str(agent)}
    command = [sys.executable, str(entrypoint), "--artifacts-only", "--config", str(config)]

    def run(*args, pi_active=False):
        current_env = {**test_env, "PI_TEST_ACTIVE": str(int(pi_active))}
        result = subprocess.run([*command, *args], env=current_env, capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    build_victim = target / ("1" * 40)
    output = run("--dry-run")
    assert "/ 4 GiB (3 entries)" in output and "/ 2 GiB (6 entries)" in output, output
    assert not (home / ".local/state/dev-cache-prune").exists(), output
    budgets.update(zellij_builds_gib=0.000001, studio_releases_gib=0.000001)
    config.write_text(json.dumps(budgets))
    output = run("--dry-run")
    for candidate in (victim, build_victim):
        assert f"Would remove {candidate}" in output and candidate.is_dir(), output
    output = run("--dry-run", pi_active=True)
    assert "Deferred: Pi or Studio is running" in output, output
    assert f"Would remove {victim}" not in output, output
    lock_path = target.parent / "activation-build.lock"
    studio_lock = releases.parent / "install.lock"
    studio_lock.mkdir()
    with lock_path.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        output = run()
        assert output.count("Deferred: artifact installation or build is in progress") == 2, output
        assert victim.is_dir() and build_victim.is_dir(), output
    studio_lock.rmdir()
    output = run()
    assert not victim.exists() and not build_victim.exists(), output
    assert not (target / ("2" * 40)).exists(), output
    for candidate in (selected, modified, registered, project_extension, rollback, target / ("3" * 40), unknown):
        assert candidate.is_dir(), f"{candidate} was removed\n{output}"
    assert launcher.resolve(strict=True) == selected / "scripts/studio", output
    assert "Retained modified release" in output, output


def main():
    entrypoint = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        Path(__file__).resolve().parents[1] / "bin/dev-cache-prune")
    with tempfile.TemporaryDirectory(prefix="dev-cache-test-") as folder:
        home = Path(folder).resolve()
        archive = home / "package.tgz"
        with tarfile.open(archive, "w:gz") as package:
            for name, data in (
                ("package/package.json", b'{"name":"cache-budget-test","version":"1.0.0"}'),
                ("package/content", os.urandom(65536)),
            ):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                package.addfile(info, io.BytesIO(data))
        cache = home / "npm"
        env = os.environ.copy()
        env.update(HOME=str(home), NPM_CONFIG_CACHE=str(cache),
                   UV_CACHE_DIR=str(home / "uv"), CARGO_HOME=str(home / "cargo"),
                   GOCACHE=str(home / "go"))
        env["GOMODCACHE"] = str(home / "modules")
        subprocess.run(["npm", "cache", "add", str(archive)], env=env,
                       check=True, capture_output=True)
        installed = cache / "_npx/tool/installed"
        installed.parent.mkdir(parents=True)
        installed.write_text("keep this installed tool")
        config = home / "budgets.json"
        config.write_text(json.dumps({
            "uv_gib": 4, "go_build_gib": 2, "go_modules_gib": 4, "cargo_gib": 2,
            "npm_gib": 0.000001, "rust_targets_gib": 8,
        }))
        with tempfile.TemporaryDirectory(prefix="artifact-budgets-test-") as artifacts:
            artifact_home = Path(artifacts).resolve()
            artifact_config = artifact_home / "budgets.json"
            budgets = json.loads(config.read_text())
            budgets["npm_gib"] = 2
            artifact_config.write_text(json.dumps(budgets))
            artifact_budgets(entrypoint, artifact_home, env, artifact_config)
        print("Artifact budgets: dry-run, installer locks, active Pi, eviction, and retention passed", flush=True)
        payload = next((cache / "_cacache/content-v2").rglob("*"))
        while not payload.is_file():
            payload = next(payload.iterdir())
        reader = subprocess.Popen(["tail", "-f", str(payload)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.2)
            result = subprocess.run([sys.executable, str(entrypoint), "--config", str(config)],
                                    env=env, check=True, capture_output=True, text=True)
            assert payload.is_file(), result.stdout + result.stderr
            assert "Deferred: cache is in use" in result.stdout, result.stdout
        finally:
            reader.terminate()
            reader.wait(timeout=5)
        result = subprocess.run([sys.executable, str(entrypoint), "--config", str(config)],
                                env=env, check=True, capture_output=True, text=True)
        assert not (cache / "_cacache").exists(), result.stdout + result.stderr
        assert installed.read_text() == "keep this installed tool"

        source = home / "program.go"
        source.write_text("package main\nfunc main() {}\n")
        env.update(GOTOOLCHAIN="local", GOWORK="off", GOENV="off")
        subprocess.run(["go", "run", str(source)], env=env,
                       check=True, capture_output=True)
        go_cache = home / "go"
        executable = next(p for p in go_cache.glob("*/*-d") if p.is_dir())
        outputs = sorted((p for p in go_cache.glob("*/*-d")
                          if p.is_file() and p.parent != executable.parent),
                         key=lambda p: p.stat().st_size, reverse=True)
        archives = []
        for output in outputs:
            with output.open("rb") as stream:
                if stream.read(8) == b"!<arch>\n":
                    archives.append(output)
        outputs = archives
        victim = outputs[0]
        held = outputs[1]
        recent = outputs[2]
        old = time.time() - 2 * 24 * 60 * 60
        if sys.platform == "darwin":
            os.utime(recent, (time.time() - 30 * 60, time.time() - 30 * 60))
        os.utime(victim, (old, old))
        os.utime(held, (old, old))
        os.utime(executable, (old, old))
        linked_bucket = home / ".local/bin/cache-snapshot"
        linked_bucket.parent.mkdir(parents=True)
        linked_bucket.symlink_to(executable.parent)
        unknown = go_cache / "fuzz/keep"
        unknown.parent.mkdir()
        unknown.write_text("keep fuzzing inputs")
        budgets = json.loads(config.read_text())
        budgets["go_build_gib"] = 0.000001
        config.write_text(json.dumps(budgets))
        # A persistent cache reader with the same process name as a language
        # server exercises the scheduler's process and open-file boundary.
        language_server = home / "gopls"
        language_server.symlink_to(shutil.which("tail"))
        reader = subprocess.Popen([str(language_server), "-f", str(held)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.2)
            assert reader.poll() is None, "Persistent reader exited: " + str(reader.returncode)
            result = subprocess.run(
                [sys.executable, str(entrypoint), "--config", str(config), "--dry-run"],
                env=env, check=True, capture_output=True, text=True)
            assert victim.is_file(), result.stdout + result.stderr
            assert "Would trim" in result.stdout, result.stdout
            result = subprocess.run([sys.executable, str(entrypoint), "--config", str(config)],
                                    env=env, check=True, capture_output=True, text=True)
            assert not victim.exists(), result.stdout + result.stderr
            assert held.is_file(), "Open entry removed: " + result.stdout
            assert recent.is_file(), "Recent entry removed: " + result.stdout
            if sys.platform == "darwin":
                assert recent.stat().st_flags & 0x20, "Archive not compressed: " + result.stdout
                subprocess.run(["go", "tool", "nm", str(recent)], env=env, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            assert executable.is_dir(), "Linked executable removed: " + result.stdout
            assert unknown.read_text() == "keep fuzzing inputs"
            assert "Soft limit:" in result.stdout, result.stdout
            source.write_text('package main\nfunc main() { println("compressed-cache-hit") }\n')
            rebuilt = subprocess.run(["go", "run", str(source)], env=env,
                                     check=True, capture_output=True, text=True)
            assert rebuilt.stderr == "compressed-cache-hit\n", rebuilt.stderr
        finally:
            reader.terminate()
            reader.wait(timeout=5)
    print("Cache budget entrypoint: busy cache deferred, idle cache pruned, installed tool retained")
    print("Go build budget: old entries trimmed with gopls running, protected entries retained, rebuild passed")


if __name__ == "__main__":
    main()
