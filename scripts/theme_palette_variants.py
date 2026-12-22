"""Uniform perceptual companion tones for Sage Midnight's chromatic palette.

The authored base colors remain authoritative. Each companion uses the same
OKLCH delta, with only a contrast-floor correction when necessary. No variant
implies a semantic state; semantic roles must opt into one explicitly.
"""
import math
import re

WEIGHTS = (0.2126, 0.7152, 0.0722)


def palette_names(theme, palette):
    """Keep display names separate from lookup keys and semantic roles."""
    if "palette_names" not in theme:
        return {}
    if not isinstance(theme["palette_names"], dict):
        raise ValueError("palette names: expected groups of base colors")
    groups = {}
    slots, names = set(), set()
    for group, bases in theme["palette_names"].items():
        if not group.strip() or not isinstance(bases, dict) or not bases:
            raise ValueError(f"palette names: invalid group {group!r}")
        entries = groups[group] = {}
        for slot, name in bases.items():
            if slot not in theme["palette"] or slot in slots:
                raise ValueError(f"palette names: unknown or repeated base {slot!r}")
            if not isinstance(name, str) or not name or not name.isprintable() or name != " ".join(name.split()):
                raise ValueError(f"palette names: invalid name for {slot}")
            entries[slot] = name
            if slot + ".variant" in palette:
                entries[slot + ".variant"] = "Deep " + name
        for slot, name in entries.items():
            if name.casefold() in names:
                raise ValueError(f"palette names: ambiguous name {name!r}")
            names.add(name.casefold())
            slots.add(slot)
    if missing := set(palette) - slots:
        raise ValueError(f"palette names: missing {sorted(missing)}")
    return groups


def linear(channel):
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def gamma(channel):
    return 12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055


def luminance(color):
    return sum(w * linear(int(color[i:i + 2], 16) / 255)
               for w, i in zip(WEIGHTS, (1, 3, 5)))


def contrast(first, second):
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def oklch(color):
    red, green, blue = (linear(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5))
    l = (0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue) ** (1 / 3)
    m = (0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue) ** (1 / 3)
    s = (0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue) ** (1 / 3)
    lightness = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return lightness, math.hypot(a, b), math.atan2(b, a)


def from_oklch(lightness, chroma, hue):
    a, b = chroma * math.cos(hue), chroma * math.sin(hue)
    l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    channels = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )
    if any(not 0 <= channel <= 1 for channel in channels):
        return None
    return "#" + "".join(f"{round(gamma(channel) * 255):02X}" for channel in channels)


def expand_palette_variants(theme):
    """Return all base colors plus coherent '<family>.variant' companions."""
    palette = dict(theme["palette"])
    spec = theme.get("palette_variants")
    if not palette or any(not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)
                          for color in palette.values()):
        raise ValueError("palette values must be #RRGGBB colors")
    if spec is None:
        return palette
    expected_keys = {"families", "excluded", "lightness_delta", "chroma_delta",
                     "hue_delta_degrees", "minimum_text_contrast", "backgrounds"}
    if set(spec) != expected_keys:
        raise ValueError("palette variants: incomplete or unknown scheme fields")
    families, excluded = spec["families"], spec["excluded"]
    if (not isinstance(families, list) or not families or not isinstance(excluded, list)
            or any(not isinstance(name, str) or not name for name in families + excluded)
            or len(set(families + excluded)) != len(families + excluded)
            or set(families + excluded) != set(palette)):
        raise ValueError("palette variants: every base color must be a family or an explicit exclusion")
    if any("." in name for name in palette):
        raise ValueError("palette variants: derived keys may not be authored directly")
    d_l = spec["lightness_delta"]
    d_c = spec["chroma_delta"]
    d_h = spec["hue_delta_degrees"]
    threshold = spec["minimum_text_contrast"]
    if (any(type(v) not in (int, float) or not math.isfinite(v)
            for v in (d_l, d_c, d_h, threshold))
            or not -0.12 <= d_l < 0 or not 0 < d_c <= 0.08
            or not -12 <= d_h <= 12 or not 4.5 <= threshold <= 7):
        raise ValueError("palette variants: invalid perceptual recipe or text contrast floor")
    backgrounds = spec["backgrounds"]
    if (not isinstance(backgrounds, list) or not backgrounds
            or any(bg not in excluded for bg in backgrounds)
            or any(bg not in palette for bg in backgrounds)):
        raise ValueError("palette variants: backgrounds must reference excluded surfaces")
    for family in families:
        lightness, chroma, hue = oklch(palette[family])
        chroma += d_c
        hue += math.radians(d_h)
        # Correct the perceptual lightness only when a dark surface would cause
        # a companion to violate the 4.5:1 text floor (currently rose).
        for step in range(101):
            next_lightness = lightness + d_l + step * 0.0005
            companion = from_oklch(next_lightness, chroma, hue)
            if companion and all(contrast(companion, palette[bg]) >= threshold for bg in backgrounds):
                break
        else:
            raise ValueError(f"palette variants: {family} cannot satisfy gamut and contrast constraints")
        if math.dist(oklch(palette[family])[:2], oklch(companion)[:2]) < 0.045:
            raise ValueError(f"palette variants: {family} companion is not perceptually distinct")
        palette[family + ".variant"] = companion
    return palette
