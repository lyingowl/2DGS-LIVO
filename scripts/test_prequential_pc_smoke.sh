#!/bin/bash
# Smoke test for prequential point cloud ingestion (G1 supplement)
# Runs 20 iterations with --prequential_point_cloud_ingest and checks:
# 1. Process exits cleanly
# 2. Log contains "prequential_mode=True" from ReplayPointCloudProvider
# 3. Log contains at least one "advance] frame_ts=" message (point cloud ingested)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

RUN_ID="g1_pc_smoke_$(date +%s)"
OUT_DIR="output/s6/$RUN_ID"
REPLAY_DIR="output/s6/r3q0_run001/replay"

if [[ ! -d "$REPLAY_DIR" ]]; then
    echo "[ERROR] Replay dir $REPLAY_DIR not found; run r3q0_run001 first."
    exit 1
fi

if [[ -e "$OUT_DIR" ]]; then
    echo "[ERROR] $OUT_DIR already exists"
    exit 1
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting smoke test: run_id=$RUN_ID"

conda run --no-capture-output -n gs_env python -B train_slam.py \
    -s dummy \
    --calib_yaml config/pinhole_m3dgr.yaml \
    --offline_replay_dir "$REPLAY_DIR" \
    --replay_ingest_every_n_iters 5 \
    --prequential_point_cloud_ingest \
    --iterations 20 \
    --test_every 0 \
    --model_path "$OUT_DIR" \
    --seed 0 \
    > "$OUT_DIR.log" 2>&1

EXIT_CODE=$?
if [[ $EXIT_CODE -ne 0 ]]; then
    echo "[FAIL] Process exited with code $EXIT_CODE"
    tail -50 "$OUT_DIR.log"
    exit 1
fi

if ! grep -q "prequential_mode=True" "$OUT_DIR.log"; then
    echo "[FAIL] Log missing 'prequential_mode=True'"
    exit 1
fi

if ! grep -q "advance] frame_ts=" "$OUT_DIR.log"; then
    echo "[FAIL] Log missing 'advance] frame_ts=' (no clouds ingested)"
    exit 1
fi

echo "[PASS] Smoke test passed"
echo "[LOG] $OUT_DIR.log"
