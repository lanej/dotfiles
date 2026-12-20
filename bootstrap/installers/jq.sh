#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_jq_from_release() (
	case "$(uname -m)" in
		x86_64) jq_arch=amd64 ;;
		arm64 | aarch64) jq_arch=arm64 ;;
		*)
			echo "Unsupported jq architecture" >&2
			exit 1
			;;
	esac
	jq_asset="jq-${os:?bootstrap platform is required}-$jq_arch"
	jq_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$jq_stage"' EXIT
	curl -fsSL "https://github.com/jqlang/jq/releases/download/jq-$1/$jq_asset" -o "$jq_stage/$jq_asset" || exit 1
	curl -fsSL "https://github.com/jqlang/jq/releases/download/jq-$1/sha256sum.txt" -o "$jq_stage/checksums" || exit 1
	awk -v asset="$jq_asset" '$2 == asset || $2 == "*" asset' "$jq_stage/checksums" >"$jq_stage/selected"
	[ -s "$jq_stage/selected" ] || exit 1
	if command -v sha256sum >/dev/null; then
		(cd "$jq_stage" && sha256sum -c selected) || exit 1
	else
		(cd "$jq_stage" && shasum -a 256 -c selected) || exit 1
	fi
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$jq_stage/$jq_asset" "$HOME/.local/bin/jq" || exit 1
)
