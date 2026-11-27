#!/usr/bin/env bash
# Thin R4 opt-in adapter for eval_b1_r1.sh (zero duplicated guard/eval logic).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$HERE/eval_b1_r1.sh" --r4 "$@"
