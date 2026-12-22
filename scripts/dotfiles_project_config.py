"""Read and validate project entries in the dotfiles machine configuration."""

import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]
SETS_DIR = ROOT / "config/sets"
BASE_CONFIG = SETS_DIR / "base.toml"
STUDIO_REPOSITORY_URLS = frozenset({
    "https://github.com/lanej/studio.git",
    "https://github.com/lanej/studio",
    "git@github.com:lanej/studio.git",
    "ssh://git@github.com/lanej/studio.git",
})
SET_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]*")
LIFECYCLES = ("service", "consumer", "terminal", "stateless")
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)
PROJECT_SCHEMA = {
    "path": {"type": "string", "description": "Path to the project checkout."},
    "repository": {"type": "string", "description": "Git clone URL or path for a missing checkout."},
    "command": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1},
    "remote": {"type": "string"},
    "branch": {"type": "string", "pattern": f"^{BRANCH.pattern}$",
               "description": "Git branch to track. An omitted branch follows the remote default."},
    "version": {
        "type": "string", "pattern": f"^{SEMVER.pattern}$",
        "description": "Semantic release version recorded for this project.",
    },
    "verify_remote": {"type": "boolean"},
    "hydrate_checkout": {"type": "boolean"},
    "pull_sources": {"type": "boolean"},
    "parallel_build": {
        "type": "boolean",
        "description": "Allow this adapter's build to overlap builds in independent checkouts.",
    },
    "lifecycle": {"type": "string", "enum": list(LIFECYCLES)},
    "automatic_restart": {"type": "boolean"},
    "depends_on": {"type": "array", "items": {"type": "string"}},
    "depends_on_if_present": {
        "type": "array", "items": {"type": "string"},
        "description": "Project update prerequisites when those projects are selected.",
    },
}
PASEO_PROJECT = {
    "path": "~/src/paseo-tasks",
    "repository": "https://github.com/lanej/paseo-tasks.git",
    "remote": "origin",
    "branch": "main",
    "verify_remote": True,
    "command": ["{python}", "scripts/project-update.py"],
    "lifecycle": "stateless",
}


def machine_config_path(environment, explicit=None):
    directory = Path(environment.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return Path(explicit or environment.get("DOTFILES_CONFIG", directory / "dotfiles/config.toml")).expanduser().resolve()


def read_toml(path):
    with path.open("rb") as stream:
        try:
            return tomllib.load(stream)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"{path}: {error}") from error


def configuration_documents(path, host, *, explicit=False):
    """Read the native defaults, ordered set composition, and machine overrides."""
    applied, visiting = {}, []
    local_sets = path.parent / "sets" if path is not None else None

    def includes(source, document):
        names = document.get("sets", [])
        if not isinstance(names, list) or any(
                not isinstance(name, str) or not SET_NAME.fullmatch(name) for name in names):
            raise ValueError(f"{source}: sets must be an array of simple lowercase set names")
        return names

    def apply(name):
        if name in visiting:
            raise ValueError("configuration set cycle: " + " -> ".join([*visiting, name]))
        if name in applied:
            return
        source = SETS_DIR / f"{name}.toml"
        if name != "base" and local_sets is not None and (local_sets / source.name).exists():
            source = local_sets / source.name
        if not source.is_file():
            raise ValueError(f"unknown configuration set {name!r} (requested by {visiting[-1] if visiting else path})")
        document = read_toml(source)
        visiting.append(name)
        for parent in includes(source, document):
            apply(parent)
        visiting.pop()
        applied[name] = (source, document)

    apply("base")
    apply(host)
    baseline = applied.copy()
    apply("shell")
    apply("terminal")
    machine = read_toml(path) if path is not None and (path.exists() or explicit) else {}
    for name in includes(path, machine):
        apply(name)
    return baseline, applied, (path, machine)


def resolve_projects(*documents):
    """Apply project fields in document order and validate the resulting entries."""
    projects = {}
    for path, document in documents:
        entries = document.get("projects", {})
        if not isinstance(entries, dict):
            raise ValueError(f"{path}: projects must be a table")
        for name, fields in entries.items():
            if not isinstance(fields, dict):
                raise ValueError(f"{path}: projects.{name} must be a table")
            project = projects.setdefault(name, {})
            if "command" in fields and fields["command"] != project.get("command"):
                project.pop("parallel_build", None)
            project.update(fields)
    validate_projects(projects)
    return projects


def resolve_machine_projects(sets, machine):
    """Apply the machine-only Paseo switch before resolving project overrides."""
    for source, document in sets:
        if ("project_updates" in document
                or isinstance(document.get("projects"), dict) and "paseo" in document["projects"]
                or isinstance(document.get("tools"), dict) and "paseo" in document["tools"]):
            raise ValueError(f"{source}: select Paseo with project_updates.paseo in machine configuration, outside sets")
    path, document = machine
    options = document.get("project_updates", {})
    if not isinstance(options, dict) or options.keys() - {"paseo"}:
        raise ValueError(f"{path}: project_updates accepts only the paseo boolean")
    tools = document.get("tools")
    legacy = tools.get("paseo", False) if isinstance(tools, dict) else False
    if type(legacy) is not bool:
        raise ValueError(f"{path}: tools.paseo must be true or false")
    enabled = options.get("paseo", legacy)
    if type(enabled) is not bool:
        raise ValueError(f"{path}: project_updates.paseo must be true or false")
    entries = document.get("projects")
    if enabled:
        sets = [*sets, (path, {"projects": {"paseo": PASEO_PROJECT}})]
    elif isinstance(entries, dict) and "paseo" in entries:
        machine = (path, {**document, "projects": {name: entry for name, entry in entries.items() if name != "paseo"}})
    projects = resolve_projects(*sets, machine)
    for name in ("source-code", "studio"):
        for _, settings in reversed([*sets, machine]):
            tools = settings.get("tools")
            if isinstance(tools, dict) and name in tools:
                if tools[name] is False:
                    projects.pop(name, None)
                break
    return projects, enabled


def validate_projects(projects):
    for name, project in projects.items():
        if not isinstance(project.get("path"), str):
            raise ValueError(f"{name}: expected a project path")
        unknown = project.keys() - PROJECT_SCHEMA.keys()
        if unknown:
            raise ValueError(f"{name}: unknown project settings: {', '.join(sorted(unknown))}")
        if "version" in project:
            version = project["version"]
            if not isinstance(version, str) or not SEMVER.fullmatch(version):
                raise ValueError(f"{name}: version must be a semantic version such as 1.2.3")
        if "branch" in project:
            branch = project["branch"]
            if (not isinstance(branch, str) or not BRANCH.fullmatch(branch) or ".." in branch
                    or branch.endswith(".") or any(not part or part.startswith(".") or part.endswith(".lock")
                                                   for part in branch.split("/"))):
                raise ValueError(f"{name}: branch must be a valid Git branch name")
        command = project.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
            raise ValueError(f"{name}: command must be a nonempty argv array")
        if "branch" not in project and any("{branch}" in arg for arg in command):
            raise ValueError(f"{name}: command uses {{branch}} without a configured branch")
        if not isinstance(project.get("pull_sources", False), bool):
            raise ValueError(f"{name}: pull_sources must be a boolean")
        if not isinstance(project.get("parallel_build", False), bool):
            raise ValueError(f"{name}: parallel_build must be a boolean")
        if not isinstance(project.get("hydrate_checkout", True), bool):
            raise ValueError(f"{name}: hydrate_checkout must be a boolean")
        repository = project.get("repository")
        if repository is not None and (not isinstance(repository, str) or not repository.strip()
                                       or repository.startswith("-")):
            raise ValueError(f"{name}: repository must be a nonempty Git clone URL or path")
        if not isinstance(project.get("verify_remote", False), bool):
            raise ValueError(f"{name}: verify_remote must be a boolean")
        if project.get("verify_remote") and repository is None:
            raise ValueError(f"{name}: verify_remote requires a repository URL")
        for key in ("depends_on", "depends_on_if_present"):
            dependencies = project.get(key, [])
            if not isinstance(dependencies, list) or not all(isinstance(x, str) for x in dependencies):
                raise ValueError(f"{name}: {key} must be an array of project names")
        if project.get("lifecycle", "service") not in LIFECYCLES:
            raise ValueError(f"{name}: invalid lifecycle class")
        if type(project.get("automatic_restart", True)) is not bool:
            raise ValueError(f"{name}: automatic_restart must be a boolean")
        if project.get("automatic_restart") is False and project.get("lifecycle") != "terminal":
            raise ValueError(f"{name}: manual restart policy requires a terminal lifecycle")
        if "remote" in project and (not isinstance(project["remote"], str) or not project["remote"] or project["remote"].startswith("-")):
            raise ValueError(f"{name}: invalid remote name")


def load_projects(replacement=None):
    """Resolve machine projects, or load an explicitly supplied standalone registry."""
    if replacement is not None:
        projects = resolve_projects((replacement, read_toml(replacement)))
        if not projects:
            raise ValueError(f"No projects registered in {replacement}")
    else:
        machine = machine_config_path(os.environ)
        host = "macos" if sys.platform == "darwin" else sys.platform
        _, sets, overrides = configuration_documents(machine, host, explicit="DOTFILES_CONFIG" in os.environ)
        projects, _ = resolve_machine_projects(sets.values(), overrides)
    for name, project in projects.items():
        if "depends_on_if_present" in project:
            optional = [dependency for dependency in project.pop("depends_on_if_present") if dependency in projects]
            project["depends_on"] = list(dict.fromkeys([*project.get("depends_on", []), *optional]))
        command = [
            arg.replace("{dotfiles}", str(ROOT)).replace("{python}", sys.executable)
            .replace("{branch}", project.get("branch", "{branch}"))
            for arg in project["command"]
        ]
        if len(command) == 2 and command[1] == str(ROOT / "scripts/studio-collection-update.py"):
            command.extend(("--source", "{path}"))
        configured_path = Path(project["path"].replace("{dotfiles}", str(ROOT))).expanduser()
        if "{path}" in command and not configured_path.is_absolute():
            raise ValueError(f"{name}: command uses {{path}} and requires an absolute checkout path")
        configured_path = configured_path.absolute()
        project["configured_path"] = str(configured_path)
        project["path"] = configured_path.resolve()
        project["name"] = name
        project["command"] = [str(project["path"]) if arg == "{path}" else arg for arg in command]
    return projects


def project_installation(name, owner_set):
    """Use an explicitly selected tool's bundled build recipe when needed."""
    projects = load_projects()
    command = [sys.executable, str(ROOT / "bin/project-update")]
    if name not in projects:
        source = SETS_DIR / f"{owner_set}.toml"
        projects = load_projects(source)
        command += ["--config", str(source)]
    project = projects[name]
    if project["path"].exists():
        verify_project_branch(project, project["path"])
    return project, [*command, "build", name]


def clone_project(project, destination, log=None):
    repository = project.get("repository")
    if repository is None:
        raise ValueError(f"Checkout not found: {destination}; configure repository to allow cloning")
    argv = ["git"]
    if not project.get("hydrate_checkout", True):
        argv += ["-c", "hook.source-code-checkout.enabled=false"]
    argv += ["clone", "--origin", project.get("remote", "origin")]
    branch = project.get("branch")
    if branch is not None:
        argv += ["--branch", branch]
    subprocess.run([*argv, "--", repository, str(destination)], cwd=destination.parent,
                   stdout=sys.stderr if log is None else log,
                   stderr=None if log is None else subprocess.STDOUT, check=True)
    verify_project_branch(project, destination)


def verify_project_branch(project, destination):
    branch = project.get("branch")
    if branch is not None:
        current = subprocess.run(["git", "-C", str(destination), "symbolic-ref", "--quiet", "HEAD"],
                                 text=True, capture_output=True)
        if current.returncode or current.stdout.strip() != f"refs/heads/{branch}":
            raise ValueError(f"{destination}: switch to branch {branch} before building")
