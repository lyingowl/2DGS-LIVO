#!/bin/bash
# E-BRANCH/S  2x2 因子：全序列静态模式下，17 dB 天花板来自哪里
#
# 已确立的边界条件（本轮实验，产物 output/branch_p、output/branch_d）：
#   单帧 train 31.28 dB / 五帧 27.18 dB -> 前向模型（相机链、内参、图像链、光栅化器）正常
#   五帧加/去 LiDAR 深度损失 27.18 vs 27.55 -> 深度监督不与 RGB 对抗，外参/时间对齐过关
#   全 427 帧 30000 迭代 -> train 18.14 / test 16.98，且 1000->30000 迭代只涨 0.3 dB
#   => 天花板与迭代预算无关。本实验检验另外两个候选机制。
#
# 因子1  周期透明度重置：3000（默认）vs 100000（关闭）
#        依据 P1/P2/P3 均在重置后的检查点掉到 10-14 dB 再花数千迭代恢复
# 因子2  初始化几何量：随机 keep_prob 抽稀（147,529 点）vs 不抽稀（0.05m 体素去重 381,719 点）
#        依据 bootstrap 对 8,808,408 个原始 LiDAR 点的总留存率仅 1.67%
#
# 全部静态模式、427 帧、10000 迭代。逐迭代成本与帧数无关，四臂耗时相近。
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
      --window_size 0 --replay_ingest_every_n_iters 0 --test_every 8
      --opacity_reset_value 0.1 --seed 1
      --iterations 10000 --test_iterations 5000 10000 --save_iterations 10000"

arm () {
  local name=$1; shift
  local O=output/branch_s/$name
  rm -rf "$O"; mkdir -p "$O"
  echo "[$(date '+%F %T')] START $name"
  conda run --no-capture-output -n gs_env python -u train_slam.py $BASE -m "$O" "$@" > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $name"
  awk -F, '$3=="all"{printf "   %-6s iter%6s psnr=%6.2f ssim=%5.3f lpips=%5.3f cams=%s\n",$2,$1,$5,$6,$7,$8}' "$O/eval_log_full.csv"
  grep -o "Points=[0-9]*" "$O/train.log" | tail -1
}

arm S_base
arm S_noreset     --opacity_reset_interval 100000
arm S_denseinit   --disable_pointcloud_sampling
arm S_both        --opacity_reset_interval 100000 --disable_pointcloud_sampling
echo ALL_DONE
