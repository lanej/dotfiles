#!/bin/bash

if [[ $- == *i* ]] && command -v dotfiles-view >/dev/null 2>&1 && command -v lumis >/dev/null 2>&1; then
	# Keep the command name intact for native shell completion.
	unalias cat 2>/dev/null || :
	function cat {
		if [ -t 1 ] && [ "$#" -gt 0 ] && [ "$1" != - ]; then
			DOTFILES_VIEW_AS_CAT=1 dotfiles-view "$@"
		else
			command cat "$@"
		fi
	}
	if shopt -q login_shell 2>/dev/null || [[ -o login ]] 2>/dev/null; then
		alias bat='dotfiles-view'
	fi
fi
