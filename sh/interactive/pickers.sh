#!/bin/bash

f() {
	local prompt='Print selection > '
	[ ! -t 0 ] || prompt='Print path > '
	# shellcheck disable=SC2016
	dotfiles-fzf --fit-preview=detail --reverse --prompt="$prompt" --bind alt-j:preview-down,alt-k:preview-up,resize:refresh-preview \
		--preview-window="$(fzf_preview_window)" \
		--preview '"$HOME/.files/bin/dotfiles-preview" selection -- {}' "$@"
}

_dotfiles_process_select() {
	local kind=$1 prompt=$2 selected
	local candidates='ps auxww | awk -f "$HOME/.files/scripts/process-candidates.awk" | python3 "$HOME/.files/scripts/process-preview.py" --candidates'
	shift 2
	# The projection keeps selection and action data independent of column formatting.
	selected=$(sh -c "$candidates" | dotfiles-fzf --fit-preview=table --ansi --no-hscroll --multi --reverse --header-lines=1 \
		--delimiter='\t' --with-nth=1 --prompt="$prompt" \
		--bind "ctrl-r:reload($candidates),alt-j:preview-down,alt-k:preview-up" \
		--preview-window="$(fzf_preview_window)" \
		--preview '"$HOME/.files/bin/dotfiles-preview" process --view '"$kind"' {2}' "$@") || return
	[ -z "$selected" ] || printf '%s\n' "$selected" | cut -f3-
}

_dotfiles_process_pids() {
	# Reject headers and process-group IDs before invoking process actions.
	printf '%s\n' "$1" | awk '$2 ~ /^[1-9][0-9]*$/ { print $2 }'
}

fkill() {
	local selected pids pid signal=${1:-KILL} label result=0
	case "$signal" in
		*[!0-9]*)
			label=$(printf '%s' "$signal" | tr '[:lower:]' '[:upper:]')
			label="SIG${label#SIG}"
			;;
		*) label="signal $signal" ;;
	esac
	selected=$(_dotfiles_process_select command "Send $label to selected PIDs > " --info=inline-right) || return
	pids=$(_dotfiles_process_pids "$selected")
	[ -n "$pids" ] || return 0
	while IFS= read -r pid; do
		pstree "$pid"
		kill -s "$signal" -- "$pid" || result=$?
	done <<EOF
$pids
EOF
	return "$result"
}

fpstree() {
	local selected pids pid result=0
	selected=$(_dotfiles_process_select tree 'Show process tree > ') || return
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
	_dotfiles_process_select summary 'Print process rows > ' --query="$*"
}

flsof() {
	local selected pids
	selected=$(_dotfiles_process_select files 'Show open files > ') || return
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

gwt() {
    local selected
    selected=$("$HOME/.files/bin/directory-picker" --worktrees "$@") || return
    [ -n "$selected" ] && builtin cd -- "$selected"
}

zw() {
    gwt "$@"
}

op_items() {
	python3 "$HOME/.files/scripts/onepassword-picker.py" items "$(fzf_preview_window metadata)"
}

op_password() {
	python3 "$HOME/.files/scripts/onepassword-picker.py" password "$(fzf_preview_window metadata)"
}
