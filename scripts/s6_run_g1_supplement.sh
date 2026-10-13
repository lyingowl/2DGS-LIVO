#!/bin/bash
# E-S6-R3 Task-G1 supplement: prequential point cloud ingest ablation
#   (frozen prereg docs/stage6/e_s6_r3_task_g1_supplement_prereg.md)
#   bash scripts/s6_run_g1_supplement.sh [--dry-run]
set -eo pipefail

DRY_RUN="${1:-}"
if [[ "$DRY_RUN" != "--dry-run" && -n "$DRY_RUN" ]]; then
    echo "Usage: $0 [--dry-run]"; exit 1
fi
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting s6_run_g1_supplement.sh (dry_run=$([[ "$DRY_RUN" == "--dry-run" ]] && echo true || echo false))"

REPLAY_DIR="output/s6/r3q0_run001/replay"
if [[ ! -d "$REPLAY_DIR" ]]; then
    echo "[ERROR] Replay dir $REPLAY_DIR not found; run r3q0_run001 first."; exit 1
fi

# B-A-B-A: prequential (B) vs freeze_map (A)
RUNS=(
    "rb_g1s_001 prequential"
    "rb_g1s_002 freeze"
    "rb_g1s_003 prequential"
    "rb_g1s_004 freeze"
)

for entry in "${RUNS[@]}"; do
    RUN_ID="${entry%% *}"
    for d in "output/s6/$RUN_ID" "docs/stage6/s6_${RUN_ID}_raw_results"; do
        if [[ -e "$d" ]]; then echo "[ERROR] $d already exists; will not overwrite"; exit 1; fi
    done
done

if [[ "$DRY_RUN" != "--dry-run" ]]; then
    OTHER_PIDS=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null || true)
    if [[ -n "$OTHER_PIDS" ]]; then
        echo "[ERROR] Other compute processes on GPU:"; echo "$OTHER_PIDS"; exit 1
    fi
fi

for entry in "${RUNS[@]}"; do
    RUN_ID="${entry%% *}"
    MODE="${entry##* }"
    MODEL_DIR="output/s6/$RUN_ID"

    # 基础命令：直接调用 train_slam.py，replay 50 帧
    CMD="mkdir -p $MODEL_DIR && conda run --no-capture-output -n gs_env python -u train_slam.py"
    CMD="$CMD -s dummy -m $MODEL_DIR --calib_yaml config/pinhole_m3dgr.yaml"
    CMD="$CMD --offline_replay_dir $REPLAY_DIR"
    CMD="$CMD --replay_ingest_every_n_iters 5 --replay_max_keyframes 50"
    CMD="$CMD --iterations 2000 --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and"
    CMD="$CMD --fps_log_interval_sec 5 --fps_window_sec 5"
    CMD="$CMD --verbose_slam_logs --enable_render_breakdown --use_epoch_dedup --enable_timing_detail --timing_detail_sample_every 4"
    CMD="$CMD --seed 0"

    # A 臂：--freeze_map_after_bootstrap（禁用在线 extend）
    # B 臂：--prequential_point_cloud_ingest（序贯点云摄入）
    if [[ "$MODE" == "freeze" ]]; then
        CMD="$CMD --freeze_map_after_bootstrap"
    else
        CMD="$CMD --prequential_point_cloud_ingest"
    fi

    CMD="$CMD > $MODEL_DIR/train_stdout.log 2>&1"

    if [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "[DRY-RUN] $CMD"; continue
    fi
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting: $RUN_ID ($MODE)"
    if ! eval "$CMD"; then
        echo "[ERROR] Run $RUN_ID failed"; exit 1
    fi

    # 收集原始产物
    RAW_DIR="docs/stage6/s6_${RUN_ID}_raw_results"
    mkdir -p "$RAW_DIR"
    for f in slam_cfg.json loss_log.csv train_stdout.log fps_log.csv timing_detail.csv render_prep_calls.csv; do
        [[ -f "$MODEL_DIR/$f" ]] && cp "$MODEL_DIR/$f" "$RAW_DIR/"
    done
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Completed: $RUN_ID (raw results -> $RAW_DIR)"
done

[[ "$DRY_RUN" == "--dry-run" ]] && echo "=== End of DRY-RUN ===" || echo "[$(date '+%Y-%m-%d %H:%M:%S')] All 4 runs completed"
