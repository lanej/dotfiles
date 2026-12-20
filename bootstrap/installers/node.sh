#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

node_current_semver() {
	node --version 2>/dev/null | sed 's/^v//' | parse_semver
}

install_node_from_release() {
	load_bootstrap_versions || return 1
	# Download and install nvm:
	local node_stage
	node_stage=$(mktemp) || return 1
	curl -fsSL "https://raw.githubusercontent.com/nvm-sh/nvm/v$BOOTSTRAP_NVM_VERSION/install.sh" -o "$node_stage" \
		|| {
			rm -f "$node_stage"
			return 1
		}
	PROFILE=/dev/null bash "$node_stage" || {
		rm -f "$node_stage"
		return 1
	}
	rm -f "$node_stage"

	# Set up nvm environment - must be sourced fresh for new installation
	export NVM_DIR="$HOME/.nvm"
	# NOTE: NVM generates these files outside the repository.
	# shellcheck disable=SC1091
	[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh" # This loads nvm
	# shellcheck disable=SC1091
	[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion" # This loads nvm bash_completion

	# Download and install Node.js:
	nvm install "$1" || {
		echo "Failed to install node@$1 via nvm" >&2
		return 1
	}
	nvm alias default "$1" || return 1
	nvm use "$1" || return 1
	# WHY: NVM can replace its PATH entry in place, behind another Node executable.
	export PATH="$NVM_BIN:$PATH"
	hash -r

	# Verify installation is working
	echo "Node installed: $(node --version 2>/dev/null || echo 'FAILED')"
	echo "NPM installed: $(npm --version 2>/dev/null || echo 'FAILED')"
}
