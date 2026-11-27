# Session handoff — OXF-RAM-FIX closed

2026-11-19 UTC。[dossier](../../experiments/closed/OXF-RAM-FIX/meta.md) · [解决报告](../../../docs/graduation/oxf_ram_fix_report.md) · [独审](../../../docs/graduation/oxf_ram_fix_review.md) · [Architect](../../../docs/arch/oxf_ram_fix_checkpoint.md)。

## In flight / roles

无运行任务。Planner/Coder/Architect 为 Antigravity `Gemini 4 Hydrogen (High)` 当前会话（`afee8435-edc5-46d5-beef-4b2676d7bc6a`）；独立只读 Reviewer 为子代理 `824b1afb-8d30-4a9d-8efe-e76a38c48a57`（`ACCEPT`，零勘误）；Architect checkpoint `ok`。

## Accepted results and next action

1. **FAST-LIVO2 前端内存问题已彻底解决并保持向后兼容**：
   - 根因：`Feature::img_` 在无淘汰 `VIOManager::feat_map` 中锚定 `1440×1080` `cv::Mat`（`1.483 MiB/帧`），叠加 `vio.cpp:927` `!add_flag` 时 `patch_temp` 泄漏、`vio.cpp:369` `!normal_en` 时 `warp_map` 泄漏，以及 `vio.cpp:1854` 形参遮蔽导致 `"Sparse Map Size"` 打印的是 LIO `voxel_map_.size()`。
   - 修复：新增默认关闭的 `vio/feat_map_max_frame_age`（默认 `0` = 关闭，M3DGR 等旧配置 100% 不变；仅 `oxford_spires.yaml` 设为 `400` 帧 / `prune_interval=20`）+ `malloc_trim(0)` 与 `is_converged_` 复位。
   - 实测（`20261119T_oxf_ram_fix`，`428.004 s` 墙钟 / `361.146 s` 源时，`exit 0`）：**`fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 降至 `1,279.691 MiB`（`-88.6%`）**、晚段（`150.25–361.95 s`）墙钟斜率 **`+33.0117 → -0.0218 MiB/s`**、整机最低 `MemAvailable` **`1,040.648 → 9,069.645 MiB`（`8.857 GiB`）**、树 `Swap = 0.000 MiB`；前 `0–287 s` 与未裁剪 `OXF-RAM-OBS` 公共 `5,150` 帧 SE3 对齐 RMSE 仅 `7.42 mm`（`0.414°`）。
2. **361 s 全窗口 B0 派生、双臂 trace 与元数据零泄漏已闭合并交接给 Planner**：
   - 全窗口 replay：`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`（`6,725` KF + `3,743` clouds，`1.186 GiB`，跨度 `cam0:1710256665.278851035 → cam0:1710257026.474742684` 共 `361.196 s`，`covers_first_kf=true`，`covers_last_out=true`）。
   - 同流双臂 trace：真实相邻源跳变 `>2 m` 为 `0`；Legacy 臂准入 `180` 帧并在 `idx=4902`（`step_m=2.028 m`）自锁（`1,823` outlier，`last_accepted_ge_last_out=false`）；`OXF-GATE` 候选臂准入 `249` 帧、`0` outlier、末准入 `cam0:1710257026.124746684 >= target_last_out`（时间戳覆盖 `105/105` `out` + `23/23` `in`）。
   - 全窗口 replay 元数据隔离：跨度含 `128/128` 留出 UID（`23` `in` + `105` `out`），落盘 `6,725` KF 与 `3,743` clouds 中 `test=0`、`unknown=0`、`missing_color_uid=0`（反例夹具 `fixture_passed=true`）。
3. **下一步（供 Planner 决策）**：
   - Planner 无需再排查前端内存或 B0 派生截断问题，可直接基于 `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/` 规划 B1 基线/候选训练对比，并在 B1 中完成 `b0_training_cache_and_full_isolation`（`CameraProvider` 训练期缓存隔离与物理图像源认证）及 `in23`/`out105` 评测。在 Planner/用户明确批准前，B1 GPU 训练继续保持待命。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](../../protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
