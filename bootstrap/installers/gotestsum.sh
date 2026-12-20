#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

gotestsum_current_semver() {
	gotestsum --version 2>/dev/null | parse_semver
}
