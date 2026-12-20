#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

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

ripgrep_current_semver() {
	rg --version 2>/dev/null | head -n1 | parse_semver | head -n1
}

git-delta_current_semver() {
	delta --version 2>/dev/null | parse_semver
}

git-crypt_current_semver() {
	git-crypt version 2>/dev/null | parse_semver | head -n1
}

install_glow_from_source() {
	GOBIN="$HOME/.local/bin" go install "charm.land/glow/v3@v$1"
}

install_tectonic() (
	local version=$1 arch stage digest
	if command -v tectonic >/dev/null && tectonic --version >/dev/null 2>&1; then
		exit 0
	fi
	if [ "$os" != linux ]; then
		install_from_package_manager tectonic
		exit $?
	fi
	arch=$(uname -m)
	case "$arch" in
		x86_64) digest=8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7 ;;
		aarch64) digest=b10954a95404f3ab2328d2fa59a5ebab8e657f893fab096f98be8db7c0c979b8 ;;
		*)
			echo "Unsupported Tectonic architecture: $arch" >&2
			exit 1
			;;
	esac
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	cd "$stage" || exit 1
	curl -fsSL "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40$version/tectonic-$version-$arch-unknown-linux-musl.tar.gz" -o tectonic.tar.gz || exit 1
	printf '%s  tectonic.tar.gz\n' "$digest" | sha256sum --check --status || {
		echo "Tectonic release checksum failed" >&2
		exit 1
	}
	tar -xzf tectonic.tar.gz tectonic || exit 1
	./tectonic --version || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 tectonic "$HOME/.local/bin/tectonic"
)

install_shfmt_from_release() {
	GOBIN="$HOME/.local/bin" go install "mvdan.cc/sh/v3/cmd/shfmt@v$1"
}

install_firstmate_release() (
	local tool=$1 version=$2 release_os release_arch stage archive
	case "$(uname -s)" in
		Darwin) release_os=darwin ;;
		Linux) release_os=linux ;;
		*)
			echo "Unsupported Firstmate tool OS" >&2
			exit 1
			;;
	esac
	case "$(uname -m)" in
		arm64 | aarch64) release_arch=arm64 ;;
		x86_64 | amd64) release_arch=amd64 ;;
		*)
			echo "Unsupported Firstmate tool architecture" >&2
			exit 1
			;;
	esac
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	archive="$tool-v$version-$release_os-$release_arch.tar.gz"
	local url="https://github.com/kunchenguid/$tool/releases/download/v$version"
	curl -fsSL "$url/$archive" -o "$stage/$archive" || exit 1
	curl -fsSL "$url/checksums.txt" -o "$stage/checksums.txt" || exit 1
	awk -v archive="$archive" '$2 == archive { print }' "$stage/checksums.txt" >"$stage/selected.sha256"
	test -s "$stage/selected.sha256" || exit 1
	cd "$stage" || exit 1
	if command -v sha256sum >/dev/null; then
		sha256sum -c selected.sha256 || exit 1
	else
		shasum -a 256 -c selected.sha256 || exit 1
	fi
	tar -xzf "$archive" || exit 1
	"./$tool" --version || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$tool" "$HOME/.local/bin/$tool"
)

install_no-mistakes_from_release() {
	install_firstmate_release no-mistakes "$1"
}

claude-code_current_semver() {
	current_heuristic_semver claude
}

install_claude-code_from_release() (
	claude_stage=$(mktemp) || exit 1
	trap 'rm -f "$claude_stage"' EXIT
	curl -fsSL https://claude.ai/install.sh -o "$claude_stage" || exit 1
	bash "$claude_stage" "$1" || exit 1
)

pi_package_semver() {
	# The package-manager name does not identify the upstream standalone release.
	return 1
}

install_pi_from_release() {
	sh "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/install-pi" "$1"
}

install_stylua_from_release() {
	if [ "$os" = linux ]; then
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

install_mmdc_from_release() (
	local managed="$HOME/.local/share/mermaid-cli" prefix mermaid_root
	prefix="$managed/$1"
	npm install --global --prefix "$prefix" --ignore-scripts "@mermaid-js/mermaid-cli@$1" || exit 1
	mermaid_root=$(npm root --global --prefix "$prefix") || exit 1
	cd "$mermaid_root/@mermaid-js/mermaid-cli/node_modules/puppeteer" || exit 1
	# WHY: npm can block Puppeteer's browser download; run only that setup explicitly.
	node install.mjs || exit 1
	# Keep the previous working renderer available until the browser setup succeeds.
	[ "$("$prefix/bin/mmdc" --version)" = "$1" ] || exit 1
	mkdir -p "$managed/bin" || exit 1
	ln -fs "$prefix/bin/mmdc" "$managed/bin/mmdc"
)

install_jq_from_release() (
	case "$(uname -m)" in
		x86_64) jq_arch=amd64 ;;
		arm64 | aarch64) jq_arch=arm64 ;;
		*)
			echo "Unsupported jq architecture" >&2
			exit 1
			;;
	esac
	jq_asset="jq-$os-$jq_arch"
	jq_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$jq_stage"' EXIT
	curl -fsSL "https://github.com/jqlang/jq/releases/download/jq-$1/$jq_asset" -o "$jq_stage/$jq_asset" || exit 1
	curl -fsSL "https://github.com/jqlang/jq/releases/download/jq-$1/sha256sum.txt" -o "$jq_stage/checksums" || exit 1
	awk -v asset="$jq_asset" '$2 == asset || $2 == "*" asset' "$jq_stage/checksums" >"$jq_stage/selected"
	[ -s "$jq_stage/selected" ] || exit 1
	if command -v sha256sum >/dev/null; then
		(cd "$jq_stage" && sha256sum -c selected) || exit 1
	else
		(cd "$jq_stage" && shasum -a 256 -c selected) || exit 1
	fi
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$jq_stage/$jq_asset" "$HOME/.local/bin/jq" || exit 1
)

install_yq_from_release() {
	local yq_arch yq_os
	case "$(uname -m)" in
		x86_64) yq_arch=amd64 ;;
		arm64 | aarch64) yq_arch=arm64 ;;
		*)
			echo "Unsupported yq architecture" >&2
			return 1
			;;
	esac
	case "$os" in
		macos) yq_os=darwin ;;
		linux) yq_os=linux ;;
		*)
			echo "Unsupported yq OS" >&2
			return 1
			;;
	esac
	mkdir -p "$HOME/.local/bin" || return 1
	curl -fsSL "https://github.com/mikefarah/yq/releases/download/v$1/yq_${yq_os}_${yq_arch}" \
		-o "$HOME/.local/bin/yq" || return 1
	chmod +x "$HOME/.local/bin/yq"
}

install_rust-analyzer_from_release() {
	rustup component add rust-analyzer
}

gopls_current_semver() {
	gopls version 2>/dev/null | parse_semver
}

gotestsum_current_semver() {
	gotestsum --version 2>/dev/null | parse_semver
}

yaml-language-server_current_semver() {
	local binary args=()
	binary=$(command -v yaml-language-server) || return 1
	if [ "$binary" = "$HOME/.local/bin/yaml-language-server" ]; then
		args=(--prefix "$HOME/.local")
	elif [ "$binary" = "${NVM_BIN:-}/yaml-language-server" ]; then
		args=(--prefix "$(npm_user_prefix)")
	fi
	npm list --global "${args[@]}" yaml-language-server --depth=0 --json 2>/dev/null \
		| jq -r '.dependencies["yaml-language-server"].version // empty'
}

tree-sitter-cli_current_semver() {
	tree-sitter --version 2>/dev/null | parse_semver | head -n1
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

install_ctags-lsp_from_source() {
	go install github.com/netmute/ctags-lsp@latest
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
