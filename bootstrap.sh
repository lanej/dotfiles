#!/bin/bash

os=$(uname -s | tr '[:upper:]' '[:lower:]' | sed 's,^darwin$,macos,') # macos or linux

bootstrap_load_modules() {
	local bootstrap_root entry=${BASH_SOURCE[0]}
	case "$entry" in
		*/*) bootstrap_root=${entry%/*} ;;
		*) bootstrap_root=. ;;
	esac
	bootstrap_root=$(CDPATH='' cd -- "$bootstrap_root" && pwd) || return 1
	# shellcheck source=bootstrap/lib/versions.sh
	source "$bootstrap_root/bootstrap/lib/versions.sh" || return 1
	# shellcheck source=bootstrap/lib/packages.sh
	source "$bootstrap_root/bootstrap/lib/packages.sh" || return 1
	# shellcheck source=bootstrap/installers/direnv.sh
	source "$bootstrap_root/bootstrap/installers/direnv.sh" || return 1
	# shellcheck source=bootstrap/installers/lumis.sh
	source "$bootstrap_root/bootstrap/installers/lumis.sh" || return 1
	# shellcheck source=bootstrap/installers/rasterminal.sh
	source "$bootstrap_root/bootstrap/installers/rasterminal.sh" || return 1
	# shellcheck source=bootstrap/installers/runtimes.sh
	source "$bootstrap_root/bootstrap/installers/runtimes.sh" || return 1
	# shellcheck source=bootstrap/installers/terminal.sh
	source "$bootstrap_root/bootstrap/installers/terminal.sh" || return 1
	# shellcheck source=bootstrap/installers/development.sh
	source "$bootstrap_root/bootstrap/installers/development.sh" || return 1
	# shellcheck source=bootstrap/installers/native-packages.sh
	source "$bootstrap_root/bootstrap/installers/native-packages.sh" || return 1
	# shellcheck source=bootstrap/lib/progress.sh
	source "$bootstrap_root/bootstrap/lib/progress.sh" || return 1
}

if ! bootstrap_load_modules; then
	if [ "${BASH_SOURCE[0]}" = "$0" ]; then
		exit 1
	else
		return 1
	fi
fi


load_native_packages() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	DOTFILES_NATIVE_PACKAGES=$(python3 "$root/scripts/dotfiles-config.py" --format native-packages)
}

load_dotfiles_config() {
	local dotfiles_root resolved
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	resolved=$(python3 "$dotfiles_root/scripts/dotfiles-config.py" --platform "$os" --format shell) || return 1
	# The resolver validates the plan and shell-quotes every emitted value.
	eval "$resolved"
}

prepare_bootstrap_environment() {
	mkdir -p "$HOME/.local/bin" || return 1
	export GOPATH="${GOPATH:-$HOME/.local/go}"
	export PATH="$HOME/.local/bin:$HOME/.cargo/bin:${GOPATH%%:*}/bin:/usr/local/go/bin:$PATH"
	# Dev VM images provide Go outside PATH.
	if ! command -v go >/dev/null; then
		local go_binary go_version
		for go_binary in /opt/golang*/bin/go; do
			[ -x "$go_binary" ] || continue
			go_version=$("$go_binary" version | parse_semver | head -n1) || return 1
			load_bootstrap_versions || return 1
			if semver_ge "$go_version" "$BOOTSTRAP_GO_MINIMUM"; then
				ln -fs "$go_binary" "$HOME/.local/bin/go" || return 1
				ln -fs "$(dirname "$go_binary")/gofmt" "$HOME/.local/bin/gofmt" || return 1
				break
			fi
		done
	fi
	# Reuse an NVM default without changing the checked-in shell profiles.
	if [ -s "$HOME/.nvm/nvm.sh" ]; then
		export NVM_DIR="$HOME/.nvm"
		# NOTE: NVM generates this file outside the repository.
		# shellcheck disable=SC1091
		source "$NVM_DIR/nvm.sh" || return 1
		if [ -n "${NVM_BIN:-}" ]; then
			export PATH="$NVM_BIN:$PATH"
			hash -r
		fi
	fi
}

tool_failed() {
	case " ${failed_tools:-} " in
		*" $1 "*) return 0 ;;
		*) return 1 ;;
	esac
}

failed_tool_dependency() {
	local name dependencies dependency
	while IFS=: read -r name dependencies _; do
		[ "$name" = "$1" ] || continue
		for dependency in ${dependencies//,/ }; do
			if tool_failed "$dependency"; then
				printf '%s\n' "$dependency"
				return 0
			fi
		done
		break
	done <<<"${DOTFILES_INSTALL_STEPS:-}"
	return 1
}

install_tool() {
	local tool=$1 installer=$2 package=$3 version=$4 fallback=$5 fallback_package=$6 dotfiles_root=$7
	local current_npm_version go_bin compatible=${8:-}
	case "$installer" in
		npm)
			current_npm_version=$(npm list --global --prefix "$HOME/.local" "$package" --depth=0 --json 2>/dev/null | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>console.log(JSON.parse(s).dependencies?.[process.argv[1]]?.version || ""))' "$package") || current_npm_version=
			if [ "$current_npm_version" != "$version" ]; then
				npm install --global --prefix "$HOME/.local" "$package@$version" || return 1
			fi
			;;
		package) install_package_version "$package" "$version" "$version" "$fallback" "$fallback_package" "$compatible" || return 1 ;;
		system | system-batch)
			if ! command -v "$package" >/dev/null; then
				install_from_package_manager "$package" || return 1
			fi
			;;
		config) ;;
		build) install_build_dependencies || return 1 ;;
		rust) install_rust_runtime "$version" || return 1 ;;
		go)
			install_package_version go "$version" || return 1
			go_bin=$(go env GOBIN) || return 1
			if [ -z "$go_bin" ]; then
				go_bin=$(go env GOPATH) || return 1
				go_bin="${go_bin%%:*}/bin"
			fi
			# Keep the selected Node runtime and dotfiles tools ahead of older Go binaries.
			export PATH="${NVM_BIN:+$NVM_BIN:}$HOME/.local/bin:$go_bin:$PATH"
			;;
		rasterminal) install_rasterminal "$version" || return 1 ;;
		zellij) install_zellij_runtime || return 1 ;;
		tectonic) install_tectonic "$version" || return 1 ;;
		font) install_hack_nerd_font || return 1 ;;
		stagehand)
			sh "$dotfiles_root/scripts/install-stagehand" "$version" || return 1
			;;
		git-worktree-hooks)
			local git_archive_args=()
			if [ -n "${DOTFILES_GIT_WORKTREE_HOOKS_ARCHIVE:-}" ]; then
				git_archive_args=(--archive "$DOTFILES_GIT_WORKTREE_HOOKS_ARCHIVE")
			fi
			bash "$dotfiles_root/scripts/install-git-worktree-hooks.sh" "${git_archive_args[@]}" || return 1
			;;
		approval-cli)
			python3 "$dotfiles_root/scripts/install-approval-cli.py" "$tool" || return 1
			;;
		source-code)
			python3 "$dotfiles_root/scripts/install-source-code.py" install || return 1
			;;
		studio)
			python3 "$dotfiles_root/scripts/install-studio.py" || return 1
			;;
		publisher)
			python3 "$dotfiles_root/scripts/install-publisher.py" || return 1
			;;
		macos-window-tool) install_macos_window_tool "$tool" || return 1 ;;
		*)
			echo "Unknown tool installer: $installer" >&2
			return 1
			;;
	esac
}

flush_system_packages() {
	[ "${#system_packages[@]}" -gt 0 ] || return 0
	bootstrap_tool_progress "Install system packages"
	local index package tool
	if ! install_system_batch "${system_packages[@]}"; then
		for index in "${!system_packages[@]}"; do
			package=${system_packages[index]}
			tool=${system_tools[index]}
			if command -v "$package" >/dev/null; then
				continue
			fi
			if ! install_from_package_manager "$package" || ! command -v "$package" >/dev/null; then
				printf 'Failed to install %s (required command: %s)\n' "$tool" "$package" >&2
				failed_tools="${failed_tools:-} $tool"
			fi
		done
	fi
	system_packages=()
	system_tools=()
}

install_dependencies() {
	install_plan_ready=0
	failed_tools=''
	bootstrap_install_task "Failed to install uv or Python" install_config_runtime || return 1
	load_dotfiles_config || return 1
	local tool installer package version fallback fallback_package compatible dotfiles_root requirements dependency preparation_failures
	local system_packages=() system_tools=()
	dotfiles_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	if dotfiles_has_tool studio || dotfiles_has_tool publisher; then
		# Read every available selected project's minimum before choosing one shared runtime.
		requirements=$(mktemp) || return 1
		if ! preparation_failures=$(python3 "$dotfiles_root/scripts/prepare-project-runtimes.py" --keep-going --tools "$DOTFILES_TOOLS" --output "$requirements"); then
			rm -f "$requirements"
			return 1
		fi
		if ! DOTFILES_RUNTIME_REQUIREMENTS_FILE="$requirements" load_dotfiles_config; then
			rm -f "$requirements"
			return 1
		fi
		rm -f "$requirements"
		failed_tools="${preparation_failures//$'\n'/ }"
	fi
	install_plan_ready=1
	while IFS=$'\t' read -r tool installer package version fallback fallback_package compatible <&8; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		if [ "$installer" = system-batch ] && ! declare -f "install_${package}_package" >/dev/null; then
			if ! command -v "$package" >/dev/null; then
				system_packages+=("$package")
				system_tools+=("$tool")
			fi
			continue
		fi
		flush_system_packages
		if dependency=$(failed_tool_dependency "$tool"); then
			printf 'Skipped %s: prerequisite %s did not install\n' "$tool" "$dependency" >&2
			failed_tools="${failed_tools:-} $tool"
			continue
		fi
		bootstrap_tool_progress "Install $tool"
		if [ "${DOTFILES_BOOTSTRAP_VERBOSE:-0}" = 1 ]; then
			printf 'Configuring tool: %s\n' "$tool"
		fi
		if ! bootstrap_install_task "Failed to install $tool" install_tool "$tool" "$installer" "$package" "$version" "$fallback" "$fallback_package" "$dotfiles_root" "$compatible"; then
			failed_tools="${failed_tools:-} $tool"
		fi
	done 8<<<"$DOTFILES_INSTALL_PLAN"
	flush_system_packages
	[ -z "${failed_tools:-}" ]
}

setup_atuin_sync() {
	if [ -z "${ATUIN_SYNC_HOST:-}" ] \
		&& [ ! -s "$HOME/.local/state/atuin-sync/host" ] \
		&& [ ! -f "$HOME/.local/share/atuin/self-hosted-account.json" ]; then
		echo "No Atuin sync host configured; skipping sync setup. Set ATUIN_SYNC_HOST to enable it."
		return 0
	fi
	local atuin_uv
	atuin_uv=$(command -v uv) || atuin_uv="$HOME/.local/bin/uv"
	make -C "${1:-$HOME/.files}" atuin-sync \
		ATUIN_SYNC_HOST="${ATUIN_SYNC_HOST:-}" UV="$atuin_uv" || return 1
}

setup_bedrock_credentials() {
	local root
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	uv run --no-project python "$root/scripts/setup-bedrock-credentials.py"
}

run_install_hook() {
	local hook=$1 configuration_root=$2
	case "$hook" in
		directory-picker) make -C "$configuration_root" directory-picker || return 1 ;;
		github-auth) setup_gh_auth || return 1 ;;
		bedrock-credentials) setup_bedrock_credentials || return 1 ;;
		bedrock-router) make -C "$configuration_root" bedrock-router UV="$(command -v uv)" || return 1 ;;
		agent-status-broker) make -C "$configuration_root" agent-status-broker || return 1 ;;
		kitty-terminfo) setup_kitty_terminfo || return 1 ;;
		kitty-native-hints) make -C "$configuration_root" kitty-native-hints || return 1 ;;
		neovim) setup_neovim || return 1 ;;
		lumis-queries) python3 "$configuration_root/scripts/lumis-queries.py" --download || return 1 ;;
		atuin-sync) setup_atuin_sync "$configuration_root" || return 1 ;;
		zellij-status)
			if [ "$DOTFILES_ZELLIJ_SOURCE" != release ]; then
				make -C "$configuration_root" zellij-status || return 1
				make -C "$configuration_root" zellij-config || return 1
			fi
			;;
		zellij-copy-hop)
			if [ "$DOTFILES_ZELLIJ_SOURCE" = patched ]; then
				make -C "$configuration_root" zellij-copy-hop || return 1
			fi
			;;
		sql-formatters) make -C "$configuration_root" sql-formatters UV="$(command -v uv)" || return 1 ;;
		*)
			echo "Unknown setup hook: $hook" >&2
			return 1
			;;
	esac
}

run_configured_hooks() {
	local hooks=$1 configuration_root=${2:-$HOME/.files} hook failed=0
	for hook in ${hooks//,/ }; do
		if ! bootstrap_install_task "Failed setup hook: $hook" run_install_hook "$hook" "$configuration_root"; then
			failed=1
		fi
	done
	return "$failed"
}

prepare_install_integrations() {
	local root=$1 tool dependencies prepare setup post hook dependency
	local seen=' ' failed_hooks=' '
	while IFS=: read -r tool dependencies prepare setup post <&8; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		if dependency=$(failed_tool_dependency "$tool"); then
			printf 'Skipped configuration for %s: prerequisite %s is incomplete\n' "$tool" "$dependency" >&2
			failed_tools="${failed_tools:-} $tool"
			continue
		fi
		for hook in ${prepare//,/ }; do
			if [[ $seen != *" $hook "* ]]; then
				seen+="$hook "
				if ! run_configured_hooks "$hook" "$root"; then
					failed_hooks+="$hook "
				fi
			fi
			if [[ $failed_hooks == *" $hook "* ]]; then
				failed_tools="${failed_tools:-} $tool"
				break
			fi
		done
	done 8<<<"${DOTFILES_INSTALL_STEPS:-}"
	[ "$failed_hooks" = ' ' ]
}

available_install_steps() {
	local phase=$1 tool dependencies prepare setup post target targets seen=' '
	while IFS=: read -r tool dependencies prepare setup post; do
		[ -n "$tool" ] || continue
		tool_failed "$tool" && continue
		case "$phase" in
			setup) targets=$setup ;;
			post) targets=$post ;;
		esac
		for target in ${targets//,/ }; do
			if [[ $seen != *" $target "* ]]; then
				seen+="$target "
				printf '%s\n' "$target"
			fi
		done
	done <<<"${DOTFILES_INSTALL_STEPS:-}"
}

dotfiles_has_tool() {
	case ",$DOTFILES_TOOLS," in
		*",$1,"*) return 0 ;;
		*) return 1 ;;
	esac
}

post_install_setup() {
	local root=$1 hooks
	hooks=$(available_install_steps post)
	run_configured_hooks "${hooks//$'\n'/,}" "$root"
}

bootstrap_run() {
	local stage=$1 root=$2 setup failed=0
	local bootstrap_done=0 bootstrap_total=5 bootstrap_terminal=0 bootstrap_columns=80
	local bootstrap_active='>' bootstrap_ok='+' bootstrap_failed='x' bootstrap_full='=' bootstrap_empty='-'
	if [ -t 9 ] && [ "${TERM:-dumb}" != dumb ]; then
		bootstrap_terminal=1
		local _rows columns
		read -r _rows columns < <(stty size <&9 2>/dev/null) || columns=''
		if [[ $columns =~ ^[1-9][0-9]*$ ]]; then
			bootstrap_columns=$columns
			if [ "$columns" -lt 20 ]; then
				bootstrap_terminal=0
			fi
		fi
	fi
	case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
		*[uU][tT][fF]-8* | *[uU][tT][fF]8*)
			bootstrap_active='▸' bootstrap_ok='✓' bootstrap_failed='✗' bootstrap_full='▰' bootstrap_empty='▱'
			;;
	esac
	case "$stage" in
		bootstrap)
			bootstrap_total=2
			export PATH="$HOME/.local/bin:$PATH"
			bootstrap_step "Link native config" make -C "$root" base || return 1
			bootstrap_step "Install uv & Python" install_config_runtime || return 1
			;;
		install)
			bootstrap_step "Prepare environment" prepare_bootstrap_environment || return 1
			if ! bootstrap_step "Install tools" install_dependencies; then
				[ "$install_plan_ready" = 1 ] || return 1
				failed=1
			fi
			bootstrap_step "Prepare integrations" prepare_install_integrations "$root" || failed=1
			setup=$(available_install_steps setup)
			if bootstrap_step "Apply configuration" make -C "$root" configure \
				"SELECTED_TARGETS=${setup//$'\n'/ }" "DOTFILES_FAILED_TOOLS=$failed_tools"; then
				bootstrap_step "Finish setup" post_install_setup "$root" || failed=1
			else
				printf 'Skipped post-install hooks because configuration is incomplete.\n' >&9
				failed=1
			fi
			;;
	esac
	if [ "$failed" = 1 ]; then
		bootstrap_clear_progress
		printf 'Dotfiles installation incomplete. Review the failed steps above and rerun.\n' >&9
		return 1
	fi
	bootstrap_progress "$bootstrap_ok" "Complete" 32
	if [ "$bootstrap_terminal" = 1 ]; then
		printf '\n' >&9
	fi
	if [ "$stage" = bootstrap ]; then
		printf 'Bootstrap complete. Run make install to install the selected tool sets.\n'
	else
		printf 'Dotfiles installation completed! Open a new shell to load your configuration.\n'
	fi
}

bootstrap_dotfiles() {
	local stage=${1:-bootstrap} root status=0 update_status=0 install_plan_ready=0 failed_tools=''
	if [ "$#" -gt 1 ] || { [ "$stage" != bootstrap ] && [ "$stage" != install ] && [ "$stage" != sync ]; }; then
		printf 'Usage: bash bootstrap.sh [bootstrap|install|sync]\n' >&2
		return 2
	fi
	root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || return 1
	bootstrap_log=''
	bootstrap_task_log=''
	if [ "$stage" != sync ]; then
		bootstrap_run "$stage" "$root" 9>&2
		return
	fi
	# Keep installer diagnostics separate from the updater report.
	bootstrap_run install "$root" 9>&2 >&2 || status=$?
	if [ "$install_plan_ready" != 1 ]; then
		printf 'Project updates skipped: the shared installation plan could not be prepared.\n' >&2
		return "$status"
	fi
	bash "$root/scripts/make/project-update.sh" "$root" --all || update_status=$?
	if [ "$status" -ne 0 ]; then
		return "$status"
	fi
	return "$update_status"
}

# Sourcing this file exposes installers without starting either stage.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
	set -eo pipefail
	bootstrap_log=''
	bootstrap_task_log=''
	exec 9>&2
	trap 'bootstrap_exit "$?"' EXIT
	bootstrap_dotfiles "$@"
fi
