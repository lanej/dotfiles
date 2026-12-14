"""Select and preview Git revisions, pull requests, and unstaged changes."""

from itertools import chain
import json
import os
import re
import shutil
import subprocess
import sys

from preview_style import pack_fields, painter, safe, theme_directory


def git_value(*args):
    result = subprocess.run(["git", "--no-pager", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    return os.fsdecode(result.stdout).rstrip("\n") if result.returncode == 0 else ""


def preview_height():
    rows = os.environ.get("FZF_PREVIEW_LINES", "")
    return int(rows) if rows.isdecimal() else 24


def delta_command():
    if os.environ.get("DOTFILES_PREVIEW_COLOR") != "always" or not shutil.which("delta"):
        return None
    config = theme_directory() / "delta.gitconfig"
    if not config.is_file():
        return None
    # Old or missing Bat caches otherwise cause Delta to silently use another syntax palette.
    themes = subprocess.run(["delta", "--list-syntax-themes"], capture_output=True)
    syntax = "Dotfiles" if b"Dotfiles" in themes.stdout.split() else "none"
    return ["delta", "--config", str(config), "--features=dotfiles", "--true-color=always",
            "--paging=never", "--keep-plus-minus-markers", "--syntax-theme=" + syntax,
            "--file-decoration-style=none", "--hunk-header-decoration-style=none",
            "--hunk-header-style=raw", "--line-numbers-left-format=", "--line-numbers-right-format="]


def render_stats(source, paint, limit):
    # --numstat emits tab-separated rows, followed by an empty line before the patch.
    files = added = removed = binaries = 0
    rows = []
    first_patch_line = None
    for raw in source:
        if raw == b"\n":
            break
        fields = raw.rstrip(b"\n").split(b"\t", 2)
        if len(fields) != 3:
            first_patch_line = raw
            break
        ins, dels, name = fields
        binary = ins == b"-" and dels == b"-"
        if not binary and not (ins.isdigit() and dels.isdigit()):
            first_patch_line = raw
            break
        files += 1
        if binary:
            binaries += 1
        else:
            added += int(ins)
            removed += int(dels)
        if len(rows) < limit:
            counts = (paint("binary", "text.muted") if binary else
                      paint("+" + ins.decode(), "diff.add") + " " + paint("−" + dels.decode(), "diff.delete"))
            rows.append(paint(os.fsdecode(name)) + "  " + counts)
    if files:
        print(paint(f"{files} file" + ("s" if files != 1 else ""), "text.strong") + "  " +
              paint(f"+{added}", "diff.add") + " " + paint(f"−{removed}", "diff.delete") +
              (paint(f"  {binaries} binary", "text.muted") if binaries else ""))
        for row in rows:
            print(row)
    return chain((first_patch_line,), source) if first_patch_line else source


def diff(args, paint, paths=(), summary=False):
    short = preview_height() < 16
    command = ["git", "--literal-pathspecs", "--no-pager", *args, "--no-ext-diff", "--no-textconv",
               "--color=never", "--patch"]
    if short:
        command.append("--unified=1")
    if summary:
        command.append("--numstat")
    command.extend(["--", *paths])
    native = delta_command()
    with subprocess.Popen(command, stdout=subprocess.PIPE) as source:
        patch = source.stdout
        if summary:
            patch = render_stats(patch, paint, 0 if short else min(3, preview_height() // 8))
        first = next(patch, None)
        if paths and (not native or first is None):
            print(paint(paths[0], "heading", bold=True))
        if first is None:
            if paths:
                print(paint("No unstaged changes.", "text.muted"))
            return source.wait()
        sys.stdout.flush()
        # Delta inserts empty separator rows before file headings. Retain all actual
        # diff lines, including added/removed blank lines and blank context with its space.
        compact = subprocess.Popen(["sed", "/^$/d"], stdin=subprocess.PIPE) if native else None
        delta = subprocess.Popen(native, stdin=subprocess.PIPE, stdout=compact.stdin) if native else None
        in_hunk = False
        try:
            for raw in chain((first,), patch):
                line = safe(os.fsdecode(raw.removesuffix(b"\n")).expandtabs(4))
                if line.startswith("diff --"):
                    in_hunk = False
                if line.startswith("@@"):
                    in_hunk = True
                    # Keep combined-diff ranges intact when a long function signature would wrap.
                    ranges = re.match(r"^(@@+)( .*? )\1", line) if short else None
                    rendered = paint(ranges.group() if ranges else line, "text.muted")
                elif delta:
                    rendered = line
                elif not in_hunk and line.startswith("diff --"):
                    if paths:
                        continue
                    rendered = paint(line, "heading", bold=True)
                elif not in_hunk and line.startswith(("index ", "--- ", "+++ ")):
                    continue
                else:
                    role = {"+": "diff.add", "-": "diff.delete"}.get(line[:1], "text")
                    rendered = paint(line, role)
                if delta:
                    delta.stdin.write((rendered + "\n").encode())
                else:
                    print(rendered)
        finally:
            source.stdout.close()
            if delta:
                delta.stdin.close()
                delta.wait()
                compact.stdin.close()
                compact.wait()
        status = source.wait()
        if delta and not status:
            return delta.returncode or compact.returncode
        return status


def commit_details(ref):
    fields = git_value("show", "-s", "--no-notes", "--no-show-signature",
                       "--format=%h%x00%s%x00%an%x00%as", "--end-of-options", ref, "--")
    return fields.split("\0") if fields else []


def stage_files(window):
    changes = subprocess.run(["git", "diff", "--no-ext-diff", "--no-renames", "--name-status", "-z", "--"],
                             stdout=subprocess.PIPE)
    if changes.returncode:
        return changes.returncode
    if not changes.stdout:
        print("No unstaged tracked changes.", file=sys.stderr)
        return 0
    labels = {"M": "Modified", "D": "Deleted", "T": "Type changed", "A": "Added", "U": "Unmerged"}
    fields = os.fsdecode(changes.stdout).split("\0")
    rows = {}
    for code, path in zip(fields[::2], fields[1::2]):
        # Unmerged paths can have both an unmerged and a modified entry in git diff.
        label = labels.get(code, code)
        display = safe(path.replace("\\", "\\\\"))
        rows.setdefault(path, f"{json.dumps(path)}\t{display}  ·  {label}\n")
    command = ["dotfiles-fzf", "--fit-preview=detail", "--reverse", "--multi", "--delimiter=\t", "--with-nth=2", "--tiebreak=index",
               "--prompt", "Stage changes > ", "--bind", "alt-j:preview-down,alt-k:preview-up",
               "--preview-window", window, "--preview", '"$HOME/.files/bin/dotfiles-preview" git unstaged {1}']
    selected = subprocess.run(command, input="".join(rows.values()), text=True, stdout=subprocess.PIPE)
    if selected.returncode or not selected.stdout:
        return selected.returncode
    paths = [os.fsencode(json.loads(row.split("\t", 1)[0])) for row in selected.stdout.splitlines()]
    return subprocess.run(["git", "--literal-pathspecs", "add", "-u", "--pathspec-from-file=-", "--pathspec-file-nul"],
                          input=b"\0".join(paths) + b"\0").returncode


def unstaged_preview(record):
    path = json.loads(record)
    paint = painter()
    return diff(["diff"], paint, paths=(path,))


def git_preview(kind, key, paint):
    if kind == "commit" and not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", key):
        return 2
    if kind == "remote" and not key.startswith("refs/remotes/"):
        return 2
    ref = "refs/heads/" + key if kind == "branch" else key
    details = commit_details(ref)
    if len(details) != 4:
        print(paint("Commit is no longer available." if kind == "commit" else
                    "Branch is no longer available.", "status.warning"))
        return 1
    short, subject, author, date = details
    if kind == "commit":
        print(paint(subject or "(no subject)", "heading", bold=True))
        print(paint(short, "syntax.number"), paint(author), paint(date, "text.muted"), sep="  ")
        return diff(["show", "--format=", "--no-notes", "--no-show-signature", ref], paint, summary=True)

    name = key.removeprefix("refs/remotes/") if kind == "remote" else key
    advertised = git_value("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    base = next((ref for ref in (advertised, "refs/heads/main", "refs/heads/master")
                 if ref and git_value("rev-parse", "--verify", ref)), "HEAD")
    base_label = base.removeprefix("refs/remotes/").removeprefix("refs/heads/")
    if base == "HEAD":
        base_label = git_value("symbolic-ref", "--quiet", "--short", "HEAD") or "HEAD"
    comparison = f"Changes since {base_label}"
    if preview_height() < 16:
        print(paint(name, "heading", bold=True), paint(comparison, "text.muted"), sep="  ·  ")
    else:
        print(paint(name, "heading", bold=True))
        print(paint(short, "syntax.number"), paint(subject or "(no subject)"), sep="  ")
        print(paint(comparison, "text.muted"))
    ancestor = git_value("merge-base", base, ref)
    if not ancestor:
        print(paint(f"No common base with {base_label}.", "text.muted"))
        return 0
    if subprocess.run(["git", "diff", "--quiet", "--no-ext-diff", ancestor, ref, "--"]).returncode == 0:
        print(paint("No file changes.", "text.muted"))
        return 0
    return diff(["diff", ancestor, ref], paint, summary=True)


def pull_requests(data):
    # Both CLIs write successive JSON arrays when a repository has multiple pages.
    decoder = json.JSONDecoder()
    offset = 0
    while offset < len(data):
        if data[offset].isspace():
            offset += 1
            continue
        page, offset = decoder.raw_decode(data, offset)
        yield from page


def pr_candidates(client):
    response = subprocess.run([client, "api", "--paginate", "repos/{owner}/{repo}/pulls?state=open&per_page=100"],
                              stdout=subprocess.PIPE)
    if response.returncode:
        return response.returncode
    for pr in pull_requests(response.stdout.decode()):
        number = int(pr["number"])
        author = (pr["user"] or {}).get("login")
        attribution = f"  @{safe(author)}" if author else ""
        title = safe(pr["title"])
        draft = "Draft  " if pr.get("draft") else ""
        body = (pr.get("body") or "").strip()
        metadata = [number, pr["title"], author, "Draft" if draft else "Open",
                    pr["head"]["label"], pr["base"]["ref"], body[:800] + ("…" if len(body) > 800 else "")]
        print(f"{number}\t#{number}  {draft}{title}{attribution}\t{json.dumps(metadata, ensure_ascii=True)}")
    return 0


def pr_preview(record, paint):
    number, title, author, state, source, target, body = json.loads(record)
    print(paint(f"#{number}", "syntax.number"), paint(title, "heading", bold=True), sep="  ")
    branches = paint(source, "text.strong") + " → " + paint(target, "text.strong")
    print(pack_fields(branches, paint(state), paint("@" + author, "text.muted") if author else ""))
    if body:
        for line in body.splitlines():
            print(paint(line))
    return 0


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "stage":
        return stage_files(args[1])
    if len(args) == 2 and args[0] == "unstaged":
        return unstaged_preview(args[1])
    if len(args) == 2 and args[0] == "pr-list" and args[1] in ("hub", "gh"):
        return pr_candidates(args[1])
    if len(args) != 2 or args[0] not in ("branch", "remote", "commit", "pr"):
        return 2
    kind, key = args
    paint = painter()
    return pr_preview(key, paint) if kind == "pr" else git_preview(kind, key, paint)


if __name__ == "__main__":
    raise SystemExit(main())
