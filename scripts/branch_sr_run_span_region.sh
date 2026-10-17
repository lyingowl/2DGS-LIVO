#!/bin/bash
# E-BRANCH/SR  跨度 × 区域 解耦
# branch_s2 的 B5/B25/B100/B427 同时改变了跨度与区域（都是从 kf0 起的前缀），
# branch_w 显示仅换区域就能让 100 帧窗口的 train 在 18.49~22.68 间摆动，
# 所以"跨度导致崩塌"尚未被隔离。本实验在同一区域上固定起点、只改跨度。
#   区域 s0  : N=25 已有(B25=24.78) / N=100 已有(W100s0=22.68)
#   区域 s160: N=25 (本实验)        / N=100 已有(18.49)
#   区域 s320: N=25 (本实验)        / N=100 已有(19.47)
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
      --window_size 0 --replay_ingest_every_n_iters 0 --test_every 8 --opacity_reset_value 0.1
      --seed 1 --iterations 10000 --test_iterations 10000 --save_iterations 10000"
for s in 160 320; do
  O=output/branch_sr/N25s$s; rm -rf $O; mkdir -p $O
  echo "[$(date '+%F %T')] START N25s$s"
  conda run --no-capture-output -n gs_env python -u train_slam.py $BASE -m $O \
     --replay_start_keyframe $s --replay_max_keyframes 25 > $O/train.log 2>&1
  echo "[$(date '+%F %T')] DONE N25s$s"
  awk -F, '$3=="all" && $1=="10000"{printf "   %-6s psnr=%.3f ssim=%.4f cams=%s\n",$2,$5,$6,$8}' $O/eval_log_full.csv
  grep -o "Number of points at initialisation : *[0-9]*" $O/train.log | head -1
done
echo ALL_DONE
