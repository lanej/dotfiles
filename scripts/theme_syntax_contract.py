"""Audit shared syntax expectations against observed native terminal cells."""

from collections import Counter
from html import escape
from pathlib import Path
import re
import tomllib

from theme_review_contract import effective_ink, span


STATUSES = ("pass", "fail", "unsupported", "unverified")
NORMAL = {"bold": False, "italic": False, "underline": False}


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: expected nonempty text")
    return value


def load_contract(path, *, root=None):
    """Load independent semantic cases and validate their source locations."""
    path = Path(path).resolve()
    root = Path(root).resolve() if root is not None else path.parent.parent
    contract = tomllib.loads(path.read_text())
    if contract.get("version") != 1:
        raise ValueError("syntax contract: expected version 1")
    presets = contract.get("presets")
    if not isinstance(presets, list) or not presets or any(not isinstance(p, str) or not p for p in presets):
        raise ValueError("syntax contract: presets must be a nonempty list")
    for name in ("languages", "consumers"):
        if not isinstance(contract.get(name), dict) or not contract[name]:
            raise ValueError(f"syntax contract: missing {name}")
    sources = {}
    for language, definition in contract["languages"].items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", language):
            raise ValueError(f"invalid language identifier: {language!r}")
        for field in ("file", "filetype", "bat_language"):
            _text(definition.get(field), f"{language}.{field}")
        source_path = (root / definition["file"]).resolve()
        if not source_path.is_relative_to(root):
            raise ValueError(f"{language}: fixture must be inside the repository")
        sources[language] = source_path.read_text()
        anchors = definition.get("anchors", [])
        if not isinstance(anchors, list):
            raise ValueError(f"{language}: anchors must be a list")
        for anchor in anchors:
            _text(anchor, f"{language}.anchor")
            if "\n" in anchor or sources[language].count(anchor) != 1:
                raise ValueError(f"{language}: fixture anchor must occur once: {anchor!r}")
    for consumer, definition in contract["consumers"].items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", consumer):
            raise ValueError(f"invalid consumer identifier: {consumer!r}")
        for field in ("app", "engine"):
            _text(definition.get(field), f"{consumer}.{field}")
        if "reason" in definition:
            _text(definition["reason"], f"{consumer}.reason")
        if "background_role" in definition:
            _text(definition["background_role"], f"{consumer}.background_role")
    cases = contract.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("syntax contract: cases must be a nonempty list")
    identifiers = {}
    covered_languages = set()
    for case in cases:
        for field in ("id", "description", "role"):
            _text(case.get(field), f"case.{field}")
        if case["id"] in identifiers:
            raise ValueError(f"duplicate syntax case: {case['id']}")
        identifiers[case["id"]] = case
        scoped = case.get("consumers")
        if scoped is not None and (not isinstance(scoped, list) or not scoped or
                                   len(scoped) != len(set(scoped)) or
                                   any(name not in contract["consumers"] for name in scoped)):
            raise ValueError(f"{case['id']}: invalid consumer scope")
        examples = case.get("examples")
        if not isinstance(examples, dict) or not examples:
            raise ValueError(f"{case['id']}: examples must be a nonempty mapping")
        for language, example in examples.items():
            if language not in sources:
                raise ValueError(f"{case['id']}: unknown language {language}")
            covered_languages.add(language)
            anchor = _text(example.get("anchor"), f"{case['id']}.{language}.anchor")
            token = _text(example.get("token"), f"{case['id']}.{language}.token")
            if "\n" in anchor or sources[language].count(anchor) != 1 or anchor.count(token) != 1:
                raise ValueError(f"{case['id']}.{language}: anchor and token must each occur once in their context")
    missing_languages = set(contract["languages"]) - covered_languages
    if missing_languages:
        raise ValueError("syntax contract: declared languages have no examples: " + ", ".join(sorted(missing_languages)))
    limitations = contract.get("limitations", [])
    if not isinstance(limitations, list):
        raise ValueError("syntax contract: limitations must be a list")
    recorded = set()
    for limitation in limitations:
        for field in ("consumer", "case", "version", "reason", "native_scope", "fallback_role"):
            _text(limitation.get(field), f"limitation.{field}")
        if limitation["consumer"] not in contract["consumers"] or limitation["case"] not in identifiers:
            raise ValueError("limitation: unknown consumer or case")
        languages = limitation.get("languages")
        if not isinstance(languages, list) or not languages:
            raise ValueError("limitation: languages must be a nonempty list")
        for language in languages:
            if language not in identifiers[limitation["case"]]["examples"]:
                raise ValueError(f"limitation: case has no {language} example")
            key = (limitation["consumer"], limitation["case"], language, limitation["version"])
            if key in recorded:
                raise ValueError(f"duplicate limitation: {key}")
            recorded.add(key)
    return {**contract, "_sources": sources}


class _Unverified(ValueError):
    """A native capture cannot establish the requested observation."""


def _observe(rows, anchor, token, theme, required_anchors=()):
    if not isinstance(rows, list) or not rows or not rows[0] or any(not isinstance(row, list) or len(row) != len(rows[0]) for row in rows):
        raise _Unverified("Native capture is missing a nonempty rectangular cell grid.")
    if any(not isinstance(cell, dict) or not isinstance(cell.get("data"), str) for row in rows for cell in row):
        raise ValueError("native capture: every cell needs a text data field")
    lines = ["".join(cell["data"] for cell in row) for row in rows]
    for required in required_anchors:
        count = sum(line.count(required) for line in lines)
        if count != 1:
            raise _Unverified(f"Incomplete fixture: required anchor {required!r} must occur once in the capture; observed {count}.")
    matches = [(y, m.start()) for y, line in enumerate(lines) for m in re.finditer(re.escape(anchor), line)]
    if len(matches) != 1:
        raise _Unverified(f"Expected one fixture anchor in the capture; observed {len(matches)}.")
    y, offset = matches[0]
    start, end = span(rows[y], token, offset + anchor.index(token))

    def cell_style(cell):
        incomplete = [field for field in ("bold", "italics", "underscore", "reverse") if not isinstance(cell.get(field), bool)]
        if incomplete:
            raise _Unverified("Native style evidence must contain booleans for: " + ", ".join(incomplete) + ".")
        try:
            fg, bg = effective_ink(theme, cell)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"invalid native cell color: {cell!r}") from error
        return {"fg": fg, "bg": bg, "bold": cell["bold"],
                "italic": cell["italics"], "underline": cell["underscore"]}

    cells = [{"column": x + 1, "text": rows[y][x]["data"], **cell_style(rows[y][x])}
             for x in range(start, end) if rows[y][x]["data"]]
    if "".join(cell["text"] for cell in cells) != token:
        raise _Unverified("Observed token cells do not reproduce the fixture token.")
    left, right = span(rows[y], anchor, offset)
    excerpt = []
    for cell in rows[y][left:right]:
        if not cell["data"]:
            continue
        style = cell_style(cell)
        if excerpt and all(excerpt[-1][key] == value for key, value in style.items()):
            excerpt[-1]["text"] += cell["data"]
        else:
            excerpt.append({"text": cell["data"], **style})
    return {"row": y + 1, "cells": cells, "foregrounds": sorted({cell["fg"] for cell in cells}), "excerpt": excerpt}


def _matches(observed, expected):
    return bool(observed["cells"]) and all(
        all(cell[field] == expected[field] for field in ("fg", "bg", *NORMAL))
        for cell in observed["cells"]
    )


def _status(counts):
    return next((status for status in ("fail", "unverified", "unsupported") if counts[status]), "pass")


def audit(contract, theme, captures):
    """Return every declared consumer/case/language result, including gaps."""
    preset = theme["theme"]
    if preset not in contract["presets"]:
        raise ValueError(f"syntax contract does not apply to preset {preset!r}")
    roles = theme["roles"]
    def color(role):
        value = roles.get(role)
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"syntax contract: unknown or invalid color role {role!r}")
        return value.upper()

    def expected(role, background_role="surface"):
        return {"role": role, "fg": color(role), "bg": color(background_role), **NORMAL}

    for limitation in contract.get("limitations", []):
        expected(limitation["fallback_role"])
    results = []
    for consumer, definition in contract["consumers"].items():
        background_role = definition.get("background_role", "surface")
        for case in contract["cases"]:
            if case.get("consumers") and consumer not in case["consumers"]:
                continue
            desired = expected(case["role"], background_role)
            for language, example in case["examples"].items():
                result = {"consumer": consumer, "language": language, "case": case["id"],
                          "description": case["description"], "anchor": example["anchor"], "token": example["token"],
                          "expected": desired, "observed": None, "status": "unverified", "version": None,
                          "reason": definition.get("reason", "No native capture was supplied.")}
                results.append(result)
                capture = captures.get(consumer, {}).get(language)
                if capture is None:
                    continue
                result["version"] = capture.get("version")
                if result["version"] is not None and not isinstance(result["version"], str):
                    raise ValueError("native capture: version must be a string")
                result["evidence"] = capture.get("evidence", {})
                if capture.get("error"):
                    result["reason"] = f"Native capture failed: {capture['error']}"
                    continue
                if not isinstance(result["version"], str) or not result["version"].strip():
                    result["reason"] = "Native renderer version was not recorded."
                    continue
                try:
                    observed = _observe(capture.get("rows"), example["anchor"], example["token"], theme,
                                        contract["languages"][language].get("anchors", []))
                except _Unverified as error:
                    result["reason"] = str(error)
                    continue
                result["observed"] = observed
                if _matches(observed, desired):
                    result.update(status="pass", reason="Observed foreground, expected background, and normal typography match the expected presentation.")
                    continue
                applicable = [item for item in contract.get("limitations", [])
                              if item["consumer"] == consumer and item["case"] == case["id"] and language in item["languages"]]
                limitation = next((item for item in applicable if item["version"] == result["version"]), None)
                result.update(status="fail", reason="Observed foreground, background, or typography differs from the expected presentation.")
                if limitation is not None:
                    result["limitation"] = limitation
                    result["fallback_expected"] = expected(limitation["fallback_role"], background_role)
                    if _matches(observed, result["fallback_expected"]):
                        result.update(status="unsupported", reason=limitation["reason"])
                    else:
                        result["reason"] = "Neither the desired presentation nor the documented native fallback matches."
                elif applicable:
                    versions = ", ".join(sorted({item["version"] for item in applicable}))
                    result["reason"] += f" Recorded limitation applies to {versions}, not observed version {result['version']}."
    counts = {status: sum(item["status"] == status for item in results) for status in STATUSES}
    coverage = []
    for consumer in contract["consumers"]:
        for language in contract["languages"]:
            matching = [item for item in results if item["consumer"] == consumer and item["language"] == language]
            if not matching:
                continue
            totals = Counter(item["status"] for item in matching)
            coverage.append({"consumer": consumer, "language": language, "total": len(matching),
                             **{status: totals[status] for status in STATUSES}})
    return {"schema": 1, "preset": preset, "status": _status(counts), "total": len(results), "counts": counts,
            "coverage": coverage, "results": results,
            "scope": "Presentation conformance: equal colors do not establish unique semantic role identity; intentionally aliased roles remain indistinguishable in cell output."}


def requirement_failures(report, *, captures=(), groups=(), no_fail=()):
    """Check explicitly required evidence and passing groups without hiding other findings."""
    failures = []
    for consumer in captures:
        selected = [item for item in report["results"] if item["consumer"] == consumer]
        if not selected or any(item["status"] == "unverified" for item in selected):
            failures.append(f"{consumer}: required native evidence is missing or incomplete")
    for consumer in no_fail:
        selected = [item for item in report["results"] if item["consumer"] == consumer]
        if not selected or any(item["status"] not in ("pass", "unsupported") for item in selected):
            failures.append(f"{consumer}: required native evidence is incomplete or has semantic failures")
    for group in groups:
        consumer, separator, language = group.partition(":")
        if not separator or not consumer or not language:
            raise ValueError(f"invalid required group {group!r}; use consumer:language")
        selected = [item for item in report["results"]
                    if item["consumer"] == consumer and item["language"] == language]
        if not selected or any(item["status"] != "pass" for item in selected):
            failures.append(f"{group}: required semantic group is missing or does not pass")
    return failures


def _plain_observed(item):
    observed = item["observed"]
    if observed is None:
        return "No verified observation"
    flags = sorted({name for cell in observed["cells"] for name in NORMAL if cell[name]})
    backgrounds = sorted({cell["bg"] for cell in observed["cells"]})
    return ", ".join(observed["foregrounds"]) + "; bg " + ", ".join(backgrounds) + ("; " + ", ".join(flags) if flags else "; normal")


def render_markdown(report):
    """Render the same results used by JSON and the visual report."""
    def safe(value):
        return str(value).replace("|", "\\|").replace("\n", " ")
    lines = [f"# Syntax presentation conformance — {report['preset']}", "",
             f"**Status: {report['status']}.** " + "; ".join(f"{count} {status}" for status, count in report["counts"].items()) + ".", "",
             report["scope"], "", "## Coverage", "",
             "| Consumer | Format | Pass | Fail | Unsupported | Unverified |", "| --- | --- | ---: | ---: | ---: | ---: |"]
    for row in report["coverage"]:
        lines.append("| " + " | ".join(safe(row[field]) for field in ("consumer", "language", *STATUSES)) + " |")
    lines += ["", "## Case results", "", "| Consumer / version | Format | Case | Status | Expected token | Observed | Detail |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for item in report["results"]:
        expected = f"{item['token']} → {item['expected']['role']} ({item['expected']['fg']}; bg {item['expected']['bg']}; normal)"
        values = [f"{item['consumer']} / {item['version'] or 'unrecorded'}", item["language"], item["case"],
                  item["status"], expected, _plain_observed(item), item["reason"]]
        lines.append("| " + " | ".join(safe(value) for value in values) + " |")
    return "\n".join(lines) + "\n"


def render_html(report):
    """Show exact observed excerpts and expected tokens without recoloring evidence."""
    def ink(text, style):
        css = f"color:{style['fg']};font-weight:{'700' if style['bold'] else '400'};font-style:{'italic' if style['italic'] else 'normal'};text-decoration:{'underline' if style['underline'] else 'none'}"
        if "bg" in style:
            css += f";background-color:{style['bg']}"
        return f'<span style="{escape(css, quote=True)}">{escape(text)}</span>'

    rows = []
    for row in report["coverage"]:
        cells = "".join(f"<td>{escape(str(row[field]))}</td>" for field in ("consumer", "language", *STATUSES))
        rows.append(f"<tr>{cells}</tr>")
    cases = []
    for item in report["results"]:
        observed = item["observed"]
        excerpt = "".join(ink(part["text"], part) for part in observed["excerpt"]) if observed else escape(item["anchor"])
        label = "Observed native excerpt" if observed else "Fixture excerpt — native observation unavailable"
        evidence = []
        for kind, target in item.get("evidence", {}).items():
            # Capture artifacts are local siblings; external links do not belong in evidence.
            if isinstance(target, str) and not Path(target).is_absolute() and ".." not in Path(target).parts and not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                evidence.append(f'<a href="{escape(target, quote=True)}">{escape(kind)}</a>')
        cases.append(f'<article data-status="{item["status"]}" data-consumer="{escape(item["consumer"], quote=True)}"><header><strong>{escape(item["consumer"])} · {escape(item["language"])} · {escape(item["case"])}</strong> <span class="status {item["status"]}">{item["status"]}</span></header>'
                     f'<p>{escape(item["description"])} · Version {escape(item["version"] or "unrecorded")}</p>'
                     f'<div class="examples"><section><h3>Expected token · {escape(item["expected"]["role"])}</h3><pre>{ink(item["token"], item["expected"])}</pre></section>'
                     f'<section><h3>{label}</h3><pre>{excerpt}</pre></section></div>'
                     f'<p>{escape(item["reason"])}</p><p class="detail">{escape(_plain_observed(item))}</p>'
                     f'<nav>{" · ".join(evidence)}</nav></article>')
    counts = " · ".join(f"{value} {key}" for key, value in report["counts"].items())
    statuses = '<option value="">All statuses</option>' + ''.join(
        f'<option value="{status}"{" selected" if status == "fail" else ""}>{status.title()} ({report["counts"][status]})</option>'
        for status in STATUSES)
    consumers = '<option value="">All consumers</option>' + ''.join(
        f'<option>{escape(consumer)}</option>' for consumer in dict.fromkeys(item["consumer"] for item in report["results"]))
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Syntax presentation conformance</title><style>'
            ':root{color-scheme:dark;font-family:system-ui,sans-serif;background:#0D1513;color:#D7DFD9}body{max-width:1200px;margin:auto;padding:32px}h1,h2{color:#ACC8B7}h3{font-size:13px;color:#A3B1A7;font-weight:400}p{line-height:1.5}table{border-collapse:collapse;width:100%;margin-bottom:32px}th,td{text-align:left;padding:10px;border-bottom:1px solid #35493E}article{background:#17231E;padding:20px;margin:16px 0;border:1px solid #35493E;border-radius:6px}header{display:flex;justify-content:space-between;gap:16px}.examples{display:grid;grid-template-columns:1fr 2fr;gap:20px}pre{background:#0D1513;padding:14px;overflow:auto;font:15px/1.6 ui-monospace,monospace}.status,.detail{font-size:13px}.pass{color:#A6CD82}.fail{color:#F18C96}.unsupported{color:#E8C88B}.unverified{color:#A3B1A7}a{color:#95B5D3}@media(max-width:700px){body{padding:16px}.examples{grid-template-columns:1fr}table{font-size:12px}th,td{padding:6px}}</style>'
            f'<body><h1>Syntax presentation conformance</h1><p><strong>{escape(report["preset"])} · {escape(report["status"])}</strong></p><p>{escape(counts)}</p>'
            f'<p>{escape(report["scope"])}</p><h2>Coverage</h2><table><thead><tr><th>Consumer</th><th>Format</th><th>Pass</th><th>Fail</th><th>Unsupported</th><th>Unverified</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            '<style>.filters{display:flex;gap:20px;align-items:center;flex-wrap:wrap;margin-bottom:20px}select{background:#17231E;color:#D7DFD9;border:1px solid #6B8575;border-radius:4px;padding:8px;font:inherit}article[hidden]{display:none}</style>'
            f'<h2 id="cases">Case results</h2><div class="filters"><label>Status <select id="status">{statuses}</select></label><label>Consumer <select id="consumer">{consumers}</select></label><span id="shown"></span></div>{"".join(cases)}'
            '<script>const statusFilter=document.getElementById("status"),consumerFilter=document.getElementById("consumer"),items=[...document.querySelectorAll("article")];'
            'function filter(){let shown=0;for(const item of items){item.hidden=!!((statusFilter.value&&item.dataset.status!==statusFilter.value)||(consumerFilter.value&&item.dataset.consumer!==consumerFilter.value));if(!item.hidden)shown++;}document.getElementById("shown").textContent=shown+" of "+items.length+" cases";}'
            'statusFilter.addEventListener("change",filter);consumerFilter.addEventListener("change",filter);filter();</script></body></html>')
