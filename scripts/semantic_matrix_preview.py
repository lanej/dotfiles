"""Render the authored semantic matrix, not fabricated editor pixels.

Only native captures may claim how text actually appears in an application.
This illustration uses the compiled, validated Sage roles for a design review.
"""
from html import escape
import math


def render_matrix_svg(report, roles):
    relations = report["relations"]
    precedence = report["precedence"]
    neutral = report["neutral_scale"]
    width, margin, gap, col_width, row_height = 1200, 26, 16, 566, 82
    nrows = math.ceil(len(relations) / 2)
    neutral_y = 114 + nrows * (row_height + 10) + 8
    lanes_y = neutral_y + 118
    height = lanes_y + len(precedence) * 83 + 35
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Sage Midnight semantic '
        'relationships and precedence, a compiled design contract">',
        f'<rect width="{width}" height="{height}" rx="15" fill="#0D1513"/>',
        '<text x="26" y="39" fill="#EEF1EE" font-size="25" font-family="sans-serif" '
        'font-weight="600">Sage Midnight · semantic relationship matrix</text>',
        '<text x="26" y="66" fill="#A3B1A7" font-size="14" font-family="sans-serif">'
        'Relationships have different color rules: refinement ≠ opposition ≠ severity</text>',
        f'<text x="26" y="91" fill="#8FB9A8" font-size="12" font-family="monospace">'
        f'{len(report["axes"])} dimensions  ·  {len(report["role_slots"])} matrix roles  ·  '
        f'{len(relations)} relations  ·  {len(precedence)} precedence channels</text>',
    ]
    for i, relation in enumerate(relations):
        x = margin + (i % 2) * (col_width + gap)
        y = 114 + (i // 2) * (row_height + 10)
        before, after = relation["from"], relation["to"]
        left, right = roles[before], roles[after]
        mark = "↔" if relation["kind"] == "opposition" else "→"
        parts.extend([
            f'<rect x="{x}" y="{y}" width="{col_width}" height="{row_height}" rx="8" '
            'fill="#17231E" stroke="#3C4D44"/>',
            f'<text x="{x+14}" y="{y+20}" fill="#ACC8B7" font-size="12" '
            f'font-family="sans-serif">{escape(relation["kind"].upper())}</text>',
            f'<text x="{x+125}" y="{y+20}" fill="#EEF1EE" font-size="13" '
            f'font-family="sans-serif">{escape(relation["id"].replace("-", " "))}</text>',
            f'<rect x="{x+14}" y="{y+34}" width="16" height="17" rx="2" fill="{left}"/>',
            f'<text x="{x+39}" y="{y+48}" fill="#D7DFD9" font-size="12" '
            f'font-family="monospace">{escape(before)}</text>',
            f'<text x="{x+263}" y="{y+48}" fill="#A3B1A7" font-size="17" '
            f'font-family="sans-serif">{mark}</text>',
            f'<rect x="{x+290}" y="{y+34}" width="16" height="17" rx="2" fill="{right}"/>',
            f'<text x="{x+315}" y="{y+48}" fill="#D7DFD9" font-size="12" '
            f'font-family="monospace">{escape(after)}</text>',
            f'<text x="{x+14}" y="{y+69}" fill="#909F95" font-size="11" '
            f'font-family="monospace">Oklab Δ {relation["oklab_distance"]:.4f}'
            f' · {"supported" if relation["supported"] else "fallback"}</text>',
        ])
    parts.append(f'<text x="{margin}" y="{neutral_y + 15}" fill="#EEF1EE" '
                 f'font-size="17" font-family="sans-serif" font-weight="600">'
                 'Neutral / grayscale reading hierarchy</text>')
    for i, role in enumerate(neutral):
        x, y = margin + i * 192, neutral_y + 28
        ink = roles[role]
        parts.extend([
            f'<rect x="{x}" y="{y}" width="182" height="67" rx="6" fill="#17231E" stroke="#3C4D44"/>',
            f'<rect x="{x+10}" y="{y+12}" width="18" height="18" rx="3" fill="{ink}"/>',
            f'<text x="{x+36}" y="{y+25}" fill="#D7DFD9" font-family="monospace" '
            f'font-size="11">{escape(role)}</text>',
            f'<text x="{x+10}" y="{y+51}" fill="#A3B1A7" font-family="monospace" '
            f'font-size="12">{ink}</text>',
        ])
    parts.append(f'<text x="{margin}" y="{lanes_y - 14}" fill="#EEF1EE" '
                 f'font-size="17" font-family="sans-serif" font-weight="600">'
                 'Presentation precedence · highest first</text>')
    for i, lane in enumerate(precedence):
        y = lanes_y + i * 83
        layers = "   ›   ".join(lane["highest_first"])
        parts.extend([
            f'<rect x="{margin}" y="{y}" width="1148" height="75" rx="7" '
            'fill="#17231E" stroke="#3C4D44"/>',
            f'<text x="{margin+14}" y="{y+22}" fill="#ACC8B7" '
            f'font-family="sans-serif" font-size="13" font-weight="600">'
            f'{escape(lane["channel"].upper())}</text>',
            f'<text x="{margin+160}" y="{y+22}" fill="#D7DFD9" font-size="13" '
            f'font-family="monospace">{escape(layers)}</text>',
            f'<text x="{margin+14}" y="{y+51}" fill="#A3B1A7" font-size="12" '
            f'font-family="sans-serif">{escape(lane["reason"])}</text>',
        ])
    parts.append(f'<text x="{margin}" y="{height-12}" fill="#A3B1A7" '
                 'font-family="sans-serif" font-size="12">Validated design policy '
                 '— not a screenshot or proof of native renderer priority</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
