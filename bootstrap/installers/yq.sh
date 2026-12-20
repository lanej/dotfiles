#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_yq_from_release() {
	local yq_arch yq_os
	case "$(uname -m)" in
		x86_64) yq_arch=amd64 ;;
		arm64 | aarch64) yq_arch=arm64 ;;
		*)
			echo "Unsupported yq architecture" >&2
			return 1
			;;
	esac
	case "${os:?bootstrap platform is required}" in
		macos) yq_os=darwin ;;
		linux) yq_os=linux ;;
		*)
			echo "Unsupported yq OS" >&2
			return 1
			;;
	esac
	mkdir -p "$HOME/.local/bin" || return 1
	curl -fsSL "https://github.com/mikefarah/yq/releases/download/v$1/yq_${yq_os}_${yq_arch}" \
		-o "$HOME/.local/bin/yq" || return 1
	chmod +x "$HOME/.local/bin/yq"
}
