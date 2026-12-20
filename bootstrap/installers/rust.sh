#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

cargo_current_semver() {
	cargo --version 2>/dev/null | parse_semver | head -n1
}

rust_current_semver() {
	rustc --version 2>/dev/null | parse_semver | head -n1
}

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
