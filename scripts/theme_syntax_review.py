"""Run shared syntax cases through the existing native capture mechanisms."""

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
import tomllib

from runtime_requirements import catalog_install_version

import theme_syntax_contract as contract


class CaptureUnavailable(RuntimeError):
    """A native consumer cannot supply evidence in this environment."""


def runtime_version(app):
    executable = {"neovim": "nvim", "bat": "bat", "lumis": "lumis", "shfmt": "shfmt"}[app]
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


def studio_capture(studio_root, source, language, theme_path, surface, env, metadata_path, *, width=112):
    """Invoke Studio's production components and bind their evidence to these inputs."""
    if studio_root is None:
        raise CaptureUnavailable("Studio checkout is missing; supply --studio-root")
    executable = shutil.which("bun", path=env.get("PATH"))
    if not executable:
        raise CaptureUnavailable("Bun is not installed or is absent from PATH")
    entrypoint = studio_root / "acceptance/syntax-capture.ts"
    if not entrypoint.is_file():
        raise CaptureUnavailable("Studio checkout does not provide acceptance/syntax-capture.ts")
    source_bytes, theme_bytes = source.read_bytes(), theme_path.read_bytes()
    completed = subprocess.run(
        [executable, str(entrypoint), "--source", str(source), "--language", language,
         "--theme", str(theme_path), "--surface", surface, "--width", str(width)],
        cwd=studio_root, env=env, capture_output=True, text=True, timeout=60)
    # Retain the actual response even if its protocol or provenance is invalid.
    metadata_path.write_text(completed.stdout)
    if completed.returncode:
        raise CaptureUnavailable(f"Studio capture exited {completed.returncode}: {completed.stderr.strip()}")
    try:
        payload = json.loads(completed.stdout)
        if not isinstance(payload, dict):
            raise ValueError("expected an object")
        for field, expected in {"schema": 1, "mode": "native-component", "surface": surface,
                                "language": language, "width": width}.items():
            if type(payload.get(field)) is not type(expected) or payload[field] != expected:
                raise ValueError(f"unexpected {field}")
        if payload.get("source") != {"sha256": hashlib.sha256(source_bytes).hexdigest(), "bytes": len(source_bytes)}:
            raise ValueError("source bytes or digest differ from the requested fixture")
        theme = payload.get("theme", {})
        if (not isinstance(theme, dict) or theme.get("sha256") != hashlib.sha256(theme_bytes).hexdigest()
                or theme.get("name") != json.loads(theme_bytes)["name"]):
            raise ValueError("theme name or digest differ from the requested theme")
        native = payload.get("native", {})
        if not isinstance(native, dict) or native.get("engine") != "highlight.js":
            raise ValueError("expected the native highlight.js engine")
        for field in ("version", "pi", "pi_tui"):
            if not isinstance(native.get(field), str) or not re.fullmatch(
                    r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", native[field]):
                raise ValueError(f"missing or invalid native {field} version")
        studio = payload.get("studio", {})
        if (not isinstance(studio, dict) or not isinstance(studio.get("revision"), str)
                or not re.fullmatch(r"[0-9a-f]{40}", studio["revision"])
                or not isinstance(studio.get("dirty"), bool)):
            raise ValueError("missing Studio revision or working tree state")
        rows = payload.get("ansi_rows")
        if not isinstance(rows, list) or not rows or any(not isinstance(row, str) or "\n" in row or "\r" in row for row in rows):
            raise ValueError("expected nonempty ANSI rows without embedded newlines")
    except (ValueError, KeyError, TypeError) as error:
        raise CaptureUnavailable(f"Invalid Studio capture: {error}") from error
    return payload


def _fingerprint(path):
    content = path.read_bytes()
    return {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}


def _component_capture(command, source, language, surface, width, env, metadata_path, *, label, cwd=None):
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)
    metadata_path.write_text(completed.stdout)
    if completed.returncode:
        raise CaptureUnavailable(f"{label} capture exited {completed.returncode}: {completed.stderr.strip()}")
    try:
        payload = json.loads(completed.stdout)
        if not isinstance(payload, dict):
            raise ValueError("expected an object")
        for field, expected in {"schema": 1, "mode": "native-component", "surface": surface,
                                "language": language, "width": width}.items():
            if type(payload.get(field)) is not type(expected) or payload[field] != expected:
                raise ValueError(f"unexpected {field}")
        if payload.get("source") != _fingerprint(source):
            raise ValueError("source bytes or digest differ from the requested fixture")
        rows = payload.get("ansi_rows")
        if not isinstance(rows, list) or not rows or any(not isinstance(row, str) or "\n" in row or "\r" in row for row in rows):
            raise ValueError("expected nonempty ANSI rows without embedded newlines")
    except (ValueError, KeyError, TypeError) as error:
        raise CaptureUnavailable(f"Invalid {label} capture: {error}") from error
    return payload


def codex_capture(executable, root, source, language, theme_path, env, metadata_path, *, width=112):
    """Capture the unchanged, pinned production Codex highlighting component."""
    if executable is None or not executable.is_file():
        raise CaptureUnavailable("Codex component capture is missing; supply --codex-capture-bin")
    package = root / "tools/codex-syntax-capture"
    pin = json.loads((package / "upstream.json").read_text())
    installed = catalog_install_version(tomllib.loads((root / "bootstrap/tools.toml").read_text())["tools"]["codex"], "tools.codex")
    if pin["native"]["codex"] != installed:
        raise CaptureUnavailable("Codex component release differs from the bootstrap baseline; update its pinned sources")
    source_hashes = {}
    for item in pin["files"]:
        if _fingerprint(package / item["path"])["sha256"] != item["sha256"]:
            raise CaptureUnavailable(f"Codex production source differs from its pin: {item['path']}")
        source_hashes[item["upstream_path"]] = item["sha256"]
    payload = _component_capture(
        [str(executable), "--source", str(source), "--language", language, "--theme", str(theme_path),
         "--width", str(width)], source, language, "codeblock", width, env, metadata_path, label="Codex")
    try:
        if payload.get("component") != "codex-tui":
            raise ValueError("expected the production codex-tui component")
        if payload.get("native") != pin["native"]:
            raise ValueError("native renderer or dependency versions differ from the pinned release")
        if payload.get("upstream") != {"repository": pin["repository"], "revision": pin["revision"],
                                       "source_sha256": source_hashes}:
            raise ValueError("production source revision or digests differ from the pinned release")
        theme = payload.get("theme", {})
        if (not isinstance(theme, dict) or theme.get("sha256") != _fingerprint(theme_path)["sha256"]
                or theme.get("name") != plistlib.loads(theme_path.read_bytes())["name"]):
            raise ValueError("theme name or digest differ from the requested theme")
    except (ValueError, KeyError, TypeError) as error:
        raise CaptureUnavailable(f"Invalid Codex capture: {error}") from error
    return payload


def charmed_capture(executable, charmed_root, source, language, surface, env, metadata_path, *, width=112):
    """Observe Charmed's bundled theme through each real production surface."""
    if executable is None or not executable.is_file() or charmed_root is None:
        raise CaptureUnavailable("Charmed component capture is missing; supply --charmed-bin and --charmed-root")
    payload = _component_capture(
        [str(executable), "syntax-capture", "--source", str(source), "--language", language,
         "--surface", surface, "--width", str(width)], source, language, surface, width, env,
        metadata_path, label="Charmed", cwd=charmed_root)
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=charmed_root, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=charmed_root, text=True).strip())
        # A dirty flag cannot identify which source edits a compiled binary contains.
        if dirty:
            raise ValueError("Charmed checkout has uncommitted changes; commit and rebuild it before auditing")
        if payload.get("charmed") != {"revision": revision, "dirty": dirty}:
            raise ValueError("binary revision or working tree state differs from the Charmed checkout; rebuild it")
        bindings = charmed_root / "theme/sage_tokens_generated.go"
        source_url = next((line.removeprefix("// Source: ") for line in bindings.read_text().splitlines()
                           if line.startswith("// Source: ")), None)
        expected_theme = {**_fingerprint(bindings), "name": "sage", "source": source_url}
        if not source_url or payload.get("theme") != expected_theme:
            raise ValueError("binary's bundled Sage token source differs from the Charmed checkout; rebuild it")
        native = payload.get("native", {})
        if (not isinstance(native, dict) or not isinstance(native.get("chroma"), str)
                or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", native["chroma"])):
            raise ValueError("missing native Chroma dependency version")
        scanner = language == "json" and surface == "syntax"
        engine = "charmed-json" if scanner else "chroma"
        version = revision if scanner else native["chroma"]
        if native.get("engine") != engine or native.get("lexer") != engine or native.get("version") != version:
            raise ValueError("native engine, lexer, or version does not identify the requested production path")
    except (ValueError, KeyError, TypeError) as error:
        raise CaptureUnavailable(f"Invalid Charmed capture: {error}") from error
    return payload


def run_audit(args, theme, *, root, generated, capture, environment, render, decode):
    definition = root / "design-system/syntax-cases.toml"
    policy = contract.load_contract(definition, root=root)
    engines = {"neovim": {"treesitter", "vim"}, "bat": {"syntect"}, "lumis": {"treesitter"},
               "studio": {"highlight.js"}, "codex": {"syntect"}, "charmed": {"charmed"}}
    for consumer, spec in policy["consumers"].items():
        if spec["app"] in engines and spec["engine"] not in engines[spec["app"]]:
            raise ValueError(f"{consumer}: unknown native engine {spec['engine']}")
        if spec["app"] == "studio" and spec.get("surface") not in {"codeblock", "tool-output"}:
            raise ValueError(f"{consumer}: unknown Studio surface {spec.get('surface')}")
        if spec["app"] == "charmed" and spec.get("surface") not in {"syntax", "codeblock"}:
            raise ValueError(f"{consumer}: unknown Charmed surface {spec.get('surface')}")
    if theme["theme"] not in policy["presets"]:
        raise ValueError(f"Syntax audit does not declare expectations for preset {theme['theme']}")
    destination = args.review_dir.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    site = args.treesitter_site.resolve() if args.treesitter_site else None
    studio_root = args.studio_root.resolve() if args.studio_root else None
    codex_bin = getattr(args, "codex_capture_bin", None)
    codex_bin = codex_bin.resolve() if codex_bin else None
    charmed_bin = getattr(args, "charmed_bin", None)
    charmed_bin = charmed_bin.resolve() if charmed_bin else None
    charmed_root = getattr(args, "charmed_root", None)
    charmed_root = charmed_root.resolve() if charmed_root else None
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
                if app not in engines:
                    unavailable = "Native capture is not wired in this repository"
                elif app not in {"studio", "codex", "charmed"}:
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
                metadata_path = destination / f"{name}.capture.json"
                for suffix in ("ansi", "grid.json", "svg", "capture.json"):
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
                    if consumer == "neovim-legacy" and language in {"bash", "zsh"}:
                        if "shfmt" not in versions:
                            versions["shfmt"] = runtime_version("shfmt")
                        observation["command_parser"] = {"name": "shfmt", "version": versions["shfmt"]}
                    if app == "lumis":
                        require_lumis_parser(lumis_data, language)
                    if app in {"studio", "codex", "charmed"}:
                        if app == "studio":
                            payload = studio_capture(studio_root, root / fixture["file"], language,
                                                     generated / "pi.json", spec["surface"], env, metadata_path)
                        elif app == "codex":
                            payload = codex_capture(codex_bin, root, root / fixture["file"], language,
                                                    generated / "sage-midnight.tmTheme", env, metadata_path)
                        else:
                            payload = charmed_capture(charmed_bin, charmed_root, root / fixture["file"], language,
                                                      spec["surface"], env, metadata_path)
                        ansi = "\n".join(payload["ansi_rows"])
                        raw.write_text(ansi)
                        rows = decode(ansi, columns=payload["width"], lines=len(payload["ansi_rows"]), review=True)
                        observation["version"] = payload["native"]["codex"] if app == "codex" else payload["native"]["version"]
                        versions[app] = payload["native"]
                    else:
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
                if metadata_path.is_file():
                    observation["evidence"]["capture"] = metadata_path.name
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
