#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

claude-code_current_semver() {
	current_heuristic_semver claude
}

install_claude-code_from_release() (
	claude_stage=$(mktemp) || exit 1
	trap 'rm -f "$claude_stage"' EXIT
	curl -fsSL https://claude.ai/install.sh -o "$claude_stage" || exit 1
	bash "$claude_stage" "$1" || exit 1
)
