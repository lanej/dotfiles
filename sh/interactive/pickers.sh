#!/bin/bash

f() {
	# shellcheck disable=SC2016
	fzf --height 30% --reverse --bind alt-j:preview-down,alt-k:preview-up --preview '[[ $(file --mime {}) =~ binary ]] && echo {} is a binary file || (dotfiles-view --color=always --paging=never -- {} || cat {}) 2> /dev/null | head -500'
}

fkill() {
	local pids
	pids=$(ps aux | sed 1d | fzf -m --reverse --bind alt-j:preview-down,alt-k:preview-up --preview-window="$(fzf_preview_window)" --preview "echo {} | awk '{ print \$2 }' | xargs pstree || awk '{ print \$2 }'" | awk '{ print $2 }')

	if [ -n "$pids" ]; then
		for pid in $pids; do pstree "$pid"; done

		echo "$pids" | xargs kill -s "${1:-"KILL"}"
	fi
}

fpstree() {
	local pids
	pids=$(ps aux | sed 1d | fzf -m --reverse --bind alt-j:preview-down,alt-k:preview-up --preview-window="$(fzf_preview_window)" --preview "echo {} | awk '{ print \$2 }' | xargs pstree -g 3 || awk '{ print \$2 }'" | awk '{ print $2 }')

	if [ -n "$pids" ]; then
		for pid in $pids; do pstree "$pid"; done
	fi
}

fps() {
	sk --reverse --ansi -i -c 'ps -eo user,pid,comm | rg {}' --preview "echo {} | awk '{ print \$2 }' | xargs pstree -w -g 3 | bat -l bash -f"
}

flsof() {
	local pids
	pids=$(ps aux | sed 1d | fzf -m --reverse --bind alt-j:preview-down,alt-k:preview-up --preview-window="$(fzf_preview_window)" --preview "echo {} | awk '{ print \$2 }' | tr -s ' ' ',' | xargs lsof -p")

	if [ ! -z "$pids" ]; then
		echo "$pids" | xargs lsof -p
	fi
}

i() {
	nvim -R -c ":FzfLua lines"
}

zz() {
    local selected
    selected=$(_z -l 2>&1 | "$HOME/.files/bin/directory-picker" --history "$@") || return
    [ -n "$selected" ] && builtin cd -- "$selected"
}

zw() {
    local selected
    selected=$("$HOME/.files/bin/directory-picker" --worktrees "$@") || return
    [ -n "$selected" ] && builtin cd -- "$selected"
}

op_items() {
	op item list | tail -n +2 | fzf -m | awk '{ print $1 }' | xargs -L 1 op item get
}

op_password() {
	op item list | tail -n +2 | fzf -m | awk '{ print $1 }' | xargs -L 1 op item get --format json | jq -r '.fields[] | select(.id == "password") | .value'
}
