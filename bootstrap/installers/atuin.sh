#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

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

setup_atuin_sync() {
	if [ -z "${ATUIN_SYNC_HOST:-}" ] \
		&& [ ! -s "$HOME/.local/state/atuin-sync/host" ] \
		&& [ ! -f "$HOME/.local/share/atuin/self-hosted-account.json" ]; then
		echo "No Atuin sync host configured; skipping sync setup. Set ATUIN_SYNC_HOST to enable it."
		return 0
	fi
	local atuin_uv
	atuin_uv=$(command -v uv) || atuin_uv="$HOME/.local/bin/uv"
	make -C "${1:-$HOME/.files}" atuin-sync \
		ATUIN_SYNC_HOST="${ATUIN_SYNC_HOST:-}" UV="$atuin_uv" || return 1
}
