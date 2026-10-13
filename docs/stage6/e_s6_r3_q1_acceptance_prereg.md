# E-S6-R3 线二 acceptance 测量预注册（人工口径）

状态：**已冻结（2026-10-13，依据用户"标注包已经完成标注和填写，可以开始验收"）**。用户未另行审阅本文件。不改判 H6，不入 `paper_evidence.md`。

## 1. 输入
- 掩膜：`docs/stage6/s6_r3q1_acceptance_pack/masks`，40 帧，convert/validate pass（18 帧含 `dynamic` 矩形，unknown=0）。与 21 帧 calibration 零重叠。
- 配置：与 `r3q1r_human_s{0,1}_iso`（Q1-R 隔离复跑）相同，只换掩膜目录：
  `train_slam.py -s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_dir <acceptance masks> --prequential_mask_missing full_only --replay_holdout_cloud_mode exclude --loop_dedup --seed {0,1}`
  （`--loop_dedup`：G4 后默认改为向量化去重，显式回到旧路径以保持与 iso 复跑一致。）
- run：`r3q1a_human_s0`、`r3q1a_human_s1`。

## 2. 指标（`s6_analyze_prequential_three_columns.py`，仅 mask_found=1 的行）
- 主表：`PSNR_static` / `PSNR_dynamic` / `PSNR_full` 的均值与中位数、像素占比、帧数，两 seed 分列并汇总。
- `PSNR_dynamic` 只在含动态像素的帧上有定义。

## 3. 有效性
- 每个 run 的 masked 行 = 40（每帧评测一次）；否则登记缺失 uid，不补跑。
- `replay_holdout_cloud_mode=exclude`；slam_cfg 与 `r3q1r_human_s0_iso` 仅在掩膜目录、run_id、model_path、seed、git_commit_hash 上不同（另须说明默认值变化引入的键）。
- seed 间 PSNR_full 中位数相对差 > 10% → 按 §12.8.12.7 停止条件降级为描述性。

## 4. 验收范围（不越界）
- 本测量只交付 §12.8.12.6 第 4 项"三列产出"在 acceptance 集上的数字。
- §12.8.18 列出的 Q1 未关闭项（未来辅助初始化、覆盖率逐帧原因分类、F 仅横截面相关）不因本测量而关闭。**Q1 能否判"通过"由 Planner/用户在报告后裁定**，本测量不自动判通过。
- 三列只能称"固定前端输出下的后端动态质量"（§12.8.11.3）。

## 5. 停止条件
2 个 run 跑完即停，不追加 seed，不改掩膜。
