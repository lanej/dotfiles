#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_imagemagick_package() {
	# NOTE: ImageMagick 6 provides convert; version 7 provides magick.
	if command -v magick >/dev/null || command -v convert >/dev/null; then
		return 0
	fi
	local manager
	manager=$(detect_package_manager) || return 1
	install_native_packages "$manager" imagemagick
}
