#!/usr/bin/env python3
"""Render process observations with the active theme's semantic colors."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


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
    return "".join(char if char.isprintable() or char in "\n\t" else repr(char)[1:-1] for char in text)


def command(arguments):
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, errors="replace", timeout=5)
    except FileNotFoundError:
        return "", f"{arguments[0]} is not installed."
    except subprocess.TimeoutExpired:
        return "", f"{arguments[0]} did not finish within 5 seconds."
    except OSError as error:
        return "", str(error)
    return result.stdout.rstrip(), result.stderr.strip()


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


def command_line(line, pid, names, paint):
    # ps and Homebrew pstree flatten argv. Only mark a complete prefix
    # corroborated by ps comm, which can itself be an application path with spaces.
    executable = names.get(pid)
    if not executable:
        return paint(line)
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
            return paint(name, "syntax.function") + paint(line[len(name):])
    return paint(line)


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
                + command_line(invocation, pid.lstrip("0"), names, paint))
    parts = TREE_TOKEN.split(line)
    for index, part in enumerate(parts):
        if index % 2 == 0:
            parts[index] = paint(part, "syntax.function")
        elif part.startswith("("):
            parts[index] = paint("(") + paint(part[1:-1], "syntax.number") + paint(")")
        else:
            parts[index] = paint(part, "border")
    return "".join(parts)


def file_line(line, columns, paint):
    # Common leading columns are always populated. Leave the optional numeric
    # columns as printed by lsof, including their padding and empty fields.
    field_roles = {"COMMAND": "syntax.function", "PID": "syntax.number",
                   "USER": "text.muted", "FD": "text", "TYPE": "syntax.type"}
    pieces = []
    end = 0
    for field, value in zip(columns, re.finditer(r"\S+", line)):
        if field not in field_roles:
            break
        pieces.extend((line[end:value.start()], paint(value[0], field_roles[field])))
        end = value.end()
    tail = line[end:]
    name = re.search(r"(?<!\S)(/.*)$|\b(?:TCP|UDP)\s+(\S+)", tail)
    if name:
        start, stop = name.span(name.lastindex)
        pieces.extend((paint(tail[:start]), paint(tail[start:stop], "markup.link"), paint(tail[stop:])))
    else:
        pieces.append(paint(tail))
    return "".join(pieces)


def main():
    parser = argparse.ArgumentParser(prog="dotfiles-preview process", description=__doc__)
    parser.add_argument("--view", choices=("tree", "files"), required=True)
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
    if args.view == "tree":
        # A bare PID works with both Homebrew pstree and Linux psmisc pstree.
        tree, tree_error = command(["pstree", args.pid])
        tree_rows = tree.splitlines()
        for line in tree_rows:
            row = TREE_ROW.fullmatch(line)
            if row:
                pids.append(row[2].lstrip("0"))
    names = executable_names(pids) if colors else {}
    print(paint("Process ", "heading", bold=True) + paint(pid, "syntax.number", bold=True))
    print(command_line(invocation, pid, names, paint))
    fields(("Owner", owner, "text"), ("Parent", parent, "syntax.number"), ("State", state, "text"))
    fields(("CPU", cpu + "%", "syntax.number"), ("Memory", memory + "%", "syntax.number"),
           ("Elapsed", elapsed, "syntax.number"))
    print()

    if args.view == "files":
        heading("Open files")
        output, error = command(["lsof", "-nP", "-p", args.pid])
        lines = output.splitlines()
        if lines:
            columns = lines[0].split()
            print(paint(lines[0], "markup.table.header", bold=True))
            for line in lines[1:]:
                print(file_line(line, columns, paint))
        else:
            print(paint(error or "No open files are visible for this process.", "text.muted"))
    else:
        heading("Process tree")
        if tree_rows:
            for line in tree_rows:
                print(tree_line(line, names, paint))
        else:
            print(paint(tree_error or "Process tree is no longer available.", "text.muted"))


if __name__ == "__main__":
    main()
