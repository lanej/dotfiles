#!/bin/bash

os=$(uname -s | tr '[:upper:]' '[:lower:]' | sed 's,^darwin$,macos,') # macos or linux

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

semver_ge() {
	local installed_version="$1"
	local required_version="$2"

	# Split versions into components - more compatible approach
	local installed_major installed_minor installed_patch
	local required_major required_minor required_patch

	# Parse installed version
	IFS=. read -r installed_major installed_minor installed_patch <<<"$installed_version"

	# Parse required version
	IFS=. read -r required_major required_minor required_patch <<<"$required_version"

	# Set defaults for missing components
	installed_major=${installed_major:-0}
	installed_minor=${installed_minor:-0}
	installed_patch=${installed_patch:-0}
	required_major=${required_major:-0}
	required_minor=${required_minor:-0}
	required_patch=${required_patch:-0}

	# Convert to numbers and compare
	if [ "$installed_major" -gt "$required_major" ]; then
		return 0
	elif [ "$installed_major" -lt "$required_major" ]; then
		return 1
	elif [ "$installed_minor" -gt "$required_minor" ]; then
		return 0
	elif [ "$installed_minor" -lt "$required_minor" ]; then
		return 1
	elif [ "$installed_patch" -ge "$required_patch" ]; then
		return 0
	else
		return 1
	fi
}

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

parse_semver() {
	grep -Eo '[0-9]+\.[0-9]+(\.[0-9]+)?'
}

current_heuristic_semver() {
	("$1" --version | parse_semver | head -n1) 2>/dev/null || return 1
}

neovim_current_semver() {
	nvim --version 2>/dev/null | head -n1 | parse_semver | head -n1
}

ripgrep_current_semver() {
	rg --version 2>/dev/null | head -n1 | parse_semver | head -n1
}

skim_current_semver() {
	sk --version 2>/dev/null | parse_semver
}

git-delta_current_semver() {
	delta --version 2>/dev/null | parse_semver
}

git-crypt_current_semver() {
	git-crypt version 2>/dev/null | parse_semver | head -n1
}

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
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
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

install_glow_from_source() {
	GOBIN="$HOME/.local/bin" go install "charm.land/glow/v3@v$1"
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
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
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

# A generated projection keeps the minimal bootstrap independent of TOML/Python.
load_bootstrap_versions() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	# shellcheck source=bootstrap/versions.sh
	source "$root/bootstrap/versions.sh"
}

load_native_packages() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	DOTFILES_NATIVE_PACKAGES=$(python3 "$root/scripts/dotfiles-config.py" --format native-packages)
}

load_dotfiles_config() {
	local dotfiles_root resolved
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	resolved=$(python3 "$dotfiles_root/scripts/dotfiles-config.py" --platform "$os" --format shell) || return 1
	# The resolver validates the plan and shell-quotes every emitted value.
	eval "$resolved"
}

rasterminal_gcc_toolset() {
	local candidate selected='' version latest=8
	for candidate in /opt/rh/gcc-toolset-*/root/usr/bin/g++; do
		[ -x "$candidate" ] || continue
		version=$("$candidate" -dumpversion) || continue
		if [[ "$version" =~ ^[0-9]+$ ]] && [ "$version" -gt "$latest" ]; then
			selected=$candidate
			latest=$version
		fi
	done
	[ -n "$selected" ] || return 1
	printf '%s\n' "$selected"
}

install_rasterminal() (
	local version=$1 stage target digest url binary arch
	if command -v rasterminal >/dev/null && [[ "$(rasterminal --version 2>/dev/null)" == "rasterminal $version"$'\n'* ]]; then
		return 0
	fi
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	arch=$(uname -m)
	case "$os:$arch" in
		linux:x86_64)
			target=linux-x86_64
			digest=7a3ad52a2248e91043b1bcca2430cfadc3b2d92c6718fc330b09478485450fc0
			;;
		macos:arm64)
			target=macos-arm64
			digest=950d9cbcfcda2e9120dfb12c5d9406efec362066b951b9d0f76f7151ea5d627f
			;;
	esac
	download_rasterminal() {
		curl -fsSL --retry 3 "$1" -o "$stage/viewer.tar.gz" || return 1
		printf '%s  %s\n' "$2" "$stage/viewer.tar.gz" >"$stage/checksum"
		if command -v sha256sum >/dev/null; then
			sha256sum -c "$stage/checksum" || return 1
		else
			shasum -a 256 -c "$stage/checksum" || return 1
		fi
		tar -xzf "$stage/viewer.tar.gz" -C "$stage" --strip-components=1
	}
	if [ -n "${target:-}" ]; then
		url="https://github.com/PavolUlicny/rasterminal/releases/download/v$version"
		download_rasterminal "$url/rasterminal-v$version-$target.tar.gz" "$digest" || exit 1
		binary=$stage/rasterminal
	fi
	# The Linux release needs glibc 2.38. Build locally on older hosts and other CPUs.
	if [ -z "${binary:-}" ] || ! "$binary" --version >/dev/null 2>&1; then
		download_rasterminal "https://codeload.github.com/PavolUlicny/rasterminal/tar.gz/refs/tags/v$version" \
			ee1f8383c03b10e259a418ecdaccdbadd0fe041cc5f26906b1346cd18f82d249 || exit 1
		local cmake=(cmake) flags=() current compiler
		current=$(cmake --version 2>/dev/null | parse_semver | head -n1) || current=
		load_bootstrap_versions || exit 1
		if [ -z "$current" ] || ! semver_ge "$current" "$BOOTSTRAP_CMAKE_MINIMUM"; then
			cmake=(uvx --from "cmake==$BOOTSTRAP_CMAKE_VERSION" cmake)
		fi
		if [ "$os" = linux ] && [[ "$(c++ -dumpversion)" == 8* ]]; then
			if [ -z "${CXX:-}" ]; then
				compiler=$(rasterminal_gcc_toolset) || {
					echo 'Rasterminal requires a newer C++ compiler: install a GCC toolset or select one with CXX.' >&2
					exit 1
				}
				# Use the toolset driver so its headers and C++ libraries stay paired.
				flags+=("-DCMAKE_CXX_COMPILER=$compiler")
			else
				flags+=("-DCMAKE_CXX_STANDARD_LIBRARIES=-lstdc++fs")
			fi
		fi
		"${cmake[@]}" -S "$stage" -B "$stage/build" -DRASTERMINAL_BUILD_TESTS=OFF "${flags[@]}" || exit 1
		"${cmake[@]}" --build "$stage/build" --target rasterminal --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-4}" || exit 1
		binary=$stage/build/rasterminal
	fi
	[[ "$("$binary" --version)" == "rasterminal $version"$'\n'* ]] || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$binary" "$HOME/.local/bin/rasterminal.new" || exit 1
	mv -f "$HOME/.local/bin/rasterminal.new" "$HOME/.local/bin/rasterminal"
)

install_zellij_runtime() {
	# OSC 7501 is merged on main but absent from stable 0.45.1:
	# https://github.com/zellij-org/zellij/pull/5734
	# Pin lanej/zellij with our native fixes until a stable release includes both.
	local dotfiles_root
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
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

install_lumis_from_release() (
	local arch target stage archive url bin
	case "$(uname -m)" in
		arm64 | aarch64) arch=aarch64 ;;
		x86_64) arch=x86_64 ;;
		*)
			printf '%s\n' 'Unsupported Lumis architecture' >&2
			exit 1
			;;
	esac
	case "$(uname -s)" in
		Darwin) target="$arch-apple-darwin" ;;
		Linux) target="$arch-unknown-linux-musl" ;;
		*)
			printf '%s\n' 'Unsupported Lumis OS' >&2
			exit 1
			;;
	esac
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	archive="lumis-$target.tar.gz"
	url="https://github.com/leandrocp/lumis/releases/download/cargo-lumis-cli/v$1"
	curl -fsSL "$url/$archive" -o "$stage/$archive" || exit 1
	curl -fsSL "$url/lumis-$target.sha256" -o "$stage/$archive.sha256" || exit 1
	if command -v sha256sum >/dev/null; then
		(cd "$stage" && sha256sum -c "$archive.sha256") || exit 1
	else
		(cd "$stage" && shasum -a 256 -c "$archive.sha256") || exit 1
	fi
	tar -xzf "$stage/$archive" -C "$stage" -- lumis || exit 1
	"$stage/lumis" --version || exit 1
	bin=${2:-"$HOME/.local/bin"}
	mkdir -p "$bin" || exit 1
	install -m 755 "$stage/lumis" "$bin/lumis.new" || exit 1
	mv -f "$bin/lumis.new" "$bin/lumis"
)

install_shfmt_from_release() {
	GOBIN="$HOME/.local/bin" go install "mvdan.cc/sh/v3/cmd/shfmt@v$1"
}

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
	sh "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/install-pi" "$1"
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

gopls_current_semver() {
	gopls version 2>/dev/null | parse_semver
}

gotestsum_current_semver() {
	gotestsum --version 2>/dev/null | parse_semver
}

install_zsh-autosuggestions_from_source() {
	if [ ! -d "$HOME/.zsh/plugins/zsh-autosuggestions" ]; then
		git clone --depth 1 https://github.com/zsh-users/zsh-autosuggestions.git "$HOME/.zsh/plugins/zsh-autosuggestions"
	fi

	git -C "$HOME/.zsh/plugins/zsh-autosuggestions" fetch --tags --force
	git -C "$HOME/.zsh/plugins/zsh-autosuggestions" checkout -f "v$1"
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

install_direnv_from_release() (
	local stage release_os arch bin="$HOME/.local/bin"
	case "$os" in
		macos) release_os=darwin ;;
		linux) release_os=linux ;;
		*)
			printf 'Unsupported direnv OS: %s\n' "$os" >&2
			exit 1
			;;
	esac
	case "$(uname -m)" in
		x86_64) arch=amd64 ;;
		arm64 | aarch64) arch=arm64 ;;
		i386 | i686) arch=386 ;;
		armv7l) arch=arm ;;
		*)
			printf 'Unsupported direnv architecture\n' >&2
			exit 1
			;;
	esac
	mkdir -p "$bin" || exit 1
	stage=$(mktemp -d "$bin/.direnv-XXXXXXXX") || exit 1
	trap 'rm -rf "$stage"' EXIT
	curl -fsSL "https://github.com/direnv/direnv/releases/download/v$1/direnv.$release_os-$arch" \
		-o "$stage/direnv" || exit 1
	chmod 755 "$stage/direnv" || exit 1
	[ "$("$stage/direnv" version)" = "$1" ] || {
		printf 'Downloaded direnv does not report version %s\n' "$1" >&2
		exit 1
	}
	mv -f "$stage/direnv" "$bin/direnv"
)

install_uv_from_release() (
	uv_stage=$(mktemp) || exit 1
	trap 'rm -f "$uv_stage"' EXIT
	curl -fsSL "https://github.com/astral-sh/uv/releases/download/$1/uv-installer.sh" \
		-o "$uv_stage" || exit 1
	UV_INSTALL_DIR="$HOME/.local/bin" UV_NO_MODIFY_PATH=1 sh "$uv_stage" || exit 1
	"$HOME/.local/bin/uv" --version || exit 1
)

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

prepare_bootstrap_environment() {
	mkdir -p "$HOME/.local/bin" || return 1
	export GOPATH="${GOPATH:-$HOME/.local/go}"
	export PATH="$HOME/.local/bin:$HOME/.cargo/bin:${GOPATH%%:*}/bin:/usr/local/go/bin:$PATH"
	# Dev VM images provide Go outside PATH.
	if ! command -v go >/dev/null; then
		local go_binary go_version
		for go_binary in /opt/golang*/bin/go; do
			[ -x "$go_binary" ] || continue
			go_version=$("$go_binary" version | parse_semver | head -n1) || return 1
			load_bootstrap_versions || return 1
			if semver_ge "$go_version" "$BOOTSTRAP_GO_MINIMUM"; then
				ln -fs "$go_binary" "$HOME/.local/bin/go" || return 1
				ln -fs "$(dirname "$go_binary")/gofmt" "$HOME/.local/bin/gofmt" || return 1
				break
			fi
		done
	fi
	# Reuse an NVM default without changing the checked-in shell profiles.
	if [ -s "$HOME/.nvm/nvm.sh" ]; then
		export NVM_DIR="$HOME/.nvm"
		# NOTE: NVM generates this file outside the repository.
		# shellcheck disable=SC1091
		source "$NVM_DIR/nvm.sh" || return 1
		if [ -n "${NVM_BIN:-}" ]; then
			export PATH="$NVM_BIN:$PATH"
			hash -r
		fi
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
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	tic -x -o "$HOME/.terminfo" "$root/kitty/kitty.terminfo" || return 1
	infocmp -A "$HOME/.terminfo" xterm-kitty >/dev/null || return 1
}

setup_neovim() (
	local root staging
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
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

install_config_runtime() {
	# The configuration parser needs Python 3.11+ even on older system images.
	load_bootstrap_versions || return 1
	install_package_version uv "$BOOTSTRAP_UV_VERSION" || return 1
	uv python install "$BOOTSTRAP_PYTHON_VERSION" --default || return 1
	hash -r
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

tool_failed() {
	case " ${failed_tools:-} " in
		*" $1 "*) return 0 ;;
		*) return 1 ;;
	esac
}

failed_tool_dependency() {
	local name dependencies dependency
	while IFS=: read -r name dependencies _; do
		[ "$name" = "$1" ] || continue
		for dependency in ${dependencies//,/ }; do
			if tool_failed "$dependency"; then
				printf '%s\n' "$dependency"
				return 0
			fi
		done
		break
	done <<<"${DOTFILES_INSTALL_STEPS:-}"
	return 1
}

install_tool() {
	local tool=$1 installer=$2 package=$3 version=$4 fallback=$5 fallback_package=$6 dotfiles_root=$7
	local current_npm_version go_bin compatible=${8:-}
	case "$installer" in
		npm)
			current_npm_version=$(npm list --global --prefix "$HOME/.local" "$package" --depth=0 --json 2>/dev/null | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>console.log(JSON.parse(s).dependencies?.[process.argv[1]]?.version || ""))' "$package") || current_npm_version=
			if [ "$current_npm_version" != "$version" ]; then
				npm install --global --prefix "$HOME/.local" "$package@$version" || return 1
			fi
			;;
		package) install_package_version "$package" "$version" "$version" "$fallback" "$fallback_package" "$compatible" || return 1 ;;
		system | system-batch)
			if ! command -v "$package" >/dev/null; then
				install_from_package_manager "$package" || return 1
			fi
			;;
		config) ;;
		build) install_build_dependencies || return 1 ;;
		rust) install_rust_runtime "$version" || return 1 ;;
		go)
			install_package_version go "$version" || return 1
			go_bin=$(go env GOBIN) || return 1
			if [ -z "$go_bin" ]; then
				go_bin=$(go env GOPATH) || return 1
				go_bin="${go_bin%%:*}/bin"
			fi
			# Keep the selected Node runtime and dotfiles tools ahead of older Go binaries.
			export PATH="${NVM_BIN:+$NVM_BIN:}$HOME/.local/bin:$go_bin:$PATH"
			;;
		rasterminal) install_rasterminal "$version" || return 1 ;;
		zellij) install_zellij_runtime || return 1 ;;
		tectonic) install_tectonic "$version" || return 1 ;;
		font) install_hack_nerd_font || return 1 ;;
		stagehand)
			sh "$dotfiles_root/scripts/install-stagehand" "$version" || return 1
			;;
		git-worktree-hooks)
			local git_archive_args=()
			if [ -n "${DOTFILES_GIT_WORKTREE_HOOKS_ARCHIVE:-}" ]; then
				git_archive_args=(--archive "$DOTFILES_GIT_WORKTREE_HOOKS_ARCHIVE")
			fi
			bash "$dotfiles_root/scripts/install-git-worktree-hooks.sh" "${git_archive_args[@]}" || return 1
			;;
		approval-cli)
			python3 "$dotfiles_root/scripts/install-approval-cli.py" "$tool" || return 1
			;;
		source-code)
			python3 "$dotfiles_root/scripts/install-source-code.py" install || return 1
			;;
		studio)
			python3 "$dotfiles_root/scripts/install-studio.py" || return 1
			;;
		publisher)
			python3 "$dotfiles_root/scripts/install-publisher.py" || return 1
			;;
		macos-window-tool) install_macos_window_tool "$tool" || return 1 ;;
		*)
			echo "Unknown tool installer: $installer" >&2
			return 1
			;;
	esac
}

flush_system_packages() {
	[ "${#system_packages[@]}" -gt 0 ] || return 0
	bootstrap_tool_progress "Install system packages"
	local index package tool
	if ! install_system_batch "${system_packages[@]}"; then
		for index in "${!system_packages[@]}"; do
			package=${system_packages[index]}
			tool=${system_tools[index]}
			if command -v "$package" >/dev/null; then
				continue
			fi
			if ! install_from_package_manager "$package" || ! command -v "$package" >/dev/null; then
				printf 'Failed to install %s (required command: %s)\n' "$tool" "$package" >&2
				failed_tools="${failed_tools:-} $tool"
			fi
		done
	fi
	system_packages=()
	system_tools=()
}

install_dependencies() {
	install_plan_ready=0
	failed_tools=''
	bootstrap_install_task "Failed to install uv or Python" install_config_runtime || return 1
	load_dotfiles_config || return 1
	local tool installer package version fallback fallback_package compatible dotfiles_root requirements dependency preparation_failures
	local system_packages=() system_tools=()
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	if dotfiles_has_tool studio || dotfiles_has_tool publisher; then
		# Read every available selected project's minimum before choosing one shared runtime.
		requirements=$(mktemp) || return 1
		if ! preparation_failures=$(python3 "$dotfiles_root/scripts/prepare-project-runtimes.py" --keep-going --tools "$DOTFILES_TOOLS" --output "$requirements"); then
			rm -f "$requirements"
			return 1
		fi
		if ! DOTFILES_RUNTIME_REQUIREMENTS_FILE="$requirements" load_dotfiles_config; then
			rm -f "$requirements"
			return 1
		fi
		rm -f "$requirements"
		failed_tools="${preparation_failures//$'\n'/ }"
	fi
	install_plan_ready=1
	while IFS=$'\t' read -r tool installer package version fallback fallback_package compatible <&8; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		if [ "$installer" = system-batch ] && ! declare -f "install_${package}_package" >/dev/null; then
			if ! command -v "$package" >/dev/null; then
				system_packages+=("$package")
				system_tools+=("$tool")
			fi
			continue
		fi
		flush_system_packages
		if dependency=$(failed_tool_dependency "$tool"); then
			printf 'Skipped %s: prerequisite %s did not install\n' "$tool" "$dependency" >&2
			failed_tools="${failed_tools:-} $tool"
			continue
		fi
		bootstrap_tool_progress "Install $tool"
		if [ "${DOTFILES_BOOTSTRAP_VERBOSE:-0}" = 1 ]; then
			printf 'Configuring tool: %s\n' "$tool"
		fi
		if ! bootstrap_install_task "Failed to install $tool" install_tool "$tool" "$installer" "$package" "$version" "$fallback" "$fallback_package" "$dotfiles_root" "$compatible"; then
			failed_tools="${failed_tools:-} $tool"
		fi
	done 8<<<"$DOTFILES_INSTALL_PLAN"
	flush_system_packages
	[ -z "${failed_tools:-}" ]
}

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

setup_bedrock_credentials() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	uv run --no-project python "$root/scripts/setup-bedrock-credentials.py"
}

run_install_hook() {
	local hook=$1 configuration_root=$2
	case "$hook" in
		directory-picker) make -C "$configuration_root" directory-picker || return 1 ;;
		github-auth) setup_gh_auth || return 1 ;;
		bedrock-credentials) setup_bedrock_credentials || return 1 ;;
		bedrock-router) make -C "$configuration_root" bedrock-router UV="$(command -v uv)" || return 1 ;;
		agent-status-broker) make -C "$configuration_root" agent-status-broker || return 1 ;;
		kitty-terminfo) setup_kitty_terminfo || return 1 ;;
		kitty-native-hints) make -C "$configuration_root" kitty-native-hints || return 1 ;;
		neovim) setup_neovim || return 1 ;;
		lumis-queries) python3 "$configuration_root/scripts/lumis-queries.py" --download || return 1 ;;
		atuin-sync) setup_atuin_sync "$configuration_root" || return 1 ;;
		zellij-status)
			if [ "$DOTFILES_ZELLIJ_SOURCE" != release ]; then
				make -C "$configuration_root" zellij-status || return 1
				make -C "$configuration_root" zellij-config || return 1
			fi
			;;
		zellij-copy-hop)
			if [ "$DOTFILES_ZELLIJ_SOURCE" = patched ]; then
				make -C "$configuration_root" zellij-copy-hop || return 1
			fi
			;;
		sql-formatters) make -C "$configuration_root" sql-formatters UV="$(command -v uv)" || return 1 ;;
		*)
			echo "Unknown setup hook: $hook" >&2
			return 1
			;;
	esac
}

run_configured_hooks() {
	local hooks=$1 configuration_root=${2:-$HOME/.files} hook failed=0
	for hook in ${hooks//,/ }; do
		if ! bootstrap_install_task "Failed setup hook: $hook" run_install_hook "$hook" "$configuration_root"; then
			failed=1
		fi
	done
	return "$failed"
}

prepare_install_integrations() {
	local root=$1 tool dependencies prepare setup post hook dependency
	local seen=' ' failed_hooks=' '
	while IFS=: read -r tool dependencies prepare setup post <&8; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		if dependency=$(failed_tool_dependency "$tool"); then
			printf 'Skipped configuration for %s: prerequisite %s is incomplete\n' "$tool" "$dependency" >&2
			failed_tools="${failed_tools:-} $tool"
			continue
		fi
		for hook in ${prepare//,/ }; do
			if [[ $seen != *" $hook "* ]]; then
				seen+="$hook "
				if ! run_configured_hooks "$hook" "$root"; then
					failed_hooks+="$hook "
				fi
			fi
			if [[ $failed_hooks == *" $hook "* ]]; then
				failed_tools="${failed_tools:-} $tool"
				break
			fi
		done
	done 8<<<"${DOTFILES_INSTALL_STEPS:-}"
	[ "$failed_hooks" = ' ' ]
}

available_install_steps() {
	local phase=$1 tool dependencies prepare setup post target targets seen=' '
	while IFS=: read -r tool dependencies prepare setup post; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		case "$phase" in
			setup) targets=$setup ;;
			post) targets=$post ;;
		esac
		for target in ${targets//,/ }; do
			if [[ $seen != *" $target "* ]]; then
				seen+="$target "
				printf '%s\n' "$target"
			fi
		done
	done <<<"${DOTFILES_INSTALL_STEPS:-}"
}

dotfiles_has_tool() {
	case ",$DOTFILES_TOOLS," in
		*",$1,"*) return 0 ;;
		*) return 1 ;;
	esac
}

post_install_setup() {
	local root=$1 hooks
	hooks=$(available_install_steps post)
	run_configured_hooks "${hooks//$'\n'/,}" "$root"
}

bootstrap_clear_progress() {
	if [ "$bootstrap_terminal" = 1 ]; then
		printf '\r\033[K' >&9
	fi
}

bootstrap_progress() {
	local mark=$1 label=$2 tone=$3
	if [ "$bootstrap_terminal" = 0 ]; then
		printf '[%d/%d] %s\n' "$bootstrap_done" "$bootstrap_total" "$label" >&9
		return
	fi
	local cells=16 position fill=0 line bar='' remaining reset=''
	if [ "$bootstrap_columns" -lt 36 ]; then
		cells=4
	elif [ "$bootstrap_columns" -lt 48 ]; then
		cells=8
	fi
	fill=$((cells * bootstrap_done / bootstrap_total))
	for ((position = 0; position < cells; position++)); do
		if [ "$position" -lt "$fill" ]; then
			bar+="$bootstrap_full"
		else
			bar+="$bootstrap_empty"
		fi
	done
	line="$mark $bar $bootstrap_done/$bootstrap_total "
	remaining=$((bootstrap_columns - ${#line} - 1))
	bootstrap_clear_progress
	if [ -z "${NO_COLOR+x}" ]; then
		tone=$(printf '\033[%sm' "$tone")
		reset=$'\033[0m'
	else
		tone=''
	fi
	printf '%s%s%s%.*s' "$tone" "$line" "$reset" "$remaining" "$label" >&9
}

bootstrap_tool_progress() {
	if [ "${bootstrap_capturing:-0}" = 1 ] && [ "$bootstrap_terminal" = 1 ]; then
		bootstrap_progress "$bootstrap_active" "$1" 36
	fi
}

# Keep successful siblings out of a failed phase's diagnostics.
bootstrap_install_task() {
	local failure=$1 status=0
	shift
	if [ "${bootstrap_capturing:-0}" != 1 ]; then
		"$@" || status=$?
		if [ "$status" -ne 0 ]; then
			printf '%s\n' "$failure" >&2
		fi
		return "$status"
	fi
	bootstrap_task_log=$(mktemp "${TMPDIR:-/tmp}/dotfiles-task.XXXXXX") || return 1
	"$@" >"$bootstrap_task_log" 2>&1 || status=$?
	if [ "$status" -ne 0 ]; then
		printf '%s\n' "$failure" >&2
		if ! awk 'NR > 20 || length($0) > 500 { exit 1 }' "$bootstrap_task_log"; then
			tail -n 20 "$bootstrap_task_log" | cut -c 1-500 >&2
			printf '\nFull log: %s\n' "$bootstrap_task_log" >&2
			bootstrap_task_log=''
		else
			cat "$bootstrap_task_log" >&2
		fi
	fi
	if [ -n "$bootstrap_task_log" ]; then
		rm -f -- "$bootstrap_task_log"
		bootstrap_task_log=''
	fi
	return "$status"
}

bootstrap_step() {
	local label=$1 status=0 bootstrap_capturing=0
	shift
	bootstrap_progress "$bootstrap_active" "$label" 36
	if [ "${DOTFILES_BOOTSTRAP_VERBOSE:-0}" != 1 ]; then
		bootstrap_log_phase=$label
		bootstrap_log=$(mktemp "${TMPDIR:-/tmp}/dotfiles-bootstrap.XXXXXX") || return 1
		bootstrap_capturing=1
		"$@" >"$bootstrap_log" 2>&1 || status=$?
	else
		if [ "$bootstrap_terminal" = 1 ]; then
			printf '\n' >&9
		fi
		"$@" || status=$?
	fi
	if [ "$status" -ne 0 ]; then
		bootstrap_progress "$bootstrap_failed" "Failed: $label" 31
		if [ "$bootstrap_terminal" = 1 ]; then
			printf '\n' >&9
		fi
		if [ -n "$bootstrap_log" ]; then
			cat "$bootstrap_log" >&9
		fi
	else
		bootstrap_done=$((bootstrap_done + 1))
	fi
	if [ -n "$bootstrap_log" ]; then
		rm -f -- "$bootstrap_log"
		bootstrap_log=''
	fi
	return "$status"
}

bootstrap_run() {
	local stage=$1 root=$2 setup failed=0
	local bootstrap_done=0 bootstrap_total=5 bootstrap_terminal=0 bootstrap_columns=80
	local bootstrap_active='>' bootstrap_ok='+' bootstrap_failed='x' bootstrap_full='=' bootstrap_empty='-'
	if [ -t 9 ] && [ "${TERM:-dumb}" != dumb ]; then
		bootstrap_terminal=1
		local _rows columns
		read -r _rows columns < <(stty size <&9 2>/dev/null) || columns=''
		if [[ $columns =~ ^[1-9][0-9]*$ ]]; then
			bootstrap_columns=$columns
			if [ "$columns" -lt 20 ]; then
				bootstrap_terminal=0
			fi
		fi
	fi
	case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
		*[uU][tT][fF]-8* | *[uU][tT][fF]8*)
			bootstrap_active='▸' bootstrap_ok='✓' bootstrap_failed='✗' bootstrap_full='▰' bootstrap_empty='▱'
			;;
	esac
	case "$stage" in
		bootstrap)
			bootstrap_total=2
			export PATH="$HOME/.local/bin:$PATH"
			bootstrap_step "Link native config" make -C "$root" base || return 1
			bootstrap_step "Install uv & Python" install_config_runtime || return 1
			;;
		install)
			bootstrap_step "Prepare environment" prepare_bootstrap_environment || return 1
			if ! bootstrap_step "Install tools" install_dependencies; then
				[ "$install_plan_ready" = 1 ] || return 1
				failed=1
			fi
			bootstrap_step "Prepare integrations" prepare_install_integrations "$root" || failed=1
			setup=$(available_install_steps setup)
			if bootstrap_step "Apply configuration" make -C "$root" configure \
				"SELECTED_TARGETS=${setup//$'\n'/ }" "DOTFILES_FAILED_TOOLS=$failed_tools"; then
				bootstrap_step "Finish setup" post_install_setup "$root" || failed=1
			else
				printf 'Skipped post-install hooks because configuration is incomplete.\n' >&9
				failed=1
			fi
			;;
	esac
	if [ "$failed" = 1 ]; then
		bootstrap_clear_progress
		printf 'Dotfiles installation incomplete. Review the failed steps above and rerun.\n' >&9
		return 1
	fi
	bootstrap_progress "$bootstrap_ok" "Complete" 32
	if [ "$bootstrap_terminal" = 1 ]; then
		printf '\n' >&9
	fi
	if [ "$stage" = bootstrap ]; then
		printf 'Bootstrap complete. Run make install to install the selected tool sets.\n'
	else
		printf 'Dotfiles installation completed! Open a new shell to load your configuration.\n'
	fi
}

bootstrap_dotfiles() {
	local stage=${1:-bootstrap} root status=0 update_status=0 install_plan_ready=0 failed_tools=''
	if [ "$#" -gt 1 ] || { [ "$stage" != bootstrap ] && [ "$stage" != install ] && [ "$stage" != sync ]; }; then
		printf 'Usage: bash bootstrap.sh [bootstrap|install|sync]\n' >&2
		return 2
	fi
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	bootstrap_log=''
	bootstrap_task_log=''
	if [ "$stage" != sync ]; then
		bootstrap_run "$stage" "$root" 9>&2
		return
	fi
	# Keep installer diagnostics separate from the updater report.
	bootstrap_run install "$root" 9>&2 >&2 || status=$?
	if [ "$install_plan_ready" != 1 ]; then
		printf 'Project updates skipped: the shared installation plan could not be prepared.\n' >&2
		return "$status"
	fi
	bash "$root/scripts/make/project-update.sh" "$root" --all || update_status=$?
	if [ "$status" -ne 0 ]; then
		return "$status"
	fi
	return "$update_status"
}

bootstrap_exit() {
	local status=$1
	if [ -n "$bootstrap_task_log" ]; then
		printf '\nFull log: %s\n' "$bootstrap_task_log" >&9
	fi
	if [ -z "$bootstrap_log" ]; then
		return
	fi
	if [ "$status" -ne 0 ]; then
		printf '\nFailed: %s\n' "$bootstrap_log_phase" >&9
		cat "$bootstrap_log" >&9
	fi
	rm -f -- "$bootstrap_log"
}

# Sourcing this file exposes installers without starting either stage.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
	set -eo pipefail
	bootstrap_log=''
	bootstrap_task_log=''
	exec 9>&2
	trap 'bootstrap_exit "$?"' EXIT
	bootstrap_dotfiles "$@"
fi
