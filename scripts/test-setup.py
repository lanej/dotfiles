#!/usr/bin/env python3
"""One setup workflow: selected configuration, minimal base, repair, safe rerun."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parent.parent


def snapshot(home):
    return {str(path.relative_to(home)): (
        os.readlink(path) if path.is_symlink() else path.read_bytes()
    ) for path in home.rglob("*") if path.is_symlink() or path.is_file()}


def check_zellij_permissions():
    """Managed grants survive reruns and share the native cache writer's lock."""
    script = ROOT / "scripts/make/zellij-config.py"
    with tempfile.TemporaryDirectory(prefix="zellij-permission-setup-") as directory:
        home = Path(directory)
        cache_home = home / "custom-cache"
        cache = (home / "Library/Caches/org.Zellij-Contributors.Zellij" if sys.platform == "darwin"
                 else cache_home / "zellij") / "permissions.kdl"
        cache.parent.mkdir(parents=True)
        unrelated = ('"/custom/other-plugin.wasm" { ReadApplicationState; }\n'
                     'relative-plugin.wasm { OpenFiles; }\n')
        cache.write_text(unrelated)
        env = {**os.environ, "HOME": str(home), "XDG_CACHE_HOME": str(cache_home)}
        command = [sys.executable, str(script), str(home), "--permissions-only"]
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        contents = cache.read_text()
        assert contents.startswith(unrelated), "Setup replaced an unrelated grant"
        expected = {
            ".config/zellij/plugins/lane-status.wasm": "RunCommands",
            ".local/share/zellij/plugins/pane-navigation.wasm": "WriteToStdin",
            ".local/share/zellij/plugins/command-prompt.wasm": "FullHdAccess",
            ".local/share/zellij/plugins/copy-hop.wasm": "InterceptInput",
        }
        for plugin, permission in expected.items():
            name = json.dumps(str(home / plugin))
            node = contents.split(name + " {", 1)[1].split("}", 1)[0]
            assert permission in node, f"Required {permission} grant is missing for {plugin}"
        assert contents.count(" {") == 6, "Setup granted another plugin"
        assert not (home / ".local/share/zellij/desktop_integration.json").exists()
        unchanged = (cache.read_bytes(), cache.stat().st_mtime_ns)
        subprocess.run(command, env=env, capture_output=True, text=True, check=True, timeout=5)
        assert (cache.read_bytes(), cache.stat().st_mtime_ns) == unchanged

        # Native saves may reorder grants and use semicolon-terminated nodes.
        navigation = str(home / ".local/share/zellij/plugins/pane-navigation.wasm")
        cache.write_text(cache.read_text() + json.dumps(navigation) + " {\n"
                         "    Reconfigure; WriteToStdin; ChangeApplicationState; ReadApplicationState;\n}\n")
        unchanged = cache.read_bytes()
        subprocess.run(command, env=env, capture_output=True, text=True, check=True, timeout=5)
        assert cache.read_bytes() == unchanged, "A reordered complete grant caused another write"

        for invalid in ('"/broken/plugin.wasm" {', 'null { ReadApplicationState; }',
                        '"/broken/plugin.wasm" { ReadApplicationState;; }'):
            cache.write_text(invalid)
            result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=5)
            assert result.returncode != 0 and "left unchanged" in result.stderr
            assert cache.read_text() == invalid, "Setup rewrote a malformed permission cache"

        cache.write_text("")
        with cache.with_name(cache.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            writer = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True)
            try:
                try:
                    writer.communicate(timeout=0.4)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    raise AssertionError("Setup ignored the native permission-cache lock")
                cache.write_text(unrelated)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
                try:
                    out, error = writer.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    writer.kill()
                    writer.communicate()
                    raise
        assert writer.returncode == 0, out + error
        assert cache.read_text().startswith(unrelated), "Setup lost a native writer's latest grant"

        # The macOS cache location is native and does not follow Linux XDG paths.
        apple = [sys.executable, "-c", "import runpy, sys; sys.platform='darwin'; "
                 "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')",
                 str(script), str(home), "--permissions-only"]
        subprocess.run(apple, env=env, capture_output=True, text=True, check=True, timeout=5)
        mac_cache = home / "Library/Caches/org.Zellij-Contributors.Zellij/permissions.kdl"
        assert "FullHdAccess" in mac_cache.read_text()


def main():
    check_zellij_permissions()
    with tempfile.TemporaryDirectory(prefix="dotfiles-setup-") as temporary:
        temporary = Path(temporary).resolve()
        repo = temporary / "dotfiles"
        home = temporary / "home"
        executables = temporary / "bin"
        home.mkdir()
        executables.mkdir()
        shutil.copytree(ROOT, repo, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", "__pycache__", "target"))
        # Exercise supported local Codex preferences even in a clean CI checkout.
        local_guidance = repo / "codex/AGENTS.local.md"
        if not local_guidance.exists():
            local_guidance.write_text("Keep fixture-local Codex preferences.\n")
        # Only base utilities are available; optional tools cannot leak in from
        # the developer machine or CI runner. Network boundaries stay offline.
        for name in ("awk", "basename", "bash", "cat", "cmp", "cp", "dirname", "find",
                     "grep", "head", "ln", "make", "mkdir", "mktemp", "mv",
                     "pwd", "readlink", "rm", "sed", "sort", "tail", "touch", "tr",
                     "uname", "wc", "install"):
            (executables / name).symlink_to(shutil.which(name))
        git = executables / "git"
        git.write_text('#!/bin/sh\nif [ "$1" = clone ]; then\n'
                       '  echo "Fixture network unavailable" >&2; exit 1\nfi\n'
                       f'exec "{shutil.which("git")}" "$@"\n')
        git.chmod(0o755)
        broker = executables / "agent-status-broker"
        broker.write_text('#!/bin/sh\n[ "$1" = install ] || exit 1\n'
                          'case " $* " in\n'
                          '  *" --no-start "*) ;;\n'
                          '  *) touch "$HOME/broker-started" ;;\n'
                          'esac\ntouch "$HOME/broker-installed"\n')
        broker.chmod(0o755)
        # This detector checks installation and symlinks. The Zellij workflow
        # builds and executes the real plugin; setup accepts a prebuilt artifact.
        plugin = temporary / "lane-status.wasm"
        plugin.write_bytes(b"\x00asm\x01\x00\x00\x00")
        subprocess.run([shutil.which("git"), "init", "-q", str(repo)], check=True)
        machine_config = home / ".config/dotfiles/config.toml"
        env = {"HOME": str(home), "PATH": str(executables), "TERM": "xterm-256color",
               "CLICOLOR_FORCE": "1", "LC_ALL": "C", "UV": "uv",
               "AGENT_STATUS_BIN": str(broker),
               "ZELLIJ_STATUS_WASM": str(plugin),
               "SETUP_TMUX_STATE": str(temporary / "tmux-session")}
        command = [shutil.which("make"), "--no-print-directory"]

        # Basic linking must work before bootstrap provides Python. Use the
        # same restricted PATH on developer machines and CI runners alike.
        minimal_home = temporary / "minimal-home"
        minimal_home.mkdir()
        minimal_env = {**env, "HOME": str(minimal_home)}
        minimal_preview = subprocess.run([*command, "-n", "shell", "git"], cwd=repo, env=minimal_env,
                                         capture_output=True, text=True, timeout=30)
        assert minimal_preview.returncode == 0, minimal_preview.stdout + minimal_preview.stderr
        assert snapshot(minimal_home) == {}, "make -n must not install configuration"
        minimal = subprocess.run([*command, "shell", "git"], cwd=repo, env=minimal_env,
                                 capture_output=True, text=True, timeout=30)
        assert minimal.returncode == 0, minimal.stdout + minimal.stderr
        assert (minimal_home / ".bashrc").resolve() == repo / "bash/bashrc"
        ssh_rc = minimal_home / ".ssh/rc"
        assert ssh_rc.resolve() == repo / "sh/ssh-rc"
        ssh_rc.unlink()
        ssh_rc.write_text("# Existing host login setup\n")
        repeated_shell = subprocess.run([*command, "shell"], cwd=repo, env=minimal_env,
                                        capture_output=True, text=True, timeout=30)
        assert repeated_shell.returncode == 0, repeated_shell.stderr
        assert ssh_rc.read_text() == "# Existing host login setup\n"
        assert "publish-login" in repeated_shell.stderr, "Custom hook needs an integration instruction"
        assert (minimal_home / ".gitconfig").resolve() == repo / "git/gitconfig"
        assert (minimal_home / ".gitattributes").resolve() == repo / "git/gitattributes"
        assert not (minimal_home / ".local/bin/source-code").exists()
        assert not (minimal_home / ".local/bin/repo-bootstrap").exists()
        (executables / "python3").symlink_to(sys.executable)
        standalone = minimal_home / "src/source-code"
        (standalone / "bin").mkdir(parents=True)
        registry = standalone / "ai/skills/source-code-versions.json"
        registry.parent.mkdir(parents=True)
        registry.write_text("{}")
        for name in ("source-code", "repo-bootstrap"):
            binary = standalone / "bin" / name
            binary.write_text("#!/bin/sh\nexit 0\n")
            binary.chmod(0o755)
        git_fixture = [str(git), "-C", str(standalone)]
        subprocess.run([*git_fixture, "init", "-q", "-b", "main"], check=True)
        subprocess.run([*git_fixture, "remote", "add", "origin", "https://github.com/lanej/source-code.git"], check=True)
        source_setup = subprocess.run([*command, "source-code-config"], cwd=repo, env=minimal_env,
                                      capture_output=True, text=True, timeout=30)
        assert source_setup.returncode == 0, source_setup.stdout + source_setup.stderr
        for name in ("source-code", "repo-bootstrap"):
            assert (minimal_home / ".local/bin" / name).resolve() == standalone / "bin" / name
        assert not (minimal_home / ".agents").exists(), "Workstation command setup must not select a project policy"
        (executables / "python3").unlink()
        merger = executables / "mergiraf"
        merger.write_text("#!/bin/sh\nprintf '%s\\n' '*.toml merge=mergiraf'\n")
        merger.chmod(0o755)
        activated = subprocess.run([*command, "mergiraf-config"], cwd=repo, env=minimal_env,
                                   capture_output=True, text=True, timeout=30)
        assert activated.returncode == 0, activated.stdout + activated.stderr
        attributes = minimal_home / ".gitattributes"
        active_contents = attributes.read_text()
        assert "*.toml merge=mergiraf" in active_contents
        assert (repo / "git/gitattributes").read_text() in active_contents
        merger.write_text("#!/bin/sh\nexit 1\n")
        failed = subprocess.run([*command, "mergiraf-config"], cwd=repo, env=minimal_env,
                                capture_output=True, text=True, timeout=30)
        assert failed.returncode != 0
        assert attributes.read_text() == active_contents
        merger.unlink()
        missing = subprocess.run([*command, "mergiraf-config"], cwd=repo, env=minimal_env,
                                 capture_output=True, text=True, timeout=30)
        assert missing.returncode != 0 and "Missing dependency: mergiraf" in missing.stderr
        disabled = subprocess.run([*command, "git"], cwd=repo, env=minimal_env,
                                  capture_output=True, text=True, timeout=30)
        assert disabled.returncode == 0, disabled.stdout + disabled.stderr
        assert attributes.resolve() == repo / "git/gitattributes"

        linked = temporary / "linked-dotfiles"
        git_command = [shutil.which("git"), "-C", str(repo)]
        git_environment = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run([*git_command, "-c", "core.hooksPath=/dev/null", "-c", "user.name=Setup fixture",
                        "-c", "user.email=setup@example.invalid", "commit", "--allow-empty", "-qm", "fixture"],
                       check=True, capture_output=True, env=git_environment)
        subprocess.run([*git_command, "worktree", "add", "--detach", str(linked)],
                       check=True, capture_output=True, env=git_environment)
        shutil.copytree(repo, linked, symlinks=True, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git", "__pycache__", "target"))
        linked_home = temporary / "linked-home"
        linked_home.mkdir()
        linked_base = subprocess.run([*command, "base"], cwd=linked,
                                     env={**env, "HOME": str(linked_home)},
                                     capture_output=True, text=True, timeout=30)
        assert linked_base.returncode == 0, linked_base.stdout + linked_base.stderr
        assert (linked / ".git").is_file()
        assert (linked_home / ".gitconfig").resolve() == linked / "git/gitconfig"
        assert (repo / ".git/hooks/pre-commit").resolve() == linked / "git/hooks/pre-commit"

        dry_run = subprocess.run([*command, "-n", "base"], cwd=repo, env=env,
                                 capture_output=True, text=True, timeout=30)
        assert dry_run.returncode == 0, dry_run.stdout + dry_run.stderr
        assert snapshot(home) == {}, "make -n must not install configuration"

        # NOTE: Explicit base remains usable before Python and optional tools are installed.
        native = subprocess.run([*command, "base"], cwd=repo, env=env,
                                capture_output=True, text=True, timeout=30)
        assert native.returncode == 0, native.stdout + native.stderr
        native_path = ".config/yabai/yabairc" if sys.platform == "darwin" else ".xinitrc"
        assert (home / native_path).is_symlink()
        assert machine_config.is_file(), "make base must initialize the machine TOML."
        platform_set = "macos" if sys.platform == "darwin" else "linux"
        assert tomllib.loads(machine_config.read_text()) == {"sets": [platform_set]}
        assert (home / ".gitconfig").resolve() == repo / "git/gitconfig"
        assert (home / ".bashrc").is_symlink()
        assert not (home / ".config/nvim").exists()
        chrome_manifest = home / ".config/dotfiles/chrome-sage-midnight/manifest.json"
        source_manifest = repo / "design-system/generated/chrome-sage-midnight/manifest.json"
        assert chrome_manifest.read_bytes() == source_manifest.read_bytes()

        # NOTE: Minimal setup preserves selected sets for the configuration stage.
        machine_config.write_text('# Local preferences\nsets = ["shell"]\n[tools]\nmermaid = false\n')
        local_config = machine_config.read_bytes()
        native_again = subprocess.run([*command, "base"], cwd=repo, env=env,
                                      capture_output=True, text=True, timeout=30)
        assert native_again.returncode == 0, native_again.stdout + native_again.stderr
        assert machine_config.read_bytes() == local_config

        (executables / "python3").symlink_to(sys.executable)
        merger.write_text("#!/bin/sh\nprintf '%s\\n' '*.toml merge=mergiraf'\n")
        merger.chmod(0o755)
        # Configuration also applies completions for installed tools.
        fd = executables / "fd"
        fd.write_text('#!/bin/sh\n[ "$*" = "--gen-completions zsh" ] || exit 7\n'
                       "printf '#compdef fd\\n# Installed fd completion\\n'\n")
        fd.chmod(0o755)
        completion_cache = home / ".zcompdump"
        completion_cache.write_text("stale completion cache")
        legacy_prompt = home / ".config/starship.toml"
        legacy_prompt.parent.mkdir(parents=True, exist_ok=True)
        legacy_prompt.symlink_to(repo / "sh/starship.toml")
        configure = [*command, "configure"]
        before_preview = snapshot(home)
        selected_preview = subprocess.run([*configure, "-n"], cwd=repo, env=env,
                                          capture_output=True, text=True, timeout=30)
        assert selected_preview.returncode == 0, selected_preview.stdout + selected_preview.stderr
        assert machine_config.read_bytes() == local_config
        assert snapshot(home) == before_preview, "make -n applied selected configuration"
        selected_only = subprocess.run(configure, cwd=repo, env=env,
                                       capture_output=True, text=True, timeout=30)
        assert (home / ".bashrc").is_symlink(), selected_only.stdout + selected_only.stderr
        assert not legacy_prompt.is_symlink(), "Retired managed link was not removed"
        legacy_prompt.write_text("# unmanaged fixture\n")
        rerun = subprocess.run([*command, "shell"], cwd=repo, env=env, capture_output=True, text=True, timeout=30)
        assert rerun.returncode == 0, rerun.stdout + rerun.stderr
        assert legacy_prompt.read_text() == "# unmanaged fixture\n"
        assert "Installed fd completion" in (home / ".zsh/completions/_fd").read_text()
        assert not completion_cache.exists(), "configuration left a stale completion cache"
        assert not (home / ".config/nvim").exists()
        assert (home / ".tmux.conf").resolve() == repo / "rc/tmux.conf"
        assert not (home / "broker-installed").exists()
        policy = home / ".config/dotfiles/stagehand.gitconfig"
        original_policy = policy.read_bytes()
        machine_config.write_text('[tools]\nstagehand = true\n')
        provider_failed = subprocess.run(
            [*configure, "SELECTED_TARGETS=git", "DOTFILES_FAILED_TOOLS=stagehand"],
            cwd=repo, env=env, capture_output=True, text=True, timeout=30,
        )
        assert provider_failed.returncode == 0, provider_failed.stdout + provider_failed.stderr
        assert policy.read_bytes() == original_policy, "Partial install changed the active Git worktree provider"
        for selection in ("studio", "workstation"):
            machine_config.write_text(f'sets = ["{selection}"]\n')
            provider_failed = subprocess.run(
                [*configure, "SELECTED_TARGETS=git", "DOTFILES_FAILED_TOOLS=studio"], cwd=repo, env=env,
                capture_output=True, text=True, timeout=30,
            )
            assert provider_failed.returncode == 0, provider_failed.stdout + provider_failed.stderr
            assert policy.read_bytes() == original_policy, "Failed Studio install changed the active Git worktree provider"
        for selection in ("studio", "workstation"):
            machine_config.write_text(f'sets = ["{selection}"]\n')
            selected_provider = subprocess.run(
                [*configure, "SELECTED_TARGETS=git"], cwd=repo, env=env, capture_output=True, text=True, timeout=30,
            )
            assert selected_provider.returncode == 0, selected_provider.stdout + selected_provider.stderr
            settings = policy.read_text()
            assert settings.count("enabled = true") == 3, settings
            machine_config.write_text(f'sets = ["{selection}"]\n[tools]\nstagehand = false\n')
            opted_out = subprocess.run(
                [*configure, "SELECTED_TARGETS=git"], cwd=repo, env=env, capture_output=True, text=True, timeout=30,
            )
            assert opted_out.returncode == 0, opted_out.stdout + opted_out.stderr
            assert "enabled = true" not in policy.read_text()

        # The default multiplexer can be configured before its binary is
        # installed, without pulling in tmux plugins or unrelated integrations.
        bare_env = {**env, "ZELLIJ_STATUS_WASM": str(temporary / "not-built.wasm")}
        bare = subprocess.run([*command, "zellij"], cwd=repo, env=bare_env,
                              capture_output=True, text=True, timeout=30)
        assert bare.returncode == 0, bare.stdout + bare.stderr
        assert (home / ".config/zellij/config.kdl").resolve() == repo / "zellij/config-legacy.kdl"
        assert (home / ".config/zellij/layouts/tmux.kdl").resolve() == repo / "zellij/layouts/tmux-native.kdl"
        # A separately installed artifact enables the richer bar on reconfigure.
        zellij = subprocess.run([*command, "zellij"], cwd=repo, env=env,
                                capture_output=True, text=True, timeout=30)
        assert zellij.returncode == 0, zellij.stdout + zellij.stderr
        assert (home / ".config/zellij/config.kdl").resolve() == repo / "zellij/config.kdl"
        assert (home / ".config/zellij/layouts/tmux.kdl").resolve() == repo / "zellij/layouts/tmux.kdl"
        assert (home / ".config/zellij/plugins/lane-status.wasm").resolve() == plugin
        picker = home / ".local/bin/zellij-picker"
        assert picker.is_symlink() and picker.resolve() == (repo / "bin/zellij-picker").resolve()

        # Missing required source is an incomplete step, not a successful skip.
        # The actual setup runner must still complete independent configuration.
        entrypoint = repo / "ai/skills/builder/SKILL.md"
        entrypoint_bytes = entrypoint.read_bytes()
        entrypoint.unlink()
        missing = subprocess.run(configure, cwd=repo, env=env,
                                 capture_output=True, text=True, timeout=30)
        assert missing.returncode != 0, missing.stdout + missing.stderr
        assert "\033[31m✗\033[0m software-standard" in missing.stdout, missing.stdout
        assert "missing package resource" in missing.stdout and "SKILL.md" in missing.stdout
        assert "\033[32m✓\033[0m cargo" in missing.stdout, missing.stdout
        assert not (home / ".local/share/software-standards/builder").exists()
        entrypoint.write_bytes(entrypoint_bytes)

        partial = subprocess.run(configure, cwd=repo, env=env,
                                 capture_output=True, text=True, timeout=30)
        assert partial.returncode != 0, partial.stdout + partial.stderr
        assert "\033[31m✗\033[0m tmux-plugins" in partial.stdout, partial.stdout + partial.stderr
        assert "Missing dependency: tmux." in partial.stdout, partial.stdout
        assert "\033[32m✓\033[0m cargo" in partial.stdout, partial.stdout
        assert "\033[32m✓\033[0m tmux-config" in partial.stdout, partial.stdout
        assert "\033[32m✓\033[0m agent-status-broker" in partial.stdout, partial.stdout
        assert (home / "broker-installed").is_file()
        assert not (home / "broker-started").exists(), "configuration started the broker"
        assert "incomplete" in partial.stdout
        assert "instruction-size" not in partial.stdout and "audit-skills" not in partial.stdout
        assert "test-ui-review" not in partial.stdout
        assert "test-pragmatic-hexagonal" not in partial.stdout
        if sys.platform == "darwin":
            assert (home / ".config/yabai/yabairc").is_symlink()
            assert not (home / "Documents/superwhisper").exists()
            assert "superwhisper" not in partial.stdout
            assert not (home / ".config/polybar").exists()
            assert not (home / ".xinitrc").exists()
            assert not (home / ".config/bspwm").exists()
            assert "polybar" not in partial.stdout and "bspwm" not in partial.stdout
            unsupported_target, required_os = "polybar", "Linux"
        else:
            assert (home / ".config/polybar").resolve() == repo / "polybar"
            assert (home / ".xinitrc").is_symlink()
            assert (home / ".config/bspwm/bspwmrc").is_symlink()
            assert not (home / ".config/yabai").exists()
            assert not (home / "Documents/superwhisper").exists()
            assert "yabai" not in partial.stdout and "superwhisper" not in partial.stdout
            unsupported_target, required_os = "yabai", "Darwin"
        before_explicit = snapshot(home)
        unsupported = subprocess.run([*command, unsupported_target], cwd=repo, env=env,
                                     capture_output=True, text=True, timeout=30)
        assert unsupported.returncode != 0, unsupported.stdout + unsupported.stderr
        assert f"requires {required_os}" in unsupported.stderr, unsupported.stderr
        assert snapshot(home) == before_explicit, "unsupported target wrote configuration"
        assert (home / ".tmux.conf").resolve() == repo / "rc/tmux.conf"
        assert (home / ".config/nvim").resolve() == repo / "nvim"
        assert (home / ".config/kitty/kitty.conf").is_symlink()
        assert (home / ".claude/CLAUDE.md").is_symlink()
        expected_guidance = (repo / "codex/AGENTS.md").read_bytes() + local_guidance.read_bytes()
        assert (home / ".codex/AGENTS.md").read_bytes() == expected_guidance
        skill = home / ".agents/skills/dotfiles/builder"
        source = repo / "ai/skills/builder"
        assert not skill.exists() and not skill.is_symlink()
        package = home / ".local/share/software-standards/builder"
        assert (package / "references/construction.md").read_bytes() == (repo / "docs/software-construction.md").read_bytes()
        assert not (home / ".claude/skills/builder").exists()
        assert not (home / ".claude/rules/builder.md").exists()
        # Guidance installs even while optional tools and network are absent.
        assert (home / ".codex/agents/code-reviewer.toml").is_file()
        assert not (home / ".tmux/plugins/tpm").exists()
        # Local cache budgets are deliberately editable and must survive reruns.
        budgets = home / ".config/dev-cache-budgets.json"
        budgets.write_text('{"local": "retained"}\n')
        local_layout = home / ".config/zellij/layouts/local.kdl"
        local_layout.write_text("layout { pane }\n")

        # Install the missing dependency and fixture TPM at their external
        # boundaries, then retry configuration.
        tmux = executables / "tmux"
        tmux.write_text('#!/bin/sh\ncase "$1" in\n'
                        '  list-sessions) test -f "$SETUP_TMUX_STATE" ;;\n'
                        '  new-session) echo "$4" > "$SETUP_TMUX_STATE" ;;\n'
                        '  kill-session) rm "$SETUP_TMUX_STATE" ;;\n'
                        '  *) exit 1 ;;\nesac\n')
        tmux.chmod(0o755)
        installer = home / ".tmux/plugins/tpm/bin/install_plugins"
        installer.parent.mkdir(parents=True)
        installer.write_text('#!/bin/sh\n'
                             'mkdir -p "$HOME/.config/tmux/plugins/tmux-resurrect/.git"\n')
        installer.chmod(0o755)
        local_plugin = home / ".config/tmux/plugins/local-plugin/settings.conf"
        local_plugin.parent.mkdir(parents=True)
        local_plugin.write_text("user-managed plugin configuration\n")
        repaired = subprocess.run(configure, cwd=repo, env=env,
                                  capture_output=True, text=True, timeout=30)
        assert "\033[32m✓\033[0m tmux-plugins" in repaired.stdout, repaired.stdout
        assert local_plugin.read_text() == "user-managed plugin configuration\n"
        assert local_layout.read_text() == "layout { pane }\n"
        assert not Path(env["SETUP_TMUX_STATE"]).exists(), "bootstrap session leaked"
        strategy = home / ".config/tmux/plugins/tmux-resurrect/strategies/claude.sh"
        assert strategy.resolve() == repo / "bin/tmux-resurrect-claude"
        installed = snapshot(home)

        # A subsequent run must leave a user's existing tmux session and all
        # installed file contents/symlink destinations unchanged.
        Path(env["SETUP_TMUX_STATE"]).write_text("user-session")
        repeated = subprocess.run(configure, cwd=repo, env={**env, "NO_COLOR": "1"},
                                  capture_output=True, text=True, timeout=30)
        assert repeated.returncode == repaired.returncode
        assert "✓ tmux-plugins" in repeated.stdout, repeated.stdout
        assert "\033[" not in repeated.stdout, repeated.stdout
        assert snapshot(home) == installed, "rerun changed installed configuration"
        assert Path(env["SETUP_TMUX_STATE"]).read_text() == "user-session"
        assert not (home / "broker-started").exists(), "rerun started the broker"
        print("PASS: make applies selected configuration, make base stays minimal, and retries preserve installed configuration and user sessions.")


if __name__ == "__main__":
    main()
