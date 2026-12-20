#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

setup_kitty_terminfo() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	tic -x -o "$HOME/.terminfo" "$root/kitty/kitty.terminfo" || return 1
	infocmp -A "$HOME/.terminfo" xterm-kitty >/dev/null || return 1
}
