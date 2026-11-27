#!/usr/bin/env bash
# Thin R4 opt-in adapter for train_b1_r1.sh (zero duplicated command/guard logic).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$HERE/train_b1_r1.sh" --r4 "$@"
