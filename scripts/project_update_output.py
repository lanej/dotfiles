"""Terminal progress and summaries for the project-update CLI."""

from collections import Counter
from contextlib import contextmanager
import os
import re
import signal
import sys


ACTIVITIES = {
    "pull": "Pulling",
    "build": "Building",
    "checkpoint-requested": "Checkpointing",
    "replacement-requested": "Replacing",
    "restoration-requested": "Restoring",
    "original-restoration-requested": "Restoring original",
}


def text(value):
    return "".join(character if character.isprintable() else " " for character in str(value))


def reason_text(value):
    first, *_ = str(value).splitlines() or [""]
    if first == "active-octo-work-has-no-confirmed-native-checkpoint-or-image-is-unmanaged":
        return "Publisher replacement refused: active work has no confirmed native checkpoint or the running image is unmanaged"
    code, separator, detail = text(first).partition(": ")
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", code):
        code = code.replace("-", " ").capitalize()
    return code + separator + detail


def outcome(row):
    if row.get("outcome") != "ok":
        return row["outcome"]
    return "deferred" if row.get("activation") == "deferred" else "ok"


STYLES = {
    "pending": ("▫", ".", "90"),
    "active": ("▸", ">", "36"),
    "ok": ("✓", "+", "32"),
    "deferred": ("◷", "~", "34"),
    "incomplete": ("!", "!", "33"),
    "failed": ("✗", "x", "31"),
}
WAITING = {"pull": "Pending", "build": "Build next", "inventory": "Inspect next", "verify": "Verify next"}


def paint(value, color, enabled):
    return f"\x1b[{color}m{value}\x1b[0m" if enabled and value else value


def display_options(stream):
    encoding = stream.encoding or "ascii"
    try:
        ("".join(style[0] for style in STYLES.values()) + "▰▱").encode(encoding)
    except UnicodeEncodeError:
        unicode = False
    else:
        unicode = True
    color = stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM", "dumb") != "dumb"
    return unicode, color


def glyph(state, unicode, color):
    symbol, plain, tone = STYLES[state]
    return paint(symbol if unicode else plain, tone, color)


def bar(done, total, width, unicode, color, tone="36"):
    fill = width * done // total if total else 0
    full, empty = ("▰", "▱") if unicode else ("=", "-")
    return paint(full * fill, tone, color) + paint(empty * (width - fill), "90", color)


def milestones(action, project, row):
    steps = ["inventory"]
    if not project.get("activation_deferred") and outcome(row) != "deferred":
        steps.append("verify")
    if action != "update" or row.get("participation") == "dependent-recovery":
        return steps
    if project.get("pull_deferred"):
        return steps
    if project.get("build_deferred") or row.get("staging") == "deferred":
        return ["pull", *steps]
    return ["pull", "build", *steps]


def progress_rows(action, projects, snapshot, width, height, unicode, color):
    rows = snapshot["results"]
    active = snapshot.get("active_steps", {})
    previous_active = snapshot.get("active_step")
    if previous_active:
        active = {previous_active["project"]: previous_active["step"]}
    planned = [(row, milestones(action, projects.get(row["project"], {}), row)) for row in rows]
    total = sum(len(steps) for _, steps in planned)
    done = sum(step in row["completed"] for row, steps in planned for step in steps)
    count = f"{done}/{total} milestones"
    overall_width = min(34, width - len(count) - len("Overall   "))
    lines = [paint(f"Project {action}"[:width], "1;36", color)]
    if overall_width > 0:
        lines.append(f"{paint('Overall', '1', color)}  {bar(done, total, overall_width, unicode, color)} {count}")
    else:
        lines.append(count[:width])
    lines.append("")

    compact = width < 50
    name_limit = max(0, width // 2 - 3) if compact else width // 3
    name_width = min(max((len(row["project"]) for row in rows), default=0), 24, name_limit)
    bar_width = min(max(0, width - name_width - 19), 24)
    limit = max(0, height - 4) if width >= 8 else 0
    if len(planned) > limit:
        # Keep busy rows visible in short panes while retaining order within each group.
        planned.sort(key=lambda item: item[0]["project"] not in active)
    for row, steps in planned[:limit]:
        name = row["project"]
        completed = set(row["completed"])
        completed_steps = sum(step in completed for step in steps)
        activity = active.get(name, row.get("phase"))
        state = outcome(row)
        if state != "ok":
            label = state.capitalize()
        elif "verify" in completed:
            label = "Verified"
        elif activity == "checkpoint-requested" and "checkpoint" in completed:
            state, label = "pending", "Checkpointed"
        elif activity == "restoration-requested" and "restore" in completed:
            state, label = "pending", "Verify next"
        else:
            next_step = next((step for step in steps if step not in completed), None)
            state = "active" if activity in ACTIVITIES else "pending"
            label = ACTIVITIES.get(activity, WAITING.get(next_step, "Pending"))
        prefix = f"{glyph(state, unicode, color)} "
        # Keep names on single-width cells even with custom registry keys.
        label_name = text(name).encode("ascii", "replace").decode("ascii")[:name_width]
        track = bar(completed_steps, len(steps), bar_width, unicode, color, STYLES[state][2])
        label_width = max(0, width - name_width - bar_width - 5)
        lines.append(f"{prefix}{label_name:<{name_width}}  {track} {paint(label[:label_width], STYLES[state][2], color)}")
    if len(rows) > limit:
        lines.append(f"{len(rows) - limit} more projects"[:width])
    return "\n".join(lines[:height])


@contextmanager
def terminal_progress(action, projects, human):
    stream = sys.stderr
    if not human or not stream.isatty() or os.environ.get("TERM", "dumb") == "dumb":
        yield None
        return

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    unicode, color = display_options(stream)
    previous = signal.signal(signal.SIGTERM, terminate)
    last = None

    def update(snapshot):
        nonlocal last
        size = os.get_terminal_size(stream.fileno())
        frame = progress_rows(action, projects, snapshot, (size.columns or 80) - 1, size.lines or 24, unicode, color)
        if frame != last:
            opening = "\x1b[?1049h\x1b[?25l" if last is None else ""
            last = frame
            stream.write(opening + "\x1b[H\x1b[2J" + frame)
            stream.flush()

    try:
        yield update
    finally:
        try:
            if last is not None:
                stream.write("\x1b[?25h\x1b[?1049l")
                stream.flush()
        finally:
            signal.signal(signal.SIGTERM, previous)


def summary(action, rows, *, preview=False, directory=None):
    if not rows:
        return "No projects selected."
    unicode, color = display_options(sys.stdout)
    lines = [paint(f"Project {action}" + (" dry run" if preview else ""), "1;36", color)]
    for row in rows:
        name = text(row["project"])
        if preview:
            steps = ", ".join(row["steps"])
            deferred = " (activation deferred)" if row.get("activation") == "deferred" else ""
            branch = f" on {text(row['branch'])}" if row.get("branch") else ""
            lines.append(f"  {name}{branch}: {steps}{deferred}")
            continue
        state = outcome(row)
        reason = row.get("error") or row.get("reason")
        if row.get("failed_step") and row.get("step_log"):
            detail = f"{row['failed_step'].capitalize()} failed (exit {row['step_exit_code']}). See {text(row['step_log'])}"
        elif reason:
            detail = reason_text(reason)
        elif state == "deferred":
            detail = "Existing sessions preserved"
        elif "verify" in row["completed"]:
            detail = "Verified"
        elif "checkout_revision" in row:
            detail = f"Checkout {row['checkout_revision'][:8]} ({'dirty' if row['dirty'] else 'clean'})"
            if row.get("upstream_revision"):
                detail += f", upstream {row['upstream_revision'][:8]}"
            if row.get("checkout_versions"):
                detail += f", tags {', '.join(row['checkout_versions'])}"
        else:
            detail = ", ".join(row["completed"])
        if row.get("version"):
            detail += f" (declared {text(row['version'])})"
        badge = paint(f"{state.upper():<10}", STYLES[state][2], color)
        lines.append(f"  {glyph(state, unicode, color)} {badge} {name}  {detail}".rstrip())
        runtime = row.get("runtime")
        if isinstance(runtime, dict):
            revisions = [f"{label} {revision[:8]}" for key, label in (
                ("installed_revision", "Installed"), ("selected_revision", "selected"), ("running_revision", "running"),
            ) if isinstance(revision := runtime.get(key), str) and re.fullmatch(r"[0-9a-f]{40,64}", revision)]
            if revisions:
                lines.append(f"               {', '.join(revisions)}")
        targets = row.get("target_results", [])
        for target in targets:
            target_reason = target.get("error") or target.get("reason")
            if len(targets) == 1 and "/" not in target["target"]:
                if target_reason and target_reason != reason:
                    lines.append(f"               {text(target['target'])}: {reason_text(target_reason)}")
                continue
            target_name = text(target["target"])
            if name == "studio" and target_name == "local":
                target_name = "indie/local"
            target_state = outcome(target)
            if target_reason:
                target_detail = reason_text(target_reason)
            elif target_state == "deferred":
                target_detail = "Existing sessions preserved"
            elif "verify" in target.get("completed", []):
                target_detail = "Already current" if target.get("activation") == "already-current" else "Verified"
            else:
                target_detail = reason_text(target.get("phase") or "pending")
            target_badge = paint(f"{target_state.upper():<10}", STYLES[target_state][2], color)
            lines.append(f"    {glyph(target_state, unicode, color)} {target_badge} {target_name}  {target_detail}")

    if not preview:
        counts = Counter(outcome(row) for row in rows)
        lines.append("")
        lines.append(", ".join(f"{counts[state]} {label}" for state, label in
                               (("ok", "completed"), ("deferred", "deferred"),
                                ("incomplete", "incomplete"), ("failed", "failed")) if counts[state]))
        if directory is not None:
            lines.append(f"Run details: {text(directory)}")
    return "\n".join(lines)
