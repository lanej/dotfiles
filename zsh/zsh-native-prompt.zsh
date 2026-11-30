autoload -Uz add-zsh-hook add-zle-hook-widget
setopt prompt_subst

if (( ${_dotfiles_prompt_git_fd:--1} >= 0 )); then
	zle -F "$_dotfiles_prompt_git_fd"
	exec {_dotfiles_prompt_git_fd}<&-
fi

local prompt_theme_dir="${DOTFILES_THEME_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/theme}"
(( ${+DOTFILES_BRANCH_SYMBOL} )) || [[ ! -r $prompt_theme_dir/shell-symbols.sh ]] || source "$prompt_theme_dir/shell-symbols.sh"
[[ ! -r $prompt_theme_dir/zsh-prompt.sh ]] || source "$prompt_theme_dir/zsh-prompt.sh"
unset prompt_theme_dir

typeset -g _dotfiles_prompt_context='' _dotfiles_prompt_color='' _dotfiles_prompt_character='$'
typeset -g _dotfiles_prompt_ssh_prefix=''
typeset -g _dotfiles_prompt_git_segment='' _dotfiles_prompt_git_pwd=''
typeset -gi _dotfiles_prompt_generation=0 _dotfiles_prompt_git_generation=0 _dotfiles_prompt_git_fd=-1
typeset -g _dotfiles_prompt_full='${_dotfiles_prompt_ssh_prefix}%-1<…<${_dotfiles_prompt_context}${_dotfiles_prompt_git_segment}%<<
${_dotfiles_prompt_color}%B${_dotfiles_prompt_character}%b%f '

_dotfiles_prompt_git_group() {
	local count glyph color
	REPLY=''
	for count glyph color in "$@"; do
		[[ $count == <-> && $count != 0 ]] || continue
		if (( count > 1000 )); then
			count='1K+'
			[[ $glyph != '+' ]] || count+=' '
		elif (( count == 1000 )); then
			count='1K'
		fi
		REPLY+=" %F{$color}${count}${glyph//\%/%%}%f"
	done
	return 0
}

_dotfiles_prompt_git_operation() {
	local git_dir action
	REPLY=''
	git_dir=$(command git rev-parse --absolute-git-dir 2>/dev/null) || return 0
	if [[ -f $git_dir/rebase-apply/applying ]]; then
		REPLY=am
	elif [[ -d $git_dir/rebase-merge || -d $git_dir/rebase-apply ]]; then
		REPLY=rebase
	elif [[ -f $git_dir/MERGE_HEAD ]]; then
		REPLY=merge
	elif [[ -f $git_dir/CHERRY_PICK_HEAD ]]; then
		REPLY=cherry-pick
	elif [[ -f $git_dir/REVERT_HEAD ]]; then
		REPLY=revert
	elif [[ -f $git_dir/sequencer/todo ]] &&
	     IFS=$' \t' read -r action _ < "$git_dir/sequencer/todo"; then
		case $action in
			pick|p) REPLY=cherry-pick ;;
			revert) REPLY=revert ;;
		esac
	elif [[ -f $git_dir/BISECT_LOG ]]; then
		REPLY=bisect
	fi
}

_dotfiles_prompt_format_git() {
	local snapshot=$1 operation=$2 entry branch oid ahead behind branch_label operation_symbol='' REPLY
	local -a tracking
	local -i staged=0 changed=0 untracked=0 conflicted=0
	for entry in ${(f)snapshot}; do
		case $entry in
			'# branch.head '*) branch=${entry#'# branch.head '} ;;
			'# branch.oid '*) oid=${entry#'# branch.oid '} ;;
			'# branch.ab '*)
				tracking=(${(s: :)entry})
				ahead=${tracking[3]#+} behind=${tracking[4]#-}
				;;
			[12]' '*)
				[[ $entry[3] == . ]] || (( ++staged ))
				[[ $entry[4] == . ]] || (( ++changed ))
				;;
			'u '*) (( ++conflicted )) ;;
			'? '*) (( ++untracked )) ;;
		esac
	done
	if [[ $branch == '(detached)' ]]; then
		branch_label="%F{12}@${oid[1,7]}%f"
	elif [[ -n $branch ]]; then
		local branch_symbol=${DOTFILES_BRANCH_SYMBOL:-@}
		branch_label="%F{12}${branch_symbol//\%/%%} ${branch//\%/%%}%f"
	else
		return 0
	fi
	_dotfiles_prompt_git_group "$ahead" "${DOTFILES_AHEAD_SYMBOL:->}" 10 "$behind" "${DOTFILES_BEHIND_SYMBOL:-<}" 11
	branch_label+=$REPLY
	case $operation in
		merge) operation_symbol=${DOTFILES_PROMPT_MERGE-} ;;
		rebase) operation_symbol=${DOTFILES_PROMPT_REBASE-} ;;
		cherry-pick) operation_symbol=${DOTFILES_PROMPT_CHERRY_PICK-} ;;
	esac
	[[ -z $operation_symbol ]] || operation=${operation_symbol//\%/%%}
	[[ -z $operation ]] || branch_label+=" %F{11}%B$operation%b%f"
	_dotfiles_prompt_git_group "$conflicted" "${DOTFILES_CONFLICT_SYMBOL:-!}" 9 "$staged" "${DOTFILES_STAGED_SYMBOL:-+}" 10 \
		"$changed" "${DOTFILES_CHANGED_SYMBOL:-~}" 11 "$untracked" "${DOTFILES_UNTRACKED_SYMBOL:-?}" 12
	_dotfiles_prompt_chevrons "$branch_label" "${REPLY# }"
}

_dotfiles_prompt_chevrons() {
	local branch=$1 files=$2 background=${DOTFILES_PROMPT_SELECTED-} files_background=${DOTFILES_PROMPT_RAISED-}
	local chevron=${DOTFILES_PROMPT_CHEVRON:-›}
	chevron=${chevron//\%/%%}
	if [[ -z $background || -z $files_background ]]; then
		local outline=${DOTFILES_PROMPT_OUTLINE:-›}
		_dotfiles_prompt_git_segment=" %F{${DOTFILES_PROMPT_BORDER:-8}}${outline//\%/%%}%f $branch${files:+ $chevron $files}"
		return 0
	fi
	_dotfiles_prompt_git_segment="%F{$background}%S$chevron%s%f%K{$background} $branch"
	if [[ -n $files ]]; then
		_dotfiles_prompt_git_segment+="%K{$files_background}%F{$background}$chevron%f $files"
		background=$files_background
	fi
	_dotfiles_prompt_git_segment+="%k%F{$background}$chevron%f"
}

_dotfiles_prompt_start_git() {
	(( _dotfiles_prompt_git_fd < 0 )) || return 0
	_dotfiles_prompt_git_generation=$_dotfiles_prompt_generation
	_dotfiles_prompt_git_pwd=$PWD
	exec {_dotfiles_prompt_git_fd}< <(
		local snapshot REPLY
		if snapshot=$(command git --no-optional-locks status --porcelain=v2 --branch --ahead-behind --untracked-files=all 2>/dev/null); then
			_dotfiles_prompt_git_operation
			_dotfiles_prompt_format_git "$snapshot" "$REPLY"
		fi
		print -r -- "$_dotfiles_prompt_git_segment"
	) || return 0
	if ! zle -F "$_dotfiles_prompt_git_fd" _dotfiles_prompt_git_ready; then
		exec {_dotfiles_prompt_git_fd}<&-
		_dotfiles_prompt_git_fd=-1
	fi
}

_dotfiles_prompt_git_ready() {
	local fd=$1 segment=''
	if [[ -z ${2-} || $2 == hup ]]; then
		IFS= read -r -u "$fd" segment || segment=''
	fi
	zle -F "$fd"
	exec {fd}<&-
	_dotfiles_prompt_git_fd=-1

	# Coalesce pending refreshes into one scan for the newest prompt.
	if (( _dotfiles_prompt_git_generation != _dotfiles_prompt_generation )); then
		_dotfiles_prompt_start_git
	elif [[ $PWD == "$_dotfiles_prompt_git_pwd" && -n $segment ]]; then
		_dotfiles_prompt_git_segment=$segment
		zle reset-prompt
	fi
}

_dotfiles_prompt_cwd() {
	local input=$PWD shortened prefix=''
	REPLY='%~'
	(( $+commands[shortpath] )) && [[ $PWD != "$HOME" ]] || return 0
	if [[ $input == "$HOME/"* ]]; then
		input=${input#"$HOME/"}
		prefix='~/'
	fi
	shortened=$(
		if [[ -n $prefix ]]; then
			builtin cd -q -- "$HOME" || exit 1
		fi
		command shortpath --null -- "$input"
	) 2>/dev/null || return 0
	shortened=${shortened%$'\0'}
	[[ -n $shortened ]] || return 0
	shortened=${(V)shortened}
	REPLY="$prefix${shortened//\%/%%}"
}

_dotfiles_prompt_precmd() {
	local last_status=$? REPLY
	_dotfiles_prompt_color=''
	if (( _dotfiles_prompt_generation && last_status != 0 )); then
		_dotfiles_prompt_color='%F{9}'
	fi
	(( ++_dotfiles_prompt_generation ))
	_dotfiles_prompt_character='$'
	_dotfiles_prompt_ssh_prefix=''
	if [[ -n ${SSH_CONNECTION-} || -n ${SSH_CLIENT-} || -n ${SSH_TTY-} ]]; then
		_dotfiles_prompt_ssh_prefix='%F{11}%n@%f'
	fi
	_dotfiles_prompt_cwd
	_dotfiles_prompt_context="%F{14}${REPLY}%f"
	_dotfiles_prompt_git_segment=''
	PROMPT=$_dotfiles_prompt_full
	_dotfiles_prompt_start_git
}

_dotfiles_prompt_keymap() {
	[[ $CONTEXT == start ]] || return 0
	if [[ $KEYMAP == vicmd ]]; then
		_dotfiles_prompt_character=''
	else
		_dotfiles_prompt_character='$'
	fi
	zle reset-prompt
}

_dotfiles_prompt_finish() {
	[[ $CONTEXT == start && -n ${BUFFER//[[:space:]]/} ]] || return 0
	PROMPT='${_dotfiles_prompt_color}%B$%b%f '
	zle reset-prompt
}

PROMPT=$_dotfiles_prompt_full
RPROMPT=''

add-zsh-hook precmd _dotfiles_prompt_precmd
add-zle-hook-widget keymap-select _dotfiles_prompt_keymap
add-zle-hook-widget line-finish _dotfiles_prompt_finish
