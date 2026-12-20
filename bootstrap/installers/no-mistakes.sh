#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_firstmate_release() (
	local tool=$1 version=$2 release_os release_arch stage archive
	case "$(uname -s)" in
		Darwin) release_os=darwin ;;
		Linux) release_os=linux ;;
		*)
			echo "Unsupported Firstmate tool OS" >&2
			exit 1
			;;
	esac
	case "$(uname -m)" in
		arm64 | aarch64) release_arch=arm64 ;;
		x86_64 | amd64) release_arch=amd64 ;;
		*)
			echo "Unsupported Firstmate tool architecture" >&2
			exit 1
			;;
	esac
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	archive="$tool-v$version-$release_os-$release_arch.tar.gz"
	local url="https://github.com/kunchenguid/$tool/releases/download/v$version"
	curl -fsSL "$url/$archive" -o "$stage/$archive" || exit 1
	curl -fsSL "$url/checksums.txt" -o "$stage/checksums.txt" || exit 1
	awk -v archive="$archive" '$2 == archive { print }' "$stage/checksums.txt" >"$stage/selected.sha256"
	test -s "$stage/selected.sha256" || exit 1
	cd "$stage" || exit 1
	if command -v sha256sum >/dev/null; then
		sha256sum -c selected.sha256 || exit 1
	else
		shasum -a 256 -c selected.sha256 || exit 1
	fi
	tar -xzf "$archive" || exit 1
	"./$tool" --version || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$tool" "$HOME/.local/bin/$tool"
)

install_no-mistakes_from_release() {
	install_firstmate_release no-mistakes "$1"
}
