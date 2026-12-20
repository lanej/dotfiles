#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_glow_from_source() {
	GOBIN="$HOME/.local/bin" go install "charm.land/glow/v3@v$1"
}
