#!/bin/bash
# T-M4 live budget arms (plan.md 12.8.23.4): real ROS, 1x bag, same wall clock, 2 seeds.
#
# Each arm turns on exactly ONE budget gate. Everything else is identical across arms:
# window 32, --opacity_reset_value 0.1, size pruning from iter 3000, depth loss at
# production defaults, point-cloud entry unchanged, bag played at 1x, 5 s stabilisation
# then a 145 s measurement window, and the same T-M1 measurement entry on all arms
# (per-frame MD5, lifecycle, per-reason prune accounting).
#
# In-loop iteration evaluation is disabled (--disable-iter-eval) so nothing steals GPU
# time inside the measurement window; scoring happens at wall checkpoints
# (30/60/90/120 s after the first completed iteration) and in the post-loop
# --final_reeval over every frame the map ever trained on plus the hold-out set.
# LPIPS is skipped on every arm (upstream rebuilds its VGG per frame).
#
# Prerequisite: nothing else may own the ROS master or the viewer port. This script
# refuses to start otherwise, and runs strictly one arm at a time on the 6 GB card.
set -u
cd /home/zcyf/Project/2d-gaussian-splatting
# ROS first, conda second: train_slam.py is started with `conda run -n gs_env python`,
# which inherits this shell's PYTHONPATH, and rospy only lives in
# /opt/ros/noetic/lib/python3/dist-packages.  Sourcing ROS after conda activate would
# also put /opt/ros/noetic/bin ahead of the env's python.
# ROS's own profile script reads ROS_DISTRO before setting it, so `set -u` has to be
# lifted for the duration of the source.
set +u
source /opt/ros/noetic/setup.bash
set -u
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env

# No --eval_fixed_uids_csv here, unlike the replay suites: uid numbers are assigned by
# ingestion order inside each run, so "uid 7" is a different physical image in every live
# arm and every seed.  CAL21 only identifies fixed images in the replay path; live arms are
# paired by RGB MD5, and scoring a fake fixed set would only steal GPU time from the 145 s
# measurement window.
MEASURE="--opacity_reset_value 0.1 --eval_frames_csv --eval_full_window --eval_skip_lpips"
MEASURE="$MEASURE --final_reeval --frame_lifecycle_csv"
COMMON="--measure-sec 145 --stabilize-sec 5 --hz-sec 60 --stamp-sec 45
        --clock-mode sim --no-rviz --record-replay --disable-iter-eval --loop-dedup
        --eval-wall-sec 30 60 90 120 --frame-identity-probe --prequential-eval"

if ss -ltn 2>/dev/null | grep -qE ':11311|:6009'; then
  echo "ROS master (11311) or viewer port (6009) already in use; refusing to interfere."
  echo "Check: ss -ltnp | grep -E '11311|6009'"
  exit 1
fi

arm() { # arm <name> <seed> <gate flags...>
  local name=$1 seed=$2; shift 2
  local id=tm4_${name}_s${seed}
  if [ -s "docs/stage6/s6_${id}_raw_results/fps_log.csv" ] \
     && [ -s "output/s6/${id}/frame_lifecycle.csv" ]; then
    echo "[$(date '+%F %T')] SKIP complete $id"; return 0
  fi
  echo "[$(date '+%F %T')] START $id  gate: $*"
  python -u scripts/s6_run_online.py --run-id "$id" --seed "$seed" $COMMON $MODE \
    --train-extra-args "$MEASURE $* --frame_lifecycle_run_id $id"
  local rc=$?
  echo "[$(date '+%F %T')] DONE  $id rc=$rc"
  sleep 15   # let ROS ports and FAST-LIVO2 fully release before the next arm
}

# A smoke run proves the wiring (measurement flags, live shutdown path, final re-eval)
# on a 25 s window before the 8 full arms are started. Later flags win in argparse, so
# MODE simply overrides the windows COMMON set for the full sequence.
if [ "${1:-}" = "--smoke" ]; then
  MODE="--mode smoke --measure-sec 25 --stabilize-sec 6 --hz-sec 15 --stamp-sec 15
        --eval-wall-sec 8 16"
  arm smoke 0 ""
  exit $?
fi

MODE="--mode full"
for s in 0 1; do
  arm ctl   $s ""
  arm prio5 $s "--new_frame_priority_n 5"
  arm hr10  $s "--history_replay_every 10"
  arm wrefresh $s "--window_evict_by_updates"
done
echo ALL_DONE
