# FRONT-MOTION-R3 复算

在仓库根目录运行。先在已有诊断集 `D03-diag` 与 `D02-diag` 上复现 `old`（与 `FRONT-MOTION-R2` 逐点一致）并生成 `new` 对照；再于独立工作副本回放 `Dynamic03.bag`（`D03-new`，距 `FRONT-MOTION-R1` >2.0 s）与 `Dynamic01.bag`（`D01-new`，距 `FRONT-MASK-R2` >1.1 s）执行盲判与独立评分。

```bash
r=output/graduation/front_motion_r3
r1=output/graduation/front_motion_r1
r2=output/graduation/front_motion_r2
m2=output/graduation/front_mask_r2

# 1. 已知诊断样本对照（验证 old 逐点复现 R2）
python3 -m scripts.front_motion_r3.paired_compare "$r2/dev" "$r1/masks" research/experiments/closed/FRONT-MOTION-R2/dev_points.csv
python3 -m scripts.front_motion_r3.paired_compare "$r2" "$r2/masks" research/experiments/closed/FRONT-MOTION-R2/test_points.csv
python3 -m scripts.front_motion_r3.score diag
python3 -m scripts.front_motion_r3.test_r3

# 2. 新冻结时间窗 D03-new / D01-new（prepare → front_replay Dboth → masks → blind → label → paired_compare → score）
python3 -m scripts.front_motion_r3.score pair
```
