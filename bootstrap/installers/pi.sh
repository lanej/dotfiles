#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

pi_package_semver() {
	# The package-manager name does not identify the upstream standalone release.
	return 1
}

install_pi_from_release() {
	sh "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/install-pi" "$1"
}

pi_installed_semver() {
	# Only a launcher installed from the standalone release satisfies bootstrap.
	local launcher="$HOME/.local/bin/pi" target
	target=$(readlink "$launcher") || return 1
	case "$target" in "$HOME"/.local/share/pi-standalone/*/pi/pi) ;; *) return 1 ;; esac
	"$launcher" --version 2>/dev/null | parse_semver | head -n1
}
