#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

go_current_semver() {
	go version | parse_semver | head -n1
}

install_go_from_release() (
	local go_arch
	case "$(uname -m)" in
		x86_64) go_arch=amd64 ;;
		arm64 | aarch64) go_arch=arm64 ;;
		*)
			echo "Unsupported Go architecture" >&2
			exit 1
			;;
	esac
	local go_os
	go_os=$(uname -s | tr '[:upper:]' '[:lower:]')
	local go_root="$HOME/.local/share/go" go_target="$HOME/.local/share/go/$1"
	mkdir -p "$go_root" "$HOME/.local/bin" || exit 1
	if [ -x "$go_target/bin/go" ] && [ "$("$go_target/bin/go" version | parse_semver | head -n1)" = "$1" ]; then
		ln -fs "$go_target/bin/go" "$HOME/.local/bin/go" || exit 1
		ln -fs "$go_target/bin/gofmt" "$HOME/.local/bin/gofmt" || exit 1
		exit 0
	fi
	local go_stage
	go_stage=$(mktemp -d "$go_root/.install-XXXXXX") || exit 1
	trap 'rm -rf "$go_stage"' EXIT
	curl -fsSL "https://go.dev/dl/go$1.$go_os-$go_arch.tar.gz" -o "$go_stage/go.tar.gz" || exit 1
	tar -xzf "$go_stage/go.tar.gz" -C "$go_stage" || exit 1
	[ "$("$go_stage/go/bin/go" version | parse_semver | head -n1)" = "$1" ] || exit 1
	if [ -e "$go_target" ]; then
		mv "$go_target" "$go_stage/previous" || exit 1
	fi
	if ! mv "$go_stage/go" "$go_target"; then
		[ ! -e "$go_stage/previous" ] || mv "$go_stage/previous" "$go_target"
		exit 1
	fi
	ln -fs "$go_target/bin/go" "$HOME/.local/bin/go" || exit 1
	ln -fs "$go_target/bin/gofmt" "$HOME/.local/bin/gofmt" || exit 1
)

install_go_runtime() {
	local go_bin
	install_package_version go "$1" || return 1
	go_bin=$(go env GOBIN) || return 1
	if [ -z "$go_bin" ]; then
		go_bin=$(go env GOPATH) || return 1
		go_bin="${go_bin%%:*}/bin"
	fi
	# Keep the selected Node runtime and dotfiles tools ahead of older Go binaries.
	export PATH="${NVM_BIN:+$NVM_BIN:}$HOME/.local/bin:$go_bin:$PATH"
}
