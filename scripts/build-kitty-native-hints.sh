#!/usr/bin/env bash
# Build the native picker without replacing the installed Kitty or kitten.
set -euo pipefail
if ! command -v kitty >/dev/null 2>&1; then
    echo "Skipping native hints helper: Kitty is not installed on PATH."
    exit 0
fi
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
installed=$(kitty --version 2>/dev/null) || installed=
case "$installed" in
    "kitty 0.50.0"|"kitty 0.50.0 "*)
        version=0.50.0
        sha=01f20d0b253af0a7e041394a501adc83483f2eee01faf607a933c028343ab71a
        ;;
    "kitty 0.51.1"|"kitty 0.51.1 "*)
        version=0.51.1
        sha=d10050949feed8bfa584eb28c2a458996aa6e96d9c6b199f8f03980e37c42312
        ;;
    *)
        printf 'Building hint-native requires Kitty 0.50.0 or 0.51.1 on PATH (found: %s).\n' \
            "${installed:-no working kitty executable}" >&2
        exit 1
        ;;
esac
out=${1:-$HOME/.local/bin/hint-native}
case "$out" in /*) ;; *) out="$PWD/$out";; esac
cache=${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/kitty-native-hints/$version
mkdir -p "$cache" "$(dirname "$out")"
archive="$cache/kitty.tar.xz"
if [[ ! -f "$archive" ]]; then
    curl --fail --location --retry 3 "https://github.com/kovidgoyal/kitty/releases/download/v$version/kitty-$version.tar.xz" -o "$archive.tmp"
    mv "$archive.tmp" "$archive"
fi
actual=$(python3 -c 'import hashlib,sys;print(hashlib.file_digest(open(sys.argv[1],"rb"),"sha256").hexdigest())' "$archive")
if [[ "$actual" != "$sha" ]]; then
    echo "Kitty source checksum mismatch" >&2
    exit 1
fi
work=$(mktemp -d "$cache/build.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
tar -xJf "$archive" -C "$work" --strip-components=1
cd "$work"
# The installed, matching Kitty supplies the Python extension for upstream
# code generation. Import its packages before adding the source tree to sys.path.
KITTY_HINTS_VERSION="$version" kitty +runpy 'import kitty.fast_data_types as f, kittens, sys, os, pathlib; from kitty.constants import version; tuple(version)[:3] == tuple(map(int, os.environ["KITTY_HINTS_VERSION"].split("."))) or sys.exit("Kitty version changed during this build"); pathlib.Path("kitty/docs_ref_map_generated.h").write_text("static const char docs_ref_map[] = {" + ", ".join(map(str, f.get_docs_ref_map().rstrip(bytes([0])))) + "};\\n"); sys.path.insert(0, os.getcwd()); from gen.go_code import main; main()'
cp "$root/kitty/native-hints/styled.go" kittens/hints/dotfiles_styled.go
cp "$root/kitty/native-hints/routes.go" kittens/hints/dotfiles_routes.go
cp "$root/kitty/native-hints/integration.go" kittens/hints/dotfiles_integration.go
cp "$root/kitty/native-hints/socket.go" tools/cmd/at/dotfiles_socket.go
cp "$root/kitty/native-hints/styled_test.go" kittens/hints/dotfiles_styled_test.go
mkdir -p tools/cmd/dotfiles-hints
cp "$root/kitty/native-hints/main.go" tools/cmd/dotfiles-hints/main.go
gofmt -w kittens/hints/dotfiles_*.go tools/cmd/at/dotfiles_socket.go tools/cmd/dotfiles-hints/main.go
if command -v gotestsum >/dev/null 2>&1; then
    gotestsum -- -run '^TestDotfiles' ./kittens/hints
else
    go test ./kittens/hints -run '^TestDotfiles'
fi
go vet ./kittens/hints ./tools/cmd/dotfiles-hints
go build -trimpath -ldflags="-s -w" -o "$out.tmp" ./tools/cmd/dotfiles-hints
mv "$out.tmp" "$out"
echo "Installed native hints helper: $out"
