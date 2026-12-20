#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

skim_current_semver() {
	sk --version 2>/dev/null | parse_semver
}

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

install_zellij_runtime() {
	# OSC 7501 is merged on main but absent from stable 0.45.1:
	# https://github.com/zellij-org/zellij/pull/5734
	# Pin lanej/zellij with our native fixes until a stable release includes both.
	local dotfiles_root
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	load_dotfiles_config || return 1
	load_bootstrap_versions || return 1
	case "$DOTFILES_ZELLIJ_SOURCE" in
		patched) bash "$dotfiles_root/scripts/install-zellij" ;;
		main) install_zellij_from_main ;;
		release) install_zellij_from_release "$BOOTSTRAP_ZELLIJ_RELEASE" ;;
	esac || return 1
	make -C "$dotfiles_root" zellij-helpers || return 1
	python3 "$dotfiles_root/scripts/install-zellij-navigation.py" || return 1
	if [ "$DOTFILES_ZELLIJ_SOURCE" != release ]; then
		python3 "$dotfiles_root/scripts/install-zellij-command-prompt.py" || return 1
	fi
}

install_zellij_from_main() (
	# OSC 7501 is merged on main but absent from stable 0.45.1:
	# https://github.com/zellij-org/zellij/pull/5734
	# This is an explicit experimental choice; the local native fixes are not applied.
	load_bootstrap_versions || exit 1
	local zellij_revision=$BOOTSTRAP_ZELLIJ_MAIN_REVISION
	local zellij_prefix="$HOME/.local/share/zellij-build/$zellij_revision-$BOOTSTRAP_ZELLIJ_TOOLCHAIN" zellij_stage
	if [ ! -x "$zellij_prefix/bin/zellij" ]; then
		rustup toolchain install "$BOOTSTRAP_ZELLIJ_TOOLCHAIN" --profile minimal || exit 1
		cargo "+$BOOTSTRAP_ZELLIJ_TOOLCHAIN" install --locked --git https://github.com/zellij-org/zellij.git \
			--rev "$zellij_revision" --root "$zellij_prefix" --bin zellij \
			--no-default-features --features plugins_from_target,vendored_curl,web_server_capability \
			zellij || exit 1
	fi
	"$zellij_prefix/bin/zellij" --version || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	zellij_stage=$(mktemp "$HOME/.local/bin/.zellij-XXXXXX") || exit 1
	trap 'rm -f "$zellij_stage"' EXIT
	install -m 755 "$zellij_prefix/bin/zellij" "$zellij_stage" || exit 1
	mv -f "$zellij_stage" "$HOME/.local/bin/zellij" || exit 1
)

install_zellij_from_release() (
	local zellij_arch zellij_target zellij_stage zellij_url
	case "$(uname -m)" in
		x86_64) zellij_arch=x86_64 ;;
		arm64 | aarch64) zellij_arch=aarch64 ;;
		*)
			echo "Unsupported Zellij architecture" >&2
			exit 1
			;;
	esac
	case "$(uname -s)" in
		Darwin) zellij_target="$zellij_arch-apple-darwin" ;;
		Linux) zellij_target="$zellij_arch-unknown-linux-musl" ;;
		*)
			echo "Unsupported Zellij OS" >&2
			exit 1
			;;
	esac
	zellij_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$zellij_stage"' EXIT
	zellij_url="https://github.com/zellij-org/zellij/releases/download/v$1/zellij-$zellij_target.tar.gz"
	curl -fsSL "$zellij_url" -o "$zellij_stage/zellij.tar.gz" || exit 1
	curl -fsSL "${zellij_url%.tar.gz}.sha256sum" -o "$zellij_stage/release.sha256sum" || exit 1
	tar --no-same-owner -xzf "$zellij_stage/zellij.tar.gz" -C "$zellij_stage" || exit 1
	# Upstream checksums identify the extracted binary by its CI build path.
	awk '$1 ~ /^[[:xdigit:]]+$/ && length($1) == 64 { print $1 "  zellij"; exit }' \
		"$zellij_stage/release.sha256sum" >"$zellij_stage/binary.sha256sum"
	test -s "$zellij_stage/binary.sha256sum" || exit 1
	cd "$zellij_stage" || exit 1
	if command -v sha256sum >/dev/null; then
		sha256sum -c binary.sha256sum || exit 1
	else
		shasum -a 256 -c binary.sha256sum || exit 1
	fi
	if [ "$(./zellij --version | parse_semver | head -n1)" != "$1" ]; then
		echo "Zellij release does not report expected version $1" >&2
		exit 1
	fi
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 zellij "$HOME/.local/bin/zellij.new" || exit 1
	mv -f "$HOME/.local/bin/zellij.new" "$HOME/.local/bin/zellij" || exit 1
)

install_btop_from_release() (
	case "$os" in
		macos)
			brew install btop
			exit $?
			;;
		linux) ;;
		*)
			echo "Unsupported btop OS: $os" >&2
			exit 1
			;;
	esac
	local btop_arch btop_stage
	case "$(uname -m)" in
		x86_64) btop_arch=x86_64 ;;
		arm64 | aarch64) btop_arch=aarch64 ;;
		*)
			echo "Unsupported btop architecture" >&2
			exit 1
			;;
	esac
	btop_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$btop_stage"' EXIT
	curl -fsSL "https://github.com/aristocratos/btop/releases/download/v$1/btop-${btop_arch}-unknown-linux-musl.tar.gz" \
		-o "$btop_stage/btop.tar.gz" || exit 1
	tar -xzf "$btop_stage/btop.tar.gz" -C "$btop_stage" || exit 1
	mkdir -p "$HOME/.local/bin" "$HOME/.local/share/btop/themes" || exit 1
	cp "$btop_stage/btop/themes/"*.theme "$HOME/.local/share/btop/themes/" || exit 1
	install -m 755 "$btop_stage/btop/bin/btop" "$HOME/.local/bin/btop" || exit 1
)

zsh-autosuggestions_current_semver() {
	local version
	if command -v brew &>/dev/null; then
		version=$(brew list --versions zsh-autosuggestions 2>/dev/null | parse_semver | tail -n1) || version=""
		if [ -n "$version" ]; then
			echo "$version"
			return 0
		fi
	fi
	head -n3 "$HOME/.zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh" 2>/dev/null | parse_semver
}

install_zsh-autosuggestions_from_source() {
	if [ ! -d "$HOME/.zsh/plugins/zsh-autosuggestions" ]; then
		git clone --depth 1 https://github.com/zsh-users/zsh-autosuggestions.git "$HOME/.zsh/plugins/zsh-autosuggestions"
	fi

	git -C "$HOME/.zsh/plugins/zsh-autosuggestions" fetch --tags --force
	git -C "$HOME/.zsh/plugins/zsh-autosuggestions" checkout -f "v$1"
}

install_atuin_from_release() (
	# Use musl on Linux so older dev-box glibc versions work too.
	# Binary releases also avoid requiring Atuin's newer Rust toolchain.
	case "$(uname -m)" in
		x86_64) atuin_arch=x86_64 ;;
		arm64 | aarch64) atuin_arch=aarch64 ;;
		*)
			echo "Unsupported Atuin architecture" >&2
			exit 1
			;;
	esac
	case "$(uname -s)" in
		Darwin) atuin_target="$atuin_arch-apple-darwin" ;;
		Linux) atuin_target="$atuin_arch-unknown-linux-musl" ;;
		*)
			echo "Unsupported Atuin OS" >&2
			exit 1
			;;
	esac
	atuin_program=${2:-atuin}
	case "$atuin_program" in
		atuin) atuin_bin="${CARGO_HOME:-$HOME/.cargo}/bin" ;;
		atuin-server) atuin_bin="$HOME/.local/bin" ;;
		*)
			echo "Unsupported Atuin program" >&2
			exit 1
			;;
	esac
	atuin_stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$atuin_stage"' EXIT
	atuin_archive="$atuin_program-$atuin_target.tar.gz"
	atuin_url="https://github.com/atuinsh/atuin/releases/download/v$1/$atuin_archive"
	curl -fsSL "$atuin_url" -o "$atuin_stage/$atuin_archive" || exit 1
	curl -fsSL "$atuin_url.sha256" -o "$atuin_stage/$atuin_archive.sha256" || exit 1
	if command -v sha256sum >/dev/null; then
		(cd "$atuin_stage" && sha256sum -c "$atuin_archive.sha256") || exit 1
	else
		(cd "$atuin_stage" && shasum -a 256 -c "$atuin_archive.sha256") || exit 1
	fi
	tar -xzf "$atuin_stage/$atuin_archive" -C "$atuin_stage" || exit 1
	"$atuin_stage/$atuin_program-$atuin_target/$atuin_program" --version || exit 1
	mkdir -p "$atuin_bin" || exit 1
	install -m 755 "$atuin_stage/$atuin_program-$atuin_target/$atuin_program" "$atuin_bin/$atuin_program.new" || exit 1
	mv -f "$atuin_bin/$atuin_program.new" "$atuin_bin/$atuin_program" || exit 1
)

install_hack_nerd_font() (
	local font_dir staging directory
	if [ "$os" = macos ]; then
		font_dir="$HOME/Library/Fonts"
	else
		font_dir="${XDG_DATA_HOME:-$HOME/.local/share}/fonts"
	fi
	for directory in "$font_dir" "$HOME/.fonts" /Library/Fonts /usr/local/share/fonts /usr/share/fonts; do
		if [ -d "$directory" ] && [ -n "$(find "$directory" -name 'HackNerdFontMono-Regular.ttf' -print -quit)" ]; then
			return 0
		fi
	done
	if command -v fc-list >/dev/null && fc-list : family | grep -Fxq 'Hack Nerd Font Mono'; then
		return 0
	fi
	staging=$(mktemp -d) || return 1
	trap 'rm -rf "$staging"' EXIT
	echo "Installing Hack Nerd Font Mono..."
	load_bootstrap_versions || exit 1
	curl -fL "https://github.com/ryanoasis/nerd-fonts/releases/download/v$BOOTSTRAP_FONT_VERSION/Hack.zip" -o "$staging/Hack.zip" || return 1
	unzip -q "$staging/Hack.zip" 'HackNerdFontMono-*.ttf' -d "$staging" || return 1
	mkdir -p "$font_dir" || return 1
	cp "$staging"/HackNerdFontMono-*.ttf "$font_dir/" || return 1
	if command -v fc-cache >/dev/null; then
		fc-cache -f "$font_dir" || return 1
	fi
)

setup_kitty_terminfo() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	tic -x -o "$HOME/.terminfo" "$root/kitty/kitty.terminfo" || return 1
	infocmp -A "$HOME/.terminfo" xterm-kitty >/dev/null || return 1
}
