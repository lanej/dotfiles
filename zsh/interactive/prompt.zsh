local load_zsh_autosuggestions=true

if [[ ${DOTFILES_ZSH_PROMPT-transient} == transient && -o interactive && -t 1 && ${TERM:-dumb} != dumb ]] &&
   source "$_dotfiles_zsh_dir/zsh-native-prompt.zsh"; then
	:
elif [[ ${DOTFILES_ZSH_PROMPT-} != starship ]] && command -v purs >/dev/null; then
	function zle-line-init zle-keymap-select {
	  PROMPT=$(purs prompt -k "$KEYMAP" -r "$?" --venv "${${VIRTUAL_ENV:t}%-*}")
	  zle reset-prompt
	}
	zle -N zle-line-init
	zle -N zle-keymap-select

	autoload -Uz add-zsh-hook

	function _prompt_purs_precmd() {
	  purs precmd -s "$SSH_TTY" -h "$HOST"
	}
	add-zsh-hook precmd _prompt_purs_precmd
elif [[ ${DOTFILES_ZSH_PROMPT-} != starship && -r "${HOME}/.oh-my-zsh/oh-my-zsh.sh" ]] &&
     command -v git >/dev/null 2>&1; then
	ZSH_THEME=''
	plugins=()
	for plugin in zsh-autosuggestions vi-mode; do
		if [[ -r "${ZSH_CUSTOM:-$HOME/.oh-my-zsh/custom}/plugins/$plugin/$plugin.plugin.zsh" || \
		      -r "$HOME/.oh-my-zsh/plugins/$plugin/$plugin.plugin.zsh" ]]; then
			plugins+=("$plugin")
		fi
	done
	export DISABLE_FZF_AUTO_COMPLETION="true"
	(( ${plugins[(Ie)zsh-autosuggestions]} )) && load_zsh_autosuggestions=false

	source "${HOME}/.oh-my-zsh/oh-my-zsh.sh"
elif command -v starship >/dev/null 2>&1 && (( $+functions[_cache_shell_init] )) && \
     _cache_shell_init "$HOME/.zsh/cache/starship-init.zsh" starship init zsh; then
	[[ -r "${HOME}/.z.zsh" ]] && source "${HOME}/.z.zsh"
else
	export PS1='%F{cyan}%n@%m %F{green}%1~ %F{yellow}➜ %f'
fi
[[ -n $PS1 ]] || PS1='%F{cyan}%n@%m %F{green}%1~ %F{yellow}➜ %f'

[[ -r "${HOME}/.local/share/z/z.sh" ]] && source "${HOME}/.local/share/z/z.sh"

if [[ "$load_zsh_autosuggestions" == true ]]; then
	if [[ -r "${HOME}/.zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh" ]]; then
		source "${HOME}/.zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh"
	elif [[ -r "${HOME}/.local/share/zsh/zsh-autosuggestions/zsh-autosuggestions.zsh" ]]; then
		source "${HOME}/.local/share/zsh/zsh-autosuggestions/zsh-autosuggestions.zsh"
	elif command -v brew >/dev/null && [[ -r "$(brew --prefix)/share/zsh-autosuggestions/zsh-autosuggestions.zsh" ]]; then
		source "$(brew --prefix)/share/zsh-autosuggestions/zsh-autosuggestions.zsh"
	fi
fi
