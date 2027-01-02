#!/usr/bin/env bash
# Builds without proving, for a try: scripts/v.sh and `dafny-plus build` prove.
set -euo pipefail
cd "$(dirname "$0")/.."
source "${DAFNY_PLUS_TOOLS:-$HOME/.cache/dafny-plus/tools}/env.sh"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
.dafny-plus/scripts/dafny-plus.sh build -- --no-verify > "$log" 2>&1 || { grep -v '^$' "$log" | tail -40; exit 1; }
