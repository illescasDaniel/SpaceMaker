#!/usr/bin/env bash
# Verifies the files that are named, three at a time, and shows only what is wrong.
source ~/.cache/dafny-plus/tools/env.sh
cd "$(dirname "$0")/.."
check() {
	local out
	out=$(timeout 115 .dafny-plus/scripts/dafny-plus.sh verify "$1" 2>&1 | grep -E "Error|verifier|is a word|Related|could not" | sort -u | head -40)
	printf '== %s\n%s\n' "$1" "$out"
}
export -f check
printf '%s\n' "$@" | xargs -P 3 -I{} bash -c 'check {}'
