#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

ripgrep_current_semver() {
	rg --version 2>/dev/null | head -n1 | parse_semver | head -n1
}
