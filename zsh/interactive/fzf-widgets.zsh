# Ctrl-U toggles hidden directories. Ctrl-B narrows the query to the selected path.
fzf-cd-widget() {
	setopt localoptions pipefail no_aliases 2> /dev/null

	local cmd_normal='fd --type d --follow --exclude .git'
	local cmd_hidden='fd --type d --hidden --follow --no-ignore --exclude .git'
	local preview_window="$(fzf_preview_window)"

	local dir
	dir=$(
		FZF_DEFAULT_COMMAND="$cmd_normal" \
		FZF_DEFAULT_OPTS=$(__fzf_defaults "--reverse --scheme=path +m" "${FZF_ALT_C_OPTS-}") \
		FZF_DEFAULT_OPTS_FILE='' \
		fzf \
			--color="${DOTFILES_FZF_COLOR:-dark}" \
			--prompt="Change directory > " \
			--preview '"$HOME/.files/bin/dotfiles-preview" path -- {}' \
			--preview-window="$preview_window" \
			--bind="ctrl-u:transform:[[ \$FZF_PROMPT =~ hidden ]] && echo \"reload($cmd_normal)+change-prompt(Change directory > )\" || echo \"reload($cmd_hidden)+change-prompt(Change directory [hidden] > )\"" \
			--bind="ctrl-b:replace-query" \
		< /dev/tty
	)

	if [[ -z "$dir" ]]; then
		zle redisplay
		return 0
	fi
	zle push-line
	BUFFER="builtin cd -- ${(q)dir:a}"
	zle accept-line
	local ret=$?
	unset dir
	zle reset-prompt
	return $ret
}

fzf-directory-widget() {
	local selected_dir
	selected_dir=$(fd --type d 2>/dev/null | fzf --prompt='Insert directory > ' --bind='ctrl-b:replace-query,resize:refresh-preview' \
		--preview '"$HOME/.files/bin/dotfiles-preview" path -- {}' \
		--preview-window="$(fzf_preview_window)") && LBUFFER+="${(q)selected_dir}"
	let ret=$?
	zle reset-prompt
	return $ret
}

__directory_jump_widget() {
	zle -I
	"$1"
	local ret=$?
	if (( ret == 0 )); then
		if (( $+functions[_zellij_auto_tab_title] )); then
			_zellij_last_cmd=""
			_zellij_auto_tab_title --directory-jump
		fi
		if (( $+functions[_tmux_auto_window_title] )); then
			_tmux_last_cmd=""
			_tmux_auto_window_title
		fi
		# Run prompt hooks on an empty line while preserving unfinished input.
		zle push-line
		zle accept-line
	fi
	zle reset-prompt
	return $ret
}

zzz() { __directory_jump_widget zz; }
zworktree() { __directory_jump_widget zw; }

zle -N fzf-directory-widget
bindkey '^Y' fzf-directory-widget

[[ -r "$HOME/.config/zsh/fzf.zsh" ]] && source "$HOME/.config/zsh/fzf.zsh"
[[ -r "$HOME/.fzf.zsh" ]] && source "$HOME/.fzf.zsh"

# Ctrl-O toggles hidden files inside the picker.
fzf-file-widget-toggle() {
	setopt localoptions pipefail no_aliases 2> /dev/null
	local item
	local result

	local cmd_normal='fd --type f --follow --exclude .git'
	local cmd_hidden='fd --type f --hidden --follow --no-ignore --exclude .git'
	if command -v python3 >/dev/null; then
		cmd_normal='python3 "$HOME/.files/scripts/file-history.py" files'
		cmd_hidden="$cmd_normal --hidden --no-ignore"
	fi
	local normal_action="reload($cmd_normal)+change-prompt(Insert files > )"
	local hidden_action="reload($cmd_hidden)+change-prompt(Insert files [hidden] > )"
	local toggle_binding="ctrl-o:transform:[[ \$FZF_PROMPT =~ hidden ]] && printf '%s' ${(q)normal_action} || printf '%s' ${(q)hidden_action}"

	local preview_window="$(fzf_preview_window)"

	result=$(
		FZF_DEFAULT_COMMAND="$cmd_normal" \
		FZF_DEFAULT_OPTS=$(__fzf_defaults "--reverse --scheme=path" "
				${FZF_CTRL_T_OPTS-}
				--smart-case
				--tiebreak=index
				-m
				--prompt='Insert files > '
				--preview-window='$preview_window'
				--bind=${(qqq)toggle_binding}
			") \
		FZF_DEFAULT_OPTS_FILE='' \
		fzf --color="${DOTFILES_FZF_COLOR:-dark}" < /dev/tty | while read -r item; do
			echo -n -E "${(q)item} "
		done
	)

	local ret=$?
	if [ -n "$result" ]; then
		LBUFFER="${LBUFFER}${result}"
	fi
	zle reset-prompt
	return $ret
}

bindkey '^U' fzf-cd-widget
zle -N fzf-file-widget-toggle
bindkey '^O' fzf-file-widget-toggle
zle -N zzz
bindkey '^B' zzz
zle -N zworktree
bindkey '^[w' zworktree
