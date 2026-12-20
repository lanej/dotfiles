#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
values=$(
	python3 - "$root/bootstrap/ci" <<'PYTHON'
import json
from pathlib import Path
import sys
for name in ("shfmt", "go"):
    print(json.loads((Path(sys.argv[1]) / f"{name}.json").read_text())["version"])
PYTHON
)
version=${values%%$'\n'*}
go_version=${values##*$'\n'}
if command -v shfmt >/dev/null; then
	installed=$(shfmt --version)
	if [[ ${installed#v} == "$version" ]]; then
		printf 'Using installed shfmt %s\n' "$version"
		exit 0
	fi
fi
# Reuse the catalog's Go provisioning and the bootstrap tool adapter.
# shellcheck source=bootstrap.sh
source "$root/bootstrap.sh"
load_native_packages
install_package_version go "$go_version"
bootstrap_load_adapter shfmt
install_shfmt_from_release "$version"
printf 'Installed shfmt %s in %s/.local/bin\n' "$version" "$HOME"
