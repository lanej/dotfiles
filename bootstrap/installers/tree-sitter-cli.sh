#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

tree-sitter-cli_current_semver() {
	tree-sitter --version 2>/dev/null | parse_semver | head -n1
}
