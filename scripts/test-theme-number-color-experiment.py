#!/usr/bin/env python3
"""Negative controls for the numeric color-separation experiment."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "number_experiment", ROOT / "scripts/theme-number-color-experiment.py")
experiment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(experiment)


class NumericPaletteExperimentTests(unittest.TestCase):
    def setUp(self):
        data = json.loads((ROOT / "design-system/generated/colors.json").read_text())
        self.roles = dict(data["roles"])
        self.palette = dict(data["palette"])

    def candidate(self, name):
        return next(row for row in experiment.evaluate(self.roles, self.palette)
                    if row["slot"] == name)

    def test_rejected_lavender_option_collides_with_boolean_false(self):
        lavender = self.candidate("lavender")
        self.assertIn("syntax.boolean.false", lavender["semantic_collisions"])
        self.assertFalse(lavender["no_alias_gate"])

    def test_selected_numeric_is_distinct_from_types_variants_and_false(self):
        selected = self.candidate("amber.variant")
        self.assertEqual(self.roles["syntax.number"], selected["foreground"])
        self.assertTrue(selected["visual_gate"])
        self.assertTrue(selected["no_alias_gate"])
        self.assertGreaterEqual(min(selected["hue_degrees"].values()), 45)
        self.assertGreaterEqual(min(selected["contrast_ratios"].values()), 4.5)

    def test_candidate_is_rejected_when_it_reuses_a_distinct_semantic_role(self):
        self.roles["syntax.boolean.false"] = self.palette["amber"]
        amber = self.candidate("amber")
        self.assertIn("syntax.boolean.false", amber["semantic_collisions"])
        self.assertFalse(amber["no_alias_gate"])

    def test_prose_emphasis_is_not_a_numeric_color_alias(self):
        dusty_rose = self.candidate("dusty_rose")
        self.assertIn("markup.strong", dusty_rose["semantic_collisions"])
        self.assertFalse(dusty_rose["no_alias_gate"])

    def test_candidate_is_rejected_when_contrast_drops_below_floor(self):
        self.roles["surface"] = self.palette["lavender"]
        self.assertFalse(self.candidate("lavender")["visual_gate"])

    def test_github_report_shows_actual_palette_swatch_and_hex(self):
        rows = experiment.evaluate(self.roles, self.palette)
        preview = "https://raw.githubusercontent.com/lanej/dotfiles/theme-pr-previews/pr/547/abc"
        report = experiment.markdown(rows, preview)
        self.assertIn("swatch-ddb448.png", report)
        self.assertIn(chr(96) + "#DDB448" + chr(96), report)
        self.assertIn("swatch-c4b2d9.png", report)
        self.assertIn("45°", report)

    def test_report_does_not_confuse_color_difference_with_comprehension(self):
        report = experiment.markdown(experiment.evaluate(self.roles, self.palette))
        self.assertIn("comprehension", report)
        self.assertIn("syntax", report)


if __name__ == "__main__":
    unittest.main()
