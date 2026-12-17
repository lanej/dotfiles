#!/usr/bin/env python3
"""Render process observations with the active theme's semantic colors."""

import argparse
import os
import re
import subprocess
import sys

from preview_style import cell_width, pack_fields, painter, preview_columns, safe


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


def invocation_line(line, executable, paint):
    spans = [paint(executable, "syntax.function")]
    for word in re.findall(r"""'[^']*'|"[^"]*"|\s+|\S+""", line[len(executable):]):
        role = "text"
        if word.startswith("-"):
            role = "syntax.constant"
        elif word.startswith(('"', "'")):
            role = "syntax.string"
        elif word.isdecimal():
            role = "syntax.number"
        elif word.startswith("$"):
            role = "syntax.variable"
        elif word in {"&&", "||", "|"}:
            role = "syntax.operator"
        spans.append(paint(word, role))
    return "".join(spans)


def candidates():
    # Only paint the visible projection. Keep the PID and original row intact.
    if not os.environ.get("NO_COLOR"):
        os.environ["DOTFILES_PREVIEW_COLOR"] = "always"
    paint = painter()
    header = next(sys.stdin, "")
    sys.stdout.write(header)
    column = header.partition("\t")[0].find("COMMAND")
    for row in sys.stdin:
        display, tab, raw = row.partition("\t")
        if column >= 0 and tab:
            line = display[column:]
            executable = line.partition(" ")[0]
            script = shell_preview(line, executable, paint, inline=True)
            display = safe(display[:column]) + (script or invocation_line(line, executable, paint))
        sys.stdout.write(display + tab + raw)


# ps flattens argv. Only expand recognizable shell invocations for display.
SHELL = re.compile(r"(?<!\S)(?:/\S*/)?(?:ba|da|z|k)?sh\s+-[ilxue]*c\s+")
TOKEN = re.compile(
    r"""'(?:[^']*)'|"(?:\\.|[^"\\])*"|\\.|\s+|&&|\|\||;;|>&|"""
    r"""[;&|<>]|\$\w+|[\w./-]+|."""
)


def shell_preview(line, executable, paint, inline=False):
    if os.path.basename(executable) not in {"ssh", "bash", "sh", "dash", "zsh", "ksh"}:
        return None
    match = SHELL.search(line)
    if not match:
        return None
    body = line[match.end():]
    # Remote commands often retain the outer quotes around the entire script.
    quote = body[:1] if len(body) > 1 and body[0] in "'\"" and body[-1] == body[0] else ""
    if quote:
        body = body[1:-1]
    tokens = TOKEN.findall(body)
    if "'" in tokens or '"' in tokens or "<<" in body:
        return None

    prefix = line[:match.end()].rstrip()
    rows = [[invocation_line(prefix, executable, paint)]]
    if quote:
        rows[0].append(paint(" " + quote))
    depth = 0
    start = True
    gap = " " if inline and not quote else ""
    width = preview_columns()
    used = 0
    for token in tokens:
        if token.isspace():
            gap = token
            continue
        closer = start and token in {"fi", "done", "else", "elif", "}"}
        if closer:
            depth = max(0, depth - 1)
        size = cell_width(safe(token))
        if not inline and (not used or (gap and used + len(gap) + size > width)):
            used = 2 + 2 * min(depth, 8) + (2 if used else 0)
            rows.append([" " * used])
            gap = ""
        role = "text"
        if closer or (start and token in {"if", "for", "while", "until", "then", "do", "{"}):
            role = "syntax.keyword"
        elif token.startswith(('"', "'")):
            role = "syntax.string"
        elif token.startswith("$"):
            role = "syntax.variable"
        elif token[0] in ";&|<>=":
            role = "syntax.operator"
        elif token.isdecimal():
            role = "syntax.number"
        elif token.startswith("-"):
            role = "syntax.constant"
        elif start:
            role = "syntax.function"
        rows[-1].append(paint(gap + token, role))
        used += len(gap) + size
        gap = ""
        opens = start and token in {"then", "do", "else", "{"}
        if opens:
            depth += 1
        if opens or token in {";", ";;", "&&", "||", "|"}:
            used = 0
        start = not used or (start and token in {"if", "elif", "while", "until"})
    if quote:
        if not inline:
            rows.append([])
        rows[-1].append(paint(quote))
    return "\n".join("".join(row) for row in rows)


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
    columns = preview_columns()
    resource_width = max(len("RESOURCE"), min(max(cell_width(row[1]) for row in rows),
                                              columns - fd_width - type_width - 4))
    header = f'{"RESOURCE":<{resource_width}}  {"FD":<{fd_width}}  TYPE'
    print(paint(header, "markup.table.header", bold=True))
    for _, target, fd, kind, state in rows:
        lines = resource_lines(target, resource_width)
        first = next(lines)
        print(paint(first) + " " * (resource_width - cell_width(first) + 2) +
              paint(fd.ljust(fd_width), "text.muted") + "  " + paint(kind, "text.muted") +
              (paint(" (" + state + ")") if state else ""))
        for part in lines:
            print(paint(part))


STATE_NAMES = {"D": "Uninterruptible sleep", "I": "Idle", "R": "Runnable", "S": "Sleeping",
               "T": "Stopped", "t": "Tracing stop", "U": "Uninterruptible wait",
               "X": "Dead", "Z": "Zombie"}


def process_snapshot():
    # One portable snapshot supplies both executable metadata and parent edges.
    output, _ = command(["ps", "-axww", "-o", "pid=,ppid=,comm="])
    names, children = {}, {}
    for row in output.splitlines():
        fields = row.split(None, 2)
        if len(fields) == 3:
            pid, parent, name = fields
            names[pid] = name
            children.setdefault(parent, []).append(pid)
    return names, children


def descendant_lines(root, names, children, paint):
    stack = [(root, "")]
    seen = {root}
    while stack:
        parent, prefix = stack.pop()
        if parent != root:
            yield (paint(prefix, "border") + paint(os.path.basename(names[parent]), "syntax.function")
                   + " " + paint(parent, "syntax.number"))
        indent = prefix[:-3] + ("│  " if prefix.endswith("├─ ") else "   ") if prefix else ""
        group = children.get(parent, [])
        for index in reversed(range(len(group))):
            pid = group[index]
            if pid not in seen:
                seen.add(pid)
                stack.append((pid, indent + ("└─ " if index == len(group) - 1 else "├─ ")))


def command_layout(text, descendants, paint):
    if not descendants:
        return text

    def width(line):
        return cell_width(re.sub(r"\x1b\[[0-9;]*m", "", line))

    left = text.splitlines()
    right = [paint("Descendants", "text.muted"), *descendants]
    space = preview_columns() - max(map(width, right)) - 5
    if space < max(map(width, left)):
        return text + "\n\n" + "\n".join(right)

    rows = []
    for index in range(max(len(left), len(right))):
        line = left[index] if index < len(left) else ""
        if index < len(right):
            line += " " * (space - width(line)) + paint("  │  ", "border") + right[index]
        rows.append(line)
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(prog="dotfiles-preview process", description=__doc__)
    parser.add_argument("--view", choices=("command", "tree", "files", "summary"), required=True)
    parser.add_argument("pid", help="positive process ID")
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*", args.pid):
        parser.error("PID must be a positive integer")

    paint = painter()

    def field(label, value, role="text"):
        return paint(label + " ", "text.muted") + paint(value, role)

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
    if args.view == "command":
        names, children = process_snapshot()
    else:
        names = executable_names(pids)
    executable = executable_prefix(invocation, pid, names)
    script = shell_preview(invocation, executable, paint)
    if args.view == "command":
        descendants = list(descendant_lines(pid, names, children, paint))
        print(command_layout(script or invocation_line(invocation, executable, paint), descendants, paint))
        return
    name = os.path.basename(executable or names.get(pid, ""))
    identity = [paint(name, "heading", bold=True), field("PID", pid, "syntax.number"), field("User", owner)]
    if args.view == "files":
        output, error = command(["lsof", "-nP", "-p", args.pid, "-F0fatPnT"])
        rows = file_records(output)
        label = "Open files"
        if rows:
            label += " (partial)" if error else f" ({len(rows)})"
        print(pack_fields(*identity, paint(label, "text.muted")))
        if rows:
            file_table(rows, paint)
        if error:
            print(paint(error, "status.warning"))
        elif not rows:
            print(paint("No open files are visible for this process.", "text.muted"))
    elif args.view == "tree":
        label = "Process tree (partial)" if tree_rows and tree_error else "Process tree"
        print(pack_fields(*identity, paint(label, "text.muted")))
        for line in tree_rows:
            row = TREE_ROW.fullmatch(line)
            if script and row and row[2].lstrip("0") == pid and row[6] == invocation:
                line = line[:row.start(6)] + executable
            print(tree_line(line, names, paint))
        if tree_error:
            print(paint(tree_error, "status.warning"))
        elif not tree_rows:
            print(paint("Process tree is no longer available.", "text.muted"))
    else:
        print(pack_fields(*identity))
        state_label = STATE_NAMES.get(state[0])
        print(pack_fields(field("State", f"{state_label} ({state})" if state_label else state),
                          field("CPU", cpu + "%", "syntax.number"), field("Memory", memory + "%", "syntax.number"),
                          field("Elapsed", elapsed, "syntax.number"), field("Parent", parent, "syntax.number")))

    if script:
        print(script)
    elif not command_in_tree:
        print(command_line(invocation, executable, paint))


if __name__ == "__main__":
    if sys.argv[1:] == ["--candidates"]:
        candidates()
    else:
        main()
