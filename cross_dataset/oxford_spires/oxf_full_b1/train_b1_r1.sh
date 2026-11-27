#!/usr/bin/env bash
# OXF-FULL-B1-R1 single authorized training launch entry (480s hard / 419s work).
# Requires CPU preparation (prepare_b1_r1.py) and Planner/user authorization.
# Never launches ROS bag playback; enforces immediate runtime leak abort via
# b1_leak_watchdog.py inside the single oxford_guard.py process group.
set -euo pipefail

# Suspend nounset only across external ROS/conda environment setup hooks.
set +u
source /opt/ros/noetic/setup.bash
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env
set -u

ROOT=/home/zcyf/Project/2d-gaussian-splatting
OX=$ROOT/output/cross_dataset/oxford_spires
B1_DIR=$ROOT/cross_dataset/oxford_spires/oxf_full_b1
B1_MODE=${B1_MODE:-r1}
RUN_ID=${B1_RUN_ID:-}
RUN_DIR=${B1_RUN_DIR:-}
REPLAY=${B1_REPLAY_DIR:-$OX/runs/20261119T_oxf_ram_fix/replay}
SOURCE_BAG_RUN_ID=${B1_SOURCE_BAG_RUN_ID:-20261119T_oxf_ram_fix}
WRITE_ARGV_ONLY=${B1_WRITE_ARGV_ONLY:-0}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --r4)
      B1_MODE=r4
      shift
      ;;
    --run-id)
      RUN_ID="$2"
      shift 2
      ;;
    --run-dir)
      RUN_DIR="$2"
      shift 2
      ;;
    --replay-dir)
      REPLAY="$2"
      shift 2
      ;;
    --source-bag-run-id)
      SOURCE_BAG_RUN_ID="$2"
      shift 2
      ;;
    --write-argv-only)
      WRITE_ARGV_ONLY=1
      shift
      ;;
    *)
      echo "unknown train_b1_r1.sh argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ "$B1_MODE" = "r4" ]; then
  RUN_ID=${RUN_ID:-20261122T_oxf_full_b1_r4}
else
  RUN_ID=${RUN_ID:-20261119T_oxf_full_b1_r1}
fi
RUN=${RUN_DIR:-$OX/runs/$RUN_ID}
SPLIT=$OX/integration/inputs/official_cam0_split.json
WORKCOPY=$RUN/workcopy
GOV=$RUN/governance
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
GUARD=$OX/integration/tools/oxford_guard.py
WATCHDOG=$B1_DIR/b1_leak_watchdog.py

# 1. Fail closed before touching CUDA if prepared B1/R3 workcopy / FIX replay / configs are missing or stale.
test -f "$WORKCOPY/train_slam.py" || { echo "missing assembled B1 workcopy: $WORKCOPY/train_slam.py" >&2; exit 2; }
test -f "$WORKCOPY/scene/__init__.py" || { echo "missing assembled B1 scene/__init__.py" >&2; exit 2; }
test -f "$WORKCOPY/scene/oxf_gate_pose_continuity.py" || { echo "missing assembled B1 oxf_gate_pose_continuity.py" >&2; exit 2; }
test -f "$WORKCOPY/utils/causal_replay.py" || { echo "missing assembled B1 utils/causal_replay.py" >&2; exit 2; }
test -s "$REPLAY/manifest.jsonl" || { echo "missing FIX replay manifest: $REPLAY/manifest.jsonl" >&2; exit 2; }
test -s "$SPLIT" || { echo "missing official split manifest: $SPLIT" >&2; exit 2; }
test -s "$GOV/release_plan.json" || { echo "missing approved release_plan.json: $GOV/release_plan.json" >&2; exit 2; }
test -s "$GOV/r3_manifest.json" || { echo "missing approved r3_manifest.json: $GOV/r3_manifest.json" >&2; exit 2; }

# 2. Enforce fresh single-run invariant (never overwrite or auto-rerun an executed run).
for forbidden in \
  "$RUN/model" \
  "$RUN/r4" \
  "$RUN/terminal_checkpoint" \
  "$RUN/eval_b1" \
  "$GOV/guard_status.json" \
  "$GOV/ready_runtime.json" \
  "$RUN/train_console.log" \
  "$RUN/LEAK_STOP_ABORT.json"; do
  if [ -e "$forbidden" ]; then
    echo "refusing to reuse or overwrite existing run artifact: $forbidden" >&2
    exit 3
  fi
done

# 3. Validate approved release_plan/r3_manifest (R4 delegates to config_and_gate_r3 + R3 workcopy check).
if [ "$B1_MODE" = "r4" ]; then
  "$PY" "$B1_DIR/r4_entry_gate.py" check-train \
    --run-dir "$RUN" \
    --replay-dir "$REPLAY" \
    --split "$SPLIT" \
    --run-id "$RUN_ID" \
    --source-bag-run-id "$SOURCE_BAG_RUN_ID"
else
  "$PY" - "$GOV/release_plan.json" "$GOV/r3_manifest.json" "$REPLAY" "$SPLIT" <<'PY'
import json, math, sys
from pathlib import Path

STALE_BUDGET_NUMS = {140.0, 160.0, 170.0}


def _check_not_stale_num(val, label):
    if val is None or isinstance(val, bool):
        return
    try:
        num = float(val)
    except (TypeError, ValueError):
        return
    if not math.isfinite(num) or num in STALE_BUDGET_NUMS:
        raise SystemExit(f'stale/invalid budget value in {label}: {val!r}')


def validate_approved_configs(rp, r3, replay_dir, split_path):
    for name, obj in (('release_plan', rp), ('r3_manifest', r3)):
        st = str(obj.get('status', ''))
        if 'DRAFT' in st.upper() or 'UNAPPROVED' in st.upper() or st != 'APPROVED_FOR_OXF_FULL_B1_R1':
            raise SystemExit(f'{name} not approved: status={st!r}')
        if obj.get('run_id') != '20261119T_oxf_full_b1_r1':
            raise SystemExit(f'{name} run_id mismatch: {obj.get("run_id")!r}')
    if rp.get('replay_dir') != replay_dir:
        raise SystemExit(f'release_plan replay_dir mismatch: {rp.get("replay_dir")!r}')
    if float(rp.get('hard_limit_sec', 0)) != 480.0:
        raise SystemExit(f'release_plan hard_limit_sec must be 480.0, got {rp.get("hard_limit_sec")!r}')
    if float(rp.get('ready_budget_sec', 0)) != 419.0 or float(rp.get('deadline_offset_sec', 0)) != 419.0:
        raise SystemExit('release_plan ready_budget_sec / deadline_offset_sec must be 419.0')
    if float(rp.get('target_progress_sec', 0)) != 360.0 or float(rp.get('rate', 0)) != 1.0:
        raise SystemExit('release_plan target_progress_sec=360.0 and rate=1.0 required')
    if rp.get('first_remaining_progress_sec') is not None:
        raise SystemExit('release_plan first_remaining_progress_sec must be null before READY')
    if float(r3.get('wall_budget_sec', 0)) != 419.0 or float(r3.get('deadline_offset_sec', 0)) != 419.0:
        raise SystemExit('r3_manifest wall_budget_sec / deadline_offset_sec must be 419.0')
    if float(r3.get('target_progress_sec', 0)) != 360.0:
        raise SystemExit('r3_manifest target_progress_sec must be 360.0')
    if r3.get('targets_sec') != [360.0] or r3.get('checkpoint_targets_sec') != [360.0]:
        raise SystemExit('r3_manifest targets_sec and checkpoint_targets_sec must be [360.0]')
    if float(r3.get('external_guard_hard_limit_sec', 0)) != 480.0:
        raise SystemExit('r3_manifest external_guard_hard_limit_sec must be 480.0')
    if r3.get('identity_split_manifest') != split_path:
        raise SystemExit('r3_manifest identity_split_manifest mismatch')
    if r3.get('runtime_ready_required') is not True:
        raise SystemExit('r3_manifest runtime_ready_required must be True')
    for key in ('target_progress_sec', 'ready_budget_sec', 'deadline_offset_sec',
                'hard_limit_sec', 'ready_sec', 'work_sec', 'budget_sec',
                'wall_budget_sec', 'external_guard_hard_limit_sec'):
        _check_not_stale_num(rp.get(key), f'release_plan.{key}')
        _check_not_stale_num(r3.get(key), f'r3_manifest.{key}')
    for seq_key in ('targets_sec', 'checkpoint_targets_sec'):
        for item in (rp.get(seq_key) or []):
            _check_not_stale_num(item, f'release_plan.{seq_key}')
        for item in (r3.get(seq_key) or []):
            _check_not_stale_num(item, f'r3_manifest.{seq_key}')


rp_path, r3_path, replay_dir, split_path = sys.argv[1:5]
validate_approved_configs(
    json.loads(Path(rp_path).read_text()),
    json.loads(Path(r3_path).read_text()),
    replay_dir,
    split_path,
)
PY
fi

# 4. Require reachable ROS master (for rospy.init_node) and forbid any rosbag playback.
if pgrep -af 'rosbag[[:space:]]+play' >/dev/null 2>&1; then
  echo "refusing launch: active rosbag play process detected" >&2
  exit 4
fi
if [ "$WRITE_ARGV_ONLY" != "1" ]; then
"$PY" - <<'PY'
import os, xmlrpc.client
uri = os.environ.get('ROS_MASTER_URI', 'http://localhost:11311')
try:
    code, msg, _ = xmlrpc.client.ServerProxy(uri).getUri('/b1_r1_preflight')
    if code != 1:
        raise RuntimeError(f'unexpected master response: {code} {msg}')
except Exception as exc:
    raise SystemExit(
        f'ROS master not reachable at {uri} ({exc}); start roscore (no rosbag) before launching train_b1_r1.sh'
    )
PY
fi

# 5. Bind Python import resolution strictly to the assembled B1/R3 workcopy.
export PYTHONPATH="$WORKCOPY${PYTHONPATH:+:$PYTHONPATH}"
cd "$WORKCOPY"

TRAIN_ARGV=(
  "$PY" "$WORKCOPY/train_slam.py"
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
  --history_replay_enabled
  --history_replay_probability 0.3
  --history_replay_capacity 32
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
  "${TRAIN_ARGV[@]}"
)

"$PY" - "$GOV/actual_train_command.json" "$WORKCOPY" "$B1_MODE" "$RUN_ID" "$SOURCE_BAG_RUN_ID" "$REPLAY" "${GUARD_ARGV[@]}" <<'PY'
import json, sys, time
from pathlib import Path
out_path, wc, mode, run_id, src_bag_id, replay_dir, *argv = sys.argv[1:]
Path(out_path).write_text(json.dumps({
    'schema': 'oxf-b1-r4-actual-command-v1' if mode == 'r4' else 'oxf-b1-r1-actual-command-v1',
    'mode': mode,
    'run_id': run_id,
    'source_bag_run_id': src_bag_id if mode == 'r4' else None,
    'replay_dir': replay_dir,
    'recorded_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    'cwd': wc,
    'workcopy': wc,
    'guard_hard_sec': 480.0,
    'guard_work_sec': 419.0,
    'target_progress_sec': 360.0,
    'rate': 1.0,
    'stop_margin_sec': 0.5,
    'argv': argv,
}, indent=2) + '\n')
PY

if [ "$WRITE_ARGV_ONLY" = "1" ]; then
  exit 0
fi

exec "${GUARD_ARGV[@]}"
