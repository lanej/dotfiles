#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

git-crypt_current_semver() {
	git-crypt version 2>/dev/null | parse_semver | head -n1
}

install_git-crypt_from_source() (
	# git-crypt needs to be built from source on some systems
	mkdir -p "$HOME/src/oss"
	if [ ! -d ~/src/oss/git-crypt ]; then
		git clone https://github.com/AGWA/git-crypt.git ~/src/oss/git-crypt --depth 1
	fi

	git -C ~/src/oss/git-crypt fetch --tags --force --prune || exit 1
	git -C ~/src/oss/git-crypt checkout "$1" || exit 1

	cd ~/src/oss/git-crypt || exit 1
	make clean
	make
	make install PREFIX="$HOME/.local"
)
