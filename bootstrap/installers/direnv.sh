#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

install_direnv_from_release() (
	local stage release_os arch bin="$HOME/.local/bin"
	local platform=${os:-$(uname -s | tr '[:upper:]' '[:lower:]' | sed 's,^darwin$,macos,')}
	case "$platform" in
		macos) release_os=darwin ;;
		linux) release_os=linux ;;
		*)
			printf 'Unsupported direnv OS: %s\n' "$platform" >&2
			exit 1
			;;
	esac
	case "$(uname -m)" in
		x86_64) arch=amd64 ;;
		arm64 | aarch64) arch=arm64 ;;
		i386 | i686) arch=386 ;;
		armv7l) arch=arm ;;
		*)
			printf 'Unsupported direnv architecture\n' >&2
			exit 1
			;;
	esac
	mkdir -p "$bin" || exit 1
	stage=$(mktemp -d "$bin/.direnv-XXXXXXXX") || exit 1
	trap 'rm -rf "$stage"' EXIT
	curl -fsSL "https://github.com/direnv/direnv/releases/download/v$1/direnv.$release_os-$arch" \
		-o "$stage/direnv" || exit 1
	chmod 755 "$stage/direnv" || exit 1
	[ "$("$stage/direnv" version)" = "$1" ] || {
		printf 'Downloaded direnv does not report version %s\n' "$1" >&2
		exit 1
	}
	mv -f "$stage/direnv" "$bin/direnv"
)

direnv_installed_semver() {
	# Do not mistake a release candidate for a supported stable release.
	direnv version 2>/dev/null | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$'
}
