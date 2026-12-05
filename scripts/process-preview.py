#!/usr/bin/env python3
"""Render process observations with the active theme's semantic colors."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


def read_colors():
    directory = Path(os.environ.get(
        "DOTFILES_THEME_DIR",
        str(Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "dotfiles/theme"),
    ))
    try:
        return json.loads((directory / "colors.json").read_text())["roles"]
    except (OSError, ValueError, KeyError):
        return {}


def safe(text):
    # Process arguments and filenames may contain terminal control characters.
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def command(arguments):
    try:
        result = subprocess.run(arguments, capture_output=True, timeout=5)
    except FileNotFoundError:
        return "", f"{arguments[0]} is not installed."
    except subprocess.TimeoutExpired:
        return "", f"{arguments[0]} did not finish within 5 seconds."
    except OSError as error:
        return "", str(error)
    return os.fsdecode(result.stdout).rstrip("\n"), os.fsdecode(result.stderr).strip()


def executable_names(pids):
    output, _ = command(["ps", "-ww", "-p", ",".join(dict.fromkeys(pids)), "-o", "pid=,comm="])
    names = {}
    for row in output.splitlines():
        fields = row.split(None, 1)
        if len(fields) == 2:
            names[fields[0]] = fields[1]
    return names


def linux_argv0(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as stream:
            value, terminator, _ = stream.read(4096).partition(b"\0")
        return os.fsdecode(value) if terminator else ""
    except OSError:
        return ""


def starts_command(line, name):
    return bool(name) and (line == name or line.startswith((name + " ", name + "\t")))


def executable_prefix(line, pid, names):
    # ps and Homebrew pstree flatten argv. Only mark a complete prefix
    # corroborated by ps comm, which can itself be an application path with spaces.
    executable = names.get(pid)
    if not executable:
        return ""
    candidates = (executable, os.path.basename(executable))
    if sys.platform.startswith("linux"):
        argv0 = linux_argv0(pid)
        if starts_command(line, argv0):
            # procps comm can be the first 15 bytes of the basename. The NUL in
            # cmdline gives the exact argv0 boundary even for names with spaces.
            basename = os.fsencode(os.path.basename(argv0))
            known = os.fsencode(executable)
            candidates = (argv0,) if known in (os.fsencode(argv0), basename, basename[:15]) else ()
        elif len(os.fsencode(executable)) == 15 and "/" not in executable:
            candidates = ()
    for name in candidates:
        if starts_command(line, name):
            return name
    return ""


def command_line(line, executable, paint):
    return paint(executable, "syntax.function") + paint(line[len(executable):])


# Homebrew pstree prints PID, owner and command on each row. Linux psmisc
# prints a compact tree, with parenthesized PIDs when the caller enables them.
TREE_ROW = re.compile(r"([ \t|+`\\=─│├└┬-]*)([0-9]+)([ \t]+)(\S+)([ \t]+)(.+)")
TREE_TOKEN = re.compile(r"([─│├└┬┌┐┘┤┼]+|[-+`|\\]{2,}|\([0-9]+\))")


def tree_line(line, names, paint):
    row = TREE_ROW.fullmatch(line)
    if row:
        branch, pid, gap, owner, indent, invocation = row.groups()
        return (paint(branch, "border") + paint(pid, "syntax.number") + gap
                + paint(owner, "text.muted") + indent
                + command_line(invocation, executable_prefix(invocation, pid.lstrip("0"), names), paint))
    parts = TREE_TOKEN.split(line)
    for index, part in enumerate(parts):
        if index % 2 == 0:
            parts[index] = paint(part, "syntax.function")
        elif part.startswith("("):
            parts[index] = paint("(") + paint(part[1:-1], "syntax.number") + paint(")")
        else:
            parts[index] = paint(part, "border")
    return "".join(parts)


def file_records(output):
    # lsof -F0 ends each field with NUL, and each process or file record with LF.
    # Splitting on LF alone would let a filename masquerade as another descriptor.
    rows = []
    for record in output.split("\0\n"):
        fields = {}
        for field in record.split("\0"):
            if field.startswith("TST="):
                fields["state"] = safe(field[4:])
            elif field:
                fields[field[0]] = safe(field[1:])
        if "f" not in fields:
            continue
        fd = fields["f"]
        access = fields.get("a", "").strip()
        kind = fields.get("P") or fields.get("t") or "—"
        state = fields.get("state", "")
        target = fields.get("n") or "(unnamed)"
        # Sockets and live descriptors are usually the reason to inspect a process.
        # Preserve native ordering within each group, including repeated mappings.
        if fields.get("P") or kind.lower() in ("unix", "sock"):
            priority = 0
        elif fd.isdigit():
            priority = 1
        elif fd == "cwd":
            priority = 2
        else:
            priority = 3
        rows.append((priority, target, fd + access, kind, state))
    return sorted(rows, key=lambda row: row[0])


def cell_width(text):
    return sum(0 if unicodedata.combining(char) else
               2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def resource_lines(name, width):
    start = used = 0
    for index, char in enumerate(name):
        size = cell_width(char)
        if used and used + size > width:
            yield name[start:index]
            start, used = index, 0
        used += size
    yield name[start:]


def file_table(rows, paint):
    fd_width = max(len("FD"), max(len(row[2]) for row in rows))
    type_width = max(len("TYPE"), max(len(kind) + (len(state) + 3 if state else 0)
                                      for _, _, _, kind, state in rows))
    available = os.environ.get("FZF_PREVIEW_COLUMNS", "")
    columns = int(available) if available.isascii() and available.isdigit() else 80
    resource_width = max(len("RESOURCE"), min(max(cell_width(row[1]) for row in rows),
                                              columns - fd_width - type_width - 4))
    header = f'{"RESOURCE":<{resource_width}}  {"FD":<{fd_width}}  TYPE'
    print(paint(header, "markup.table.header", bold=True))
    for _, target, fd, kind, state in rows:
        lines = resource_lines(target, resource_width)
        first = next(lines)
        role = "markup.link" if target.startswith("/") or kind in ("TCP", "UDP") else "text"
        print(paint(first, role) + " " * (resource_width - cell_width(first) + 2) +
              paint(fd.ljust(fd_width)) + "  " + paint(kind, "syntax.type") +
              (paint(" (" + state + ")") if state else ""))
        for part in lines:
            print(paint(part, role))


STATE_NAMES = {"D": "Uninterruptible sleep", "I": "Idle", "R": "Runnable", "S": "Sleeping",
               "T": "Stopped", "t": "Tracing stop", "U": "Uninterruptible wait",
               "X": "Dead", "Z": "Zombie"}


def main():
    parser = argparse.ArgumentParser(prog="dotfiles-preview process", description=__doc__)
    parser.add_argument("--view", choices=("tree", "files", "summary"), required=True)
    parser.add_argument("pid", help="positive process ID")
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*", args.pid):
        parser.error("PID must be a positive integer")

    colors = read_colors() if os.environ.get("DOTFILES_PREVIEW_COLOR") == "always" else {}

    def paint(text, role="text", bold=False):
        text = safe(text)
        color = colors.get(role, "")
        if not text or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            return text
        red, green, blue = bytes.fromhex(color[1:])
        return f"\033[{('1;' if bold else '')}38;2;{red};{green};{blue}m{text}\033[0m"

    def heading(text):
        print(paint(text, "heading", bold=True))

    def fields(*items):
        print("  ".join(paint(label + " ", "text.muted") + paint(value, role)
                        for label, value, role in items))

    info, error = command(["ps", "-ww", "-p", args.pid, "-o", "pid=,ppid=,user=,stat=,pcpu=,pmem=,etime=,command="])
    if not info:
        print(paint(error or f"Process {args.pid} is no longer available.", "status.warning"))
        return
    details = info.split(None, 7)
    if len(details) != 8:
        print(paint(info))
        return
    pid, parent, owner, state, cpu, memory, elapsed, invocation = details
    pids = [pid]
    command_in_tree = False
    if args.view == "tree":
        # A bare PID works with both Homebrew pstree and Linux psmisc pstree.
        tree, tree_error = command(["pstree", args.pid])
        tree_rows = tree.splitlines()
        for line in tree_rows:
            row = TREE_ROW.fullmatch(line)
            if row:
                tree_pid = row[2].lstrip("0")
                pids.append(tree_pid)
                if tree_pid == pid and row[6] == invocation:
                    command_in_tree = True
    names = executable_names(pids)
    executable = executable_prefix(invocation, pid, names)
    name = os.path.basename(executable or names.get(pid, ""))
    if name:
        print(paint(name, "syntax.function", bold=True), end="  ")
    fields(("PID", pid, "syntax.number"), ("User", owner, "text"))

    if args.view == "files":
        output, error = command(["lsof", "-nP", "-p", args.pid, "-F0fatPnT"])
        rows = file_records(output)
        if rows:
            heading("Open files (partial)" if error else f"Open files ({len(rows)})")
            file_table(rows, paint)
        else:
            heading("Open files")
        if error:
            print(paint(error, "status.warning"))
        elif not rows:
            print(paint("No open files are visible for this process.", "text.muted"))
    elif args.view == "tree":
        heading("Process tree (partial)" if tree_rows and tree_error else "Process tree")
        for line in tree_rows:
            print(tree_line(line, names, paint))
        if tree_error:
            print(paint(tree_error, "status.warning"))
        elif not tree_rows:
            print(paint("Process tree is no longer available.", "text.muted"))
    else:
        state_label = STATE_NAMES.get(state[0])
        fields(("State", f"{state_label} ({state})" if state_label else state, "text"),
               ("CPU", cpu + "%", "syntax.number"), ("Memory", memory + "%", "syntax.number"))
        fields(("Elapsed", elapsed, "syntax.number"), ("Parent", parent, "syntax.number"))

    if not command_in_tree:
        print()
        heading("Command")
        print(command_line(invocation, executable, paint))


if __name__ == "__main__":
    main()
