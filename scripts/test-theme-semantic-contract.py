#!/usr/bin/env python3
"""Negative controls for the source-to-native-render contract (no Neovim needed)."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("semantic_contract", ROOT / "scripts/theme-semantic-contract.py")
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)


class SourceContractTests(unittest.TestCase):
    def setUp(self):
        line = "if 1"
        self.capture = {
            "provider": "rust-analyzer", "language": "rust", "version": "test",
            "source_lines": [line], "source_sha256": "fixture",
            "syntax_tree": [{"id": 1, "kind": "source_file", "range": [0, 0, 0, len(line)]}],
            "source_cells": [{
                "row": 0, "column": col, "byte": ch,
                "node_path": ["source_file", "if_expression" if ch == "i" or ch == "f" else "integer_literal"],
                "treesitter": [{"name": "keyword", "priority": 100}],
                "semantic_tokens": [], "semantic_highlights": [],
                "legacy": [], "extmarks": [],
                "screen": {"row": 0, "column": col},
            } for col, ch in enumerate(line) if ch != " "],
        }
        self.grid = [[{"data": ch, "fg": "acc8b7" if ch in "if" else "c4b2d9",
                       "bg": "default"} for ch in line]]
        self.roles = {"syntax.variable": "#D7DFD9", "syntax.branch": "#ACC8B7",
                      "syntax.number": "#C4B2D9"}
        self.policy = {"provider": "rust-analyzer", "language": "rust",
                       "checks": [{"id": "branch", "anchor": "if 1",
                                   "token": "if", "role": "syntax.branch"}],
                       "separations": []}

    def test_source_tree_and_terminal_cell_join(self):
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["coverage"]["non_whitespace_source_bytes"], 3)
        self.assertEqual(result["coverage"]["visible_bytes"], 3)
        self.assertEqual(result["checks"][0]["observed"], ["#ACC8B7"])

    def test_unchanged_source_with_wrong_color_is_red(self):
        self.grid[0][1]["fg"] = "8cc5cc"
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("expected syntax.branch" in f and "#8CC5CC" in f
                            for f in result["failures"]))

    def test_bad_screen_geometry_is_red(self):
        self.capture["source_cells"][0]["screen"]["column"] = 3
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("source/grid alignment mismatch" in f for f in result["failures"]))

    def test_missing_treesitter_node_is_red(self):
        self.capture["source_cells"][0]["node_path"] = []
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("no Tree-sitter node" in f for f in result["failures"]))

    def test_unimplemented_semantic_role_is_red(self):
        self.policy["checks"][0]["role"] = "syntax.branch.unimplemented"
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("not defined" in f for f in result["failures"]))

    def test_github_contract_shows_actual_swatch_and_hex(self):
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        preview = "https://raw.githubusercontent.com/lanej/dotfiles/theme-pr-previews/pr/547/abc"
        report = contract.markdown(result, preview)
        self.assertIn("swatch-acc8b7.png", report)
        self.assertIn(chr(96) + "#ACC8B7" + chr(96), report)

    def test_interpolation_requires_independent_source_classification(self):
        # Equal foreground alone cannot prove an interpolation token exists.
        self.policy["checks"][0]["refinement_kind"] = "interpolation"
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("independent interpolation refinement missing" in failure
                            for failure in result["failures"]))

        self.capture["refined_tokens"] = [{
            "row": 0, "column": 0, "end_row": 0, "end_column": 2,
            "kind": "interpolation", "role": "syntax.branch",
            "source": "rust-format-macro", "text": "if",
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["checks"][0]["refinements"], ["interpolation"])

    def test_literal_rejects_false_positive_refinement(self):
        self.policy["checks"][0]["forbid_refinement"] = True
        self.capture["refined_tokens"] = [{
            "row": 0, "column": 0, "end_row": 0, "end_column": 2,
            "kind": "interpolation", "role": "syntax.branch",
            "source": "rust-format-macro", "text": "if",
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("incorrectly classified as interpolation" in f
                            for f in result["failures"]))

    def test_refinement_source_spans_cannot_disagree_with_buffer(self):
        self.capture["refined_tokens"] = [{
            "row": 0, "column": 0, "end_row": 0, "end_column": 2,
            "kind": "interpolation", "role": "syntax.branch",
            "source": "rust-format-macro", "text": "wrong",
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("refinement source mismatch" in f
                            for f in result["failures"]))

    def test_multiline_refinement_round_trips_real_newlines(self):
        lines = ["one", "two"]
        self.capture["source_lines"] = lines
        self.capture["source_cells"] = [
            {"row": row, "column": col, "byte": char,
             "node_path": ["source_file", "string_content"],
             "treesitter": [], "semantic_tokens": [], "semantic_highlights": [],
             "legacy": [], "extmarks": [],
             "screen": {"row": row, "column": col}}
            for row, line in enumerate(lines) for col, char in enumerate(line)
        ]
        self.grid = [[{"data": char, "fg": "acc8b7", "bg": "default"}
                      for char in line] for line in lines]
        self.policy["checks"] = []
        self.capture["refined_tokens"] = [{
            "row": 0, "column": 1, "end_row": 1, "end_column": 2,
            "kind": "interpolation", "role": "syntax.branch",
            "source": "rust-format-macro", "text": "ne\ntw",
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertEqual(result["failures"], [])

    def test_hue_family_conflict_is_red(self):
        self.roles["syntax.type"] = "#B7BDE3"
        self.policy["separations"] = [{
            "id": "number-vs-type", "left": "syntax.number", "right": "syntax.type",
            "minimum_hue_degrees": 45,
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertTrue(any("number-vs-type" in f and "minimum 45" in f
                            for f in result["failures"]))


    def test_expected_numeric_gap_is_visible_xfail_not_ci_failure(self):
        self.roles["syntax.type"] = "#B7BDE3"
        self.policy["separations"] = [{
            "id": "number-vs-type", "left": "syntax.number", "right": "syntax.type",
            "minimum_hue_degrees": 45, "expected_failure": True,
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertEqual(result["checks"][-1]["status"], "xfail")
        self.assertEqual(result["failures"], [])
        self.assertIn("number-vs-type", contract.markdown(result))

    def test_resolved_numeric_gap_fails_until_xfail_annotation_is_removed(self):
        self.roles["syntax.type"] = "#E8C88B"
        self.policy["separations"] = [{
            "id": "number-vs-type", "left": "syntax.number", "right": "syntax.type",
            "minimum_hue_degrees": 45, "expected_failure": True,
        }]
        result = contract.build_contract(self.capture, self.grid, self.roles, self.policy)
        self.assertEqual(result["checks"][-1]["status"], "xpass")
        self.assertTrue(any("remove expected_failure" in f for f in result["failures"]))



if __name__ == "__main__":
    unittest.main()
