#!/bin/bash
# E-S6-R3 Task-G4: B-A-B-A single-point wall-clock quality runner (frozen prereg docs/stage6/e_s6_r3_task_g4_wall_eval_prereg.md)
#   bash scripts/s6_run_g4_pairs.sh [--dry-run]
set -eo pipefail

DRY_RUN="${1:-}"
if [[ "$DRY_RUN" != "--dry-run" && -n "$DRY_RUN" ]]; then
    echo "Usage: $0 [--dry-run]"; exit 1
fi
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting s6_run_g4_pairs.sh (dry_run=$([[ "$DRY_RUN" == "--dry-run" ]] && echo true || echo false))"

RUNS=("rb_g4_001 exact" "rb_g4_002 loop" "rb_g4_003 exact" "rb_g4_004 loop")

for entry in "${RUNS[@]}"; do
    RUN_ID="${entry%% *}"
    for d in "output/s6/$RUN_ID" "docs/stage6/s6_${RUN_ID}_raw_results"; do
        if [[ -e "$d" ]]; then echo "[ERROR] $d already exists; will not overwrite"; exit 1; fi
    done
done

if [[ "$DRY_RUN" != "--dry-run" ]]; then
    OTHER_PIDS=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null || true)
    if [[ -n "$OTHER_PIDS" ]]; then
        echo "[ERROR] Other compute processes on GPU:"; echo "$OTHER_PIDS"; exit 1
    fi
fi

for entry in "${RUNS[@]}"; do
    RUN_ID="${entry%% *}"
    CHAIN="${entry##* }"
    CMD="conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py --run-id $RUN_ID --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --eval-wall-sec 90 --eval-wall-fast --disable-iter-eval --seed 0"
    # A 臂不传 --exact-vectorized-dedup，走默认循环路径。
    [[ "$CHAIN" == "exact" ]] && CMD="$CMD --exact-vectorized-dedup"
    # G4 后默认开启向量化去重，A 臂须显式回到循环路径才能复现。
    [[ "$CHAIN" == "loop" ]] && CMD="$CMD --loop-dedup"
    if [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "[DRY-RUN] $CMD"; continue
    fi
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting: $RUN_ID ($CHAIN)"
    if ! eval "$CMD"; then
        echo "[ERROR] Run $RUN_ID failed"; exit 1
    fi
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Completed: $RUN_ID"
done
[[ "$DRY_RUN" == "--dry-run" ]] && echo "=== End of DRY-RUN ===" || echo "[$(date '+%Y-%m-%d %H:%M:%S')] All 4 runs completed"
