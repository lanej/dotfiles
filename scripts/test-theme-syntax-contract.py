#!/usr/bin/env python3
"""Negative controls for shared native syntax presentation expectations."""

import copy
from contextlib import redirect_stdout
from io import StringIO
import hashlib
import json
from pathlib import Path
import plistlib
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from theme_syntax_contract import audit, load_contract, render_html, render_markdown, requirement_failures
import theme_syntax_review as native_review


SOURCE = '[service]\nname = "studio"\n"quoted" = "literal"\nenabled = true\n"return" = "raise"\n'
THEME = {
    "theme": "sage",
    "roles": {
        "surface": "#0D1513", "tool.output.bg": "#121D18", "text": "#D7DFD9", "syntax.member": "#8FB9A8",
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

    def test_consumer_background_is_independent_of_terminal_defaults_and_fallbacks(self):
        value = limited_contract()
        value["consumers"]["bat"]["background_role"] = "tool.output.bg"
        rows = specimen()
        for row in rows:
            for cell in row:
                cell["bg"] = "121d18"
        self.assertEqual(audit(value, THEME, captures(rows))["status"], "pass")
        paint(rows, "enabled = true", "true", fg="c4b2d9")
        checked = result(audit(value, THEME, captures(rows)), "true")
        self.assertEqual(checked["status"], "unsupported")
        self.assertEqual(checked["fallback_expected"]["bg"], "#121D18")
        # A lost background must not be reinterpreted as the desired tool surface.
        for row in rows:
            for cell in row:
                cell["bg"] = "default"
        report = audit(value, THEME, captures(rows))
        self.assertEqual(report["counts"]["fail"], len(value["cases"]))
        self.assertEqual(result(report, "bare-key")["observed"]["cells"][0]["bg"], "#0D1513")

    def test_required_groups_cannot_pass_with_missing_empty_or_nonpassing_evidence(self):
        passing = audit(contract(), THEME, captures())
        self.assertEqual(requirement_failures(passing, captures=["bat"], groups=["bat:toml"]), [])
        self.assertEqual(requirement_failures(passing, no_fail=["bat"]), [])
        for report in ({"results": []}, audit(contract(), THEME, {})):
            with self.subTest(report=report["results"]):
                self.assertEqual(len(requirement_failures(report, captures=["bat"], groups=["bat:toml"])), 2)
                self.assertEqual(len(requirement_failures(report, no_fail=["bat"])), 1)
        self.assertEqual(len(requirement_failures(passing, no_fail=["typo"])), 1)
        self.assertEqual(len(requirement_failures(passing, captures=["typo"], groups=["bat:python", "typo:toml"])), 3)
        with self.assertRaisesRegex(ValueError, "consumer:language"):
            requirement_failures(passing, groups=["bat"])
        for color, status in (("c4b2d9", "unsupported"), ("acc8b7", "fail")):
            rows = specimen()
            paint(rows, "enabled = true", "true", fg=color)
            report = audit(limited_contract(), THEME, captures(rows))
            self.assertEqual(report["status"], status)
            # Complete native evidence is useful even when semantics are wrong.
            self.assertEqual(requirement_failures(report, captures=["bat"]), [])
            self.assertEqual(len(requirement_failures(report, groups=["bat:toml"])), 1)
            self.assertEqual(len(requirement_failures(report, no_fail=["bat"])), 0 if status == "unsupported" else 1)
        # A limitation applies only to its native version and observed fallback.
        rows = specimen()
        paint(rows, "enabled = true", "true", fg="c4b2d9")
        report = audit(limited_contract(), THEME, captures(rows, version="0.26.2"))
        self.assertEqual(len(requirement_failures(report, no_fail=["bat"])), 1)

    def test_passing_gate_preserves_findings_outside_the_selected_group(self):
        value = contract()
        value["consumers"]["unwired"] = {"app": "other", "engine": "native"}
        report = audit(value, THEME, captures())
        self.assertEqual(requirement_failures(report, groups=["bat:toml"]), [])
        self.assertEqual(requirement_failures(report, no_fail=["bat"]), [])
        self.assertEqual(report["status"], "unverified")
        self.assertEqual(report["counts"]["unverified"], len(value["cases"]))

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
            args = SimpleNamespace(review_dir=root / "review", treesitter_site=site, studio_root=None, plugins_dir=None)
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
                            environment=lambda work, surfaces: {}, render=lambda name, rows: '<svg xmlns="http://www.w3.org/2000/svg"/>',
                            decode=None)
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

    def test_studio_protocol_rejects_wrong_inputs_and_non_native_or_corrupt_responses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, theme = root / "fixture.toml", root / "pi.json"
            source.write_text(SOURCE)
            theme.write_text('{"name":"Sage Midnight"}')
            entrypoint = root / "acceptance/syntax-capture.ts"
            entrypoint.parent.mkdir()
            entrypoint.touch()
            metadata = root / "capture.json"
            payload = {
                "schema": 1, "mode": "native-component", "surface": "codeblock", "language": "toml", "width": 112,
                "source": {"sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "bytes": source.stat().st_size},
                "theme": {"sha256": hashlib.sha256(theme.read_bytes()).hexdigest(), "name": "Sage Midnight"},
                "native": {"engine": "highlight.js", "version": "10.7.3", "pi": "1.7.0", "pi_tui": "1.7.0"},
                "studio": {"revision": "a" * 40, "dirty": False}, "ansi_rows": SOURCE.splitlines(),
            }

            def invoke(response, code=0, stderr=""):
                with patch.object(native_review.shutil, "which", return_value="/controlled/bin/bun"), \
                     patch.object(native_review.subprocess, "run", return_value=SimpleNamespace(
                         stdout=response, stderr=stderr, returncode=code)):
                    return native_review.studio_capture(root, source, "toml", theme, "codeblock", {}, metadata)

            self.assertEqual(invoke(json.dumps(payload)), payload)
            for update in (
                {"source": {**payload["source"], "sha256": "0" * 64}},
                {"theme": {**payload["theme"], "sha256": "0" * 64}},
                {"mode": "simulated"}, {"surface": "tool-output"}, {"language": "json"},
                {"native": {**payload["native"], "version": "unknown"}},
                {"studio": {"revision": "a" * 40}}, {"ansi_rows": []},
            ):
                with self.subTest(update=update), self.assertRaises(native_review.CaptureUnavailable):
                    invoke(json.dumps({**payload, **update}))
            corrupt = json.dumps(payload) + "\x1b[?25l"
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "Invalid Studio capture"):
                invoke(corrupt)
            self.assertEqual(metadata.read_text(), corrupt)
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "Native highlighting did not complete"):
                invoke("", code=1, stderr="Native highlighting did not complete")

    def test_codex_component_is_bound_to_source_theme_and_installed_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, theme, executable = root / "fixture.toml", root / "theme.tmTheme", root / "capture"
            source.write_text(SOURCE)
            theme.write_bytes(plistlib.dumps({"name": "Sage Midnight"}))
            executable.touch()
            package = root / "tools/codex-syntax-capture"
            (package / "vendor").mkdir(parents=True)
            production = package / "vendor/highlight.rs"
            production.write_text("controlled native boundary")
            pin = {
                "repository": "https://github.com/openai/codex", "revision": "a" * 40,
                "native": {"engine": "syntect", "version": "5.3.0", "codex": "0.164.0",
                           "two_face": "0.5.1", "ratatui": "0.30.2"},
                "files": [{"path": "vendor/highlight.rs", "upstream_path": "codex-rs/tui/src/render/highlight.rs",
                           "sha256": hashlib.sha256(production.read_bytes()).hexdigest()}],
            }
            (package / "upstream.json").write_text(json.dumps(pin))
            (root / "bootstrap").mkdir()
            install_pin = root / "bootstrap/tools.toml"
            install_pin.write_text('[tools.codex]\ncompatible = [">=0.164.0"]\n')
            payload = {
                "schema": 1, "mode": "native-component", "component": "codex-tui", "surface": "codeblock",
                "language": "toml", "width": 112,
                "source": {"sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "bytes": source.stat().st_size},
                "theme": {"sha256": hashlib.sha256(theme.read_bytes()).hexdigest(), "name": "Sage Midnight"},
                "native": pin["native"], "upstream": {"repository": pin["repository"], "revision": pin["revision"],
                "source_sha256": {item["upstream_path"]: item["sha256"] for item in pin["files"]}},
                "ansi_rows": SOURCE.splitlines(),
            }
            metadata = root / "capture.json"

            def invoke(value, code=0):
                with patch.object(native_review.subprocess, "run", return_value=SimpleNamespace(
                        stdout=json.dumps(value), stderr="capture failed", returncode=code)):
                    return native_review.codex_capture(executable, root, source, "toml", theme, {}, metadata)

            self.assertEqual(invoke(payload), payload)
            for update in (
                {"mode": "simulated"}, {"component": "syntect-probe"}, {"width": True},
                {"source": {**payload["source"], "sha256": "0" * 64}},
                {"theme": {**payload["theme"], "sha256": "0" * 64}},
                {"native": {**payload["native"], "codex": "0.165.0"}},
                {"upstream": {**payload["upstream"], "source_sha256": {}}},
                {"ansi_rows": []}, {"ansi_rows": ["unexpected\nnewline"]},
            ):
                with self.subTest(update=update), self.assertRaises(native_review.CaptureUnavailable):
                    invoke({**payload, **update})
                self.assertEqual(json.loads(metadata.read_text()), {**payload, **update})
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "capture failed"):
                invoke(payload, code=1)
            install_pin.write_text('[tools.codex]\ncompatible = [">=0.165.0"]\n')
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "bootstrap baseline"):
                invoke(payload)
            install_pin.write_text('[tools.codex]\ncompatible = [">=0.164.0"]\n')
            production.write_text("changed production renderer")
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "production source differs"):
                invoke(payload)

    def test_charmed_capture_preserves_bundled_theme_and_distinct_json_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, executable = root / "fixture.json", root / "workbench"
            source.write_text('{"enabled": true}\n')
            executable.touch()
            bindings = root / "theme/sage_tokens_generated.go"
            bindings.parent.mkdir()
            source_url = "https://github.com/lanej/dotfiles/tree/" + "b" * 40
            bindings.write_text(f"// Source: {source_url}\ncontrolled native boundary\n")
            revision = "a" * 40
            payload = {
                "schema": 1, "mode": "native-component", "surface": "syntax", "language": "json", "width": 112,
                "source": {"sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "bytes": source.stat().st_size},
                "theme": {"sha256": hashlib.sha256(bindings.read_bytes()).hexdigest(), "bytes": bindings.stat().st_size,
                          "name": "sage", "source": source_url},
                "native": {"engine": "charmed-json", "lexer": "charmed-json", "version": revision, "chroma": "2.27.0"},
                "charmed": {"revision": revision, "dirty": False}, "ansi_rows": source.read_text().splitlines(),
            }

            def invoke(value, surface="syntax", dirty=False):
                with patch.object(native_review.subprocess, "run", return_value=SimpleNamespace(
                        stdout=json.dumps(value), stderr="", returncode=0)), \
                     patch.object(native_review.subprocess, "check_output", side_effect=[revision + "\n", " M text/syntax.go\n" if dirty else ""]):
                    return native_review.charmed_capture(executable, root, source, "json", surface, {}, root / "capture.json")

            self.assertEqual(invoke(payload), payload)
            codeblock = {**payload, "surface": "codeblock", "native": {
                "engine": "chroma", "lexer": "chroma", "version": "2.27.0", "chroma": "2.27.0"}}
            self.assertEqual(invoke(codeblock, "codeblock"), codeblock)
            # Even matching dirty flags cannot prove which edits a stale binary contains.
            stale = {**payload, "charmed": {"revision": revision, "dirty": True},
                     "native": {**payload["native"], "version": revision + "-dirty"}}
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "uncommitted changes"):
                invoke(stale, dirty=True)
            for update in (
                {"charmed": {"revision": "b" * 40, "dirty": False}},
                {"charmed": {"revision": revision, "dirty": True}},
                {"theme": {**payload["theme"], "sha256": "0" * 64}},
                {"theme": {**payload["theme"], "source": "unrelated theme source"}},
                {"native": codeblock["native"]},
            ):
                with self.subTest(update=update), self.assertRaises(native_review.CaptureUnavailable):
                    invoke({**payload, **update})
            bindings.write_text(bindings.read_text() + "changed theme bindings\n")
            with self.assertRaisesRegex(native_review.CaptureUnavailable, "bundled Sage token source"):
                invoke(payload)

    def test_studio_native_boundary_preserves_evidence_and_drops_stale_capture(self):
        definition = '''version = 1
presets = ["sage"]
[languages.toml]
file = "fixture.toml"
filetype = "toml"
bat_language = "TOML"
anchors = ["[service]"]
[consumers.studio-codeblock]
app = "studio"
engine = "highlight.js"
surface = "codeblock"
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
            (root / "design-system").mkdir()
            (root / "design-system/syntax-cases.toml").write_text(definition)
            (root / "fixture.toml").write_text(SOURCE)
            generated = root / "generated"
            generated.mkdir()
            (generated / "colors.json").write_text(json.dumps(THEME))
            args = SimpleNamespace(review_dir=root / "review", treesitter_site=None, studio_root=root, plugins_dir=None)

            def native(*args, **kwargs):
                payload = {"native": {"version": "10.7.3"}, "width": 112, "ansi_rows": SOURCE.splitlines()}
                args[6].write_text(json.dumps(payload))
                return payload

            def provenance(command, **kwargs):
                return {("git", "rev-parse", "HEAD"): "a" * 40 + "\n", ("git", "status", "--porcelain"): ""}[tuple(command)]

            with patch.object(native_review.subprocess, "check_output", side_effect=provenance), redirect_stdout(StringIO()):
                for available in (True, False):
                    # This controls the component boundary; real compatibility is checked by the native audit.
                    with patch.object(native_review, "studio_capture", side_effect=native if available else
                                      native_review.CaptureUnavailable("checkout unavailable")):
                        report = native_review.run_audit(
                            args, THEME, root=root, generated=generated, capture=None,
                            environment=lambda work, surfaces: {}, render=lambda name, rows: "<svg/>",
                            decode=lambda ansi, **kwargs: specimen())
                    item = report["results"][0]
                    self.assertEqual(item["status"], "pass" if available else "unverified")
                    self.assertEqual(set(item["evidence"]), {"ansi", "grid", "svg", "capture"} if available else set())
                    if available:
                        self.assertEqual(item["version"], "10.7.3")
                    else:
                        self.assertFalse(list(args.review_dir.glob("studio-codeblock-toml.*")))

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
