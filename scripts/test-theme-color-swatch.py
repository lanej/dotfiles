#!/usr/bin/env python3
"""RGB swatch contracts for GitHub Actions summaries and PR previews."""
import unittest

from theme_color_swatch import canonical_color, markdown_color, swatch_filename, swatch_svg


class SwatchTests(unittest.TestCase):
    def test_accurate_srgb_fill_and_dark_frame(self):
        art = swatch_svg("#DDB448")
        self.assertIn('fill="#DDB448"', art)
        self.assertIn('fill="#17231E"', art)
        self.assertIn('aria-label="Color #DDB448"', art)
        self.assertEqual(art.count('fill="#DDB448"'), 1)
        self.assertEqual(swatch_filename("#DDB448"), "swatch-ddb448.png")

    def test_summary_renders_both_image_and_hex_code(self):
        preview = "https://raw.githubusercontent.com/lanej/dotfiles/theme-pr-previews/pr/547/abc"
        label = markdown_color("#dDb448", preview)
        self.assertIn("swatch-ddb448.png", label)
        self.assertIn("![#DDB448 swatch]", label)
        self.assertIn(chr(96) + "#DDB448" + chr(96), label)

    def test_plain_log_fallback_stays_copyable(self):
        self.assertEqual(markdown_color("#ddb448"), chr(96) + "#DDB448" + chr(96))
        self.assertEqual(canonical_color("#aBcDef"), "#ABCDEF")

    def test_non_rgb_and_markup_are_rejected(self):
        for bad in ("red", "#12345", "#1234567", "#123456);script", None):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                swatch_svg(bad)


if __name__ == "__main__":
    unittest.main()
