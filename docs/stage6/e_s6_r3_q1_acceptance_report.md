# E-S6-R3 线二 acceptance 测量结果（人工口径）

日期：2026-10-13。依据 `e_s6_r3_q1_acceptance_prereg.md`，汇总 `docs/stage6/s6_r3q1a_three_columns_acceptance.json`，原始产物 `docs/stage6/s6_r3q1a_human_s{0,1}_raw_results/`。不改判 H6，不入 `paper_evidence.md`。

## 1. 有效性（§3）
- 两个 run 都 exit 0。每个 run 的 masked 行恰为 40，uid 集合与 acceptance 包完全一致，`first_eval` 全为 1，无重复评测。
- `replay_holdout_cloud_mode=exclude`、`test_every=0`、`iterations=5000`，与 `r3q1r_human_s0_iso` 一致。
- slam_cfg 与 iso_s0 的差异键：掩膜目录、run_id、model_path、seed、git_commit_hash，以及 iso 之后新增参数的默认值键（`pose_chain=lidar_legacy`、`use_exact_vectorized_dedup=false`、`eval_wall_fast=false`、`forgetting_strata_*` 关闭）；`calib_yaml` 只是相对/绝对路径写法不同。新增键都取了不改变行为的值。
- seed 间 PSNR_full 中位数相对差 1.78%，< 10%，不触发停止条件。

## 2. 三列结果（40 帧，人工掩膜，18 帧含动态，unknown=0）

| | seed 0 | seed 1 |
|---|---|---|
| 动态像素占比 | 11.09% | 11.09% |
| PSNR_static 中位 / 均值 | 16.53 / 15.62 | 16.53 / 15.58 |
| PSNR_dynamic 中位 / 均值（18 帧） | 11.79 / 11.90 | 12.00 / 11.78 |
| PSNR_full 中位 / 均值 | 15.48 / 14.72 | 15.75 / 14.79 |

- 静态−动态中位差约 4.5–4.7 dB，两 seed 一致。
- 评测时所处迭代 128–3855（序贯：每帧首次进入训练窗口前评测一次）。
- 参考（不是同一批帧，不可直接比较）：21 帧 calibration 的 iso_s0 中位 static/dynamic/full = 18.32 / 11.91 / 16.29。

## 3. 范围与未关闭项（§4）
- 本测量交付的是 §12.8.12.6 第 4 项"三列产出"在 acceptance 集上的数字，只能称**"固定前端输出下的后端动态质量"**。
- 以下 Q1 未关闭项**不因本测量关闭**：
  - holdout 排除只是共时排除，其余点云仍是全时段一次性 bootstrap，未来辅助初始化的影响未排除（§12.8.18.2）；
  - 覆盖率缺口的逐帧原因分类未补（本次 replay 下 acceptance 40/40 都已评测，但该问题针对 live）；
  - 第 6 项开销合规、第 8 项门控回归在 Q1 交付时已登记，本次未重测。
- **Q1 能否判"通过"由 Planner/用户裁定**，本报告不自动判通过。

## 4. 局限
- 标注全部为矩形（18 个），会使 PSNR_dynamic 偏乐观、PSNR_static 偏保守（与 calibration 登记一致）；unknown 未使用。
- 两 seed 同一 replay 数据，只反映训练随机性，不反映前端变化。
- 40 帧中 22 帧无动态像素，PSNR_dynamic 只基于 18 帧。
