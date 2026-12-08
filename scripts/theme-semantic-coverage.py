#!/usr/bin/env python3
"""Audit Sage semantic mappings against actual language-server legends and tokens."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("mapped", "fallback", "ambiguous", "unmapped", "unsupported", "unverified", "unexercised")


def read(path):
    with open(path, "rb") as stream:
        return tomllib.load(stream)


def resolve(adapter, group, language=None):
    specific = group + "." + language if language else group
    current = specific if specific in adapter else group
    origin = current if current in adapter else None
    seen = set()
    while current in adapter:
        if current in seen:
            raise ValueError("highlight link cycle: " + current)
        seen.add(current)
        node = adapter[current]
        if "fg" in node:
            return origin, node["fg"]
        if "link" not in node:
            return origin, None
        current = node["link"]
    return origin, current


def classify(adapter, roles, kind, language=None, fallbacks=None, presentation=None):
    expected = roles.get(kind)
    visual = (presentation or {}).get(expected, expected)
    source, found = resolve(adapter, "@lsp.type." + kind, language)
    actual = found[1:] if isinstance(found, str) and found.startswith("@") else None
    if expected is None or source is None:
        status = "unmapped"
    elif actual == visual:
        status = "mapped"
    elif (fallbacks or {}).get(kind + "." + (language or "*")) or (fallbacks or {}).get(kind):
        status = "fallback"
    else:
        status = "ambiguous"
    return dict(kind=kind, expected=expected, presentation=visual, source=source, actual=actual,
                status=status, detail=found if status != "mapped" else "")


def audit(catalog, adapter, captures):
    rows, failures = [], []
    languages = catalog.get("examples", {})
    colors = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    if not captures:
        rows = [dict(classify(adapter, catalog["types"], kind, fallbacks=catalog.get("fallbacks"), presentation=catalog.get("presentation")), provider="standard",
                     language="*", occurrences=0) for kind in catalog["types"]]
    else:
        rows = []
    for capture in captures:
        provider, language = capture["provider"], capture["language"]
        tokens = capture.get("tokens", [])
        seen = Counter(token["type"] for token in tokens)
        legend = capture["legend"]
        for kind in legend["tokenTypes"]:
            row = classify(adapter, catalog["types"], kind, language, catalog.get("fallbacks"), catalog.get("presentation"))
            row.update(provider=provider, language=language, occurrences=seen[kind])
            if row["status"] == "mapped" and not seen[kind]:
                row["status"] = "unexercised"
            # Inspect the extmark actually applied by Neovim, including its
            # priority. A declaration in the adapter alone does not prove paint.
            native_colors = [
                (group.get("priority", 0), group["foreground"])
                for token in tokens if token["type"] == kind
                for group in token.get("highlight_groups", [])
                if group.get("foreground")
            ]
            if row["status"] == "mapped" and seen[kind] and not native_colors:
                row["status"] = "unverified"
                row["detail"] = "No resolved foreground on Neovim semantic extmarks"
            if native_colors:
                row["foreground"] = max(native_colors)[1]
                wanted = colors.get(row["presentation"])
                if row["status"] == "mapped" and wanted and row["foreground"].upper() != wanted.upper():
                    row["status"] = "ambiguous"
                    row["detail"] = f"native extmark {row['foreground']} differs from {wanted}"
            rows.append(row)
        for modifier in legend.get("tokenModifiers", []):
            source = "@lsp.mod." + modifier
            mapped = source in adapter or any(
                k.startswith("@lsp.typemod.") and k.endswith("." + modifier) for k in adapter
            )
            intentional = modifier in catalog.get("neutral_modifiers", [])
            rows.append(dict(kind="modifier:" + modifier, expected=None, source=source if mapped else None,
                             actual=None, detail="approved neutral modifier" if intentional and not mapped else "",
                             status="mapped" if mapped else ("fallback" if intentional else "unmapped"), provider=provider,
                             language=language, occurrences=sum(modifier in t.get("modifiers", [])
                                                               for t in tokens)))
        for example in languages.get(language, []):
            matching = [token for token in tokens if token.get("text") == example["text"]]
            found = [token["type"] for token in matching]
            native = sorted({kind for token in matching for kind in token.get("native_types", [])})
            if not found or not any(kind in example["types"] for kind in found):
                failures.append(f"{provider}/{language}: {example['text']}: expected "
                                f"{example['types']}; observed server tokens {found or 'none'}")
            elif not any(kind in example["types"] for kind in native):
                failures.append(f"{provider}/{language}: {example['text']}: correct server token "
                                f"but Neovim highlighter emitted {native or 'none'}")
    observed_providers = {capture["provider"] for capture in captures}
    for provider, mode in catalog.get("providers", {}).items():
        if provider in observed_providers:
            continue
        rows.append(dict(kind="server-capability", expected="semantic-token legend",
                         source=None, actual=None, detail="explicitly disabled" if mode == "disabled" else "no live capture",
                         status="unsupported" if mode == "disabled" else "unverified",
                         provider=provider, language="*", occurrences=0))
    return rows, failures


def markdown(rows, failures):
    counts = Counter(row["status"] for row in rows)
    out = ["# Semantic token coverage", "",
           "Static mappings and observed server classifications are separate evidence.",
           "Exact mappings do not prove final on-screen color or priority.", "",
           "| Status | Count |", "| --- | ---: |"]
    out.extend(f"| {s} | {counts[s]} |" for s in STATUSES)
    out += ["", "| Provider | Language | Classification | Role | Coverage | Resolution |",
            "| --- | --- | --- | --- | --- | --- |"]
    for r in sorted(rows, key=lambda x: (x["provider"], x["language"], x["kind"])):
        out.append(f"| {r['provider']} | {r['language']} | {r['kind']} | "
                   f"{r['expected'] or 'unspecified'} | {r['status']} | "
                   f"{r['source'] or r['detail'] or 'none'} |")
    out += ["", "## Observed fixture assertions"]
    out.extend("- " + failure for failure in failures)
    if not failures:
        out.append("All supplied fixture assertions passed (or no live captures supplied).")
    return "\n".join(out) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, default=ROOT / "design-system/semantic-coverage.toml")
    p.add_argument("--adapter", type=Path, default=ROOT / "design-system/adapters/neovim.toml")
    p.add_argument("--capture", type=Path, action="append", default=[])
    p.add_argument("--output", type=Path)
    p.add_argument("--json-output", type=Path, help="Machine-readable coverage rows and fixture failures")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--require-fixtures", action="store_true",
                   help="Gate on decoded fixture assertions without treating known gaps as regressions")
    a = p.parse_args(argv)
    catalog = read(a.catalog)
    if catalog.get("version") != 1 or not catalog.get("types"):
        raise ValueError("invalid semantic taxonomy")
    rows, failures = audit(catalog, read(a.adapter),
                           [json.loads(path.read_text()) for path in a.capture])
    result = markdown(rows, failures)
    if a.json_output:
        a.json_output.parent.mkdir(parents=True, exist_ok=True)
        a.json_output.write_text(json.dumps({"rows": rows, "failures": failures}, indent=2) + "\n")
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(result)
    else:
        print(result, end="")
    unmapped = any(row["status"] == "unmapped" for row in rows)
    return int(bool((a.strict and unmapped) or ((a.strict or a.require_fixtures) and failures)))


if __name__ == "__main__":
    sys.exit(main())
