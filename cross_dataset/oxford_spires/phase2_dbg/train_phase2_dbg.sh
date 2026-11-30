#!/usr/bin/env bash
# Phase 2 D+B+G Oxford 360s training launcher (arms: g1, bg, bd, bdg).
# Enforces:
#   - Private ephemeral loopback roscore (cleaned up strictly on EXIT; NO rosbag play)
#   - oxford_guard.py (480s hard / 419s work) + b1_leak_watchdog.py (0-leak abort)
#   - utils/gpu_laptop_emu.py (strict 6144 MiB VRAM cap + 1 Hz GPU telemetry)
#   - Single-thread CPU pinning (OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1) on CRED-D2 arms
#   - Identical leave-window PSNR_leave snapshot hook (--sched_b2_snapshot_every) across arms
set -euo pipefail

set +u
if [ -f /opt/ros/noetic/setup.bash ]; then
  source /opt/ros/noetic/setup.bash
fi
if [ -f /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash ]; then
  source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
fi
set -u

ROOT=/home/zcyf/Project/2d-gaussian-splatting
OX=$ROOT/output/cross_dataset/oxford_spires
B1_DIR=$ROOT/cross_dataset/oxford_spires/oxf_full_b1
REPLAY=$OX/runs/20261119T_oxf_ram_fix/replay
SPLIT=$OX/integration/inputs/official_cam0_split.json
SOURCE_BAG_RUN_ID=20261119T_oxf_ram_fix
GUARD=$OX/integration/tools/oxford_guard.py
WATCHDOG=$B1_DIR/b1_leak_watchdog.py

PY=/home/zcyf/anaconda3/envs/surfel_splatting/bin/python
if [ ! -x "$PY" ]; then
  PY=$(command -v python3)
fi

# Measured terminal Gaussian counts from persisted Oxford Stage 1 / R3 checkpoints:
#   N_B0  = 613056 (output/graduation/sched_b2/b0_r2/terminal_checkpoint/terminal_007213.pth)
#   N_B3a = 593098 (output/graduation/sched_b2_r3/b3a/terminal_checkpoint/terminal_007390.pth)
DEFAULT_N_B0=613056
DEFAULT_N_B3A=593098

ARM=""
RUN_ID_ARG=""
RUN_DIR=""
MAX_GAUSSIANS_ARG=""
SNAPSHOT_EVERY=1
WRITE_ARGV_ONLY=0
ENABLE_PACING=0
PACING_ITER_S=22.5
NO_HW_LOCK=1

while [ "$#" -gt 0 ]; do
  case "$1" in
    --arm) ARM="$2"; shift 2 ;;
    --run-id) RUN_ID_ARG="$2"; shift 2 ;;
    --run-dir) RUN_DIR="$2"; shift 2 ;;
    --max-gaussians) MAX_GAUSSIANS_ARG="$2"; shift 2 ;;
    --snapshot-every) SNAPSHOT_EVERY="$2"; shift 2 ;;
    --write-argv-only) WRITE_ARGV_ONLY=1; shift ;;
    --enable-pacing) ENABLE_PACING=1; shift ;;
    --pacing-iter-s) PACING_ITER_S="$2"; shift 2 ;;
    --attempt-hw-lock) NO_HW_LOCK=0; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

case "$ARM" in
  g1|bg|bd|bdg|g1_r2|bg_r2|bd_r2|bdg_r2) ;;
  *)
    echo "required: --arm g1|bg|bd|bdg|g1_r2|bg_r2|bd_r2|bdg_r2" >&2
    exit 2
    ;;
esac

if [ -n "$RUN_ID_ARG" ]; then
  RUN_ID="$RUN_ID_ARG"
else
  case "$ARM" in
    *_r2) RUN_ID="20261127T_phase2_dbg_${ARM}" ;;
    *) RUN_ID="20261126T_phase2_dbg_${ARM}" ;;
  esac
fi
RUN=${RUN_DIR:-$ROOT/output/graduation/phase2_dbg/$ARM}
WORKCOPY=$RUN/workcopy
GOV=$RUN/governance

test -f "$WORKCOPY/train_slam.py" || { echo "missing workcopy: $WORKCOPY/train_slam.py" >&2; exit 2; }
test -f "$WORKCOPY/utils/sched_slam_adapter.py" || { echo "missing sched_slam_adapter in workcopy" >&2; exit 2; }
test -f "$WORKCOPY/utils/cred_slam_adapter.py" || { echo "missing cred_slam_adapter in workcopy" >&2; exit 2; }
test -f "$WORKCOPY/utils/dens_slam_adapter.py" || { echo "missing dens_slam_adapter in workcopy" >&2; exit 2; }
test -f "$WORKCOPY/utils/gpu_laptop_emu.py" || { echo "missing gpu_laptop_emu in workcopy" >&2; exit 2; }
test -s "$GOV/release_plan.json" || { echo "missing release_plan.json" >&2; exit 2; }
test -s "$GOV/r3_manifest.json" || { echo "missing r3_manifest.json" >&2; exit 2; }

for forbidden in \
  "$RUN/model" "$RUN/r4" "$RUN/terminal_checkpoint" "$RUN/eval_phase2_dbg" \
  "$GOV/guard_status.json" "$GOV/ready_runtime.json" "$RUN/train_console.log" "$RUN/LEAK_STOP_ABORT.json"; do
  if [ -e "$forbidden" ]; then
    echo "refusing to overwrite existing run artifact: $forbidden" >&2
    exit 3
  fi
done

"$PY" "$B1_DIR/r4_entry_gate.py" check-train \
  --run-dir "$RUN" \
  --replay-dir "$REPLAY" \
  --split "$SPLIT" \
  --run-id "$RUN_ID" \
  --source-bag-run-id "$SOURCE_BAG_RUN_ID"

if pgrep -af 'rosbag[[:space:]]+play' >/dev/null 2>&1; then
  echo "refusing launch: active rosbag play detected" >&2
  exit 4
fi

B0_FLAGS=(
  --sched_b2_mode off
  --history_replay_enabled
  --history_replay_probability 0.3
  --history_replay_capacity 32
  --sched_b2_snapshot_every "$SNAPSHOT_EVERY"
)

B3A_FLAGS=(
  --sched_b2_mode three_tier
  --sched_b2_use_is_weights
  --sched_b2_u_floor 6
  --sched_b2_p_replay_base 0.35
  --sched_b2_anchor_slots 24
  --history_replay_capacity 32
  --sched_b2_snapshot_every "$SNAPSHOT_EVERY"
)

CRED_FLAGS=(
  --cred_d2_mode fast_preset
  --cred_d2_odom_desawtooth
  --cred_d2_loss_weight
  --cred_d2_soft_floor 0.05
  --cred_d2_feed_sched_b
  --cred_d2_log_csv "$RUN/cred_d2_log.csv"
)

CRED_D3_FLAGS=(
  --cred_d2_mode fast_dis
  --cred_d2_odom_desawtooth
  --cred_d2_loss_weight
  --cred_d2_soft_floor 0.25
  --cred_d2_feed_sched_b
  --cred_d2_log_csv "$RUN/cred_d2_log.csv"
)

DENS_G3_TUPLE=(
  --dens_g2_e_tol_m 0.035
  --dens_g2_r_max_m 0.50
  --dens_g2_split_grad_ratio 0.5
)

PIN_SINGLE_THREAD=0
ARM_FLAGS=()
if [ "$ARM" = "g1" ]; then
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B0}"
  ARM_FLAGS=(
    "${B0_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source uniform
    --dens_g2_e_tol_m 0.02
    --dens_g2_max_gaussians "$MAX_G"
  )
elif [ "$ARM" = "bg" ]; then
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B3A}"
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source uniform
    --dens_g2_e_tol_m 0.02
    --dens_g2_max_gaussians "$MAX_G"
  )
elif [ "$ARM" = "bd" ]; then
  PIN_SINGLE_THREAD=1
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    "${CRED_FLAGS[@]}"
  )
elif [ "$ARM" = "bdg" ]; then
  # bdg: B3a + CRED-D2 + DENS-G2 (module_d credibility)
  PIN_SINGLE_THREAD=1
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B3A}"
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    "${CRED_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source module_d
    --dens_g2_e_tol_m 0.02
    --dens_g2_tau_static_densify 0.65
    --dens_g2_max_gaussians "$MAX_G"
    --dens_g2_quarantine_hits 2
  )
elif [ "$ARM" = "g1_r2" ]; then
  # g1_r2 (dens_g3_prereg g3_g): B0 + DENS-G3 uniform
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B0}"
  ARM_FLAGS=(
    "${B0_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source uniform
    "${DENS_G3_TUPLE[@]}"
    --dens_g2_max_gaussians "$MAX_G"
  )
elif [ "$ARM" = "bg_r2" ]; then
  # bg_r2 (dens_g3_prereg g3_bg): B3a + DENS-G3 uniform
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B3A}"
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source uniform
    "${DENS_G3_TUPLE[@]}"
    --dens_g2_max_gaussians "$MAX_G"
  )
elif [ "$ARM" = "bd_r2" ]; then
  # bd_r2 (cred_d3_prereg bd_d3): B3a + CRED-D3 (fast_dis, soft_floor=0.25)
  PIN_SINGLE_THREAD=1
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    "${CRED_D3_FLAGS[@]}"
  )
else
  # bdg_r2 (Phase A Freeze Gate F1): B3a + CRED-D3 + DENS-G3 (module_d, tau=0.55)
  PIN_SINGLE_THREAD=1
  MAX_G="${MAX_GAUSSIANS_ARG:-$DEFAULT_N_B3A}"
  ARM_FLAGS=(
    "${B3A_FLAGS[@]}"
    "${CRED_D3_FLAGS[@]}"
    --dens_g2_mode full
    --dens_g2_credibility_source module_d
    "${DENS_G3_TUPLE[@]}"
    --dens_g2_tau_static_densify 0.55
    --dens_g2_max_gaussians "$MAX_G"
    --dens_g2_quarantine_hits 2
  )
fi

if [ "$PIN_SINGLE_THREAD" = "1" ]; then
  export OMP_NUM_THREADS=1
  export OPENBLAS_NUM_THREADS=1
fi

EMU_FLAGS=(
  --device 0
  --vram-limit-mib 6144
  --telemetry-jsonl "$RUN/gpu_telemetry.jsonl"
  --summary-json "$RUN/gpu_telemetry_summary.json"
)
if [ "$NO_HW_LOCK" = "1" ]; then
  EMU_FLAGS+=(--no-hw-lock)
fi
if [ "$ENABLE_PACING" = "1" ]; then
  EMU_FLAGS+=(--enable-pacing --pacing-iter-s "$PACING_ITER_S")
  export SCHED_B2_PACE_ITER_S="$PACING_ITER_S"
else
  unset SCHED_B2_PACE_ITER_S || true
fi

TRAIN_ARGS=(
  -s "$ROOT"
  -m "$RUN/model"
  --calib_yaml "$ROOT/config/pinhole_oxford_320x240.yaml"
  --pose_chain imu_fastlivo
  --causal_replay_dir "$REPLAY"
  --causal_ready_path "$GOV/ready_runtime.json"
  --oxford_split_manifest "$SPLIT"
  --oxf_gate_source_continuity
  --seed 1
  --window_size 32
  --opacity_reset_value 0.1
  --test_iterations 999999999
  --frame_lifecycle_csv
  --frame_lifecycle_run_id "$RUN_ID"
  --frame_identity_probe_path "$RUN/frame_identity_probe.jsonl"
  --frame_identity_probe_run_id "$RUN_ID"
  --eval_skip_lpips
  --train_accept_min_interval_sec 1.4285714286
  --provider_new_frame_priority_n 1
  --aux_depth_unknown_policy skip
  --lockfree_dedup
  --b8_unlock_lockfree_r4
  --b8_light_r4_audit
  --densification_interval 280
  --opacity_reset_interval 4800
  --size_prune_from_iter 4800
  --history_replay_log "$RUN/history_replay_log.csv"
  --gs_a3_scale_clamp
  --gs_a5_latest_enabled
  --gs_a5_latest_max 4
  --gs_a6_arm Q_clean
  --tmr_release_plan "$GOV/release_plan.json"
  --tmr_r3_manifest "$GOV/r3_manifest.json"
  --tmr_stop_gate
  --tmr_stop_margin_sec 0.5
  --tmr_r4_dir "$RUN/r4"
  --tmr_submit_ledger
  --tmr_terminal_checkpoint_dir "$RUN/terminal_checkpoint"
  "${ARM_FLAGS[@]}"
)

GUARD_ARGV=(
  "$PY" "$GUARD"
  --ready-path "$GOV/ready_runtime.json"
  --hard-sec 480
  --work-sec 419
  --startup-sec 0
  --grace-sec 5
  --status-path "$GOV/guard_status.json"
  --watermark-path "$RUN/model/tmr_r3/terminal/manifest.json"
  --log "$RUN/train_console.log"
  --echo
  --
  "$PY" "$WATCHDOG"
  --run-dir "$RUN"
  --split-manifest "$SPLIT"
  --poll-sec 0.10
  --status-path "$GOV/leak_watchdog_status.json"
  --
  "$PY" -m utils.gpu_laptop_emu
  "${EMU_FLAGS[@]}"
  --run-script "$WORKCOPY/train_slam.py"
  --
  "${TRAIN_ARGS[@]}"
)

"$PY" - "$GOV/actual_train_command.json" "$WORKCOPY" "$ARM" "$RUN_ID" "$SOURCE_BAG_RUN_ID" "$REPLAY" "$PIN_SINGLE_THREAD" "${GUARD_ARGV[@]}" <<'PY'
import json, sys, time
from pathlib import Path
out_path, wc, arm, run_id, src_bag_id, replay_dir, pin_st, *argv = sys.argv[1:]
env_overrides = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"} if pin_st == "1" else {}
Path(out_path).write_text(json.dumps({
    "schema": "phase2-dbg-actual-command-v1",
    "arm": arm,
    "run_id": run_id,
    "source_bag_run_id": src_bag_id,
    "replay_dir": replay_dir,
    "recorded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "cwd": wc,
    "workcopy": wc,
    "env_overrides": env_overrides,
    "guard_hard_sec": 480.0,
    "guard_work_sec": 419.0,
    "target_progress_sec": 360.0,
    "argv": argv,
}, indent=2) + "\n")
PY

if [ "$WRITE_ARGV_ONLY" = "1" ]; then
  echo "[phase2-dbg] argv written (dry-run): $GOV/actual_train_command.json"
  exit 0
fi

# Start private loopback roscore on ephemeral port; strictly clean up ONLY this roscore on EXIT.
ROSCORE_PORT=$("$PY" -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); p=s.getsockname()[1]; s.close(); print(p)")
export ROS_HOSTNAME=127.0.0.1
export ROS_IP=127.0.0.1
export ROS_MASTER_URI="http://127.0.0.1:${ROSCORE_PORT}"
export ROS_LOG_DIR="$RUN/ros_log"
export PYTHONUNBUFFERED=1
mkdir -p "$ROS_LOG_DIR"
ROSCORE_LOG="$RUN/roscore_private.log"
roscore -p "$ROSCORE_PORT" >"$ROSCORE_LOG" 2>&1 &
ROSCORE_PID=$!

cleanup_roscore() {
  if kill -0 "$ROSCORE_PID" 2>/dev/null; then
    kill -TERM "$ROSCORE_PID" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$ROSCORE_PID" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "$ROSCORE_PID" 2>/dev/null || true
    wait "$ROSCORE_PID" 2>/dev/null || true
  fi
}
trap cleanup_roscore EXIT

# Wait until private roscore responds.
"$PY" - "$ROS_MASTER_URI" <<'PY'
import sys, time, xmlrpc.client
uri = sys.argv[1]
deadline = time.monotonic() + 20.0
while time.monotonic() < deadline:
    try:
        code, _, _ = xmlrpc.client.ServerProxy(uri).getUri('/phase2_dbg_preflight')
        if code == 1:
            raise SystemExit(0)
    except Exception:
        time.sleep(0.1)
raise SystemExit(f"private roscore failed to become ready at {uri}")
PY

export PYTHONPATH="$WORKCOPY${PYTHONPATH:+:$PYTHONPATH}"
cd "$WORKCOPY"
"${GUARD_ARGV[@]}"
