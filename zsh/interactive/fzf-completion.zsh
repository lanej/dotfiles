if [[ -r "${HOME}/.local/share/fzf-tab/fzf-tab.plugin.zsh" ]]; then
	# fzf-tab captures the current Tab widget as its fallback. Give it native
	# Zsh completion so command-specific candidates still reach the picker.
	bindkey '^I' expand-or-complete
	source "${HOME}/.local/share/fzf-tab/fzf-tab.plugin.zsh"

	zstyle ':completion:*:git-checkout:*' sort false
	zstyle ':completion:*:descriptions' format '[%d]'
	zstyle ':completion:*' list-colors ${(s.:.)LS_COLORS}
	zstyle ':completion:*' menu no

	zstyle ':fzf-tab:*' use-fzf-default-opts yes
	# Accept a candidate and continue completing its next argument.
	zstyle ':fzf-tab:*' continuous-trigger '/'
	# Only path completions provide $realpath.
	zstyle ':fzf-tab:complete:*:*' fzf-preview '
			[[ -n $realpath ]] && "$HOME/.files/bin/dotfiles-preview" path -- "$realpath"'
	zstyle ':fzf-tab:*' fzf-flags '--prompt=Complete argument > ' --bind=tab:accept,resize:refresh-preview -i --preview-window="$(fzf_preview_window)"
	zstyle ':fzf-tab:*' switch-group '<' '>'
fi

# The Ctrl-G toggle runs in a child process. Record the scan root per shell
# so toggling hidden files repeats the search in the same directory.
__fzf_ctrl_g_dirfile="${TMPDIR:-/tmp}/.zsh-fzf-ctrl-g-dir.$$"

__fzf_ctrl_g_opts() {
	local label=$1 typeflag=$2
	local prompt="$label > " toggle="$HOME/.files/bin/fzf-ctrl-g-toggle"
	local binding="ctrl-g:transform:${(q)toggle} ${(q)__fzf_ctrl_g_dirfile} ${(q)label} ${(q)typeflag}"
	printf '%s' "--prompt=${(qqq)prompt} --bind=${(qqq)binding}"
}

# Zsh expands aliases when parsing these functions. Quote fd so picker flags control visibility.
_fzf_compgen_path() {
	setopt localoptions pipefail no_aliases 2> /dev/null
	print -r -- "$1" > "$__fzf_ctrl_g_dirfile" 2>/dev/null
	echo "$1"
	\fd --follow --exclude .git . "$1" 2>/dev/null | sed 's@^\./@@'
}

_fzf_compgen_dir() {
	setopt localoptions pipefail no_aliases 2> /dev/null
	print -r -- "$1" > "$__fzf_ctrl_g_dirfile" 2>/dev/null
	\fd --type d --follow --exclude .git . "$1" 2>/dev/null | sed 's@^\./@@'
}

# fzf 0.59 omits per-mode options when custom generators are installed.
# Pass them through its existing completion engine, retaining native acceptance.
_fzf_path_completion() {
	__fzf_generic_path_completion "$1" "$2" _fzf_compgen_path \
		"-m ${FZF_COMPLETION_PATH_OPTS-}" "" " "
}
_fzf_dir_completion() {
	__fzf_generic_path_completion "$1" "$2" _fzf_compgen_dir \
		"${FZF_COMPLETION_DIR_OPTS-}" "/" ""
}

# Favor the shortest matching path when completion scores tie.
export FZF_COMPLETION_OPTS="--tiebreak=length,pathname --bind=resize:refresh-preview --preview='\"\$HOME/.files/bin/dotfiles-preview\" path -- {}' --preview-window=$(fzf_preview_window)"
export FZF_COMPLETION_DIR_OPTS="$(__fzf_ctrl_g_opts "Complete directory" '--type d')"
export FZF_COMPLETION_PATH_OPTS="$(__fzf_ctrl_g_opts "Complete path" '')"

# An empty trigger opens recursive completion immediately on Ctrl-G.
export FZF_COMPLETION_TRIGGER=''
bindkey '^G' fzf-completion
