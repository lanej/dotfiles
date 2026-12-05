"""Render single-line picker metadata with the active theme's semantic roles."""

import json
import os
from pathlib import Path
import re
import unicodedata


def theme_directory():
    return Path(os.environ.get(
        "DOTFILES_THEME_DIR",
        str(Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "dotfiles/theme"),
    )).resolve()


def read_colors():
    try:
        return json.loads((theme_directory() / "colors.json").read_text())["roles"]
    except (OSError, ValueError, KeyError):
        return {}


def safe(text):
    # Keep terminal controls in filenames, arguments and external metadata inert.
    return "".join(char if char.isprintable() else repr(char)[1:-1] for char in text)


def cell_width(text):
    return sum(0 if unicodedata.combining(char) else
               2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def pad_cells(text, width):
    return text + " " * max(0, width - cell_width(text))


def preview_columns():
    value = os.environ.get("FZF_PREVIEW_COLUMNS", "")
    return max(1, int(value)) if value.isascii() and value.isdigit() else 80


def pack_fields(*fields):
    """Keep each label with its value and fit related fields on the same line."""
    width = preview_columns()
    lines, line, used = [], [], 0
    for field in filter(None, fields):
        # Field values have been escaped by painter; only its SGR sequences remain.
        size = cell_width(re.sub(r"\x1b\[[0-9;]*m", "", field))
        if line and used + 2 + size > width:
            lines.append("  ".join(line))
            line, used = [], 0
        used += (2 if line else 0) + size
        line.append(field)
    if line:
        lines.append("  ".join(line))
    return "\n".join(lines)


def painter():
    colors = read_colors() if os.environ.get("DOTFILES_PREVIEW_COLOR") == "always" else {}

    def paint(text, role="text", bold=False):
        text = safe(text)
        color = colors.get(role, "")
        if not text or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            return text
        red, green, blue = bytes.fromhex(color[1:])
        return f"\033[{('1;' if bold else '')}38;2;{red};{green};{blue}m{text}\033[0m"

    return paint
