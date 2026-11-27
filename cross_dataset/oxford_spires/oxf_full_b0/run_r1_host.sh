#!/usr/bin/env bash
# OXF-FULL-B0-R1 host launch & preflight script (auditable; run on host by Planner).
#
# Do NOT run inside the AGY sandbox to start ROS or derivation.
# Preserves the exact global8 environment order (ROS Noetic -> FAST-LIVO2 ->
# conda gs_env) with CUDA_VISIBLE_DEVICES="" and approved R1 quotas:
#   --max-gib 1.8171 --total-cap-gib 16.3 --duration-sec 361 --wall-timeout-sec 600
#   --reserve-mib 512 --log-reserve-mib 64 --min-free-gib 4
#   --budget-root .../output/cross_dataset/oxford_spires
#   --run-dir     .../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1
set -euo pipefail

PREFLIGHT_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --preflight-only)
      PREFLIGHT_ONLY=1
      ;;
    -h|--help)
      cat <<'EOF'
Usage: bash cross_dataset/oxford_spires/oxf_full_b0/run_r1_host.sh [--preflight-only]

Runs read-only path, interpreter/dependency, bag-staleness, and full budget_root
_tree_bytes quota prechecks, then launches oxford_run_controller.py for
OXF-FULL-B0-R1 into output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1.

Options:
  --preflight-only   Run all read-only prechecks without creating run_dir or launching ROS.
EOF
      exit 0
      ;;
    *)
      echo "ERROR: unknown argument: $arg" >&2
      exit 2
      ;;
  esac
done

ROOT="/home/zcyf/Project/2d-gaussian-splatting"
OX_ROOT="$ROOT/output/cross_dataset/oxford_spires"
RUN_DIR="$OX_ROOT/runs/20261118T_oxf_full_b0_r1"
REPLAY_DIR="$RUN_DIR/replay"

CONTROLLER="$OX_ROOT/integration/tools/oxford_run_controller.py"
CONSUMER="$OX_ROOT/integration/tools/oxford_bridge_consume.py"
A6_REPO="$OX_ROOT/integration/source/repo"
BAG_PATH="$OX_ROOT/assets/downloads/bag0.bag"
CALIB_YAML="$ROOT/config/pinhole_oxford_320x240.yaml"
SPLIT_MANIFEST="$OX_ROOT/integration/inputs/official_cam0_split.json"
PREFLIGHT_BAG_JSON="$OX_ROOT/runs/20261118T_oxf_full_b0/preflight/preflight_bag_headers.json"

ROS_SETUP="/opt/ros/noetic/setup.bash"
FASTLIVO_SETUP="/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash"
CONDA_SH="/home/zcyf/anaconda3/etc/profile.d/conda.sh"
LAUNCH_PKG="fast_livo"
LAUNCH_FILE="mapping_oxford_spires.launch"

# Approved OXF-FULL-B0-R1 fixed parameters (do not relax or edit).
MAX_GIB="1.8171"
TOTAL_CAP_GIB="16.3"
DURATION_SEC="361"
WALL_TIMEOUT_SEC="600"
RESERVE_MIB="512"
LOG_RESERVE_MIB="64"
MIN_FREE_GIB="4"
PROBE_SEC="15.0"
SUB_TIMEOUT_SEC="60.0"

echo "=== [OXF-FULL-B0-R1] 1. No-repeat-launch & frozen input checks ==="
for marker in \
  "$RUN_DIR" \
  "$REPLAY_DIR" \
  "$RUN_DIR/global8_ledger.json" \
  "$RUN_DIR/bridge_status.json" \
  "$RUN_DIR/consumer_ready.json"
do
  if [[ -e "$marker" ]]; then
    echo "ERROR: target run artifact already exists (repeat launch / overwrite forbidden): $marker" >&2
    exit 1
  fi
done

for req_file in \
  "$ROS_SETUP" \
  "$FASTLIVO_SETUP" \
  "$CONDA_SH" \
  "$CONTROLLER" \
  "$CONSUMER" \
  "$A6_REPO/ros_bridge.py" \
  "$A6_REPO/utils/oxford_replay.py" \
  "$A6_REPO/utils/oxford_source.py" \
  "$BAG_PATH" \
  "$CALIB_YAML" \
  "$SPLIT_MANIFEST" \
  "$PREFLIGHT_BAG_JSON"
do
  if [[ ! -f "$req_file" ]]; then
    echo "ERROR: required file missing or unreachable: $req_file" >&2
    exit 1
  fi
done
echo "PASS: new run_dir is absent and all required static files exist."

echo "=== [OXF-FULL-B0-R1] 2. Environment setup (global8 order + CUDA_VISIBLE_DEVICES empty) ==="
export CUDA_VISIBLE_DEVICES=""
set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
# shellcheck disable=SC1090
source "$FASTLIVO_SETUP"
# shellcheck disable=SC1090
source "$CONDA_SH"
conda activate gs_env
set -u
cd "$ROOT"

if [[ "${CONDA_DEFAULT_ENV:-}" != "gs_env" ]]; then
  echo "ERROR: expected CONDA_DEFAULT_ENV=gs_env, got '${CONDA_DEFAULT_ENV:-}'" >&2
  exit 1
fi
if [[ "${CUDA_VISIBLE_DEVICES}" != "" ]]; then
  echo "ERROR: CUDA_VISIBLE_DEVICES must be empty, got '${CUDA_VISIBLE_DEVICES}'" >&2
  exit 1
fi

echo "=== [OXF-FULL-B0-R1] 3. Command paths, shebangs, and ROS package path (no ROS process started) ==="
for bin_name in python roscore roslaunch rosnode rostopic rosbag rospack; do
  resolved="$(command -v "$bin_name" || true)"
  if [[ -z "$resolved" ]]; then
    echo "ERROR: command not found in PATH: $bin_name" >&2
    exit 1
  fi
  echo "  command -v $bin_name -> $resolved"
done

for ros_tool in roscore roslaunch rosnode rostopic rosbag; do
  tool_path="$(command -v "$ros_tool")"
  shebang_line="$(head -n 1 "$tool_path" || true)"
  echo "  shebang($ros_tool) -> $shebang_line"
done

FAST_LIVO_DIR="$(rospack find "$LAUNCH_PKG")"
if [[ ! -f "$FAST_LIVO_DIR/launch/$LAUNCH_FILE" ]]; then
  echo "ERROR: launch file missing: $FAST_LIVO_DIR/launch/$LAUNCH_FILE" >&2
  exit 1
fi
echo "  rospack find $LAUNCH_PKG -> $FAST_LIVO_DIR (launch present)"
echo "  ROS_PACKAGE_PATH=${ROS_PACKAGE_PATH:-}"

echo "=== [OXF-FULL-B0-R1] 4. Real-interpreter dependency checks (system ROS vs conda consumer) ==="
ROSBAG_BIN="$(command -v rosbag)"
ROS_SHEBANG_INTERP="$(head -n 1 "$ROSBAG_BIN" | sed -e 's/^#![[:space:]]*//' | awk '{print $1}')"
if [[ -z "$ROS_SHEBANG_INTERP" || ! -x "$ROS_SHEBANG_INTERP" ]]; then
  ROS_SHEBANG_INTERP="/usr/bin/python3"
fi
echo "  System ROS interpreter: $ROS_SHEBANG_INTERP"

# Verify system ROS CLI tools' actual imports & native libs under the inherited env.
"$ROS_SHEBANG_INTERP" - <<'PY'
import sys
print("  [sys-ros] executable:", sys.executable)
required = [
    "rospy",
    "rospkg",
    "rosgraph",
    "roslaunch",
    "roslaunch.parent",
    "rosnode",
    "rostopic",
    "rosbag",
]
loaded = {}
for mod in required:
    m = __import__(mod, fromlist=["*"])
    loaded[mod] = getattr(m, "__file__", "<builtin>")
import rosbag
assert hasattr(rosbag, "Bag")
print("  [sys-ros] PASS imports:", ", ".join(required))
print("  [sys-ros] rosbag.__file__:", loaded["rosbag"])
print("  [sys-ros] roslaunch.__file__:", loaded["roslaunch"])
PY

# Optional read-only ldd check on fast_livo executables if present under devel/lib.
FAST_LIVO_LIB_DIR="/home/zcyf/Project/FAST_LIVO2_ws/devel/lib/$LAUNCH_PKG"
if [[ -d "$FAST_LIVO_LIB_DIR" ]]; then
  while IFS= read -r -d '' exe_path; do
    if ldd "$exe_path" 2>/dev/null | grep -q "not found"; then
      echo "ERROR: unresolved shared library in $exe_path:" >&2
      ldd "$exe_path" | grep "not found" >&2 || true
      exit 1
    fi
    echo "  [fast_livo ldd] PASS: $exe_path"
  done < <(find "$FAST_LIVO_LIB_DIR" -maxdepth 1 -type f -executable -print0)
fi

# Verify conda consumer's actual imports matching oxford_bridge_consume.py & ros_bridge.py.
export B0_A6_REPO="$A6_REPO"
export B0_CALIB_YAML="$CALIB_YAML"
export B0_SPLIT_MANIFEST="$SPLIT_MANIFEST"
export B0_BAG_PATH="$BAG_PATH"
export B0_PREFLIGHT_BAG_JSON="$PREFLIGHT_BAG_JSON"
export B0_OX_ROOT="$OX_ROOT"
export B0_MAX_GIB="$MAX_GIB"
export B0_TOTAL_CAP_GIB="$TOTAL_CAP_GIB"
export B0_RESERVE_MIB="$RESERVE_MIB"
export B0_LOG_RESERVE_MIB="$LOG_RESERVE_MIB"
export B0_MIN_FREE_GIB="$MIN_FREE_GIB"

set +e
SNAPSHOT_JSON="$(python - <<'PY'
import json
import os
import shutil
import sys
import time

a6_repo = os.environ["B0_A6_REPO"]
calib_yaml = os.environ["B0_CALIB_YAML"]
split_manifest = os.environ["B0_SPLIT_MANIFEST"]
bag_path = os.environ["B0_BAG_PATH"]
preflight_bag_json = os.environ["B0_PREFLIGHT_BAG_JSON"]
ox_root = os.environ["B0_OX_ROOT"]

# Match oxford_bridge_consume.py sys.path setup exactly.
sys.path.insert(0, a6_repo)
sys.path.insert(0, "/opt/ros/noetic/lib/python3/dist-packages")

if "gs_env" not in sys.executable:
    raise SystemExit("Expected gs_env python, got: %s" % sys.executable)

import yaml
import cv2
import numpy as np
import torch
if torch.cuda.is_available():
    raise SystemExit("CUDA must be disabled (CUDA_VISIBLE_DEVICES=''), but torch.cuda.is_available() is True")

import rospy
from std_msgs.msg import String
from sensor_msgs.msg import Image, PointCloud2
from nav_msgs.msg import Odometry
import message_filters

import ros_bridge
from ros_bridge import SLAMDataBridge, load_imu_lidar_extrinsic, POSE_CHAIN_CHOICES
from utils.oxford_source import Cam0SplitIndex, SourceMetaCache
from utils.oxford_replay import OxfordReplayRecorder, _tree_bytes
from utils.image_identity import ros_image_to_rgb

# Read-only config and split validation (no ROS init, no writes).
T_imu_lidar, t_il_src = load_imu_lidar_extrinsic(calib_yaml=calib_yaml)
split = Cam0SplitIndex.load(split_manifest)
assert "imu_fastlivo" in POSE_CHAIN_CHOICES

# Reuse audited bag header evidence; verify bag size/gate did not drift.
with open(preflight_bag_json) as fh:
    bag_pf = json.load(fh)
if not bag_pf.get("gate_pass"):
    raise SystemExit("Reused preflight_bag_headers.json gate_pass is False")
bag_size = os.path.getsize(bag_path)
if int(bag_size) != int(bag_pf["bag_size_bytes"]):
    raise SystemExit("bag0.bag size changed: %d != %d" % (bag_size, bag_pf["bag_size_bytes"]))

# Full budget_root snapshot using exact OxfordReplayRecorder._tree_bytes formula.
max_gib = float(os.environ["B0_MAX_GIB"])
total_cap_gib = float(os.environ["B0_TOTAL_CAP_GIB"])
reserve_mib = float(os.environ["B0_RESERVE_MIB"])
log_reserve_mib = float(os.environ["B0_LOG_RESERVE_MIB"])
min_free_gib = float(os.environ["B0_MIN_FREE_GIB"])

max_bytes = int(max_gib * (1 << 30))
total_cap_bytes = int(total_cap_gib * (1 << 30))
reserve_bytes = int(reserve_mib * (1 << 20))
log_reserve_bytes = int(log_reserve_mib * (1 << 20))
min_free_bytes = int(min_free_gib * (1 << 30))

used_at_start = int(_tree_bytes(ox_root))
free_bytes = int(shutil.disk_usage(ox_root).free)
cap_headroom = total_cap_bytes - used_at_start - reserve_bytes - log_reserve_bytes
fs_headroom = free_bytes - reserve_bytes - log_reserve_bytes
allowed_bytes = int(min(max_bytes, cap_headroom, fs_headroom))

checks = {
    "cuda_disabled": (not torch.cuda.is_available()),
    "bag_size_matches_audited": (int(bag_size) == int(bag_pf["bag_size_bytes"])),
    "free_ge_min_free": (free_bytes >= min_free_bytes),
    "cap_headroom_fits_max_bytes": (cap_headroom >= max_bytes),
    "fs_headroom_fits_max_bytes": (fs_headroom >= max_bytes),
    "allowed_equals_max_bytes": (allowed_bytes == max_bytes),
}

snapshot = {
    "schema": "oxf-full-b0-r1-host-preflight-v1",
    "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "sys_executable": sys.executable,
    "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
    "torch_cuda_available": bool(torch.cuda.is_available()),
    "module_paths": {
        "rospy": getattr(rospy, "__file__", None),
        "torch": getattr(torch, "__file__", None),
        "cv2": getattr(cv2, "__file__", None),
        "numpy": getattr(np, "__file__", None),
        "yaml": getattr(yaml, "__file__", None),
        "ros_bridge": getattr(ros_bridge, "__file__", None),
    },
    "T_imu_lidar_source": t_il_src,
    "split_in_count": len(split.in_set),
    "split_out_count": len(split.out),
    "bag_path": bag_path,
    "bag_size_bytes": bag_size,
    "bag_first_kf_uid": bag_pf.get("first_kf_uid"),
    "bag_last_out_uid": bag_pf.get("last_out_uid"),
    "budget_root": ox_root,
    "used_at_start_tree_bytes": used_at_start,
    "used_at_start_gib": used_at_start / (1 << 30),
    "filesystem_free_bytes": free_bytes,
    "filesystem_free_gib": free_bytes / (1 << 30),
    "max_gib": max_gib,
    "max_bytes": max_bytes,
    "total_cap_gib": total_cap_gib,
    "total_cap_bytes": total_cap_bytes,
    "reserve_bytes": reserve_bytes,
    "log_reserve_bytes": log_reserve_bytes,
    "min_free_bytes": min_free_bytes,
    "cap_headroom_bytes": cap_headroom,
    "fs_headroom_bytes": fs_headroom,
    "allowed_bytes": allowed_bytes,
    "checks": checks,
    "all_passed": all(checks.values()),
}
print(json.dumps(snapshot, indent=2))
if not snapshot["all_passed"]:
    raise SystemExit("Preflight quota/dependency checks failed")
PY
)"
PY_RC=$?
set -e

echo "$SNAPSHOT_JSON"
if [[ "$PY_RC" -ne 0 ]]; then
  echo "ERROR: conda consumer / budget preflight failed with exit code $PY_RC" >&2
  exit "$PY_RC"
fi

if [[ "$PREFLIGHT_ONLY" -eq 1 ]]; then
  echo "=== [OXF-FULL-B0-R1] --preflight-only complete (no run_dir created, no ROS started) ==="
  exit 0
fi

echo "=== [OXF-FULL-B0-R1] 5. Creating independent run_dir and launching controller ==="
mkdir -p "$RUN_DIR"
printf '%s\n' "$SNAPSHOT_JSON" > "$RUN_DIR/host_preflight_snapshot.json"
date -u +"%Y-%m-%dT%H:%M:%SZ" > "$RUN_DIR/started_utc.txt"

set +e
python -u "$CONTROLLER" \
  --run-dir "$RUN_DIR" \
  --bag "$BAG_PATH" \
  --launch "$LAUNCH_FILE" \
  --launch-package "$LAUNCH_PKG" \
  --consumer "$CONSUMER" \
  --repo "$A6_REPO" \
  --calib-yaml "$CALIB_YAML" \
  --split-manifest "$SPLIT_MANIFEST" \
  --max-gib "$MAX_GIB" \
  --total-cap-gib "$TOTAL_CAP_GIB" \
  --reserve-mib "$RESERVE_MIB" \
  --log-reserve-mib "$LOG_RESERVE_MIB" \
  --min-free-gib "$MIN_FREE_GIB" \
  --budget-root "$OX_ROOT" \
  --duration-sec "$DURATION_SEC" \
  --wall-timeout-sec "$WALL_TIMEOUT_SEC" \
  --probe-sec "$PROBE_SEC" \
  --subscription-timeout-sec "$SUB_TIMEOUT_SEC" \
  2>&1 | tee "$RUN_DIR/controller_stdout.log"
rc=${PIPESTATUS[0]}
set -e

echo "=== [OXF-FULL-B0-R1] Controller finished with exit code $rc ==="
exit "$rc"
