#!/bin/bash
# T-M2 quality ablation + T-M3 fixed-UID reset/prune re-check (plan.md 12.8.23.2 / 12.8.23.3).
#
# Base for every arm is the frozen r3q1c replay command (plan 12.8.21.6): Dynamic01 offline
# replay, 5000 iterations, one keyframe ingested every 8 iterations, --loop_dedup,
# --replay_holdout_cloud_mode exclude, --opacity_reset_value 0.1 (T-M3 varies it on purpose).
# Two deviations, both registered before any result was seen:
#
#   1. --test_every 8 instead of r3q1c's --test_every 0.  12.8.23.3 makes "holdout side must
#      not regress" part of the --opacity_reset_value default decision, which is unmeasurable
#      with no holdout at all.  Both arms in both tasks use the same value, so the arm
#      comparison stays internally valid.
#   2. --prequential_eval dropped: it is a read-only probe, costs GPU time inside the map
#      lock, and none of the T-M2/T-M3 criteria use its columns.
#
# Measurement side is the T-M1 entry: full-window aggregates, per-frame rows keyed by RGB MD5,
# the CAL21 fixed review set scored at every checkpoint regardless of window membership, and
# per-reason prune counts in prune_log.csv.
#
# One arm per GPU slot, sequentially -- the 6GB laptop card is shared with the desktop.
set -u
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env

CAL=$PWD/docs/stage6/s6_r3q1_calibration_pack/frames_manifest.csv
# --eval_skip_lpips: lpipsPyTorch rebuilds its VGG feature network on every call
# (~1 s/frame), and these arms score test + window + fixed set (about 100 frames) at
# every checkpoint, which made one run cost 5 minutes of evaluation alone.  No T-M2 or
# T-M3 criterion uses LPIPS.
MEASURE="--eval_full_window --eval_frames_csv --eval_fixed_uids_csv $CAL --frame_lifecycle_csv --eval_skip_lpips"
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay
      --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 8 --loop_dedup
      --replay_holdout_cloud_mode exclude"

run() { # run <run_id> <test_iterations> <extra flags...>
  local id=$1; shift
  local tests=$1; shift
  local O=output/s6/$id
  if [ -f "$O/train.log" ] && grep -q "Training complete." "$O/train.log"; then
    echo "[$(date '+%F %T')] SKIP complete $id"; return 0
  fi
  # A half-finished directory must never be treated as done, and never gets silently
  # overwritten by a different arm.
  rm -rf "$O"
  mkdir -p "$O"
  echo "[$(date '+%F %T')] START $id"
  python -u train_slam.py -m "$O" $BASE --test_iterations $tests \
    --frame_lifecycle_run_id "$id" $MEASURE "$@" > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $id rc=$?"
}

# ---- T-M2: two gates, ablated separately, plus the no-merge quality reference ----
for s in 0 1; do
  run tm2_ctl_s$s      "1000 3000 5000" --opacity_reset_value 0.1 --seed $s
  run tm2_mergegate_s$s "1000 3000 5000" --opacity_reset_value 0.1 --seed $s --merge_pre_densify_stats
  run tm2_radiigate_s$s "1000 3000 5000" --opacity_reset_value 0.1 --seed $s --screen_prune_pre_densify_radii
  run tm2_nomerge_s$s  "1000 3000 5000" --opacity_reset_value 0.1 --seed $s --merge_every 0
done

# ---- T-M3: same UIDs scored before the reset, after the first size prune, and in recovery ----
# opacity_reset_interval=3000 and size pruning starts above iter 3000, so the first
# densify_and_prune with a non-null size_threshold lands on 3100.
for s in 0 1; do
  run tm3_reset001_s$s "2999 3101 3400 5000" --opacity_reset_value 0.01 --seed $s
  run tm3_reset01_s$s  "2999 3101 3400 5000" --opacity_reset_value 0.1  --seed $s
done

echo ALL_DONE
