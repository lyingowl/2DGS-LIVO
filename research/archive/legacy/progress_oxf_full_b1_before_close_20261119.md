# OXF-RAM-FIX — closed

2026-11-19 UTC：用户批准OXF-FULL-B1，planned。FIX replay为冻结输入；Architect准备中，Coder/独立Reviewer为独立Hydrogen新会话，尚未派发。CPU准备≤30min，实际隔离/来源门未过不GPU；获门禁放行后seed1 GATE-on训练420＋评测180≤600墙秒/2触CUDA阶段，含失败不自动补跑。 [预注册](../../../docs/graduation/oxf_full_b1_prereg.md)。以下为FIX已结案证据。

2026-11-19 UTC。[解决报告](../../../docs/graduation/oxf_ram_fix_report.md) · [独审](../../../docs/graduation/oxf_ram_fix_review.md) · [Architect](../../../docs/arch/oxf_ram_fix_checkpoint.md)。

定位出 `fastlivo_mapping` 在 `OXF-RAM-OBS` 中以 `~33 MiB/s` 墙钟线性增长至 `11,210.132 MiB` `Pss` 的 C++ 主因为：每个 `Feature::img_` 持有 `1440×1080` 灰度 `cv::Mat`（`1.483 MiB`）引用且 `VIOManager::feat_map` 无帧龄/空间淘汰（`vio.cpp:1854` `"Sparse Map Size"` 实为形参遮蔽下的 LIO `voxel_map_.size()`），另有 `vio.cpp:927` `patch_temp`（`!add_flag`）与 `vio.cpp:369` `warp_map`（`!normal_en`）两处原生泄漏。在 `FAST-LIVO2` 新增显式 opt-in `vio/feat_map_max_frame_age`（默认 `0` 关闭，M3DGR 等旧配置 100% 不变；仅 `oxford_spires.yaml` 设 `400` 帧 / `prune_interval=20`）+ `malloc_trim(0)` 与 `is_converged_` 复位。

单次宿主受控 361 s 验证（`20261119T_oxf_ram_fix`，`02:23:21Z → 02:30:29Z`，`428.004 s` 墙钟 / `361.146 s` 源时，`exit 0`）实证：**`fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 降至 `1,279.691 MiB`（`-88.6%`）**、晚段（`150.25–361.95 s`）墙钟斜率从 `+33.0117 MiB/s` 降至 **`-0.0218 MiB/s`**、整机最低 `MemAvailable` 从 `1,040.648 MiB` 提升至 **`9,069.645 MiB`（`8.857 GiB`）**、树 `Swap = 0.000 MiB`；前 `0–287 s` 与未裁剪 `OXF-RAM-OBS` 公共 `5,150` 帧 SE3 对齐 RMSE 仅 `7.42 mm`（`0.414°`）。同次运行闭合 B0 全窗口派生（`6,725` KF + `3,743` clouds，跨度 `361.196 s`，覆盖 `first_kf` 至 `last_out`）、同流双臂 trace（真实相邻源跳变 `>2 m` 为 `0`；Legacy `180` 帧在 `idx=4902` 自锁 vs GATE `249` 帧、`0` outlier、末准入 `cam0:1710257026.124746684 >= last_out`）及全窗口 `128/128` 留出 UID 的 replay 元数据零泄漏（`0` test / `0` unknown，`fixture_passed=true`）。训练期 `CameraProvider` 缓存隔离、跨运行公共坐标系几何与 B1 GPU 训练仍为 `not_measured`（待 Planner/用户另批）。

独立只读 Reviewer 子代理（`824b1afb-8d30-4a9d-8efe-e76a38c48a57`）裁定 `ACCEPT`（零正文勘误）；Architect checkpoint `ok`（主仓库核心文件/flags 零变动）。[前轮 progress 归档](progress_oxf_ram_fix_before_close_20261119.md)。
