#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

git-delta_current_semver() {
	delta --version 2>/dev/null | parse_semver
}
