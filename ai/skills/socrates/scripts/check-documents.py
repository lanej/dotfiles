#!/usr/bin/env python3
"""Check a linked-v1 Socrates session and, optionally, its reviewed snapshot.

Supported Markdown is deliberately small: ATX headings, direct inline links with
plain labels, GitHub-style heading fragments, and standalone HTML anchors before
headings. Reference-style links are not canonical item references. Fenced code,
YAML frontmatter, comments, and inline machine-data/path literals are not prose;
put ambiguous machine data in a fence. A bare inline-code ID is still a reference.

R/T tokens denote requirements/tasks. D/F/P tokens denote objects when defined or
used as an ID-title heading/link; undeclared P10/P50/P90 quantiles remain prose.
This checks document structure, not whether a plan's judgments are sound.
The plan directly indexes its specification, design documents and review records;
before a plan exists, the specification indexes the available design documents.

Snapshots cover spec.md, plan.md, critique.md, review.md and every file under
requirements/, tasks/, design/. Links within the session must stay in that set or
the excluded evidence locations: evidence/, history/, progress.md, verification.md.
Progress and verification references are checked without defining new objects.
Evidence locations are not snapshot inputs; normative content belongs in the
planning set. Links outside the session are source inputs, not approved content.
Only the named metadata fields below may change in the preamble of spec.md or
plan.md; child files compare byte-for-byte.
"""

import argparse
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


ROOT_FILES = ("spec.md", "plan.md", "critique.md", "review.md")
CHILD_DIRS = ("requirements", "tasks", "design")
REFERENCE_FILES = ("progress.md", "verification.md")
EVIDENCE_DIRS = ("evidence", "history")
MUTABLE_METADATA = re.compile(
    r"^(?:Status|Frozen|Approval|Approval reference|Execution authorization|"
    r"Authorization reference|Reviewed snapshot)\s*:", re.I
)
ITEM = r"[RTDFP][0-9]+[A-Z]*"
TOKEN = re.compile(rf"(?<![\w])({ITEM})(?![\w])")
TITLED = re.compile(rf"^({ITEM}) - (\S.*?)$")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
ANCHOR = re.compile(r"<a\s+(?:id|name)=[\"']([^\"']+)[\"']\s*>\s*</a>", re.I)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
NARRATIVE_COLUMN = re.compile(
    r"\b(?:action|description|deliverable|acceptance|criterion|criteria|predecessors?|"
    r"depends on|disposition|rationale|basis|check|requirement|decision|finding)\b", re.I
)


@dataclass
class Definition:
    identifier: str
    title: str
    path: Path
    line: int
    level: int
    fragments: set = field(default_factory=set)


@dataclass
class Document:
    path: Path
    lines: list
    anchors: set = field(default_factory=set)
    definitions: list = field(default_factory=list)
    links: list = field(default_factory=list)


def blank(text):
    return "".join("\n" if char == "\n" else " " for char in text)


def prose_lines(text):
    text = re.sub(r"<!--.*?-->", lambda match: blank(match.group()), text, flags=re.S)
    lines = text.splitlines()
    frontmatter = bool(lines and lines[0].strip() == "---")
    fence = None
    result = []
    for number, line in enumerate(lines):
        if frontmatter:
            if number and line.strip() in {"---", "..."}:
                frontmatter = False
            result.append("")
            continue
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            result.append("")
        elif marker:
            fence = marker[1]
            result.append("")
        else:
            result.append(line)
    return result


def inline_links(line):
    """Read direct links, including balanced parentheses in their destinations."""
    cursor = 0
    while match := re.search(r"(?<!!)(?<!\\)\[([^\]\n]+)\]\(", line[cursor:]):
        start = cursor + match.start()
        opening = cursor + match.end() - 1
        depth, end = 1, opening + 1
        while end < len(line) and depth:
            if line[end] == "\\":
                end += 2
                continue
            depth += (line[end] == "(") - (line[end] == ")")
            end += 1
        if depth:
            break
        raw = line[opening + 1:end - 1].strip()
        destination = raw[1:raw.index(">", 1)] if raw.startswith("<") and ">" in raw else raw.split(maxsplit=1)[0] if raw else ""
        yield start, end, match[1], destination
        cursor = end


def heading_slug(title):
    for start, end, label, _ in reversed(list(inline_links(title))):
        title = title[:start] + label + title[end:]
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title.lower()))


def parse_document(path):
    doc = Document(path, prose_lines(path.read_text()))
    counts, pending = {}, set()
    for number, line in enumerate(doc.lines, 1):
        anchor_ids = set(ANCHOR.findall(line))
        doc.anchors.update(anchor_ids)
        heading = HEADING.match(line)
        if heading:
            title = heading[2]
            slug = heading_slug(title)
            count = counts.get(slug, 0)
            counts[slug] = count + 1
            fragment = f"{slug}-{count}" if count else slug
            doc.anchors.add(fragment)
            item = TITLED.fullmatch(title)
            if item:
                doc.definitions.append(Definition(item[1], title, path, number, len(heading[1]), {fragment, *pending}))
            pending.clear()
        elif anchor_ids and not ANCHOR.sub("", line).strip():
            pending.update(anchor_ids)
        elif line.strip():
            pending.clear()
        doc.links.extend((number, *link) for link in inline_links(mask_inline_data(line)))
    return doc


def planning_files(root, errors):
    paths = {}
    for name in ROOT_FILES:
        path = root / name
        if path.exists() or path.is_symlink():
            paths[Path(name)] = path
    for name in CHILD_DIRS:
        directory = root / name
        if directory.is_symlink():
            errors.append(f"{directory}: planning directories must not be symlinks")
        elif directory.exists() and not directory.is_dir():
            errors.append(f"{directory}: expected a planning directory")
        elif directory.exists():
            for path in directory.rglob("*"):
                if path.is_file() or path.is_symlink():
                    paths[path.relative_to(root)] = path
    for path in paths.values():
        if path.is_symlink() or not path.is_file():
            errors.append(f"{path}: planning files must be regular files, not symlinks")
    return paths


def diagnostic(root, path, line, message):
    return f"{path.relative_to(root)}:{line}: {message}"


def metadata_normalized(data):
    """Ignore only allowed root fields before the first body heading."""
    lines = data.decode().splitlines(keepends=True)
    headings, preamble, result = 0, True, []
    for line, prose in zip(lines, prose_lines(data.decode())):
        if HEADING.match(prose):
            headings += 1
            if headings > 1:
                preamble = False
        if not (preamble and MUTABLE_METADATA.match(prose)):
            result.append(line)
    return "".join(result).encode()


def compare_snapshot(root, current, snapshot, errors):
    if not snapshot.is_dir() or snapshot.resolve() == root:
        errors.append("--compare requires a distinct mirrored snapshot directory")
        return
    previous = planning_files(snapshot, errors)
    for name in sorted(current.keys() - previous.keys()):
        errors.append(f"{name}: added since snapshot; revise and review the planning bundle")
    for name in sorted(previous.keys() - current.keys()):
        errors.append(f"{name}: removed since snapshot; restore it or revise and review the bundle")
    for name in sorted(current.keys() & previous.keys()):
        if not current[name].is_file() or not previous[name].is_file():
            continue
        before, after = previous[name].read_bytes(), current[name].read_bytes()
        if name.as_posix() in {"spec.md", "plan.md"}:
            before, after = metadata_normalized(before), metadata_normalized(after)
        if before != after:
            errors.append(f"{name}: changed since snapshot; approval covers the complete planning bundle")


def mask_inline_data(line):
    def replace(match):
        value = match[2].strip()
        machine = "/" in value or value.endswith(".md") or value.startswith(("{", "[")) or re.match(r"\w+\s*[=:]", value)
        return blank(match[0]) if machine else match[0]
    return re.sub(r"(`+)([^`]*?)\1", replace, line)


def check_tables(root, doc, definitions, errors):
    lines = doc.lines
    for index in range(1, len(lines)):
        cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
        if len(cells) < 2 or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        header = lines[index - 1]
        rows = []
        following = index + 1
        while following < len(lines) and "|" in lines[following] and lines[following].strip():
            rows.append(lines[following])
            following += 1
        objects = any(match[1] in definitions or match[1][0] in "RT" for row in rows for match in TOKEN.finditer(row)) or re.search(r"\b(?:ID|task|requirement|decision|finding)\b", header, re.I)
        if objects and NARRATIVE_COLUMN.search(header):
            errors.append(diagnostic(root, doc.path, index, "narrative plan-object table: move each object into its canonical titled document or section"))


def check_session(root, snapshot=None):
    errors = []
    files = planning_files(root, errors)
    if Path("spec.md") not in files:
        errors.append("spec.md: missing specification index")
    if errors:
        return errors, len(files), 0
    docs = {path.resolve(): parse_document(path) for name, path in files.items() if name.suffix.lower() == ".md"}
    definitions = {}
    for name in ("spec.md", "plan.md"):
        path = root / name
        if path.is_file():
            heading_count, marker = 0, False
            for line in docs[path].lines:
                heading_count += bool(HEADING.match(line))
                if heading_count > 1:
                    break
                marker |= line.strip() == "Document Format: linked-v1"
            if not marker:
                errors.append(f"{name}: missing 'Document Format: linked-v1' preamble metadata")
    for doc in docs.values():
        for item in doc.definitions:
            if item.identifier in definitions:
                original = definitions[item.identifier]
                errors.append(diagnostic(root, doc.path, item.line, f"duplicate definition for {item.identifier}; first defined in {original.path.relative_to(root)}:{original.line}"))
            else:
                definitions[item.identifier] = item
            if item.identifier[0] in "RT":
                directory = "requirements" if item.identifier.startswith("R") else "tasks"
                relative = doc.path.relative_to(root)
                filename = rf"{re.escape(item.identifier)}-[a-z0-9]+(?:-[a-z0-9]+)*\.md"
                first_heading = next((n for n, line in enumerate(doc.lines, 1) if HEADING.match(line)), None)
                if relative.parts[0] != directory or not re.fullmatch(filename, relative.name) or item.level != 1 or item.line != first_heading:
                    errors.append(diagnostic(root, doc.path, item.line, f"{item.identifier} needs its own {directory}/{item.identifier}-short-title.md file with its canonical H1 first"))
        relative = doc.path.relative_to(root)
        if relative.parts[0] in {"requirements", "tasks"}:
            prefix = "R" if relative.parts[0] == "requirements" else "T"
            if len([item for item in doc.definitions if item.identifier.startswith(prefix)]) != 1:
                errors.append(diagnostic(root, doc.path, 1, f"expected exactly one canonical {prefix} definition in this object file"))

    for name in REFERENCE_FILES:
        path = root / name
        if path.is_file():
            doc = parse_document(path)
            doc.definitions = []
            docs[path] = doc
    referenced_by, linked_files = {}, {}
    anchor_cache = dict(docs)
    for doc in docs.values():
        definition_lines = {item.line: item for item in doc.definitions}
        links_by_line = {}
        for number, start, end, label, destination in doc.links:
            links_by_line.setdefault(number, []).append((start, end))
            label_ids = [match[1] for match in TOKEN.finditer(label) if match[1] in definitions or match[1][0] in "RT" or label.strip() == match[1] or TITLED.fullmatch(label)]
            parsed = urlsplit(destination)
            target, fragment = None, unquote(parsed.fragment)
            if (not parsed.scheme and not parsed.netloc) or (parsed.scheme == "file" and parsed.netloc in {"", "localhost"}):
                local_path = Path(os.path.abspath(doc.path.parent / unquote(parsed.path))) if parsed.path else doc.path
                target = local_path.resolve()
                if local_path.is_relative_to(root):
                    relative = local_path.relative_to(root)
                    evidence = relative.as_posix() in REFERENCE_FILES or bool(relative.parts and relative.parts[0] in EVIDENCE_DIRS)
                    if relative not in files and not evidence:
                        errors.append(diagnostic(root, doc.path, number, f"session-local link is outside the planning/evidence set: {relative}; move normative content into an owned planning document"))
                if not target.is_file():
                    errors.append(diagnostic(root, doc.path, number, f"missing link target: {destination}"))
                elif fragment:
                    if target not in anchor_cache and target.suffix.lower() == ".md":
                        anchor_cache[target] = parse_document(target)
                    if target not in anchor_cache or fragment not in anchor_cache[target].anchors:
                        errors.append(diagnostic(root, doc.path, number, f"missing heading or anchor: {destination}"))
                    else:
                        linked_files.setdefault(doc.path, set()).add((target, fragment))
                else:
                    linked_files.setdefault(doc.path, set()).add((target, ""))
            candidates = [item for item in definitions.values() if item.path == target and (fragment in item.fragments if fragment else item.level == 1)]
            for item in candidates:
                if item.identifier not in label_ids:
                    errors.append(diagnostic(root, doc.path, number, f"reference to {item.identifier} must use its canonical label '{item.title}'"))
            for identifier in label_ids:
                item = definitions.get(identifier)
                if item is None:
                    errors.append(diagnostic(root, doc.path, number, f"missing definition for {identifier}"))
                    continue
                if label != item.title:
                    errors.append(diagnostic(root, doc.path, number, f"stale or bare label for {identifier}; use '{item.title}'"))
                if item not in candidates:
                    errors.append(diagnostic(root, doc.path, number, f"{identifier} reference must link directly to its canonical document or heading"))
                else:
                    referenced_by.setdefault(doc.path, set()).add(identifier)
        for number, source in enumerate(doc.lines, 1):
            line = ANCHOR.sub(lambda match: blank(match[0]), mask_inline_data(source))
            for start, end in reversed(links_by_line.get(number, [])):
                line = line[:start] + blank(line[start:end]) + line[end:]
            if number in definition_lines:
                first = TOKEN.search(line)
                if first:
                    line = line[:first.start()] + blank(first[0]) + line[first.end():]
            for match in TOKEN.finditer(line):
                identifier = match[1]
                if identifier in definitions or identifier[0] in "RT" or re.match(r"\s+-\s+\S", line[match.end():]):
                    errors.append(diagnostic(root, doc.path, number, f"bare reference {identifier}; use a direct Markdown link with the canonical ID and title"))
        check_tables(root, doc, definitions, errors)
    for item in definitions.values():
        if item.identifier[0] in "RT":
            index = root / ("spec.md" if item.identifier.startswith("R") else "plan.md")
            if item.identifier not in referenced_by.get(index, set()):
                errors.append(f"{index.name}: index is missing a direct canonical link to {item.title}")
    index = root / ("plan.md" if Path("plan.md") in files else "spec.md")
    indexed = linked_files.get(index, set())
    required_documents = {name for name in files if name.parts[0] == "design" and name.suffix.lower() == ".md"}
    if index.name == "plan.md":
        required_documents.update(name for name in files if name.as_posix() in {"spec.md", "review.md", "critique.md"})
    for name in sorted(required_documents):
        target = root / name
        if not any(path == target and (not fragment if name.as_posix() == "spec.md" else True) for path, fragment in indexed):
            errors.append(f"{index.name}: index is missing a direct link to {name}")
    if snapshot:
        compare_snapshot(root, files, snapshot, errors)
    return errors, len(files), len(definitions)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("session", type=Path, help="active linked-v1 session directory")
    parser.add_argument("--compare", type=Path, metavar="SNAPSHOT", help="compare the complete planning set to an immutable mirrored snapshot")
    args = parser.parse_args()
    try:
        errors, files, definitions = check_session(args.session.resolve(), args.compare.resolve() if args.compare else None)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"check-documents: {error}\n")
    if errors:
        parser.exit(1, "\n".join(f"check-documents: {error}" for error in errors) + "\n")
    print(f"Validated linked-v1 documents: {files} planning files, {definitions} canonical definitions." + (" Snapshot matches." if args.compare else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
