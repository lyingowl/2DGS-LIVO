# OXF-RAM-FIX — FAST-LIVO2 前端内存有界修复与 361 s 全窗口验证解决报告（提交 Planner）

2026-11-19 UTC · 预注册：[oxf_ram_fix_prereg.md](oxf_ram_fix_prereg.md) · Architect landing：[oxf_ram_fix_landing.md](../arch/oxf_ram_fix_landing.md) · Architect checkpoint：[oxf_ram_fix_checkpoint.md](../arch/oxf_ram_fix_checkpoint.md) · 独立审查：[oxf_ram_obs_review.md](oxf_ram_obs_review.md) → [oxf_ram_fix_review.md](oxf_ram_fix_review.md)。

## 1. 给 Planner 的一页结论（前端内存与 361 s 全窗口派生问题已解决）

1. **源码根因已查清并完成显式 opt-in 修复（默认 OFF，不影响 M3DGR 及任何旧配置）**：
   - **主因（`FAST-LIVO2/src/vio.cpp:881, 960`）**：每个视觉 `Feature` 均通过 `cv::Mat img_` 持有整帧 `1440×1080` 灰度图（`1.483 MiB`）的引用计数，而 `VIOManager::feat_map` 原本无任何帧龄或空间淘汰；在 Keble College（轨迹包络仅 `66.4 m × 63.0 m`）上，94.3% 的视觉帧持续追加新 `VisualPoint`，导致全尺寸灰度图无限驻留并伴随 `glibc` 堆碎片（`OXF-RAM-OBS` 在 `287.15 s` 源时达 `11,210.132 MiB` `Pss`）。此外 `vio.cpp:1854` 打印的 `"Sparse Map Size"` 实为被形参遮蔽的 LIO `voxel_map_.size()`，因此 LIO 桶增速放缓 `4.5×` 并未减缓 VIO 图像累积。
   - **附带泄漏修复**：修复了 `vio.cpp:927` 在 `add_flag == false` 时无条件泄漏 `new float[patch_size_total]`，以及 `vio.cpp:369` 在 `!normal_en` 时 `warp_map.clear()` 泄漏 `Warp*`。
   - **有界帧龄淘汰实现**：在 `VIOManager` 新增 `vio/feat_map_max_frame_age`（默认 `0` = 关闭）与 `vio/feat_map_prune_interval`（默认 `20` 帧），仅在 `config/oxford_spires.yaml` 显式设为 `400` 帧（约 `20 s` 局部视觉窗）与 `20` 帧间隔；每 `20` 帧在 `processFrame()` 末尾安全淘汰 `id_ < cur_id - 400` 的过期 `Feature`（同步重置 `VisualPoint::ref_patch` / `has_ref_patch_` / `is_converged_`）、清理空 `VisualPoint` 与空 `VOXEL_POINTS` 桶，并调用 `malloc_trim(0)` 归还空闲堆页。保持 `1440×1080` 分辨率、`scale: 1.0`、LIO `voxel_map_` 及 ROS 话题契约完全不变。
2. **361 s 全窗口单次受控验证一次跑通（`controller_exit_code = 0`，`ledger_status = "complete"`）**：
   - **`fast_livo` 峰值 `Pss` 从 `11,210.132 MiB`（`10.947 GiB`）降至 `1,279.691 MiB`（`1.250 GiB`，下降 `88.6%` / `-9.70 GiB`）**，峰值 `Anonymous` 从 `11,199.883 MiB` 降至 **`1,247.648 MiB`**，实验进程树全程 `Swap = 0.000 MiB`；
   - **晚段（`150.25–361.95 s` 源时）`fast_livo Pss` 墙钟斜率从 `+33.0117 MiB/s` 降至 `-0.0218 MiB/s`（完全进入稳态平台）**；
   - **整机最低 `MemAvailable` 从 `1,040.648 MiB`（`287 s` 停机）提升至 `9,069.645 MiB`（`8.857 GiB` 安全余量，距 `1 GiB` 停机线留有 `> 8.0 GiB` 裕度）**；
   - **轨迹一致性（`0–287 s` 重叠区 `5,150` 个匹配 UID）**：与未裁剪的 `OXF-RAM-OBS` 相比，SE3 刚体对齐轨迹 RMSE 仅 **`0.0074 m`（`7.4 mm`，中位数 `5.7 mm`，p95 `12.0 mm`，旋转差 `0.414°`）**。
3. **B0 核心数据与准入门已在同一完整 361 s 派生上闭合（Planner 后续只需考虑基线/B1 决策）**：
   - **`b0_derivation = PASS`**：完整落盘 `6,725` 个训练关键帧 + `3,743` 份点云（`.npz` 共 `1,273,787,643 B` = `1.186 GiB < 1.8171 GiB` 上限），源跨度 `361.196 s`，覆盖 `first_kf`（`cam0:1710256665.278851035 <= 1710256665.328850535`）至 `target_last_out`（`cam0:1710257026.474742684 >= 1710257019.724817184`），`0` 非单调、`0` 个 `> 0.5 s` 间隔（最大间隔 `0.200 s`）。
   - **`b0_legacy_vs_gate_trace = PASS`**：完整 `6,725` 帧候选流上相邻真实源跳变 `> 2 m` 为 `0`、`> 45°` 为 `0`；Legacy 臂准入 `180` 帧并在 `idx=4902`（`cam0:1710256927.275812969`，累积步长 `2.028 m > 2.0 m`）自锁至末尾（`1,823` 次 outlier，`last_accepted_ge_last_out = false`）；**GATE 臂准入 `249` 帧、`0` 次 outlier，末次准入 `cam0:1710257026.124746684`（晚于 `target_last_out` `+6.40 s`，`last_accepted_ge_last_out = true`）**，时间戳可达覆盖 **`105 / 105` `out` 测试帧与 `23 / 23` `in` 测试帧**。
   - **`b0_isolation_audit = PARTIAL_METADATA_ONLY`（全窗口 `128 / 128` 留出 UID 覆盖下元数据零泄漏通过）**：跨度内包含全部 `23` `in` + `105` `out` 官方留出帧；Bridge 实时拦截 `120` 次 test 图像与 `16` 次 held-out 点云；已落盘的 `6,725` 关键帧与 `3,743` 点云中 `test_total = 0`（`in = 0, out = 0`）、`unknown = 0`、`missing_from_replay_kf = 0`，反例夹具 `fixture_passed = true`。（因本轮为纯 CPU/ROS 派生，未运行 `CameraProvider` 训练缓存与 GPU，亦未作跨运行坐标配准，故 `b0_training_cache_and_full_isolation` 与 `b0_exploratory_appendix` 跨运行几何仍按规范保持 `not_measured`。）

---

## 2. 修复前后 1 Hz `/proc` 内存观测严格对照（`OXF-RAM-OBS` vs `OXF-RAM-FIX`）

| 指标 | 修复前 `OXF-RAM-OBS` (`20261118T_oxf_ram_obs`) | 修复后 `OXF-RAM-FIX` (`20261119T_oxf_ram_fix`) | 变化 / 结论 |
|---|---:|---:|---|
| **控制器退出码 / 状态** | `exit 1` (`incomplete`, `MemAvailable < 1 GiB`) | **`exit 0` (`complete`, `fatal = []`)** | 完整跑完 `361 s` 目标源窗口 |
| **墙钟耗时 / 源时覆盖** | `349.014 s` 墙钟 / `287.097 s` 源时 | **`428.004 s` 墙钟 / `361.146 s` 源时** (`361.196 s` replay span) | 越过 `target_last_out` `+6.75 s` |
| **1 Hz 采样帧数 / 丢帧 / 日志大小** | `354` 帧 (`3` pre + `349` run + `2` post), `0` 丢帧, `1.56 MiB` | **`433` 帧 (`3` pre + `428` run + `2` post), `0` 丢帧, `1.91 MiB`** (`2,005,447 B <= 10 MiB`) | 采样完整（`running` 含启动过渡 `2` 帧 `idx=3–4`、共同存活 `424` 帧 `idx=5–428`、停机清理 `2` 帧 `idx=429–430`） |
| **`fast_livo` 峰值 `Pss`** | `11,210.132 MiB` (`10.947 GiB`) | **`1,279.691 MiB` (`1.250 GiB`)** | **`-9,930.441 MiB` (`-88.6%`)** |
| **`fast_livo` 峰值 `Anonymous` (`Private_Dirty`)** | `11,199.883 MiB` | **`1,247.648 MiB`** | **`-9,952.235 MiB` (`-88.9%`)** |
| **实验进程树峰值总 `Pss` / `Pss_Anon`** | `11,558.697 MiB` / `11,452.582 MiB` | **`1,901.915 MiB` / `1,672.543 MiB`** | **`-9,656.782 MiB` (`-83.5%`)** |
| **实验进程树 `Swap` 峰值** | `177.184 MiB` | **`0.000 MiB`** | 全程零进程换出 |
| **整机最低 `MemAvailable`** | `1,040.648 MiB` (`idx=347`, 触发停机) | **`9,069.645 MiB` (`8.857 GiB`, `idx=223`)** | **最低点仍高于 `1 GiB` 门限 `+8.03 GiB`** |
| **早段 (`0–150 s` 源时) `fast_livo Pss` 墙钟斜率** | `+32.6115 MiB/s` (`+39.1208 MiB/s` 源时) | **`+2.9197 MiB/s`** (`+3.4820 MiB/s` 源时) | 随 `400` 帧滑窗建立后快速收敛 |
| **晚段 (`150 s+` 源时) `fast_livo Pss` 墙钟斜率** | `+33.0117 MiB/s` (`+37.3838 MiB/s` 源时) | **`-0.0218 MiB/s`** (`-0.0243 MiB/s` 源时) | **彻底消除晚段线性增长（稳态平台）** |
| **视觉地图帧龄裁剪统计 (`launch.log`)** | 未启用 (`0` 次) | **`322` 次裁剪 (`cutoff_id: 20 → 6440`)** | 累计释放 `751,445` 个 `Feature`、`746,506` 个 `VisualPoint`、`99,959` 个空桶；驻留视觉桶稳定在 `7,400–12,163` |

### 2.1 `OXF-RAM-FIX` 具名实验进程驻留内存明细（单位：MiB；`active_running = 424` 帧）

| 进程角色 | 最低 `MemAvailable` 刻 (`idx=223`) `Pss` | `idx=223` `Anonymous` | `idx=223` `Swap` | 全程峰值 `Pss` | 全程峰值 `Anonymous` | 全程峰值 `Swap` | 峰值 `Rss (VmRSS, 非可加)` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`fast_livo`** (`fastlivo_mapping`) | **`1,270.879`** | **`1,238.836`** | `0.000` | **`1,279.691`** | **`1,247.648`** | `0.000` | `1,315.176` |
| `consumer` (`oxford_bridge_consume`) | `407.323` | `244.879` | `0.000` | `423.155` | `260.715` | `0.000` | `429.559` |
| `rosbag` (`play`) | `70.068` | `63.039` | `0.000` | `73.380` | `66.168` | `0.000` | `96.191` |
| `republish_cam0` | `35.351` | `17.582` | `0.000` | `48.824` | `30.992` | `0.000` | `78.828` |
| `roslaunch` | `31.373` | `29.031` | `0.000` | `32.231` | `29.031` | `0.000` | `43.152` |
| `roscore` | `31.083` | `28.734` | `0.000` | `31.929` | `28.734` | `0.000` | `42.785` |
| `rosmaster` | `30.277` | `27.855` | `0.000` | `30.704` | `27.957` | `0.000` | `41.844` |
| `controller` | `7.121` | `5.945` | `0.000` | `7.121` | `5.945` | `0.000` | `11.980` |
| `rosout` | `2.822` | `1.020` | `0.000` | `3.273` | `1.031` | `0.000` | `11.043` |
| `other_child` (短时子进程) | `0.000` | `0.000` | `0.000` | `31.532` | `28.680` | `0.000` | `43.391` |
| **实验树合计（`Pss` / `Anon` 可加）** | **`1,886.298`** | **`1,656.922`** | **`0.000`** | **`1,901.915`** (`idx=297`) | **`1,672.543`** (`idx=297`) | **`0.000`** | *(禁止求和)* |

---

## 3. 完整 361 s Replay 的 B0 科学门、两臂准入与隔离核验

### 3.1 Gate 判定总览

| Gate | 判定 | 核心实测证据（`20261119T_oxf_ram_fix`） |
|---|---|---|
| `b0_derivation`（全窗因果 replay） | **`PASS`** | `ledger_status = "complete"`，`bridge_phase = "complete"`，`probe_ok = true`；`6,725` keyframes + `3,743` clouds，覆盖 `cam0:1710256665.278851035` 至 `cam0:1710257026.474742684`（跨度 `361.196 s`），`covers_first_kf = true`、`covers_last_out = true`，`0` 非单调、`0` 个 `> 0.5 s` 间隔 |
| `b0_legacy_vs_gate_trace`（同流两臂对照） | **`PASS`** | 相邻真实源跳变 `> 2 m` 为 `0`、`> 45°` 为 `0`；Legacy 准入 `180` 帧并在 `idx=4902` 自锁（`last_accepted_ge_last_out = false`）；**GATE 准入 `249` 帧、`0` 次 outlier，末准入 `cam0:1710257026.124746684 >= target_last_out`（`last_accepted_ge_last_out = true`）** |
| `b0_isolation_audit`（全窗 replay 元数据） | **`PARTIAL_METADATA_ONLY`（全窗元数据零泄漏 PASS）** | 跨度覆盖全部 `23/23` `in` + `105/105` `out`（`128/128` 留出 UID）；落盘 `6,725` keyframes 与 `3,743` clouds 中 `test_total = 0`、`unknown = 0`、`missing_from_replay_kf = 0`；反例夹具 `fixture_passed = true` |
| `b0_training_cache_and_full_isolation` | **`not_measured`** | 本轮为 CPU/ROS 派生，未执行 `CameraProvider` 训练缓存与 GPU 训练，物理图像像素来源未独立认证 |
| `b0_exploratory_appendix`（`out105` 几何支持） | **`not_measured`（时间戳可达 `105/105`）** | 坐标系无关的整纳秒时间戳可达：`out105` 在 `old87` 为 `0/105`、Legacy trace 为 `49/105`、**GATE trace 与新 replay 均为 `105/105`**（`in23` 为 `13 / 23 / 23 / 23`）；因未执行新旧 FAST-LIVO2 运行的公共坐标系配准，跨运行几何距离/角度支持保持 `not_measured` |

### 3.2 快照与磁盘精确对账

- `bridge_status.json` 快照（`02:30:26Z`）记录 `keyframes = 6,724`、`clouds = 3,743`、`bytes_written = 1,273,640,018 B`、`manifest_bytes = 2,147,291 B`；
- 磁盘最终落盘 `keyframes = 6,725`（差 `+1`）、`clouds = 3,743`（差 `0`）、`npz_bytes = 1,273,787,643 B`（差 `+147,625 B`，精确等于末帧 `keyframes/006724.npz` 字节数）、`manifest_bytes = 2,147,481 B`（差 `+190 B`，精确等于末行 manifest 字节数）；
- 末帧 `cam0:1710257026.474742684` 为合法 `train` keyframe，倒数第二帧 `cam0:1710257026.424743284` 与 `bridge_last_image_source_ts = 1710257026.4247432` 完全吻合（`reconciled_as_post_snapshot_pre_shutdown_keyframe = true`）。

### 3.3 轨迹一致性核验（`0–287 s` 重叠段 `5,150` 个公共 keyframe UID）

对比 `20261119T_oxf_ram_fix`（启用 `feat_map_max_frame_age=400`）与 `20261118T_oxf_ram_obs`（未裁剪）在 `5,150` 个相同 `source_uid` 上的相机中心轨迹：
- **SE3 刚体对齐后残差**：**`RMSE = 0.00742 m`（`7.42 mm`）**，中位数 `0.00570 m`（`5.70 mm`），95 分位 `0.01203 m`（`12.03 mm`），最大值 `0.04976 m`（`49.76 mm`），对齐旋转差 `0.414°`、平移差 `0.0435 m`；
- **未对齐原始世界系差值**（两次独立 ROS 运行各自 IMU 初始化起点微小差异）：`RMSE = 0.27115 m`，中位数 `0.19833 m`，最大值 `0.46834 m`。
- 证实 `400` 帧（约 `20 s`）视觉地图帧龄滑窗在削减 `88.6%` 内存的同时，保持了与未裁剪前端几乎一致的轨迹几何。

---

## 4. 源码改动与产物清单

- **`FAST-LIVO2` 前端改动**（位于 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/`，默认 `feat_map_max_frame_age = 0` 关闭）：
  - `include/vio.h`、`src/vio.cpp`、`src/visual_point.cpp`、`include/LIVMapper.h`、`src/LIVMapper.cpp`、`config/oxford_spires.yaml`
- **主仓库验证脚本**（位于 `cross_dataset/oxford_spires/oxf_ram_fix/`，主仓库核心 SLAM 文件 `0` 修改、`0` 新增 flag）：
  - [run_ram_fix_host.sh](../../cross_dataset/oxford_spires/oxf_ram_fix/run_ram_fix_host.sh) · [verify_ram_fix.py](../../cross_dataset/oxford_spires/oxf_ram_fix/verify_ram_fix.py)
- **完整 361 s 运行与分析产物**（位于 `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/`）：
  - 原始运行与 1 Hz 采样：`host_preflight_snapshot.json`、`global8_ledger.json`、`bridge_status.json`、`probe.json`、`ram_obs_meta.json`、`ram_obs_samples.jsonl` (`2,005,447 B`)、`replay/` (`6,725` keyframes + `3,743` clouds)
  - 内存分析：[ram_obs_analysis.json](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/ram_analysis/ram_obs_analysis.json) · [ram_obs_timeseries.csv](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/ram_analysis/ram_obs_timeseries.csv)
  - B0 门禁与双臂分析：[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/b0_analysis/b0_r1_summary.json) · [trace_b0_r1.csv](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/b0_analysis/trace_b0_r1.csv) · [adjacent_source_jumps_gt2m.csv](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/b0_analysis/adjacent_source_jumps_gt2m.csv) · [out105_support_comparison.csv](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/b0_analysis/out105_support_comparison.csv)
  - 修复前后综合核验：[fix_verification_summary.json](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/fix_verification/fix_verification_summary.json)
