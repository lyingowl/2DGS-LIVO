#!/usr/bin/env bash
# OXF-RAM-OBS host preflight & controlled 1 Hz RAM observation launcher.
#
# Preserves R1 frozen inputs, 361 s source target, 600 s wall timeout,
# --max-gib 1.8171, complete Oxford budget_root, 512+64 MiB reserves, 4 GiB min_free,
# and unchanged MemAvailable < 1 GiB protection stop, while applying the approved
# --total-cap-gib 17.1 and wrapping oxford_run_controller.py with observe_ram_obs.py.
set -euo pipefail

PREFLIGHT_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --preflight-only)
      PREFLIGHT_ONLY=1
      ;;
    -h|--help)
      cat <<'EOF'
Usage: bash cross_dataset/oxford_spires/oxf_ram_obs/run_ram_obs_host.sh [--preflight-only]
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
RUN_DIR="$OX_ROOT/runs/20261118T_oxf_ram_obs"
REPLAY_DIR="$RUN_DIR/replay"

OBSERVER="$ROOT/cross_dataset/oxford_spires/oxf_ram_obs/observe_ram_obs.py"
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

MAX_GIB="1.8171"
TOTAL_CAP_GIB="17.1"
DURATION_SEC="361"
WALL_TIMEOUT_SEC="600"
RESERVE_MIB="512"
LOG_RESERVE_MIB="64"
MIN_FREE_GIB="4"
PROBE_SEC="15.0"
SUB_TIMEOUT_SEC="60.0"

echo "=== [OXF-RAM-OBS] 1. No-repeat-launch & frozen input checks ==="
for marker in \
  "$RUN_DIR" \
  "$REPLAY_DIR" \
  "$RUN_DIR/global8_ledger.json" \
  "$RUN_DIR/bridge_status.json" \
  "$RUN_DIR/ram_obs_samples.jsonl"
do
  if [[ -e "$marker" ]]; then
    echo "ERROR: target run artifact already exists (repeat launch forbidden): $marker" >&2
    exit 1
  fi
done

for req_file in \
  "$OBSERVER" \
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

echo "=== [OXF-RAM-OBS] 2. Environment setup (CUDA disabled) ==="
export CUDA_VISIBLE_DEVICES=""
set +u
source "$ROS_SETUP"
source "$FASTLIVO_SETUP"
source "$CONDA_SH"
conda activate gs_env
set -u
cd "$ROOT"

if [[ "${CONDA_DEFAULT_ENV:-}" != "gs_env" ]]; then
  echo "ERROR: expected CONDA_DEFAULT_ENV=gs_env, got '${CONDA_DEFAULT_ENV:-}'" >&2
  exit 1
fi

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

echo "=== [OXF-RAM-OBS] 3. Fresh budget_root & RAM baseline snapshot ==="
set +e
SNAPSHOT_JSON="$(python - <<'PY'
import json, os, shutil, sys, time
sys.path.insert(0, os.environ["B0_A6_REPO"])
sys.path.insert(0, "/opt/ros/noetic/lib/python3/dist-packages")
import torch, rospy
from ros_bridge import load_imu_lidar_extrinsic
from utils.oxford_source import Cam0SplitIndex
from utils.oxford_replay import _tree_bytes

if torch.cuda.is_available():
    raise SystemExit("CUDA must be disabled")
bag_pf = json.load(open(os.environ["B0_PREFLIGHT_BAG_JSON"]))
bag_size = os.path.getsize(os.environ["B0_BAG_PATH"])
assert bag_pf.get("gate_pass") and int(bag_size) == int(bag_pf["bag_size_bytes"])

ox_root = os.environ["B0_OX_ROOT"]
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

mem_kib = {}
for line in open("/proc/meminfo"):
    if ":" in line:
        k, v = line.split(":", 1)
        if k in ("MemTotal", "MemAvailable", "MemFree", "Cached", "Dirty", "SwapTotal", "SwapFree"):
            mem_kib[k] = int(v.strip().split()[0])

checks = {
    "cuda_disabled": not torch.cuda.is_available(),
    "bag_size_matches_audited": int(bag_size) == int(bag_pf["bag_size_bytes"]),
    "free_ge_min_free": free_bytes >= min_free_bytes,
    "cap_headroom_fits_max_bytes": cap_headroom >= max_bytes,
    "fs_headroom_fits_max_bytes": fs_headroom >= max_bytes,
    "allowed_equals_max_bytes": allowed_bytes == max_bytes,
    "mem_available_gt_1gib": mem_kib.get("MemAvailable", 0) > (1 << 20),
}

snap = {
    "schema": "oxf-ram-obs-host-preflight-v1",
    "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "sys_executable": sys.executable,
    "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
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
    "cap_headroom_bytes": cap_headroom,
    "allowed_bytes": allowed_bytes,
    "meminfo_kib": mem_kib,
    "checks": checks,
    "all_passed": all(checks.values()),
}
print(json.dumps(snap, indent=2))
if not snap["all_passed"]:
    raise SystemExit("Preflight checks failed")
PY
)"
PY_RC=$?
set -e

echo "$SNAPSHOT_JSON"
if [[ "$PY_RC" -ne 0 ]]; then
  echo "ERROR: preflight failed ($PY_RC)" >&2
  exit "$PY_RC"
fi

if [[ "$PREFLIGHT_ONLY" -eq 1 ]]; then
  echo "=== [OXF-RAM-OBS] --preflight-only complete ==="
  exit 0
fi

echo "=== [OXF-RAM-OBS] 4. Creating run_dir and launching 1Hz observer + controller ==="
mkdir -p "$RUN_DIR"
printf '%s\n' "$SNAPSHOT_JSON" > "$RUN_DIR/host_preflight_snapshot.json"
date -u +"%Y-%m-%dT%H:%M:%SZ" > "$RUN_DIR/started_utc.txt"

set +e
python -u "$OBSERVER" \
  --run-dir "$RUN_DIR" \
  --pre-samples 3 \
  --post-samples 2 \
  --interval-sec 1.0 \
  -- \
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
    --subscription-timeout-sec "$SUB_TIMEOUT_SEC"
rc=$?
set -e

echo "=== [OXF-RAM-OBS] Finished with exit code $rc ==="
exit "$rc"
