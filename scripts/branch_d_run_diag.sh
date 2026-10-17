#!/bin/bash
# E-BRANCH/D  分叉诊断：固定留出集上，"每帧步数不够" 还是 "上游数据/位姿不行"
#
# 两臂共享同一批留出 UID。留出成员只由 (replay_idx+1) % test_every 决定，与摄入节奏
# 无关，所以两臂的最终留出集是同一批 61 帧 —— 这是本次实验可以纵向比较的前提。
#
#   B5k  现行流式方案：滑窗 32、每 8 迭代摄入 1 帧、5000 迭代（实测每帧中位 8 步梯度）
#   D30k 静态模式 = 离线等价上界：不流式、不滑窗 eviction、30000 迭代、
#        全部 2689 幅 LiDAR 云在 iter 0 进 bootstrap、lambda_normal 在 7000 真正生效
#
# D30k 故意违反实时性，只作诊断上界，不是可交付配置。
#
# 已登记的泄漏限制（结论必须带上）：replay_holdout_cloud_times 只从 --prequential_mask_dir
# 的 UID 填充（train_slam.py:2295-2320），本实验不带 mask 目录，所以留出帧自身的共时
# LiDAR 云仍在 bootstrap 里。D30k 的数字因此是**乐观**上界。
set -e
cd /home/zcyf/Project/2d-gaussian-splatting

export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
COMMON="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
        --test_every 8 --opacity_reset_value 0.1 --seed 1
        --test_iterations 1000 3000 5000 10000 20000 30000 --save_iterations 30000"

run () {
  local name=$1; shift
  local O=output/branch_d/$name
  rm -rf "$O"; mkdir -p "$O"
  echo "[$(date '+%F %T')] START $name"
  conda run --no-capture-output -n gs_env python -u train_slam.py $COMMON -m "$O" "$@" \
      > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $name rc=$?  $(tail -1 $O/train.log | cut -c1-120)"
}

# B5k —— 对照：与 r3q1c/r3or_R2 同scheme，唯一区别是把 test_every 从 0 打开
run B5k --window_size 32 --replay_ingest_every_n_iters 8 --iterations 5000

# D30k —— 诊断上界：离线等价
run D30k --window_size 0 --replay_ingest_every_n_iters 0 --iterations 30000

echo ALL_DONE
