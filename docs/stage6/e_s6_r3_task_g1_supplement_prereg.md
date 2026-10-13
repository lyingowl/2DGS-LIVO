# E-S6-R3 Task-G1 补充：序贯点云摄入的质量验证

状态：**待冻结**。起草 2026-10-13。

## 1. 背景

G1 主任务（live/replay 速度差距归因）结论为"冻结在线 extend 解释约 90% 差距"（描述性），建议默认关闭在线 extend（`--freeze_map_after_bootstrap`）。

G2 任务（向量化去重）结果显示，B 臂（`--exact-vectorized-dedup`）比 A 臂（循环去重 + `--freeze_map_after_bootstrap`）的高斯数翻倍（46K vs 24K），推断原因是"去重更快 → 点云队列丢弃更少 → 进入地图的点更多"。但 G2 质量守卫因测试帧集合不同而无法评估。

**问题**：若关闭在线 extend（如 G1 建议），则训练期间不再摄入新点云，地图规模由 bootstrap 固定。这可能导致后续关键帧对应的场景区域缺少高斯覆盖，降低渲染质量。

**方案**：引入序贯点云摄入（`--prequential_point_cloud_ingest`）：按帧时间戳逐步摄入点云（经去重和采样），但不触发在线 extend 的地图更新逻辑。这保留了"冻结地图更新"带来的速度提升，同时让地图规模随训练进展增长。

## 2. 改动

- `train_slam.py` 新增 `--prequential_point_cloud_ingest` 参数。
- `ReplayPointCloudProvider` 在初始化时只用第一帧之前的点云做 bootstrap，剩余点云存为 pending。
- `ReplayCameraProvider.advance()` 返回新摄入帧的时间戳（如有），主循环调用 `PointCloudProvider.advance(frame_ts)` 摄入该时刻之前的所有 pending 点云。
- 点云摄入仍经过去重（`_neighbourhood_novel_mask`）和采样，但不触发 `_try_extend` 的高斯新增与优化器扩容。
- 离线测试（`scripts/test_prequential_pc_smoke.py`）通过：bootstrap 2 个点云，pending 2576 个，每次 advance 按帧时间戳摄入对应点云。

## 3. 假设

H-G1s：序贯点云摄入（B 臂）比冻结地图（A 臂）的 held-out PSNR 更高或相等，且不显著拖慢训练速度。

## 4. 臂与顺序

| ID | 臂 | 配置 |
|---|---|---|
| rb_g1s_001 | B | 基础命令 + `--prequential_point_cloud_ingest` |
| rb_g1s_002 | A | 基础命令 + `--freeze_map_after_bootstrap` |
| rb_g1s_003 | B | 同 001 |
| rb_g1s_004 | A | 同 002 |

基础命令：
```bash
train_slam.py -s dummy -m <MODEL_DIR> --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/s6/r3q0_run001/replay \
  --replay_ingest_every_n_iters 5 --replay_max_keyframes 50 \
  --iterations 2000 --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and \
  --fps_log_interval_sec 5 --fps_window_sec 5 \
  --verbose_slam_logs --enable_render_breakdown --use_epoch_dedup --enable_timing_detail --timing_detail_sample_every 4 \
  --seed 0
```

B-A-B-A 串行，约 20 分钟 GPU（每个 run 约 5 分钟，基于 G1 gap_r1 的 5 分 18 秒）。

## 5. 指标

- **主指标**：iter1000 held-out PSNR。对内测试帧集合须相同，否则该对降级为描述性报告。
- **辅助指标**：
  - `loss_log.csv` 中 iteration ≥ 200 的 iter_total 中位数（速度）。
  - `slam_cfg.json` 中高斯数中位数、总迭代数。
  - `timing_detail.csv` 各分段中位数（raster GPU、backward GPU、render_prep 等）。
- **质量守卫**：ΔPSNR(B−A) 均值 ≥ −0.171 dB（沿用 S1/G2 守卫）。
- **有效性**：
  - B 臂 `slam_cfg.json` 中 `prequential_point_cloud_ingest=true`，A 臂 `freeze_map_after_bootstrap=true`。
  - 每个 run 的 `loss_log.csv` 样本数 ≥ 100。
  - 每个 run 的 iter1000 测试帧数 ≥ 8。

## 6. 判据

- **质量**：两对 ΔPSNR(B−A) 均值 ≥ −0.171 dB。
- **速度**：两对 Δiter_total(B−A) 均值的绝对值 ≤ 10%（序贯摄入不显著拖慢训练）。
- 两项都满足 → 建议把 `--prequential_point_cloud_ingest` 作为默认配置（替代 `--freeze_map_after_bootstrap`）。
- 质量满足但速度不满足 → 只登记，不改默认值。
- 质量不满足 → G1 建议（`--freeze_map_after_bootstrap`）保持有效。

## 7. 停止条件

4 个 run 跑完即停，不追加。

## 8. 边界与局限

- 只在 replay 路径测试，live 路径未验证。
- 只测 50 帧、iter1000 质量，更长训练或更高迭代数的效果未知。
- 序贯摄入的点云仍经过采样（`--disable_pointcloud_sampling` 默认 false），若采样率过低可能仍不足以覆盖新区域。
- 与 G2 的高斯数翻倍现象的关系未直接验证（G2 用的是 live 路径 + `--exact-vectorized-dedup`，本任务是 replay 路径 + 序贯摄入）。

## 9. 冻结记录

**已冻结（2026-10-13，用户批准"冻结G1进行实验"）**。

- 冻结日期：2026-10-13
- Run ID：rb_g1s_001（B 臂），rb_g1s_002（A 臂），rb_g1s_003（B 臂），rb_g1s_004（A 臂）
- 基础命令：如 §4 所列，直接调用 `train_slam.py --offline_replay_dir output/s6/r3q0_run001/replay`
- B 臂配置：基础命令 + `--prequential_point_cloud_ingest`
- A 臂配置：基础命令 + `--freeze_map_after_bootstrap`
- 执行脚本：`scripts/s6_run_g1_supplement.sh`
