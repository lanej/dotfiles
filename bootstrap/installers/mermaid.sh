#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

install_mmdc_from_release() (
	local managed="$HOME/.local/share/mermaid-cli" prefix mermaid_root
	prefix="$managed/$1"
	npm install --global --prefix "$prefix" --ignore-scripts "@mermaid-js/mermaid-cli@$1" || exit 1
	mermaid_root=$(npm root --global --prefix "$prefix") || exit 1
	cd "$mermaid_root/@mermaid-js/mermaid-cli/node_modules/puppeteer" || exit 1
	# WHY: npm can block Puppeteer's browser download; run only that setup explicitly.
	node install.mjs || exit 1
	# Keep the previous working renderer available until the browser setup succeeds.
	[ "$("$prefix/bin/mmdc" --version)" = "$1" ] || exit 1
	mkdir -p "$managed/bin" || exit 1
	ln -fs "$prefix/bin/mmdc" "$managed/bin/mmdc"
)

mmdc_installed_semver() {
	# Bootstrap and the launcher can see different Node installations on PATH.
	local managed="$HOME/.local/share/mermaid-cli/bin/mmdc"
	[ -x "$managed" ] || return 1
	current_heuristic_semver "$managed"
}
