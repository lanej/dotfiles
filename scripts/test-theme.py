#!/usr/bin/env python3
"""Exercise theme compilation, invalid inputs and native configuration wiring."""

import copy
import importlib.util
import json
import math
import os
import re
import shlex
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import xml.etree.ElementTree as ET
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("theme", ROOT / "scripts/theme.py")
theme = importlib.util.module_from_spec(spec)
spec.loader.exec_module(theme)



def generated_files(directory):
    return {path.relative_to(directory).as_posix(): path
            for path in directory.rglob("*") if path.is_file()}


def write_definition(path, data):
    """Write fixture TOML without introducing a production writer dependency."""
    def encode(value):
        if isinstance(value, dict):
            return "{ " + ", ".join(json.dumps(k) + " = " + encode(v) for k, v in value.items()) + " }"
        if isinstance(value, list):
            return "[" + ", ".join(encode(v) for v in value) + "]"
        if value is None:
            return "false"  # TOML has no null; this is still invalid for a string token.
        return json.dumps(value, ensure_ascii=False)
    path.write_text("".join(json.dumps(k) + " = " + encode(v) + "\n" for k, v in ({"items": data} if isinstance(data, list) else data).items()))


class ThemeTests(unittest.TestCase):
    def test_palette_names_and_lookup(self):
        from theme_palette_variants import oklch
        outputs = theme.compile_theme(theme.SOURCE, "sage")
        colors = json.loads(outputs["colors.json"])
        groups, palette = colors["palette_names"], colors["palette"]
        names = {slot: name for group in groups.values() for slot, name in group.items()}
        self.assertEqual(names.keys(), palette.keys())
        self.assertEqual(len(set(palette.values())), 32)
        self.assertFalse(set(palette.values()) - set(colors["roles"].values()))
        for group in ("Redwood Shade", "Bay Fog"):
            levels = [oklch(palette[slot])[0] for slot in groups[group]]
            self.assertTrue(all(a < b for a, b in zip(levels, levels[1:])), group)
        for slot in palette:
            if slot.endswith(".variant"):
                self.assertEqual(names[slot], "Deep " + names[slot.removesuffix(".variant")])

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "colors.json").write_text(outputs["colors.json"])
            env = {**os.environ, "DOTFILES_THEME_DIR": directory}
            command = [str(ROOT / "bin/dotfiles-theme"), "--color=never", "--palette"]
            for query in ("deep teal", "syntax.number", "#52b096", "teal.variant"):
                result = subprocess.check_output([*command, query], env=env, text=True)
                self.assertRegex(result, r"Deep Teal\s+#52B096\s+teal.variant\s+syntax.number")
                self.assertNotIn("syntax.member", result)
            dusk = subprocess.check_output([*command, "pacific dusk"], env=env, text=True)
            self.assertEqual(dusk.splitlines()[0], "Pacific Dusk")
            self.assertIn("Deep Cyan", dusk)
            self.assertIn("Slate", dusk)
            self.assertNotIn("Deep Teal", dusk)
            listing = subprocess.check_output(command, env=env, text=True)
            self.assertRegex(listing, r"Slate\s+#8EA3BB\s+slate\s+syntax.module")
            self.assertRegex(listing, r"Deep Cyan\s+#44B9CC\s+cyan.variant\s+syntax.function.imported")
            self.assertNotIn("Unassigned", listing)

    def test_palette_names_reject_ambiguity_and_incomplete_groups(self):
        data = theme.read(theme.SOURCE / "themes/sage.toml")
        palette = theme.expand_palette_variants(data)
        for change in (
            lambda groups: groups["Pacific Dusk"].pop("blue"),
            lambda groups: groups["Pacific Dusk"].update(cyan="deep teal"),
            lambda groups: groups["Pacific Dusk"].update(rose="Pink"),
            lambda groups: groups["Pacific Dusk"].update({"cyan.variant": "Ocean"}),
        ):
            altered = copy.deepcopy(data)
            change(altered["palette_names"])
            with self.assertRaisesRegex(ValueError, "palette names"):
                theme.palette_names(altered, palette)

    def test_uniform_sage_palette_companions(self):
        data = theme.read(theme.SOURCE / "themes/sage.toml")
        palette = theme.expand_palette_variants(data)
        families = data["palette_variants"]["families"]
        surfaces = data["palette_variants"]["backgrounds"]
        shared = theme.read(theme.SOURCE / "tokens.toml")["roles"]
        colors, _ = theme.resolve(data, shared)
        self.assertEqual(colors["syntax.variant"], "#A4A5EB")
        self.assertEqual(palette["periwinkle.variant"], "#A4A5EB")
        self.assertEqual(colors["syntax.type"], palette["periwinkle"])
        # Introducing palette companions must not silently recolor any existing
        # semantic role, status, accent, surface, ANSI-derived role or diff.
        before_variants = copy.deepcopy(data)
        before_variants.pop("palette_variants")
        before_variants["roles"]["syntax.variant"] = "$periwinkle"
        before_variants["roles"]["syntax.function.imported"] = "$cyan"
        before_variants["roles"]["syntax.constant"] = "$text"
        before_variants["roles"]["syntax.number"] = "$lavender"
        old_roles, _ = theme.resolve(before_variants, shared)
        self.assertEqual({name: value for name, value in colors.items()
                          if name not in ("syntax.variant", "syntax.number", "syntax.constant", "syntax.function.imported")},
                         {name: value for name, value in old_roles.items()
                          if name not in ("syntax.variant", "syntax.number", "syntax.constant", "syntax.function.imported")})
        self.assertEqual(set(palette), set(data["palette"]) | {f + ".variant" for f in families})
        self.assertEqual(palette, json.loads(theme.compile_theme(theme.SOURCE, "sage")["colors.json"])["palette"])
        for family in families:
            with self.subTest(family=family):
                regular, variant = palette[family], palette[family + ".variant"]
                self.assertNotEqual(regular, variant)
                before = theme.expand_palette_variants.__module__
                self.assertEqual(before, "theme_palette_variants")
                from theme_palette_variants import contrast, oklch
                lightness, chroma, hue = oklch(regular)
                variant_lightness, variant_chroma, variant_hue = oklch(variant)
                delta_hue = (math.degrees(variant_hue - hue) + 180) % 360 - 180
                self.assertLess(variant_lightness, lightness)
                self.assertGreater(variant_chroma, chroma)
                self.assertAlmostEqual(delta_hue, data["palette_variants"]["hue_delta_degrees"], delta=1)
                self.assertGreaterEqual(
                    math.dist((lightness, chroma), (variant_lightness, variant_chroma)), 0.045
                )
                for bg in surfaces:
                    with self.subTest(family=family, background=bg):
                        self.assertGreaterEqual(contrast(variant, palette[bg]), 4.5)

        for mutation in (
            lambda copy_: copy_["palette_variants"]["families"].pop(),
            lambda copy_: copy_["palette_variants"]["families"].append("rose"),
            lambda copy_: copy_["palette_variants"].__setitem__("lightness_delta", 0),
            lambda copy_: copy_["palette_variants"].__setitem__("backgrounds", ["undefined"]),
            lambda copy_: copy_["palette"].__setitem__("periwinkle.variant", "#FFFFFF"),
        ):
            altered = copy.deepcopy(data)
            mutation(altered)
            with self.subTest(mutation=mutation), self.assertRaisesRegex(
                    ValueError, "palette variants"):
                theme.expand_palette_variants(altered)

    def test_semantic_matrix_relationships_and_precedence(self):
        matrix = theme.read(theme.SOURCE / "semantic-matrix.toml")
        shared = theme.read(theme.SOURCE / "tokens.toml")["roles"]
        sage = theme.read(theme.SOURCE / "themes/sage.toml")
        colors, _ = theme.resolve(sage, shared)
        palette = theme.expand_palette_variants(sage)
        report = theme.validate_matrix(matrix, colors, palette, "sage")
        self.assertEqual(len(report["axes"]), 7)
        self.assertEqual({r["id"] for r in report["relations"]},
                         {r["id"] for r in matrix["relations"]})
        self.assertTrue(all(r["supported"] for r in report["relations"]))
        refinements = {r["id"]: r for r in report["relations"]}
        self.assertEqual(refinements["type-to-variant"]["kind"], "refinement")
        self.assertEqual(refinements["type-to-variant"]["from_color"], "#B7BDE3")
        self.assertEqual(refinements["type-to-variant"]["to_color"], "#A4A5EB")
        self.assertEqual(refinements["true-vs-false"]["kind"], "opposition")
        self.assertNotEqual(refinements["true-vs-false"]["from_color"],
                            refinements["true-vs-false"]["to_color"])
        self.assertEqual([x["channel"] for x in report["precedence"]],
                         ["foreground", "background", "marker"])
        self.assertEqual(len(report["role_slots"]), 49)
        self.assertEqual(report["role_slots"]["syntax.module"], "slate")
        self.assertEqual(report["role_slots"]["syntax.function.imported"], "cyan.variant")
        self.assertEqual(report["role_slots"]["syntax.variant"], "periwinkle.variant")
        self.assertEqual(report["role_slots"]["syntax.boolean.true"], "blue")
        self.assertEqual(report["role_slots"]["syntax.boolean.false"], "lavender")
        self.assertEqual(report["neutral_scale"], ["text.strong", "text", "syntax.null",
                                                     "text.muted", "syntax.comment", "text.subtle"])
        self.assertEqual(colors["syntax.null"], "#B2BDB5")
        self.assertEqual(colors["syntax.branch"], "#95B5D3")
        self.assertEqual(colors["syntax.abort"], colors["status.error"])
        self.assertEqual(colors["syntax.constant"], palette["blue.variant"])
        self.assertEqual(colors["syntax.number"], "#52B096")
        self.assertNotEqual(colors["syntax.number"], colors["diagnostic.warning"])
        self.assertNotEqual(colors["syntax.number"], colors["syntax.boolean.false"])
        self.assertNotEqual(colors["syntax.number"], colors["syntax.type"])
        self.assertNotEqual(colors["syntax.number"], colors["syntax.variant"])
        self.assertNotEqual(colors["syntax.branch"], colors["syntax.keyword"])

    def test_shared_treatments_match_independent_native_cases(self):
        matrix = theme.read(theme.SOURCE / "semantic-matrix.toml")
        cases = theme.read(theme.SOURCE / "syntax-cases.toml")["cases"]
        actual = {case["id"]: case["role"] for case in cases}
        groups = matrix["shared_treatments"]
        self.assertTrue(groups)
        for role, names in groups.items():
            self.assertGreaterEqual(len(set(names)), 2)
            for name in names:
                self.assertEqual(actual[name], role, name)

    def test_semantic_matrix_negative_controls(self):
        catalog = theme.read(theme.SOURCE / "semantic-matrix.toml")
        sage = theme.read(theme.SOURCE / "themes/sage.toml")
        shared = theme.read(theme.SOURCE / "tokens.toml")["roles"]
        colors, _ = theme.resolve(sage, shared)
        palette = theme.expand_palette_variants(sage)

        def fails(matrix, roles=colors, pattern="semantic matrix"):
            with self.assertRaisesRegex(ValueError, pattern):
                theme.validate_matrix(matrix, roles, palette, "sage")

        missing = copy.deepcopy(catalog)
        missing["axes"][1]["roles"].remove("syntax.boolean.false")
        fails(missing, pattern="missing=")
        duplicate = copy.deepcopy(catalog)
        duplicate["axes"][1]["roles"].append("syntax.type")
        fails(duplicate, pattern="multiply assigned")
        reversed_lineage = copy.deepcopy(catalog)
        reversed_lineage["relations"][0]["from"] = "syntax.variant"
        reversed_lineage["relations"][0]["to"] = "syntax.type"
        fails(reversed_lineage, pattern="related periwinkle")
        false_is_error = dict(colors, **{"syntax.boolean.false": colors["status.error"]})
        fails(catalog, roles=false_is_error, pattern="conflates truth and outcome")
        common_boolean = dict(colors, **{"syntax.boolean.false": colors["syntax.boolean.true"]})
        fails(catalog, roles=common_boolean, pattern="Oklab")
        broken_alias = dict(colors, **{"syntax.annotation": colors["status.error"]})
        fails(catalog, roles=broken_alias, pattern="identical foreground")
        unexplained = copy.deepcopy(catalog)
        alias = next(r for r in unexplained["relations"] if r["id"] == "variable-to-special")
        alias.pop("reason")
        fails(unexplained, pattern="needs a reason")
        unexplained["relations"].remove(alias)
        fails(unexplained, pattern="undeclared syntax alias")
        # Slot and color agree, but reusing a foreground still needs a decision.
        collision = copy.deepcopy(catalog)
        collision["sage"]["role_slots"]["syntax.comment"] = "text"
        fails(collision, dict(colors, **{"syntax.comment": colors["syntax.variable"]}),
              "undeclared syntax alias")
        wrong_slot = copy.deepcopy(catalog)
        wrong_slot["sage"]["role_slots"]["syntax.boolean.false"] = "rose"
        fails(wrong_slot, pattern="must use palette slot")
        missing_slot = copy.deepcopy(catalog)
        missing_slot["sage"]["role_slots"].pop("syntax.variant")
        fails(missing_slot, pattern="cover every matrix role")
        broken_neutral = copy.deepcopy(catalog)
        broken_neutral["sage"]["neutral_scale"]["roles"].reverse()
        fails(broken_neutral, pattern="neutral scale")
        missing_neutral = copy.deepcopy(catalog)
        missing_neutral["sage"]["neutral_scale"]["roles"].remove("syntax.null")
        fails(missing_neutral, pattern="neutral scale")
        bad_order = copy.deepcopy(catalog)
        bad_order["precedence"][0]["highest_first"].reverse()
        fails(bad_order, pattern="precedence")
        bad_channel = copy.deepcopy(catalog)
        bad_channel["precedence"][1]["channel"] = "foreground"
        fails(bad_channel, pattern="precedence")

    def test_sage_preset_contrast_and_native_outputs(self):
        def linear_srgb(color):
            channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]

        def luminance(color):
            return sum(c * w for c, w in zip(linear_srgb(color), (0.2126, 0.7152, 0.0722)))

        def contrast(a, b):
            low, high = sorted((luminance(a), luminance(b)))
            return (high + 0.05) / (low + 0.05)

        def oklab(color):
            red, green, blue = linear_srgb(color)
            l = (0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue) ** (1 / 3)
            m = (0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue) ** (1 / 3)
            s = (0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue) ** (1 / 3)
            return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
                    1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                    0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)

        separation = theme.read(theme.SOURCE / "native-review-contract.toml")["syntax_literal_separation"]
        minimum_distance = separation["minimum_oklab"]
        for symbols in ("unicode", "ascii"):
            with self.subTest(symbols=symbols):
                outputs = theme.compile_theme(theme.SOURCE, "sage", symbols)
                self.assertEqual(set(outputs), set(generated_files(theme.SOURCE / "generated")))
                self.assertEqual(outputs, theme.compile_theme(theme.SOURCE, "sage", symbols))
                resolved = json.loads(outputs["colors.json"])
                self.assertEqual(resolved["theme"], "sage")
                self.assertEqual(resolved["symbols"], symbols)
                self.assertEqual(len(resolved["ansi"]), 16)
                colors = resolved["roles"]
                self.assertEqual(colors["surface"], "#0D1513")
                self.assertEqual(colors["surface.raised"], "#17231E")
                self.assertEqual(colors["surface.selected"], "#26352D")
                self.assertEqual(colors["accent"], "#ACC8B7")
                self.assertEqual(colors["syntax.keyword"], colors["accent"])
                self.assertEqual(colors["syntax.exit"], "#DDA783")
                for role in ("syntax.variable", "syntax.operator", "syntax.special"):
                    self.assertEqual(colors[role], colors["text"])
                for role, semantic_peer in (("syntax.annotation", "syntax.function"),
                                            ("syntax.lifetime", "syntax.type"),
                                            ("syntax.symbol", "syntax.string"),
                                            ("syntax.interpolation", "syntax.escape")):
                    self.assertEqual(colors[role], colors[semantic_peer])
                # These accents have narrow code meanings; other UI namespaces
                # may legitimately reuse their colors for unrelated reading tasks.
                for accent, expected_roles in (
                    ("syntax.exit", {"syntax.exit"}),
                    ("syntax.escape", {"syntax.escape", "syntax.interpolation"}),
                ):
                    self.assertEqual({role for role in colors if role.startswith("syntax.")
                                      and colors[role] == colors[accent]}, expected_roles)
                self.assertEqual(colors["focus"], "#C4B2D9")
                self.assertEqual(colors["status.error"], "#F18C96")
                self.assertEqual(colors["text.subtle"], "#909F95")
                self.assertEqual(colors["status.off"], colors["text.subtle"])
                self.assertEqual(colors["border"], "#6B8575")
                self.assertEqual(colors["diff.add.emph.bg"], "#2C3A29")
                self.assertEqual(colors["diff.delete.emph.bg"], "#3B2D2D")
                self.assertEqual(colors["diff.add"], colors["status.success"])
                self.assertEqual(colors["diff.delete"], colors["status.error"])
                self.assertEqual(colors["git.file.staged"], colors["status.success"])
                self.assertEqual(colors["git.file.modified"], colors["status.warning"])
                self.assertEqual(colors["git.file.deleted"], colors["status.error"])
                self.assertEqual(colors["tab.active.bg"], colors["focus"])
                self.assertEqual(len({colors[r] for r in ("accent", "focus", "status.success",
                                                          "status.warning", "status.error",
                                                          "status.info", "status.attention")}), 7)
                literal_roles = ("syntax.boolean.true", "syntax.boolean.false", "syntax.null", "syntax.string", "status.error")
                self.assertEqual(len({colors[role] for role in literal_roles}), len(literal_roles))
                for first, second in separation["pairs"]:
                    distance = math.dist(oklab(colors[first]), oklab(colors[second]))
                    self.assertGreaterEqual(distance, minimum_distance,
                                            f"{first} {colors[first]} vs {second} {colors[second]}: "
                                            f"Oklab distance {distance:.4f} below {minimum_distance:.3f}")
                for background in ("surface", "surface.raised", "surface.selected"):
                    for foreground in ("text", "text.strong", "text.muted", "accent",
                                       "accent.secondary", "focus", "status.success",
                                       "status.warning", "status.error", "status.info",
                                       "status.attention", "status.idle",
                                       *(r for r in colors if r.startswith(("syntax.", "markup.")))):
                        with self.subTest(background=background, foreground=foreground):
                            self.assertGreaterEqual(contrast(colors[background], colors[foreground]), 4.5)
                self.assertGreaterEqual(contrast(colors["tab.active.bg"], colors["tab.active.fg"]), 4.5)
                self.assertGreaterEqual(contrast(colors["status.error"], colors["surface"]), 4.5)
                self.assertGreaterEqual(contrast(colors["accent"], colors["surface.selected"]), 3)
                self.assertGreaterEqual(contrast(colors["accent"], colors["text.subtle"]), 1.5)
                self.assertGreater(contrast(colors["text.muted"], colors["text.subtle"]), 1)
                for background in ("surface", "surface.raised", "surface.selected"):
                    self.assertGreaterEqual(contrast(colors["border"], colors[background]), 3)
                for background in ("diff.add.bg", "diff.delete.bg", "diff.change.bg",
                                   "diff.add.emph.bg", "diff.delete.emph.bg"):
                    for foreground in ("text", "status.error", *(r for r in colors if r.startswith(("syntax.", "markup.")))):
                        with self.subTest(diff_background=background, foreground=foreground):
                            self.assertGreaterEqual(contrast(colors[background], colors[foreground]), 4.5)
                for group in theme.read(theme.SOURCE / "semantic-states.toml"):
                    for state in group["states"]:
                        for background in ("surface", "surface.raised", "surface.selected"):
                            with self.subTest(state=state["id"], background=background):
                                self.assertGreaterEqual(contrast(colors[state["role"]], colors[background]), 4.5)

    def test_markdown_roles_and_native_adapter_exports(self):
        import plistlib

        source = theme.SOURCE
        expected = {
            "markup.heading": "#ACC8B7",
            "markup.table.header": "#DDA783",
            "markup.link": "#95B5D3",
            "markup.strong": "#D89DAE",
            "markup.code": "#B7CB91",
            "markup.list": "#E8C88B",
            "markup.quote": "#9CAB9F",
            "markup.link.destination": "#A3B1A7",
        }
        outputs = theme.compile_theme(source, "sage")
        colors = json.loads(outputs["colors.json"])["roles"]
        self.assertEqual({role: colors[role] for role in expected}, expected)
        self.assertEqual(len({colors[role] for role in expected}), len(expected))
        self.assertNotEqual(colors["markup.link"], colors["link"])
        self.assertNotEqual(colors["markup.strong"], colors["status.error"])
        self.assertNotEqual(colors["markup.strong"], colors["text"])
        self.assertEqual(colors["link"], colors["accent"])
        glow = json.loads(outputs["glow.json"])
        for group, role in (("heading", "markup.heading"), ("strong", "markup.strong"),
                            ("link", "markup.link"), ("link_text", "markup.link"),
                            ("code", "markup.code"), ("block_quote", "markup.quote")):
            self.assertEqual(glow[group]["color"], colors[role])
        self.assertTrue(glow["strong"]["bold"])
        self.assertTrue(glow["link"]["underline"])
        self.assertTrue(glow["link_text"]["underline"])
        self.assertEqual(glow["h1"]["color"], colors["markup.heading"])
        self.assertNotIn("background_color", glow["h1"])
        pi = json.loads(outputs["pi.json"])["colors"]
        for token, role in (("mdHeading", "markup.heading"), ("mdLink", "markup.link"),
                            ("mdCode", "markup.code"), ("mdListBullet", "markup.list"),
                            ("mdQuote", "markup.quote"), ("mdLinkUrl", "markup.link.destination")):
            self.assertEqual(pi[token], colors[role])
        self.assertEqual(json.loads(outputs["pi.json"])["vars"]["mdTableHeader"],
                         colors["markup.table.header"])
        for token, role in (("syntaxBooleanTrue", "syntax.boolean.true"),
                            ("syntaxBooleanFalse", "syntax.boolean.false"),
                            ("syntaxAnnotation", "syntax.annotation"),
                            ("syntaxSymbol", "syntax.symbol"),
                            ("syntaxSpecial", "syntax.special"),
                            ("syntaxMember", "syntax.member"),
                            ("syntaxReference", "syntax.variable.reference"),
                            ("syntaxSection", "syntax.section"),
                            ("syntaxEscape", "syntax.escape")):
            self.assertEqual(json.loads(outputs["pi.json"])["vars"][token], colors[role])
        lumis = json.loads(outputs["lumis.json"])["highlights"]
        for scope, style in {
            "markup.heading": {"fg": colors["markup.heading"], "bold": True},
            "markup.heading.markdown": {"fg": colors["markup.table.header"], "bold": True},
            "markup.link": {"fg": colors["markup.link"]},
            "markup.link.label": {"fg": colors["markup.link"], "underline": True},
            "markup.link.url": {"fg": colors["markup.link.destination"], "underline": "none"},
            "markup.strong": {"fg": colors["markup.strong"], "bold": True},
            "markup.italic": {"italic": True},
            "markup.raw": {"fg": colors["markup.code"], "bold": True},
            "markup.list": {"fg": colors["markup.list"]},
            "markup.quote": {"fg": colors["markup.quote"]},
        }.items():
            self.assertEqual(lumis[scope], style)
        for name in ("Dotfiles.tmTheme", "sage-midnight.tmTheme"):
            palette = expected if name == "sage-midnight.tmTheme" else colors
            scopes = {item.get("scope"): item["settings"] for item in
                      plistlib.loads(outputs[name].encode())["settings"]}
            for scope, definition in theme.read(source / "adapters/syntax.toml").items():
                role = definition if isinstance(definition, str) else definition["role"]
                if role.startswith("markup."):
                    self.assertEqual(scopes[scope]["foreground"], palette[role])
                if isinstance(definition, dict) and "font_style" in definition:
                    self.assertEqual(scopes[scope]["fontStyle"], definition["font_style"])
        # Resolve actual generated Neovim groups, including links used by Markview.
        native = outputs["neovim.lua"]
        for group, role in (("@markup.heading", "markup.heading"),
                            ("@markup.strong", "markup.strong"),
                            ("@markup.link", "markup.link"),
                            ("@markup.raw", "markup.code"),
                            ("@markup.list", "markup.list"),
                            ("@markup.quote", "markup.quote"),
                            ("MarkviewInlineCode", "markup.code")):
            self.assertIn(f'["{group}"] = {{\n["fg"] = "{colors[role]}",', native)
        self.assertIn('["MarkviewHyperlink"] = {\n["link"] = "@markup.link",', native)
        self.assertIn('["markdownBold"] = {\n["link"] = "@markup.strong",', native)
        self.assertIn('["@markup.link.label.markdown_inline"] = {\n["link"] = "@markup.link",', native)

    def test_named_sage_themes_use_shared_colors(self):
        import plistlib

        sage = theme.compile_theme(theme.SOURCE, "sage")
        colors = json.loads(sage["colors.json"])["roles"]
        chrome = json.loads(sage["chrome-sage-midnight/manifest.json"])["theme"]["colors"]
        self.assertEqual(chrome["frame"], list(bytes.fromhex(colors["surface"][1:])))
        self.assertEqual(chrome["toolbar"], list(bytes.fromhex(colors["surface.raised"][1:])))
        self.assertEqual(chrome["toolbar_button_icon"], list(bytes.fromhex(colors["accent"][1:])))
        claude = json.loads(sage["sage-midnight.json"])["overrides"]
        codex = plistlib.loads(sage["sage-midnight.tmTheme"].encode())
        scopes = {item.get("scope"): item["settings"] for item in codex["settings"]}
        self.assertEqual(claude["claude"], colors["accent"])
        for change, token, scope in (("add", "diffAdded", "markup.inserted"), ("delete", "diffRemoved", "markup.deleted")):
            self.assertEqual(scopes[scope]["background"], colors[f"diff.{change}.bg"])
            self.assertEqual(claude[token], scopes[scope]["background"])

    def test_named_codex_theme_uses_sage_gutter(self):
        import plistlib

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "design-system"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            sage_path = source / "themes/sage.toml"
            sage = theme.read(sage_path)
            for explicit in (True, False):
                with self.subTest(explicit=explicit):
                    sage["presentation"]["gutter.explicit"] = explicit
                    write_definition(sage_path, sage)
                    outputs = theme.compile_theme(source, "sage")
                    codex = plistlib.loads(outputs["sage-midnight.tmTheme"].encode())
                    settings = codex["settings"][0]["settings"]
                    self.assertEqual("gutter" in settings, explicit)
                    self.assertEqual("gutterForeground" in settings, explicit)

    @unittest.skipUnless(shutil.which("nvim"), "native Neovim is not installed")
    def test_mermaid_theme_changes_refresh_native_image_cache(self):
        with tempfile.TemporaryDirectory(prefix="mermaid theme ") as directory:
            work = Path(directory)
            config = work / "sage-midnight.mermaid.json"
            config.write_text(theme.compile_theme(theme.SOURCE, "sage")[config.name])
            observations, script = work / "options.json", work / "options.lua"
            script.write_text('''
local mermaid = require("mermaid")
local first = mermaid.image_options(vim.env.THEME_TEST_CACHE)
local unchanged = mermaid.image_options(vim.env.THEME_TEST_CACHE)
vim.fn.mkdir(first.cache, "p")
vim.fn.writefile({"retained"}, first.cache .. "/previous.png")
local config = require("dotfiles-theme").mermaid_config()
local theme = vim.json.decode(table.concat(vim.fn.readfile(config), "\\n"))
theme.themeVariables.primaryColor = "#18241F"
vim.fn.writefile({vim.json.encode(theme)}, config)
local changed = mermaid.image_options(vim.env.THEME_TEST_CACHE)
vim.fn.writefile({vim.json.encode({
  first = first, unchanged = unchanged.cache, changed = changed.cache,
  retained = vim.fn.filereadable(first.cache .. "/previous.png") == 1,
})}, vim.env.THEME_TEST_OBSERVATIONS)
vim.cmd.qa()
''')
            result = subprocess.run([
                "nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n",
                "--cmd", "set rtp^=" + str(ROOT / "nvim"), "-l", str(script),
            ], text=True, capture_output=True, timeout=15, env={
                **os.environ, "DOTFILES_THEME_DIR": str(work),
                "THEME_TEST_CACHE": str(work / "custom cache"),
                "THEME_TEST_OBSERVATIONS": str(observations),
            })
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            observed = json.loads(observations.read_text())
            first = observed["first"]
            arguments = first["convert"]["mermaid"]
            self.assertEqual(arguments[arguments.index("-c") + 1], str(config))
            self.assertEqual(arguments[arguments.index("-b") + 1], "transparent")
            self.assertNotIn("-t", arguments)
            self.assertEqual(Path(first["cache"]).parent, work / "custom cache")
            self.assertEqual(first["cache"], observed["unchanged"])
            self.assertNotEqual(first["cache"], observed["changed"])
            self.assertTrue(observed["retained"])

    def test_sage_native_contrast_contract(self):
        """Check actual filled styles, text roles and essential non-text indicators."""
        def luminance(color):
            channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return sum(c * w for c, w in zip(linear, (0.2126, 0.7152, 0.0722)))

        def check(label, fg, bg, minimum=4.5):
            low, high = sorted((luminance(fg), luminance(bg)))
            with self.subTest(pair=label, fg=fg, bg=bg, minimum=minimum):
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), minimum)

        outputs = theme.compile_theme(theme.SOURCE, "sage")
        resolved = json.loads(outputs["colors.json"])
        c = resolved["roles"]
        mermaid = json.loads(outputs["sage-midnight.mermaid.json"])
        self.assertEqual(mermaid["theme"], "base")
        self.assertEqual(mermaid["look"], "classic")
        diagram = mermaid["themeVariables"]
        self.assertTrue(diagram["darkMode"])
        self.assertFalse(diagram["useGradient"])
        self.assertEqual(diagram["dropShadow"], "none")
        self.assertEqual(diagram["background"], c["surface"])
        for label, foreground, background in (
            ("flow node", "primaryTextColor", "primaryColor"),
            ("secondary node", "secondaryTextColor", "secondaryColor"),
            ("tertiary node", "tertiaryTextColor", "tertiaryColor"),
            ("flow group", "titleColor", "clusterBkg"),
            ("edge label", "textColor", "edgeLabelBackground"),
            ("sequence actor", "actorTextColor", "actorBkg"),
            ("sequence message", "signalTextColor", "background"),
            ("sequence loop", "labelTextColor", "labelBoxBkgColor"),
            ("sequence note", "noteTextColor", "noteBkgColor"),
            ("sequence number", "sequenceNumberColor", "signalColor"),
        ):
            check(label, diagram[foreground], diagram[background])
        for foreground, background in (
            ("primaryBorderColor", "primaryColor"),
            ("secondaryBorderColor", "secondaryColor"),
            ("tertiaryBorderColor", "tertiaryColor"),
            ("lineColor", "background"),
            ("arrowheadColor", "background"),
            ("clusterBorder", "clusterBkg"),
            ("actorBorder", "actorBkg"),
            ("actorLineColor", "background"),
            ("signalColor", "background"),
            ("labelBoxBorderColor", "labelBoxBkgColor"),
            ("activationBorderColor", "activationBkgColor"),
            ("noteBorderColor", "noteBkgColor"),
        ):
            check(f"diagram {foreground}", diagram[foreground], diagram[background], 3)
        surfaces = [c[name] for name in ("surface", "surface.raised", "surface.selected")]
        for bg in surfaces:
            check("readable off/trace/metadata", c["status.off"], bg)
            check("inactive frame text", c["frame.inactive.fg"], bg)
            check("required border", c["border"], bg, 3)
            check("selection pointer", c["accent"], bg, 3)
            check("solid selection fill", c["selection.solid.bg"], bg, 3)
            for role, color in c.items():
                if role.startswith("git.file."):
                    check(role, color, bg)
                if role.startswith("diff.") and role.endswith(".dim"):
                    check(role, color, bg, 3)

        preset = theme.read(theme.SOURCE / "themes/sage.toml")
        _, value = theme.resolve(preset, theme.read(theme.SOURCE / "tokens.toml")["roles"])
        check("inverse selection text", c["selection.solid.fg"], c["selection.solid.bg"])
        check("bat gutter text", c["gutter.text"], c["surface"])
        check("bat gutter geometry", c["gutter.border"], c["surface"], 3)
        import plistlib
        settings = plistlib.loads(outputs["Dotfiles.tmTheme"].encode())["settings"][0]["settings"]
        self.assertEqual(settings["gutterForeground"], c["gutter.text"])
        self.assertEqual(settings["gutter"], c["surface"])
        for name, role in (("left", "gutter.border"), ("right", "gutter.border"),
                           ("zero", "gutter.text"), ("minus", "status.error"), ("plus", "status.success")):
            self.assertIn(f'line-numbers-{name}-style = "{c[role]}"', outputs["delta.gitconfig"])
            check("delta gutter " + name, c[role], c["surface"], 3 if name in ("left", "right") else 4.5)
        check("tmux inactive pane title", c["text.on.border"], c["border"])
        self.assertIn(f'#[bg={c["border"]}]#[fg={c["text.on.border"]}]', outputs["tmux.conf"])
        states = theme.expand(theme.read(theme.SOURCE / "adapters/tmux-states.toml"), value)
        for name, style in states.items():
            check("tmux state " + name, style["fg"], style["bg"])
        self.assertEqual(states["failed"]["fg"], c["text.inverse"])
        # Only the active tab label is filled; state markers are separate
        # readable foreground colors on the dark status surface.
        for name, style in states.items():
            marker = style["fg"] if name in ("idle", "dormant") else style["bg"]
            check("tmux compact state marker " + name, marker, c["surface"])
        check("tmux active label", c["tab.active.fg"], c["tab.active.bg"])
        check("tmux active fill", c["tab.active.bg"], c["surface"], 3)
        check("tmux inactive label", c["text.muted"], c["surface"])
        self.assertIn("window-status-separator \"  \"", outputs["tmux.conf"])
        self.assertIn(" #I:#W ", outputs["tmux.conf"])
        self.assertIn("window-status-format", outputs["tmux.conf"])
        self.assertTrue(json.loads(outputs["tokens.json"])["presentation"]["tmux.tabs.compact"]["resolved"])

        glow = json.loads(outputs["glow.json"])
        for label, style in (("Glow h1", glow["h1"]), ("Glow inline code", glow["code"]),
                             ("Glow error", glow["code_block"]["chroma"]["error"])):
            check(label, style["color"], style.get("background_color", c["surface"]))

        kitty = dict(line.split() for line in outputs["kitty.conf"].splitlines() if not line.startswith("#"))
        check("Kitty selection ink", kitty["selection_foreground"], kitty["selection_background"])
        check("Kitty selection fill", kitty["selection_background"], kitty["background"], 3)
        check("Kitty active tab", kitty["active_tab_foreground"], kitty["active_tab_background"])
        check("Kitty inactive tab", kitty["inactive_tab_foreground"], kitty["inactive_tab_background"])

        bottom = tomllib.loads(outputs["bottom.toml"])["styles"]["widgets"]
        selected = bottom["selected_text"]
        self.assertEqual(selected["color"], c["selection.row.fg"])
        self.assertEqual(selected["bg_color"], c["selection.row.bg"])
        self.assertNotEqual(selected["bg_color"], c["selection.solid.bg"])
        self.assertEqual(selected["color"], c["text.strong"])
        check("bottom selected row", selected["color"], selected["bg_color"])
        for surface in ("surface", "surface.raised"):
            check("bottom selected fill on " + surface, selected["bg_color"], c[surface], 3)
        # Keep the selection readable without turning a full-width row into
        # an accent banner. White ink and the text floor bound the fill luminance.
        self.assertLess(luminance(selected["bg_color"]), luminance(c["accent"]))
        neovim = theme.read(theme.SOURCE / "adapters/neovim.toml")
        for name in ("LineNr", "FoldColumn", "SignColumn", "SpecialKey", "Conceal"):
            style = theme.expand(neovim[name], value)
            for bg in surfaces:
                check("Neovim " + name, style["fg"], bg)
        for name in ("Visual", "VisualNOS", "PmenuSel", "QuickFixLine"):
            style = theme.expand({k: v for k, v in neovim[name].items() if k != "component"}, value)
            check("Neovim " + name, style["fg"], style["bg"])
            for bg in surfaces:
                check("Neovim " + name + " fill", style["bg"], bg, 3)
            self.assertIn(f'["{name}"] = ' + theme.lua(style), outputs["neovim.lua"])
        check("Neovim scrollbar thumb", value(neovim["PmenuThumb"]["bg"]),
              value(neovim["PmenuSbar"]["bg"]), 3)

        zellij = theme.read(theme.SOURCE / "adapters/zellij.toml")
        for name in ("text_selected", "list_selected", "table_cell_selected", "ribbon_selected"):
            style = {k: value("@" + role) for k, role in zellij[name].items()}
            for field in ("base", "emphasis_0", "emphasis_1", "emphasis_2", "emphasis_3"):
                check("Zellij " + name + " " + field, style[field], style["background"])
            for bg in surfaces:
                check("Zellij " + name + " fill", style["background"], bg, 3)

        pi = json.loads(outputs["pi.json"])["colors"]
        for bg in (c["surface"], pi["userMessageBg"], pi["selectedBg"]):
            check("Pi thinking off", pi["thinkingOff"], bg)
        check("Pi tool error output", pi["toolOutput"], pi["toolErrorBg"])
        check("Pi tool error status", pi["error"], pi["toolErrorBg"])

        components = resolved["components"]
        for name, style in components.items():
            if name.startswith("statusline.git."):
                check(name, style["fg"], c["statusline.bg"])
        for name in ("statusline.directory", "statusline.model", "statusline.model.context_usage", "tool.output"):
            style = components[name]
            check(name, style["fg"], style["bg"])
        check("inline tool metadata", c["annotation.inlay"], c["tool.output.bg"])
        check("code language label", c["code.language"], c["surface"])
        for role in ("diagnostic.error", "diagnostic.warning"):
            check(role, c[role], c["tool.output.bg"])

    def test_statusline_components_keep_git_counts_distinct(self):
        fields = {
            "branch": ("\uf418", "@", "text.muted"),
            "changed_files": ("\uf4d2", "~", "text.muted"),
            "added_lines": ("\uf457", "+", "diff.add"),
            "removed_lines": ("\uf458", "-", "diff.delete"),
            "untracked_files": ("\uf4d0", "?", "status.warning"),
        }
        for representation in ("unicode", "ascii"):
            with self.subTest(symbols=representation):
                outputs = theme.compile_theme(theme.SOURCE, "sage", representation)
                resolved = json.loads(outputs["colors.json"])
                roles, components = resolved["roles"], resolved["components"]
                for field, (symbol, fallback, color) in fields.items():
                    self.assertEqual(components[f"statusline.git.{field}"], {
                        "symbol": symbol if representation == "unicode" else fallback,
                        "fg": roles[color],
                    })
                self.assertNotEqual(components["statusline.git.untracked_files"],
                                    components["git.file.untracked"])
                self.assertEqual(components["statusline.directory"]["symbol"],
                                 "\uf460" if representation == "unicode" else ">")
                self.assertEqual(components["statusline.directory.linked"]["symbol"],
                                 "\uf482" if representation == "unicode" else "w")
                self.assertEqual(components["statusline.git.pull_request"]["symbol"],
                                 "\uf407" if representation == "unicode" else "P")
                self.assertEqual(components["statusline.model.context_usage"]["symbol"],
                                 "\uf463" if representation == "unicode" else "C")
                pi = json.loads(outputs["pi.json"])
                statusline = json.loads(outputs["studio-statusline.json"])
                for field, component in (("branch", "git.branch"), ("addedLines", "git.added_lines"),
                                         ("directory", "directory"), ("contextUsage", "model.context_usage")):
                    self.assertEqual(statusline[field], components[f"statusline.{component}"]["symbol"])
                self.assertEqual(pi["vars"]["syntaxNull"], roles["syntax.null"])
                self.assertEqual(pi["vars"]["syntaxExit"], roles["syntax.exit"])
                self.assertNotIn("syntaxExit", pi["colors"])
                self.assertEqual(pi["vars"]["footerBg"], "#1C2B23")
                self.assertEqual(pi["vars"]["footerDirectoryBg"], "#35493E")
                self.assertEqual(pi["vars"]["footerModelBg"], "#2A4034")
                self.assertEqual(pi["colors"]["toolSuccessBg"], "#121D18")
                self.assertEqual(pi["colors"]["toolPendingBg"], pi["colors"]["toolSuccessBg"])
                self.assertEqual(pi["colors"]["toolErrorBg"], roles["tool.error.bg"])
                self.assertEqual(components["annotation.inlay"]["fg"], "#B1B1B1")
                self.assertEqual(components["diagnostic.warning"], {
                    "fg": roles["diagnostic.warning"],
                    "symbol": "\uf421" if representation == "unicode" else "!",
                })
                presentation = json.loads(outputs["tokens.json"])["presentation"]
                levels = ("off", "minimal", "low", "medium", "high", "extra_high")
                self.assertEqual(
                    [presentation[f"symbol.model.reasoning.{level}"]["resolved"] for level in levels],
                    ["", *("▁▂▄▆█" if representation == "unicode" else "12345")],
                )

    def test_sage_octicon_git_signs_and_ascii_fallbacks(self):
        for representation, expected in (("unicode", "\uf457\uf459\uf458"), ("ascii", "+~-")):
            with self.subTest(symbols=representation):
                outputs = theme.compile_theme(theme.SOURCE, "sage", representation)
                components = json.loads(outputs["colors.json"])["components"]
                for suffix, glyph in zip(("add", "change", "delete"), expected):
                    unstaged = components[f"git.hunk.{suffix}"]
                    staged = components[f"git.staged_hunk.{suffix}"]
                    compare = components[f"git.branch_hunk.{suffix}"]
                    self.assertEqual(unstaged["symbol"], glyph)
                    self.assertNotEqual(unstaged["fg"], staged["fg"])
                    if representation == "unicode":
                        self.assertNotIn(glyph, (staged["symbol"], compare["symbol"]))
                self.assertEqual(components["git.file.modified"]["symbol"], expected[1])
                self.assertEqual(components["git.file.deleted"]["symbol"], expected[2])
                self.assertEqual(components["git.file.staged"]["symbol"], "")

    def test_shared_state_and_surface_exports_resolve_both_symbol_modes(self):
        for mode, running, branch in (("unicode", "\uf500", "\uf418"), ("ascii", ">", "@")):
            with self.subTest(mode=mode):
                outputs = theme.compile_theme(theme.SOURCE, "sage", mode)
                ui = json.loads(outputs["terminal-ui.json"])
                # Success and authorization describe different events, even in ASCII.
                self.assertEqual(len({ui["states"]["access.approval"], ui["symbols"]["publication.checks_passed"],
                                      ui["symbols"]["publication.merged"]}), 3)
                self.assertEqual(ui["states"]["execution.running"], running)
                self.assertEqual(ui["symbols"]["git.summary.branch"], branch)
                self.assertIn(f'RUNNING: &str = "{running}";', outputs["zellij-states.rs"])
                fullscreen_mark = f'"{ui["symbols"]["ui.fullscreen"]} "'
                self.assertEqual(outputs["zellij-fullscreen.patch"].count(fullscreen_mark), 2)
                self.assertIn(f'animation-charging-0 = {ui["symbols"]["battery.empty"]}', outputs["polybar-modules.ini"])
                eza = json.loads(outputs["eza.yml"].split("\n", 1)[1])
                self.assertEqual(eza["filenames"]["README.md"]["icon"]["glyph"], ui["symbols"]["file.regular"])
                self.assertIn(f'DOTFILES_SSH_SYMBOL={shlex.quote(ui["symbols"]["terminal.ssh"])}', outputs["shell-symbols.sh"])

    def test_macos_window_colors_reach_the_linked_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            tools = work / "bin"
            tools.mkdir()
            for name in ("borders", "yabai"):
                stub = tools / name
                stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*"\n')
                stub.chmod(0o755)
            for config in ("bordersrc", "yabairc"):
                (work / config).symlink_to(ROOT / "yabai" / config)
            env = {**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"]}
            env.pop("DOTFILES_THEME_DIR", None)
            for use_override in (False, True):
                with self.subTest(use_override=use_override):
                    outputs = theme.compile_theme(theme.SOURCE, "sage")
                    colors = json.loads(outputs["colors.json"])["roles"]
                    expected = {role: "0xff" + colors[role][1:].lower()
                                for role in ("focus", "border", "accent.secondary")}
                    if use_override:
                        (work / "macos-window-colors.sh").write_text(outputs["macos-window-colors.sh"])
                        env["DOTFILES_THEME_DIR"] = str(work)
                    borders = subprocess.check_output([str(work / "bordersrc")], env=env, text=True)
                    self.assertEqual(borders.strip(),
                                     f'active_color={expected["focus"]} inactive_color={expected["border"]} width=4.0 style=square')
                    yabai = subprocess.check_output([str(work / "yabairc")], env=env, text=True)
                    self.assertIn(f'-m config insert_feedback_color {expected["accent.secondary"]}', yabai.splitlines())

            missing_theme = subprocess.run(
                [str(work / "yabairc")], env={**env, "DOTFILES_THEME_DIR": str(work / "missing")},
                check=True, capture_output=True, text=True,
            )
            self.assertIn("-m config layout bsp", missing_theme.stdout.splitlines())
            self.assertIn("-m rule --add label=test-browser", missing_theme.stdout)
            self.assertNotIn("insert_feedback_color", missing_theme.stdout)

    def test_atuin_semantic_theme(self):
        adapter = theme.read(theme.SOURCE / "adapters/atuin.toml")
        preset = "sage"
        outputs = theme.compile_theme(theme.SOURCE, preset)
        colors = json.loads(outputs["colors.json"])["roles"]
        native = tomllib.loads(outputs["atuin.toml"])
        self.assertEqual(native["theme"]["name"], "dotfiles")
        self.assertEqual(native["colors"], {name: colors[role] for name, role in adapter.items()})
        config = tomllib.loads((ROOT / "sh/atuin.toml").read_text())
        self.assertEqual(config["theme"]["name"], "dotfiles")
        self.assertTrue(config["auto_sync"])

    @unittest.skipUnless(shutil.which("jq"), "native jq is not installed")
    def test_jq_json_roles_and_color_modes(self):
        from theme_palette_variants import contrast
        from theme_semantic_matrix import distance

        source = '{"name":"studio","enabled":true,"fallback":false,"attempts":3,"reason":null,"depends":[]}'
        outputs = theme.compile_theme(theme.SOURCE, "sage")
        palette = json.loads(outputs["colors.json"])
        with tempfile.TemporaryDirectory(prefix="theme-jq-") as directory:
            shell = Path(directory) / "shell.sh"
            shell.write_text(outputs["shell.sh"])
            env = {**os.environ, "TERM": "xterm-256color"}
            env.pop("NO_COLOR", None)

            def run(*options):
                return subprocess.run(
                    ["sh", "-c", '. "$1"; shift; exec jq "$@"', "fixture", str(shell), *options],
                    input=source, env=env, text=True, capture_output=True, check=True,
                )

            colored = run("-C", ".")
            self.assertEqual(colored.stderr, "")
            plain = run(".")
            self.assertNotIn("\x1b", plain.stdout)
            self.assertEqual(json.loads(plain.stdout), json.loads(source))
            self.assertEqual(run("-M", ".").stdout, plain.stdout)
            self.assertEqual(run("-r", ".name").stdout, "studio\n")
            self.assertEqual(re.sub(r"\x1b\[[0-9;]+m", "", colored.stdout), plain.stdout)

            # Inspect actual jq SGR spans, independently of the adapter's slot order.
            roles = {
                '"name"': "syntax.member", '"studio"': "syntax.string",
                "true": "syntax.boolean.true", "false": "syntax.boolean.false",
                "3": "syntax.number", "null": "syntax.null",
            }
            spans = re.findall(r"\x1b\[([^m]+)m([^\x1b]*)\x1b\[0m", colored.stdout)
            observed = {}
            for sequence, token in spans:
                token = token.strip()
                role = roles.get(token, "syntax.operator" if token in ("{", "}", "[", "]", "[]", ":", ",") else None)
                if not role:
                    continue
                codes = [int(value) for value in sequence.split(";")]
                self.assertEqual(codes[0], 0, "ordinary JSON ink should not be emphasized")
                if len(codes) == 2:
                    code = codes[1]
                    index = code - 30 if code < 90 else code - 90 + 8
                    actual = palette["ansi"][index]
                else:
                    self.assertEqual(codes[:3], [0, 38, 5])
                    index = codes[3]
                    if 16 <= index < 232:
                        rgb = tuple((0, 95, 135, 175, 215, 255)[(index - 16) // divisor % 6]
                                    for divisor in (36, 6, 1))
                    else:
                        self.assertIn(index, range(232, 256))
                        rgb = (8 + 10 * (index - 232),) * 3
                    actual = "#%02X%02X%02X" % rgb
                expected = palette["roles"][role]
                with self.subTest(token=token, role=role):
                    self.assertLessEqual(distance(actual, expected), 0.045)
                    self.assertGreaterEqual(contrast(actual, palette["roles"]["surface"]), 4.5)
                observed[token] = actual
            self.assertTrue(set(roles) | {"{", "}", "[]"} <= observed.keys())
            self.assertEqual(len({observed[token] for token in roles}), len(roles))

    def test_universal_role_schema(self):
        shared = theme.read(theme.SOURCE / "tokens.toml")
        expected = set(shared["roles"]) | set(shared["required_roles"])
        name = "sage"
        data = theme.read(theme.SOURCE / "themes" / f"{name}.toml")
        colors, value = theme.resolve(data, shared["roles"])
        self.assertEqual(set(colors), expected)
        self.assertEqual(value("@text.on.error"), colors["text.on.error"])
        self.assertEqual(theme.render_roles("{{text.on.error}}", colors), colors["text.on.error"])
        with self.assertRaises(KeyError):
            value("@missing")
        with self.assertRaises(KeyError):
            value("@text.on.error|text.strong")

    def test_compiler_rejects_invalid_role_schema(self):
        with tempfile.TemporaryDirectory(prefix="theme-role-schema-") as directory:
            source = Path(directory) / "source"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            path = source / "themes/sage.toml"
            original = theme.read(path)
            for mutation in ("missing", "unknown"):
                data = copy.deepcopy(original)
                if mutation == "missing":
                    del data["roles"]["surface"]
                else:
                    data["roles"]["unregistered.role"] = "@text"
                write_definition(path, data)
                with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "theme role schema mismatch"):
                    theme.compile_theme(source, "sage")

    def test_semantic_state_review_catalog(self):
        groups = theme.read(theme.SOURCE / "semantic-states.toml")
        self.assertEqual([group["id"] for group in groups],
                         ["configuration", "severity", "execution", "health",
                          "interaction", "connectivity", "data", "access"])
        sage = theme.read(theme.SOURCE / "themes/sage.toml")
        shared = theme.read(theme.SOURCE / "tokens.toml")["roles"]
        sage_roles, _ = theme.resolve(sage, shared)
        seen = set()
        for group in groups:
            for state in group["states"]:
                with self.subTest(group=group["id"], state=state["id"]):
                    key = (group["id"], state["id"])
                    self.assertNotIn(key, seen)
                    seen.add(key)
                    self.assertIn(state["role"], sage_roles)
                    self.assertTrue(state["label"] and state["description"] and state["example"])
                    self.assertEqual(len(state["glyph"]), 1)
                    self.assertEqual(len(state["ascii"]), 1)
                    self.assertTrue(32 <= ord(state["ascii"]) <= 126)
        mapping = {(group["id"], state["id"]): state["role"]
                   for group in groups for state in group["states"]}
        self.assertEqual(mapping["configuration", "on"], "accent")
        self.assertEqual(mapping["configuration", "off"], "text.subtle")
        self.assertEqual(mapping["severity", "trace"], "text.subtle")
        self.assertEqual(mapping["severity", "debug"], "text.muted")
        self.assertEqual(mapping["severity", "info"], "status.info")
        self.assertEqual(mapping["severity", "warning"], "status.warning")
        self.assertEqual(mapping["severity", "error"], "status.error")
        self.assertEqual(mapping["execution", "succeeded"], "status.success")
        self.assertEqual(mapping["execution", "input"], "status.attention")
        self.assertEqual(mapping["health", "unknown"], "text.muted")
        self.assertEqual(len(mapping), 39)
        self.assertEqual(mapping["interaction", "focused"], "focus")
        self.assertEqual(mapping["interaction", "selected"], "accent")
        connecting = next(s for g in groups if g["id"] == "connectivity"
                          for s in g["states"] if s["id"] == "connecting")
        self.assertEqual((connecting["glyph"], connecting["ascii"]), ("◐", "~"))
        self.assertEqual(mapping["connectivity", "connected"], "accent.secondary")
        self.assertEqual(mapping["connectivity", "lost"], "status.error")
        self.assertEqual(mapping["data", "missing"], "text.muted")
        self.assertEqual(mapping["data", "stale"], "status.warning")
        self.assertEqual(mapping["access", "approval"], "status.attention")
        self.assertEqual(mapping["access", "approved"], "accent")
        approved = next(s for g in groups if g["id"] == "access"
                        for s in g["states"] if s["id"] == "approved")
        self.assertEqual((approved["glyph"], approved["ascii"]), ("✓", "+"))
        self.assertNotEqual(mapping["access", "approved"], mapping["execution", "succeeded"])
        self.assertEqual(mapping["execution", "retrying"], "status.warning")

    def test_semantic_state_tokens_are_exported_for_every_preset_and_symbol_mode(self):
        groups = theme.read(theme.SOURCE / "semantic-states.toml")
        shared = theme.read(theme.SOURCE / "tokens.toml")["roles"]
        name = "sage"
        preset = theme.read(theme.SOURCE / "themes" / f"{name}.toml")
        colors, _ = theme.resolve(preset, shared)
        for symbols in ("unicode", "ascii"):
            with self.subTest(preset=name, symbols=symbols):
                outputs = theme.compile_theme(theme.SOURCE, name, symbols)
                exported = json.loads(outputs["tokens.json"])["semantic_states"]
                self.assertEqual(len(exported), 39)
                for group in groups:
                    for state in group["states"]:
                        key = group["id"] + "." + state["id"]
                        token = exported[key]
                        role = state["role"]
                        self.assertEqual(token["fg"], colors[role])
                        self.assertEqual(token["color_role"], "@" + role)
                        self.assertEqual(token["symbol"], state["ascii"] if symbols == "ascii" else state["glyph"])
                        self.assertEqual(token.get("octicon"), state.get("octicon"))
                        self.assertEqual(token["bold"], state.get("bold", False))
                        self.assertEqual(token["label"], state["label"])
                        self.assertEqual(token["description"], state["description"])
                self.assertEqual(exported["configuration.off"]["color_role"],
                                 "@text.subtle")

    def test_semantic_state_token_validation_rejects_invalid_declarations(self):
        groups = theme.read(theme.SOURCE / "semantic-states.toml")
        colors, _ = theme.resolve(theme.read(theme.SOURCE / "themes/sage.toml"),
                                  theme.read(theme.SOURCE / "tokens.toml")["roles"])
        duplicate = copy.deepcopy(groups)
        duplicate[0]["states"].append(copy.deepcopy(duplicate[0]["states"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate semantic state"):
            theme.compile_semantic_states(duplicate, colors, "unicode")
        with self.assertRaisesRegex(ValueError, "duplicate semantic family"):
            theme.compile_semantic_states(groups + [groups[0]], colors, "unicode")
        for changes, error in [
            ({"id": "bad.id"}, ValueError),
            ({"role": "missing"}, KeyError),
            ({"fallback_role": "missing"}, ValueError),
            ({"glyph": "wide"}, ValueError),
            ({"octicon": "wide"}, ValueError),
            ({"octicon": "✓"}, ValueError),
            ({"glyph": "界"}, ValueError),
            ({"ascii": "é"}, ValueError),
            ({"bold": "true"}, ValueError),
            ({"label": ""}, ValueError),
        ]:
            bad = copy.deepcopy(groups)
            bad[0]["states"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(error):
                theme.compile_semantic_states(bad, colors, "unicode")

    def test_invalid_definitions(self):
        base = theme.read(theme.SOURCE / "themes/sage.toml")
        for changes in ({"accent": {"ansi": 16}}, {"accent": {"ansi": True}}, {"accent": "@missing"}, {"accent": "@accent"}, {"accent": "#123456"}, {"accent": {"mix": ["@surface", "@text"], "amount": 2}}):
            data = copy.deepcopy(base)
            data["roles"].update(changes)
            with self.subTest(changes=changes), self.assertRaises((KeyError, ValueError)):
                theme.resolve(data, theme.read(theme.SOURCE / "tokens.toml")["roles"])

    def test_deterministic_check_and_no_writes_on_invalid_source(self):
        with tempfile.TemporaryDirectory(prefix="theme-compile-") as directory:
            work = Path(directory)
            source, output = work / "source", work / "output"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            command = ["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output), "--theme", "sage"]
            subprocess.run(command, check=True)
            before = {name: path.read_bytes() for name, path in generated_files(output).items()}
            subprocess.run([*command, "--check"], check=True)
            (output / "kitty.conf").write_text("broken\n")
            result = subprocess.run([*command, "--check"], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((output / "kitty.conf").read_text(), "broken\n")
            subprocess.run(command, check=True)
            self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})
            data = theme.read(source / "themes/sage.toml")
            data["roles"]["accent"] = "@missing"
            write_definition(source / "themes/sage.toml", data)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})

    def test_ansi_cycles_preserve_outputs(self):
        with tempfile.TemporaryDirectory(prefix="theme-ansi-") as directory:
            source, output = Path(directory) / "source", Path(directory) / "output"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            command = ["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output), "--theme", "sage"]
            subprocess.run(command, check=True)
            before = {name: path.read_bytes() for name, path in generated_files(output).items()}
            original = theme.read(source / "themes/sage.toml")
            for slots in ({3: {"ansi": 3}}, {3: {"ansi": 4}, 4: {"ansi": 3}}, {3: "@git.file.modified"}):
                data = copy.deepcopy(original)
                for slot, definition in slots.items():
                    data["ansi"][slot] = definition
                data["roles"]["git.file.modified"] = {"ansi": 3}
                write_definition(source / "themes/sage.toml", data)
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, "cyclic (ANSI slot|role)")
                self.assertNotIn("RecursionError", result.stderr)
                self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})

    def test_selected_preset_has_no_downstream_naming_dependency(self):
        with tempfile.TemporaryDirectory(prefix="theme-preset-") as directory:
            work = Path(directory)
            source, output = work / "source", work / "output"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            original = source / "themes/sage.toml"
            data = theme.read(original)
            data["name"] = "forest"
            data.pop("palette_names")  # Other presets can use bare keys.
            data["palette_variants"]["excluded"] += ["custom_accent", "custom_attention"]
            data["palette"].update(custom_accent="#74B87A", custom_attention="#C3A568")
            data["roles"].update(accent="$custom_accent", **{"status.attention": "$custom_attention"})
            write_definition(source / "themes/forest.toml", data)
            write_definition(source / "config.toml", {"theme": "forest"})
            command = ["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output)]
            subprocess.run(command, check=True)
            subprocess.run([*command, "--check"], check=True)
            self.assertEqual(set(generated_files(output)), set(generated_files(theme.SOURCE / "generated")))
            resolved = json.loads((output / "colors.json").read_text())
            self.assertEqual(resolved["theme"], "forest")
            self.assertEqual(resolved["roles"]["accent"], "#74B87A")
            self.assertEqual(resolved["roles"]["status.attention"], "#C3A568")
            colored = subprocess.check_output([str(ROOT / "bin/dotfiles-theme"), "--color=always"], text=True, env={**os.environ, "DOTFILES_THEME_DIR": str(output)})
            self.assertIn("\x1b[38;2;116;184;122m", colored)
            self.assertIn("\x1b[38;2;195;165;104m", colored)
    def test_ascii_representation_and_validation_preserve_outputs(self):
        with tempfile.TemporaryDirectory(prefix="theme-ascii-") as directory:
            source, output = Path(directory) / "source", Path(directory) / "output"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            command = ["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output)]
            write_definition(source / "config.toml", {"theme": "sage", "symbols": "ascii"})
            subprocess.run(command, check=True)
            catalog = theme.read(output / "tokens.json")
            self.assertEqual(catalog["symbols"], "ascii")
            self.assertEqual(catalog["git_states"]["git.file.modified"]["symbol"], "~")
            self.assertEqual(catalog["git_states"]["git.file.staged"]["symbol"], "")
            self.assertTrue(all(token["resolved"].isascii() and len(token["resolved"]) <= 1 for name, token in catalog["presentation"].items() if name.startswith("symbol.")))
            before = {name: path.read_bytes() for name, path in generated_files(output).items()}
            shared = theme.read(source / "tokens.toml")
            for invalid in (None, "wide", "é", "\n"):
                shared["presentation"]["symbol.git.file.modified"]["ascii"] = invalid
                write_definition(source / "tokens.toml", shared)
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ASCII fallback", result.stderr)
                self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})

    def test_composition_rejects_missing_and_cyclic_references(self):
        with tempfile.TemporaryDirectory(prefix="theme-catalog-") as directory:
            source = Path(directory)
            for catalog in ([{"id": "a", "level": "atom", "composes": ["absent"]}], [{"id": "a", "level": "atom", "composes": ["a"]}]):
                write_definition(source / "catalog.toml", catalog)
                with self.assertRaises((KeyError, ValueError)):
                    theme.validate_catalog(source)

    def test_source_entrypoints_before_runtime_build(self):
        with tempfile.TemporaryDirectory(prefix="theme-entrypoints-") as directory:
            root = Path(directory)
            source, commands = root / "design-system", root / "bin"
            source.mkdir()
            commands.mkdir()
            (commands / "script").write_text("print('fixture')\n")
            (commands / "alias").symlink_to("build/not-yet-built")
            (commands / "directory").mkdir()
            with mock.patch.object(theme, "ROOT", root):
                for name, accepted in (("script", True), ("alias", True), ("missing", False), ("directory", False)):
                    for location in ("catalog", "integration"):
                        paths = ["bin/" + name]
                        write_definition(source / "catalog.toml", [{"id": "fixture", "level": "atom", "sources": paths if location == "catalog" else []}])
                        write_definition(source / "integrations.toml", [{"sources": paths if location == "integration" else []}])
                        with self.subTest(name=name, location=location):
                            if accepted:
                                theme.validate_catalog(source)
                            else:
                                with self.assertRaisesRegex(ValueError, "missing " + location + " source"):
                                    theme.validate_catalog(source)

    def test_presentation_validation_and_failure_preserve_outputs(self):
        with tempfile.TemporaryDirectory(prefix="theme-tokens-") as directory:
            work = Path(directory)
            source, output = work / "source", work / "output"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            command = ["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output), "--theme", "sage"]
            subprocess.run(command, check=True)
            before = {name: path.read_bytes() for name, path in generated_files(output).items()}
            preset = theme.read(source / "themes/sage.toml")
            for override in ({"symbol.separator.section.left": "%Y"}, {"missing": True}, {"emphasis.heading": 1}, {"space.inline": True}, {"space.inline": -1}, {"symbol.git.file.modified": "bad\nline"}, {"emphasis.heading": {"token": "space.inline"}}, {"emphasis.heading": {"token": "emphasis.heading"}}, {"emphasis.heading": {"token": "missing"}}):
                with self.subTest(override=override):
                    write_definition(source / "themes/sage.toml", {**preset, "presentation": override})
                    self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
                    self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})
            write_definition(source / "themes/sage.toml", preset)
            shared = theme.read(source / "tokens.toml")
            shared["presentation"]["space.inline"]["unit"] = "row"
            write_definition(source / "tokens.toml", shared)
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected unit cell", result.stderr)
            self.assertEqual(before, {name: path.read_bytes() for name, path in generated_files(output).items()})

    def test_presentation_alias_types_units_and_empty_symbols(self):
        tokens = theme.Presentation({"a": {"type": "dimension", "unit": "cell", "value": 1}, "b": {"type": "dimension", "unit": "cell", "value": {"token": "a"}}, "empty": {"type": "string", "value": ""}}, {"a": 2})
        self.assertEqual(tokens.reference({"token": "b", "as": "spaces"}, "glow"), "  ")
        self.assertEqual(tokens.get("empty"), "")
        with self.assertRaises(ValueError):
            theme.Presentation({"a": {"type": "dimension", "unit": "pixel", "value": 1}}, {})
        with self.assertRaises(ValueError):
            tokens.reference({"token": "empty", "as": "spaces"}, "glow")

    def test_configuration_links_without_generator_or_applications(self):
        with tempfile.TemporaryDirectory(prefix="theme-config-") as directory:
            home = Path(directory)
            for target in ("shell", "tmux-config", "kitty-config"):
                subprocess.run(["bash", str(ROOT / "scripts/make/config.sh"), target, str(ROOT), str(home), "uv", "Darwin"], check=True, capture_output=True)
            self.assertEqual((home / ".config/dotfiles/theme").resolve(), theme.SOURCE / "generated")
            self.assertEqual((home / ".config/bottom/bottom.toml").resolve(), theme.SOURCE / "generated/bottom.toml")
            self.assertEqual((home / ".config/btop/btop.conf").resolve(), ROOT / "btop/btop.conf")
            self.assertEqual((home / ".config/btop/themes/dotfiles.theme").resolve(), theme.SOURCE / "generated/btop.theme")
            self.assertEqual((home / ".config/atuin/themes/dotfiles.toml").resolve(), theme.SOURCE / "generated/atuin.toml")
            self.assertEqual((home / ".config/eza/theme.yml").resolve(), theme.SOURCE / "generated/eza.yml")
            self.assertTrue((home / ".config/dotfiles/theme/lumis.json").is_file())
            self.assertEqual((home / ".config/glow/theme.json").resolve(), theme.SOURCE / "generated/glow.json")

    def test_linux_theme_links_without_generator_or_applications(self):
        with tempfile.TemporaryDirectory(prefix="theme-linux-config-") as directory:
            home = Path(directory)
            for target in ("X", "bspwm"):
                subprocess.run(["bash", str(ROOT / "scripts/make/config.sh"), target, str(ROOT), str(home), "uv", "Linux"], check=True, capture_output=True)
            for name in (".Xresources", ".Xdefaults"):
                self.assertEqual((home / name).resolve(), theme.SOURCE / "generated/Xresources")
            self.assertEqual((home / ".config/bspwm/bspwmrc").resolve(), ROOT / "bspwm/bspwmrc")
            self.assertEqual((home / ".config/dotfiles/theme/bspwm-colors.sh").resolve(), theme.SOURCE / "generated/bspwm-colors.sh")

    def test_claude_theme_selection_preserves_alternate_profile_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            profile = home / "alternate profile"
            profile.mkdir()
            settings = home / "personal.json"
            settings.write_text('{"theme": "light", "env": {"MY_SETTING": "keep"}}')
            (profile / "settings.json").symlink_to(settings)
            # claude-config installs a Git clean filter. Isolate that write from the checkout.
            git_dir = home / "fixture.git"
            subprocess.run(["git", "init", "-q", "--bare", str(git_dir)], check=True)
            env = dict(os.environ, HOME=str(home), GIT_DIR=str(git_dir), CLAUDE_CONFIG_DIR=str(profile))
            command = ["bash", str(ROOT / "scripts/make/config.sh"), "claude-config", str(ROOT), str(home), "uv", "Linux"]
            subprocess.run(command, env=env, check=True, capture_output=True)
            for config in (home / ".claude", profile):
                self.assertEqual(json.loads((config / "settings.json").read_text())["theme"], "custom:sage-midnight")
                self.assertTrue((config / "themes/sage-midnight.json").is_file())
            self.assertTrue((profile / "settings.json").is_symlink())
            self.assertTrue((profile / "settings.json").samefile(settings))
            self.assertEqual(json.loads(settings.read_text())["env"], {"MY_SETTING": "keep"})
            modified = settings.stat().st_mtime_ns
            subprocess.run(command, env=env, check=True, capture_output=True)
            self.assertEqual(settings.stat().st_mtime_ns, modified)

    @unittest.skipUnless(shutil.which("eza"), "native eza is not installed")
    def test_eza_roles_and_git_states_through_native_consumers(self):
        with tempfile.TemporaryDirectory(prefix="theme-eza-") as directory:
            work = Path(directory)
            source, output, home = work / "source", work / "output", work / "home"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            preset = theme.read(source / "themes/sage.toml")
            preset["roles"]["file.directory"] = "@status.attention"
            preset["roles"]["git.file.modified"] = "@accent.secondary"
            write_definition(source / "themes/sage.toml", preset)
            subprocess.run(["python3", str(ROOT / "scripts/theme.py"), "--source", str(source), "--output-dir", str(output), "--theme", "sage"], check=True)
            configuration = home / ".config/eza"
            configuration.mkdir(parents=True)
            (configuration / "theme.yml").symlink_to(output / "eza.yml")
            repository = work / "project with ' quote"
            repository.mkdir()
            folder = repository / "source files"
            folder.mkdir()
            modified, staged = folder / "modified.txt", folder / "staged.txt"
            modified.write_text("before\n")
            staged.write_text("before\n")
            def git(*args):
                subprocess.run(["git", "-C", str(repository), *args], check=True, capture_output=True)
            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Initial files")
            modified.write_text("after\n")
            staged.write_text("after\n")
            git("add", ".")
            modified.write_text("unstaged\n")
            untracked = folder / "bytes.bin"
            untracked.write_bytes(b"x" * 12288)
            environment = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"), "EZA_CONFIG_DIR": str(configuration), "LS_COLORS": "di=31", "EZA_COLORS": "di=31", "TERM": "xterm-256color"}
            environment.pop("NO_COLOR", None)
            command = ["bash", "-c", """shopt -s expand_aliases; source "$1/sh/alias"; eval 'll --color=always --icons=never "$2"'""", "fixture", str(ROOT), str(untracked)]
            listing = subprocess.check_output(command, text=True, env=environment)
            plain = re.sub(r"\x1b\[[0-9;]*m", "", listing)
            self.assertRegex(plain, r"12,?288")
            preview = subprocess.check_output([str(ROOT / "bin/dotfiles-preview"), "path", "--", str(repository)], text=True, env=environment)
            plain = re.sub(r"\x1b\[[0-9;]*m", "", preview)
            self.assertIn("MM", plain)
            self.assertIn("M-", plain)
            self.assertIn("-N", plain)
            roles = json.loads((output / "colors.json").read_text())["roles"]
            for role in ("file.directory", "git.file.modified"):
                rgb = ";".join(str(component) for component in bytes.fromhex(roles[role][1:]))
                self.assertIn(f"38;2;{rgb}m", preview)
            # WHY: The native letters and index/worktree columns are eza-owned, not glyph tokens.
            self.assertIn("modified.txt", plain)

    def test_fzf_wrapper_keeps_arguments_and_native_exit_status(self):
        with tempfile.TemporaryDirectory(prefix="theme-fzf-") as directory:
            work = Path(directory)
            proxy = work / "fzf"
            proxy.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 130\n')
            proxy.chmod(0o755)
            generated = theme.SOURCE / "generated"
            options = ["--header=A name", "--no-multi"]
            for theme_dir, inherited, expected in [
                (generated, "light", [(generated / "fzf.txt").read_text().strip()]),
                (work, "light", ["--color=light"]),
                (work, "", []),
            ]:
                with self.subTest(theme_dir=theme_dir, inherited=inherited):
                    env = {**os.environ, "PATH": str(work) + os.pathsep + os.environ["PATH"],
                           "DOTFILES_THEME_DIR": str(theme_dir), "DOTFILES_FZF_COLOR": inherited}
                    result = subprocess.run([ROOT / "bin/dotfiles-fzf", *options], env=env, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 130, result.stderr)
                    self.assertEqual(result.stdout.splitlines(), [*expected, *options])

    def test_picker_shell_defaults_preserve_options_and_follow_preset_changes(self):
        with tempfile.TemporaryDirectory(prefix="theme-picker-shell-") as directory:
            work = Path(directory)
            source = work / "source"
            shutil.copytree(theme.SOURCE, source, ignore=shutil.ignore_patterns("generated", "baselines"))
            alternate = theme.read(source / "themes/sage.toml")
            alternate["name"] = "alternate"
            alternate["roles"]["match"] = "@focus"
            write_definition(source / "themes/alternate.toml", alternate)
            generated = {preset: theme.compile_theme(source, preset) for preset in ("sage", "alternate")}
            for preset, outputs in generated.items():
                (work / f"{preset}.sh").write_text(outputs["shell.sh"])
            initial = "--reverse --prompt='Find a command > '"
            script = '''
for preset in sage sage alternate sage; do
    . "$1/$preset.sh"
    printf '%s\n' "$FZF_DEFAULT_OPTS" "$SKIM_DEFAULT_OPTIONS"
done
'''
            output = subprocess.check_output(
                ["sh", "-c", script, "fixture", str(work)], text=True,
                env={**os.environ, "FZF_DEFAULT_OPTS": initial, "SKIM_DEFAULT_OPTIONS": initial})
            observations = output.splitlines()
            for step, preset in enumerate(("sage", "sage", "alternate", "sage")):
                for consumer, offset in (("fzf", 0), ("skim", 1)):
                    options = shlex.split(observations[step * 2 + offset])
                    self.assertEqual(options[:2], shlex.split(initial))
                    self.assertEqual(options[-1], generated[preset][consumer + ".txt"].strip())
                    colors = dict(entry.split(":", 1) for entry in options[-1].split(",")[1:])
                    if consumer == "fzf":
                        resolved = json.loads(generated[preset]["colors.json"])
                        preview = resolved["components"]["preview"]
                        self.assertEqual(colors["preview-fg"], preview["fg"])
                        self.assertEqual(colors["preview-bg"], preview["bg"])
                        self.assertEqual(colors["preview-border"], resolved["roles"]["border"])
                        self.assertEqual(colors["preview-label"], resolved["roles"]["heading"])
                    else:
                        self.assertFalse(any(key.startswith("preview-") for key in colors))
            # Re-sourcing a preset is idempotent; returning to a preset must
            # still make it the last color option, even if it appeared earlier.
            self.assertEqual(observations[:2], observations[2:4])

    def test_native_review_uses_observed_cell_geometry(self):
        from theme_review import render_svg
        theme_data = json.loads(theme.compile_theme(theme.SOURCE, "sage")["colors.json"])
        def cell(data, **styles):
            return {"data": data, "fg": "default", "bg": "default",
                    "bold": False, "italics": False, "reverse": False,
                    "underscore": False, **styles}
        rows = [
            [cell("A\u0301"), cell("界"), cell(""), cell("\ue0b0", fg="acc8b7", bg="c4b2d9"),
             cell("─"), cell("\uf023"), cell(" ", bg="26352d"), cell(" ")],
            [cell(" ") for _ in range(8)],
        ]
        svg = render_svg("geometry", rows, theme_data)
        root = ET.fromstring(svg)
        ns = {"s": "http://www.w3.org/2000/svg"}
        self.assertEqual(root.get("width"), str(7 * 9 + 24))
        self.assertEqual(root.get("height"), str(20 + 24))
        self.assertNotIn("textLength", svg)
        self.assertNotIn("\ue0b0", svg)
        labels = {node.text: node for node in root.findall(".//s:text", ns)}
        self.assertEqual(labels["A\u0301"].get("x"), "16.5")
        self.assertEqual(labels["界"].get("x"), "30")
        self.assertIn('transform="translate(39 12)" fill="#ACC8B7"', svg)
        self.assertIn('aria-label="U+F023"', svg)
        self.assertIn('width="9" height="20" fill="#26352D"', svg)
        full = ET.fromstring(render_svg("full", rows, theme_data, trim=False))
        self.assertEqual(full.get("width"), str(8 * 9 + 24))
        self.assertEqual(full.get("height"), str(2 * 20 + 24))

    @unittest.skipUnless(shutil.which("nvim"), "native Neovim is not installed")
    def test_legacy_syntax_refinements_preserve_neighboring_roles(self):
        fixtures = {
            "json": [(r'{"message": "true null left\nright"}', [("message", "syntax.member"), ("true null left", "syntax.string"), (r"\n", "syntax.escape"), ("right", "syntax.string")])],
            "markdown": [
                ('```bash', []),
                ('printf "ready %s" "$bash_var"', [("ready", "syntax.string"), ("bash_var", "syntax.variable.reference")]),
                ('```', []),
                ('```zsh', []),
                ('emulate -L zsh', [("emulate", "syntax.keyword")]),
                ('printf "ready %s" "${(q)name}"', [("ready", "syntax.string"), ("name", "syntax.variable.reference")]),
                ('```', []),
                ('Plain text ${(q)name}', [("name", "text")]),
            ],
            "toml": [
                ('[service]', [("[", "text"), ("service", "syntax.section"), ("]", "text")]),
                ('["bracket]name"]', [("bracket]name", "syntax.section")]),
                ('"return" = "raise"', [("return", "syntax.member"), ("raise", "syntax.string"), ("=", "text")]),
                ('limits.maximum = true', [("limits", "syntax.member"), (".", "text"), ("maximum", "syntax.member"), ("true", "syntax.boolean.true")]),
                ('literal = "true false return"', [("true false return", "syntax.string")]),
                ('# true return', [("true return", "syntax.comment")]),
            ],
            "yaml": [
                ('service: &defaults', [("service", "syntax.member"), (":", "text"), ("&", "text"), ("defaults", "syntax.variable.reference")]),
                ('  "return": "raise"', [("return", "syntax.member"), ("raise", "syntax.string")]),
                ('  truth: true', [("truth", "syntax.member"), ("true", "syntax.boolean.true")]),
                ('  absent: null', [("null", "syntax.null")]),
                ('  literal: "true false null"', [("true false null", "syntax.string")]),
                ('  plain: true false null', [("true", "syntax.string"), ("false", "syntax.string"), ("null", "syntax.string")]),
                ('  comma: ~, trailing', [("~", "syntax.string"), ("trailing", "syntax.string")]),
                ('  bracket: ~]', [("~", "syntax.string")]),
                ('  brace: ~}', [("~", "syntax.string")]),
                ('  items: [true, false, null, "True"]', [("true", "syntax.boolean.true"), ("false", "syntax.boolean.false"), ("null", "syntax.null"), ("True", "syntax.string")]),
                ('  flow: {empty: ~, enabled: true}', [("~", "syntax.null"), ("true", "syntax.boolean.true")]),
                ('copy: *defaults', [("*", "text"), ("defaults", "syntax.variable.reference")]),
                ('weird: &a*b', [("&", "text"), ("a*b", "syntax.variable.reference")]),
                ('note: |', [("|", "text")]),
                ('  true false null', [("true false null", "syntax.string")]),
                ('# true return', [("true return", "syntax.comment")]),
            ],
            "python": [
                ('def describe(policy: Policy, attempt: int) -> Policy:', [("policy", "syntax.variable"), ("int", "syntax.type")]),
                ('    return policy.remaining(attempt)', [("return", "syntax.exit"), ("policy", "syntax.variable"), ("remaining", "syntax.function"), (".", "text")]),
                ('values = (True, False, None, int, instance.int)', [("True", "syntax.boolean.true"), ("False", "syntax.boolean.false"), ("None", "syntax.null"), ("instance", "syntax.variable")]),
                ('member = instance.int', [("int", "syntax.variable")]),
                ('ok = x is not None and (x in keys or x == y)', [("is", "syntax.keyword"), ("not", "syntax.keyword"), ("and", "syntax.keyword"), ("in", "syntax.keyword"), ("or", "syntax.keyword"), ("==", "syntax.operator")]),
                ('type Pair[T] = tuple[T, T]', [("type", "syntax.keyword"), ("Pair", "syntax.type")]),
                ('if type in [str, bytes] and flags[0] == 1:', [("type", "syntax.type"), ("in", "syntax.keyword")]),
                ('kind = type(value)', [("type", "syntax.type")]),
                ('field = value.type', [("type", "syntax.variable")]),
                ('mapping = {key: Value}', [("Value", "syntax.variable")]),
                ('part = values[lo:Hi]', [("Hi", "syntax.variable")]),
                ('def default(arg={key: Value, other: Another}):', [("Value", "syntax.variable"), ("Another", "syntax.variable")]),
                ('def typed(policy: Policy):', [("Policy", "syntax.type")]),
                ('def qualified(arg: pkg.Policy):', [("Policy", "syntax.type"), (".", "text")]),
                ('def result() -> pkg.Result:', [("Result", "syntax.type"), (".", "text")]),
                ('def expression(arg: choose(value)) -> build(flag):', [("choose", "syntax.function"), ("value", "syntax.variable"), ("build", "syntax.function"), ("flag", "syntax.variable")]),
                ('literal = "True None int return raise remaining()"', [("True None int return raise remaining()", "syntax.string")]),
                ('# True None int return remaining()', [("True None int return remaining()", "syntax.comment")]),
                ('message = f"left {len(policy.delays)} right"', [("left ", "syntax.string"), ("{", "syntax.interpolation"), ("policy", "syntax.variable"), ("}", "syntax.interpolation"), (" right", "syntax.string")]),
            ],
            "typescript": [
                ('const record = { return: "raise", "throw": "return" };', [("raise", "syntax.string"), ("throw", "syntax.member")]),
                ('const flag = true; const missing = null;', [("true", "syntax.boolean.true"), ("null", "syntax.null")]),
                ('function read(policy: Policy, n: number) { return policy.delay(n); }', [("Policy", "syntax.type"), ("number", "syntax.type"), ("return", "syntax.exit"), ("delay", "syntax.function")]),
                ('const literal = "true null return delay()";', [("true null return delay()", "syntax.string")]),
                ('// true null return delay()', [("true null return delay()", "syntax.comment")]),
            ],
        }
        for language, interpreter in (("sh", "bash"), ("zsh", "zsh")):
            fixtures[language] = [
                (f"#!/usr/bin/env {interpreter}", []),
                ('x=$(printf hi)', [("$(", "syntax.interpolation"), (")", "syntax.interpolation")]),
                ("printf '%s' '${name} $(literal)'", [("${name} $(literal)", "syntax.string")]),
                ('printf "%s" "${name}"', [("${name}", "syntax.variable.reference")]),
                ("printf '%s' custom_call", [("custom_call", "text")]),
                ("printf '%s' return", [("return", "!syntax.exit")]),
                ("printf '%s' \\", []),
                ("    return", [("return", "!syntax.exit")]),
                ("printf '%s' \\", []),
                ('custom_call "$@"', [("custom_call", "!syntax.function")]),
            ]
        fixtures["sh"].append(('x=$((1 + 2))', [("$((", "syntax.operator"), ("))", "syntax.operator")]))
        fixtures["zsh"].extend([
            ("function custom_call() { :; }", [("custom_call", "syntax.function"), ("()", "text")]),
            ('flag=${(q)name}', [("name", "syntax.variable.reference")]),
            ("literal='${(q)name}'", [("${(q)name}", "syntax.string")]),
            (r'literal="\${(q)name}"', [("name", "syntax.string")]),
        ])
        with tempfile.TemporaryDirectory(prefix="theme-native-syntax-") as directory:
            work = Path(directory)
            generated = theme.compile_theme(theme.SOURCE, "sage")
            for name in ("neovim.lua", "colors.json"):
                (work / name).write_text(generated[name])
            probes = []
            for language, lines in fixtures.items():
                source = work / ("sample." + language)
                source.write_text("\n".join(line for line, _ in lines) + "\n")
                for row, (line, expected) in enumerate(lines, 1):
                    for token, role in expected:
                        self.assertEqual(line.count(token), 1, (language, line, token))
                        probes.append({"file": str(source), "language": language, "row": row,
                                       "column": line.index(token) + 1, "length": len(token), "role": role})
            (work / "probes.json").write_text(json.dumps(probes))
            (work / "observe.lua").write_text('''
vim.cmd('colorscheme dotfiles')
vim.g.markdown_fenced_languages = require('markdown-fenced-languages')
vim.cmd('syntax on')
local output, current = {}, nil
for _, probe in ipairs(vim.json.decode(table.concat(vim.fn.readfile(vim.env.THEME_TEST_PROBES)))) do
  if current ~= probe.file then
    vim.cmd.edit(probe.file)
    vim.bo.filetype = probe.language
    vim.bo.syntax = probe.language
    vim.cmd('syntax sync fromstart')
    current = probe.file
  end
  local cells = {}
  for column = probe.column, probe.column + probe.length - 1 do
    local group = vim.fn.synIDtrans(vim.fn.synID(probe.row, column, 1))
    local color = vim.fn.synIDattr(group, 'fg#')
    table.insert(cells, {fg = color ~= '' and color or vim.fn.synIDattr(vim.fn.hlID('Normal'), 'fg#'),
      bold = vim.fn.synIDattr(group, 'bold'), italic = vim.fn.synIDattr(group, 'italic'),
      underline = vim.fn.synIDattr(group, 'underline')})
  end
  table.insert(output, cells)
end
vim.fn.writefile({vim.json.encode(output)}, vim.env.THEME_TEST_OBSERVATIONS)
vim.cmd('qa!')
''')
            result = subprocess.run(
                ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n",
                 "--cmd", "set rtp^=" + str(ROOT / "nvim"),
                 "--cmd", "set rtp+=" + str(ROOT / "nvim/after"),
                 "-l", str(work / "observe.lua")], capture_output=True, text=True, timeout=20,
                env={**os.environ, "DOTFILES_THEME_DIR": str(work),
                     "THEME_TEST_PROBES": str(work / "probes.json"),
                     "THEME_TEST_OBSERVATIONS": str(work / "styles.json")})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            colors = json.loads(generated["colors.json"])["roles"]
            actual = json.loads((work / "styles.json").read_text())
            self.assertEqual(len(actual), len(probes))
            for probe, cells in zip(probes, actual):
                with self.subTest(language=probe["language"], row=probe["row"], column=probe["column"]):
                    self.assertEqual(len(cells), probe["length"])
                    for cell in cells:
                        # Negative controls may acquire a more precise native role as the grammar evolves.
                        role = probe["role"]
                        if role.startswith("!"):
                            self.assertNotEqual(cell["fg"].lower(), colors[role[1:]].lower())
                        else:
                            self.assertEqual(cell["fg"].lower(), colors[role].lower())
                        self.assertTrue(all(cell[flag] in ("", "0") for flag in ("bold", "italic", "underline")))

    @unittest.skipUnless(shutil.which("nvim"), "native Neovim is not installed")
    def test_vimscript_on_the_native_grid(self):
        result = subprocess.run(
            ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l", "nvim/tests/vimscript.lua"],
            cwd=ROOT, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("nvim"), "native Neovim is not installed")
    def test_legacy_shell_command_positions_on_the_native_grid(self):
        for mode in ("legacy", "missing-shfmt", "treesitter"):
            with self.subTest(mode=mode):
                if mode == "legacy" and not shutil.which("shfmt"):
                    self.skipTest("shfmt is not installed")
                if mode == "treesitter" and not os.environ.get("THEME_TREESITTER_SITE"):
                    self.skipTest("locked Tree-sitter site was not provided")
                result = subprocess.run(
                    ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n",
                     "--cmd", "set rtp^=" + str(ROOT / "nvim"),
                     "--cmd", "set rtp+=" + str(ROOT / "nvim/after"),
                     "-c", "lua vim.schedule(function() "
                     "local ok, err = xpcall(dofile, debug.traceback, vim.env.THEME_SHELL_TEST); "
                     "if not ok then io.stderr:write(err); vim.cmd('cquit 1') end; vim.cmd('qa!') end)"],
                    text=True, capture_output=True, timeout=20,
                    env={**os.environ, "DOTFILES_THEME_DIR": str(theme.SOURCE / "generated"),
                         "THEME_SHELL_TEST": str(ROOT / "nvim/tests/legacy-shell-commands.lua"),
                         "THEME_SHELL_MODE": mode})
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("nvim"), "native Neovim is not installed")
    def test_legacy_javascript_keeps_ambiguous_exit_words_structural(self):
        lines = [
            "const object = { return() { return 1; }, throw() { throw new Error(); } };",
            "class Policy { return /* method */ () { return (1); } throw = () => {}; }",
            "class Iterator { return; }",
            "function end() { return; }",
            "const record = { return: 1, throw: 2 };",
            "object . return();",
        ]
        positions = [[row, match.start() + 1] for row, line in enumerate(lines, 1)
                     for match in re.finditer(r"\b(?:return|throw)\b", line)]
        with tempfile.TemporaryDirectory(prefix="theme-javascript-") as directory:
            work = Path(directory)
            source, observations, script = work / "scope.js", work / "styles.json", work / "scope.lua"
            source.write_text("\n".join(lines) + "\n")
            script.write_text('''
local styles = {}
for _, position in ipairs(vim.json.decode(vim.env.THEME_TEST_POSITIONS)) do
  local group = vim.fn.synIDtrans(vim.fn.synID(position[1], position[2], 1))
  table.insert(styles, vim.fn.synIDattr(group, "fg#"))
end
vim.fn.writefile({vim.json.encode(styles)}, vim.env.THEME_TEST_OBSERVATIONS)
vim.cmd.qa()
''')
            command = ["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n",
                       "--cmd", "set rtp^=" + str(ROOT / "nvim"),
                       "--cmd", "set rtp+=" + str(ROOT / "nvim/after"),
                       "-c", "colorscheme dotfiles", "-c", "syntax on",
                       "-c", "set filetype=javascript", str(source),
                       "-c", "luafile " + str(script)]
            result = subprocess.run(command, text=True, capture_output=True, timeout=15,
                                    env={**os.environ, "DOTFILES_THEME_DIR": str(theme.SOURCE / "generated"),
                                         "THEME_TEST_POSITIONS": json.dumps(positions),
                                         "THEME_TEST_OBSERVATIONS": str(observations)})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            colors = json.loads((theme.SOURCE / "generated/colors.json").read_text())["roles"]
            actual = json.loads(observations.read_text())
            self.assertEqual(len(actual), len(positions))
            for position, color in zip(positions, actual):
                with self.subTest(line=lines[position[0] - 1], column=position[1]):
                    self.assertEqual(color.lower(), colors["syntax.keyword"].lower())

    def test_terminal_color_queries_across_split_reads(self):
        from theme_review import TerminalColorQueries
        query = TerminalColorQueries({"roles": {"text": "#D7DFD9", "surface": "#0D1513"}})
        self.assertEqual(query.feed(b"hello\x1b]1"), [])
        self.assertEqual(query.feed(b"1;?\x1b"), [])
        self.assertEqual(query.feed(b"\\"), [b"\x1b]11;rgb:0d0d/1515/1313\x1b\\"])
        self.assertEqual(query.feed(b"\x1b]10;?\x07"), [b"\x1b]10;rgb:d7d7/dfdf/d9d9\x07"])
        self.assertEqual(query.feed(b"\x1b]11;?\x07\x1b["), [b"\x1b]11;rgb:0d0d/1515/1313\x07"])
        self.assertEqual(query.feed(b"5"), [])
        self.assertEqual(query.feed(b"n"), [b"\x1b[0n"])
        self.assertEqual(query.feed(b"\x1b[5n\x1b]11;?\x07"), [b"\x1b[0n", b"\x1b]11;rgb:0d0d/1515/1313\x07"])
        self.assertEqual(query.feed(b"ordinary text"), [])

    def test_review_metadata_filter_preserves_hyperlink_labels(self):
        from theme_review import TerminalMetadata
        stream = TerminalMetadata()
        parts = [
            "before \x1b]8;;file:///tmp/service",
            ".lua\x1b",
            "\\service.lua\x1b]8;;\x07 after",
            "\x1bPignored",
            "\x1b\\\x1b[31mred\x1b[0m",
        ]
        self.assertEqual("".join(stream.feed(part) for part in parts),
                         "before service.lua after\x1b[31mred\x1b[0m")
        self.assertEqual(stream.pending, "")

    def test_sage_retains_explicit_delta_markers(self):
        sage = theme.compile_theme(theme.SOURCE, "sage")
        self.assertIn("keep-plus-minus-markers = true", sage["delta.gitconfig"])
        with tempfile.TemporaryDirectory() as directory:
            for name in ("colors.json", "tokens.json"):
                (Path(directory) / name).write_text(sage[name])
            env = {**os.environ, "DOTFILES_THEME_DIR": directory}
            command = [str(ROOT / "bin/dotfiles-theme"), "--catalog"]
            plain = subprocess.check_output([*command, "--color=never"], env=env, text=True)
            self.assertNotIn("\x1b", plain)
            self.assertIn("◐ CONNECTING", plain)
            self.assertIn("✓ APPROVED", plain)
            octicons = subprocess.check_output([*command, "--octicons", "--color=never"], env=env, text=True)
            self.assertIn("\uf510 APPROVED", octicons)
            self.assertIn("\uf46f DEBUG", octicons)
            ascii_tokens = theme.compile_theme(theme.SOURCE, "sage", "ascii")["tokens.json"]
            (Path(directory) / "tokens.json").write_text(ascii_tokens)
            ascii_catalog = subprocess.check_output([*command, "--octicons", "--color=never"], env=env, text=True)
            self.assertIn("+ APPROVED", ascii_catalog)
            self.assertNotIn("\uf510", ascii_catalog)
            (Path(directory) / "tokens.json").write_text(sage["tokens.json"])
            colored = subprocess.check_output([*command, "--color=always"], env=env, text=True)
            self.assertIn("\x1b[38;2;172;200;183m✓ APPROVED", colored)

    def test_cli_preserves_meaning_without_color(self):
        command = [str(ROOT / "bin/dotfiles-theme")]
        env = {key: value for key, value in os.environ.items() if key != "DOTFILES_THEME_DIR"}
        plain = subprocess.check_output(command, text=True, env={**env, "NO_COLOR": "1"})
        self.assertNotIn("\x1b", plain)
        self.assertIn("ERROR    Failed", plain)
        self.assertIn("UNKNOWN  No observation", plain)
        colored = subprocess.check_output([*command, "--color=always"], text=True, env=env)
        self.assertIn("\x1b[38;2;241;140;150mERROR", colored)


if __name__ == "__main__":
    unittest.main()
