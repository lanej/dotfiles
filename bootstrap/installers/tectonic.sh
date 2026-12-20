#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_tectonic() (
	local version=$1 arch stage digest
	if command -v tectonic >/dev/null && tectonic --version >/dev/null 2>&1; then
		exit 0
	fi
	if [ "${os:?bootstrap platform is required}" != linux ]; then
		install_from_package_manager tectonic
		exit $?
	fi
	arch=$(uname -m)
	case "$arch" in
		x86_64) digest=8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7 ;;
		aarch64) digest=b10954a95404f3ab2328d2fa59a5ebab8e657f893fab096f98be8db7c0c979b8 ;;
		*)
			echo "Unsupported Tectonic architecture: $arch" >&2
			exit 1
			;;
	esac
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	cd "$stage" || exit 1
	curl -fsSL "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40$version/tectonic-$version-$arch-unknown-linux-musl.tar.gz" -o tectonic.tar.gz || exit 1
	printf '%s  tectonic.tar.gz\n' "$digest" | sha256sum --check --status || {
		echo "Tectonic release checksum failed" >&2
		exit 1
	}
	tar -xzf tectonic.tar.gz tectonic || exit 1
	./tectonic --version || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 tectonic "$HOME/.local/bin/tectonic"
)
