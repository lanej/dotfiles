#!/usr/bin/env python3
"""One machine-config workflow: compose sets, inspect, override, reject a typo."""

import json
import io
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tarfile
import tomllib

from runtime_requirements import combined_requirements, project_requirements, register_requirements


ROOT = Path(__file__).resolve().parents[1]


def check_runtime_requirements(home, env, run, command, config):
    """Installed requirements and a pending install share the same observable plan."""
    original = config.read_text()
    config.write_text("")
    source = home / "project"
    source.mkdir()
    manifest = source / "package.json"
    manifest.write_text(json.dumps({"engines": {"bun": ">=1.9.0", "npm": ">=10"}, "packageManager": "bun@1.4.5"}))
    assert project_requirements(source) == {"bun": "1.9.0"}, "Package-manager metadata is not a runtime constraint"
    first = register_requirements("first", project_requirements(source), home, environment=env, source=manifest)
    second = register_requirements("second", {"bun": "1.10.0", "node": "22.0.0"}, home, environment=env)
    before = {path: path.read_bytes() for path in first.parent.iterdir()}
    plan = json.loads(run(*command, "--format", "plan").stdout)
    tools = {tool["name"]: tool for tool in plan["tools"]}
    assert tools["bun"]["version"] == "1.10.0", "Numeric minimum comparison must not sort 1.9 above 1.10"
    assert tools["node"]["version"] == "24", "A project cannot lower the catalog baseline"
    requirement = plan["runtime_requirements"]["bun"]
    assert requirement["minimum"] == "1.10.0"
    assert {str(first), str(second)} <= {entry["source"] for entry in requirement["sources"]}
    assert "bun" not in {tool["name"] for tool in plan["baseline"]["tools"]}
    assert before == {path: path.read_bytes() for path in first.parent.iterdir()}, "Planning must not rewrite declarations"
    assert (ROOT / "config/targets.mk").read_text() == run(*command, "--format", "make-targets").stdout
    assert combined_requirements(environment={"HOME": str(home / "another-home")}) == {}, "Resolution must use its supplied environment"

    prepared = home / "prepared.json"
    prepared.write_text(json.dumps({"projects": {"incoming": {"engines": {"bun": ">=1.11.0", "go": ">=1.30", "rust": ">=1.95.0"}, "source": str(manifest)}}}))
    env["DOTFILES_RUNTIME_REQUIREMENTS_FILE"] = str(prepared)
    pending = json.loads(run(*command, "--format", "plan").stdout)
    versions = {tool["name"]: tool["version"] for tool in pending["tools"] if "version" in tool}
    assert (versions["bun"], versions["go"], versions["rust"]) == ("1.11.0", "1.30.0", "1.95.0")
    assert before == {path: path.read_bytes() for path in first.parent.iterdir()}, "Prepared requirements remain ephemeral"
    env.pop("DOTFILES_RUNTIME_REQUIREMENTS_FILE")

    config.write_text("[tools]\nbun = false\n")
    blocked = run(*command, "--format", "plan", check=False)
    assert blocked.returncode != 0 and "requires tools.bun" in blocked.stderr
    config.write_text("")
    for unsupported in ("1.4.5", "^1.4.5", ">=1.4.5 <2.0.0", ">=1.4.5-beta.1"):
        second.write_text(json.dumps({"engines": {"bun": unsupported}}))
        rejected = run(*command, "--format", "plan", check=False)
        assert rejected.returncode != 0 and "runtime requirement" in rejected.stderr, rejected.stderr
    second.unlink()
    register_requirements("first", {"bun": "1.12.0"}, home, environment=env)
    assert combined_requirements(environment=env)["bun"]["minimum"] == "1.12.0", "A reinstall replaces its declaration atomically"
    first.unlink()
    first.symlink_to(manifest)
    preserved = manifest.read_bytes()
    try:
        register_requirements("first", {"bun": "1.13.0"}, home, environment=env)
    except ValueError:
        pass
    else:
        raise AssertionError("Registration overwrote a symlinked declaration")
    assert manifest.read_bytes() == preserved
    first.unlink()
    first.parent.rmdir()
    config.write_text(original)


def main():
    with tempfile.TemporaryDirectory(prefix="dotfiles-config-") as temporary:
        home = Path(temporary)
        env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_CACHE_HOME": str(home / ".cache")}
        for name in ("DOTFILES_CONFIG", "IS_EASYPOST", "BOOTSTRAP_MERMAID", "DOTFILES_RUNTIME_REQUIREMENTS_FILE"):
            env.pop(name, None)
        command = [sys.executable, str(ROOT / "scripts/dotfiles-config.py")]

        def run(*args, check=True):
            return subprocess.run(args, cwd=ROOT, env=env, check=check,
                                  capture_output=True, text=True, timeout=30)

        latex_config = home / "latex.toml"
        latex_config.write_text("[tools]\nlatex-preview = true\n")
        # The CLI normally reads this information from the running Linux host.
        release_fixture = """\
from pathlib import Path
import platform
import runpy
import sys
sys.platform = "linux"
release = {"ID": sys.argv.pop(1), "VERSION_ID": sys.argv.pop(1)}
platform.freedesktop_os_release = lambda: release
script = sys.argv.pop(1)
sys.path.insert(0, str(Path(script).parent))
runpy.run_path(script, run_name="__main__")
"""
        for distro, version, compiler in (
            ("rocky", "8.6", "tectonic"),
            ("rocky", "9.6", "pdflatex"),
            ("fedora", "43", "pdflatex"),
        ):
            plan = json.loads(run(sys.executable, "-c", release_fixture, distro, version, command[1],
                                  "--config", str(latex_config), "--platform", "linux", "--format", "plan").stdout)
            compilers = {tool["name"] for tool in plan["tools"]} & {"tectonic", "pdflatex"}
            assert compilers == {compiler}, (distro, version, compilers)

        baseline = json.loads(run(*command, "--format", "json").stdout)
        schema = json.loads(run(*command, "--format", "schema").stdout)
        assert json.loads((ROOT / "config/schema.json").read_text()) == schema, "Regenerate config/schema.json from the runtime definitions."
        assert (ROOT / "config/targets.mk").read_text() == run(*command, "--format", "make-targets").stdout, "Regenerate config/targets.mk from the native sets and tool catalog."
        assert (ROOT / "bootstrap/versions.sh").read_text() == run(*command, "--format", "bootstrap-versions").stdout, "Regenerate bootstrap/versions.sh from the tool catalog."
        ci = [sys.executable, str(ROOT / "scripts/bootstrap-ci-inputs.py")]
        run(*ci, "--check")
        # A direnv-only policy change must invalidate only the direnv input.
        ci_catalog = home / "ci-tools.toml"
        ci_catalog.write_text((ROOT / "bootstrap/tools.toml").read_text().replace(
            'preferred_version = "2.38.2"', 'preferred_version = "2.38.3"'))
        ci_dir = home / "ci-inputs"
        run(*ci, "--catalog", str(ci_catalog), "--output-dir", str(ci_dir))
        unchanged = {file.name: file.read_bytes() for file in (ROOT / "bootstrap/ci").glob("*.json")}
        changed = {file.name for file in ci_dir.glob("*.json") if file.read_bytes() != unchanged[file.name]}
        assert changed == {"direnv.json"}, changed
        stale = run(*ci, "--catalog", str(ci_catalog), "--output-dir", str(ROOT / "bootstrap/ci"), "--check", check=False)
        assert stale.returncode != 0 and "direnv.json" in stale.stderr

        assert "beads" not in schema["properties"]["tools"]["properties"]
        chosen = home / "beads.toml"
        chosen.write_text('[tools]\nbeads = true\n')
        rejected = run(*command, "--config", str(chosen), "--format", "plan", check=False)
        assert rejected.returncode != 0 and "tools.beads" in rejected.stderr, rejected.stderr
        chosen.unlink()
        with tempfile.TemporaryDirectory(prefix="tool-catalog-invalid-") as directory:
            fixture = Path(directory)
            for name in ("scripts/dotfiles-config.py", "scripts/dotfiles_project_config.py",
                         "scripts/runtime_requirements.py"):
                destination = fixture / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes((ROOT / name).read_bytes())
            (fixture / "bootstrap").mkdir()
            source = ROOT / "bootstrap/tools.toml"
            (fixture / "config").symlink_to(ROOT / "config", target_is_directory=True)
            (fixture / "bootstrap/tools.toml").write_text(source.read_text().replace(
                'fallback = { via = "cargo", package = "fd-find" }',
                'fallback = { via = "cargo", package = "-fd-find" }',
            ))
            rejected = run(sys.executable, str(fixture / "scripts/dotfiles-config.py"), "--format", "shell", check=False)
            assert rejected.returncode != 0 and "invalid cargo fallback package for fd" in rejected.stderr, rejected.stderr
            assert not rejected.stdout, rejected.stdout
            (fixture / "bootstrap/tools.toml").write_text(source.read_text().replace(
                'apt-get = ["golang-go"]', 'apt-get = ["--reinstall"]',
            ))
            rejected = run(sys.executable, str(fixture / "scripts/dotfiles-config.py"), "--format", "shell", check=False)
            assert rejected.returncode != 0 and "invalid apt-get native packages for go" in rejected.stderr, rejected.stderr
            assert not rejected.stdout, rejected.stdout
            # A malformed or contradictory compatibility policy is rejected before any shell plan.
            catalog = source.read_text()
            compat = 'compatible = [">=2.35.0 <2.38.1", ">=2.38.2"]'
            for invalid in ('compatible = []', 'compatible = ">=2.35.0"',
                            'compatible = ["", ">=2.38.2"]',
                            'compatible = [">=2.38.2", "^2.35"]',
                            'compatible = ["<2.38.1"]'):
                (fixture / "bootstrap/tools.toml").write_text(catalog.replace(compat, invalid))
                rejected = run(sys.executable, str(fixture / "scripts/dotfiles-config.py"), "--format", "shell", check=False)
                assert rejected.returncode != 0 and "direnv" in rejected.stderr and "compatible" in rejected.stderr, rejected.stderr
                assert not rejected.stdout, rejected.stdout
            config = fixture / "runtime.toml"
            config.write_text("[tools]\nnode = true\n")
            for changed, diagnostic in (
                (catalog.replace('compatible = [">=24"]', 'compatible = [">=24 <26"]'), "single stable >= minimum"),
                (catalog.replace('compatible = [">=14.1.0"]', 'version = "14.1.0"'), "pin_reasons"),
                (catalog.replace('compatible = [">=24"]', 'compatible = [">=24"]\npreferred_version = "24"'), "already supplies the fallback"),
                (catalog.replace('compatible = [">=1.4.7"]', 'compatible = [">=1.4.7 <2"]'), "preferred version"),
                (catalog.replace('python_compatible = [">=3.12"]', 'python_compatible = [">=3.12 <4"]'), "bootstrap.python"),
                (catalog.replace('require_pin_reasons = true', 'require_pin_reasons = false'), "require_pin_reasons"),
                (catalog.replace('pin_reasons = { version = "Deterministic Lua formatting in CI and local tooling." }',
                                 'pin_reasons = { version = "" }'), "pin_reasons"),
            ):
                assert changed != catalog
                (fixture / "bootstrap/tools.toml").write_text(changed)
                rejected = run(sys.executable, str(fixture / "scripts/dotfiles-config.py"),
                               "--config", str(config), "--format", "shell", check=False)
                assert rejected.returncode != 0 and diagnostic in rejected.stderr, rejected.stderr
                assert not rejected.stdout, rejected.stdout
            (fixture / "bootstrap/tools.toml").write_text(catalog.replace(
                'runtime_minimums = { go = "1.26.5" }', 'runtime_minimums = { node = "24" }'))
            config.write_text("[tools]\nglow = true\n")
            rejected = run(sys.executable, str(fixture / "scripts/dotfiles-config.py"), "--config", str(config), "--format", "shell", check=False)
            assert rejected.returncode != 0 and "runtime minimums must refer to declared dependencies" in rejected.stderr, rejected.stderr
            assert not rejected.stdout, rejected.stdout
        btop = next(tool for tool in baseline["tools"] if tool["name"] == "btop")
        assert btop["version"] == "1.4.7" and btop["compatible"] == [">=1.4.7"]
        assert "starship" not in schema["properties"]["tools"]["properties"]
        chosen.write_text("[tools]\nstarship = true\n")
        retired = json.loads(run(*command, "--config", str(chosen), "--format", "plan").stdout)
        assert all(tool["name"] != "starship" for tool in retired["tools"])
        assert chosen.read_text() == "[tools]\nstarship = true\n"
        chosen.unlink()
        chosen.write_text("[tools]\nfzf = true\nshfmt = true\n")
        versioned = json.loads(run(*command, "--config", str(chosen), "--format", "plan").stdout)
        policies = {tool["name"]: tool for tool in versioned["tools"]}
        assert policies["fzf"]["compatible"] == [">=0.59.0"]
        assert policies["shfmt"]["compatible"] == ["=3.14.1"]
        chosen.write_text("[tools]\ngo = true\nglow = false\n")
        without_glow = json.loads(run(*command, "--config", str(chosen), "--format", "plan").stdout)
        assert next(tool for tool in without_glow["tools"] if tool["name"] == "go")["version"] == "1.26.2"
        chosen.write_text("[tools]\ngo = true\nglow = true\n")
        with_glow = json.loads(run(*command, "--config", str(chosen), "--format", "plan").stdout)
        names = [tool["name"] for tool in with_glow["tools"]]
        assert names.index("go") < names.index("glow")
        assert with_glow["tools"][names.index("go")]["version"] == "1.26.5"
        assert any(source["source"].endswith("tools.glow") for source in with_glow["runtime_requirements"]["go"]["sources"])
        chosen.unlink()
        assert next(tool for tool in baseline["tools"] if tool["name"] == "direnv")["compatible"] == [
            ">=2.35.0 <2.38.1", ">=2.38.2"]
        for version, ranges, approved in (
            ("1.10.0", [">=1.9 <2"], True),
            ("1.9.9", [">=1.10 <2"], False),
            ("2.38.1", [">=2.35.0 <2.38.1", ">=2.38.2"], False),
            ("2.38.2", ["=2.38.2"], True),
            ("2.38.1", [">=2.38.1 !=2.38.1"], False),
            ("2.38.2", ["<=2.38.2 >2.38.1"], True),
        ):
            result = run(*command, "--check-compatible", version, json.dumps(ranges), check=False)
            assert (result.returncode == 0) == approved, (version, ranges, result.stderr)
        platform_set = "macos" if sys.platform == "darwin" else "linux"
        native_tools = {"chrome-theme", "git", "git-worktree-hooks", "build"} | ({"yabai", "skhd", "borders"} if platform_set == "macos" else {"x11", "polybar", "bspwm", "bsdtar"})
        disabled_native = "yabai" if platform_set == "macos" else "polybar"
        assert baseline["sets"] == ["base", platform_set, "shell", "terminal"]
        assert {tool["name"] for tool in baseline["baseline"]["tools"]} == native_tools
        assert "mergiraf" in {tool["name"] for tool in baseline["tools"]}
        assert {"git", "zsh", "fzf", "tmux", "zellij", "kitty", "rasterminal"} <= {tool["name"] for tool in baseline["tools"]}
        assert baseline["settings"]["tools.wezterm"] is False
        assert "wezterm" not in baseline["setup"]
        assert "wezterm" not in {tool["name"] for tool in baseline["tools"]}
        assert "treehouse" not in {tool["name"] for tool in baseline["tools"]}
        assert "git-worktree-hooks" in {tool["name"] for tool in baseline["tools"]}
        assert baseline["settings"]["codex.github_enabled"] is False
        assert baseline["settings"]["codex.easypost"] is False
        assert baseline["settings"]["features.nvim_ghlite"] is False
        assert "publisher" not in {tool["name"] for tool in baseline["tools"]}
        assert "studio" not in {tool["name"] for tool in baseline["tools"]}
        assert "source-code" not in {tool["name"] for tool in baseline["tools"]}
        config = home / ".config/dotfiles/config.toml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text('[tools]\ngit-delta = false\n')
        view_plan = json.loads(run(*command, "--format", "plan").stdout)
        viewers = {tool["name"] for tool in view_plan["tools"]}
        assert "lumis" in viewers and "bat" not in viewers
        assert "delta-theme" not in view_plan["setup"]
        config.write_text('[tools]\nwezterm = true\n')
        for host in ("macos", "linux"):
            wezterm = json.loads(run(*command, "--platform", host, "--format", "json").stdout)
            assert wezterm["settings"]["tools.wezterm"] is True
            assert "wezterm" in wezterm["setup"]
        sets = config.parent / "sets"
        sets.mkdir(parents=True)
        (sets / "inline-review.toml").write_text('[features]\nnvim_ghlite = true\n')
        config.write_text('sets = ["inline-review"]\n')
        inline = json.loads(run(*command, "--format", "json").stdout)
        assert inline["settings"]["features.nvim_ghlite"] is True
        config.write_text('sets = ["inline-review"]\n[features]\nnvim_ghlite = false\n')
        assert json.loads(run(*command, "--format", "json").stdout)["settings"]["features.nvim_ghlite"] is False
        config.write_text('[features]\nnvim_ghlite = "true"\n')
        invalid_feature = run(*command, "--format", "json", check=False)
        assert invalid_feature.returncode != 0 and "features.nvim_ghlite must be true or false" in invalid_feature.stderr
        config.write_text('sets = ["publisher"]\n')
        octo = json.loads(run(*command, "--platform", "macos", "--format", "json").stdout)
        octo_names = [tool["name"] for tool in octo["tools"]]
        assert "publisher" in octo_names
        assert all(octo_names.index(dependency) < octo_names.index("publisher") for dependency in ("git", "gh", "go", "bun"))
        assert not any("octo" in target for target in octo["setup"]), "Configuration must not install or start the service"
        linux_octo=json.loads(run(*command,"--platform","linux","--format","json").stdout)
        assert "publisher" in {tool["name"] for tool in linux_octo["tools"]}
        config.write_text('sets = ["publisher"]\n[tools]\npublisher = false\n')
        disabled = json.loads(run(*command, "--platform", "macos", "--format", "json").stdout)
        assert "publisher" not in {tool["name"] for tool in disabled["tools"]}
        config.write_text('sets = ["octo-manager"]\n')
        retired_set = run(*command, "--format", "json", check=False)
        assert retired_set.returncode != 0 and "octo-manager" in retired_set.stderr, retired_set.stderr
        config.write_text('[tools]\nocto-manager = true\n')
        retired_setting = run(*command, "--format", "json", check=False)
        assert retired_setting.returncode != 0 and "unknown setting tools.octo-manager" in retired_setting.stderr, retired_setting.stderr
        config.write_text('[tools]\nsource-code = true\n')
        for host in ("macos", "linux"):
            profile = json.loads(run(*command, "--platform", host, "--format", "json").stdout)
            names = [tool["name"] for tool in profile["tools"]]
            assert "source-code" in names and "publisher" not in names
            assert not any("octo" in target for target in profile["setup"])
        config.write_text('[tools]\nsource-code = true\npublisher = false\n')
        without_octo = json.loads(run(*command, "--format", "json").stdout)
        assert "source-code" in {tool["name"] for tool in without_octo["tools"]}
        config.write_text('sets = ["workstation"]\n')
        workstation = json.loads(run(*command, "--format", "json").stdout)
        names = [tool["name"] for tool in workstation["tools"]]
        assert {"intent", "keylease", "studio", "takumi", "markdown-it", "poppler"} <= set(names)
        assert names.index("git") < names.index("studio")
        assert names.index("go") < names.index("intent") and names.index("go") < names.index("keylease")
        assert "studio" in workstation["sets"]
        assert "stagehand" not in names
        for host in ("macos", "linux"):
            config.write_text('sets = ["studio", "publisher", "worktrees"]\n')
            standalone = json.loads(run(*command, "--platform", host, "--format", "json").stdout)
            names = [tool["name"] for tool in standalone["tools"]]
            assert {"studio", "neovim", "rust", "git-worktree-hooks", "lsof"} <= set(names)
            assert not {"publisher", "stagehand", "codex", "intent"} & set(names)
            assert set(standalone["projects"]) == {"studio"}
        for host in ("macos", "linux"):
            config.write_text('sets = ["rich-preview"]\n')
            preview_plan = json.loads(run(*command, "--platform", host, "--format", "plan").stdout)
            preview_tools = [tool["name"] for tool in preview_plan["tools"]]
            assert {"takumi", "takumi-core", "preview-mono-font", "markdown-it", "poppler"} <= set(preview_tools)
            assert preview_tools.index("node") < preview_tools.index("takumi")
            config.write_text('sets = ["rich-preview"]\n[tools]\ntakumi = false\n')
            reduced_preview = json.loads(run(*command, "--platform", host, "--format", "plan").stdout)
            assert "takumi" not in {tool["name"] for tool in reduced_preview["tools"]}
        config.write_text('sets = ["ai"]\n')
        ai = json.loads(run(*command, "--format", "json").stdout)
        assert "studio" not in {tool["name"] for tool in ai["tools"]}
        assert "studio" not in ai["projects"]
        config.write_text('sets = ["workstation"]\n[tools]\nstudio = false\n')
        without_studio = json.loads(run(*command, "--format", "json").stdout)
        assert "studio" not in {tool["name"] for tool in without_studio["tools"]}
        assert "studio" not in without_studio["projects"]
        config.write_text('[tools]\nstudio = true\n')
        for host in ("macos", "linux"):
            direct = json.loads(run(*command, "--platform", host, "--format", "json").stdout)
            studio = next(tool for tool in direct["tools"] if tool["name"] == "studio")
            assert studio["installer"] == "studio"
            direct_names = [tool["name"] for tool in direct["tools"]]
            assert all(direct_names.index(dependency) < direct_names.index("studio")
                       for dependency in ("git", "bun", "go", "gh", "lsof", "sqlite3", "rust"))
            assert not {"pi", "publisher", "beads"} & {tool["name"] for tool in direct["tools"]}
            assert not any("studio" in target for target in direct["setup"]), "Configuration must not download or install Studio"

        check_runtime_requirements(home, env, run, command, config)
        config.write_text('sets = ["workstation"]\n[tools]\nkeylease = false\n')
        selected = json.loads(run(*command, "--format", "json").stdout)
        assert "keylease" not in {tool["name"] for tool in selected["tools"]}
        assert "intent" in {tool["name"] for tool in selected["tools"]}
        config.write_text('[tools]\nkeylease = true\n')
        minimal = json.loads(run(*command, "--format", "json").stdout)
        names = [tool["name"] for tool in minimal["tools"]]
        assert names.index("build") < names.index("keylease")
        assert "intent" not in names
        config.write_text('sets = ["worktrees"]\n')
        worktrees = json.loads(run(*command,"--format","json").stdout)
        selected = {tool["name"] for tool in worktrees["tools"]}
        assert {"stagehand","git","lsof","sqlite3"} <= selected
        assert "worktree-policy" not in selected
        assert "treehouse" not in selected
        config.write_text('sets = ["ai"]\n')
        agents = json.loads(run(*command, "--format", "json").stdout)
        selected = {tool["name"] for tool in agents["tools"]}
        assert "stagehand" in selected and "treehouse" not in selected
        config.write_text('sets = ["ai"]\n[tools]\nworktree-policy = false\n')
        legacy = json.loads(run(*command,"--format","json").stdout)
        assert "stagehand" in {tool["name"] for tool in legacy["tools"]}
        assert "worktree-policy" not in selected
        config.write_text('sets = ["ai"]\n[tools]\ntreehouse = true\n')
        legacy = json.loads(run(*command, "--format", "json").stdout)
        assert "stagehand" in {tool["name"] for tool in legacy["tools"]}
        assert "treehouse" not in {tool["name"] for tool in legacy["tools"]}
        config.write_text("[tools]\ntmux = false\ngit-worktree-hooks = false\nmergiraf = false\n")
        reduced = json.loads(run(*command, "--format", "json").stdout)
        assert "tmux" not in {tool["name"] for tool in reduced["tools"]}
        assert "tmux-config" not in reduced["setup"]
        assert "git-worktree-hooks" not in {tool["name"] for tool in reduced["tools"]}
        assert "git" in {tool["name"] for tool in reduced["tools"]}
        assert "mergiraf" not in {tool["name"] for tool in reduced["tools"]}
        assert "mergiraf-config" not in reduced["setup"]
        for host in ("macos", "linux"):
            fresh = json.loads(run(*command, "--platform", host, "--format", "json").stdout)
            fresh_tools = {tool["name"] for tool in fresh["tools"]}
            assert {"git", "zsh", "zellij"} <= fresh_tools
            assert ("borders" in fresh_tools) == (host == "macos"), fresh_tools
            assert "git" in fresh["baseline"]["setup"]
            assert "tmux" not in {tool["name"] for tool in fresh["tools"]}
            assert "mergiraf-config" not in fresh["setup"]
        (sets / "my-workstation.toml").write_text('sets = ["workstation", "easypost"]\n[tools]\nmermaid = true\n')
        config.write_text('sets = ["my-workstation"]\n[tools]\nmermaid = false\n' + disabled_native + ' = false\n[zellij]\nsource = "main"\n')
        selected = json.loads(run(*command, "--format", "json").stdout)
        assert "source-code" in {tool["name"] for tool in selected["tools"]}
        assert "source-code-config" in selected["setup"]
        source_code = selected["projects"]["source-code"]
        assert source_code["repository"] == "https://github.com/lanej/source-code.git"
        assert source_code["path"] == "~/src/source-code" and source_code["lifecycle"] == "stateless"
        assert selected["sets"] == ["base", platform_set, "shell", "terminal", "editor", "development", "ai", "studio", "rich-preview", "workstation", "easypost", "my-workstation"]
        assert {tool["name"] for tool in selected["baseline"]["tools"]} == native_tools - {disabled_native}
        assert selected["settings"]["tools.mermaid"] is False
        assert selected["settings"]["codex.easypost"] is True
        assert {"neovim", "codex", "zellij", "ep-direnv", "bedrock"} <= {tool["name"] for tool in selected["tools"]}
        assert "bedrock-router" in selected["post"] and "bedrock-router" not in selected["setup"]
        assert "bedrock-router" not in baseline["post"]
        names = [tool["name"] for tool in selected["tools"]]
        assert "mergiraf" in names
        assert names.index("rust") < names.index("zellij") and len(names) == len(set(names))
        assert selected["sources"]["tools.mermaid"] == str(config.resolve())
        preview = tomllib.loads(run("make", "--no-print-directory", "config").stdout)
        assert preview["zellij"]["source"] == "main"
        plan = json.loads(run("make", "--no-print-directory", "plan").stdout)
        assert plan["tools"] == selected["tools"] and plan["setup"] == selected["setup"]
        assert plan["baseline"] == selected["baseline"]
        previous_config = config.read_text()
        config.write_text('sets = ["workstation"]\n[tools]\nsource-code = false\n')
        disabled_source = json.loads(run(*command, "--format", "json").stdout)
        assert "source-code" not in disabled_source["projects"]
        assert "source-code-config" not in disabled_source["setup"]
        config.write_text('sets = ["easypost"]\n[tools]\nbedrock = false\n')
        disabled_bedrock = json.loads(run(*command, "--format", "json").stdout)
        assert "bedrock-router" not in disabled_bedrock["post"]
        assert "bedrock-credentials" not in disabled_bedrock["prepare"]
        config.write_text(previous_config)

        # Exercise the real Make -> bootstrap -> installer path. Only compilation
        # and release downloads are fixtures; the installed binaries and source
        # transitions are observable outputs of the real installers.
        executables = home / "fixture"
        executables.mkdir()
        release = b'#!/bin/sh\necho "zellij 0.45.1"\n'
        with tarfile.open(executables / "release.tar.gz", "w:gz") as archive:
            member = tarfile.TarInfo("zellij")
            member.mode = 0o755
            member.size = len(release)
            archive.addfile(member, io.BytesIO(release))
        (executables / "release.sha256sum").write_text(hashlib.sha256(release).hexdigest() + "  target/zellij\n")
        driver = executables / "driver"
        driver.write_text(f"#!{sys.executable}\n" + r'''
import os
from pathlib import Path
import shutil
import sys
import tomllib
home = Path(os.environ["HOME"])
args = sys.argv[1:]
name = Path(sys.argv[0]).name
if name == "rustup":
    if args[:2] == ["toolchain", "install"]:
        assert args == ["toolchain", "install", "1.95.0", "--profile", "minimal"], args
    elif args[:2] == ["target", "add"]:
        assert args[-1] == "wasm32-wasip1", args
    elif args[:4] == ["run", "1.95.0", "cargo", "build"]:
        assert "--locked" in args, args
        manifest = Path(args[args.index("--manifest-path") + 1])
        package = tomllib.loads(manifest.read_text())["package"]["name"]
        assert package in ("dotfiles-pane-navigation", "dotfiles-command-prompt"), package
        destination = Path(os.environ["CARGO_TARGET_DIR"]) / "wasm32-wasip1/release" / (package + ".wasm")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"\0asmfixture")
    else:
        raise AssertionError(args)
elif name == "cargo":
    if args[:1] == ["build"]:
        assert "--locked" in args and "--release" in args, args
        assert args[args.index("-p") + 1] == "lane-zellij", args
        (home / "helpers-built").touch()
    else:
        assert args[:2] == ["+1.95.0", "install"] and "--locked" in args, args
        assert args[args.index("--rev") + 1] == "bf517077c848d91f75091f66d1996cfeb84f4732", args
        destination = Path(args[args.index("--root") + 1]) / "bin/zellij"
        destination.parent.mkdir(parents=True)
        destination.write_text('#!/bin/sh\necho "zellij 0.46.0"\n')
        destination.chmod(0o755)
elif name == "curl":
    url = args[1]
    assert url.startswith("https://github.com/zellij-org/zellij/releases/download/v0.45.1/zellij-"), url
    source = "release.sha256sum" if url.endswith(".sha256sum") else "release.tar.gz"
    shutil.copyfile(home / "fixture" / source, args[args.index("-o") + 1])
else:
    raise AssertionError(sys.argv)
''')
        driver.chmod(0o755)
        for name in ("rustup", "cargo", "curl"):
            (executables / name).symlink_to(driver)
        env["PATH"] = f"{executables}:{env['PATH']}"
        run("make", "--no-print-directory", "zellij-runtime")
        installed = home / ".local/bin/zellij"
        assert run(str(installed), "--version").stdout.strip() == "zellij 0.46.0"
        assert (home / "helpers-built").exists(), "Full installation skipped native helpers"
        for plugin in ("pane-navigation", "command-prompt"):
            assert (home / f".local/share/zellij/plugins/{plugin}.wasm").read_bytes() == b"\0asmfixture"

        # A later set overrides earlier sets, and explicit local values win.
        config.write_text('sets = ["shell", "terminal", "personal"]\n[codex]\ngithub_enabled = false\n[zellij]\nsource = "release"\n')
        overridden = tomllib.loads(run(*command).stdout)
        assert overridden["codex"]["github_enabled"] is False
        assert overridden["codex"]["easypost"] is False
        assert overridden["zellij"]["source"] == "release"
        run("make", "--no-print-directory", "zellij-runtime")
        assert run(str(installed), "--version").stdout.strip() == "zellij 0.45.1"

        # An explicit alternate config is also shared by Make and bootstrap.
        alternate = home / "personal.toml"
        alternate.write_text('sets = ["personal"]\n[zellij]\nsource = "main"\n')
        explicit = run("make", "--no-print-directory", "config", f"DOTFILES_CONFIG={alternate}")
        assert tomllib.loads(explicit.stdout)["codex"]["github_enabled"] is True
        permissions = run("make", "--no-print-directory", "-n", "codex-permissions", f"DOTFILES_CONFIG={alternate}")
        assert '--github-enabled "true"' in permissions.stdout
        run("make", "--no-print-directory", "zellij-runtime", f"DOTFILES_CONFIG={alternate}")
        assert run(str(installed), "--version").stdout.strip() == "zellij 0.46.0"
        env["DOTFILES_CONFIG"] = os.path.relpath(alternate, ROOT)
        propagated = run("bash", "-ec", 'source ./bootstrap.sh; load_dotfiles_config; cd /; python3 "$1/scripts/dotfiles-config.py"', "config-test", str(ROOT))
        assert tomllib.loads(propagated.stdout)["codex"]["github_enabled"] is True
        env.pop("DOTFILES_CONFIG")
        config.write_text('[tools]\nzellij = true\n')
        names = [tool["name"] for tool in json.loads(run(*command, "--format", "json").stdout)["tools"]]
        assert names.index("jq") < names.index("zellij")
        for dependency in ("rust", "jq"):
            config.write_text(f'[tools]\nzellij = true\n{dependency} = false\n')
            blocked = run("make", "--no-print-directory", "zellij-runtime", check=False)
            assert blocked.returncode != 0 and f"requires tools.{dependency}" in blocked.stderr
        config.write_text('[tools]\nmergiraf = true\n')
        merge_plan = json.loads(run(*command, "--format", "json").stdout)
        merge_names = [tool["name"] for tool in merge_plan["tools"]]
        assert merge_names.index("rust") < merge_names.index("mergiraf")
        assert merge_names.index("git") < merge_names.index("mergiraf")
        assert "git" in merge_plan["setup"]
        assert merge_plan["setup"].index("git") < merge_plan["setup"].index("mergiraf-config")
        config.write_text('[tools]\nmergiraf = true\nrust = false\n')
        blocked = run(*command, check=False)
        assert blocked.returncode != 0 and "requires tools.rust" in blocked.stderr
        tools = schema["properties"]["tools"]["properties"]
        config.write_text("[tools]\n" + "".join(
            f"{name} = {'true' if name in ('stylua', 'node') else 'false'}\n" for name in tools
        ))
        macos = json.loads(run(*command, "--platform", "macos", "--format", "json").stdout)
        assert {tool["name"] for tool in macos["tools"]} == {"node", "stylua"}
        blocked = run(*command, "--platform", "linux", check=False)
        assert blocked.returncode != 0 and "tools.stylua requires tools.rust" in blocked.stderr
        config.write_text('sets = ["typo"]\n')
        before = installed.read_bytes()
        rejected = run("make", "--no-print-directory", "zellij-runtime", check=False)
        assert rejected.returncode != 0 and "unknown configuration set 'typo'" in rejected.stderr
        assert installed.read_bytes() == before
        print("PASS: Make and bootstrap compose explicit sets, install the selected Zellij source, and reject unknown sets.")


if __name__ == "__main__":
    main()
