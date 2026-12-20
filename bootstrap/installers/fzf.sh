#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_fzf_from_source() {
	mkdir -p "$HOME/src/oss"
	if [ -d ~/src/oss/fzf ]; then
		git -C ~/src/oss/fzf fetch --tags --force
		git -C ~/src/oss/fzf checkout -f "v$1"
	else
		git clone --depth 1 --branch "v$1" https://github.com/junegunn/fzf.git ~/src/oss/fzf
	fi

	~/src/oss/fzf/install --all --no-fish --key-bindings --completion --no-update-rc --xdg
	ln -fs ~/src/oss/fzf/bin/fzf "$HOME/.local/bin/fzf"
}
