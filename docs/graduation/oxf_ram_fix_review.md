# OXF-RAM-FIX — 独立只读审查报告（FAST-LIVO2 前端内存有界修复与 361 s 全窗口 B0 验证）

- **审查轮次**：`OXF-RAM-FIX`（归属 `G6`，支撑 `G7`）
- **审查日期**：2026-11-19 UTC
- **审查角色**：Independent Read-Only Reviewer（独立会话 `824b1afb-8d30-4a9d-8efe-e76a38c48a57`，仅使用 `read_file` / `view_file`，零文件修改、零命令执行）
- **审查结论（Verdict）**：**`ACCEPT`**（建议在后续复盘中知悉 `analyze_b0_r1.py` 生成的 `b0_r1_summary.json` 中 `manifest_vs_bridge_reconciliation.explanation` 字段保留了 R1 静态说明字符串，但所有结构化数值字段与 `oxf_ram_fix_report.md` 正文均 100% 精确对齐，正文无任何数值或口径错误）

---

## 1. 审查总览与核心裁定

经对预注册契约（[`docs/graduation/oxf_ram_fix_prereg.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_ram_fix_prereg.md)）、Architect 落点与收口记录（[`docs/arch/oxf_ram_fix_landing.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/arch/oxf_ram_fix_landing.md)、[`docs/arch/oxf_ram_fix_checkpoint.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/arch/oxf_ram_fix_checkpoint.md)）、执行解决报告（[`docs/graduation/oxf_ram_fix_report.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_ram_fix_report.md)）、宿主启动与核验脚本（[`cross_dataset/oxford_spires/oxf_ram_fix/run_ram_fix_host.sh`](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_ram_fix/run_ram_fix_host.sh)、[`cross_dataset/oxford_spires/oxf_ram_fix/verify_ram_fix.py`](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_ram_fix/verify_ram_fix.py)）、`FAST-LIVO2` 外部前端 C++ 源码改动以及 `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/` 全部原始 JSON 产物的逐项交叉审计：

1. **C++ 根因诊断与最小手术修复完全准确、内存安全且向后兼容**：
   - 准确抓住了 `OXF-RAM-OBS` 中 `fastlivo_mapping` 峰值 `Pss` 飙升至 `11,210.132 MiB` 的真正主因（每个 `Feature::img_` 持有 `1440×1080` 灰度 `cv::Mat` 引用且 `VIOManager::feat_map` 无帧龄/空间淘汰，以及 `vio.cpp:1944`（原 `1854`）的 `"Sparse Map Size"` 实为形参遮蔽下的 LIO `voxel_map_.size()`），同时消除了 `updateVisualMapPoints()` 中 `!add_flag` 时 `new float[patch_size_total]` 的确定性泄漏与 `retrieveFromVisualSparseMap()` 中 `!normal_en` 时 `warp_map.clear()` 的 `Warp*` 泄漏。
   - 新增参数 `vio/feat_map_max_frame_age` 默认值为 `0`（关闭），仅在 `config/oxford_spires.yaml` 显式设为 `400`（配合 `feat_map_prune_interval: 20`），M3DGR 及所有现有配置保持 100% 比特级等价。
2. **严格遵守全部预注册运行红线与代码健康门禁**：
   - 仅执行单次宿主受控运行（`20261119T_oxf_ram_fix`），`CUDA_VISIBLE_DEVICES=""`（`cuda_disabled = true`），磁盘与内存保护门完备，1 Hz 采样日志仅 `1.913 MiB`（`2,005,447 B <= 10 MiB`），主仓库核心 SLAM 文件与 `gs_a6` 代码 `0` 修改，历史运行目录完整保留。
3. **解决报告与原始 JSON 数据 100% 数值对齐**：
   - `fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 降至 **`1,279.691 MiB`（`-88.6%`）**，晚段（`150.25–361.95 s`）墙钟斜率从 `+33.0117 MiB/s` 降至 **`-0.0218 MiB/s`**，整机最低 `MemAvailable` 从 `1,040.648 MiB`（触发停机）提升至 **`9,069.645 MiB`**，进程树 `Swap = 0.000 MiB`。
   - 完整跑通 `361.196 s` 全窗口 B0 派生（`6,725` keyframes + `3,743` clouds），同流双臂 trace 与全窗口 `128/128` 留出帧 replay 元数据零泄漏全部闭合，且诚实保持 `b0_training_cache_and_full_isolation = not_measured` 与 `b0_exploratory_appendix = not_measured`。

---

## 2. 逐项审计核对表（Itemized Audit Table）

| 审计维度 | 预注册契约 / 报告声称 | 源码 / 原始 JSON 实测值 | 核对结果 |
|---|---|---|---|
| **单次受控运行 & 退出状态** | 单次运行 `20261119T_oxf_ram_fix`，`exit 0`，`complete` | `global8_ledger.json`: `status="complete"`, `fatal=[]`；`bridge_status.json`: `phase="complete"`；`ram_obs_meta.json`: `controller_exit_code=0`, `controller_wall_sec=428.004` | **PASS** |
| **GPU 禁用与环境隔离** | `CUDA_VISIBLE_DEVICES=""`，纯 CPU/ROS | `host_preflight_snapshot.json`: `cuda_visible_devices=""`, `checks.cuda_disabled=true` | **PASS** |
| **磁盘预算与旧轮保留** | 单轮 `<= 1.8171 GiB`，总盘上限 `<= 19.0 GiB`（设 `18.1 GiB`），不删旧轮 | `used_at_start=16,699,666,350 B` (`15.553 GiB`)，`total_cap_gib=18.1` (`19,434,727,014 B < 19.0 GiB`)，`max_bytes=1,951,096,268 B` (`1.8171 GiB`)，落盘 `.npz` `1,273,787,643 B` (`1.186 GiB`)；`global8`、R1、`oxf_ram_obs` 均完好 | **PASS** |
| **内存硬停机门 & 遥测体积** | `MemAvailable < 1 GiB` 不变；1 Hz 遥测 `<= 10 MiB` | `run_ram_fix_host.sh` 未改 controller 硬门；`ram_obs_samples.jsonl` 为 `2,005,447 B` (`1.913 MiB <= 10 MiB`)，`ram_analysis` JSON+CSV 约 `0.064 MiB`，`fix_verification`+`b0_analysis` 合计 `< 0.6 MiB` | **PASS** |
| **主仓库代码零触碰** | `train_slam.py` / `scene/__init__.py` / `ros_bridge.py` / `replay_bridge.py` / `gs_a6` 零修改 | `oxf_ram_fix_checkpoint.md`: 行数 (`7339/1319/967/2201`)、最长函数 (`3109/404`)、CLI flags (`241`) 完全不变 | **PASS** |
| **`fast_livo` 峰值 `Pss` & `Anon`** | `Pss = 1,279.691 MiB` (vs `11,210.132 MiB`), `Anon = 1,247.648 MiB` (vs `11,199.883 MiB`) | `ram_obs_analysis.json`: `role_peaks_and_trigger_mib.fast_livo.peak_pss_mib = 1279.691`, `peak_anon_mib = 1247.648`, `peak_rss_mib_nonadditive = 1315.176` | **PASS** |
| **实验树峰值 & `Swap`** | 树峰值 `Pss = 1,901.915 MiB` (`idx=297`), `Anon = 1,672.543 MiB`, `Swap = 0.000 MiB` | `ram_obs_analysis.json`: `extrema.max_tree_pss` (`idx=297`): `tree_Pss_mib = 1901.915`, `tree_Pss_Anon_mib = 1672.543`, `tree_Swap_mib = 0.0` | **PASS** |
| **整机最低 `MemAvailable`** | `9,069.645 MiB` (`8.857 GiB`, `idx=223`)，树 `Pss = 1,886.298 MiB` | `ram_obs_analysis.json`: `extrema.trigger_min_mem_available` (`idx=223`): `MemAvailable_mib = 9069.645`, `tree_Pss_mib = 1886.298`, `fast_livo_Pss_mib = 1270.879` | **PASS** |
| **早/晚段 `fast_livo Pss` 斜率** | 早段墙钟 `+2.9197 MiB/s` (源时 `+3.4820`)；晚段墙钟 `-0.0218 MiB/s` (源时 `-0.0243`) | `ram_obs_analysis.json`: `early_0_150s` (`180` samples) 墙钟 `2.9197` / 源时 `3.482`；`late_150s_plus` (`239` samples, `150.25–361.95 s`) 墙钟 `-0.0218` / 源时 `-0.0243` | **PASS** |
| **帧龄裁剪统计 (`launch.log`)** | `322` 次裁剪 (`cutoff_id: 20 → 6440`)，释放 `751,445` features、`746,506` points、`99,959` 空桶，驻留桶 `7,400–12,163` | `fix_verification_summary.json`: `prune_cycles=322`, `first_cutoff_id=20`, `last_cutoff_id=6440`, `total_pruned_features=751445`, `total_pruned_points=746506`, `total_pruned_voxels=99959`, `remaining_voxels_min=7400`, `max=12163` | **PASS** |
| **前 `0–287 s` 轨迹一致性** | `5,150` 个公共 UID：SE3 对齐 `RMSE = 0.00742 m` (`7.42 mm`), `median = 5.70 mm`, `p95 = 12.03 mm`, `max = 49.76 mm`, `rot = 0.414°` | `fix_verification_summary.json`: `common_uid_count=5150`, `se3_aligned_diff`: `rmse_m=0.00741736`, `median_m=0.00570247`, `p95_m=0.01202578`, `max_m=0.04976256`, `rot_deg=0.414106`, `trans_norm_m=0.043491`；原始世界系 `rmse_m=0.271153` | **PASS** |
| **全窗口 B0 端点与连续性** | `6,725` keyframes + `3,743` clouds，跨度 `361.196 s`，`covers_first_kf=true`，`covers_last_out=true`，`0` 非单调，`max_gap=0.200 s` | `b0_r1_summary.json`: `replay_first_kf_uid="cam0:1710256665.278851035"` (`<= 1710256665.328850535`), `replay_last_kf_uid="cam0:1710257026.474742684"` (`>= 1710257019.724817184`), `replay_source_span_sec=361.195892`, `replay_non_monotone_hdr=0`, `replay_max_gap_sec=0.1999984`, `replay_gaps_gt_0.5s_count=0` | **PASS** |
| **快照与磁盘差值对账** | 快照 `6,724` kf vs 磁盘 `6,725` kf (`+1` 帧, `+147,625 B` npz, `+190 B` manifest) | `b0_r1_summary.json`: `delta_keyframes_disk_minus_snapshot=1`, `delta_clouds=0`, `delta_npz_bytes=147625` (`last_keyframe_npz_bytes=147625`), `delta_manifest_bytes=190` (`last_manifest_line_bytes=190`), `reconciled_as_post_snapshot_pre_shutdown_keyframe=true` | **PASS** |
| **同流 Legacy vs GATE 两臂** | 相邻源跳变 `>2 m` / `>45°` 均为 `0`；Legacy `180` 准入，`idx=4902` 自锁 (`1,823` outlier)；GATE `249` 准入，`0` outlier，末准入 `cam0:1710257026.124746684 >= last_out`，时间戳覆盖 `105/105` `out` + `23/23` `in` | `b0_r1_summary.json`: `true_adjacent_source_jumps_gt_2m_count=0`, `rots_gt_45deg_count=0`; Legacy `accepted=180`, `outlier=1823`, `first_outlier.idx=4902` (`cam0:1710256927.275812969`, `step_m=2.0280`), `last_accepted_ge_last_out=false`; GATE `accepted=249`, `outlier=0`, `last_accepted_uid="cam0:1710257026.124746684"`, `last_accepted_ge_last_out=true`; `out105_within_r1_gate_trace=105`, `in23=23` | **PASS** |
| **全窗口 Replay 元数据隔离** | 跨度含 `128/128` 留出 UID (`23` in + `105` out)；落盘 `6,725` kf + `3,743` clouds 中 `test=0`, `unknown=0`, `missing_color_uid=0`；`fixture_passed=true`；训练缓存与跨运行几何保持 `not_measured` | `b0_r1_summary.json`: `in_in_span=23`, `out_in_span=105`; `keyframes_test_total=0`, `keyframes_unknown=0`, `clouds_test_total=0`, `clouds_unknown=0`, `clouds_color_uid_missing_from_replay_kf=0`, `zero_test_in_replay_metadata=true`, `fixture_passed=true`; `b0_training_cache_and_full_isolation="not_measured"`, `b0_exploratory_appendix="not_measured"` | **PASS** |

---

## 3. C++ 源码级安全与向后兼容性审查

对 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/` 下 6 个修改文件的逐行审查结论如下：

1. **主因定位与形参遮蔽核实（`src/vio.cpp`、`include/feature.h`）**：
   - `include/feature.h:30` 定义 `cv::Mat img_;`，`src/vio.cpp:969`（`generateVisualMapPoints`）与 `src/vio.cpp:1048`（`updateVisualMapPoints`）均执行 `ftr_new->img_ = img;`，导致每个 `Feature` 持有一份 `1440×1080` 灰度 `cv::Mat`（`1,555,200 B ≈ 1.483 MiB`）的引用计数。只要同一帧上有任意一个 `Feature` 残留在 `VIOManager::feat_map` 中，整帧图像缓冲区即无法释放。
   - `src/vio.cpp:1874` 的 `VIOManager::processFrame(..., const unordered_map<VOXEL_LOCATION, VoxelOctoTree *> &feat_map, ...)` 形参 `feat_map` 遮蔽了成员变量 `this->feat_map`（`unordered_map<VOXEL_LOCATION, VOXEL_POINTS *>`），故 `src/vio.cpp:1944` 打印的 `"Sparse Map Size"` 确实是 LIO 平面体素图 `voxel_map_.size()` 而非 VIO 视觉体素图。根因分析 100% 准确。
2. **两处原生内存泄漏修复（`src/vio.cpp:453-457, 1040-1043`）**：
   - 在 `VIOManager::updateVisualMapPoints()`（`src/vio.cpp:1040-1043`）中，`float *patch_temp = new float[patch_size_total];` 与 `getImagePatch(...)` 已移入 `if (add_flag)` 分支内部，彻底消除了 `!add_flag` 时的无条件堆泄漏（`Feature::~Feature()` 在 `include/feature.h:52` 负责 `delete[] patch_;`）。
   - 在 `VIOManager::retrieveFromVisualSparseMap()`（`src/vio.cpp:453-457`）中，`if (!normal_en)` 分支在 `warp_map.clear()` 前新增了 `for (auto &pair : warp_map) delete pair.second;`，与析构函数 `VIOManager::~VIOManager()` 的清理方式一致。
3. **收敛标志重置与悬垂指针防护（`src/visual_point.cpp:39-46`、`src/vio.cpp:255-334, 1922`）**：
   - `VisualPoint::deleteFeatureRef(Feature *ftr)`（`src/visual_point.cpp:41-46`）与 `VIOManager::pruneVisualMapByFrameAge()`（`src/vio.cpp:288-293`）在被删 `Feature*` 恰好为 `vp->ref_patch` 时，同步执行 `vp->ref_patch = nullptr; vp->has_ref_patch_ = false; vp->is_converged_ = false;`，防止点在失去参考块后因残留 `is_converged_ == true` 而在后续 `updateVisualMapPoints()` 中跳过参考块重建或触发空指针解引用。
   - **调用时机与生命周期安全性**：`pruneVisualMapByFrameAge()` 仅在 `VIOManager::processFrame()` 的第 `1922` 行（即 `updateVisualMapPoints`、`updateReferencePatch`、`dumpDataForColmap` 全部执行完毕后）调用，且在裁剪前显式清空了当帧工作缓存 `visual_submap->voxel_points.clear()` 与 `std::fill(retrieve_voxel_points.begin(), retrieve_voxel_points.end(), nullptr)`（`src/vio.cpp:262-263`）。经核查 `src/LIVMapper.cpp:329-364`（`handleVIO()`）及 `publish_frame_world()` / `publish_img_rgb()`，`processFrame()` 返回后外部仅访问 `vio_manager->img_rgb` 与 `vio_manager->new_frame_`，绝不解引用 `visual_submap`、`retrieve_voxel_points` 或被裁剪的 `VisualPoint*` / `Feature*`；下一视觉帧进入 `processFrame()` 时又会顺序执行 `resetGrid()` 与 `visual_submap->reset()`。因此不存在任何跨阶段悬垂指针风险。
   - **堆页归还**：在 `#ifdef __GLIBC__` 保护下，仅当 `pruned_features > 0`（每 `20` 帧最多触发一次）时调用 `malloc_trim(0)`，有效抑制了 `1.483 MiB` 块交错分配造成的 `glibc` 堆碎片。
4. **默认关闭与配置隔离（`include/vio.h`、`include/LIVMapper.h`、`src/LIVMapper.cpp`、`config/oxford_spires.yaml`）**：
   - `feat_map_max_frame_age` 在类成员初始化与 `nh.param<int>("vio/feat_map_max_frame_age", feat_map_max_frame_age, 0)` 中均默认为 `0`；`pruneVisualMapByFrameAge()` 首行即 `if (feat_map_max_frame_age <= 0 || !new_frame_) return;`。
   - 仅 `config/oxford_spires.yaml:27-28` 显式配置 `feat_map_max_frame_age: 400`、`feat_map_prune_interval: 20`，其余数据集配置（含 M3DGR）完全不受影响。

---

## 4. 报告勘误核查（Errata Check）

- **[`docs/graduation/oxf_ram_fix_report.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_ram_fix_report.md) 正文与表格**：经逐数字比对，报告中的所有内存峰值、最低 `MemAvailable`、早/晚段墙钟与源时斜率、各具名进程在 `idx=223` 及全程的 `Pss` / `Anonymous` / `Swap` / `Rss`、裁剪统计、轨迹对齐残差、B0 端点时间戳、快照与磁盘字节差值、Legacy vs GATE 两臂计数以及隔离审计计数，与原始 JSON 产物 **100% 精确一致，零数值或表述错误**。
- **底层 JSON 静态文案备忘（非报告错误，不阻塞 `ACCEPT`）**：由于 `b0_analysis/b0_r1_summary.json` 复用了 `oxf_full_b0/analyze_b0_r1.py`，其 `isolation_audit.manifest_vs_bridge_reconciliation.explanation` 字符串常数字面量仍写着 R1 的示例帧号 `(cam0:1710256924.275847369)` 与 `keyframes/004657.npz`；但该对象内的全部结构化字段（`disk_keyframes=6725`、`penultimate_disk_kf_uid="cam0:1710257026.424743284"`、`final_disk_kf_uid="cam0:1710257026.474742684"`、`delta_npz_bytes_disk_minus_snapshot=147625`、`delta_manifest_bytes_disk_minus_snapshot=190`）均为本轮动态实测值，且 [`docs/graduation/oxf_ram_fix_report.md`](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_ram_fix_report.md) §3.2 已正确按本轮实测末帧 `keyframes/006724.npz`（`cam0:1710257026.474742684`）进行了准确报告。

---

## 5. 给 Planner 的 B0 交接评估与 B1 门禁确认

1. **前端内存与 361 s 全窗口 B0 派生已彻底闭环**：
   - `FAST-LIVO2` 前端在 `1440×1080` 全分辨率下已实现稳态有界内存（`fast_livo` 峰值 `Pss = 1.250 GiB`，晚段斜率 `-0.0218 MiB/s`，整机最低 `MemAvailable = 8.857 GiB`），彻底解除了 14 GiB 宿主机上的 OOM / 停机阻塞。
   - `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/` 已提供完整、连续、单调、覆盖 `first_kf` 至 `target_last_out`（`361.196 s`，`6,725` keyframes + `3,743` clouds，`1.186 GiB`）且经全窗口 `128/128` 留出帧元数据零泄漏认证的因果训练 replay。
   - 同流双臂 trace 已在完整 `361 s` 窗口上实证：真实源轨迹相邻步长 `> 2 m` 为 `0`，Legacy 臂在 `idx=4902`（`262 s` 附近）因累积步长 `2.028 m > 2.0 m` 自锁，而 `OXF-GATE` 候选臂全程 `0` outlier、准入 `249` 帧直达 `361 s` 末尾（时间戳覆盖 `105/105` `out` 与 `23/23` `in`）。
2. **B1 GPU 训练状态确认**：
   - 本轮严格保持纯 CPU/ROS 边界，`b0_training_cache_and_full_isolation`（`CameraProvider` 训练期缓存隔离与物理图像源认证）及 `b0_exploratory_appendix`（跨运行公共坐标系几何支持度与实际 GPU 训练渲染评估）均诚实保持 `not_measured`。
   - **B1 GPU 训练与基线对比仍处于待 Planner 规划与用户审批状态（pending Planner/user approval），在获得明确批准前不得启动任何 GPU 训练。**
