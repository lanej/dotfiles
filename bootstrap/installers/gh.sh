#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_gh_package() {
	local manager
	manager=$(detect_package_manager) || {
		echo "No supported package manager found for gh installation" >&2
		return 1
	}
	case "$manager" in
		dnf)
			bootstrap_sudo dnf install 'dnf-command(config-manager)' || return 1
			bootstrap_sudo dnf config-manager --add-repo https://cli.github.com/packages/rpm/gh-cli.repo || return 1
			bootstrap_sudo dnf install --repo gh-cli -y "$(native_package_names gh "$manager")" || return 1
			;;
		apt-get)
			curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | bootstrap_sudo dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg || return 1
			echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | bootstrap_sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null || return 1
			bootstrap_sudo apt update || return 1
			install_native_packages "$manager" gh || return 1
			;;
		*) install_native_packages "$manager" gh || return 1 ;;
	esac

	# Check if gh is authenticated
	setup_gh_auth
}

setup_gh_auth() {
	if ! command -v gh &>/dev/null; then
		echo "gh command not found, skipping authentication setup"
		return 0
	fi

	# Check if already authenticated
	if gh auth status &>/dev/null; then
		echo "GitHub CLI already authenticated"
		install_gh_extensions
	elif [ "${bootstrap_capturing:-0}" = 1 ]; then
		bootstrap_clear_progress
		prompt_gh_auth >&9 2>&9
	else
		prompt_gh_auth
	fi
}

prompt_gh_auth() {
	printf 'GitHub CLI is not authenticated. Run gh auth login to sign in.\n'
	local reply
	if [ -t 0 ] && read -r -p "Authenticate with GitHub now? (y/n): " reply && [[ $reply =~ ^[Yy]$ ]]; then
		gh auth login && install_gh_extensions
	fi
}

install_gh_extensions() {
	echo "Installing GitHub CLI extensions..."

	# Install copilot extension if not already installed
	if gh copilot --help >/dev/null 2>&1; then
		echo "GitHub Copilot already available"
	elif ! gh extension list | grep -q "github/gh-copilot"; then
		gh extension install github/gh-copilot || echo "Failed to install gh-copilot extension"
	else
		echo "gh-copilot extension already installed"
	fi

	# Install models extension if not already installed
	if ! gh extension list | grep -q "github/gh-models"; then
		gh extension install https://github.com/github/gh-models || echo "Failed to install gh-models extension"
	else
		echo "gh-models extension already installed"
	fi
}
