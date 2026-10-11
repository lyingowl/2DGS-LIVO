#!/bin/bash
# E-S6-R3 Task-P1: B-A-B-A serial runner for --pose-chain (frozen prereg docs/stage6/e_s6_r3_task_p1_pose_chain_prereg.md §4/§9)
#   bash scripts/s6_run_p1_pairs.sh [--dry-run]
set -eo pipefail

DRY_RUN="${1:-}"
if [[ "$DRY_RUN" != "--dry-run" && -n "$DRY_RUN" ]]; then
    echo "Usage: $0 [--dry-run]"; exit 1
fi
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting s6_run_p1_pairs.sh (dry_run=$([[ "$DRY_RUN" == "--dry-run" ]] && echo true || echo false))"

RUNS=("rb_p1_001 imu_fastlivo" "rb_p1_002 lidar_legacy" "rb_p1_003 imu_fastlivo" "rb_p1_004 lidar_legacy")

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
    CMD="conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py --run-id $RUN_ID --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --seed 0"
    # A 臂不传 --pose-chain，保证 train 命令与 rb_diag026 逐字相同（预注册 R4）。
    [[ "$CHAIN" == "imu_fastlivo" ]] && CMD="$CMD --pose-chain imu_fastlivo"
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
