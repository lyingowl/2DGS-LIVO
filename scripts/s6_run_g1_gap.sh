#!/bin/bash
# E-S6-R3 Task-G1: live/replay gap attribution (frozen prereg docs/stage6/e_s6_r3_task_g1_gap_prereg.md)
#   bash scripts/s6_run_g1_gap.sh [--dry-run]
set -eo pipefail
DRY_RUN="${1:-}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

for r in gap_a0 gap_a1 gap_r1; do
    for d in "output/s6/$r" "docs/stage6/s6_${r}_raw_results"; do
        [[ -e "$d" ]] && { echo "[ERROR] $d exists; will not overwrite"; exit 1; }
    done
done
if [[ "$DRY_RUN" != "--dry-run" ]]; then
    OTHER=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null || true)
    [[ -n "$OTHER" ]] && { echo "[ERROR] GPU busy: $OTHER"; exit 1; }
fi

LIVE="conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --seed 0"
CMDS=(
  "$LIVE --run-id gap_a0"
  "$LIVE --run-id gap_a1 --freeze-map"
  "mkdir -p output/s6/gap_r1 && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m output/s6/gap_r1 --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_run001/replay --replay_ingest_every_n_iters 8 --iterations 2000 --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --fps_log_interval_sec 5 --fps_window_sec 5 --verbose_slam_logs --enable_render_breakdown --use_epoch_dedup --enable_timing_detail --timing_detail_sample_every 4 --seed 0 > output/s6/gap_r1/train_stdout.log 2>&1"
)
for c in "${CMDS[@]}"; do
    if [[ "$DRY_RUN" == "--dry-run" ]]; then echo "[DRY-RUN] $c"; continue; fi
    echo "[$(date '+%F %T')] Starting: $c"
    eval "$c" || { echo "[ERROR] failed: $c"; exit 1; }
    echo "[$(date '+%F %T')] Completed"
done
echo "[$(date '+%F %T')] All G1 runs done"
