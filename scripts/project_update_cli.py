"""Command-line interface for project updates."""

import argparse
import json
import os
from pathlib import Path
import sys
import uuid

from dotfiles_project_config import load_projects, machine_config_path
from project_update_operations import catalog_lock, operation_path, read_json
from project_update_output import summary
from project_update_runner import coordinator, detached, execute, prepare_projects, preview, watch


ACTIONS = {
    "status": "Inspect source and runtime status.",
    "pull": "Fetch and fast-forward selected checkouts.",
    "build": "Build and install the selected artifacts.",
    "restart": "Activate installed artifacts and verify the result.",
    "clean": "Remove project-owned build outputs.",
    "update": "Pull, build, activate, and verify.",
    "verify": "Check installed and running artifacts without changing them.",
    "wait": "Follow a run or read its saved result by RUN_ID.",
}
DEFAULT_JOBS = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)


def argument_parser():
    actions = "\n".join(f"  {action:<7}  {description}" for action, description in ACTIONS.items())
    parser = argparse.ArgumentParser(
        prog="project-update",
        description="Update selected projects through verified, project-owned activation.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""actions:
{actions}

examples:
  project-update status --all --fetch
  project-update update copydesk --dry-run
  project-update wait RUN_ID

exit codes: 0 complete, 1 failed, 2 invalid usage, 3 incomplete, 130 interrupted""",
    )
    parser.add_argument("action", choices=ACTIONS, metavar="ACTION", help="action to run (see below)")
    parser.add_argument("projects", nargs="*", metavar="PROJECT",
                        help="project names, or the RUN_ID for wait")
    selection = parser.add_argument_group("project selection")
    selection.add_argument("--all", action="store_true", help="select every resolved project")
    selection.add_argument("--config", type=Path, metavar="PATH", help="replace the bundled project registry")
    execution = parser.add_argument_group("execution")
    execution.add_argument("--fetch", action="store_true", help="refresh upstream when running status")
    execution.add_argument("--dry-run", action="store_true", help="show the plan without running actions")
    execution.add_argument("--jobs", type=int, metavar="N",
                           help=f"parallel jobs for pull, build, and update (default: {DEFAULT_JOBS})")
    execution.add_argument("--restart-zellij", action="store_true",
                           help="request Zellij session replacement with update or restart (unsupported)")
    parser.add_argument("--format", choices=("auto", "human", "json"), default="auto",
                        help="human output on a terminal, JSON when piped (default: auto)")
    return parser


def validate_args(parser, args):
    if args.jobs is not None and (args.jobs < 1 or args.action not in ("pull", "build", "update")):
        parser.error("--jobs requires a positive integer and a pull, build, or update action")
    if args.action == "wait":
        if len(args.projects) != 1 or args.all or args.fetch or args.dry_run or args.config or args.restart_zellij:
            parser.error("wait requires exactly one RUN_ID")
        try:
            if str(uuid.UUID(args.projects[0])) != args.projects[0]:
                raise ValueError()
        except ValueError:
            parser.error("RUN_ID must be a complete operation UUID")
        return
    if args.all == bool(args.projects):
        parser.error("select project names or --all")
    if args.fetch and args.action != "status":
        parser.error("--fetch applies only to status")
    if args.restart_zellij and args.action not in ("update", "restart"):
        parser.error("--restart-zellij applies only to update or restart")


def output(action, rows, human, *, preview=False, directory=None):
    print(summary(action, rows, preview=preview, directory=directory) if human else json.dumps(rows, indent=2))


def report_run(run_id, human):
    with catalog_lock():
        directory = operation_path(run_id)
        intent = read_json(directory / "intent.json") if human else {}
    action = intent.get("action", "wait")
    result, directory = watch(directory, action, intent.get("projects", {}), human)
    output(action, result["results"], human, directory=directory)
    return result["exit_code"]


def dispatch(argv):
    if len(argv) == 3 and argv[0] == "--coordinate":
        return coordinator(Path(argv[1]), int(argv[2]))
    parser = argument_parser()
    args = parser.parse_intermixed_args(argv)
    validate_args(parser, args)
    human = args.format == "human" or (args.format == "auto" and sys.stdout.isatty())

    if args.action == "wait":
        return report_run(args.projects[0], human)
    try:
        projects = load_projects(args.config)
        if "DOTFILES_CONFIG" in os.environ:
            os.environ["DOTFILES_CONFIG"] = str(machine_config_path(os.environ))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    names = list(projects) if args.all else list(dict.fromkeys(args.projects))
    unknown = set(names) - projects.keys()
    if unknown:
        if unknown == {"paseo"} and args.config is None:
            parser.error("paseo is disabled; set project_updates.paseo = true in the machine configuration")
        parser.error("unknown projects: " + ", ".join(sorted(unknown)))
    if not names and not args.restart_zellij:
        output(args.action, [], human)
        return 0
    try:
        prepare_projects(args.action, names, projects, select_all=args.all, restart_zellij=args.restart_zellij)
    except ValueError as error:
        parser.error(str(error))
    if args.dry_run:
        output(args.action, preview(args.action, names, projects), human, preview=True)
        return 0

    jobs = args.jobs or DEFAULT_JOBS
    directory = None
    if args.action in ("update", "restart"):
        result, directory = detached(args.action, names, projects, human, jobs)
    else:
        result = execute(args.action, names, projects, args.fetch, jobs=jobs)
    output(args.action, result["results"], human, directory=directory)
    return result["exit_code"]


def main(argv=None):
    try:
        return dispatch(sys.argv[1:] if argv is None else argv)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as error:
        print(f"project-update: {error}", file=sys.stderr)
        return 1
