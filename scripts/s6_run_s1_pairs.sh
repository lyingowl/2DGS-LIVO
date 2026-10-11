#!/bin/bash
# E-S6-R3 Task-S1: Serial runner for masked_adam ablation (P+M groups, B-A-B-A order)
#
# Usage:
#   bash scripts/s6_run_s1_pairs.sh --dry-run
#   bash scripts/s6_run_s1_pairs.sh
#
# Runs six ROS-based online training runs in series:
#   P group (main): rb_diag026(baseline) → rb_diag027(masked) → rb_diag028(baseline) → rb_diag029(masked)
#   M group (mechanism detail): rb_diag030(baseline) → rb_diag031(masked)
#

set -eo pipefail

DRY_RUN="${1:-}"
if [[ "$DRY_RUN" != "--dry-run" && -n "$DRY_RUN" ]]; then
    echo "Usage: $0 [--dry-run]"
    exit 1
fi

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

# Safety checks
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting s6_run_s1_pairs.sh (dry_run=$([[ "$DRY_RUN" == "--dry-run" ]] && echo "true" || echo "false"))"

# Check for existing outputs
for RUN_ID in rb_diag026 rb_diag027 rb_diag028 rb_diag029 rb_diag030 rb_diag031; do
    OUTPUT_DIR="output/s6/$RUN_ID"
    RESULTS_DIR="docs/stage6/s6_${RUN_ID}_raw_results"
    if [[ -e "$OUTPUT_DIR" || -e "$RESULTS_DIR" ]]; then
        echo "[ERROR] Run $RUN_ID already exists:"
        [[ -e "$OUTPUT_DIR" ]] && echo "  - $OUTPUT_DIR"
        [[ -e "$RESULTS_DIR" ]] && echo "  - $RESULTS_DIR"
        echo "Will not overwrite. Please remove or use different run IDs."
        exit 1
    fi
done

# Check for other compute processes
if [[ "$DRY_RUN" != "--dry-run" ]]; then
    OTHER_PIDS=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null || true)
    if [[ -n "$OTHER_PIDS" ]]; then
        echo "[ERROR] Other compute processes detected on GPU:"
        echo "$OTHER_PIDS"
        echo "Please stop them first (ensure no other training runs or computations)."
        exit 1
    fi
fi

# Run function
run_single() {
    local RUN_ID="$1"
    local USE_MASKED="$2"
    local IS_M_GROUP="$3"

    local CMD="conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py"
    CMD="$CMD --run-id $RUN_ID"
    CMD="$CMD --mode full"
    CMD="$CMD --clock-mode sim"
    CMD="$CMD --verbose-logs"
    CMD="$CMD --render-breakdown"
    CMD="$CMD --epoch-dedup"
    CMD="$CMD --seed 0"

    if [[ "$USE_MASKED" == "1" ]]; then
        CMD="$CMD --use-masked-adam"
    fi

    if [[ "$IS_M_GROUP" == "1" ]]; then
        CMD="$CMD --timing-detail"
        CMD="$CMD --prep-call-detail"
    fi

    if [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "[DRY-RUN] $CMD"
        return 0
    else
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting: $RUN_ID"
        if ! eval "$CMD"; then
            echo "[ERROR] Run $RUN_ID failed with exit code $?"
            return 1
        fi
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Completed: $RUN_ID"
        return 0
    fi
}

# Execute runs
if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo ""
    echo "=== DRY-RUN: Commands to be executed ==="
    echo ""
fi

# P group: baseline, masked, baseline, masked
run_single "rb_diag026" "0" "0" || exit 1
run_single "rb_diag027" "1" "0" || exit 1
run_single "rb_diag028" "0" "0" || exit 1
run_single "rb_diag029" "1" "0" || exit 1

# M group: baseline, masked
run_single "rb_diag030" "0" "1" || exit 1
run_single "rb_diag031" "1" "1" || exit 1

if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo ""
    echo "=== End of DRY-RUN ==="
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] All 6 runs completed successfully"
fi
