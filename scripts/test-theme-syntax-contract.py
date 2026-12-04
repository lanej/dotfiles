#!/usr/bin/env python3
"""Negative controls for shared native syntax presentation expectations."""

import copy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from theme_syntax_contract import audit, load_contract, render_html, render_markdown
import theme_syntax_review as native_review


SOURCE = '[service]\nname = "studio"\n"quoted" = "literal"\nenabled = true\n"return" = "raise"\n'
THEME = {
    "theme": "sage",
    "roles": {
        "surface": "#0D1513", "text": "#D7DFD9", "syntax.member": "#8FB9A8",
        "syntax.string": "#B7CB91", "syntax.boolean.true": "#95B5D3",
        "syntax.boolean.false": "#C4B2D9", "syntax.number": "#C4B2D9",
        "syntax.exit": "#DDA783", "syntax.keyword": "#ACC8B7",
    },
    "ansi": ["#17231E", "#F18C96", "#A6CD82", "#E8C88B", "#95B5D3", "#C4B2D9", "#8CC5CC", "#D7DFD9",
             "#9CAB9F", "#F18C96", "#A6CD82", "#E8C88B", "#95B5D3", "#C4B2D9", "#8FB9A8", "#EEF1EE"],
}


def case(identifier, anchor, token, role):
    return {"id": identifier, "description": identifier.replace("-", " "), "role": role,
            "examples": {"toml": {"anchor": anchor, "token": token}}}


def contract():
    return {
        "version": 1, "presets": ["sage"],
        "languages": {"toml": {"file": "fixture.toml", "filetype": "toml", "bat_language": "TOML", "anchors": ["[service]"]}},
        "consumers": {"bat": {"app": "bat", "engine": "syntect"}},
        "cases": [
            case("bare-key", 'name = "studio"', "name", "syntax.member"),
            case("quoted-key", '"quoted" = "literal"', "quoted", "syntax.member"),
            case("true", "enabled = true", "true", "syntax.boolean.true"),
            case("exit-word-key", '"return" = "raise"', "return", "syntax.member"),
            case("exit-word-string", '"return" = "raise"', "raise", "syntax.string"),
        ],
        "limitations": [], "_sources": {"toml": SOURCE},
    }


def specimen():
    rows = [[{"data": char, "fg": "d7dfd9", "bg": "0d1513", "bold": False,
              "italics": False, "underscore": False, "reverse": False}
             for char in line.ljust(40)] for line in SOURCE.splitlines()]
    # Fixed observed values stay independent of the contract and adapter under test.
    for anchor, token, color in [
        ('name = "studio"', "name", "8fb9a8"),
        ('"quoted" = "literal"', "quoted", "8fb9a8"),
        ("enabled = true", "true", "95b5d3"),
        ('"return" = "raise"', "return", "8fb9a8"),
        ('"return" = "raise"', "raise", "b7cb91"),
    ]:
        paint(rows, anchor, token, fg=color)
    return rows


def paint(rows, anchor, token, **style):
    matches = [row for row in rows if anchor in "".join(cell["data"] for cell in row)]
    assert len(matches) == 1
    row = matches[0]
    start = "".join(cell["data"] for cell in row).index(token)
    for cell in row[start:start + len(token)]:
        cell.update(style)


def captures(rows=None, version="0.26.1"):
    return {"bat": {"toml": {"rows": specimen() if rows is None else rows, "version": version,
                             "evidence": {"grid": "bat-toml.grid.json", "ansi": "bat-toml.ansi"}}}}


def result(report, identifier):
    return next(item for item in report["results"] if item["case"] == identifier and item["consumer"] == "bat")


def limited_contract():
    value = contract()
    value["limitations"] = [{"consumer": "bat", "case": "true", "languages": ["toml"],
                             "version": "0.26.1", "reason": "Native booleans share a scope.",
                             "native_scope": "constant.language.toml", "fallback_role": "syntax.number"}]
    return value


class SyntaxContractTests(unittest.TestCase):
    def test_correct_cells_pass_and_observations_do_not_infer_roles(self):
        report = audit(contract(), THEME, captures())
        self.assertEqual(report["status"], "pass")
        observed = result(report, "bare-key")["observed"]
        self.assertEqual(observed["foregrounds"], ["#8FB9A8"])
        self.assertNotIn("role", observed)
        self.assertEqual("".join(cell["text"] for cell in observed["excerpt"]), 'name = "studio"')

    def test_readable_but_wrong_role_fails(self):
        rows = specimen()
        paint(rows, 'name = "studio"', "name", fg="b7cb91")
        report = audit(contract(), THEME, captures(rows))
        self.assertEqual(result(report, "bare-key")["status"], "fail")
        self.assertEqual(report["counts"]["fail"], 1)

    def test_bare_and_quoted_keys_cannot_pass_by_being_equally_wrong(self):
        rows = specimen()
        paint(rows, 'name = "studio"', "name", fg="b7cb91")
        paint(rows, '"quoted" = "literal"', "quoted", fg="b7cb91")
        report = audit(contract(), THEME, captures(rows))
        self.assertEqual({item["case"] for item in report["results"] if item["status"] == "fail"}, {"bare-key", "quoted-key"})

    def test_exit_color_on_data_is_rejected(self):
        for token, identifier in (("return", "exit-word-key"), ("raise", "exit-word-string")):
            with self.subTest(token=token):
                rows = specimen()
                paint(rows, '"return" = "raise"', token, fg="dda783")
                self.assertEqual(result(audit(contract(), THEME, captures(rows)), identifier)["status"], "fail")

    def test_typography_is_checked_even_when_foreground_is_correct(self):
        for field in ("bold", "italics", "underscore"):
            with self.subTest(field=field):
                rows = specimen()
                paint(rows, "enabled = true", "true", **{field: True})
                self.assertEqual(result(audit(contract(), THEME, captures(rows)), "true")["status"], "fail")

    def test_missing_or_invalid_style_evidence_cannot_hide_a_known_violation(self):
        missing = object()
        for field in ("bold", "italics", "underscore", "reverse"):
            original = specimen()
            paint(original, "enabled = true", "true", **{field: True})
            self.assertEqual(result(audit(contract(), THEME, captures(original)), "true")["status"], "fail")
            for value in (missing, None, 0, "false"):
                with self.subTest(field=field, value="missing" if value is missing else value):
                    rows = copy.deepcopy(original)
                    for row in rows:
                        for cell in row:
                            if value is missing:
                                cell.pop(field)
                            else:
                                cell[field] = value
                    report = audit(contract(), THEME, captures(rows))
                    self.assertEqual(report["status"], "unverified")
                    self.assertEqual(report["counts"]["pass"], 0)
                    self.assertTrue(all(item["observed"] is None for item in report["results"]))
                    self.assertIn(field, result(report, "true")["reason"])

    def test_correct_foreground_on_unexpected_filled_background_fails(self):
        rows = specimen()
        paint(rows, 'name = "studio"', "name", bg="17231e")
        checked = result(audit(contract(), THEME, captures(rows)), "bare-key")
        self.assertEqual(checked["status"], "fail")
        self.assertEqual(checked["expected"]["bg"], "#0D1513")
        self.assertEqual(checked["observed"]["cells"][0]["fg"], checked["expected"]["fg"])

    def test_every_consumer_remains_in_matrix_when_capture_is_missing(self):
        value = contract()
        value["consumers"]["unwired"] = {"app": "other", "engine": "native", "reason": "Harness not wired."}
        report = audit(value, THEME, captures())
        self.assertEqual(report["status"], "unverified")
        self.assertEqual({item["case"] for item in report["results"] if item["consumer"] == "unwired"}, {item["id"] for item in value["cases"]})
        self.assertTrue(all(item["status"] == "unverified" for item in report["results"] if item["consumer"] == "unwired"))
        self.assertEqual(report["total"], sum(report["counts"].values()))

    def test_failed_or_incomplete_capture_is_unverified(self):
        for change in ({"error": "parser absent"}, {"version": None}, {"rows": []}):
            with self.subTest(change=change):
                native = captures()
                native["bat"]["toml"].update(change)
                report = audit(contract(), THEME, native)
                self.assertEqual(report["status"], "unverified")
                self.assertEqual(report["counts"]["pass"], 0)
        rows = specimen()
        rows.append(copy.deepcopy(rows[1]))
        self.assertEqual(result(audit(contract(), THEME, captures(rows)), "bare-key")["status"], "unverified")

    def test_readiness_marker_must_appear_once_even_when_all_case_anchors_exist(self):
        for mutation in ("missing", "duplicate"):
            with self.subTest(mutation=mutation):
                rows = specimen()
                if mutation == "missing":
                    rows = rows[1:]
                else:
                    rows.append(copy.deepcopy(rows[0]))
                report = audit(contract(), THEME, captures(rows))
                self.assertEqual(report["status"], "unverified")
                self.assertEqual(report["counts"]["pass"], 0)
                self.assertTrue(all("Incomplete fixture" in item["reason"] for item in report["results"]))

    def test_limitation_requires_exact_version_and_correct_fallback(self):
        rows = specimen()
        paint(rows, "enabled = true", "true", fg="c4b2d9")
        report = audit(limited_contract(), THEME, captures(rows))
        self.assertEqual(result(report, "true")["status"], "unsupported")
        self.assertEqual(report["status"], "unsupported")
        self.assertEqual(result(report, "true")["expected"]["role"], "syntax.boolean.true")
        self.assertEqual(result(report, "true")["fallback_expected"]["role"], "syntax.number")
        newer = result(audit(limited_contract(), THEME, captures(rows, "0.27.0")), "true")
        self.assertEqual(newer["status"], "fail")
        self.assertIn("0.26.1", newer["reason"])
        paint(rows, "enabled = true", "true", fg="acc8b7")
        self.assertEqual(result(audit(limited_contract(), THEME, captures(rows)), "true")["status"], "fail")
        paint(rows, "enabled = true", "true", fg="c4b2d9", bold=True)
        self.assertEqual(result(audit(limited_contract(), THEME, captures(rows)), "true")["status"], "fail")

    def test_supported_output_passes_even_when_a_limitation_was_recorded(self):
        report = audit(limited_contract(), THEME, captures())
        self.assertEqual(result(report, "true")["status"], "pass")

    def test_native_version_banner_keeps_development_and_build_identity(self):
        rows = specimen()
        paint(rows, "enabled = true", "true", fg="c4b2d9")
        for version, status in (("0.26.1", "unsupported"), ("0.26.1-dev.1", "fail"), ("0.26.1+custom.42", "fail")):
            with self.subTest(version=version):
                with patch.object(native_review.shutil, "which", return_value="/controlled/bin/bat"), \
                     patch.object(native_review.subprocess, "check_output", return_value=f"bat {version}\n"):
                    observed_version = native_review.runtime_version("bat")
                self.assertEqual(observed_version, version)
                checked = result(audit(limited_contract(), THEME, captures(rows, observed_version)), "true")
                self.assertEqual(checked["status"], status)

    def test_native_audit_requires_base_query_before_reporting_conformance(self):
        definition = '''version = 1
presets = ["sage"]
[languages.toml]
file = "fixture.toml"
filetype = "toml"
bat_language = "TOML"
anchors = ["[service]"]
[consumers.neovim-treesitter]
app = "neovim"
engine = "treesitter"
[[cases]]
id = "key"
description = "Find the key"
role = "syntax.member"
[cases.examples.toml]
anchor = 'name = "studio"'
token = "name"
'''

        def provenance(command, **kwargs):
            return {("git", "rev-parse", "HEAD"): "a" * 40 + "\n", ("git", "status", "--porcelain"): ""}[tuple(command)]

        # Control the native boundary; this verifies runner decisions, not parser compatibility.
        def capture(surface, work, env, plugins, *, raw_path, **kwargs):
            raw_path.write_text(SOURCE)
            return specimen()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "design-system").mkdir()
            (root / "design-system/syntax-cases.toml").write_text(definition)
            (root / "fixture.toml").write_text(SOURCE)
            generated = root / "generated"
            generated.mkdir()
            (generated / "colors.json").write_text(json.dumps(THEME))
            site = root / "site"
            (site / "parser").mkdir(parents=True)
            (site / "parser/toml.so").write_bytes(b"controlled parser boundary")
            args = SimpleNamespace(review_dir=root / "review", treesitter_site=site, plugins_dir=None)
            for query_present, status in ((False, "unverified"), (True, "pass")):
                with self.subTest(query_present=query_present):
                    if query_present:
                        query = site / "queries/toml/highlights.scm"
                        query.parent.mkdir(parents=True)
                        query.write_text("(bare_key) @property\n")
                    output = StringIO()
                    with patch.object(native_review, "runtime_version", return_value="0.11.5"), \
                         patch.object(native_review.subprocess, "check_output", side_effect=provenance), redirect_stdout(output):
                        report = native_review.run_audit(
                            args, THEME, root=root, generated=generated, capture=capture,
                            environment=lambda work, surfaces: {}, render=lambda name, rows: '<svg xmlns="http://www.w3.org/2000/svg"/>')
                    emitted = json.loads((args.review_dir / "syntax-audit.json").read_text())
                    self.assertEqual(report["status"], status)
                    self.assertEqual(emitted["results"][0]["status"], status)
                    self.assertEqual(emitted, report)
                    self.assertIn(f"Semantic audit: {status}", output.getvalue())
                    if not query_present:
                        self.assertIsNone(emitted["results"][0]["observed"])
                        self.assertIn("base highlight query is missing", emitted["results"][0]["reason"])
                    else:
                        self.assertEqual(emitted["results"][0]["observed"]["foregrounds"], ["#8FB9A8"])

    def test_aliased_inks_are_reported_as_presentation_not_role_identity(self):
        value = contract()
        value["cases"] = [case("false", "enabled = false", "false", "syntax.boolean.false")]
        rows = specimen()
        for index, char in enumerate("enabled = false".ljust(40)):
            rows[3][index]["data"] = char
        paint(rows, "enabled = false", "false", fg="c4b2d9")
        report = audit(value, THEME, captures(rows))
        self.assertEqual(report["status"], "pass")
        self.assertIn("equal colors do not establish unique semantic role identity", report["scope"])
        self.assertNotIn("role", report["results"][0]["observed"])

    def test_reports_preserve_results_and_observed_excerpt(self):
        value = limited_contract()
        value["consumers"]["unwired"] = {"app": "other", "engine": "native"}
        rows = specimen()
        paint(rows, "enabled = true", "true", fg="c4b2d9")
        paint(rows, 'name = "studio"', "name", fg="b7cb91")
        report = audit(value, THEME, captures(rows))
        markdown, html = render_markdown(report), render_html(report)
        for status in ("pass", "fail", "unsupported", "unverified"):
            self.assertGreater(report["counts"][status], 0)
            self.assertIn(status, markdown)
            self.assertIn(status, html)
        for item in report["results"]:
            self.assertIn(item["case"], markdown)
            self.assertIn(item["case"], html)
        self.assertIn("name = &quot;studio&quot;", html)
        self.assertIn("bat-toml.ansi", html)
        self.assertIn("#B7CB91", markdown)

    def test_loader_validates_real_fixture_context_without_reading_adapters(self):
        toml = '''version = 1
presets = ["sage"]
[languages.toml]
file = "fixture.toml"
filetype = "toml"
bat_language = "TOML"
anchors = ["[service]"]
[consumers.bat]
app = "bat"
engine = "syntect"
[[cases]]
id = "key"
description = "Find the key"
role = "syntax.member"
[cases.examples.toml]
anchor = 'name = "studio"'
token = "name"
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fixture.toml").write_text(SOURCE)
            path = root / "cases.toml"
            path.write_text(toml)
            loaded = load_contract(path, root=root)
            self.assertEqual(audit(loaded, THEME, captures())["status"], "pass")
            path.write_text(toml.replace('token = "name"', 'token = "absent"'))
            with self.assertRaisesRegex(ValueError, "anchor and token"):
                load_contract(path, root=root)
            path.write_text(toml)
            (root / "fixture.toml").write_text(SOURCE + 'name = "studio"\n')
            with self.assertRaisesRegex(ValueError, "anchor and token"):
                load_contract(path, root=root)
            (root / "fixture.toml").write_text(SOURCE)
            (root / "fixture.yaml").write_text("name: studio\n")
            uncovered = '''[languages.yaml]
file = "fixture.yaml"
filetype = "yaml"
bat_language = "YAML"
anchors = ["name: studio"]
'''
            path.write_text(toml.replace("[consumers.bat]", uncovered + "[consumers.bat]"))
            with self.assertRaisesRegex(ValueError, "declared languages have no examples: yaml"):
                load_contract(path, root=root)


if __name__ == "__main__":
    unittest.main()
