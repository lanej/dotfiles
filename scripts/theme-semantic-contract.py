#!/usr/bin/env python3
"""Join Tree-sitter/LSP source bytes to actual terminal cells; audit intended roles.

Native coordinates come from Neovim's screenpos(), not text searches or OCR.
The independent expectations are in design-system/native-source-contract.toml.
A mismatch is an observed design failure, not an automatically repaired baseline.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys
import tomllib

from theme_color_swatch import markdown_color

ROOT = Path(__file__).resolve().parents[1]


def color(value):
    if not isinstance(value, str):
        return None
    value = value.strip().lstrip("#").upper()
    return "#" + value if re.fullmatch(r"[0-9A-F]{6}", value) else None


def oklch_hue(hex_color):
    """Hue angle in degrees; only compare chromatic colors."""
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
    l = (.4122214708*r + .5363325363*g + .0514459929*b) ** (1/3)
    m = (.2119034982*r + .6806995451*g + .1073969566*b) ** (1/3)
    s = (.0883024619*r + .2817188376*g + .6299787005*b) ** (1/3)
    a = 1.9779984951*l - 2.428592205*m + .4505937099*s
    bb = .0259040371*l + .7827717662*m - .8086757660*s
    return math.degrees(math.atan2(bb, a)) % 360


def hue_distance(a, b):
    delta = abs(oklch_hue(a) - oklch_hue(b))
    return min(delta, 360 - delta)


def build_contract(capture, grid, roles, policy):
    """Pure function: exhaustive source/grid join plus independently authored checks."""
    failures, checks, joined = [], [], []
    lines = capture.get("source_lines", [])
    cells = capture.get("source_cells", [])
    if not lines or not cells or not capture.get("syntax_tree"):
        failures.append("source/tree export is missing; cannot infer coverage from a screenshot")
    if capture.get("provider") != policy.get("provider"):
        failures.append(f"provider mismatch: {capture.get('provider')} != {policy.get('provider')}")
    if capture.get("language") != policy.get("language"):
        failures.append(f"language mismatch: {capture.get('language')} != {policy.get('language')}")
    # Refinements are independently classified tokens, not color guesses.
    # Tree-sitter only reports string_content for Rust format placeholders;
    # native extmarks provide the exact sub-node source ranges and roles.
    refinements = capture.get("refined_tokens", [])
    by_refinement = {}
    for token in refinements:
        start_row, start_col = token["row"], token["column"]
        end_row, end_col = token["end_row"], token["end_column"]
        if token.get("role") not in roles or token.get("source") != "rust-format-macro":
            failures.append(f"invalid format-string refinement role/source: {token}")
            continue
        parts = []
        for row in range(start_row, end_row + 1):
            if row >= len(lines):
                failures.append(f"refinement outside source buffer: {token}")
                break
            left = start_col if row == start_row else 0
            right = end_col if row == end_row else len(lines[row])
            parts.append(lines[row][left:right])
            for col in range(left, right):
                by_refinement.setdefault((row, col), []).append(token)
        if "\\n".join(parts) != token.get("text"):
            failures.append(f"refinement source mismatch: {token}")

    locations = {}
    for cell in cells:
        row, column = cell["row"], cell["column"]
        byte = cell["byte"]
        loc = (row, column)
        if loc in locations:
            failures.append(f"{loc}: duplicate source byte in capture")
        if row >= len(lines) or column >= len(lines[row]) or lines[row][column] != byte:
            failures.append(f"{loc}: source byte does not match the parsed buffer")
        if not cell.get("node_path"):
            failures.append(f"{loc}: no Tree-sitter node covers {byte!r}")
        screen = cell.get("screen")
        effective = None
        geometry = "offscreen"
        if screen is not None:
            sr, sc = screen["row"], screen["column"]
            if sr < 0 or sc < 0 or sr >= len(grid) or sc >= len(grid[sr]):
                geometry = "invalid"
                failures.append(f"{loc}: screenpos({sr},{sc}) outside captured terminal grid")
            else:
                effective = grid[sr][sc]
                geometry = "visible"
                if effective["data"] != byte:
                    geometry = "mismatch"
                    failures.append(
                        f"{loc}: source/grid alignment mismatch: {byte!r} vs "
                        f"{effective['data']!r} at screen ({sr},{sc})"
                    )
        actual = color(effective.get("fg")) if effective else None
        joined_cell = {
            "row": row, "column": column, "byte": byte,
            "node_path": cell.get("node_path", []),
            "treesitter": cell.get("treesitter", []),
            "semantic_tokens": cell.get("semantic_tokens", []),
            "semantic_highlights": cell.get("semantic_highlights", []),
            "legacy": cell.get("legacy", []),
            "extmarks": cell.get("extmarks", []),
            "screen": screen, "geometry": geometry,
            "foreground": actual,
            "background": color(effective.get("bg")) if effective else None,
            "neutral_ink": actual == color(roles.get("syntax.variable")),
        }
        joined.append(joined_cell)
        locations[loc] = joined_cell

    for check in policy.get("checks", []):
        label, anchor, token, role = (check[key] for key in ("id", "anchor", "token", "role"))
        hits = [(i, line.index(anchor)) for i, line in enumerate(lines) if anchor in line]
        record = {"id": label, "role": role, "token": token, "status": "fail"}
        if len(hits) != 1 or anchor.count(token) != 1:
            message = f"{label}: expected one unique line and token for anchor {anchor!r}"
        else:
            row, origin = hits[0]
            start = origin + anchor.index(token)
            found = [locations.get((row, start + offset)) for offset in range(len(token))]
            record["line"] = row
            record["start_byte"] = start
            record["observed"] = sorted({x["foreground"] for x in found if x and x["foreground"]})
            record["leaf_kinds"] = sorted({x["node_path"][-1] for x in found if x and x["node_path"]})
            record["lsp_types"] = sorted({item["type"] for x in found if x
                                          for item in x["semantic_tokens"]})
            record["refinements"] = sorted({
                ref["kind"] for offset in range(len(token))
                for ref in by_refinement.get((row, start + offset), [])
            })
            if any(x is None or x["geometry"] != "visible" for x in found):
                message = f"{label}: token is missing or not reliably visible in native capture"
            elif role not in roles:
                message = f"{label}: expected semantic role {role} is not defined"
            else:
                desired = color(roles[role])
                record["expected"] = desired
                if record["observed"] != [desired]:
                    message = (f"{label}: expected {role} {desired}, "
                               f"observed {record['observed']} at {row + 1}:{start + 1}")
                elif check.get("refinement_kind") and any(
                    not any(item["kind"] == check["refinement_kind"]
                            and item["role"] == role
                            for item in by_refinement.get((row, start + offset), []))
                    for offset in range(len(token))
                ):
                    message = (f"{label}: color matched but independent "
                               f"{check['refinement_kind']} refinement missing")
                elif check.get("forbid_refinement") and any(
                    by_refinement.get((row, start + offset))
                    for offset in range(len(token))
                ):
                    message = f"{label}: literal source incorrectly classified as interpolation"
                else:
                    record["status"] = "pass"
                    message = None
        if message:
            record["failure"] = message
            failures.append(message)
        checks.append(record)

    for relation in policy.get("separations", []):
        label, left, right = (relation[key] for key in ("id", "left", "right"))
        threshold = relation["minimum_hue_degrees"]
        record = {"id": label, "left": left, "right": right, "minimum_hue_degrees": threshold}
        if left not in roles or right not in roles:
            message = f"{label}: missing one or both palette roles: {left}, {right}"
        else:
            distance = hue_distance(roles[left], roles[right])
            record["observed_hue_degrees"] = round(distance, 1)
            message = (f"{label}: {left} and {right} separated by {distance:.1f} degrees, "
                       f"minimum {threshold} degrees") if distance < threshold else None
        # A known experimental color deficit is XFAIL: still red in the report,
        # but not a CI infrastructure failure. XPASS fails the run so that a
        # resolved design debt cannot silently remain in the exclusion list.
        expected_failure = relation.get("expected_failure", False)
        if expected_failure:
            record["status"] = "xfail" if message else "xpass"
            if message:
                record["known_gap"] = message
            else:
                failure = f"{label}: unexpected pass; remove expected_failure from the contract"
                record["failure"] = failure
                failures.append(failure)
        else:
            record["status"] = "fail" if message else "pass"
            if message:
                record["failure"] = message
                failures.append(message)
        checks.append(record)

    # Compress adjacent source bytes only when their complete semantic/rendered
    # provenance is identical. This never merges across source-line boundaries.
    spans = []
    for cell in joined:
        signature = {key: cell[key] for key in (
            "node_path", "treesitter", "semantic_tokens", "semantic_highlights",
            "legacy", "extmarks", "geometry", "foreground", "background")}
        if (spans and cell["row"] == spans[-1]["row"]
                and cell["column"] == spans[-1]["end_byte"]
                and signature == spans[-1]["provenance"]):
            spans[-1]["text"] += cell["byte"]
            spans[-1]["end_byte"] += 1
        else:
            spans.append({"row": cell["row"], "start_byte": cell["column"],
                          "end_byte": cell["column"] + 1, "text": cell["byte"],
                          "screen_start": cell["screen"], "provenance": signature})

    neutral = [cell for cell in joined if cell["neutral_ink"]]
    uncaptured = [cell for cell in joined if not cell["treesitter"] and not cell["semantic_tokens"]]
    coverage = {
        "non_whitespace_source_bytes": len(joined),
        "visible_bytes": sum(c["geometry"] == "visible" for c in joined),
        "tree_covered_bytes": sum(bool(c["node_path"]) for c in joined),
        "treesitter_highlighted_bytes": sum(bool(c["treesitter"]) for c in joined),
        "lsp_covered_bytes": sum(bool(c["semantic_tokens"]) for c in joined),
        "neutral_ink_bytes": len(neutral),
        "unclassified_bytes": len(uncaptured),
        "source_spans": len(spans),
        "foregrounds": dict(sorted(Counter(c["foreground"] or "unresolved" for c in joined).items())),
    }
    return {
        "schema_version": 1, "provider": capture.get("provider"), "language": capture.get("language"),
        "provider_version": capture.get("version"), "source_sha256": capture.get("source_sha256"),
        "tree": capture.get("syntax_tree", []), "refined_tokens": refinements, "coverage": coverage,
        "checks": checks, "spans": spans, "failures": failures,
    }


def markdown(contract, preview_base=None):
    counts = contract["coverage"]
    out = [
        "# Native source-to-render semantic contract", "",
        "Each source span joins Tree-sitter ancestry and captures, LSP semantics, "
        "Neovim highlight provenance, and effective terminal colors.", "",
        "| Metric | Count |", "| --- | ---: |",
    ]
    for key, value in counts.items():
        if isinstance(value, int):
            out.append(f"| {key.replace('_', ' ')} | {value} |")
    out += ["", "## Independently declared expectations", "",
            "| Check | Role / relation | Observed | Result |",
            "| --- | --- | --- | --- |"]
    for check in contract["checks"]:
        role = check.get("role") or f"{check.get('left')} vs {check.get('right')}"
        observed = (", ".join(markdown_color(item, preview_base) for item in check.get("observed", []))
                    if "role" in check else str(check.get("observed_hue_degrees", "unknown")))
        out.append(f"| {check['id']} | {role} | {observed or 'none'} | {check['status']} |")
    out += ["", "## Visible neutral / unclassified source spans", "",
            "Neutral text is recorded, not automatically considered wrong.",
            "Punctuation and deliberately neutral identifiers require no invented color.", "",
            "| Line | Source span | Foreground | Tree-sitter leaf | LSP |",
            "| ---: | --- | --- | --- | --- |"]
    for span in contract["spans"]:
        data = span["provenance"]
        if (data["foreground"] == "#D7DFD9" or
                not data["treesitter"] and not data["semantic_tokens"]):
            out.append(
                f"| {span['row'] + 1} | `{span['text'].replace(chr(96), chr(39))}` "
                f"| {markdown_color(data['foreground'], preview_base) if data['foreground'] else 'unresolved'} "
                f"| {data['node_path'][-1] if data['node_path'] else 'none'} "
                f"| {','.join(t['type'] for t in data['semantic_tokens']) or 'none'} |")
            if sum(line.startswith("| ") for line in out) > 45:
                out.append("| ... | Remaining spans in JSON artifact | | | |")
                break
    out += ["", "## Known unresolved design experiments (XFAIL)", ""]
    known = [check["known_gap"] for check in contract["checks"] if check["status"] == "xfail"]
    out.extend("- " + item for item in known)
    if not known:
        out.append("No known design gaps.")
    out += ["", "## Unexpected regressions (CI failures)", ""]
    out.extend("- " + item for item in contract["failures"])
    if not contract["failures"]:
        out.append("No unexpected regressions.")
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--colors", type=Path, default=ROOT / "design-system/generated/colors.json")
    parser.add_argument("--policy", type=Path, default=ROOT / "design-system/native-source-contract.toml")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--preview-base", help="Verified PR-preview image base URL for Actions summary swatches")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    policy = tomllib.loads(args.policy.read_text())
    if policy.get("version") != 1:
        raise ValueError("invalid native source contract")
    capture = json.loads(args.capture.read_text())
    grid = json.loads(args.grid.read_text())
    roles = json.loads(args.colors.read_text())["roles"]
    contract = build_contract(capture, grid, roles, policy)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "rust-semantic-contract.json").write_text(json.dumps(contract, indent=2) + "\n")
    report = markdown(contract, args.preview_base)
    (args.output_dir / "rust-semantic-contract.md").write_text(report)
    print(report, end="")
    return 1 if args.check and contract["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
