# `oxf_full_b0` R1 Coder 运行与修订分析报告

> **Schema**：`oxf-full-b0-r1-analysis-v2`  
> **Run ID**：`20261118T_oxf_full_b0_r1`  
> **执行位置**：仅输出本报告正文至 stdout 归档，未调用任何额外工具；全部数据均取自修订版机器分析记录。

---

2026-11-18 UTC：归档状态`closed_limited`。[独立审查](oxf_full_b0_r1_review.md)接受未完成停机及撤回，B类文书勘误已合并于本版；[Architect最终checkpoint](../arch/oxf_full_b0_r1_checkpoint.md)为ok。派生/终点failed，不放行B1。

## 1. 运行条件、时间线与调度归档

| 项 | 实际记录 |
| :--- | :--- |
| **宿主启动命令** | `bash cross_dataset/oxford_spires/oxf_full_b0/run_r1_host.sh` |
| **修订分析命令** | `gs_env/python -B cross_dataset/oxford_spires/oxf_full_b0/analyze_b0_r1.py` |
| **Pre-reg 预算与护栏** | 配额 `16.3 / 1.8171 GiB`（机器记录 `replay_max_bytes = 1951096268`）、源时目标 `--duration-sec 361 s`、控制器墙钟上限 `--wall-timeout-sec 600 s`、整包CPU/ROS及两臂分析墙钟≤45min；隔离 `master`；磁盘保护 `reserves = 512 + 64 MiB`，`minfree = 4 GiB` |
| **源窗口配置与实测** | 目标源窗口361源秒；本次实测仅推进至约 `260` 源秒附近（`bridge_source_elapsed_sec = 259.09699511528015` s，`replay_source_span_sec = 259.146994634` s） |
| **运行形态** | 单次 ROS CPU 执行；**无训练、无重派** |
| **预算起算与宿主时窗** | 预算自约 `05:48 UTC` 起算；宿主执行时段 `05:59:38 → 06:04:38`（实测300s，`exit 1`） |
| **宿主停机原因** | **`MemAvailable < 1 GiB` 触发主动停机**（`ledger_fatal`: `"MemAvailable < 1 GiB"`, `"consumer did not finish"`, `"consumer phase=incomplete"`），**非已证 OOM** |
| **派发任务记录** | Coder 脚本任务 `64958`（`exit 3`，已交付）；报告任务 `18889`（限时exit3无稿）；返修任务 `42821`（限时exit3，修订分析已交）；部分分析49325 exit0；Hydrogen成稿23892 exit0；独审新会话30773 exit0，审查另计 |

---

### 墙钟账目与已知精度

整包从约05:48 UTC起算，至06:22已形成修订统计，约34分钟；报告于06:24:48 UTC前落盘。唯一宿主派生05:59:38→06:04:38为300s。64958/18889/42821均限时exit3，49325分析exit0、23892成稿exit0；其工作均属于同一不重置预算窗口。未记录各CPU分析子步骤和代理会话的精确起止，不能拆分杜撰各自耗时。独立审查30773另计，不作为派生/分析时间。

## 2. Gate 判定总览与核心结论

| Gate | 判定 | 核心事实依据 |
| :--- | :--- | :--- |
| `b0_derivation` | **`FAILED`** | `bridge_health_pass = false`，`ledger_status = "incomplete"`，`bridge_phase = "incomplete"`，`covers_last_out = false` |
| `b0_legacy_vs_gate_trace` | **`FAILED`** | 双臂均未覆盖目标末帧（`last_accepted_ge_last_out = false`），且仅为基于部分落盘 replay 的离线 trace 模拟 |
| `b0_isolation_audit` | **`PARTIAL_METADATA_ONLY`** | 部分落盘 replay（`4658` keyframes / `2717` clouds）元数据零 test 泄漏、计数与字节对账完全闭合 |
| `b0_training_cache_and_full_isolation` | **`not_measured`** | B0 未运行训练或 `CameraProvider` 缓存；物理图像来源未经认证；端到端隔离状态为 `not_measured` |
| `b0_exploratory_appendix` | **`not_measured`** | 缺少 R1 FAST-LIVO 运行与 `global8` 在线尺度/坐标系之间经验证的公共帧，未执行新配准 |

> **重要撤回声明**：**旧跨运行 `54/105` 结论因未证实坐标系同域，已正式撤回**。本次修订分析严格将“仅基于时间戳的可达性”与“跨运行几何支撑”分离，不对未建公共坐标系的数据作跨运行几何推论。

---

## 3. Replay 推导与端点覆盖（`derivation_and_endpoints`）

- **健康状态与探测**：`probe_ok = true`，`bridge_health_pass = false`，`ledger_status = "incomplete"`，`cutoff_sec = null`。
- **字节消耗**：快照写入 `replay_bytes_written_snapshot = 881023574` B；落盘 `.npz` 总计 `replay_npz_bytes_disk = 881204571` B（低于上限 `replay_max_bytes = 1951096268` B）。
- **起止时间戳与端点覆盖**：
  - `target_first_kf`：`cam0:1710256665.328850535`（`1710256665328850535` ns）
  - `target_last_out`：`cam0:1710257019.724817184`（`1710257019724817184` ns）
  - `replay_first_kf`：`cam0:1710256665.128852735`（`1710256665128852735` ns）→ **`covers_first_kf = true`**
  - `replay_last_kf`：`cam0:1710256924.275847369`（`1710256924275847369` ns）→ **`covers_last_out = false`**
- **连续性检查（仅针对已落盘部分 span）**：`replay_non_monotone_hdr = 0`，`replay_max_gap_sec = 0.4999946`，`replay_gaps_gt_0.5s_count = 0`。

---

## 4. 相邻真实跳变（`> 2 m`）与双臂 Trace 末次准入（`two_arm_trace`）

在已落盘的 **4658** 帧 `unfiltered_post_warp_train_candidate_stream`（跨度 `259.146994634` s，阈值 `max_step_m = 2.0`、`max_rot_deg = 45.0`、`min_step_m = 0.1`、`min_rot_deg = 5.0`、`rate_interval_sec = 1.4285714286`）上：

1. **相邻真实源位姿跳变检查**：
   - **`true_adjacent_source_jumps_gt_2m_count = 0`**（`[]`）
   - **`true_adjacent_source_rots_gt_45deg_count = 0`**（`[]`）
   - 结论：在已录制的部分 replay 流中，不存在相邻帧真实平移 `> 2 m` 或旋转 `> 45°` 的源跳变。

2. **Legacy 臂（`trace_simulated_legacy_arm`）**：
   - 帧统计：`frames = 4658`，`accepted = 146`，`outlier = 782`，`low_motion = 196`，`rate_limit = 3534`。
   - 首次准入：`cam0:1710256665.128852735`。
   - **末次准入**：`last_accepted_uid = "cam0:1710256877.326355537"`（`1710256877326355537` ns / `1710256877.3263555` s），**`last_accepted_ge_last_out = false`**。
   - **自锁细节**：首次异常发生在 `idx = 3876`（`cam0:1710256878.576341937`，`source_ts = 1710256878.5763419`，`step_m = 1.2868738864762133`，`rot_deg = 45.11595650421097`），此后累计 `782` 次 outlier 并 **`self_locked_to_end = true`**。

3. **Gate 臂（`trace_simulated_oxf_gate_candidate_not_actual_gradient`）**：
   - 帧统计：`frames = 4658`，`accepted = 177`，`outlier = 0`，`low_motion = 257`，`rate_limit = 4224`，`nonfinite = 0`（`oxf_gate_stats`：`source_advanced = 4658`，`train_advanced = 177`，`keep = 4401`，`outlier = 0`，`low_motion = 257`，`nonfinite = 0`）。
   - 首次准入：`cam0:1710256665.128852735`。
   - **末次准入**：`last_accepted_uid = "cam0:1710256922.975862169"`（`1710256922975862169` ns / `1710256922.9758623` s），**`last_accepted_ge_last_out = false`**。
   - 注意：该集合为离线 trace 模拟的候选训练帧，**并非实际 GPU 梯度更新相机**。

---

## 5. 隔离审计、独立分母与未测项（`isolation_audit`）

### 5.1 独立分母（`independent_denominators`）

| 分母类别 | 数值与口径 |
| :--- | :--- |
| `official_split_manifest` | `in_count = 23`，`out_count = 105`，`total_test_count = 128`，`in_out_overlap = 0`，`tolerance_ns = 0` |
| `official_test_uids_within_partial_replay_span` | 区间 `[1710256665128852735, 1710256924275847369]` ns 内：`in_in_span = 23`，`out_in_span = 47`，`total_test_in_span = 70` |
| `bridge_raw_counters_at_snapshot` | `image_received = 4719`，`image_test_blocked = 62`，`image_unknown_uid_blocked = 0`；`cloud_received = 7444`，`cloud_accepted = 2717`，`cloud_heldout_uid_blocked = 7`，`cloud_unknown_uid_blocked = 4720` |
| `committed_replay_on_disk` | `keyframes_total = 4658`，`clouds_total = 2717` |
| `trace_simulated_arms` | `input_frames = 4658` → `legacy_accepted = 146`，`gate_accepted = 177`（两臂 `test_total = 0`、`unknown = 0`） |
| `training_cache_and_gpu` | `status = "not_measured"`（`no_training_or_camera_provider_cache_execution_in_b0`） |

### 5.2 部分 Replay 元数据隔离、快照对账与反例夹具

- **落盘训练 Replay 隔离（`training_replay_isolation`）**：
  - `keyframes`：`4658`（全部 `train`，`unique = 4658`，`duplicate = 0`，`test_total/in/out/other = 0`，`unknown = 0`，`header_ns_mismatches = 0`，`image_md5_mismatches = 0`）。
  - `clouds`：`2717`（全部 `train`，`unique = 2717`，`duplicate = 0`，`test_total/in/out/other = 0`，`unknown = 0`；`unique_color_uids = 2717` 全部匹配至 replay/train keyframe，`missing_from_replay_kf = 0`，`max_abs_color_uid_ns_minus_ref_ns = 119`）。
  - Manifest 校验：`manifest_lines_nonempty = 7375`，`manifest_parse_errors = 0`，`missing_npz_files = 0`，`manifest_uid_mismatches = 0`，`manifest_split_mismatches = 0`，`bad_split_metadata = 0`，`violating_records = []`，`zero_test_in_replay_metadata = true`。
  - 磁盘体积：`manifest_bytes = 1515673`，`npz_bytes = 881204571`（其中 `keyframe_npz_bytes = 725907889`，`pointcloud_npz_bytes = 155296682`）。
- **Snapshot 与磁盘对账（`manifest_vs_bridge_reconciliation`）**：
  - `disk_keyframes = 4658` vs `bridge_status_replay_keyframes = 4657`（差 `+1`）；`disk_clouds = 2717` vs `bridge_status_replay_clouds = 2717`（差 `0`）。
  - `disk_npz_bytes = 881204571` vs `bridge_status_replay_bytes_written = 881023574`（差 `+180997` B，精确等于末帧 `keyframes/004657.npz` 字节数）；`disk_manifest_bytes = 1515673` vs `bridge_status_manifest_bytes = 1515483`（差 `+190` B，精确等于末行 manifest 字节数）。
  - 计数和字节对账闭合（机器字段`reconciled_as_post_snapshot_pre_shutdown_keyframe = true`）；未先关闭回调闸门的快照-停机竞争窗口与证据相容，可解释最后一帧train keyframe（`cam0:1710256924.275847369`）落盘差异，但不是精确事件先后或callback归因证明；倒数第二帧 `cam0:1710256924.225847969`（`1710256924.225848`）与 `bridge_last_image_source_ts` 一致。
- **Bridge 原始拦截至快照统计（`raw_bridge_retention_and_rejects`）**：`image_received = 4719`（拦截 test `62`、unknown `0`、快照期 train `4657`）；`cloud_received = 7444`（接受 `2717`、拦截 heldout `7`、拦截 unknown `4720`、`cloud_meta_conflict = 0`、`cloud_pending_expired = 0`、`replay_unknown_or_test_rejected = 62`）。
- **反例夹具（`counterexample_fixture`）**：`fixture_passed = true`（注入 `in_uid`、`out_uid`、`unknown_uid` 与未匹配 `cloud_color_uid` 后，预期与实测完全一致：keyframes `4` 中 `train=1, test_total=2 (in=1, out=1), unknown=1`；clouds `5` 中 `train=2, test_total=2 (in=1, out=1), unknown=1`，`matched=4, missing=1`，`violating_records_count = 6`，`zero_test_in_replay_metadata = false`）。

### 5.3 明确未测项与未认证边界

1. `camera_provider_training_cache`：`not_measured_no_training_in_b0`（B0 无训练及 `CameraProvider` 缓存执行）。
2. `training_cache_isolation_attested`：`false`。
3. `physical_image_source_provenance_attested`：`false`。
4. `end_to_end_isolation_status`：`"not_measured"`（仅完成 `partial_replay_metadata_isolation_pass = true`）。
5. **探索性附录 `out105`（`exploratory_appendix_out105`）**：
   - `status = "not_measured"`（`reason = "no_validated_common_frame_between_r1_fastlivo_run_and_global8_online_gauge"`，`new_registration_attempted = false`）。
   - 仅保留“与坐标系无关”的整纳秒时间戳可达性计数：`out105_total = 105` 中 `old87_actual_grad = 0`、`r1_legacy_trace = 0`、`r1_gate_trace = 45`、`r1_replay = 47`；`in23_total = 23` 中分别为 `13 / 23 / 23 / 23`。
   - `r1_legacy_trace_candidate`（`n=146`）、`r1_gate_trace_candidate`（`n=177`）、`r1_gate_incremental_after_old87_only`（`n=90`）、`delta_r1_gate_vs_old87_actual`、`delta_r1_gate_vs_r1_legacy_same_trace` 以及 `in23` 的 `r1_gate_trace_candidate` 几何支撑全部为 **`not_measured`**。
   - 历史 `global8` 自身规范场自检（`historical_global8_own_gauge_self_check_only`，`n_cameras = 87`，`last_ts = 1710256791.027396`，Sim3 自检 `ortho_err = 1.3322676295501878e-15`、`det = 1.000000000000001`、`scale = 10.497582970845746`）仅作历史参照：`out105` `joint_10m_30deg_count = 0 (0.0)`、`min_dist_m` 中位 `16.21789703653296` m、`nearest_cam_angle_deg` 中位 `83.43852777770766`°；`in23` `joint_10m_30deg_count = 17 (0.7391304347826086)`、`min_dist_m` 中位 `0.7172042114168763` m、`nearest_cam_angle_deg` 中位 `6.718021748771488`°。上述均不可外推为 R1 的几何或质量收益结论。

---

## 6. 输入与 Artifact 路径清单

- **运行目录（`run_dir`）**：[20261118T_oxf_full_b0_r1](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1)
- **分析输出目录（`out_dir`）**：[b0_analysis](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis)
- **分析产物文件（`outputs`）**：
  - `summary_json`：[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)
  - `trace_csv`：[trace_b0_r1.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/trace_b0_r1.csv)
  - `adjacent_jumps_csv`：[adjacent_source_jumps_gt2m.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/adjacent_source_jumps_gt2m.csv)
  - `out105_comparison_csv`：[out105_support_comparison.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/out105_support_comparison.csv)
- **输入清单（`inputs`）**：
  - `split_manifest`：[official_cam0_split.json](../../output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json)
  - `official_manifest`：[manifest_official_cam0_128.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/eval_prep/manifest_official_cam0_128.json)
  - `references`：[references.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/eval_prep/references.json)
  - `global8_admitted`：[admitted_train.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/eval_prep/admitted_train.json)

---

## 7. 边界声明（禁止预言与替代独立审查）

本报告仅作为 Coder 侧 R1 实测记录与修订分析的事实归档：
1. 不对尚未跑到的 `259.15` 源秒之后区段（含能否抵达 `target_last_out`、剩余源窗口或整包45min墙钟内的最终内存峰值或是否发生真实 OOM）作任何预言或外推；
2. 不以离线 `trace_simulated_oxf_gate_candidate` 替代实际在线训练梯度准入，亦不预言后续训练、几何支撑、端到端隔离或渲染质量结论；
3. 本报告不能替代独立审查（Reviewer / Audit）裁决，所有 `FAILED`、`PARTIAL_METADATA_ONLY` 与 `not_measured` 门禁须由独立审查按既定协议复核确认。
