#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

install_bsdtar_rocky_archive() (
	local ID='' version release arch installed library_arch package stage signature identity rocky_release
	# A pinned libarchive can predate the OS minor and the active repositories.
	# shellcheck disable=SC1091
	source /etc/os-release || return 1
	if [ "$ID" != rocky ]; then
		echo 'No archived bsdtar fallback is available for this distribution' >&2
		return 1
	fi
	arch=$(uname -m) || return 1
	case "$arch" in
		x86_64 | aarch64) ;;
		*)
			echo "Unsupported bsdtar architecture: $arch" >&2
			return 1
			;;
	esac
	installed=$(rpm -q --qf '%{VERSION} %{RELEASE} %{ARCH}\n' "libarchive.$arch") || return 1
	read -r version release library_arch <<<"$installed"
	if [[ ! $version =~ ^[0-9]+(\.[0-9]+)+$ || ! $release =~ ^[[:alnum:]_.+]+$ || $library_arch != "$arch" ]]; then
		echo 'Cannot determine the installed libarchive package identity' >&2
		return 1
	fi
	if [[ $release =~ \.el([0-9]+)_([0-9]+)(\.[[:alnum:]_.+]+)?$ ]]; then
		rocky_release="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
	else
		echo "Cannot map libarchive release $release to a Rocky archive" >&2
		return 1
	fi
	package="bsdtar-$version-$release.$arch"
	stage=$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-bsdtar.XXXXXXXX") || return 1
	trap 'rm -rf "$stage"' EXIT
	curl -fsSL --proto '=https' --proto-redir '=https' \
		"https://dl.rockylinux.org/vault/rocky/$rocky_release/BaseOS/$arch/os/Packages/b/$package.rpm" \
		-o "$stage/$package.rpm" || return 1
	signature=$(LC_ALL=C rpm --checksig "$stage/$package.rpm") || return 1
	case "$signature" in
		*": digests signatures OK") ;;
		*)
			echo 'Archived bsdtar RPM lacks a trusted signature' >&2
			return 1
			;;
	esac
	identity=$(rpm -qp --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}' "$stage/$package.rpm") || return 1
	if [ "$identity" != "$package" ]; then
		echo "Archived bsdtar RPM identity differs from $package" >&2
		return 1
	fi
	bootstrap_sudo dnf install -y --setopt=localpkg_gpgcheck=1 "$stage/$package.rpm"
)

install_bsdtar_package() {
	if command -v bsdtar >/dev/null; then
		return 0
	fi
	local manager
	manager=$(detect_package_manager brew dnf apt-get pacman) || {
		echo 'Install bsdtar before installing patched Git' >&2
		return 1
	}
	if [ "$manager" = dnf ]; then
		install_native_packages "$manager" bsdtar || install_bsdtar_rocky_archive
	else
		install_native_packages "$manager" bsdtar
	fi
}

install_imagemagick_package() {
	# NOTE: ImageMagick 6 provides convert; version 7 provides magick.
	if command -v magick >/dev/null || command -v convert >/dev/null; then
		return 0
	fi
	local manager
	manager=$(detect_package_manager) || return 1
	install_native_packages "$manager" imagemagick
}

install_fd_package() {
	# Check if fd is already installed and working
	if command -v fd &>/dev/null; then
		echo "fd already installed, skipping package manager installation"
		return 0
	fi

	local manager
	manager=$(detect_package_manager) || return 1
	if [ "$manager" = dnf ]; then
		# For dnf systems, prefer cargo installation if there are conflicts
		if rpm -qa | grep -q "^fd-"; then
			echo "Existing fd package found, will install via cargo to avoid conflict"
			return 1 # This will trigger the fallback to cargo installation
		fi
	fi
	install_native_packages "$manager" fd
}

install_gh_package() {
	local manager
	manager=$(detect_package_manager) || {
		echo "No supported package manager found for gh installation" >&2
		return 1
	}
	case "$manager" in
		dnf)
			bootstrap_sudo dnf install 'dnf-command(config-manager)' || return 1
			bootstrap_sudo dnf config-manager --add-repo https://cli.github.com/packages/rpm/gh-cli.repo || return 1
			bootstrap_sudo dnf install --repo gh-cli -y "$(native_package_names gh "$manager")" || return 1
			;;
		apt-get)
			curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | bootstrap_sudo dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg || return 1
			echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | bootstrap_sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null || return 1
			bootstrap_sudo apt update || return 1
			install_native_packages "$manager" gh || return 1
			;;
		*) install_native_packages "$manager" gh || return 1 ;;
	esac

	# Check if gh is authenticated
	setup_gh_auth
}

setup_gh_auth() {
	if ! command -v gh &>/dev/null; then
		echo "gh command not found, skipping authentication setup"
		return 0
	fi

	# Check if already authenticated
	if gh auth status &>/dev/null; then
		echo "GitHub CLI already authenticated"
		install_gh_extensions
	elif [ "${bootstrap_capturing:-0}" = 1 ]; then
		bootstrap_clear_progress
		prompt_gh_auth >&9 2>&9
	else
		prompt_gh_auth
	fi
}

prompt_gh_auth() {
	printf 'GitHub CLI is not authenticated. Run gh auth login to sign in.\n'
	local reply
	if [ -t 0 ] && read -r -p "Authenticate with GitHub now? (y/n): " reply && [[ $reply =~ ^[Yy]$ ]]; then
		gh auth login && install_gh_extensions
	fi
}

install_gh_extensions() {
	echo "Installing GitHub CLI extensions..."

	# Install copilot extension if not already installed
	if gh copilot --help >/dev/null 2>&1; then
		echo "GitHub Copilot already available"
	elif ! gh extension list | grep -q "github/gh-copilot"; then
		gh extension install github/gh-copilot || echo "Failed to install gh-copilot extension"
	else
		echo "gh-copilot extension already installed"
	fi

	# Install models extension if not already installed
	if ! gh extension list | grep -q "github/gh-models"; then
		gh extension install https://github.com/github/gh-models || echo "Failed to install gh-models extension"
	else
		echo "gh-models extension already installed"
	fi
}

install_luacheck_package() {
	if command -v luarocks >/dev/null && luarocks install --tree "$HOME/.local" luacheck; then
		"$HOME/.local/bin/luacheck" --version
		return
	fi
	local manager
	manager=$(detect_package_manager brew apt-get pacman dnf) || {
		echo 'Install Luacheck with LuaRocks, then rerun make install.' >&2
		return 1
	}
	install_native_packages "$manager" luacheck || return 1
	if [ "$manager" = dnf ]; then
		luarocks install --tree "$HOME/.local" luacheck || return 1
		"$HOME/.local/bin/luacheck" --version
	fi
}

install_build_dependencies() {
	local manager package names
	if [ "$os" = macos ]; then
		manager=brew
	else
		[ "$os" = linux ] || return 0
		manager=$(detect_package_manager dnf apt-get pacman) || {
			echo 'Unsupported Linux package manager for build dependencies' >&2
			return 1
		}
	fi
	names=$(native_package_names build "$manager" "") || {
		printf 'No build packages defined for %s\n' "$manager" >&2
		return 1
	}
	local packages=() missing=()
	IFS=' ' read -r -a packages <<<"$names"
	if [ "$manager" = brew ]; then
		package_manager_install "$manager" "${packages[@]}"
		return
	fi
	for package in "${packages[@]}"; do
		case "$manager" in
			dnf) rpm -q --whatprovides "$package" >/dev/null 2>&1 && continue ;;
			apt-get) dpkg-query -W -f='${db:Status-Status}\n' "$package" 2>/dev/null | grep -Fx installed >/dev/null && continue ;;
			pacman) pacman -Q "$package" >/dev/null 2>&1 && continue ;;
		esac
		missing+=("$package")
	done
	[ "${#missing[@]}" -gt 0 ] || return 0
	if [ "$manager" = apt-get ]; then
		bootstrap_sudo apt-get update || return 1
	fi
	package_manager_install "$manager" "${missing[@]}"
}

install_macos_window_tool() {
	local tap=koekeishiya/formulae
	[ "$os" = macos ] || {
		echo "$1 requires macOS" >&2
		return 1
	}
	command -v "$1" >/dev/null && return 0
	if [ "$1" = borders ]; then
		local macos_version
		macos_version=$(sw_vers -productVersion) || return 1
		if [ "${macos_version%%.*}" -lt 14 ]; then
			echo "Skipping borders, which requires macOS 14 or later."
			return 0
		fi
		tap=FelixKratz/formulae
	fi
	command -v brew >/dev/null || {
		echo "Homebrew is required to install $1" >&2
		return 1
	}
	brew install "$tap/$1"
}
