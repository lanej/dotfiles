#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_neovim_from_source() (
	mkdir -p "$HOME/src/oss"
	if [ ! -d ~/src/oss/neovim ]; then
		git clone https://github.com/neovim/neovim.git ~/src/oss/neovim --depth 1
	fi

	git -C ~/src/oss/neovim fetch --tags --force --prune || exit 1
	git -C ~/src/oss/neovim checkout "v$1" || exit 1

	cd ~/src/oss/neovim || exit 1
	make clean
	rm -rf .deps/
	make install CMAKE_BUILD_TYPE=Release CMAKE_INSTALL_PREFIX="$HOME/.local"
)

neovim_current_semver() {
	nvim --version 2>/dev/null | head -n1 | parse_semver | head -n1
}

setup_neovim() (
	local root staging
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	staging=$(mktemp -d) || return 1
	trap 'rm -rf "$staging"' EXIT
	if [ -f "$root/nvim/lazy-lock.json" ]; then
		cp "$root/nvim/lazy-lock.json" "$staging/lazy-lock.json"
	fi
	echo "Installing Neovim plugins, Treesitter parsers, and language servers..."
	cd "$HOME" || return 1
	DOTFILES_NVIM_BOOTSTRAP="$root/scripts/bootstrap-nvim.lua" \
		DOTFILES_NVIM_BOOTSTRAP_LOCK="$staging/lazy-lock.json" \
		nvim --headless -i NONE -u "$HOME/.config/nvim/init.lua" \
		--cmd 'lua vim.g.dotfiles_bootstrap_errors = {}; local notify = vim.notify; vim.notify = function(msg, level, opts) if level == vim.log.levels.ERROR then local errors = vim.g.dotfiles_bootstrap_errors; table.insert(errors, tostring(msg)); vim.g.dotfiles_bootstrap_errors = errors end; return notify(msg, level, opts) end' \
		-c 'lua dofile(vim.env.DOTFILES_NVIM_BOOTSTRAP)'
)
