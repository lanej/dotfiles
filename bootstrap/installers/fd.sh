#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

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
