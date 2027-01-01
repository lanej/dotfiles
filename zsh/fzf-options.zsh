# Source from interactive startup after .profile has loaded tools and the theme.
if command -v fzf >/dev/null; then
	command -v fzf_preview_window >/dev/null || source "$HOME/.files/sh/functions"
	_dotfiles_preview_window=$(fzf_preview_window)
	if command -v fd >/dev/null; then
		export FZF_DEFAULT_COMMAND='fd --type f --hidden --follow --exclude .git'
	fi

	export FZF_DEFAULT_OPTS='--prompt=\
	--cycle
	--tiebreak=length,pathname
	--no-info
	--height=85%
	--min-height=18
	--no-separator
	--smart-case
	--bind ctrl-j:preview-down,ctrl-k:preview-up
	--bind ctrl-/:toggle-preview
	'
	export FZF_DEFAULT_OPTS="$FZF_DEFAULT_OPTS --color=${DOTFILES_FZF_COLOR:-dark}"

	# Rebuild owned widget defaults even when optional preview tools disappear.
	# Widgets inherit live common options rather than retaining copies of them.
	export FZF_ALT_C_OPTS="--prompt='Change directory > '"
	export FZF_CTRL_T_OPTS="--prompt='Insert files > '"
	export FZF_CTRL_R_OPTS="
	--reverse
	--prompt='Recall command > '
	--preview-window='$(fzf_preview_window hidden)'
	--bind 'ctrl-/:toggle-preview'
	--bind 'ctrl-y:execute-silent(echo -n {2..} | pbcopy)+abort'
	"

	if command -v lumis >/dev/null; then
		export FZF_CTRL_R_OPTS=$FZF_CTRL_R_OPTS"--preview='printf \"%s\\n\" {2..} | \"\$HOME/.files/bin/dotfiles-preview\" source --language zsh'"
	fi

	if [[ -x "$HOME/.files/bin/dotfiles-preview" ]]; then
		export FZF_ALT_C_OPTS="$FZF_ALT_C_OPTS
	  --reverse
	  --preview '\"\$HOME/.files/bin/dotfiles-preview\" path -- {}'
	  --preview-window '$_dotfiles_preview_window'
	  --bind resize:refresh-preview"
	fi

	if command -v fd >/dev/null; then
		unset FZF_CTRL_T_COMMAND
		export FZF_CTRL_T_COMMAND='fd --type f --follow --exclude .git'
		if command -v python3 >/dev/null; then
			export FZF_CTRL_T_COMMAND='python3 "$HOME/.files/scripts/file-history.py" files'
		fi
	fi

	if [[ -x "$HOME/.files/bin/dotfiles-preview" ]]; then
		export FZF_CTRL_T_OPTS="$FZF_CTRL_T_OPTS
		--preview='\"\$HOME/.files/bin/dotfiles-preview\" path -- {}'
		--preview-window '$_dotfiles_preview_window'
		--bind resize:refresh-preview"
	fi
	# Candidates already encode file visits and directory depth; keep that order on ties.
	export FZF_CTRL_T_OPTS="${FZF_CTRL_T_OPTS-} --smart-case --tiebreak=index"
	unset _dotfiles_preview_window
	if command -v python3 >/dev/null; then
		export FZF_CTRL_T_OPTS="$FZF_CTRL_T_OPTS --bind='enter:execute-silent(python3 \"\$HOME/.files/scripts/file-history.py\" record -- {+})+accept'"
	fi
fi
