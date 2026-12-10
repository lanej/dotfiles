#!/usr/bin/env python3
"""Publish verified native theme captures as an inline PR visual review.

The SVGs are produced by the existing native terminal capture. We convert
them to PNG without recoloring and publish only same-repository PRs.
"""
import argparse
import base64
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import struct
import tomllib

from theme_semantic_matrix import validate_matrix
from semantic_matrix_preview import render_matrix_svg
from theme_color_swatch import canonical_color, markdown_color, swatch_filename, swatch_svg
import sys

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_BRANCH = "theme-pr-previews"
MARKER = "<!-- sage-native-theme-preview -->"
BODY_BEGIN = "<!-- sage-native-theme-body-start -->"
BODY_END = "<!-- sage-native-theme-body-end -->"
SURFACES = ("neovim-code-rust", "neovim-code-go", "neovim-code-json")


def command(*args, input_data=None):
    p = subprocess.run(args, input=input_data, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"{' '.join(args[:3])}: {p.stderr.strip()}")
    return p.stdout


def github(method, endpoint, data=None):
    args = ["gh", "api", "--method", method, endpoint]
    if data is not None:
        args += ["--input", "-"]
    out = command(*args, input_data=json.dumps(data) if data is not None else None)
    return json.loads(out) if out.strip() else {}


def verify_capture(review_dir, preset, surface):
    folder = review_dir / preset
    manifest = json.loads((folder / "manifest.json").read_text())
    entry = manifest["surfaces"][surface]
    if entry.get("status") != "captured" or entry.get("contract_status") != "pass":
        raise ValueError(f"{preset}/{surface}: not a verified native capture")
    name = surface + ".svg"
    original = folder / name
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    if entry.get("sha256", {}).get(name) != digest:
        raise ValueError(f"{preset}/{surface}: SVG differs from verified native manifest")
    if manifest.get("preset") != preset or manifest.get("mode") != "native-review":
        raise ValueError(f"{preset}/{surface}: invalid manifest")
    return original, manifest


def draw_palette(path, colors):
    """Render the compiler's entire chromatic base/companion catalog."""
    palette = colors["palette"]
    families = [name.removesuffix(".variant") for name in palette if name.endswith(".variant")]
    if not families:
        raise ValueError("compiled palette does not contain chromatic companions")
    width, columns, row_height = 1080, 3, 112
    rows = (len(families) + columns - 1) // columns
    height = 102 + rows * row_height + 47
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" rx="14" fill="#0D1513"/>',
        '<text x="24" y="36" fill="#EEF1EE" font-size="23" font-family="sans-serif">Sage Midnight · chromatic families</text>',
        '<text x="24" y="60" fill="#A3B1A7" font-size="14" font-family="sans-serif">Uniform OKLCH companion tones; no automatic semantic role changes</text>',
    ]
    for i, family in enumerate(families):
        x, y = 24 + (i % columns) * 354, 84 + (i // columns) * row_height
        base, companion = palette[family], palette[family + ".variant"]
        parts.extend([
            f'<rect x="{x}" y="{y}" width="334" height="98" rx="8" fill="#17231E" stroke="#3C4D44"/>',
            f'<text x="{x + 14}" y="{y + 23}" fill="#D7DFD9" font-size="15" font-family="sans-serif">{escape(family)}</text>',
            f'<rect x="{x + 14}" y="{y + 37}" width="139" height="23" rx="4" fill="{base}"/>',
            f'<rect x="{x + 179}" y="{y + 37}" width="139" height="23" rx="4" fill="{companion}"/>',
            f'<text x="{x + 14}" y="{y + 82}" fill="#A3B1A7" font-size="12" font-family="monospace">base {base}</text>',
            f'<text x="{x + 179}" y="{y + 82}" fill="#A3B1A7" font-size="12" font-family="monospace">variant {companion}</text>',
        ])
    parts += [
        f'<text x="24" y="{height - 18}" fill="#A3B1A7" font-size="13" font-family="sans-serif">Semantic roles explicitly opt in to a companion. Bright rose remains the error-status color.</text>',
        "</svg>",
    ]
    path.write_text("\n".join(parts) + "\n")


def verify_lsp_screen(semantic_dir, colors):
    """Replay the actual TUI cells; reject palette-only illustrations."""
    from theme_review import render_svg

    source = semantic_dir / "rust-lsp-native.svg"
    grid = json.loads((semantic_dir / "rust-lsp-native.grid.json").read_text())
    assertion = json.loads((semantic_dir / "rust-lsp-native.assertions.json").read_text())
    tokens = json.loads((semantic_dir / "rust-lsp-native.json").read_text())
    roles = colors["roles"]
    mapping = {
        "type": "syntax.type", "variant": "syntax.variant",
        "member": "syntax.member", "receiver": "syntax.receiver",
        "derive_macro": "syntax.annotation",
        "derive_trait": "syntax.annotation", "inline_attribute": "syntax.annotation",
        "inline_definition": "syntax.function", "inline_usage": "syntax.function",
        "return": "syntax.exit", "Err": "syntax.variant", "Ok": "syntax.variant",
        "panic": "syntax.abort", "panic_bang": "syntax.abort", "panic_full": "syntax.abort",
        "format": "syntax.function", "if": "syntax.branch", "else": "syntax.branch",
    }
    expected = {name: roles[role] for name, role in mapping.items()}
    visible = {key: value.upper() for key, value in expected.items()}
    if assertion.get("visible") != visible or assertion.get("expected") != expected:
        raise ValueError("native Rust screenshot did not prove all current semantic colors")
    if tokens.get("provider") != "rust-analyzer" or not any(
        t.get("text") == "NoSolution" and t.get("type") == "enumMember"
        for t in tokens.get("tokens", [])
    ):
        raise ValueError("not a verified rust-analyzer enum-variant capture")
    rendered = render_svg("Rust LSP: enum, derive, inline, control flow", grid, colors)
    if source.read_text() != rendered:
        raise ValueError("Rust screenshot did not replay exactly from native terminal cells")
    return source


def render(review_dir, semantic_dir, output):
    output.mkdir(parents=True, exist_ok=True)
    for surface in SURFACES:
        for preset in ("nord", "sage"):
            source, manifest = verify_capture(review_dir, preset, surface)
            dest = output / f"{surface}-{preset}.png"
            command("rsvg-convert", "--format", "png", "--output", str(dest), str(source))
            if not dest.is_file() or dest.stat().st_size < 1000:
                raise ValueError(f"empty capture: {dest}")
    native = verify_lsp_screen(
        semantic_dir, json.loads((review_dir / "sage/colors.json").read_text()))
    # Preserve the exact verified native SVG, but publish a 2x raster so the
    # raw GitHub image remains legible at full resolution on retina displays.
    native_png = output / "rust-lsp-native.png"
    command("rsvg-convert", "--zoom", "2", "--format", "png", "--output",
            str(native_png), str(native))
    if native_png.stat().st_size < 1000:
        raise ValueError("empty native rust-analyzer screenshot")
    match = re.search(r'<svg[^>]+width="(\\d+)" height="(\\d+)"', native.read_text())
    if not match:
        raise ValueError("native Rust capture has no SVG dimensions")
    pixels = native_png.read_bytes()
    if pixels[:8] != b"\\x89PNG\\r\\n\\x1a\\n":
        raise ValueError("native Rust capture is not a PNG")
    dimensions = struct.unpack(">II", pixels[16:24])
    expected = tuple(2 * int(size) for size in match.groups())
    if dimensions != expected or dimensions[0] < 1800 or dimensions[1] < 1000:
        raise ValueError(f"native Rust preview too small: {dimensions}; expected {expected}")
    palette_svg = output / "semantic-palette.svg"
    draw_palette(palette_svg, json.loads((review_dir / "sage/colors.json").read_text()))
    command("rsvg-convert", "--format", "png", "--output", str(output / "semantic-palette.png"), str(palette_svg))
    # The relationship illustration is compiler-backed design evidence; the
    # separate native editor screenshot remains the proof of actual code paint.
    sage = json.loads((review_dir / "sage/colors.json").read_text())
    matrix = tomllib.loads((ROOT / "design-system/semantic-matrix.toml").read_text())
    report = validate_matrix(matrix, sage["roles"], sage["palette"], "sage")
    illustration = output / "semantic-matrix.svg"
    illustration.write_text(render_matrix_svg(report, sage["roles"]))
    command("rsvg-convert", "--format", "png", "--output",
            str(output / "semantic-matrix.png"), str(illustration))
    if (output / "semantic-matrix.png").stat().st_size < 1000:
        raise ValueError("empty compiled semantic matrix preview")

    # Provide independently rendered RGB swatches for the Actions summary and
    # PR tables. Image URLs resolve only after this publisher commits them to
    # the per-PR preview branch; never depend on a third-party swatch service.
    candidates = json.loads((semantic_dir / "numeric-candidates.json").read_text())
    source_contract = json.loads((semantic_dir / "rust-semantic-contract.json").read_text())
    swatch_colors = {sage["roles"][role] for role in sage["roles"]
                     if role.startswith(("syntax.", "status."))}
    for candidate in candidates:
        if sage["palette"].get(candidate["slot"]) != candidate["foreground"]:
            raise ValueError("numeric candidate swatch disagrees with compiled palette")
        swatch_colors.add(candidate["foreground"])
    swatch_colors.update(source_contract["coverage"]["foregrounds"])
    for color in sorted(swatch_colors):
        if color == "unresolved":
            continue
        ink = canonical_color(color)
        target = output / swatch_filename(ink)
        vector = output / target.with_suffix(".svg").name
        vector.write_text(swatch_svg(ink))
        command("rsvg-convert", "--format", "png", "--output", str(target), str(vector))
        if not target.is_file() or target.stat().st_size < 80:
            raise ValueError(f"empty RGB swatch: {ink}")
    return {path.name: path for path in output.glob("*.png")}


def ensure_preview_branch(repo):
    endpoint = f"repos/{repo}/git/ref/heads/{PREVIEW_BRANCH}"
    try:
        return github("GET", endpoint)["object"]["sha"]
    except RuntimeError as error:
        if "404" not in str(error):
            raise
    default = github("GET", f"repos/{repo}")["default_branch"]
    base = github("GET", f"repos/{repo}/git/ref/heads/{default}")["object"]["sha"]
    github("POST", f"repos/{repo}/git/refs", {"ref": f"refs/heads/{PREVIEW_BRANCH}", "sha": base})
    return base


def publish_files(repo, pr, head_sha, images):
    current = ensure_preview_branch(repo)
    old_tree = github("GET", f"repos/{repo}/git/commits/{current}")["tree"]["sha"]
    elements = []
    for filename, path in sorted(images.items()):
        blob = github("POST", f"repos/{repo}/git/blobs", {
            "content": base64.b64encode(path.read_bytes()).decode("ascii"),
            "encoding": "base64",
        })
        elements.append({
            "path": f"pr/{pr}/{head_sha}/{filename}", "mode": "100644",
            "type": "blob", "sha": blob["sha"],
        })
    tree = github("POST", f"repos/{repo}/git/trees", {"base_tree": old_tree, "tree": elements})
    commit = github("POST", f"repos/{repo}/git/commits", {
        "message": f"Native syntax previews for PR #{pr}", "tree": tree["sha"], "parents": [current],
    })
    github("PATCH", f"repos/{repo}/git/refs/heads/{PREVIEW_BRANCH}",
           {"sha": commit["sha"], "force": False})


def update_pr_body(repo, pr, head_sha, run_id, semantic_dir):
    """Put the actual highlighted Rust source at the top of the PR, not only a comment."""
    original = github("GET", f"repos/{repo}/pulls/{pr}")
    if original["head"]["sha"] != head_sha:
        raise ValueError("stale branch head; refusing to publish misleading images")
    root = f"https://raw.githubusercontent.com/{repo}/{PREVIEW_BRANCH}/pr/{pr}/{head_sha}"
    roles = json.loads((ROOT / "design-system/generated/colors.json").read_text())["roles"]
    role_legend = [
        ("Integer", "syntax.number"), ("Nominal type", "syntax.type"),
        ("Enum variant", "syntax.variant"), ("Branch", "syntax.branch"),
        ("Return", "syntax.exit"), ("Panic / abort", "syntax.abort"),
        ("Ordinary macro", "syntax.function"), ("Field", "syntax.member"),
        ("Boolean true", "syntax.boolean.true"), ("Boolean false", "syntax.boolean.false"),
        ("Null", "syntax.null"),
    ]
    role_rows = [f"| {label} | {markdown_color(roles[role], root)} |"
                 for label, role in role_legend]
    numeric_candidates = json.loads((semantic_dir / "numeric-candidates.json").read_text())
    numeric_rows = [
        f"| {candidate['slot']} | {markdown_color(candidate['foreground'], root)} | "
        f"{min(candidate['hue_degrees'].values()):.1f}° | "
        f"{min(candidate['contrast_ratios'].values()):.2f}:1 | "
        f"{'candidate' if candidate['visual_gate'] and candidate['no_alias_gate'] else 'reject'} |"
        for candidate in numeric_candidates
    ]
    section = "\n".join([
        BODY_BEGIN,
        "### Rust semantics — verified Neovim + rust-analyzer", "",
        f"![Actual Neovim Rust source with derive Debug, inline helper definition and invocation, Ok Err, return, panic and self]({root}/rust-lsp-native.png)",
        "",
        "**Verified on rendered terminal cells:** type PackError **#B7BDE3** · "
        "variants NoSolution / Ok / Err **#A4A5EB** · receiver self **#ACC8B7** · "
        "derive(Debug), inline fn definition/call **#8CC5CC** · "
        "branches **#95B5D3** · panic! **#F18C96** · "
        "return **#DDA783** · field rejection_counts **#8FB9A8**. "
        f"[Original capture and CI](https://github.com/{repo}/actions/runs/{run_id}).",
        "",
        "### Semantic colors — exact swatches and hex codes", "",
        "Swatches are resolved palette values; the native screenshot above verifies their applied source colors.", "",
        "| Syntax concept | Color / hex |", "| --- | --- |",
        *role_rows, "",
        "<details><summary>Compare numeric color candidates</summary>", "",
        "| Palette slot | Color / hex | Min hue separation | Min contrast | Gate |",
        "| --- | --- | ---: | ---: | --- |",
        *numeric_rows, "", "</details>", "",
        "### Boolean polarity and neutral absence — native Neovim/Tree-sitter", "",
        f"![Real Neovim JSON highlighting: true blue, false lavender, null neutral gray-green]({root}/neovim-code-json-sage.png)", "",
        "**Expected source roles:** true **#95B5D3**, false **#C4B2D9**, null **#B2BDB5**. "
        "This is a native Tree-sitter capture, not an LSP claim.", "",
        "### Semantic relationship matrix (validated design, not native pixels)", "",
        f"![Sage Midnight semantic refinement, polarity, severity and precedence matrix]({root}/semantic-matrix.png)", "",
        BODY_END, "",
    ])
    body = original.get("body") or ""
    if BODY_BEGIN in body:
        if BODY_END not in body:
            raise ValueError("unclosed generated preview marker")
        before, rest = body.split(BODY_BEGIN, 1)
        _, after = rest.split(BODY_END, 1)
        body = (before + section + after.lstrip("\n")).strip() + "\n"
    else:
        body = section + body.lstrip("\n")
    github("PATCH", f"repos/{repo}/pulls/{pr}", {"body": body})


def post_comment(repo, pr, head_sha, run_id):
    root = f"https://raw.githubusercontent.com/{repo}/{PREVIEW_BRANCH}/pr/{pr}/{head_sha}"
    lines = [
        MARKER, "### Native Rust semantic theme — applied in editor", "",
        "Actual Neovim TUI, rust-analyzer and Tree-sitter; "
        "terminal-cell colors verified by the same CI run.", "",
        f"![Rust source with actual Debug, inline fn, Ok/Err, panic and return colors in native Neovim]({root}/rust-lsp-native.png)", "",
        "**Verified cells:** PackError #B7BDE3; NoSolution / Ok / Err #A4A5EB; "
        "Debug / inline helper #8CC5CC; if/else #95B5D3; "
        "panic! #F18C96; return #DDA783; "
        "self #ACC8B7; rejection_counts #8FB9A8.", "",
        "### Real JSON syntax: truth vs absence", "",
        f"![Real Neovim Tree-sitter JSON showing true false and gray null]({root}/neovim-code-json-sage.png)", "",
        "### Declared semantic relationship matrix", "",
        f"![Sage Midnight matrix of refinement, opposition, severity and precedence]({root}/semantic-matrix.png)", "",
        "<details><summary>Additional Nord and Sage Tree-sitter-only comparisons</summary>", ""
        f"Generated from the native capture for PR head \`{head_sha[:12]}\` "
        f"([workflow run](https://github.com/{repo}/actions/runs/{run_id})).",
        "",
        f"![Sage semantic palette]({root}/semantic-palette.png)", "",
        "| Neovim syntax fixture | Nord | Sage Midnight |",
        "| --- | --- | --- |",
    ]
    for label, surface in (("Rust", "neovim-code-rust"), ("Go", "neovim-code-go"), ("JSON", "neovim-code-json")):
        lines.append(
            f"| **{label}** | ![Nord {label}]({root}/{surface}-nord.png) "
            f"| ![Sage {label}]({root}/{surface}-sage.png) |"
        )
    lines += [
        "",
        "</details>", "",
        "**Evidence boundary:** These are PNG conversions of real native Neovim/Tree-sitter "
        "captures, not manually recolored mockups. The palette panel illustrates semantic "
        "mappings; it is not a live Rust Analyzer screenshot. Full captures, raw ANSI, "
        "cell grids and semantic LSP data remain in the workflow artifacts.",
        "",
    ]
    body = "\n".join(lines)
    endpoint = f"repos/{repo}/issues/{pr}/comments"
    found = None
    for page in range(1, 11):
        items = github("GET", endpoint + f"?per_page=100&page={page}")
        for item in items:
            if MARKER in item.get("body", ""):
                found = item["id"]
                break
        if found or len(items) < 100:
            break
    if found:
        github("PATCH", f"repos/{repo}/issues/comments/{found}", {"body": body})
    else:
        github("POST", endpoint, {"body": body})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review-dir", type=Path, required=True)
    p.add_argument("--semantic-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--head-sha", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--render-only", action="store_true")
    args = p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        p.error("invalid GitHub repository")
    if args.pr < 1 or not re.fullmatch("[0-9a-f]{40}", args.head_sha):
        p.error("invalid PR or source SHA")
    images = render(args.review_dir, args.semantic_dir, args.output_dir)
    if args.render_only:
        print("\n".join(str(path) for path in sorted(images.values())))
        return
    live = github("GET", f"repos/{args.repo}/pulls/{args.pr}")
    if live["head"]["repo"]["full_name"] != args.repo:
        raise ValueError("only same-repository PRs can publish previews")
    if live["head"]["sha"] != args.head_sha:
        raise ValueError("stale PR workflow: branch head has changed")
    publish_files(args.repo, args.pr, args.head_sha, images)
    update_pr_body(args.repo, args.pr, args.head_sha, args.run_id, args.semantic_dir)
    post_comment(args.repo, args.pr, args.head_sha, args.run_id)


if __name__ == "__main__":
    main()
