#!/usr/bin/env bash
# OXF-FULL-B1-R1 independent 180s guarded evaluation entry (separate from 480s training).
# Enforces launch-to-group-exit 180s hard limit via oxford_guard.py (--ready-path ""),
# blocks on runtime leak abort, and evaluates official NVS 128 + >128 depth +
# 360s_full_window and 140s_frozen geometry ROIs separately.
set -euo pipefail

set +u
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env
set -u

ROOT=/home/zcyf/Project/2d-gaussian-splatting
OX=$ROOT/output/cross_dataset/oxford_spires
B1_DIR=$ROOT/cross_dataset/oxford_spires/oxf_full_b1
B1_MODE=${B1_MODE:-r1}
RUN_ARG=""
EVAL_OUT_ARG=""
REPLAY_ARG=${B1_REPLAY_DIR:-}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --r4)
      B1_MODE=r4
      shift
      ;;
    --run-dir)
      RUN_ARG="$2"
      shift 2
      ;;
    --out-dir)
      EVAL_OUT_ARG="$2"
      shift 2
      ;;
    --replay-dir)
      REPLAY_ARG="$2"
      shift 2
      ;;
    *)
      if [ -z "$RUN_ARG" ]; then
        RUN_ARG="$1"
      elif [ -z "$EVAL_OUT_ARG" ]; then
        EVAL_OUT_ARG="$1"
      else
        echo "unknown eval_b1_r1.sh argument: $1" >&2
        exit 2
      fi
      shift
      ;;
  esac
done

if [ -n "$RUN_ARG" ]; then
  RUN="$RUN_ARG"
elif [ "$B1_MODE" = "r4" ]; then
  RUN="$OX/runs/20261122T_oxf_full_b1_r4"
else
  RUN="$OX/runs/20261119T_oxf_full_b1_r1"
fi
EVAL_OUT=${EVAL_OUT_ARG:-$RUN/eval_b1}
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
GUARD=$OX/integration/tools/oxford_guard.py
EVAL_PY=$B1_DIR/eval_b1_r1.py

if [ -e "$RUN/LEAK_STOP_ABORT.json" ]; then
  echo "refusing eval: leak abort exists at $RUN/LEAK_STOP_ABORT.json" >&2
  exit 86
fi
if [ -e "$EVAL_OUT/b1_eval_summary.json" ] || [ -e "$EVAL_OUT/eval_guard_status.json" ]; then
  echo "refusing to overwrite existing evaluation output: $EVAL_OUT" >&2
  exit 3
fi

# Auto-enable R4 post-train gate if --r4 was requested OR if release_plan.json is an R3/R4 plan.
USE_R4_GATE=0
if [ "$B1_MODE" = "r4" ]; then
  USE_R4_GATE=1
elif [ -f "$RUN/governance/release_plan.json" ]; then
  if "$PY" -c "import json,sys; rp=json.load(open(sys.argv[1])); sys.exit(0 if ('source_bag_run_id' in rp or str(rp.get('status','')).startswith('APPROVED_FOR_OXF_FULL_B1_R3')) else 1)" "$RUN/governance/release_plan.json"; then
    USE_R4_GATE=1
  fi
fi

if [ "$USE_R4_GATE" = "1" ]; then
  "$PY" "$B1_DIR/r4_entry_gate.py" check-eval --run-dir "$RUN" || exit 2
else
  test -f "$RUN/governance/leak_watchdog_status.json" || { echo "missing leak_watchdog_status.json" >&2; exit 2; }
  test -s "$RUN/r4/events.jsonl" || { echo "missing closed R4 events.jsonl" >&2; exit 2; }
  test -d "$RUN/terminal_checkpoint" || { echo "missing terminal_checkpoint" >&2; exit 2; }
fi

EXTRA_EVAL_ARGS=()
if [ "$USE_R4_GATE" = "1" ]; then
  EXTRA_EVAL_ARGS+=(--r4)
fi
if [ -n "$REPLAY_ARG" ]; then
  EXTRA_EVAL_ARGS+=(--replay-dir "$REPLAY_ARG")
fi
if [ -n "${B1_EVAL_RUN_SCRIPT:-}" ]; then
  EXTRA_EVAL_ARGS+=(--eval-run-script "$B1_EVAL_RUN_SCRIPT")
fi
if [ -n "${B1_TLS_360:-}" ]; then
  EXTRA_EVAL_ARGS+=(--tls-360 "$B1_TLS_360")
fi
if [ -n "${B1_TLS_140:-}" ]; then
  EXTRA_EVAL_ARGS+=(--tls-140 "$B1_TLS_140")
fi

mkdir -p "$EVAL_OUT"
exec "$PY" "$GUARD" \
  --ready-path "" \
  --hard-sec 180 \
  --work-sec 0 \
  --startup-sec 0 \
  --grace-sec 5 \
  --status-path "$EVAL_OUT/eval_guard_status.json" \
  --log "$EVAL_OUT/eval_console.log" \
  --echo \
  -- \
  "$PY" "$EVAL_PY" \
  --run-dir "$RUN" \
  --out-dir "$EVAL_OUT" \
  --budget-sec 180 \
  "${EXTRA_EVAL_ARGS[@]}"
