#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

skim_current_semver() {
	sk --version 2>/dev/null | parse_semver
}
