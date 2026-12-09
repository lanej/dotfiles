"""Exact, renderer-independent palette swatches for GitHub Markdown summaries.

GitHub Actions logs cannot display arbitrary RGB paint. The job summary and PR
can render these small PNGs, published from SVGs generated from compiled colors.
"""
import re

HEX = re.compile(r"#[0-9A-Fa-f]{6}\\Z")


def canonical_color(color):
    if not isinstance(color, str) or not HEX.fullmatch(color):
        raise ValueError(f"invalid swatch color: {color!r}")
    return color.upper()


def swatch_filename(color):
    return f"swatch-{canonical_color(color)[1:].lower()}.png"


def swatch_svg(color):
    color = canonical_color(color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="42" height="22" '
        'viewBox="0 0 42 22" role="img" '
        f'aria-label="Color {color}">'
        '<rect width="42" height="22" rx="5" fill="#17231E"/>'
        f'<rect x="2" y="2" width="38" height="18" rx="3" fill="{color}"/>'
        '</svg>\\n'
    )


def markdown_color(color, preview_base=None):
    color = canonical_color(color)
    code = f"`{color}`"
    if not preview_base:
        return code
    base = preview_base.rstrip("/")
    return f"![{color} swatch]({base}/{swatch_filename(color)}) {code}"
