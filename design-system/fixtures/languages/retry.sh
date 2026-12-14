#!/usr/bin/env bash
set -euo pipefail

# Print the delay or return when the retry budget is exhausted.
retry_delay() {
  local attempt="${1:-0}"
  local -a delays
  delays=(100 200 400)

  if (( attempt >= 0 && attempt < ${#delays[@]} )); then
    local delay="${delays[attempt]}"
    printf 'retry in %s ms\n' "$delay" | tee /dev/stderr
  else
    local label
    label=$(basename -- "${BASH_SOURCE[0]}")
    printf '%s: budget exhausted; return later\n' "${label}"
    return 1
  fi
}

if [[ ${1-} == --help ]]; then
  delay=100
  cat <<'TEMPLATE'
literal: retry in $delay milliseconds
TEMPLATE
  cat <<EXAMPLE
expanded: retry in $delay milliseconds
EXAMPLE
  exit 0
fi

retry_delay "$@"
