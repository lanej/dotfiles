#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_macos_window_tool() {
	local tap=koekeishiya/formulae
	[ "${os:?bootstrap platform is required}" = macos ] || {
		echo "$1 requires macOS" >&2
		return 1
	}
	command -v "$1" >/dev/null && return 0
	if [ "$1" = borders ]; then
		local macos_version
		macos_version=$(sw_vers -productVersion) || return 1
		if [ "${macos_version%%.*}" -lt 14 ]; then
			echo "Skipping borders, which requires macOS 14 or later."
			return 0
		fi
		tap=FelixKratz/formulae
	fi
	command -v brew >/dev/null || {
		echo "Homebrew is required to install $1" >&2
		return 1
	}
	brew install "$tap/$1"
}
