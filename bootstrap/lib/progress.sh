#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

bootstrap_clear_progress() {
	if [ "$bootstrap_terminal" = 1 ]; then
		printf '\r\033[K' >&9
	fi
}

bootstrap_progress() {
	local mark=$1 label=$2 tone=$3
	if [ "$bootstrap_terminal" = 0 ]; then
		printf '[%d/%d] %s\n' "$bootstrap_done" "$bootstrap_total" "$label" >&9
		return
	fi
	local cells=16 position fill=0 line bar='' remaining reset=''
	if [ "$bootstrap_columns" -lt 36 ]; then
		cells=4
	elif [ "$bootstrap_columns" -lt 48 ]; then
		cells=8
	fi
	fill=$((cells * bootstrap_done / bootstrap_total))
	for ((position = 0; position < cells; position++)); do
		if [ "$position" -lt "$fill" ]; then
			bar+="$bootstrap_full"
		else
			bar+="$bootstrap_empty"
		fi
	done
	line="$mark $bar $bootstrap_done/$bootstrap_total "
	remaining=$((bootstrap_columns - ${#line} - 1))
	bootstrap_clear_progress
	if [ -z "${NO_COLOR+x}" ]; then
		tone=$(printf '\033[%sm' "$tone")
		reset=$'\033[0m'
	else
		tone=''
	fi
	printf '%s%s%s%.*s' "$tone" "$line" "$reset" "$remaining" "$label" >&9
}

bootstrap_tool_progress() {
	if [ "${bootstrap_capturing:-0}" = 1 ] && [ "$bootstrap_terminal" = 1 ]; then
		bootstrap_progress "$bootstrap_active" "$1" 36
	fi
}

# Keep successful siblings out of a failed phase's diagnostics.
bootstrap_install_task() {
	local failure=$1 status=0
	shift
	if [ "${bootstrap_capturing:-0}" != 1 ]; then
		"$@" || status=$?
		if [ "$status" -ne 0 ]; then
			printf '%s\n' "$failure" >&2
		fi
		return "$status"
	fi
	bootstrap_task_log=$(mktemp "${TMPDIR:-/tmp}/dotfiles-task.XXXXXX") || return 1
	"$@" >"$bootstrap_task_log" 2>&1 || status=$?
	if [ "$status" -ne 0 ]; then
		printf '%s\n' "$failure" >&2
		if ! awk 'NR > 20 || length($0) > 500 { exit 1 }' "$bootstrap_task_log"; then
			tail -n 20 "$bootstrap_task_log" | cut -c 1-500 >&2
			printf '\nFull log: %s\n' "$bootstrap_task_log" >&2
			bootstrap_task_log=''
		else
			cat "$bootstrap_task_log" >&2
		fi
	fi
	if [ -n "$bootstrap_task_log" ]; then
		rm -f -- "$bootstrap_task_log"
		bootstrap_task_log=''
	fi
	return "$status"
}

bootstrap_step() {
	local label=$1 status=0 bootstrap_capturing=0
	shift
	bootstrap_progress "$bootstrap_active" "$label" 36
	if [ "${DOTFILES_BOOTSTRAP_VERBOSE:-0}" != 1 ]; then
		bootstrap_log_phase=$label
		bootstrap_log=$(mktemp "${TMPDIR:-/tmp}/dotfiles-bootstrap.XXXXXX") || return 1
		bootstrap_capturing=1
		"$@" >"$bootstrap_log" 2>&1 || status=$?
	else
		if [ "$bootstrap_terminal" = 1 ]; then
			printf '\n' >&9
		fi
		"$@" || status=$?
	fi
	if [ "$status" -ne 0 ]; then
		bootstrap_progress "$bootstrap_failed" "Failed: $label" 31
		if [ "$bootstrap_terminal" = 1 ]; then
			printf '\n' >&9
		fi
		if [ -n "$bootstrap_log" ]; then
			cat "$bootstrap_log" >&9
		fi
	else
		bootstrap_done=$((bootstrap_done + 1))
	fi
	if [ -n "$bootstrap_log" ]; then
		rm -f -- "$bootstrap_log"
		bootstrap_log=''
	fi
	return "$status"
}

bootstrap_exit() {
	local status=$1
	if [ -n "$bootstrap_task_log" ]; then
		printf '\nFull log: %s\n' "$bootstrap_task_log" >&9
	fi
	if [ -z "$bootstrap_log" ]; then
		return
	fi
	if [ "$status" -ne 0 ]; then
		printf '\nFailed: %s\n' "$bootstrap_log_phase" >&9
		cat "$bootstrap_log" >&9
	fi
	rm -f -- "$bootstrap_log"
}
