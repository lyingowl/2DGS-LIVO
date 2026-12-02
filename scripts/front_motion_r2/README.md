# FRONT-MOTION-R2 复算

在仓库根目录运行，已存在的研究产物根为 output/graduation。prepare.py 的三个参数为输出目录、原样本目录和 bag。D03 的原样本是 front_motion_r1，D02 用 front_mask_r1 的历史时刻冻结不重叠窗口。需 source /opt/ros/noetic/setup.bash。D02 取证使用前轮前端源码，另外施加 epochs.patch，把 prepare.py 写出的 targets.txt 放在独立前端副本 Log 目录，照 FRONT-MOTION-R1 的 run.sh 回放 Dboth。D02 掩膜复用 scripts/front_mask_r2/masks.py 和固定 LR-ASPP 权重。

在既有产物上复算采样及比较：

```bash
root=output/graduation/front_motion_r2
previous=output/graduation/front_motion_r1
python3 scripts/front_motion_r1/blind.py "$root" Dynamic02 "$root/projected_attempt1.txt"
python3 -m scripts.front_motion_r2.paired "$root/dev" "$previous/masks"
python3 -m scripts.front_motion_r2.paired "$root" "$root/masks"
python3 scripts/front_motion_r2/score.py "$root" "$previous" scripts/front_motion_r2/labels.csv
```

D02 复算原次投影的采样时，census.txt 提供全体冻结帧（含零画内点）的复验计数。D03 二维剔除位须与之前封存的结果完全一致。scored.csv 与 dev/scored.csv 中 dz、threshold 的单位为米，pix 为 320×240 分辨率的像素。未知和缺证据均保留在统计中。
