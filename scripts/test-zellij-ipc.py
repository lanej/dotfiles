"""Keep pane actions out of the Zellij CLI, including indirect utility calls."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1] / "zellij"
# Session discovery is the only CLI operation allowed in these workflows.
discovery = re.compile(r'run\(\s*"zellij",\s*&\["list-sessions",\s*"--(?:short|no-formatting)"\],')
launch = re.compile(r'\b(?:native|zellij)\s*\(|(?:\b(?:new|run|output|spawn))\s*\(\s*"zellij"|"(?:action|zellij (?:action|pipe)\b[^"]*)"')
failures = []
for name in ("navigation", "agent_titles", "editor", "file_routes", "panes", "notify", "image_hints"):
    path = root / "cli/src" / f"{name}.rs"
    source = discovery.sub("", path.read_text())
    for match in launch.finditer(source):
        failures.append(f"{path.name}: {match.group()} must use zellij-client")
for path in (root / "client/src").glob("*.rs"):
    if "Command::new" in path.read_text():
        failures.append(f"{path.name}: subprocess in IPC crate")
if failures:
    raise SystemExit("\n".join(failures))
