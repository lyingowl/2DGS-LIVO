# OXF-FULL-B1 — CPU 预审与隔离/来源/调度门禁报告（Partial · GPU 未放行）

- **状态**：**`PARTIAL / CPU_BLOCKED`**（未启动 GPU，未交付可执行 GPU 训练/评估脚本；原判据不放宽）
- **日期 / 角色**：2026-11-19 UTC · 唯一 Coder（纯 CPU；零 CUDA 初始化、零 ROS 运行时、零下载、核心源码零修改）
- **依据文档**：[oxf_full_b1_landing.md](../../../docs/arch/oxf_full_b1_landing.md) · [oxf_full_b1_prereg.md](../../../docs/graduation/oxf_full_b1_prereg.md) · [oxf_full_b1_baseline_intake.md](../../../docs/graduation/oxf_full_b1_baseline_intake.md) · [oxf_gate_landing.md](../../../docs/arch/oxf_gate_landing.md)

---

## 1. 总结论与 GPU 阻断项（按原始判据）

在严格不改核心代码、不改变 `1x` 重放速率、不放宽 `420 s` 启动至退出硬上限的前提下，本轮 CPU 门禁核验结论如下：

| CPU 核验门 | 判定 | 核心实测事实与阻断/缺口 |
|---|---|---|
| **1. `recv_ts` 调度与 `360 s` / `420 s` 预算可行性** | **`FAIL`（硬阻断）** | FIX replay `10,468` 事件的实测 `recv_ts` 跨度为 **`418.067 s`**（相对 `361.196 s` 源跨度约 `1.1575x`）；`CausalReplayBridge._load()` 纯加载耗时 **`10.592 s`**（三次实测 `10.446–10.895 s`），`1x` 到达 `source_first + 360.0 s` 仅 bootstrap 后剩余调度即需 **`416.706–416.797 s`**。仅 `_load + 360 s` 调度已达 **`427.389 s > 420.0 s`**，叠加 CUDA 初始化、bootstrap、READY、stopgate、checkpoint 保存与退出后预计 **`430–445 s`**，在 `420 s` 硬上限下无法到达 `360 s`（甚至在 `410 s` 处仅达 `353.946 s`，尚未覆盖 `target_last_out = 354.446 s`）。 |
| **2. FIX replay 物理图像与点云采色来源** | **`CONDITIONAL / PARTIAL`（分层抽样闭合，留有明确范围缺口）** | 证实 `fastlivo_mapping` 编译晚于源码/配置修改且早于 FIX 运行；分层抽样 **`27/27`** keyframe 与 `bag0.bag` 经 `BGR->RGB` + `pinhole_oxford_320x240.yaml` `fisheye_to_pinhole` 重建 **逐字节一致（`max_uint8_diff = 0`）**；全量 `6,725` keyframe MD5 与 `oxford_source_header_ns` 全匹配、`3,743` 点云 `color_source_uid` 全命中 replay keyframe、`cloud_recv - kf_recv` 中位 `-0.0062 s`；分层 **`14/14`** 点云投影采色中位差 `0.413–0.534` u8。**明确未闭合缺口**：① 未作全量 `6,725`/`3,743` 逐帧 bag 解码对比（抽样比 `0.40%` / `0.37%`）；② `1/6,725` keyframe（`keyframes/001789.npz`, `cam0:1710256759.177732495`）因 `/rgb_img` 早于 sidecar 到达致 `oxford_publication_ns = 0`；③ `2/14` 抽样点云（`idx=340, 1021`）存在 `20.4%`/`16.0%` 点超出 `1.1` u8（`max = 6.36`/`11.94` u8）；④ FAST-LIVO2 前端 VIO 在 `/rgb_img` 拦截前仍使用全量 bag 帧做状态估计。 |
| **3. `CausalReplayBridge._load` 与 OXF-GATE 隔离/反例** | **`PASS（组合链路闭合；已如实记录直通绕过边界）`** | 真实 FIX replay 经 `CausalReplayBridge._load` + `Cam0SplitIndex` 载入 `10,468` 事件（`6,725` KF + `3,743` cloud），`skipped_test = 0`、`skipped_unknown = 0`，与官方 `in23/out105` 零交集；`split_index=None` 会退化为全 `train`（确认 `--oxford_split_manifest` 必须显式传入）。含伪造 `split='train'` 的端到端反例通过（`test`/`unknown` 全在 `_load` 阶段阻断，train 正例正常入窗/cache/history/pool/bootstrap/extend）。直通 provider 绕过反例证实：`CameraProvider._a6_cache_observation` 明确拒 Oxford `test`/`unknown`，`CameraProvider` 拒 `unknown`；但若绕过上游传入 pose 合格的 `test` 帧，`_append_accepted_camera` 会写入 `_test_cameras` 与 `CameraHistory(split='test')`，且 `PointCloudProvider` 自身无 `cloud_source_gate`。 |

**结论**：因第 1 项（`360 s` 源目标 vs `420 s` 墙钟硬上限在 `1x` 重放速率下不可行）明确 **`FAIL`**，且第 2 项保留上述范围缺口，**未满足“CPU 门全过”条件**。依据指示停止于 CPU 阶段，**不交付可执行 GPU 训练/评估脚本，不启动 GPU**。

---

## 2. 实际 `recv_ts` 调度与 `360 s` / `420 s` 墙钟预算核验

使用真实 [`utils/causal_replay.py`](../../../output/cross_dataset/oxford_spires/integration/source/repo/utils/causal_replay.py) 的 `CausalReplayBridge._load` 与 [`official_cam0_split.json`](../../../output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json) 直接加载冻结 FIX replay（[`20261119T_oxf_ram_fix/replay/`](../../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay)），实测汇总写入 [`b1_cpu_gate_summary.json`](../../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1/b1_cpu_gate_summary.json)：

### 2.1 `CausalReplayBridge._load` 实测分母与跨度

- `events_total = 10,468`（`keyframes = 6,725`, `clouds = 3,743`），`skipped_test = 0`, `skipped_unknown = 0`, `skipped_no_time = 0`。
- `source_first = 1710256665.2788510 s`（`cam0:1710256665.278851035`），`source_last = 1710257026.4747427 s`（`cam0:1710257026.474742684`），`source_span_sec = 361.195892 s`。
- `first_recv_ts = 1795055008.1252341 s`，`last_recv_ts = 1795055426.1921248 s`，`recv_span_sec = 418.066891 s`（墙钟/源时比 **`1.1575x`**）。
- 分段 `d_recv / d_src`（来自 keyframe 序列）：`[0,60): 1.2242`、`[60,120): 1.1838`、`[120,180): 1.1592`、`[180,240): 1.1283`、`[240,300): 1.1532`、`[300,360): 1.0985`、`[360,361.2): 1.0707`。
- Bootstrap 前缀：`kf_idx = 0`（`recv_off = 0.000 s`）、`pc_idx = 1`（`recv_off = 0.006730 s`）；`mark_ready()` 后从 `idx = 2`（`recv_off = 0.028318 s`）按 `1x` 原始 `recv_ts` 间隔继续释放。

### 2.2 里程碑耗时与 `420 s` 硬上限对账

| 源时间里程碑 | 源偏移 (s) | Bootstrap 后剩余 `recv_ts` 墙秒 (s) | 仅 `_load (10.592 s) + 剩余 recv_ts` (s) | 是否适配 `420 s`（含 launch/CUDA/bootstrap/exit） |
|---|---:|---:|---:|---|
| `target_last_out` (`cam0:1710257019.724817184`) | `354.446` | `410.459` (`last_le`) / `410.552` (`first_ge`) | `421.051` / `421.144` | **不可行**（已超 `420 s`，未计 CUDA/bootstrap/退出） |
| `source_first + 355.0 s` | `355.000` | `411.109` / `411.184` | `421.701` / `421.776` | **不可行** |
| **`source_first + 360.0 s`** | **`360.000`** | **`416.706` / `416.797`** | **`427.298` / `427.389`** | **不可行（硬阻断）** |
| `replay_end` | `361.196` | `418.039` | `428.631` | **不可行** |

补充探针（`bootstrap` 后按墙秒截取事件）：
- 仅运行至 `READY + 405 s` 时最高仅达 `349.346 s` 源偏移（`10,136` 事件，`cam0:1710257014.624873484`）；
- 运行至 `READY + 410 s` 时最高仅达 `353.946 s` 源偏移（`10,256` 事件，`cam0:1710257019.224822684`，仍早于 `target_last_out`）。
- 参照较小的 `global8`（`4,043` 事件，`ready - started = 6.505 s`），当前 `10,468` 事件单 `_load()` 即需 `10.446–10.895 s`，说明若维持 `speed=1.0`（不改变重放速率），`420 s` 从 launch 起的硬上限与 `360 s` 源目标（乃至覆盖 `target_last_out`）**在时间数学上互斥**。

---

## 3. FIX Replay 物理图像与点云颜色来源核验

对应核验脚本 [`verify_fix_provenance.py`](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_provenance.py) 与产物 [`fix_provenance_summary.json`](../../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1/fix_provenance_summary.json)：

1. **构建与运行时配置链（已核实）**：
   - 二进制 `/home/zcyf/Project/FAST_LIVO2_ws/devel/lib/fast_livo/fastlivo_mapping` mtime 为 `1795054937.88`（`2026-11-18 18:22:17` PST），严格晚于源码 `vio.cpp`（`18:20:58`）、`LIVMapper.cpp`（`18:21:04`）、`oxford_spires.yaml`（`18:21:06`），早于 FIX 运行（`18:23:21` PST = `2026-11-19T02:23:21Z`）。
   - [`launch.log`](../../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/launch.log) 实录 `EquidistantCamera 1440×1080 scale=1.0`（`699.374 / 698.047 / 712.873 / 559.569`, `k1..k4`）；[`consumer.log`](../../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/consumer.log) 实录 `/rgb_img width=1440 height=1080 encoding=bgr8 step=4320` 与 `image_preprocess=fisheye_to_pinhole -> 320x240`。
   - 源码确认 `vio.cpp:1881-1882` 在 `img_rgb = img.clone()` 与 `img_cp = img.clone()` 分支隔离标点绘制，`LIVMapper.cpp:1255` 发布未绘点的 `img_rgb` 并以 `current_vio_img_header_ns_` 标定 `/rgb_img` header。
2. **Keyframe 物理像素对齐（分层 `27/27` 逐字节一致）**：
   - 全量 `6,725` keyframe 中：`bad_md5 = 0`、`bad_uid_ns = 0`（`oxford_source_uid` 与 `oxford_source_header_ns` 全一致）、`bad_domain = 0`（全 `virtual320`）。
   - 跨 `[0, 361.2 s]` 分层抽取 `27` 个 keyframe（含 `idx = 0, 1, 2, ..., 6723, 6724`），按准确 `oxford_source_header_ns` 从 `bag0.bag` 的 `/alphasense_driver_ros/cam0/debayered/image/compressed`（`bgr8; jpeg compressed bgr8`, `1080×1440×3`）解码后经 `BGR→RGB` 与 [`pinhole_oxford_320x240.yaml`](../../../config/pinhole_oxford_320x240.yaml) 的 `cv2.fisheye.initUndistortRectifyMap` + `cv2.remap` 重建，与落盘 `replay/keyframes/*.npz['image']` 比较：**`27/27` `max_uint8_diff = 0`、`mean_uint8_diff = 0.0`、`exact_byte_equal = true`**。（说明此前 `OXF-DOMAIN` 差异系其脚本缺少 `BGR→RGB` 且使用旧 map 文件所致，并非 FIX replay 图像失真。）
3. **点云采色与发布时序链（`3,743` 全元数据命中 + 分层 `14/14` 像素核验）**：
   - 全量 `3,743` 点云：`oxford_color_source_uid` 在 `6,725` keyframe 中 `missing = 0`，`|oxford_reference_ns - kf_ns| <= 119 ns`。
   - 时序关联：`cloud_recv - kf_recv` 全数为负且紧邻（`[-0.026416, -0.002875] s`，中位 `-0.006156 s`，p95 `-0.004105 s`），与 `LIVMapper::handleVIO()` 先调 `publish_frame_world()` 再调 `publish_img_rgb()` 的发布顺序一致。
   - 物理采色：分层 `14` 帧点云将 `xyz` 经对应 `kf['pose']`（`T_cw`）与 `EquidistantCamera` 投影到同 UID 原始 `bag0.bag` `1440×1080` 图双线性采样并与 `pc['rgb']` 对比，**`14/14` 中位差 `0.413–0.534` u8**（与 PCL `uint8_t` 截断一致），其中 `12/14` 点云 100% 点误差 `<= 1.006` u8。
4. **保留的明确缺口 / 边界（不扩大推断）**：
   - `1 / 6,725` keyframe（`keyframes/001789.npz`, `cam0:1710256759.177732495`）的 `oxford_publication_ns == 0`（`/rgb_img` 早于 `/slam_2dgs/source_meta` 到达）；其余 `6,724` 帧非零且 `cloud_pub - kf_pub` 为 `[-0.016986, -0.001029] s`（仅该 1 帧对应处呈 `1.795e9` 差值）。
   - `2 / 14` 抽样点云存在局部分歧点：`idx=340` 有 `20.41%` 点 `> 1.1` u8（`p95 = 1.520`, `max = 6.365` u8），`idx=1021` 有 `15.99%` 点 `> 1.1` u8（`p95 = 1.386`, `max = 11.945` u8）；原因未作运行时插桩归因（可能来自 `/aft_mapped_to_init` 传回的 `T_cw` 与 VIO 当帧 `T_f_w_` 微差）。
   - bag 像素对比为分层抽样（`27/6,725` KF、`14/3,743` cloud），非 `100%` 全量 bag 重解码验证。
   - FAST-LIVO2 上游 VIO 仍消费全部 bag `cam0` 帧（含留出帧），本节仅针对进入 replay 的后端图像与点云采色来源。

---

## 4. `CausalReplayBridge._load` 与 OXF-GATE 工作副本隔离/反例核验

核验脚本 [`verify_b1_cpu.py`](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu.py) 在隔离临时装配的工作副本（经 [`build_workcopy.py`](../../../cross_dataset/oxford_spires/oxf_gate/build_workcopy.py) `assemble()` 生成，`CUDA_VISIBLE_DEVICES=""` 且 `torch.cuda.is_initialized() == False`）上执行：

1. **真实 FIX replay + `CausalReplayBridge._load` 身份分母**：
   - 官方 `official_cam0_split.json`：`in = 23`, `out = 105`, `total = 128`。
   - 带 `Cam0SplitIndex` 加载 FIX replay：`10,468` 事件全为 `train`，`skipped_test = 0`, `skipped_unknown = 0`，`official_in_in_loaded_events = 0`, `official_out_in_loaded_events = 0`。
   - 不传 `split_index`（`split_index=None`）时，`CausalReplayBridge._load` 默认全标 `train`（`10/10` 通过、`skipped_test = 0`），验证启动命令**必须**同时显式设置 `--causal_replay_dir`、`--oxford_split_manifest` 与 `--oxf_gate_source_continuity`。
2. **端到端 `CausalReplayBridge._load` → OXF-GATE `CameraProvider` + `PointCloudProvider` + `CameraHistory` + `A3ObservationQueue` + `RepresentativeReplayPool` 反例（`passed = true`）**：
   - 构造混合微型 replay：注入官方 `in`（`cam0:1710256678.878687494`）、`out`（`cam0:1710256877.826350137`）关键帧及对应采色点云（故意伪造 `oxford_split='train'`、`oxford_color_source_split='train'`），以及格式错误/空 UID 关键帧与点云，同时包含 `train` 正常运动与低运动帧（`window_size=2` 触发淘汰进 `RepresentativeReplayPool`）。
   - 结果：`CausalReplayBridge._load` 在建事件与入队前拦截全部反例（`skipped_test = 4`, `skipped_unknown = 4`）；仅 `4` 个 `train` KF + `2` 个 `train` 点云进入队列；`test_cameras = []`、`history_test_count = 0`、`history_train_count = 3`、`A3ObservationQueue` 缓存 `admitted_valid = 3` + `admitted_low_motion = 1`（`skipped_test = 0`）、`replay_pool` 接纳淘汰 `train` 帧 `1` 个、`PointCloudProvider` 完成 `bootstrap = 1` 与 `extend = 1`（`pc_prov_stats` 无错误）。
3. **直通绕过（Bypass `CausalReplayBridge`）局部路径实测行为（如实记录，不夸大局部拒绝范围）**：
   - 将 `train`、`official in`、`official out`、`malformed_uid`、`missing_uid`（pose 均合格）逐帧直接送入工作副本 `CameraProvider(oxf_gate_source_continuity=True, history_enabled=True, ...)`：
     - `unknown`（`malformed` / `missing`）：在 `_a6_cache_observation` 与主分支均被拒（`identity_malformed_source_uid`, `identity_missing_source_uid`），不进入 cache、`_train_cameras`、`_test_cameras`、`_history` 或 `_replay_pool`。
     - `official in` / `official out`：`_a6_cache_observation` **明确拒绝**（`A3ObservationQueue` 仅存 `1` 条 `train` 观测，`a3_obs_rejected_bypassed_test_and_unknown = true`）；**但因 pose 合格**，`_append_accepted_camera(cam, is_test_frame=True, ...)` **仍会被调用**，将 `in`/`out` 写入 `_test_cameras` 与 `CameraHistory`（`history_test_count = 2`）。
   - 将 `color_source_uid = in_uid`（`color_source_split = 'test'`）点云直接送入 `PointCloudProvider`：`PointCloudProvider` 内部**无** `cloud_source_gate`，会直接触发 `bootstrap = 1`。因此点云与 `CameraHistory` 的 test 隔离**依赖上游** `CausalReplayBridge._load`（replay 链路）及 `SLAMDataBridge` + `OxfordReplayRecorder`（在线 ROS 链路）。

---

## 5. 代码健康与基线核对

- [`code_metrics.py`](../../tools/code_metrics.py) 实测（与 [oxf_full_b1_landing.md](../../../docs/arch/oxf_full_b1_landing.md) 基线完全一致）：
  - `train_slam.py`: `7339` 行 / `241` flags / 最长 `training()` `3109` 行
  - `ros_bridge.py`: `1319` 行；`replay_bridge.py`: `967` 行
  - `scene/__init__.py`: `2201` 行 / 最长 `_ingest_loop_impl` `404` 行
  - `scripts/`: `379` entries；`utils modules`: `40`
- OXF-GATE 既有 CPU 测试套件全通过：
  - `build_workcopy.py --check`：`workcopy/patch consistent`
  - `test_oxf_gate_continuity.py`：`28` checks PASS
  - `test_legacy_equivalence.py`：`24` checks PASS
  - `test_assemble_safety.py`：`15` checks PASS
- 本轮仅新增 CPU 验证脚本与诊断 JSON（位于 `cross_dataset/oxford_spires/oxf_full_b1/` 与 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1/`），未修改任何核心源码、未修改 `gs_a6`、未修改 `20261119T_oxf_ram_fix/`。

---

## 6. 可复现命令与产物清单

```bash
# 1. 基线代码健康与 OXF-GATE 组装/回归门
/home/zcyf/anaconda3/envs/gs_env/bin/python research/tools/code_metrics.py
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --check
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_gate/tests/test_legacy_equivalence.py
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_gate/tests/test_assemble_safety.py

# 2. B1 CPU 调度可行性、真实 CausalReplayBridge._load 与 provider/history/cache 反例
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu.py

# 3. FIX replay 物理图像与点云采色来源（只读 bag0.bag）
PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /usr/bin/python3 \
  cross_dataset/oxford_spires/oxf_full_b1/verify_fix_provenance.py
```

- 脚本：[verify_b1_cpu.py](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu.py) · [verify_fix_provenance.py](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_provenance.py)
- 机读摘要：[b1_cpu_gate_summary.json](../../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1/b1_cpu_gate_summary.json) · [fix_provenance_summary.json](../../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1/fix_provenance_summary.json)

---

## 7. 给 Planner / 用户的阻塞说明（未放宽原判据）

1. **首要阻塞**：在保持 `1x` 重放速率（`speed=1.0`）前提下，FIX replay 真实 `recv_ts` 调度到达 `360 s` 源时间需 `416.8 s`（加 `_load` 即 `427.4 s`），**无法在 `420 s` 启动至退出硬上限内完成**（`420 s` 仅能覆盖至约 `345–350 s` 源时）。若要跑通完整 `360 s` 源窗口且不改速率，需由 Planner/用户经步卡修订并审批新的训练墙钟硬上限（`>= 445–450 s`，同时同步调整 R3 stopgate `work_sec` 与 `release_plan.json`）；在未获新审批前不生成或启动 GPU 脚本。
2. **可选补充核验**：若后续需要 `100%` 非抽样 bag 来源证书，可另安排离线逐帧全量解码对账及排查 `001789.npz` `publication_ns=0` 与 `pc[340]/pc[1021]` 少数点的精确pose时间源。
