#!/usr/bin/env python3
"""Install selected approval tools through their project-owned native installers."""

import argparse
import subprocess
from installer_errors import describe_error
import sys

from dotfiles_project_config import clone_project, project_installation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", choices=("intent", "keylease"))
    args = parser.parse_args()
    project, build = project_installation(args.project, "workstation")
    path = project["path"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        clone_project(project, path)
    # Existing checkouts remain at their selected revision. The shared controller
    # owns dirty-checkout protection, serialization and native-install receipts.
    subprocess.run(build, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"approval-cli: {describe_error(error)}")
