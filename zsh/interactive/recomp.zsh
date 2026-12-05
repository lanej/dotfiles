# Refresh generated files and the current shell without running plugin installers.
unalias recomp 2>/dev/null
function recomp {
	local completion result=0
	if (( $# )); then
		ZDOTDIR="${ZDOTDIR:-$HOME}" bash "$HOME/.files/scripts/make/completions.sh" "$HOME" "$@" || return
		[[ $1 == add ]] || return 0
	else
		ZDOTDIR="${ZDOTDIR:-$HOME}" bash "$HOME/.files/scripts/make/completions.sh" "$HOME" --refresh || result=$?
	fi
	# A completion already used in this shell must be autoloaded again.
	for completion in "$HOME"/.zsh/completions/_*(N-.); do
		unfunction "${completion:t}" 2>/dev/null
	done
	autoload -Uz compinit
	# Ignore insecure completion paths rather than prompting or trusting them.
	compinit -i || return
	return "$result"
}
