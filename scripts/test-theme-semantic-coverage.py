#!/usr/bin/env python3
"""Negative controls for semantic token coverage (pure Python, no server required)."""
import importlib.util
import json
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("semantic_coverage", ROOT / "scripts/theme-semantic-coverage.py")
coverage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverage)


class SemanticCoverageTests(unittest.TestCase):
    def setUp(self):
        self.catalog = coverage.read(ROOT / "design-system/semantic-coverage.toml")
        self.adapter = coverage.read(ROOT / "design-system/adapters/neovim.toml")

    def test_declared_mapping_has_independent_expected_role(self):
        self.assertEqual(self.catalog["types"]["enumMember"], "symbol.variant")
        self.assertEqual(self.catalog["presentation"]["symbol.variant"], "syntax.variant")
        actual = coverage.classify(self.adapter, self.catalog["types"], "enumMember", "rust",
                                   presentation=self.catalog["presentation"])
        self.assertEqual(actual["status"], "mapped")
        self.assertEqual(actual["presentation"], "syntax.variant")
        self.assertNotEqual(actual["presentation"], self.catalog["types"]["type"])

    def test_provider_inventory_tracks_lsp_configuration(self):
        source = (ROOT / "nvim/lua/lspconfig-spec.lua").read_text()
        block = source.split("servers = {", 1)[1].split("\n\t\t},\n\t\topts", 1)[0]
        configured = set(re.findall(r"^\t\t\t([a-z][a-z0-9_]+)\s*=", block, re.M))
        if "rust_analyzer" in configured:
            configured.remove("rust_analyzer")
            configured.add("rust-analyzer")
        declared = set(self.catalog["providers"])
        self.assertEqual(configured, declared)

    def test_go_member_is_distinct_from_python_member(self):
        go = coverage.classify(self.adapter, self.catalog["types"], "property", "go")
        python = coverage.classify(self.adapter, self.catalog["types"], "property", "python")
        self.assertEqual(go["status"], "mapped")
        self.assertEqual(go["actual"], "syntax.member")
        self.assertEqual(python["actual"], "syntax.variable")

    def test_ecma_properties_keep_member_color_with_lsp(self):
        for filetype in ("typescript", "typescriptreact", "javascript", "javascriptreact"):
            with self.subTest(filetype=filetype):
                prop = coverage.classify(self.adapter, self.catalog["types"], "property", filetype)
                self.assertEqual(prop["actual"], "syntax.member")

    def test_variant_styling_stays_out_of_error_family(self):
        roles = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
        variant_color = roles[self.catalog["presentation"]["symbol.variant"]]
        for distinct in ("status.error", "syntax.null", "syntax.type", "syntax.string", "syntax.number"):
            with self.subTest(role=distinct):
                self.assertNotEqual(variant_color, roles[distinct])

    def test_variant_contrast_on_dark_surfaces(self):
        roles = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]

        def luminance(color):
            rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            channels = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
            return sum(v * weight for v, weight in zip(channels, (0.2126, 0.7152, 0.0722)))

        ink = luminance(roles[self.catalog["presentation"]["symbol.variant"]])
        for surface in ("surface", "surface.raised", "surface.selected"):
            with self.subTest(surface=surface):
                bg = luminance(roles[surface])
                ratio = (max(ink, bg) + 0.05) / (min(ink, bg) + 0.05)
                self.assertGreaterEqual(ratio, 4.5)

    def test_rust_derive_annotation_is_scoped_by_modifier(self):
        # rust-analyzer emits Debug as generic+attribute; generic arguments
        # elsewhere must not all become annotations.
        group = "@lsp.typemod.generic.attribute.rust"
        self.assertEqual(self.adapter[group]["fg"], "@syntax.annotation")
        self.assertEqual(self.adapter["@lsp.typemod.namespace.attribute.rust"]["fg"],
                         "@syntax.annotation")
        self.assertNotEqual(self.adapter.get("@lsp.type.generic.rust"),
                            {"fg": "@syntax.annotation"})

    def test_builtin_result_constructors_require_call_position(self):
        query = (ROOT / "nvim/after/queries/rust/highlights.scm").read_text()
        self.assertIn("(call_expression function: (identifier) @constructor)", query)
        self.assertIn("(tuple_struct_pattern type: (identifier) @constructor)", query)
        self.assertIn('(#any-of? @constructor "Some" "Ok" "Err")', query)
        self.assertIn("(#set! priority 150)", query)
        self.assertEqual(self.adapter["@constructor.rust"]["link"], "DotfilesSyntaxVariant")
        self.assertEqual(self.adapter["@lsp.type.macro"]["link"], "@function.macro")

    def test_abort_macro_and_branch_tokens_are_scoped_structurally(self):
        query = (ROOT / "nvim/after/queries/rust/highlights.scm").read_text()
        self.assertIn('(["if" "else" "match"] @keyword.branch', query)
        self.assertIn('macro: (identifier) @function.macro.abort', query)
        self.assertIn('"!" @punctuation.macro.abort', query)
        self.assertIn('(#eq? @function.macro.abort "panic")', query)
        self.assertIn('(#set! priority 150)', query)
        self.assertEqual(self.adapter["@keyword.branch.rust"]["link"], "DotfilesSyntaxBranch")
        self.assertEqual(self.adapter["@function.macro.abort.rust"]["link"], "DotfilesSyntaxAbort")
        self.assertEqual(self.adapter["@punctuation.macro.abort.rust"]["link"], "DotfilesSyntaxAbort")
        self.assertEqual(self.adapter["DotfilesSyntaxAbort"]["fg"], "@syntax.abort")
        self.assertNotEqual(self.adapter["Macro"], self.adapter["DotfilesSyntaxAbort"])
        self.assertEqual(self.adapter["Conditional"]["fg"], "@syntax.keyword")

    def test_missing_enum_member_mapping_fails(self):
        adapter = {k: dict(v) for k, v in self.adapter.items()}
        adapter.pop("@lsp.type.enumMember", None)
        adapter.pop("@lsp.type.enumMember.rust", None)
        actual = coverage.classify(adapter, self.catalog["types"], "enumMember", "rust")
        self.assertEqual(actual["status"], "unmapped")

    def test_language_override_does_not_leak_into_python(self):
        rust = coverage.classify(self.adapter, self.catalog["types"], "property", "rust")
        python = coverage.classify(self.adapter, self.catalog["types"], "property", "python")
        self.assertEqual(rust["status"], "mapped")
        self.assertNotEqual(rust["source"], python["source"])
        self.assertEqual(python["actual"], "syntax.variable")
        broad = {k: dict(v) for k, v in self.adapter.items()}
        broad["@variable.member"] = {"fg": "@syntax.member"}
        self.assertNotEqual(coverage.classify(broad, self.catalog["types"], "property", "python")["actual"],
                            "syntax.variable")

    def test_advertised_unexercised_is_not_exact_coverage(self):
        capture = {"provider": "fake", "language": "rust",
                   "legend": {"tokenTypes": ["type", "enumMember"], "tokenModifiers": ["readonly"]},
                   "tokens": [{"type": "type", "text": "Counter", "modifiers": []}]}
        rows, failures = coverage.audit(self.catalog, self.adapter, [capture])
        enum_row = next(x for x in rows if x["kind"] == "enumMember")
        self.assertNotEqual(enum_row["status"], "mapped")
        self.assertTrue(any("NoSolution" in f for f in failures))
        self.assertTrue(any(r["kind"] == "modifier:readonly" for r in rows))

    def test_wrong_semantic_classification_fails_with_name(self):
        capture = {"provider": "fake", "language": "rust",
                   "legend": {"tokenTypes": ["variable"], "tokenModifiers": []},
                   "tokens": [{"type": "variable", "text": "NoSolution"}]}
        _, failures = coverage.audit(self.catalog, self.adapter, [capture])
        self.assertTrue(any("NoSolution" in f and "variable" in f for f in failures))


    def test_contextual_modifier_uses_token_specific_native_foreground(self):
        capture = {
            "provider": "rust-analyzer", "language": "rust",
            "legend": {"tokenTypes": ["namespace", "generic"], "tokenModifiers": ["attribute"]},
            "tokens": [
                {"type": "namespace", "text": "derive", "modifiers": ["attribute"],
                 "native_types": ["namespace"], "treesitter_captures": ["function.macro"],
                 "highlight_groups": [
                     {"group": "@lsp.type.namespace.rust", "foreground": "#B7BDE3", "priority": 125},
                     {"group": "@lsp.typemod.namespace.attribute.rust", "foreground": "#8CC5CC", "priority": 127},
                 ]},
                {"type": "generic", "text": "Debug", "modifiers": ["attribute"],
                 "native_types": ["generic"], "treesitter_captures": ["type"],
                 "highlight_groups": [
                     {"group": "@lsp.type.generic.rust", "foreground": "#D7DFD9", "priority": 125},
                     {"group": "@lsp.typemod.generic.attribute.rust", "foreground": "#8CC5CC", "priority": 127},
                 ]},
            ],
        }
        trimmed = dict(self.catalog, examples={})
        rows, failures = coverage.audit(trimmed, self.adapter, [capture])
        self.assertEqual(failures, [])
        self.assertEqual({r["kind"]: r["status"] for r in rows if r["provider"] == "rust-analyzer"},
                         {"namespace": "contextual", "generic": "contextual",
                          "modifier:attribute": "contextual"})

    def test_broad_control_flow_modifier_requires_structural_capture(self):
        capture = {
            "provider": "rust-analyzer", "language": "rust",
            "legend": {"tokenTypes": ["keyword"], "tokenModifiers": ["controlFlow"]},
            "tokens": [
                {"type": "keyword", "text": "return", "modifiers": ["controlFlow"],
                 "native_types": ["keyword"], "treesitter_captures": ["keyword.return"],
                 "highlight_groups": [{"group": "@lsp.type.keyword.rust", "foreground": "#ACC8B7",
                                      "priority": 125}]}
            ],
        }
        trimmed = dict(self.catalog, examples={})
        rows, _ = coverage.audit(trimmed, self.adapter, [capture])
        self.assertEqual(next(r for r in rows if r["kind"] == "modifier:controlFlow")["status"],
                         "structural")
        capture["tokens"][0]["treesitter_captures"] = []
        rows, _ = coverage.audit(trimmed, self.adapter, [capture])
        self.assertEqual(next(r for r in rows if r["kind"] == "modifier:controlFlow")["status"],
                         "unmapped")

    def test_unused_advertised_modifier_is_unexercised_not_missing(self):
        capture = {
            "provider": "gopls", "language": "go",
            "legend": {"tokenTypes": ["number"], "tokenModifiers": ["array", "signature"]},
            "tokens": [],
        }
        trimmed = dict(self.catalog, examples={})
        rows, _ = coverage.audit(trimmed, self.adapter, [capture])
        self.assertEqual([r["status"] for r in rows if r["provider"] == "gopls"],
                         ["unexercised"] * 3)

    def test_fallback_const_preserves_precise_self_capture(self):
        result = coverage.classify(self.adapter, self.catalog["types"], "const", "rust",
                                   fallbacks=self.catalog["fallbacks"])
        self.assertEqual(result["status"], "fallback")
        self.assertEqual(result["expected"], "syntax.variable")


if __name__ == "__main__":
    unittest.main()
