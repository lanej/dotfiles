#!/usr/bin/env python3
"""Read selected project manifests before installing shared runtime dependencies."""

import argparse
import json
from pathlib import Path
import runpy
import subprocess
from installer_errors import describe_error
import sys

from runtime_requirements import project_requirements


ROOT = Path(__file__).resolve().parents[1]


def prepare(selected, on_error=None):
    projects = {}
    for tool, project, entrypoint in (
        ("studio", "studio", "checkout"),
        ("publisher", "octo-manager", "prepare_source"),
    ):
        if tool not in selected:
            continue
        try:
            adapter = runpy.run_path(str(ROOT / f"scripts/install-{project}.py"))
            source = adapter[entrypoint]()
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            if on_error is None:
                raise
            on_error(tool, error)
            continue
        components = {project: source}
        if project == "studio" and (source / "indie").is_dir():
            components = {name: source / name for name in ("indie", "publisher", "producer")}
        for component, directory in components.items():
            requirements = project_requirements(directory)
            if "bun" not in requirements:
                raise ValueError(f"{directory / 'package.json'} must declare engines.bun")
            projects[component] = {"engines": {name: f">={minimum}" for name, minimum in requirements.items()},
                                   "source": str(directory / "package.json")}
    return {"projects": projects}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", required=True, help="comma-separated selected tools")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--keep-going", action="store_true", help="report unavailable tools on stdout and prepare the rest")
    options = parser.parse_args()

    def report_failure(tool, error):
        print(f"Could not prepare {tool}: {describe_error(error)}", file=sys.stderr)
        print(tool)

    requirements = prepare(set(options.tools.split(",")), report_failure if options.keep_going else None)
    options.output.write_text(json.dumps(requirements, indent=2) + "\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"project-runtimes: {describe_error(error)}")
