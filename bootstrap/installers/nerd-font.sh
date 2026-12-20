#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_hack_nerd_font() (
	local font_dir staging directory
	if [ "${os:?bootstrap platform is required}" = macos ]; then
		font_dir="$HOME/Library/Fonts"
	else
		font_dir="${XDG_DATA_HOME:-$HOME/.local/share}/fonts"
	fi
	for directory in "$font_dir" "$HOME/.fonts" /Library/Fonts /usr/local/share/fonts /usr/share/fonts; do
		if [ -d "$directory" ] && [ -n "$(find "$directory" -name 'HackNerdFontMono-Regular.ttf' -print -quit)" ]; then
			return 0
		fi
	done
	if command -v fc-list >/dev/null && fc-list : family | grep -Fxq 'Hack Nerd Font Mono'; then
		return 0
	fi
	staging=$(mktemp -d) || return 1
	trap 'rm -rf "$staging"' EXIT
	echo "Installing Hack Nerd Font Mono..."
	load_bootstrap_versions || exit 1
	curl -fL "https://github.com/ryanoasis/nerd-fonts/releases/download/v$BOOTSTRAP_FONT_VERSION/Hack.zip" -o "$staging/Hack.zip" || return 1
	unzip -q "$staging/Hack.zip" 'HackNerdFontMono-*.ttf' -d "$staging" || return 1
	mkdir -p "$font_dir" || return 1
	cp "$staging"/HackNerdFontMono-*.ttf "$font_dir/" || return 1
	if command -v fc-cache >/dev/null; then
		fc-cache -f "$font_dir" || return 1
	fi
)
