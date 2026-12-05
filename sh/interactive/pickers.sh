#!/bin/bash

f() {
	# shellcheck disable=SC2016
	dotfiles-fzf --height 62% --reverse --bind alt-j:preview-down,alt-k:preview-up \
		--preview-window="$(fzf_preview_window)" \
		--preview '"$HOME/.files/bin/dotfiles-preview" path -- {}' "$@"
}

_dotfiles_process_select() {
	local kind=$1 prompt=$2
	shift 2
	# Only the PID field enters the preview command; process arguments stay data.
	ps auxww | dotfiles-fzf --multi --reverse --height=80% --header-lines=1 --with-nth=2,1,11.. \
		--prompt="$prompt" \
		--bind 'ctrl-r:reload(ps auxww),alt-j:preview-down,alt-k:preview-up' \
		--preview-window="$(fzf_preview_window)" --preview-label=' Process details ' \
		--preview '"$HOME/.files/bin/dotfiles-preview" process --view '"$kind"' {2}' "$@"
}

_dotfiles_process_pids() {
	# Reject headers and process-group IDs before invoking process actions.
	printf '%s\n' "$1" | awk '$2 ~ /^[1-9][0-9]*$/ { print $2 }'
}

fkill() {
	local selected pids pid result=0
	selected=$(_dotfiles_process_select tree "Kill (${1:-KILL}) > ") || return
	pids=$(_dotfiles_process_pids "$selected")
	[ -n "$pids" ] || return 0
	while IFS= read -r pid; do
		pstree "$pid"
		kill -s "${1:-KILL}" -- "$pid" || result=$?
	done <<EOF
$pids
EOF
	return "$result"
}

fpstree() {
	local selected pids pid result=0
	selected=$(_dotfiles_process_select tree 'Process tree > ') || return
	pids=$(_dotfiles_process_pids "$selected")
	[ -n "$pids" ] || return 0
	while IFS= read -r pid; do
		pstree "$pid" || result=$?
	done <<EOF
$pids
EOF
	return "$result"
}

fps() {
	_dotfiles_process_select tree 'Processes > ' --query="$*"
}

flsof() {
	local selected pids
	selected=$(_dotfiles_process_select files 'Open files > ') || return
	pids=$(_dotfiles_process_pids "$selected" | paste -sd, -)
	[ -n "$pids" ] || return 0
	lsof -p "$pids"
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
	op item list | tail -n +2 | dotfiles-fzf -m | awk '{ print $1 }' | xargs -L 1 op item get
}

op_password() {
	op item list | tail -n +2 | dotfiles-fzf -m | awk '{ print $1 }' | xargs -L 1 op item get --format json | jq -r '.fields[] | select(.id == "password") | .value'
}
