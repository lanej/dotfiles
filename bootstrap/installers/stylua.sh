#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_stylua_from_release() {
	if [ "${os:?bootstrap platform is required}" = linux ]; then
		# Release binaries require newer glibc than some supported development VMs.
		cargo install stylua --locked --version "$1" --features lua54,luajit,luau || return 1
		# An older npm wrapper on NVM's PATH can shadow the source-built executable.
		local prefix
		prefix=$(npm_user_prefix)
		if npm list --global --prefix "$prefix" --depth=0 @johnnymorganz/stylua-bin >/dev/null 2>&1; then
			npm uninstall --global --prefix "$prefix" @johnnymorganz/stylua-bin || return 1
		fi
		hash -r
	else
		npm_install_user "@johnnymorganz/stylua-bin@$1"
	fi
}
