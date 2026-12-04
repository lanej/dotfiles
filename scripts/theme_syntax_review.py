"""Run shared syntax cases through the existing native capture mechanisms."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import theme_syntax_contract as contract


class CaptureUnavailable(RuntimeError):
    """A native consumer cannot supply evidence in this environment."""


def runtime_version(app):
    executable = {"neovim": "nvim", "bat": "bat", "lumis": "lumis"}[app]
    if not shutil.which(executable):
        raise CaptureUnavailable(f"{executable} is not installed or is absent from PATH")
    output = subprocess.check_output([executable, "--version"], text=True,
                                     stderr=subprocess.STDOUT, timeout=10)
    # Capability exceptions match the complete release identity, so a development
    # or custom build must not inherit the stable release's recorded limitations.
    match = re.search(r"\b[vV]?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)(?=\s|$)",
                      output.splitlines()[0])
    if not match:
        raise CaptureUnavailable(f"Cannot identify {executable}'s version: {output.strip()}")
    return match[1]


def require_lumis_parser(directory, language):
    """Avoid an implicit network download turning a local audit into setup."""
    for path in (directory / "parsers").glob("*.lumis.json"):
        try:
            package = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if language not in package.get("languages", {}):
            continue
        digest = package.get("parser", {}).get("sha256", "")
        if re.fullmatch(r"[0-9a-f]{64}", digest) and any(path.parent.glob(f"*-{digest}.wasm")):
            return
    raise CaptureUnavailable(f"Lumis {language} parser is not cached; run lumis languages download {language}")


def run_audit(args, theme, *, root, generated, capture, environment, render):
    definition = root / "design-system/syntax-cases.toml"
    policy = contract.load_contract(definition, root=root)
    engines = {"neovim": {"treesitter", "vim"}, "bat": {"syntect"}, "lumis": {"treesitter"}}
    for consumer, spec in policy["consumers"].items():
        if spec["app"] in engines and spec["engine"] not in engines[spec["app"]]:
            raise ValueError(f"{consumer}: unknown native engine {spec['engine']}")
    if theme["theme"] not in policy["presets"]:
        raise ValueError(f"Syntax audit does not declare expectations for preset {theme['theme']}")
    destination = args.review_dir.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    site = args.treesitter_site.resolve() if args.treesitter_site else None
    lumis_data = Path(os.environ.get("LUMIS_DATA_DIR") or
                      str(Path(os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")) / "lumis")).expanduser().resolve()
    captures, versions = {}, {}
    surfaces = [f"{spec['app']}-code-{language}" for spec in policy["consumers"].values()
                for language in policy["languages"]]
    with tempfile.TemporaryDirectory(prefix="theme-syntax-") as temporary:
        work = Path(temporary)
        env = environment(work, surfaces)
        env["LUMIS_DATA_DIR"] = str(lumis_data)
        for consumer, spec in policy["consumers"].items():
            captures[consumer] = {}
            app = spec["app"]
            version, unavailable = None, spec.get("reason")
            if not unavailable:
                if app not in {"neovim", "bat", "lumis"}:
                    unavailable = "Native capture is not wired in this repository"
                else:
                    try:
                        if app not in versions:
                            versions[app] = runtime_version(app)
                        version = versions[app]
                    except (CaptureUnavailable, OSError, subprocess.SubprocessError) as error:
                        unavailable = str(error)
            for language, fixture in policy["languages"].items():
                observation = {"version": version, "evidence": {}}
                captures[consumer][language] = observation
                name = f"{consumer}-{language}"
                raw = destination / f"{name}.ansi"
                # Reusing an output directory must never attach an old capture
                # to a consumer that is unavailable in this run.
                for suffix in ("ansi", "grid.json", "svg"):
                    (destination / f"{name}.{suffix}").unlink(missing_ok=True)
                try:
                    if unavailable:
                        raise CaptureUnavailable(unavailable)
                    treesitter = site if spec["engine"] == "treesitter" and app == "neovim" else None
                    if app == "neovim" and spec["engine"] == "treesitter":
                        if not treesitter or not (treesitter / "parser" / f"{language}.so").is_file():
                            raise CaptureUnavailable(f"Neovim {language} parser is missing; supply --treesitter-site")
                        # Repository after/queries refinements can compile by
                        # themselves, but do not supply the native base queries.
                        if not (treesitter / "queries" / language / "highlights.scm").is_file():
                            raise CaptureUnavailable(f"Neovim {language} base highlight query is missing from --treesitter-site")
                    if app == "lumis":
                        require_lumis_parser(lumis_data, language)
                    rows = capture(f"{app}-code-{language}", work, env, args.plugins_dir,
                                   raw_path=raw, treesitter_site=treesitter, language_fixture=fixture)
                    grid = destination / f"{name}.grid.json"
                    grid.write_text(json.dumps(rows, separators=(",", ":")) + "\n")
                    picture = destination / f"{name}.svg"
                    picture.write_text(render(name, rows))
                    observation.update(rows=rows, evidence={"grid": grid.name, "ansi": raw.name, "svg": picture.name})
                except (CaptureUnavailable, OSError, subprocess.SubprocessError, AssertionError) as error:
                    observation["error"] = str(error)
                    if raw.is_file():
                        observation["evidence"]["ansi"] = raw.name
                    if hasattr(error, "rows"):
                        grid = destination / f"{name}.grid.json"
                        grid.write_text(json.dumps(error.rows, separators=(",", ":")) + "\n")
                        observation["evidence"]["grid"] = grid.name
                print(f"CAPTURE {name}: {'unverified' if 'error' in observation else 'observed'}", flush=True)
    report = contract.audit(policy, theme, captures)
    report["source"] = {
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "working_tree_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root, text=True).strip()),
        "contract_sha256": hashlib.sha256(definition.read_bytes()).hexdigest(),
        "colors_sha256": hashlib.sha256((generated / "colors.json").read_bytes()).hexdigest(),
        "versions": versions,
    }
    shutil.copyfile(definition, destination / "syntax-cases.toml")
    shutil.copyfile(generated / "colors.json", destination / "colors.json")
    (destination / "captures.json").write_text(json.dumps(captures, separators=(",", ":")) + "\n")
    (destination / "syntax-audit.json").write_text(json.dumps(report, indent=2) + "\n")
    (destination / "syntax-audit.md").write_text(contract.render_markdown(report))
    (destination / "index.html").write_text(contract.render_html(report))
    counts = ", ".join(f"{value} {key}" for key, value in report["counts"].items())
    print(f"Semantic audit: {report['status']} ({counts})")
    print(f"Report: {destination / 'index.html'}")
    return report
