#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_btop_from_release() (
	case "${os:?bootstrap platform is required}" in
		macos)
			brew install btop
			exit $?
			;;
		linux) ;;
		*)
			echo "Unsupported btop OS: $os" >&2
			exit 1
			;;
	esac
	local btop_arch btop_stage
	case "$(uname -m)" in
		x86_64) btop_arch=x86_64 ;;
		arm64 | aarch64) btop_arch=aarch64 ;;
		*)
			echo "Unsupported btop architecture" >&2
			exit 1
			;;
	esac
	btop_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$btop_stage"' EXIT
	curl -fsSL "https://github.com/aristocratos/btop/releases/download/v$1/btop-${btop_arch}-unknown-linux-musl.tar.gz" \
		-o "$btop_stage/btop.tar.gz" || exit 1
	tar -xzf "$btop_stage/btop.tar.gz" -C "$btop_stage" || exit 1
	mkdir -p "$HOME/.local/bin" "$HOME/.local/share/btop/themes" || exit 1
	cp "$btop_stage/btop/themes/"*.theme "$HOME/.local/share/btop/themes/" || exit 1
	install -m 755 "$btop_stage/btop/bin/btop" "$HOME/.local/bin/btop" || exit 1
)
