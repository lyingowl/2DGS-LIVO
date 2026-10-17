#!/bin/bash
# E-BRANCH/P  GS 管线标准过拟合探针
#
# 判据（对照 plan.md:1905-1912 自登记的文献口径分层：训练视角评测层 = 25-31 dB）：
#   若 train PSNR 能越过 ~28 dB -> 前向模型（相机变换/内参/外参/图像链/光栅化器）正常，
#       train 欠拟合另有原因（正则、几何规模、评测视角选择）。
#   若单帧都到不了 ~28 dB -> 前向模型有 bug，任何路线/参数结论都必须先让位。
#
# P3 与 P2 只差一个 --disable_lidar_depth_loss：若 P3 >> P2，说明 LiDAR 深度监督
# （外参 T_lidar_camera 或时间对齐）在与 RGB 监督对抗，而不是中立。
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
      --window_size 0 --replay_ingest_every_n_iters 0 --opacity_reset_value 0.1 --seed 1
      --iterations 10000 --test_iterations 2000 4000 6000 8000 10000 --save_iterations 10000"

probe () {
  local name=$1; shift
  local O=output/branch_p/$name
  rm -rf "$O"; mkdir -p "$O"
  echo "[$(date '+%F %T')] START $name"
  conda run --no-capture-output -n gs_env python -u train_slam.py $BASE -m "$O" "$@" > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $name"
  awk -F, '$3=="all" && $2=="train"{printf "   %-6s iter%6s psnr=%6.2f ssim=%5.3f\n",$2,$1,$5,$6}' "$O/eval_log_full.csv"
}

probe P1_1kf          --replay_max_keyframes 1 --replay_max_pointclouds 13
probe P2_5kf          --replay_max_keyframes 5 --replay_max_pointclouds 61
probe P3_5kf_nodepth  --replay_max_keyframes 5 --replay_max_pointclouds 61 --disable_lidar_depth_loss
echo ALL_DONE
