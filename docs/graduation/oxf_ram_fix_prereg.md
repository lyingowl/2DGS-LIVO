# OXF-RAM-FIX — FAST-LIVO2 前端内存有界修复与 361 s 全窗口验证预注册

2026-11-19 UTC。用户批准解决 `OXF-RAM-OBS` 定位出的 `fastlivo_mapping` 线性匿名堆增长问题并交付解决报告给 Planner（让 Planner 后续只需聚焦基线/训练问题）。归属 `G6` 支撑 `G7`；**仅限 CPU/ROS，B1/GPU 仍禁止**。

## 1. 源码级根因与最小修复范围

经静态审计 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2` 源码并对照 `OXF-RAM-OBS`（`287.15 s` 源时，`fast_livo` 峰值 `Pss = 11,210.132 MiB`，`Anonymous = 11,199.883 MiB`），确认三大根因：
1. **主因（`vio.cpp:881, 960`）**：`Feature::img_` 对每帧全尺寸 `1440×1080` 灰度 `cv::Mat`（`1.483 MiB`）保持强引用，且 `VIOManager::feat_map` 无任何按帧龄或空间淘汰；`OXF-RAM-OBS` 中 `5,151 / 5,462` 帧（`94.3%`，含晚段 `2,454 / 2,600` 帧）均持续向 `feat_map` 追加 `VisualPoint`（共 `586,064` 点），永久钉住 `~7.64–8.0 GiB` 图像缓冲、`~0.55 GiB` 结构对象及 `glibc` 堆碎片（`~1.5–2.0 GiB`）。同时 `vio.cpp:1854` 打印的 `"Sparse Map Size"` 实为被形参遮蔽的 LIO `voxel_map_.size()`，故 LIO 桶增速放缓 `4.5×` 不影响 VIO 帧图像累积。
2. **明确内存泄漏（`vio.cpp:927`）**：`updateVisualMapPoints()` 在判定 `add_flag` 之前执行 `new float[patch_size_total]`，`!add_flag` 时从未 `delete[]`。
3. **次要泄漏（`vio.cpp:369`）**：`!normal_en` 时 `warp_map.clear()` 未先 `delete pair.second`。

**最小修复（显式 opt-in，默认 OFF 保持 M3DGR 及所有旧配置 100% 不变）**：
- 在 `FAST-LIVO2` `VIOManager` 新增 `vio/feat_map_max_frame_age`（默认 `0` = 关闭）与 `vio/feat_map_prune_interval`（默认 `20` 帧）：当启用时，在每帧 `processFrame()` 末尾按帧龄 `id_ < cur_id - max_frame_age` 安全淘汰过期 `Feature`（联动重置 `VisualPoint::ref_patch` / `has_ref_patch_` / `is_converged_`）、删除无观测 `VisualPoint` 与空 `VOXEL_POINTS` 桶，并在 `#ifdef __GLIBC__` 下调用 `malloc_trim(0)` 归还空闲堆页。
- 修复 `vio.cpp:927` `patch_temp` 泄漏（仅在 `if (add_flag)` 分支内分配并提取 patch）与 `vio.cpp:369` `warp_map` 释放泄漏。
- 仅在 `config/oxford_spires.yaml` 显式启用 `vio/feat_map_max_frame_age: 400`、`vio/feat_map_prune_interval: 20`（约 `20 s` 局部视觉窗，不改 `1440×1080` 分辨率、`scale: 1.0`、外参或话题契约，不裁剪 LIO `voxel_map_`）。

## 2. 验证运行契约与通过门

- **运行配置**：独立新目录 `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/`，沿用 R1 / `OXF-RAM-OBS` 冻结 `bag0.bag`、标定、split、`--max-gib 1.8171`（`1,951,096,268` B）、`--duration-sec 361`、`--wall-timeout-sec 600`、`512+64 MiB` reserves、`4 GiB` min_free、`CUDA_VISIBLE_DEVICES=""`、原 `MemAvailable < 1 GiB` 硬门不变；按当前 `budget_root` 逻辑占用（`16,699,666,350 B`，`15.553 GiB`）设 `--total-cap-gib 18.1`（不删旧轮），全程开启同口径 `1 Hz` `/proc` 观测（`<= 10 MiB`）。
- **通过标准**：
  1. **构建与默认等价**：`catkin_make` 零错误，M3DGR / 默认配置 `feat_map_max_frame_age == 0` 逻辑不变。
  2. **内存有界与 361 s 完成**：`controller_exit_code == 0`、`ledger_status == "complete"`、`bridge_phase == "complete"`，`MemAvailable` 全程 `> 1 GiB`，`fast_livo` 峰值 `Pss` 有界（较 `OXF-RAM-OBS` `11,210 MiB` 显著下降且晚段斜率趋近平台）。
  3. **B0 全窗口端点、双臂与隔离复核**：新 replay 覆盖 `first_kf` 至 `target_last_out`（`1710257019724817184 ns`）；在完整 `361 s` 轨迹上复核相邻真实源跳变 `> 2 m / > 45°`、legacy vs GATE 两臂准入及 `GATE last_accepted >= target_last_out`、以及全部 `128` 留出 UID 的 replay 元数据零 test 泄漏（含反例夹具），并比对前 `0–287 s` 相对 `OXF-RAM-OBS` 的轨迹一致性。
- **预算与边界**：单次宿主 CPU/ROS 派生 + 离线分析总墙钟 `<= 45 min`，禁止 GPU/训练/删除旧数据；完成后由独立只读 Reviewer 审查与 Architect checkpoint 收口。
