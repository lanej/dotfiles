#!/usr/bin/env bash
# Load definitions only, once per selected adapter in the current shell.
bootstrap_load_adapter() {
	local adapter=$1 file
	case "$adapter" in
		cargo) adapter=rust ;;
		mmdc) adapter=mermaid ;;
	esac
	if [[ ! "$adapter" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ ]]; then
		printf 'Invalid bootstrap adapter: %s\n' "$adapter" >&2
		return 1
	fi
	case " ${bootstrap_loaded_adapters:-} " in
		*" $adapter "*) return 0 ;;
	esac
	file="$bootstrap_adapters_dir/$adapter.sh"
	# No adapter is needed for declarative packages.
	[ -f "$file" ] || return 0
	# shellcheck source=/dev/null
	source "$file" || return 1
	bootstrap_loaded_adapters="${bootstrap_loaded_adapters:-} $adapter"
}
