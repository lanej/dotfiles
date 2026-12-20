#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_uv_from_release() (
	uv_stage=$(mktemp) || exit 1
	trap 'rm -f "$uv_stage"' EXIT
	curl -fsSL "https://github.com/astral-sh/uv/releases/download/$1/uv-installer.sh" \
		-o "$uv_stage" || exit 1
	UV_INSTALL_DIR="$HOME/.local/bin" UV_NO_MODIFY_PATH=1 sh "$uv_stage" || exit 1
	"$HOME/.local/bin/uv" --version || exit 1
)
