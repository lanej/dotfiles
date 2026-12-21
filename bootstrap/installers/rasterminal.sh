#!/usr/bin/env bash
# Sourced by bootstrap.sh; contains definitions, not installation side effects.

rasterminal_adapter_dir=${BASH_SOURCE[0]%/*}
[[ $rasterminal_adapter_dir != "${BASH_SOURCE[0]}" ]] || rasterminal_adapter_dir=.
# shellcheck source=bootstrap/lib/versions.sh
source "$rasterminal_adapter_dir/../lib/versions.sh" || return 1
unset rasterminal_adapter_dir

rasterminal_gcc_toolset() {
	local candidate selected='' version latest=8
	for candidate in /opt/rh/gcc-toolset-*/root/usr/bin/g++; do
		[ -x "$candidate" ] || continue
		version=$("$candidate" -dumpversion) || continue
		if [[ "$version" =~ ^[0-9]+$ ]] && [ "$version" -gt "$latest" ]; then
			selected=$candidate
			latest=$version
		fi
	done
	[ -n "$selected" ] || return 1
	printf '%s\n' "$selected"
}

install_rasterminal() (
	local version=$1 stage target digest url binary arch
	local platform=${os:-$(uname -s | tr '[:upper:]' '[:lower:]' | sed 's,^darwin$,macos,')}
	if command -v rasterminal >/dev/null && [[ "$(rasterminal --version 2>/dev/null)" == "rasterminal $version"$'\n'* ]]; then
		return 0
	fi
	stage=$(mktemp -d) || exit 1
	trap 'rm -rf "$stage"' EXIT
	arch=$(uname -m)
	case "$platform:$arch" in
		linux:x86_64)
			target=linux-x86_64
			digest=7a3ad52a2248e91043b1bcca2430cfadc3b2d92c6718fc330b09478485450fc0
			;;
		macos:arm64)
			target=macos-arm64
			digest=950d9cbcfcda2e9120dfb12c5d9406efec362066b951b9d0f76f7151ea5d627f
			;;
	esac
	download_rasterminal() {
		curl -fsSL --retry 3 "$1" -o "$stage/viewer.tar.gz" || return 1
		printf '%s  %s\n' "$2" "$stage/viewer.tar.gz" >"$stage/checksum"
		if command -v sha256sum >/dev/null; then
			sha256sum -c "$stage/checksum" || return 1
		else
			shasum -a 256 -c "$stage/checksum" || return 1
		fi
		tar -xzf "$stage/viewer.tar.gz" -C "$stage" --strip-components=1
	}
	if [ -n "${target:-}" ]; then
		url="https://github.com/PavolUlicny/rasterminal/releases/download/v$version"
		download_rasterminal "$url/rasterminal-v$version-$target.tar.gz" "$digest" || exit 1
		binary=$stage/rasterminal
	fi
	# The Linux release needs glibc 2.38. Build locally on older hosts and other CPUs.
	if [ -z "${binary:-}" ] || ! "$binary" --version >/dev/null 2>&1; then
		download_rasterminal "https://codeload.github.com/PavolUlicny/rasterminal/tar.gz/refs/tags/v$version" \
			ee1f8383c03b10e259a418ecdaccdbadd0fe041cc5f26906b1346cd18f82d249 || exit 1
		local cmake=(cmake) flags=() current compiler
		current=$(cmake --version 2>/dev/null | parse_semver | head -n1) || current=
		load_bootstrap_versions || exit 1
		if [ -z "$current" ] || ! semver_ge "$current" "$BOOTSTRAP_CMAKE_MINIMUM"; then
			cmake=(uvx --from "cmake==$BOOTSTRAP_CMAKE_VERSION" cmake)
		fi
		if [ "$platform" = linux ] && [[ "$(c++ -dumpversion)" == 8* ]]; then
			if [ -z "${CXX:-}" ]; then
				compiler=$(rasterminal_gcc_toolset) || {
					echo 'Rasterminal requires a newer C++ compiler: install a GCC toolset or select one with CXX.' >&2
					exit 1
				}
				# Use the toolset driver so its headers and C++ libraries stay paired.
				flags+=("-DCMAKE_CXX_COMPILER=$compiler")
			else
				flags+=("-DCMAKE_CXX_STANDARD_LIBRARIES=-lstdc++fs")
			fi
		fi
		"${cmake[@]}" -S "$stage" -B "$stage/build" -DRASTERMINAL_BUILD_TESTS=OFF "${flags[@]}" || exit 1
		local jobs
		jobs=${CMAKE_BUILD_PARALLEL_LEVEL:-$(nproc 2>/dev/null || sysctl -n hw.activecpu)} || exit 1
		"${cmake[@]}" --build "$stage/build" --target rasterminal --parallel "$jobs" || exit 1
		binary=$stage/build/rasterminal
	fi
	[[ "$("$binary" --version)" == "rasterminal $version"$'\n'* ]] || exit 1
	mkdir -p "$HOME/.local/bin" || exit 1
	install -m 755 "$binary" "$HOME/.local/bin/rasterminal.new" || exit 1
	mv -f "$HOME/.local/bin/rasterminal.new" "$HOME/.local/bin/rasterminal"
)
