# E-S6-R3 Q1 未关闭项①：未来辅助初始化（序贯点云）预注册

状态：**已冻结（2026-10-14，依据用户"第一项需要"）**。用户未另行审阅本文件。不改判 H6，不入 `paper_evidence.md`。

## 1. 问题
`r3q1a_human_s{0,1}` 在启动时把全时段点云（holdout exclude 后）一次性 bootstrap，地图从第 1 次迭代起就含"未来"时刻的几何与颜色。本测量检查：只用"当前帧及以前"的点云，acceptance 三列是否明显变化。

## 2. 配置
与 `r3q1a_human_s{0,1}` 逐字相同，只加 `--prequential_point_cloud_ingest`：
`train_slam.py -s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_dir docs/stage6/s6_r3q1_acceptance_pack/masks --prequential_mask_missing full_only --prequential_run_id <ID> --replay_holdout_cloud_mode exclude --loop_dedup --prequential_point_cloud_ingest --seed {0,1}`
- run：`r3q1b_human_s0`、`r3q1b_human_s1`，串行。

**已知非单因素差异（事前登记）**：序贯 `advance()` 中的增量去重用 `ReplayPointCloudProvider._simple_deduplicate`（floor 量化、只查同一体素），与 `--loop_dedup` 的 3×3×3 邻域不同；bootstrap 阶段两臂一致。因此本测量的差异 = "去掉未来点云" + "增量去重口径"，不是纯单因素。

## 3. 有效性
- 每个 run masked 行 = 40，uid 集合与 acceptance 包一致，每帧评测一次（`first_eval=1`、无重复）。
- 日志含 `prequential_mode=True` 且有 `advance] frame_ts=` 行；slam_cfg `prequential_point_cloud_ingest=true`。
- seed 间 PSNR_full 中位相对差 ≤ 10%，否则降级为描述性。

## 4. 指标与判据
- 三列中位数（static/dynamic/full），两 seed 平均，记作 r3q1b；与 r3q1a 同口径比较，Δ = r3q1b − r3q1a。
- 判据（三列各自）：|Δ| < 0.5 dB → "未来辅助初始化对该列影响小"；否则 → "影响不可忽略"，三列以 r3q1b 为准登记。
- 本测量只关闭或保留"未来辅助初始化"一项；**Q1 是否通过仍由用户裁定**。

## 5. 停止条件
2 个 run 跑完即停，不追加 seed，不改阈值。
