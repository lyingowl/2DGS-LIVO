# Current research state

2026-11-19 UTC。`OXF-RAM-FIX` `closed`：针对 `fastlivo_mapping` 的 `Feature::img_` 无界保留（`1440×1080` `cv::Mat` 在无淘汰 `VIOManager::feat_map` 中累积）以及 `vio.cpp:927` `patch_temp` 与 `vio.cpp:369` `warp_map` 泄漏，实施显式 opt-in `vio/feat_map_max_frame_age=400`（默认 `0` 关闭，M3DGR 等不变）+ `malloc_trim(0)` 修复。单次宿主 361 s 受控验证（`20261119T_oxf_ram_fix`，`428.004 s` 墙钟 / `361.146 s` 源时，`exit 0`）将 **`fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 降至 `1,279.691 MiB`（`-88.6%`）**、晚段（`150.25–361.95 s`）斜率降至 **`-0.0218 MiB/s`**、整机最低 `MemAvailable` 提升至 **`9,069.645 MiB`（`8.857 GiB`）**、树 `Swap = 0.000 MiB`，且前 `0–287 s` 轨迹 SE3 对齐 RMSE 仅 `7.42 mm`。同次运行完整通过 B0 全窗口派生（`6,725` KF / `3,743` clouds，覆盖 `first_kf` 至 `last_out`）、同流双臂 trace（Legacy `180` 自锁 vs GATE `249` 直达末尾）与全窗口 `128/128` 留出 UID 的 replay 元数据零泄漏。[解决报告](../../../docs/graduation/oxf_ram_fix_report.md) · [独审](../../../docs/graduation/oxf_ram_fix_review.md) · [Architect](../../../docs/arch/oxf_ram_fix_checkpoint.md)。

## In flight

无运行任务。独立只读 Reviewer 子代理 `824b1afb-8d30-4a9d-8efe-e76a38c48a57` 裁定 `ACCEPT`（零勘误）；Architect checkpoint `ok`。

## Next action

前端内存瓶颈与 `361 s` 全窗口 B0 因果 replay（`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`）已完整交接给 Planner。Planner 现可直接基于该全窗口 replay 规划 B1 基线/候选训练对比以及训练期 `CameraProvider` 缓存隔离认证（`b0_training_cache_and_full_isolation`）；在获得 Planner/用户对 B1 GPU 训练的明确批准前，不启动任何 GPU 训练。

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。

Doc收口链接检查：links2584/broken23/new_broken0，exit0。
