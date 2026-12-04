# Keep machine-local overrides in their existing order relative to tool defaults.
if [[ -r "$HOME/.claude/local/" ]]; then
	export PATH="$PATH:$HOME/.claude/local"
fi
alias claude-check="~/.claude/local/claude-privacy-check"
[[ -f "$HOME/.config/bedrock/env" ]] && source "$HOME/.config/bedrock/env"
[[ -f "$HOME/.config/kagi/env" ]] && source "$HOME/.config/kagi/env"
export FASTEMBED_CACHE_DIR="$HOME/.cache/fastembed"

# .profile puts Node on PATH. Load nvm itself only when invoked.
export NVM_DIR="$HOME/.nvm"
if [[ -s "$NVM_DIR/nvm.sh" ]]; then
	nvm() {
		unset -f nvm
		[[ -s "$NVM_DIR/nvm.sh" ]] && source "$NVM_DIR/nvm.sh"
		[[ -s "$NVM_DIR/bash_completion" ]] && source "$NVM_DIR/bash_completion"
		nvm "$@"
	}
fi

export PATH="$HOME/Library/TinyTeX/bin/universal-darwin:$PATH"
export PATH="/Users/joshlane/.bun/bin:$PATH"
[[ -r "$HOME/.env" ]] && source "$HOME/.env"

export FUNCTIONS_CORE_TOOLS_TELEMETRY_OPTOUT=1
[[ -s "$HOME/.bun/_bun" ]] && source "$HOME/.bun/_bun"
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

[[ -f "$HOME/.atuin/bin/env" ]] && source "$HOME/.atuin/bin/env"
