#!/usr/bin/env python3
"""Apply semantic syntax refinements to Lumis's native cached language queries."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
DEFINITION = ROOT / "design-system/adapters/lumis-queries.toml"
BEGIN = "\n; BEGIN dotfiles syntax exits\n"
END = "; END dotfiles syntax exits\n"


def data_dir():
    explicit = os.environ.get("LUMIS_DATA_DIR")
    if explicit and explicit.strip():
        return Path(explicit)
    data_home = os.environ.get("XDG_DATA_HOME")
    return (Path(data_home) if data_home else Path.home() / ".local/share") / "lumis"


def refine(query, additions):
    """Replace only our block, retaining upstream and user query text exactly."""
    block = BEGIN + additions.rstrip() + "\n" + END
    if BEGIN not in query and END not in query:
        # Later native patterns win on an overlapping node in Lumis 0.8.
        return query + block
    if query.count(BEGIN) != 1 or query.count(END) != 1:
        raise ValueError("malformed dotfiles syntax-exit query block")
    start = query.index(BEGIN)
    end = query.index(END)
    if end < start:
        raise ValueError("reversed dotfiles syntax-exit query markers")
    return query[:start] + block + query[end + len(END):]


def configure(directory, queries):
    changed, languages = [], set()
    # Missing caches are deliberately a no-op during make configure. Only the
    # selected tool's install hook or an explicit --download may fetch parsers.
    for path in sorted((directory / "parsers").glob("*.lumis.json")):
        original = path.read_bytes()
        package = json.loads(original)
        entries = package.get("languages")
        if not isinstance(entries, dict):
            raise ValueError(f"{path}: missing native language definitions")
        dirty = False
        for language, additions in queries.items():
            if language not in entries:
                continue
            entry = entries[language]
            query = entry.get("highlights") if isinstance(entry, dict) else None
            if not isinstance(query, str):
                raise ValueError(f"{path}: invalid {language} highlight query")
            updated = refine(query, additions)
            languages.add(language)
            if updated != query:
                entry["highlights"] = updated
                dirty = True
        if not dirty:
            continue
        # Keep unknown package metadata and the parser digest intact. Atomic
        # replacement prevents a concurrent Lumis process reading partial JSON.
        mode = path.stat().st_mode & 0o777
        descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w") as output:
                json.dump(package, output, ensure_ascii=False, indent=2)
                output.write("\n")
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        changed.append(path.name)
    return changed, sorted(languages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=data_dir())
    parser.add_argument("--download", action="store_true",
                        help="download supported fixture languages before configuring; installation only")
    args = parser.parse_args()
    definition = tomllib.loads(DEFINITION.read_text())
    command = ["lumis", "--data-dir", str(args.data_dir), "languages", "download"]
    if args.download:
        subprocess.run([*command, *definition["download"]], check=True)
    changed, languages = configure(args.data_dir, definition["queries"])
    if args.download and languages:
        # This native call validates the refined queries with the real parser.
        # The packages are cached; no forced refresh may discard our additions.
        subprocess.run([*command, *languages], check=True)
    print(f"Lumis syntax queries: {len(languages)} cached languages, {len(changed)} packages updated")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"lumis-queries: {error}") from error
