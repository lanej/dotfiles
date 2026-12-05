#!/bin/bash

alias guard='be guard'
alias mt='(bundle-hack check || bundle) && minitest -Itest/ '

alias r='be rspec'
alias rake='noglob rake'

alias rff='r --fail-fast'

alias rn='r --next-failure'

alias vcr='be env VCR_RECORD=all rspec'

minitest() {
	if [[ ! -s $(which testrbl 2>/dev/null) ]]; then
		gem install testrbl --no-document -qq
	fi

	testrbl "$@"
}

next_version() {
	ruby -e "pos = {'major' => 0, 'minor' => 1, 'patch' => 2}.fetch(ARGV[1] || 'patch'); puts ARGV[0].split('.').tap { |vp| vp[pos] = Integer(vp[pos]) + 1 }.join('.')" "$@"
}

gem_releases() {
	gem list --remote "$1" -a | rg "^$1 "
}

alias ct="cargo test"
alias gt="gotestsum"

alias b='bundle-hack'
alias be='bundle-exec-hack'
alias bi='bundle-hack install'
alias bl='bundle install --local'

# Rust/Cargo disk space management
alias cargo-clean-all='find ~/src -name "target" -type d -prune -exec echo "Cleaning: {}" \; -exec rm -rf {} \;'
alias cargo-clean-debug='find ~/src -name "target" -type d -exec sh -c "[ -d \"{}/debug\" ] && echo \"Cleaning debug in: {}\" && rm -rf \"{}/debug\"" \;'
alias cargo-clean-old='fd --type d --max-depth 2 "^target$" ~/src --exec cargo-sweep -t 30 {//}'
alias cargo-cache-clean='command -v cargo-cache >/dev/null && cargo cache --autoclean || echo "Install cargo-cache: cargo install cargo-cache"'
alias rust-disk='du -sh ~/src/*/target 2>/dev/null | sort -hr | head -20'
alias cargo-install-ssh='CARGO_NET_GIT_FETCH_WITH_CLI=true cargo install --git'
cargo-install-github() {
	if [ $# -lt 2 ]; then
		echo "Usage: cargo-install-github <org> <repo> [cargo-install-args...]"
		return 1
	fi
	local org="$1"
	local repo="$2"
	shift 2
	CARGO_NET_GIT_FETCH_WITH_CLI=true cargo install --git "ssh://git@github.com/$org/$repo" "$@"
}
