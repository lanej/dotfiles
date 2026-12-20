#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_ctags-lsp_from_source() {
	go install github.com/netmute/ctags-lsp@latest
}
