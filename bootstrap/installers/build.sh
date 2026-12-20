#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_build_dependencies() {
	local manager package names
	if [ "${os:?bootstrap platform is required}" = macos ]; then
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
