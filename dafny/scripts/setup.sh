#!/usr/bin/env bash
# Gets the dafny-plus release that this project is built with, into dafny/.dafny-plus (not in git).
#   scripts/setup.sh                       the release named below, checked against its SHA-256
#   DAFNY_PLUS=/path/to/checkout scripts/setup.sh   a checkout instead, to try changes that are not released yet
set -euo pipefail

VERSION=0.4.1
SHA256=9251036018feff6379c44489b097bc40b6ff89e30561bdf480ff7c0a4bc25e14

here="$(cd "$(dirname "$0")/.." && pwd)"
target="$here/.dafny-plus"

if [ -n "${DAFNY_PLUS:-}" ]; then
	[ -f "$DAFNY_PLUS/scripts/dafny-plus.sh" ] || { echo "error: no dafny-plus in $DAFNY_PLUS" >&2; exit 1; }
	rm -rf "$target"
	ln -s "$(cd "$DAFNY_PLUS" && pwd)" "$target"
elif [ "$(cat "$target/.version" 2>/dev/null)" != "$VERSION" ]; then
	name="dafny-plus-$VERSION-linux-x64"
	work="$(mktemp -d)"
	trap 'rm -rf "$work"' EXIT
	curl -fsSL -o "$work/$name.tar.gz" \
		"https://github.com/illescasDaniel/dafny-plus/releases/download/v$VERSION/$name.tar.gz"
	echo "$SHA256  $work/$name.tar.gz" | sha256sum --check --quiet
	tar -xzf "$work/$name.tar.gz" -C "$work"
	rm -rf "$target"
	mv "$work/$name" "$target"
	echo "$VERSION" > "$target/.version"
fi

[ -f "${DAFNY_PLUS_TOOLS:-$HOME/.cache/dafny-plus/tools}/env.sh" ] || "$target/scripts/setup.sh"
echo "dafny-plus is in $target"
