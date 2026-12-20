#!/usr/bin/env python3
"""Compose the native OS baseline with explicit dotfiles configuration sets."""

import argparse
import json
import operator
import os
from pathlib import Path
import platform
import re
import shlex
import sys

from runtime_requirements import (RUNTIMES, add_requirements, catalog_install_version, catalog_minimum,
                                  combined_requirements, version_key)

try:
    import tomllib
except ImportError:
    sys.exit("dotfiles-config: Python 3.11+ is required; run bash bootstrap.sh first")

from dotfiles_project_config import (BASE_CONFIG, PROJECT_SCHEMA, SET_NAME, configuration_documents,
                                     machine_config_path, read_toml, resolve_machine_projects)


ROOT = Path(__file__).resolve().parents[1]
# One field definition drives runtime validation, exports, and the editor schema.
SETTINGS = {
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
TOOL_FILE = ROOT / "bootstrap/tools.toml"
CATALOG = tomllib.loads(TOOL_FILE.read_text())
TOOLS = CATALOG["tools"]
TOOL_SOURCES = {name: TOOL_FILE for name in TOOLS}
INSTALLERS = {"source-code", "studio", "approval-cli", "package", "system", "config", "build", "rust", "go", "zellij", "rasterminal", "font", "git-worktree-hooks", "stagehand", "tectonic", "firstmate", "macos-window-tool", "npm", "publisher"}
HOOKS = {"directory-picker", "github-auth", "bedrock-credentials", "bedrock-router", "agent-status-broker", "kitty-terminfo", "kitty-native-hints", "neovim", "lumis-queries", "atuin-sync", "sql-formatters", "zellij-status", "zellij-copy-hop"}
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


COMPARATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
               "==": operator.eq, "!=": operator.ne, ">=": operator.ge, ">": operator.gt}


def package_version_compatible(version, ranges):
    """Each range is a conjunction of numeric comparisons; the array is a union."""
    candidate = version_key(version)
    if not isinstance(ranges, list) or not ranges:
        raise ValueError("compatible must be a nonempty array of comparison ranges")
    matches = []
    for clause in ranges:
        if not isinstance(clause, str) or not clause.split():
            raise ValueError("compatible ranges must be nonempty strings")
        comparisons = []
        for token in clause.split():
            match = re.fullmatch(r"(<=|>=|==|!=|<|>|=)([0-9]+(?:\.[0-9]+){0,2})", token)
            if not match:
                raise ValueError(f"invalid compatible comparison {token!r}")
            op, bound = match.groups()
            comparisons.append(COMPARATORS[op](candidate, version_key(bound)))
        matches.append(all(comparisons))
    return any(matches)


def package_install_version(name, recipe):
    return catalog_install_version(recipe, f"{TOOL_FILE}: {name}")


def validate_version_policy():
    """Validate every recipe, including disabled tools, before producing an install plan."""
    if CATALOG.get("version_policy") != {"require_pin_reasons": True}:
        raise ValueError(f"{TOOL_FILE}: version_policy.require_pin_reasons must be true")
    for name, recipe in [("bootstrap", CATALOG["bootstrap"]), *TOOLS.items()]:
        source = f"{TOOL_FILE}: {name}"
        pins = {key for key in recipe if key != "preferred_version" and (
            key in {"version", "revision", "rust_toolchain"} or key.endswith(("_version", "_revision"))
        )}
        reasons = recipe.get("pin_reasons", {})
        if not isinstance(reasons, dict) or reasons.keys() != pins or any(
                not isinstance(reason, str) or not reason.strip() for reason in reasons.values()):
            raise ValueError(f"{source}: pin_reasons must justify every exact version or revision: {', '.join(sorted(pins))}")
        if "version" in recipe and "compatible" in recipe:
            raise ValueError(f"{source}: use compatible with preferred_version, or a justified exact version")
        if "compatible" not in recipe:
            if "preferred_version" in recipe:
                raise ValueError(f"{source}: preferred_version requires compatible ranges")
            if name in RUNTIMES:
                raise ValueError(f"{source}: runtime compatible policy must be a single minimum")
            continue
        if name in RUNTIMES:
            catalog_minimum(recipe["compatible"], source)
            if "preferred_version" in recipe:
                raise ValueError(f"{source}: runtime minimum already supplies the fallback")
        elif recipe.get("installer", "package") != "package":
            raise ValueError(f"{source}: compatible ranges require a package or runtime installer")
        if "preferred_version" in recipe:
            try:
                catalog_minimum(recipe["compatible"], source)
            except ValueError:
                pass
            else:
                raise ValueError(f"{source}: no preferred_version needed for a single minimum")
        version = package_install_version(name, recipe)
        try:
            if not package_version_compatible(version, recipe["compatible"]):
                raise ValueError("preferred version must satisfy compatible ranges")
            if any(re.search(r"(?:^|\s)==?\d", clause) for clause in recipe["compatible"]):
                raise ValueError("exact compatible comparisons require a justified version pin")
        except ValueError as error:
            raise ValueError(f"{source}: {error}") from error
    for key in ("uv", "python"):
        catalog_minimum(CATALOG["bootstrap"][f"{key}_compatible"], f"{TOOL_FILE}: bootstrap.{key}")



def bootstrap_versions():
    """Generate a checked projection for installers that run before Python exists."""
    bootstrap = CATALOG["bootstrap"]
    zellij = TOOLS["zellij"]
    rasterminal = TOOLS["rasterminal"]
    versions = {
        "BOOTSTRAP_UV_MINIMUM": catalog_minimum(bootstrap["uv_compatible"], "bootstrap.uv"),
        "BOOTSTRAP_PYTHON_MINIMUM": catalog_minimum(bootstrap["python_compatible"], "bootstrap.python"),
        "BOOTSTRAP_GO_MINIMUM": package_install_version("go", TOOLS["go"]),
        "BOOTSTRAP_NVM_VERSION": TOOLS["node"]["nvm_version"],
        "BOOTSTRAP_ZELLIJ_RELEASE": zellij["release_version"],
        "BOOTSTRAP_ZELLIJ_TOOLCHAIN": zellij["rust_toolchain"],
        "BOOTSTRAP_CMAKE_MINIMUM": catalog_minimum(rasterminal["cmake_compatible"], "tools.rasterminal.cmake"),
        "BOOTSTRAP_CMAKE_VERSION": rasterminal["cmake_version"],
        "BOOTSTRAP_FONT_VERSION": TOOLS["nerd-font"]["version"],
    }
    for value in versions.values():
        version_key(value)
    if version_key(versions["BOOTSTRAP_CMAKE_VERSION"]) < version_key(versions["BOOTSTRAP_CMAKE_MINIMUM"]):
        raise ValueError("CMake fallback must satisfy its minimum")
    for key, field in (("BOOTSTRAP_ZELLIJ_MAIN_REVISION", "main_revision"),
                       ("BOOTSTRAP_ZELLIJ_PATCHED_REVISION", "patched_revision")):
        revision = zellij[field]
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError(f"invalid Zellij {field}")
        versions[key] = revision
    return "\n".join(["# Generated from bootstrap/tools.toml; do not edit.",
                      "# Regenerate: python3 scripts/dotfiles-config.py --format bootstrap-versions",
                      *(f"{key}={shlex.quote(value)}" for key, value in versions.items())])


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


def tool_dependencies(name, recipe, host, zellij_source, *, rocky8=False):
    if name == "zellij" and zellij_source == "release":
        return []
    platform_requires = "requires_rocky8" if rocky8 and "requires_rocky8" in recipe else f"requires_{host}"
    return [*recipe.get("requires", []), *recipe.get(platform_requires, [])]


def tool_plan(values, origins, specified, host, requirements=None, *, rocky8=False):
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
        version = package_install_version(name, recipe)
        package_pattern = NPM_PACKAGE if recipe.get("installer") == "npm" else SET_NAME.pattern
        if not isinstance(package, str) or not re.fullmatch(package_pattern, package):
            raise ValueError(f"{TOOL_SOURCES[name]}: invalid package name for {name}")
        version_pattern = r"[0-9]+(?:\.[0-9]+){0,2}"
        if recipe.get("installer") == "rasterminal":
            version_pattern += r"(?:-alpha\.[0-9]+)?"
        if not isinstance(version, str) or (version != "-" and not re.fullmatch(version_pattern, version)):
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
        for dependency in tool_dependencies(name, recipe, host, values["zellij.source"], rocky8=rocky8):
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
    effective_requirements = requirements if requirements is not None else {}
    for tool in plan:
        if "compatible" in tool:
            tool["version"] = package_install_version(tool["name"], tool)
        elif "version" in tool and tool.get("installer", "package") == "package":
            # A justified exact package pin is not silently treated as a minimum.
            tool["compatible"] = [f"={tool['version']}"]
        minimums = tool.get("runtime_minimums", {})
        if not isinstance(minimums, dict) or minimums.keys() - set(tool_dependencies(
                tool["name"], tool, host, values["zellij.source"], rocky8=rocky8)):
            raise ValueError(f"{tool['name']}: runtime minimums must refer to declared dependencies")
        add_requirements(effective_requirements, minimums, f"{TOOL_FILE} tools.{tool['name']}")
    for tool in plan:
        if requirement := effective_requirements.get(tool["name"]):
            if version_key(requirement["minimum"]) > version_key(tool["version"]):
                tool["version"] = requirement["minimum"]
                tool["compatible"] = [f">={tool['version']}"]

    def phase(key):
        return list(dict.fromkeys(value for tool in plan for value in tool.get(key, [])))

    return plan, phase("setup"), phase("prepare"), phase("post")


def validate(document, path):
    values = {}
    for section, fields in document.items():
        if section in {"sets", "projects", "project_updates"}:
            continue
        if not isinstance(fields, dict):
            raise ValueError(f"{path}: unknown setting {section}")
        if section not in {key.split(".")[0] for key in SETTINGS}:
            raise ValueError(f"{path}: unknown section {section}")
        for name, value in fields.items():
            key = f"{section}.{name}"
            if key == "tools.paseo":
                continue  # The project resolver validates this legacy machine option.
            if key in {"tools.treehouse", "tools.starship"} and type(value) is bool:
                continue  # A retired machine option must not block setup.
            if section == "tools" and name in {"worktree-manager", "worktree-policy"}:
                if type(value) is not bool:
                    raise ValueError(f"{path}: {key} must be true or false")
                if "stagehand" not in fields:
                    if name == "worktree-manager":
                        values["tools.stagehand"] = value or fields.get("worktree-policy") is True
                    elif value:
                        values["tools.stagehand"] = True
                continue
            if key not in SETTINGS:
                raise ValueError(f"{path}: unknown setting {key}")
            expected, choices = SETTINGS[key]["type"], SETTINGS[key].get("enum")
            if type(value) is not expected or (choices and value not in choices):
                allowed = ", ".join(choices) if choices else "true or false"
                raise ValueError(f"{path}: {key} must be {allowed}")
            values[key] = value
    return values


def resolve(path, environment, explicit=False, host="linux", *, rocky8=False):
    for legacy in ("IS_EASYPOST", "BOOTSTRAP_MERMAID"):
        if legacy in environment:
            raise ValueError(f"{legacy} is retired; select sets or settings in {path}")
    values = {f"tools.{name}": False for name in TOOLS}
    origins = {key: "not selected" for key in values}
    specified = set()
    baseline, applied, machine = configuration_documents(
        path, host, explicit=explicit or "DOTFILES_CONFIG" in environment)

    baseline_keys = set()
    documents = [*applied.values(), machine]
    for index, (source, document) in enumerate(documents, start=1):
        settings = validate(document, source)
        values.update(settings)
        origins.update({key: str(source) for key in settings})
        specified.update(settings)
        if index == len(baseline):
            baseline_keys = {key for key in specified if key.startswith("tools.")}

    projects, paseo = resolve_machine_projects(applied.values(), machine)
    values["project_updates.paseo"] = paseo
    machine_tools = machine[1].get("tools", {})
    explicit_paseo = ("paseo" in machine[1].get("project_updates", {}) or "paseo" in machine_tools)
    origins["project_updates.paseo"] = str(path) if explicit_paseo else "default"
    missing = SETTINGS.keys() - values.keys()
    if missing:
        raise ValueError("missing settings: " + ", ".join(sorted(missing)))
    stagehand_hooks = values["tools.stagehand"] if "tools.stagehand" in specified else values["tools.studio"]
    if values["tools.studio"]:
        for bundled in ("publisher", "stagehand"):
            key = f"tools.{bundled}"
            if values[key]:
                values[key] = False
                origins[key] = "installed by tools.studio"
    # Keep the Git/native baseline separate from default shell and terminal tools.
    # The Python-free Make baseline is generated separately from built-in sets.
    baseline_values = {key: value if not key.startswith("tools.") or key in baseline_keys else False
                       for key, value in values.items()}
    baseline_specified = {key for key in specified if key in baseline_keys or values[key] is False}
    baseline_plan, baseline_setup, baseline_prepare, baseline_post = tool_plan(
        baseline_values, origins.copy(), baseline_specified, host, rocky8=rocky8)
    # Generated native targets never depend on a particular machine's installed projects.
    runtime_requirements = combined_requirements(environment=environment) if path is not None else {}
    plan, setup, prepare, post = tool_plan(values, origins, specified, host, runtime_requirements, rocky8=rocky8)
    for tool in plan:
        if tool["name"] in RUNTIMES:
            add_requirements(runtime_requirements, {tool["name"]: package_install_version(tool["name"], TOOLS[tool["name"]])},
                             f"{TOOL_FILE} tools.{tool['name']}")
    all_setup = list(dict.fromkeys(target for recipe in TOOLS.values() for target in recipe.get("setup", [])))
    if any(not isinstance(target, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", target) for target in all_setup):
        raise ValueError(f"{TOOL_FILE}: invalid setup target")
    return {"sets": list(applied), "settings": values, "sources": origins, "config": str(path) if path is not None else None,
            "tools": plan, "stagehand_hooks": stagehand_hooks, "setup": setup, "prepare": prepare, "post": post,
            "runtime_requirements": runtime_requirements, "projects": projects,
            "all_setup": all_setup,
            "baseline": {"sets": list(baseline), "tools": baseline_plan, "setup": baseline_setup,
                         "prepare": baseline_prepare, "post": baseline_post}}


def editor_schema():
    defaults = validate(read_toml(BASE_CONFIG), BASE_CONFIG)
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
        "projects": {
            "type": "object",
            "description": "Add project update entries or override fields of bundled projects.",
            "additionalProperties": {
                "type": "object",
                "properties": PROJECT_SCHEMA,
                "additionalProperties": False,
            },
        },
    }
    properties["project_updates"] = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"paseo": {"type": "boolean", "default": False,
                                 "description": "Include Paseo in project updates on this machine."}},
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
            field["default"] = defaults[key]
        if "enum" in definition:
            field["enum"] = list(definition["enum"])
        group["properties"][name] = field
    properties["tools"]["properties"]["paseo"] = {
        "type": "boolean",
        "description": "Legacy machine alias for project_updates.paseo. Use the project setting for new configurations.",
    }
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
    parser.add_argument("--format", choices=("toml", "json", "plan", "make", "shell", "schema", "make-targets", "native-packages", "bootstrap-versions"), default="toml")
    parser.add_argument("--check-compatible", nargs=2, metavar=("VERSION", "RANGES_JSON"),
                        help="check a resolved package compatibility array without reading machine config")
    options = parser.parse_args()
    if options.check_compatible:
        version, ranges = options.check_compatible
        sys.exit(0 if package_version_compatible(version, json.loads(ranges)) else 1)
    validate_version_policy()
    if options.format == "bootstrap-versions":
        print(bootstrap_versions())
        return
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
    path = machine_config_path(os.environ, options.config)
    selected_platform = (options.platform or sys.platform).lower()
    host = "macos" if selected_platform == "darwin" else selected_platform
    if host not in {"macos", "linux"}:
        raise ValueError(f"unsupported OS {host!r}; expected macos or linux")
    rocky8 = False
    if host == sys.platform == "linux":
        try:
            release = platform.freedesktop_os_release()
        except OSError:
            release = {}
        rocky8 = release.get("ID") == "rocky" and release.get("VERSION_ID", "").split(".")[0] == "8"
    result = resolve(path, os.environ, explicit=options.config is not None, host=host, rocky8=rocky8)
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
        print(f"DOTFILES_CONFIG_STAGEHAND_HOOKS={str(result['stagehand_hooks']).lower()}")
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
            rows, steps = [], []
            for tool in result["tools"]:
                name = tool["name"]
                installer = tool.get("installer", "package")
                if installer == "system" and not any(tool.get(key) for key in ("requires", f"requires_{host}")):
                    installer = "system-batch"
                fallback = package_fallback(name, tool)
                compatibility = ()
                if "compatible" in tool and tool["compatible"] != [f">={tool['version']}"]:
                    fallback = fallback or ("-", "-")
                    compatibility = (json.dumps(tool["compatible"]),)
                rows.append("\t".join((
                    name, installer, tool.get("package", name),
                    tool.get("version", "-"), *fallback, *compatibility,
                )))
                dependencies = tool_dependencies(name, tool, host, result["settings"]["zellij.source"], rocky8=rocky8)
                steps.append(":".join([name, ",".join(dependencies),
                                       *(",".join(tool.get(phase, [])) for phase in ("prepare", "setup", "post"))]))
            print(f"DOTFILES_INSTALL_PLAN={shlex.quote(chr(10).join(rows))}")
            print(f"DOTFILES_INSTALL_STEPS={shlex.quote(chr(10).join(steps))}")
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
        for project, fields in result["projects"].items():
            table_name = project if SET_NAME.fullmatch(project) else literal(project)
            print(f"\n[projects.{table_name}]")
            for name, value in fields.items():
                print(f"{name} = {literal(value)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"dotfiles-config: {error}", file=sys.stderr)
        sys.exit(1)
