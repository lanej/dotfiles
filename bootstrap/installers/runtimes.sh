#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

go_current_semver() {
	go version | parse_semver | head -n1
}

node_current_semver() {
	node --version 2>/dev/null | sed 's/^v//' | parse_semver
}

bun_current_semver() {
	# A prerelease does not satisfy a stable minimum.
	bun --version 2>/dev/null | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$'
}

install_bun_from_release() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	python3 "$root/scripts/bun_runtime.py" "$1" || return 1
	export PATH="$HOME/.local/bin:$PATH"
	hash -r
}

cargo_current_semver() {
	cargo --version 2>/dev/null | parse_semver | head -n1
}

rust_current_semver() {
	rustc --version 2>/dev/null | parse_semver | head -n1
}

install_go_from_release() (
	local go_arch
	case "$(uname -m)" in
		x86_64) go_arch=amd64 ;;
		arm64 | aarch64) go_arch=arm64 ;;
		*)
			echo "Unsupported Go architecture" >&2
			exit 1
			;;
	esac
	local go_os
	go_os=$(uname -s | tr '[:upper:]' '[:lower:]')
	local go_root="$HOME/.local/share/go" go_target="$HOME/.local/share/go/$1"
	mkdir -p "$go_root" "$HOME/.local/bin" || exit 1
	if [ -x "$go_target/bin/go" ] && [ "$("$go_target/bin/go" version | parse_semver | head -n1)" = "$1" ]; then
		ln -fs "$go_target/bin/go" "$HOME/.local/bin/go" || exit 1
		ln -fs "$go_target/bin/gofmt" "$HOME/.local/bin/gofmt" || exit 1
		exit 0
	fi
	local go_stage
	go_stage=$(mktemp -d "$go_root/.install-XXXXXX") || exit 1
	trap 'rm -rf "$go_stage"' EXIT
	curl -fsSL "https://go.dev/dl/go$1.$go_os-$go_arch.tar.gz" -o "$go_stage/go.tar.gz" || exit 1
	tar -xzf "$go_stage/go.tar.gz" -C "$go_stage" || exit 1
	[ "$("$go_stage/go/bin/go" version | parse_semver | head -n1)" = "$1" ] || exit 1
	if [ -e "$go_target" ]; then
		mv "$go_target" "$go_stage/previous" || exit 1
	fi
	if ! mv "$go_stage/go" "$go_target"; then
		[ ! -e "$go_stage/previous" ] || mv "$go_stage/previous" "$go_target"
		exit 1
	fi
	ln -fs "$go_target/bin/go" "$HOME/.local/bin/go" || exit 1
	ln -fs "$go_target/bin/gofmt" "$HOME/.local/bin/gofmt" || exit 1
)

install_node_from_release() {
	load_bootstrap_versions || return 1
	# Download and install nvm:
	local node_stage
	node_stage=$(mktemp) || return 1
	curl -fsSL "https://raw.githubusercontent.com/nvm-sh/nvm/v$BOOTSTRAP_NVM_VERSION/install.sh" -o "$node_stage" \
		|| {
			rm -f "$node_stage"
			return 1
		}
	PROFILE=/dev/null bash "$node_stage" || {
		rm -f "$node_stage"
		return 1
	}
	rm -f "$node_stage"

	# Set up nvm environment - must be sourced fresh for new installation
	export NVM_DIR="$HOME/.nvm"
	# NOTE: NVM generates these files outside the repository.
	# shellcheck disable=SC1091
	[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh" # This loads nvm
	# shellcheck disable=SC1091
	[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion" # This loads nvm bash_completion

	# Download and install Node.js:
	nvm install "$1" || {
		echo "Failed to install node@$1 via nvm" >&2
		return 1
	}
	nvm alias default "$1" || return 1
	nvm use "$1" || return 1
	# WHY: NVM can replace its PATH entry in place, behind another Node executable.
	export PATH="$NVM_BIN:$PATH"
	hash -r

	# Verify installation is working
	echo "Node installed: $(node --version 2>/dev/null || echo 'FAILED')"
	echo "NPM installed: $(npm --version 2>/dev/null || echo 'FAILED')"
}

install_uv_from_release() (
	uv_stage=$(mktemp) || exit 1
	trap 'rm -f "$uv_stage"' EXIT
	curl -fsSL "https://github.com/astral-sh/uv/releases/download/$1/uv-installer.sh" \
		-o "$uv_stage" || exit 1
	UV_INSTALL_DIR="$HOME/.local/bin" UV_NO_MODIFY_PATH=1 sh "$uv_stage" || exit 1
	"$HOME/.local/bin/uv" --version || exit 1
)

install_cargo_from_release() {
	local rust_stage
	rust_stage=$(mktemp) || return 1
	curl --proto '=https' --tlsv1.2 -fsSL https://sh.rustup.rs -o "$rust_stage" \
		|| {
			rm -f "$rust_stage"
			return 1
		}
	RUSTUP_INIT_SKIP_PATH_CHECK=yes sh "$rust_stage" --default-toolchain "$1" --profile minimal --no-modify-path -y \
		|| {
			rm -f "$rust_stage"
			return 1
		}
	rm -f "$rust_stage"
	# NOTE: rustup generates this file outside the repository.
	# shellcheck disable=SC1091
	source "$HOME"/.cargo/env
}

configure_python_ca_trust() {
	[ "$os" = linux ] || return 0
	# Preserve explicitly selected trust stores, including directory-only setups.
	[ "${SSL_CERT_FILE+x}" != x ] && [ "${SSL_CERT_DIR+x}" != x ] || return 0
	local certificate_file
	certificate_file=$(
		python3 - <<'PY'
from pathlib import Path
import ssl

if ssl.get_default_verify_paths().cafile is None:
    for candidate in (
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/ssl/ca-bundle.pem",
    ):
        if Path(candidate).is_file():
            print(candidate)
            break
PY
	) || return 1
	if [ -n "$certificate_file" ]; then
		export SSL_CERT_FILE="$certificate_file"
	fi
}

python_current_semver() {
	python3 --version 2>/dev/null | sed -nE 's/^Python ([0-9]+\.[0-9]+\.[0-9]+)$/\1/p'
}

install_config_runtime() {
	# Retain a stable interpreter meeting the catalog minimum, including system Python.
	local current
	load_bootstrap_versions || return 1
	install_package_version uv "$BOOTSTRAP_UV_MINIMUM" || return 1
	current=$(python_current_semver) || current=
	if [ -z "$current" ] || ! semver_ge "$current" "$BOOTSTRAP_PYTHON_MINIMUM"; then
		uv python install "$BOOTSTRAP_PYTHON_MINIMUM" --default || return 1
		hash -r
		current=$(python_current_semver) || current=
		if [ -z "$current" ] || ! semver_ge "$current" "$BOOTSTRAP_PYTHON_MINIMUM"; then
			printf 'Python >= %s required after installation (found %s)\n' "$BOOTSTRAP_PYTHON_MINIMUM" "${current:-none}" >&2
			return 1
		fi
	fi
	configure_python_ca_trust
}

install_rust_runtime() {
	local minimum=$1 rust_version
	if ! command -v rustup >/dev/null; then
		rust_version=$(rust_current_semver) || rust_version=""
		if [ -z "$rust_version" ] || ! semver_ge "$rust_version" "$minimum"; then
			rust_version=$minimum
		fi
		install_cargo_from_release "$rust_version" || return 1
	fi
	install_package_version cargo "$minimum"
}
