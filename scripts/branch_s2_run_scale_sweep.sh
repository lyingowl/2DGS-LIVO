#!/bin/bash
# E-BRANCH/S2  尺度扫描：27 dB(5帧) -> 16.65 dB(427帧) 的退化来自哪里
#
# 已排除的候选（本轮，产物 output/branch_p、output/branch_s）：
#   迭代预算    D30k 30000 迭代 train 18.14，比 1000 迭代只涨 ~1 dB
#   前向模型    单帧过拟合 31.28 dB、五帧 27.18 dB（文献训练视角层 25-31 dB）
#   深度监督对抗 五帧加/去 LiDAR 深度损失 27.18 vs 27.55，无差异
#   容量不足    S_noreset 地图 592,987 > S_base 350,950，train 反而 16.35 < 16.65
#   周期重置湮灭 同上，关掉重置不改善全序列质量
#   8.8M 全量初始化 6 GB OOM（torch.OutOfMemoryError, tried 1.58 GiB）
#
# 现存两个候选：
#   (A) 跨视角几何一致性：轨迹长 146 s / 5.2 m，位姿漂移或逐帧时间错位使远处视图互相矛盾
#   (B) 覆盖：初始化随机抽稀掉 61.4% 已去重点，致密化补不回
# 判别：若 train PSNR 随帧数单调下降且帧数小时就饱和在高值 -> 支持 (A) 的"跨度"效应；
#       若 D_dense 明显优于 B_* -> 支持 (B)。
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
export PYTHONPATH=/tmp/rostub:${PYTHONPATH}
R=output/s6/r3q0_ctl001/replay
NPC=$(/home/zcyf/anaconda3/envs/gs_env/bin/python - "$R" <<'PY'
import json,sys,numpy as np
from pathlib import Path
R=Path(sys.argv[1]); ents=[json.loads(l) for l in open(R/"manifest.jsonl") if l.strip()]
kf=[];pc=[]
for e in ents:
    p=R/e['path']
    if not p.exists(): continue
    with np.load(p,allow_pickle=False) as d:
        (kf if e['type']=='keyframe' else pc).append(float(d['ts']))
kf=np.array(kf);pc=np.array(pc)
print(" ".join(str(int((pc<=kf[n-1]+0.25).sum())) for n in (5,25,100)))
PY
)
read -r C5 C25 C100 <<<"$NPC"
echo "clouds for 5/25/100 keyframes = $C5 / $C25 / $C100"

BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir $R
      --window_size 0 --replay_ingest_every_n_iters 0 --test_every 8 --opacity_reset_value 0.1
      --seed 1 --iterations 10000 --test_iterations 10000 --save_iterations 10000"
DENSE="--pointcloud_near_keep_prob 1.0 --pointcloud_mid_keep_prob 1.0 --pointcloud_far_keep_prob 1.0 --pointcloud_gray_keep_prob 1.0"

arm () {
  local name=$1; shift
  local O=output/branch_s2/$name
  rm -rf "$O"; mkdir -p "$O"
  echo "[$(date '+%F %T')] START $name"
  conda run --no-capture-output -n gs_env python -u train_slam.py $BASE -m "$O" "$@" > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $name"
  awk -F, '$3=="all"{printf "   %-6s psnr=%6.2f ssim=%5.3f lpips=%5.3f cams=%s\n",$2,$5,$6,$7,$8}' "$O/eval_log_full.csv"
  grep -o "sampled_points=[0-9]*" "$O/train.log" | head -1
  grep -o "Points=[0-9]*" "$O/train.log" | tail -1
}

arm B5   --replay_max_keyframes 5   --replay_max_pointclouds $C5
arm B25  --replay_max_keyframes 25  --replay_max_pointclouds $C25
arm B100 --replay_max_keyframes 100 --replay_max_pointclouds $C100
arm B427
arm D_dense $DENSE
echo ALL_DONE
