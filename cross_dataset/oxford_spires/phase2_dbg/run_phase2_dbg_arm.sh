#!/usr/bin/env bash
# Serialized single-arm Phase 2 D+B+G pipeline (one arm per invocation, exclusive GPU 0):
#   GPU lock + idle precheck -> warm replay page cache -> prepare (CPU) -> train (360 s, guarded)
#   -> eval_sched_b2.py (NVS-128 + online Delta_forget) -> hard-stop summary -> archive -> /dev/shm cleanup.
# Usage: bash run_phase2_dbg_arm.sh <g1|bg|bd|bdg>
set -euo pipefail
ARM="${1:?arm required: g1|bg|bd|bdg|g1_r2|bg_r2|bd_r2|bdg_r2}"
ROOT=/home/zcyf/Project/2d-gaussian-splatting
HERE=$ROOT/cross_dataset/oxford_spires/phase2_dbg
PY=/home/zcyf/anaconda3/envs/surfel_splatting/bin/python
REPLAY=$ROOT/output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay
case "$ARM" in
  *_r2) RUN_ID=20261127T_phase2_dbg_${ARM} ;;
  *) RUN_ID=20261126T_phase2_dbg_${ARM} ;;
esac
SHM=/dev/shm/phase2_dbg_run/$ARM
DEST=$ROOT/output/graduation/phase2_dbg/$ARM
LEDGER=$ROOT/output/graduation/phase2_dbg/launch_ledger.jsonl
mkdir -p "$(dirname "$DEST")" /dev/shm/phase2_dbg_run

ledger() { "$PY" -c "import json,sys,time; print(json.dumps(dict(utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()), arm=sys.argv[1], stage=sys.argv[2], detail=sys.argv[3])))" "$ARM" "$1" "$2" >>"$LEDGER"; }

test ! -e "$DEST" || { echo "refusing: $DEST exists" >&2; exit 3; }
test ! -e "$SHM" || { echo "refusing: $SHM exists" >&2; exit 3; }

# 1. GPU lock + idle precheck
PL=$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits | head -1 | tr -d ' ')
NPROC=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | grep -c . || true)
if [ "${PL%%.*}" != "100" ] || [ "$NPROC" != "0" ]; then
  ledger precheck_fail "power_limit=$PL gpu_procs=$NPROC"; echo "[blocker] power_limit=$PL gpu_procs=$NPROC" >&2; exit 5
fi
ledger precheck_ok "power_limit=${PL}W gpu_procs=0"

# 2. Warm read-only replay into page cache (avoid SMR HDD stalls)
T0=$(date +%s.%N); cat "$REPLAY"/manifest.jsonl >/dev/null; find "$REPLAY" -type f -print0 | xargs -0 cat >/dev/null
ledger page_cache_warm "sec=$(echo "$(date +%s.%N) - $T0" | bc)"

# 3. Prepare (pure CPU)
CUDA_VISIBLE_DEVICES="" "$PY" "$HERE/prepare_phase2_dbg.py" --arm "$ARM" --run-id "$RUN_ID" --run-dir "$SHM"
ledger prepared "$SHM"

# 4. Train (guarded, private roscore, 6144 MiB cap)
T1=$(date +%s)
set +e
bash "$HERE/train_phase2_dbg.sh" --arm "$ARM" --run-id "$RUN_ID" --run-dir "$SHM"
TRC=$?
set -e
ledger train_exit "rc=$TRC wall_sec=$(( $(date +%s) - T1 ))"

# 5. Eval (only if train exited cleanly; source ROS env so scene/__init__.py can import rospy)
ERC=99
if [ "$TRC" = "0" ]; then
  set +u
  [ -f /opt/ros/noetic/setup.bash ] && source /opt/ros/noetic/setup.bash
  set -u
  set +e
  "$PY" "$ROOT/cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py" --run-dir "$SHM" --arm "$ARM"
  ERC=$?
  set -e
fi
ledger eval_exit "rc=$ERC"

# 6. Hard-stop summary
HRC=99
if [ "$ERC" = "0" ]; then
  set +e
  python3 "$HERE/summarize_phase2_dbg_arm.py" --run-dir "$SHM" --arm "$ARM"
  HRC=$?
  set -e
fi
ledger hard_stop_check "rc=$HRC"

# 7. Archive (workcopy is reproducible from build_phase2_dbg_workcopy.py; keep its patch hash)
sha256sum "$HERE/phase2_dbg_workcopy.patch" >"$SHM/governance/workcopy_patch.sha256"
mkdir -p "$DEST"
tar -C "$SHM" --exclude=./workcopy -cf - . | tar -C "$DEST" -xf -
rm -rf "$SHM"
ledger archived "$DEST"

# 8. Post-run cleanliness
LEFT=$(pgrep -af "rosmaster|train_slam.py" | grep -v pgrep || true)
NPROC2=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | grep -c . || true)
ledger post_clean "gpu_procs=$NPROC2 leftover=[${LEFT}]"
echo "[phase2-dbg] arm=$ARM train_rc=$TRC eval_rc=$ERC hard_stop_rc=$HRC gpu_procs=$NPROC2 leftover=[$LEFT]"
if [ "$TRC" != "0" ] || [ "$ERC" != "0" ]; then exit 4; fi
exit "$HRC"
