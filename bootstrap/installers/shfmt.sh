#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_shfmt_from_release() {
	GOBIN="$HOME/.local/bin" go install "mvdan.cc/sh/v3/cmd/shfmt@v$1"
}
