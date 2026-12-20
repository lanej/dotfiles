#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_luacheck_package() {
	if command -v luarocks >/dev/null && luarocks install --tree "$HOME/.local" luacheck; then
		"$HOME/.local/bin/luacheck" --version
		return
	fi
	local manager
	manager=$(detect_package_manager brew apt-get pacman dnf) || {
		echo 'Install Luacheck with LuaRocks, then rerun make install.' >&2
		return 1
	}
	install_native_packages "$manager" luacheck || return 1
	if [ "$manager" = dnf ]; then
		luarocks install --tree "$HOME/.local" luacheck || return 1
		"$HOME/.local/bin/luacheck" --version
	fi
}
