#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

bun_current_semver() {
	# A prerelease does not satisfy a stable minimum.
	bun --version 2>/dev/null | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$'
}

install_bun_from_release() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	python3 "$root/scripts/bun_runtime.py" "$1" || return 1
	export PATH="$HOME/.local/bin:$PATH"
	hash -r
}

bun_installed_semver() {
	bun_current_semver
}
