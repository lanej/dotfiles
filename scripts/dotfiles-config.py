#!/usr/bin/env python3
"""Compose the native OS baseline with explicit dotfiles configuration sets."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys

from runtime_requirements import RUNTIMES, add_requirements, combined_requirements, version_key

try:
    import tomllib
except ImportError:
    sys.exit("dotfiles-config: Python 3.11+ is required; run bash bootstrap.sh first")


ROOT = Path(__file__).resolve().parents[1]
# One field definition drives runtime validation, exports, and the editor schema.
SETTINGS = {
    "project_updates.paseo": {
        "type": bool,
        "default": False,
        "machine_only": True,
        "description": "Include Paseo in project updates. Set this on the machine, independently of sets.",
    },
    "features.nvim_ghlite": {
        "type": bool,
        "description": "Use ghlite for inline Neovim PR reviews instead of the default Octo review UI.",
    },
    "codex.github_enabled": {
        "type": bool,
        "variable": "DOTFILES_CODEX_GITHUB_ENABLED",
        "description": "Enable the Codex GitHub app and its plugins. False keeps GitHub access through gh.",
    },
    "codex.easypost": {
        "type": bool,
        "variable": "DOTFILES_CODEX_EASYPOST",
        "description": "Apply EasyPost integration restrictions and supplemental Codex guidance.",
    },
    "zellij.source": {
        "type": str,
        "enum": ("patched", "release", "main"),
        "variable": "DOTFILES_ZELLIJ_SOURCE",
        "description": "Runtime source: patched installs the pinned lanej/zellij fork with native fixes; release uses upstream stable; main builds pinned upstream without the fork's fixes.",
    },
}
SET_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
TOOL_FILE = ROOT / "bootstrap/tools.toml"
# Capability recipes stay beside their consumers; all other tools remain legacy.
TOOL_FILES = (TOOL_FILE, ROOT / "tools/beads/tool.toml")


def load_tools():
    tools, sources = {}, {}
    for source in TOOL_FILES:
        recipes = tomllib.loads(source.read_text())["tools"]
        if source != TOOL_FILE and set(recipes) != {"beads"}:
            raise ValueError(f"{source}: expected only the Beads recipe")
        for name, recipe in recipes.items():
            if name in tools:
                raise ValueError(f"{source}: duplicate tool {name!r}; already defined in {sources[name]}")
            tools[name], sources[name] = recipe, source
    return tools, sources


TOOLS, TOOL_SOURCES = load_tools()
INSTALLERS = {"studio", "approval-cli", "beads", "package", "system", "config", "build", "rust", "go", "zellij", "font", "git-worktree-hooks", "worktree-policy", "worktree-manager", "treehouse", "firstmate", "macos-window-tool", "npm", "octo-manager"}
HOOKS = {"directory-picker", "github-auth", "bedrock-credentials", "bedrock-router", "agent-status-broker", "kitty-terminfo", "neovim", "atuin-sync", "sql-formatters", "zellij-status", "zellij-copy-hop"}
NPM_PACKAGE = r"(?:@[a-z0-9_.-]+/)?[a-z0-9_.-]+"
NATIVE_MANAGERS = {"apt-get", "brew", "dnf", "pacman", "yay"}
NATIVE_PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+@-]*(?:/[A-Za-z0-9][A-Za-z0-9_.+@-]*)*")
PACKAGE_FALLBACKS = {
    "cargo": ("rust", SET_NAME.pattern),
    "go": ("go", r"[a-z0-9.-]+(?:/[a-zA-Z0-9_.-]+)+"),
    "npm": ("node", NPM_PACKAGE),
}
for tool, recipe in TOOLS.items():
    SETTINGS[f"tools.{tool}"] = {
        "type": bool,
        "description": recipe.get("description", f"Enable the {tool} bootstrap recipe."),
    }


def package_fallback(name, recipe):
    """Return the validated fallback and the package argument used by its installer."""
    fallback = recipe.get("fallback")
    if fallback is None:
        return ()
    source = TOOL_SOURCES[name]
    if (recipe.get("installer", "package") != "package" or not isinstance(fallback, dict)
            or set(fallback) - {"via", "package"}):
        raise ValueError(f"{source}: invalid package fallback for {name}")
    via = fallback.get("via")
    if not isinstance(via, str) or via not in PACKAGE_FALLBACKS:
        raise ValueError(f"{source}: unknown package fallback for {name}")
    runtime, pattern = PACKAGE_FALLBACKS[via]
    package = fallback.get("package", recipe.get("package", name))
    if not isinstance(package, str) or not re.fullmatch(pattern, package) or package.startswith("-"):
        raise ValueError(f"{source}: invalid {via} fallback package for {name}")
    if runtime not in recipe.get("requires", []):
        raise ValueError(f"{source}: {via} fallback for {name} requires tools.{runtime}")
    return via, package


def native_package_rows():
    rows = []
    seen = set()
    for name, recipe in TOOLS.items():
        packages = recipe.get("native_packages", {})
        if not isinstance(packages, dict) or packages.keys() - NATIVE_MANAGERS:
            raise ValueError(f"{TOOL_SOURCES[name]}: invalid native package manager for {name}")
        package = recipe.get("package", name)
        if packages and (not isinstance(package, str) or not SET_NAME.fullmatch(package)):
            raise ValueError(f"{TOOL_SOURCES[name]}: invalid native package key for {name}")
        for manager, names in packages.items():
            if (not isinstance(names, list) or not names
                    or any(not isinstance(value, str) or not NATIVE_PACKAGE.fullmatch(value) for value in names)):
                raise ValueError(f"{TOOL_SOURCES[name]}: invalid {manager} native packages for {name}")
            if recipe.get("installer", "package") in {"package", "go"} and len(names) != 1:
                raise ValueError(f"{TOOL_SOURCES[name]}: versioned tool {name} needs one {manager} native package")
            if (package, manager) in seen:
                raise ValueError(f"{TOOL_SOURCES[name]}: duplicate {manager} native recipe for {package}")
            seen.add((package, manager))
            rows.append("\t".join((package, manager, " ".join(names))))
    return "\n".join(rows)


def tool_plan(values, origins, specified, host, requirements=None):
    """Resolve a concrete ordered tool plan; explicit disables constrain dependencies."""
    ordered, visiting = [], []

    def enable(name, required_by=None):
        if name not in TOOLS:
            raise ValueError(f"unknown tool dependency {name!r}")
        key = f"tools.{name}"
        if required_by and key in specified and values[key] is False:
            raise ValueError(f"tools.{required_by} requires tools.{name}, explicitly disabled in {origins[key]}")
        if name in visiting:
            raise ValueError("tool dependency cycle: " + " -> ".join([*visiting, name]))
        if name in ordered:
            return
        recipe = TOOLS[name]
        if recipe.get("platform", host) != host:
            raise ValueError(f"tools.{name} requires {recipe['platform']}; this host is {host}")
        if recipe.get("installer", "package") not in INSTALLERS:
            raise ValueError(f"{TOOL_SOURCES[name]}: unknown installer for {name}")
        package = recipe.get("package", name)
        version = recipe.get("version", "-")
        package_pattern = NPM_PACKAGE if recipe.get("installer") == "npm" else SET_NAME.pattern
        if not isinstance(package, str) or not re.fullmatch(package_pattern, package):
            raise ValueError(f"{TOOL_SOURCES[name]}: invalid package name for {name}")
        if not isinstance(version, str) or (version != "-" and not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,2}", version)):
            raise ValueError(f"{TOOL_SOURCES[name]}: invalid version for {name}")
        if recipe.get("installer", "package") in {"package", "rust", "go", "npm"} and version == "-":
            raise ValueError(f"{TOOL_SOURCES[name]}: missing version for {name}")
        package_fallback(name, recipe)
        for target in recipe.get("setup", []):
            if not isinstance(target, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", target):
                raise ValueError(f"{TOOL_SOURCES[name]}: invalid setup target for {name}")
        for phase in ("prepare", "post"):
            if any(hook not in HOOKS for hook in recipe.get(phase, [])):
                raise ValueError(f"{TOOL_SOURCES[name]}: unknown {phase} hook for {name}")
        visiting.append(name)
        dependencies = [*recipe.get("requires", []), *recipe.get(f"requires_{host}", [])]
        if name == "zellij" and values["zellij.source"] == "release":
            dependencies = []
        for dependency in dependencies:
            enable(dependency, name)
        visiting.pop()
        if not values[key]:
            values[key] = True
            origins[key] = f"required by tools.{required_by}"
        ordered.append(name)

    for name, requirement in (requirements or {}).items():
        key = f"tools.{name}"
        source = ", ".join(entry["source"] for entry in requirement["sources"])
        if key in specified and values[key] is False:
            raise ValueError(f"{source} requires tools.{name}, explicitly disabled in {origins[key]}")
        if not values[key]:
            values[key] = True
            origins[key] = f"required by {source}"
        enable(name)
    for name in TOOLS:
        if values[f"tools.{name}"]:
            enable(name)
    plan = [{"name": name, **TOOLS[name]} for name in ordered]
    for tool in plan:
        if requirement := (requirements or {}).get(tool["name"]):
            if version_key(requirement["minimum"]) > version_key(tool["version"]):
                tool["version"] = requirement["minimum"]

    def phase(key):
        return list(dict.fromkeys(value for tool in plan for value in tool.get(key, [])))

    return plan, phase("setup"), phase("prepare"), phase("post")


def read(path):
    with path.open("rb") as stream:
        return tomllib.load(stream)


def validate(document, path, *, machine=False):
    selected = document.get("sets", [])
    if not isinstance(selected, list) or any(
            not isinstance(name, str) or not SET_NAME.fullmatch(name) for name in selected):
        raise ValueError(f"{path}: sets must be an array of simple lowercase set names")
    values = {}
    legacy_paseo = None
    for section, fields in document.items():
        if section == "sets":
            continue
        if not isinstance(fields, dict):
            raise ValueError(f"{path}: unknown setting {section}")
        if section not in {key.split(".")[0] for key in SETTINGS}:
            raise ValueError(f"{path}: unknown section {section}")
        for name, value in fields.items():
            key = f"{section}.{name}"
            if machine and key == "tools.paseo":
                if type(value) is not bool:
                    raise ValueError(f"{path}: {key} must be true or false")
                legacy_paseo = value
                continue
            if key not in SETTINGS:
                raise ValueError(f"{path}: unknown setting {key}")
            if SETTINGS[key].get("machine_only") and not machine:
                raise ValueError(f"{path}: {key} belongs in the machine configuration, outside sets")
            expected, choices = SETTINGS[key]["type"], SETTINGS[key].get("enum")
            if type(value) is not expected or (choices and value not in choices):
                allowed = ", ".join(choices) if choices else "true or false"
                raise ValueError(f"{path}: {key} must be {allowed}")
            values[key] = value
    if legacy_paseo is not None:
        values.setdefault("project_updates.paseo", legacy_paseo)
    return selected, values


def resolve(path, environment, explicit=False, host="linux"):
    for legacy in ("IS_EASYPOST", "BOOTSTRAP_MERMAID"):
        if legacy in environment:
            raise ValueError(f"{legacy} is retired; select sets or settings in {path}")
    values = {f"tools.{name}": False for name in TOOLS}
    origins = {key: "not selected" for key in values}
    for key, definition in SETTINGS.items():
        if "default" in definition:
            values[key] = definition["default"]
            origins[key] = "default"
    applied, visiting, specified = [], [], set()
    repository_sets = ROOT / "config/sets"
    local_sets = path.parent / "sets" if path is not None else None

    def merge(settings, source):
        values.update(settings)
        origins.update({key: str(source) for key in settings})
        specified.update(settings)

    def apply(name):
        if name in visiting:
            raise ValueError("configuration set cycle: " + " -> ".join([*visiting, name]))
        if name in applied:
            return
        # The repository baseline always supplies the defaults. Local sets may
        # override other names, or compose them into a machine/role preset.
        source = repository_sets / f"{name}.toml"
        if name != "base" and local_sets is not None and (local_sets / f"{name}.toml").exists():
            source = local_sets / f"{name}.toml"
        if not source.is_file():
            raise ValueError(f"unknown configuration set {name!r} (requested by {visiting[-1] if visiting else path})")
        selected, settings = validate(read(source), source)
        visiting.append(name)
        for parent in selected:
            apply(parent)
        visiting.pop()
        merge(settings, source)
        applied.append(name)

    apply("base")
    apply(host)
    baseline_sets = applied.copy()
    baseline_keys = {key for key in specified if key.startswith("tools.")}
    # rationale: Shell and terminal tools are installation defaults; the Python-free
    # baseline remains usable before optional binaries and plugins are installed.
    apply("shell")
    apply("terminal")
    # A missing conventional file uses the defaults. An explicitly selected
    # DOTFILES_CONFIG must exist, so a typo cannot silently change policy.
    document = {}
    if path is not None and (path.exists() or explicit or "DOTFILES_CONFIG" in environment):
        document = read(path)
    selected, overrides = validate(document, path, machine=True)
    for name in selected:
        apply(name)
    merge(overrides, path)
    missing = SETTINGS.keys() - values.keys()
    if missing:
        raise ValueError("missing settings: " + ", ".join(sorted(missing)))
    # Keep the Git/native baseline separate from default shell and terminal tools.
    # The Python-free Make baseline is generated separately from built-in sets.
    baseline_values = {key: value if not key.startswith("tools.") or key in baseline_keys else False
                       for key, value in values.items()}
    baseline_specified = {key for key in specified if key in baseline_keys or values[key] is False}
    baseline_plan, baseline_setup, baseline_prepare, baseline_post = tool_plan(
        baseline_values, origins.copy(), baseline_specified, host)
    # Generated native targets never depend on a particular machine's installed projects.
    runtime_requirements = combined_requirements(environment=environment) if path is not None else {}
    plan, setup, prepare, post = tool_plan(values, origins, specified, host, runtime_requirements)
    for tool in plan:
        if tool["name"] in RUNTIMES:
            add_requirements(runtime_requirements, {tool["name"]: TOOLS[tool["name"]]["version"]},
                             f"{TOOL_FILE} tools.{tool['name']}")
    all_setup = list(dict.fromkeys(target for recipe in TOOLS.values() for target in recipe.get("setup", [])))
    if any(not isinstance(target, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", target) for target in all_setup):
        raise ValueError(f"{TOOL_FILE}: invalid setup target")
    return {"sets": applied, "settings": values, "sources": origins, "config": str(path) if path is not None else None,
            "tools": plan, "setup": setup, "prepare": prepare, "post": post,
            "runtime_requirements": runtime_requirements,
            "all_setup": all_setup,
            "baseline": {"sets": baseline_sets, "tools": baseline_plan, "setup": baseline_setup,
                         "prepare": baseline_prepare, "post": baseline_post}}


def editor_schema():
    _, defaults = validate(read(ROOT / "config/sets/base.toml"), ROOT / "config/sets/base.toml")
    properties = {
        "sets": {
            "type": "array",
            "description": "Compose named sets in order, then apply this file's individual settings. Local sets are supported; existence and dependency cycles are checked at runtime.",
            "items": {
                "type": "string",
                "pattern": f"^{SET_NAME.pattern}$",
                "anyOf": [
                    {"enum": sorted(path.stem for path in (ROOT / "config/sets").glob("*.toml"))},
                    {"type": "string"},
                ],
            },
        },
    }
    for key, definition in SETTINGS.items():
        section, name = key.split(".")
        group = properties.setdefault(section, {
            "type": "object", "additionalProperties": False, "properties": {},
        })
        field = {
            "type": {bool: "boolean", str: "string"}[definition["type"]],
            "description": definition["description"],
        }
        if not key.startswith("tools."):
            field["default"] = definition["default"] if "default" in definition else defaults[key]
        if "enum" in definition:
            field["enum"] = list(definition["enum"])
        group["properties"][name] = field
    return {
        "$schema": "http://json-schema.org/draft-04/schema#",
        "title": "Dotfiles configuration",
        "description": "Machine settings and reusable sets. Individual properties override selected sets. All fields are optional; omitted values inherit the native OS baseline and selected sets.",
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
    }


def literal(value):
    return json.dumps(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="use an alternate machine configuration")
    parser.add_argument("--platform", help="native OS for the plan (macos or linux); defaults to this host")
    parser.add_argument("--format", choices=("toml", "json", "plan", "make", "shell", "schema", "make-targets", "native-packages"), default="toml")
    options = parser.parse_args()
    native_packages = native_package_rows()
    if options.format == "native-packages":
        print(native_packages)
        return
    if options.format == "schema":
        print(json.dumps(editor_schema(), indent=2))
        return
    if options.format == "make-targets":
        print("# Generated from built-in sets and the tool catalog; no machine configuration is read.")
        print("# Regenerate: python3 scripts/dotfiles-config.py --format make-targets > config/targets.mk")
        for host, uname in (("macos", "Darwin"), ("linux", "Linux")):
            native = resolve(None, {}, host=host)
            print(f"DOTFILES_NATIVE_SET_{uname} := {host}")
            print(f"DOTFILES_NATIVE_TARGETS_{uname} := {' '.join(native['baseline']['setup'])}")
        print(f".PHONY: {' '.join(native['all_setup'])}")
        return
    directory = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    path = Path(options.config or os.environ.get("DOTFILES_CONFIG", str(directory / "dotfiles/config.toml"))).expanduser().resolve()
    platform = (options.platform or sys.platform).lower()
    host = "macos" if platform == "darwin" else platform
    if host not in {"macos", "linux"}:
        raise ValueError(f"unsupported OS {host!r}; expected macos or linux")
    result = resolve(path, os.environ, explicit=options.config is not None, host=host)
    if options.format == "json":
        print(json.dumps(result, indent=2))
    elif options.format == "plan":
        print(json.dumps({key: result[key] for key in ("baseline", "sets", "tools", "runtime_requirements", "setup", "prepare", "post")}, indent=2))
    elif options.format in ("make", "shell"):
        if options.format == "shell" and (options.config is not None or "DOTFILES_CONFIG" in os.environ):
            # Bootstrap changes directories when it invokes Make. Carry the
            # same absolute file forward, including when selected relatively.
            print(f"export DOTFILES_CONFIG={shlex.quote(str(path))}")
        for key, definition in SETTINGS.items():
            variable = definition.get("variable")
            if not variable:
                continue
            value = result["settings"][key]
            text = str(value).lower() if isinstance(value, bool) else value
            print(f"{variable}={shlex.quote(text) if options.format == 'shell' else text}")
        for variable, values in (
            ("DOTFILES_TOOLS", [tool["name"] for tool in result["tools"]]),
            ("DOTFILES_SETUP_TARGETS", result["setup"]),
            ("DOTFILES_BASE_TARGETS", result["baseline"]["setup"]),
            ("DOTFILES_CONFIG_TARGETS", result["all_setup"]),
            ("DOTFILES_PREPARE_HOOKS", result["prepare"]),
            ("DOTFILES_POST_HOOKS", result["post"]),
        ):
            print(f"{variable}={shlex.quote(','.join(values)) if options.format == 'shell' else ','.join(values)}")
        if options.format == "shell":
            print(f"DOTFILES_NATIVE_PACKAGES={shlex.quote(native_packages)}")
            rows = []
            for tool in result["tools"]:
                name = tool["name"]
                installer = tool.get("installer", "package")
                if installer == "system" and not any(tool.get(key) for key in ("requires", f"requires_{host}")):
                    installer = "system-batch"
                rows.append("\t".join((
                    name, installer, tool.get("package", name),
                    tool.get("version", "-"), *package_fallback(name, tool),
                )))
            print(f"DOTFILES_INSTALL_PLAN={shlex.quote(chr(10).join(rows))}")
    else:
        print(f"# Machine configuration: {path}")
        print(f"# OS baseline: {', '.join(result['baseline']['sets'])}")
        print(f"# Applied sets: {', '.join(result['sets'])}")
        print("# Unlisted bootstrap recipes are disabled.")
        section = None
        for key, value in result["settings"].items():
            if key.startswith("tools.") and not value and result["sources"][key] == "not selected":
                continue
            group, name = key.split(".")
            if group != section:
                print(f"\n[{group}]")
                section = group
            print(f"# From {result['sources'][key]}")
            print(f"{name} = {literal(value)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"dotfiles-config: {error}", file=sys.stderr)
        sys.exit(1)
