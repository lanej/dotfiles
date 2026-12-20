#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

gopls_current_semver() {
	gopls version 2>/dev/null | parse_semver
}
