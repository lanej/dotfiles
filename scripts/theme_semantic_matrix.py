"""Validate a semantic relationship matrix independently of palette assignments.

Relationships are not all hue transformations. Refinements can share a
spectral family, polarity uses distinguishable endpoints, aliases share ink,
and observed failure/diagnostics never inherit a code symbol's semantics.
The documented precedence is a policy for host adapters, not invented runtime
support in renderers that do not expose independent layers.
"""
import math
from itertools import combinations

from theme_palette_variants import oklch, contrast, luminance

KINDS = {"refinement", "opposition", "distinction", "effect", "alias", "progression"}
CHANNELS = {"foreground", "background", "marker"}
PRECEDENCE = {
    "foreground": ["selection", "diagnostic", "semantic-state", "syntax", "text"],
    "background": ["selection", "diff", "surface"],
    "marker": ["diagnostic", "state", "decoration"],
}
EXTRA_ROLES = {"accent", "accent.secondary", "focus", "match",
               "selection.content.fg", "selection.row.fg"}


def distance(a, b):
    left, right = oklch(a), oklch(b)
    return math.dist((left[0], left[1] * math.cos(left[2]), left[1] * math.sin(left[2])),
                     (right[0], right[1] * math.cos(right[2]), right[1] * math.sin(right[2])))


def hue_delta(a, b):
    first, second = oklch(a)[2], oklch(b)[2]
    return abs((math.degrees(second - first) + 180) % 360 - 180)


def validate_matrix(matrix, roles, palette, preset):
    """Return a report; reject incorrect Sage semantics and invalid matrices."""
    if matrix.get("version") != 1:
        raise ValueError("semantic matrix: expected version 1")
    axes = matrix.get("axes")
    relations = matrix.get("relations")
    precedence = matrix.get("precedence")
    if (not isinstance(axes, list) or not axes or not isinstance(relations, list)
            or not relations or not isinstance(precedence, list)):
        raise ValueError("semantic matrix: missing axes, relations or precedence")

    coverage = {}
    axis_names = set()
    for axis in axes:
        name, members = axis.get("id"), axis.get("roles")
        if (not isinstance(name, str) or not name or name in axis_names
                or not isinstance(axis.get("title"), str) or not axis["title"]
                or not isinstance(axis.get("description"), str) or not axis["description"]
                or not isinstance(members, list) or not members or
                len(members) != len(set(members))):
            raise ValueError(f"semantic matrix: invalid axis {name!r}")
        axis_names.add(name)
        for role in members:
            if role not in roles or role in coverage:
                raise ValueError(f"semantic matrix: unknown or multiply assigned role {role}")
            coverage[role] = name
    expected = {r for r in roles if r.startswith(("syntax.", "status.", "markup."))} | EXTRA_ROLES
    if set(coverage) != expected:
        raise ValueError(f"semantic matrix: missing={sorted(expected-set(coverage))}, "
                         f"unexpected={sorted(set(coverage)-expected)}")

    # Only syntax roles compete in the same code span. Palette reuse across
    # unrelated surfaces (for example, selection and prose) is independent.
    syntax = {role for role in coverage if role.startswith("syntax.")}
    groups = {role: {role} for role in syntax}
    seen_relations = set()
    resolved = []
    for relation in relations:
        name, kind = relation.get("id"), relation.get("kind")
        left, right = relation.get("from"), relation.get("to")
        axis = relation.get("axis")
        if (not isinstance(name, str) or not name or name in seen_relations
                or kind not in KINDS or axis not in axis_names or left == right
                or left not in coverage or right not in coverage or
                axis not in (coverage[left], coverage[right])):
            raise ValueError(f"semantic matrix: invalid relation {name!r}")
        seen_relations.add(name)
        minimum = relation.get("minimum_oklab")
        if kind == "alias":
            reason = relation.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"semantic matrix: alias {name} needs a reason")
            if left in syntax and right in syntax:
                # Equality is transitive. Two edges suffice for a group of three.
                group = groups[left] | groups[right]
                for role in group:
                    groups[role] = group
            if minimum is not None:
                raise ValueError(f"semantic matrix: alias {name} may not demand color separation")
        elif type(minimum) not in (float, int) or not 0.03 <= minimum <= 0.30:
            raise ValueError(f"semantic matrix: invalid color-separation requirement for {name}")
        if kind == "refinement" and relation.get("family") is not None:
            family = relation["family"]
            max_hue = relation.get("max_hue_delta_degrees")
            if (not isinstance(family, str) or not family or
                    type(max_hue) not in (float, int) or not 0 < max_hue <= 30):
                raise ValueError(f"semantic matrix: invalid refinement lineage for {name}")
        forbidden = relation.get("forbidden_aliases", [])
        if (not isinstance(forbidden, list) or
                any(role not in roles for role in forbidden) or len(set(forbidden)) != len(forbidden)):
            raise ValueError(f"semantic matrix: invalid forbidden aliases for {name}")

        a, b = roles[left], roles[right]
        span = distance(a, b)
        supported = True
        if preset == "sage":
            if kind == "alias" and a != b:
                raise ValueError(f"semantic matrix: {name} expects identical foregrounds ({a}, {b})")
            if kind != "alias" and span < minimum:
                raise ValueError(f"semantic matrix: {name} Oklab {span:.4f} below {minimum:.3f}")
            if kind == "refinement" and relation.get("family") is not None:
                family = relation["family"]
                if (palette.get(family) != a or palette.get(family + ".variant") != b
                        or hue_delta(a, b) > relation["max_hue_delta_degrees"]):
                    raise ValueError(f"semantic matrix: {name} must use a related {family} companion")
            if kind == "opposition":
                for forbidden_role in forbidden:
                    if b == roles[forbidden_role] or a == roles[forbidden_role]:
                        raise ValueError(f"semantic matrix: {name} conflates truth and outcome ({forbidden_role})")
        else:
            supported = (a == b) if kind == "alias" else (span >= minimum)
        resolved.append({"id": name, "axis": axis, "kind": kind,
                         "from": left, "to": right, "from_color": a, "to_color": b,
                         "oklab_distance": round(span, 4), "supported": supported})

    if preset == "sage":
        for left, right in combinations(sorted(syntax), 2):
            if roles[left].upper() == roles[right].upper() and right not in groups[left]:
                raise ValueError(f"semantic matrix: undeclared syntax alias {left} and {right}")

    slots = matrix.get("sage", {}).get("role_slots")
    if (not isinstance(slots, dict) or set(slots) != set(coverage)
            or any(not isinstance(name, str) or not name for name in slots.values())):
        raise ValueError("semantic matrix: Sage color slots must cover every matrix role exactly")
    if preset == "sage":
        for role, slot in slots.items():
            expected_color = palette.get(slot)
            if expected_color is None or roles[role] != expected_color:
                raise ValueError(f"semantic matrix: Sage role {role} must use palette slot "
                                 f"{slot}, observed {roles[role]}")

    # The grayscale row is a hierarchy of authored Sage-tinted neutrals, not
    # an invitation to turn Boolean false or actual errors into gray statuses.
    neutral = matrix.get("sage", {}).get("neutral_scale", {}).get("roles")
    expected_neutral = ["text.strong", "text", "syntax.null", "text.muted",
                        "syntax.comment", "text.subtle"]
    if neutral != expected_neutral:
        raise ValueError("semantic matrix: neutral scale must preserve the declared hierarchy")
    if preset == "sage":
        inks = [roles[role] for role in neutral]
        if (any(inks[i] == inks[j] for i in range(len(inks)) for j in range(i+1, len(inks)))
                or any(luminance(inks[i]) <= luminance(inks[i+1]) for i in range(len(inks)-1))):
            raise ValueError("semantic matrix: neutral scale must have strictly descending luminance")
        for role in neutral:
            for surface in ("surface", "surface.raised", "surface.selected"):
                if contrast(roles[role], roles[surface]) < 4.5:
                    raise ValueError(f"semantic matrix: neutral {role} lacks 4.5:1 on {surface}")
        for polar in ("syntax.boolean.true", "syntax.boolean.false", "status.error"):
            if distance(roles["syntax.null"], roles[polar]) < 0.060:
                raise ValueError(f"semantic matrix: null gray conflates absence and {polar}")

    mapped_precedence = {}
    for entry in precedence:
        channel, order = entry.get("channel"), entry.get("highest_first")
        if (channel not in CHANNELS or channel in mapped_precedence
                or not isinstance(entry.get("reason"), str) or not entry["reason"]
                or order != PRECEDENCE[channel]):
            raise ValueError(f"semantic matrix: ambiguous or unsafe {channel} precedence")
        mapped_precedence[channel] = order
    if set(mapped_precedence) != CHANNELS:
        raise ValueError("semantic matrix: every presentation channel needs precedence")

    return {"version": 1, "preset": preset, "axes": axes,
            "relations": resolved, "role_slots": slots, "neutral_scale": neutral,
            "precedence": precedence,
            "scope": "Declared semantic relationships and adapter precedence policy; "
                     "native rendering and interaction require separate evidence."}
