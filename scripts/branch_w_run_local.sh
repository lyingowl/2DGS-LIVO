#!/bin/bash
# E-BRANCH/W  等规模局部窗口：局部问题是否"一致地可解"
# B100 已在 100 帧窗口上拿到 train 22.86 / test 18.42，而 B427 全局只有 16.84 / 16.41。
# 若三个等规模(100 帧)窗口在轨迹不同位置上都能维持 ~22 dB，则"全局单图"是聚合问题，
# 分块/局部地图路线成立；若越靠后越差，则是位姿漂移随时长累积。
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
      --window_size 0 --replay_ingest_every_n_iters 0 --test_every 8 --opacity_reset_value 0.1
      --seed 1 --iterations 10000 --test_iterations 10000 --save_iterations 10000"
for s in 0 160 320; do
  O=output/branch_w/W100s$s; rm -rf $O; mkdir -p $O
  echo "[$(date '+%F %T')] START W100s$s"
  conda run --no-capture-output -n gs_env python -u train_slam.py $BASE -m $O \
     --replay_start_keyframe $s --replay_max_keyframes 100 > $O/train.log 2>&1
  echo "[$(date '+%F %T')] DONE W100s$s"
  awk -F, '$3=="all"{printf "   %-6s psnr=%6.2f ssim=%5.3f cams=%s\n",$2,$5,$6,$8}' $O/eval_log_full.csv
  grep -o "Number of points at initialisation : *[0-9]*" $O/train.log | head -1
done
echo ALL_DONE
