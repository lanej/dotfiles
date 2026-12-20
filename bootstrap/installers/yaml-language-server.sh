#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

yaml-language-server_current_semver() {
	local binary args=()
	binary=$(command -v yaml-language-server) || return 1
	if [ "$binary" = "$HOME/.local/bin/yaml-language-server" ]; then
		args=(--prefix "$HOME/.local")
	elif [ "$binary" = "${NVM_BIN:-}/yaml-language-server" ]; then
		args=(--prefix "$(npm_user_prefix)")
	fi
	npm list --global "${args[@]}" yaml-language-server --depth=0 --json 2>/dev/null \
		| jq -r '.dependencies["yaml-language-server"].version // empty'
}
