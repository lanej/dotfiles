"""Select and preview Git revisions, pull requests, and unstaged changes."""

import json
import os
import re
import shutil
import subprocess
import sys

from preview_style import painter, safe


def git_value(*args):
    result = subprocess.run(["git", "--no-pager", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    return os.fsdecode(result.stdout).rstrip("\n") if result.returncode == 0 else ""


def diff(args, paint, paths=()):
    # Treat repository content as text before a renderer adds any terminal styling.
    command = ["git", "--literal-pathspecs", "--no-pager", *args,
               "--no-ext-diff", "--no-textconv", "--color=never", "--", *paths]
    use_delta = os.environ.get("DOTFILES_PREVIEW_COLOR") == "always" and shutil.which("delta")
    delta = subprocess.Popen(["delta", "--paging=never"], stdin=subprocess.PIPE) if use_delta else None
    with subprocess.Popen(command, stdout=subprocess.PIPE) as source:
        try:
            for raw in source.stdout:
                line = safe(os.fsdecode(raw.removesuffix(b"\n")).expandtabs(4))
                if delta:
                    delta.stdin.write((line + "\n").encode())
                else:
                    if line.startswith(("diff --git ", "--- ", "+++ ")):
                        role = "markup.link"
                    elif line.startswith("@@"):
                        role = "text.muted"
                    else:
                        role = {"+": "diff.add", "-": "diff.delete"}.get(line[:1], "text")
                    print(paint(line, role))
        finally:
            source.stdout.close()
            if delta:
                delta.stdin.close()
                delta.wait()
        return source.wait() or (delta.returncode if delta else 0)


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
    command = ["dotfiles-fzf", "--reverse", "--multi", "--delimiter=\t", "--with-nth=2", "--tiebreak=index",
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
    print(paint(path, "heading", bold=True), end="\n\n", flush=True)
    return diff(["diff", "--patch"], paint, paths=(path,))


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
        print(flush=True)
        return diff(["show", "--format=", "--no-notes", "--no-show-signature", "--stat", "--patch", ref], paint)

    print(paint(key.removeprefix("refs/remotes/") if kind == "remote" else key, "heading", bold=True))
    print(paint(short, "syntax.number"), paint(subject or "(no subject)"), sep="  ")
    print()
    base = git_value("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    # Repositories without an advertised default still have a useful local comparison.
    if not base or not git_value("rev-parse", "--verify", base):
        base = "HEAD"
    base_label = base.removeprefix("refs/remotes/")
    if base == "HEAD":
        base_label = git_value("symbolic-ref", "--quiet", "--short", "HEAD") or "HEAD"
    ancestor = git_value("merge-base", base, ref)
    if not ancestor:
        print(paint(f"No common base with {base_label}.", "text.muted"))
        return 0
    print(paint(f"Changes since {base_label}", "heading"), flush=True)
    if subprocess.run(["git", "diff", "--quiet", "--no-ext-diff", ancestor, ref, "--"]).returncode == 0:
        print(paint("No file changes.", "text.muted"))
        return 0
    return diff(["diff", "--stat", "--patch", ancestor, ref], paint)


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
        author = pr["user"]["login"]
        title = safe(pr["title"])
        draft = "Draft  " if pr.get("draft") else ""
        body = (pr.get("body") or "").strip()
        metadata = [number, pr["title"], author, "Draft" if draft else "Open",
                    pr["head"]["label"], pr["base"]["ref"], body[:800] + ("…" if len(body) > 800 else "")]
        print(f"{number}\t#{number}  {draft}{title}  @{safe(author)}\t{json.dumps(metadata, ensure_ascii=True)}")
    return 0


def pr_preview(record, paint):
    number, title, author, state, source, target, body = json.loads(record)
    print(paint(f"#{number}", "syntax.number"), paint(title, "heading", bold=True), sep="  ")
    print(paint(source, "markup.link"), "→", paint(target, "markup.link"))
    print(paint(state), paint("@" + author, "text.muted"), sep="  ")
    if body:
        print()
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
