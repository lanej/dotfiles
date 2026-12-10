#!/usr/bin/env python3
"""Compare actual Sage palette inks for numeric values without changing the theme.

Color difference is necessary, not proof of improved code comprehension.
No candidate is accepted automatically; a reading-task trial decides the palette.
"""
import argparse
import json
from pathlib import Path
from theme_palette_variants import contrast
from theme_semantic_matrix import distance, hue_delta
from theme_color_swatch import markdown_color

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ("lavender", "amber.variant", "amber", "lichen", "blue", "copper", "teal", "teal.variant",
              "success", "dusty_rose", "sage")
DISTINCTIONS = ("syntax.type", "syntax.variant", "syntax.boolean.false")
NO_ALIAS_PREFIXES = ("syntax.", "status.", "markup.")
NO_ALIAS_NAMES = {"accent", "accent.secondary", "focus", "match"}
SURFACES = ("surface", "surface.raised", "surface.selected")


def evaluate(roles, palette):
    evaluations = []
    for slot in CANDIDATES:
        ink = palette[slot]
        deltas = {role: round(hue_delta(ink, roles[role]), 1) for role in DISTINCTIONS}
        separation = {role: round(distance(ink, roles[role]), 4) for role in DISTINCTIONS}
        ink_contrast = {s: round(contrast(ink, roles[s]), 2) for s in SURFACES}
        collisions = sorted(role for role, value in roles.items()
                            if role != "syntax.number" and ink == value
                            and (role.startswith(NO_ALIAS_PREFIXES)
                                 or role in NO_ALIAS_NAMES))
        evaluations.append({
            "slot": slot, "foreground": ink,
            "hue_degrees": deltas, "oklab_distance": separation,
            "contrast_ratios": ink_contrast, "semantic_collisions": collisions,
            # A provisional floor; not a substitute for the actual reading trial.
            "visual_gate": all(x >= 45 for x in deltas.values())
                           and all(x >= 4.5 for x in ink_contrast.values()),
            "no_alias_gate": not collisions,
        })
    return evaluations


def markdown(rows, preview_base=None):
    out = ["# Numeric syntax palette experiment", "",
           "Sage candidates are all real authored palette swatches, not invented colors.",
           "45° minimum hue separation and 4.5:1 contrast are *candidate* design constraints.",
           "The selected numeric role uses the existing teal.variant ink; comparisons remain independent.",
           "Swatches show compiled colors, not a fabricated editor capture.",
           "Neither is a measured comprehension improvement.", "",
           "| Slot | Color and hex | Min hue vs type/variant/false | Min contrast | Collisions | Gate |",
           "| --- | --- | ---: | ---: | --- | --- |"]
    for r in rows:
        out.append(f"| {r['slot']} | {markdown_color(r['foreground'], preview_base)} | "
                   f"{min(r['hue_degrees'].values()):.1f}° | "
                   f"{min(r['contrast_ratios'].values()):.2f}:1 | "
                   f"{', '.join(r['semantic_collisions']) or 'none'} | "
                   f"{'candidate' if r['visual_gate'] and r['no_alias_gate'] else 'reject'} |")
    out += ["", "Passing this table would permit a native-render test; it would not",
            "establish that people can identify numeric values faster.",
            "Retain the existing number-role red tests until a candidate is chosen",
            "and independently demonstrated on the same Neovim fixture.", ""]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--colors", type=Path, default=ROOT / "design-system/generated/colors.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--preview-base", help="Verified PR-preview image base URL for the GitHub Actions summary")
    args = parser.parse_args()
    data = json.loads(args.colors.read_text())
    rows = evaluate(data["roles"], data["palette"])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "numeric-candidates.json").write_text(json.dumps(rows, indent=2) + "\n")
    report = markdown(rows, args.preview_base)
    (args.output_dir / "numeric-candidates.md").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
