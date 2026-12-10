#!/usr/bin/env python3
"""Audit live LSP classifications without conflating semantic modifiers or neutral fallbacks."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("mapped", "contextual", "structural", "neutral", "fallback", "ambiguous",
            "unmapped", "unsupported", "unverified", "unexercised")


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
    fallback = (fallbacks or {}).get(kind + "." + (language or "*")) or (fallbacks or {}).get(kind)
    if fallback and (source is None or actual != visual):
        status = "fallback"
    elif expected is None or source is None:
        status = "unmapped"
    elif actual == visual:
        status = "mapped"
    else:
        status = "ambiguous"
    return dict(kind=kind, expected=expected, presentation=visual, source=source, actual=actual,
                status=status, detail=fallback if status == "fallback" else
                found if status != "mapped" else "")


def contextual_role(catalog, token, language):
    for modifier in token.get("modifiers", []):
        for key in (token["type"] + "." + modifier + "." + language,
                    token["type"] + "." + modifier):
            if key in catalog.get("modifier_roles", {}):
                return catalog["modifier_roles"][key]
    return None


def native_foreground(token):
    """Use each token's own highest-priority foreground, not a global per-kind max."""
    groups = [x for x in token.get("highlight_groups", []) if x.get("foreground")]
    if not groups:
        return None
    return max(enumerate(groups), key=lambda entry: (entry[1].get("priority", 0), entry[0]))[1]["foreground"].upper()


def audit(catalog, adapter, captures):
    rows, failures = [], []
    languages = catalog.get("examples", {})
    colors = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    if not captures:
        rows = [dict(classify(adapter, catalog["types"], kind,
                              fallbacks=catalog.get("fallbacks"),
                              presentation=catalog.get("presentation")),
                     provider="standard", language="*", occurrences=0)
                for kind in catalog["types"]]
    for capture in captures:
        provider, language = capture["provider"], capture["language"]
        tokens = capture.get("tokens", [])
        seen = Counter(token["type"] for token in tokens)
        legend = capture["legend"]
        for kind in legend["tokenTypes"]:
            row = classify(adapter, catalog["types"], kind, language,
                           catalog.get("fallbacks"), catalog.get("presentation"))
            selected = [token for token in tokens if token["type"] == kind]
            row.update(provider=provider, language=language, occurrences=seen[kind])
            if not selected:
                row["status"] = "unexercised"
                row["detail"] = "Advertised, absent from captured fixture; not verified"
            elif row["status"] == "mapped":
                base = row["presentation"]
                mismatches, contextual = [], 0
                for token in selected:
                    override = contextual_role(catalog, token, language)
                    target = override or base
                    wanted = colors.get(target)
                    native = native_foreground(token)
                    if override:
                        contextual += 1
                    if native is None:
                        mismatches.append(token["text"] + ": no applied native foreground")
                    elif wanted and native != wanted.upper():
                        mismatches.append(token["text"] + ": " + native + " vs " + wanted + " (" + target + ")")
                if mismatches:
                    row["status"] = "ambiguous"
                    row["detail"] = "; ".join(sorted(set(mismatches)))
                elif contextual:
                    row["status"] = "contextual"
                    row["detail"] = str(contextual) + " modifier-specific native overrides verified"
                else:
                    row["foreground"] = colors.get(base)
            rows.append(row)
        for modifier in legend.get("tokenModifiers", []):
            source = "@lsp.mod." + modifier
            mapped = source in adapter or any(
                k.startswith("@lsp.typemod.") and k.endswith("." + modifier + "." + language)
                for k in adapter
            )
            instances = [t for t in tokens if modifier in t.get("modifiers", [])]
            neutral = modifier in catalog.get("neutral_modifiers", []) or \
                modifier + "." + language in catalog.get("neutral_modifiers", [])
            contextual = any(contextual_role(catalog, t, language) for t in instances)
            structural = (modifier + "." + language in catalog.get("structural_modifiers", [])
                          and bool(instances)
                          and all(any(capture.startswith("keyword.")
                                      for capture in t.get("treesitter_captures", []))
                                  for t in instances))
            if not instances:
                status = "unexercised"
            elif contextual:
                status = "contextual"
            elif structural:
                status = "structural"
            elif neutral:
                status = "neutral"
            elif mapped:
                status = "mapped"
            else:
                status = "unmapped"
            rows.append(dict(kind="modifier:" + modifier, expected=None,
                             source=source if mapped else None,
                             actual=None, detail=("no exercised tokens" if not instances else
                                                  "deliberately color-neutral" if neutral else
                                                  "modifier-specific presentation" if contextual else
                                                  "handled by Tree-sitter structural capture" if structural else ""),
                             status=status, provider=provider, language=language,
                             occurrences=len(instances)))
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
           "Unexercised classifications are not gaps proven on screen. Neutral means deliberately",
           "uncolored; contextual means a modifier-specific override was observed on actual LSP extmarks.",
           "Only exercised, unresolved classifications count as missing mappings.", "",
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
    unmapped = any(row["status"] == "unmapped" and row.get("occurrences", 0) > 0 for row in rows)
    return int(bool((a.strict and unmapped) or ((a.strict or a.require_fixtures) and failures)))


if __name__ == "__main__":
    sys.exit(main())
