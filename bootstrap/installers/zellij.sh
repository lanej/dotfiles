#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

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
		CARGO_PROFILE_RELEASE_LTO="${CARGO_PROFILE_RELEASE_LTO:-thin}" \
			CARGO_PROFILE_RELEASE_CODEGEN_UNITS="${CARGO_PROFILE_RELEASE_CODEGEN_UNITS:-16}" \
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
