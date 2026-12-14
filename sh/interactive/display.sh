#!/bin/bash

# Set ls options per platform
os_type=$(uname)
if [ "$os_type" = "Linux" ]; then
	alias ls='ls -p --color=auto'
elif [ "$os_type" = "Darwin" ]; then
	alias ls='ls -Gp'
fi

if [ "$os_type" = "Linux" ]; then
	if command -v xsel >/dev/null; then
		alias pbcopy='xsel --clipboard --input'
		alias pbpaste='xsel --clipboard --output'
	elif [ -n "$TMUX" ]; then
		alias pbcopy='tmux loadb -'
		alias pbpaste='tmux saveb'
	fi
fi

# Keep the shell help topics in Bash and page external commands' own help.
help() {
	if [ -n "${BASH_VERSION:-}" ]; then
		case $(type -t -- "${1:-}") in
			builtin|keyword|'') builtin help "$@"; return ;;
		esac
	fi
	if [ "$#" -eq 0 ]; then
		printf '%s\n' 'usage: help COMMAND [ARG ...]' >&2
		return 2
	fi
	if [ -t 1 ] && command -v less >/dev/null 2>&1; then
		"$@" --help | less -FRX
	else
		"$@" --help
	fi
}

# Keep the old bat spelling for ordinary file views in interactive login shells.
if [[ $- == *i* ]] && { shopt -q login_shell 2>/dev/null || [[ -o login ]] 2>/dev/null; }; then
	if command -v dotfiles-view >/dev/null 2>&1 && command -v lumis >/dev/null 2>&1; then
		alias cat='dotfiles-view'
		alias bat='dotfiles-view'
	fi
fi

if command -v eza >/dev/null 2>&1; then
	export EZA_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/eza"
	eza() {
		# WHY: Legacy ls colors override theme.yml; scope their removal to eza.
		(unset LS_COLORS EZA_COLORS; command eza "$@")
	}
	# WHY: Interactive aliases may use eza flags; automation keeps system ls semantics.
	case $- in
		*i*) alias ls='eza --group-directories-first --classify=auto --icons=auto' ;;
	esac
	alias ll='eza --long --bytes --header --smart-group --group-directories-first --classify=auto --icons=auto --git'
	alias la='ll --all'
	alias lt='eza --tree --long --git --no-permissions --no-filesize --no-user --no-time --level=2 --group-directories-first --classify=auto --icons=auto'
else
	alias ll="ls -alh"
	alias la="ls -alh"
	alias lt='tree -L 1 -C'
fi

# SEE: Glow uses the shared native Markdown style.
glow() {
	command glow -p -w 0 --style "${DOTFILES_THEME_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/theme}/glow.json" "$@"
}

# https://github.com/bcspragu/kagi/pull/2
kagi() {
	command kagi "$@" | glow -p -w "$(stty size | awk '{ print $2 }' | xargs -I {} bc --expression='{}-10')"
}
