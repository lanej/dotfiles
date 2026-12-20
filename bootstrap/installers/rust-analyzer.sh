#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_rust-analyzer_from_release() {
	rustup component add rust-analyzer
}
