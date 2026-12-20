#!/usr/bin/env bash
# Package adapter: definitions only; loaded by bootstrap when needed.

configure_python_ca_trust() {
	[ "${os:?bootstrap platform is required}" = linux ] || return 0
	# Preserve explicitly selected trust stores, including directory-only setups.
	[ "${SSL_CERT_FILE+x}" != x ] && [ "${SSL_CERT_DIR+x}" != x ] || return 0
	local certificate_file
	certificate_file=$(
		python3 - <<'PY'
from pathlib import Path
import ssl

if ssl.get_default_verify_paths().cafile is None:
    for candidate in (
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/ssl/ca-bundle.pem",
    ):
        if Path(candidate).is_file():
            print(candidate)
            break
PY
	) || return 1
	if [ -n "$certificate_file" ]; then
		export SSL_CERT_FILE="$certificate_file"
	fi
}

python_current_semver() {
	python3 --version 2>/dev/null | sed -nE 's/^Python ([0-9]+\.[0-9]+\.[0-9]+)$/\1/p'
}
