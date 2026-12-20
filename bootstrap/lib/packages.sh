#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

detect_package_manager() {
	local manager
	[ "$#" -ne 0 ] || set -- brew yay pacman dnf apt-get
	for manager in "$@"; do
		if command -v "$manager" >/dev/null; then
			printf '%s\n' "$manager"
			return 0
		fi
	done
	return 1
}

native_package_names() {
	local name manager packages
	while IFS=$'\t' read -r name manager packages; do
		if [ "$name" = "$1" ] && [ "$manager" = "$2" ]; then
			printf '%s\n' "$packages"
			return 0
		fi
	done <<<"${DOTFILES_NATIVE_PACKAGES:-}"
	local default=${3-$1}
	[ -n "$default" ] || return 1
	printf '%s\n' "$default"
}

install_native_packages() {
	local manager=$1 name
	shift
	local packages=() resolved=()
	for name in "$@"; do
		IFS=' ' read -r -a resolved <<<"$(native_package_names "$name" "$manager")"
		packages+=("${resolved[@]}")
	done
	package_manager_install "$manager" "${packages[@]}"
}

bootstrap_sudo() {
	if [ "${bootstrap_capturing:-0}" = 1 ]; then
		bootstrap_clear_progress
		printf 'Using sudo for system package setup: %s\n' "$*" >&9
		sudo "$@" 2>&9
		return
	fi
	printf 'Using sudo for system package setup: %s\n' "$*" >&2
	sudo "$@"
}

npm_user_prefix() {
	case "${NVM_BIN:-}" in
		"$HOME"/.nvm/versions/node/*/bin)
			if [ "$(command -v npm)" = "$NVM_BIN/npm" ]; then
				printf '%s\n' "${NVM_BIN%/bin}"
				return 0
			fi
			;;
	esac
	printf '%s\n' "$HOME/.local"
}

npm_install_user() {
	npm install --global --prefix "$(npm_user_prefix)" "$@"
}

package_manager_install() {
	local manager=$1
	shift
	case "$manager" in
		brew) brew install "$@" ;;
		yay) bootstrap_sudo yay -S --noconfirm "$@" ;;
		pacman) bootstrap_sudo pacman -S --needed --noconfirm "$@" ;;
		dnf | apt-get) bootstrap_sudo "$manager" install -y "$@" ;;
	esac
}

install_system_batch() {
	[ "$#" -gt 0 ] || return 0
	local manager
	manager=$(detect_package_manager) || {
		echo "No supported package manager found for: $*" >&2
		return 1
	}
	echo "Installing system packages with $manager: $*"
	install_native_packages "$manager" "$@" || {
		echo "System package installation failed: $*" >&2
		return 1
	}
	hash -r
	local package
	for package in "$@"; do
		if ! command -v "$package" >/dev/null; then
			echo "System package installation did not provide $package" >&2
			return 1
		fi
	done
}

install_from_package_manager() {
	local package=$1 manager
	if declare -f "install_${package}_package" >/dev/null; then
		"install_${package}_package" "${2:-}"
		return
	fi
	manager=$(detect_package_manager) || {
		echo "No supported package manager found for $package" >&2
		return 1
	}
	install_native_packages "$manager" "$package"
}

package_manager_semver() {
	local package=$1 manager=${2:-}
	if [ -z "$manager" ]; then
		manager=$(detect_package_manager) || return 1
	fi
	case "$manager" in
		brew) brew info "$package" | sed -n '1p' | parse_semver | sed -n '1p' ;;
		yay | pacman) "$manager" -Qi "$package" | parse_semver ;;
		dnf) dnf --cacheonly info "$package" 2>/dev/null | grep "^Version" | parse_semver | head -n1 ;;
		apt-get) apt_package_semver "$package" ;;
	esac
}

apt_package_semver() {
	apt-cache policy "$1" 2>/dev/null \
		| awk '$1 == "Candidate:" { print $2 }' | parse_semver | head -n1
}

package_semver() {
	if declare -f "$1_package_semver" >/dev/null; then
		"$1_package_semver" || (echo "Failed to get semver for based on custom script: $1" >&2 && return 1)
	else
		local manager native_package
		manager=$(detect_package_manager) || return 1
		native_package=$(native_package_names "$1" "$manager")
		package_manager_semver "$native_package" "$manager" || (echo "Failed to get semver for: $1" >&2 && return 1)
	fi
}

install_explicitly() {
	local fallback=${3:--} fallback_package=${4:--}
	if [ "$fallback" != - ]; then
		echo "Installing $1 $2 via $fallback ($fallback_package)"
		case "$fallback" in
			cargo) cargo install "$fallback_package" -q --locked --version "$2" ;;
			go) go install "$fallback_package@v$2" ;;
			npm) npm_install_user "$fallback_package@$2" ;;
			*)
				echo "Unknown package fallback: $fallback" >&2
				return 1
				;;
		esac
	elif declare -f "install_$1_from_release" >/dev/null; then
		echo "Installing $1 $2 from release"
		"install_$1_from_release" "$2"
	elif declare -f "install_$1_from_source" >/dev/null; then
		echo "Installing $1 $2 from source"
		"install_$1_from_source" "$2"
	elif declare -f "install_$1_package" >/dev/null; then
		"install_$1_package" "$2"
	else
		echo "Unable to install: $1" >&2
		return 1
	fi
}

install_package() {
	local package=$1
	local version=$2
	local fallback=${3:--} fallback_package=${4:--} tried_direct=0
	local minimum=${5:-$version} compatible=${6:-} installed
	if [ "$fallback" != - ] || declare -F "install_${package}_from_release" >/dev/null \
		|| declare -F "install_${package}_from_source" >/dev/null; then
		if install_explicitly "$package" "$version" "$fallback" "$fallback_package"; then
			hash -r
			installed=$(installed_semver "$package") || installed=""
			if [ -n "$installed" ] && package_version_satisfies "$installed" "$minimum" "$compatible"; then
				return 0
			fi
		fi
		tried_direct=1
		printf 'Direct install did not provide %s compatible with %s. Checking system packages.\n' "$package" "${compatible:->=$minimum}" >&2
	fi
	local package_version
	package_version=$(package_semver "$package") || package_version=""

	if [ -z "$package_version" ]; then
		echo "$package is not found in package manager"
	elif package_version_satisfies "$package_version" "$version" "$compatible"; then
		echo "$package $package_version is available in package manager"
		if install_from_package_manager "$package" "$version"; then
			hash -r
			installed=$(installed_semver "$package") || installed=""
			if [ -n "$installed" ] && package_version_satisfies "$installed" "$version" "$compatible"; then
				return 0
			fi
		fi
	else
		echo "$package needs a compatible version (system candidate $package_version; required ${compatible:->=$version})"
	fi

	[ "$tried_direct" -eq 0 ] || return 1
	install_explicitly "$package" "$version" "$fallback" "$fallback_package"
}

current_heuristic_semver() {
	("$1" --version | parse_semver | head -n1) 2>/dev/null || return 1
}

installed_semver() {
	if [ "$1" = bun ]; then
		bun_current_semver
		return
	fi
	if [ "$1" = direnv ]; then
		# Do not mistake a release candidate for a supported stable release.
		direnv version 2>/dev/null | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$'
		return
	fi
	if [ "$1" = mmdc ]; then
		# Bootstrap and the launcher can see different Node installations on PATH.
		local managed="$HOME/.local/share/mermaid-cli/bin/mmdc"
		[ -x "$managed" ] || return 1
		current_heuristic_semver "$managed"
		return
	fi
	if [ "$1" = pi ]; then
		# Only a launcher installed from the standalone release satisfies bootstrap.
		local launcher="$HOME/.local/bin/pi" target
		target=$(readlink "$launcher") || return 1
		case "$target" in "$HOME"/.local/share/pi-standalone/*/pi/pi) ;; *) return 1 ;; esac
		"$launcher" --version 2>/dev/null | parse_semver | head -n1
		return
	fi
	explicit_current_semver "$1" || current_heuristic_semver "$1" || go_binary_semver "$1"
}

go_binary_semver() {
	local binary
	binary=$(command -v "$1") || return 1
	command -v go >/dev/null || return 1
	go version -m "$binary" 2>/dev/null | awk '$1 == "mod" { print $3 }' | parse_semver | head -n1
}

explicit_current_semver() {
	if declare -f "$1_current_semver" >/dev/null; then
		"$1_current_semver"
	else
		return 1
	fi
}

# Explicit package ranges use the same evaluator as catalog validation.
# Keep the minimum-only path independent of Python for the initial runtime install.
package_version_satisfies() {
	if [ -z "${3:-}" ]; then
		semver_ge "$1" "$2"
		return
	fi
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd) || return 1
	python3 "$root/scripts/dotfiles-config.py" --check-compatible "$1" "$3"
}

install_package_version() {
	local package=$1
	local min_version=$2
	local preferred_version=${3:-$min_version}
	local compatible=${6:-} current_version
	current_version=$(installed_semver "$package") || current_version=""

	if [ -n "$current_version" ]; then
		echo "Package $package is already installed at version $current_version"

		if package_version_satisfies "$current_version" "$min_version" "$compatible"; then
			echo "$package $current_version satisfies ${compatible:->=$min_version}"
			return 0
		fi
	fi

	# install package to preferred version
	install_package "$package" "$preferred_version" "${4:--}" "${5:--}" "$min_version" "$compatible" || return 1
	hash -r
	current_version=$(installed_semver "$package") || current_version=""
	if [ -z "$current_version" ] || ! package_version_satisfies "$current_version" "$min_version" "$compatible"; then
		echo "Failed to install $package compatible with ${compatible:->=$min_version} (found ${current_version:-none})" >&2
		return 1
	fi
	echo "Installed $package $current_version"
}
