# OXF-B1-CPU-FIX — B1 CPU 门禁阻断根因解决与交接报告

- **实验 ID**：`OXF-B1-CPU-FIX`（归属 `G7`，针对 [`oxf_full_b1_report.md`](oxf_full_b1_report.md) 与 [`oxf_full_b1_review.md`](oxf_full_b1_review.md) 的 CPU 阻断项完成检查、解决与 B1-R1 交接）
- **日期**：2026-11-19 UTC
- **运行范围**：**纯 CPU / 零 CUDA 初始化（`CUDA_VISIBLE_DEVICES=""`、`torch.cuda.is_initialized() == false`）**、零 ROS 运行时重录、主仓库核心源码与冻结 `A6` / `OXF-GATE` / `FIX replay` 零修改。
- **依据与产物**：
  - 预注册：[`docs/graduation/oxf_b1_cpu_fix_prereg.md`](oxf_b1_cpu_fix_prereg.md)
  - Architect 落点与收口：[`docs/arch/oxf_b1_cpu_fix_landing.md`](../arch/oxf_b1_cpu_fix_landing.md) · [`docs/arch/oxf_b1_cpu_fix_checkpoint.md`](../arch/oxf_b1_cpu_fix_checkpoint.md)
  - 脚本：[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) · [`verify_fix_full_provenance.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py) · [`verify_b1_cpu_fix.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py) · [`analyze_b1_budget.py`](../../cross_dataset/oxford_spires/oxf_full_b1/analyze_b1_budget.py)
  - 机读证据：[`full_provenance_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/full_provenance_summary.json) · [`tail_clouds_6dof_audit.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/tail_clouds_6dof_audit.json) · [`b1_cpu_fix_isolation_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_cpu_fix_isolation_summary.json) · [`b1_budget_breakdown.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_budget_breakdown.json)

---

## 1. 总结论：B1 前置 CPU 门全部闭合，待 Planner/用户审批 B1-R1 GPU 预算

| B1 前原阻断项 | 原缺口 | 根因诊断与解决方案 | 修复/核验结果 |
|---|---|---|---|
| **1. 来源链缺口 & `001789` / `pc340` / `pc1021` 异常** | 仅抽样 `27/6,725` KF (`0.40%`)、`14/3,743` 点云 (`0.37%`)；`001789.npz` `pub_ns==0`；`pc340`/`pc1021` 尾部误差未归因 | ① `LIVMapper::publish_img_rgb` 先发 `/rgb_img` 后发 sidecar（仅 `001789` 1 例竞态致 `pub_ns==0`，而 UID 来自 `img_msg.header.stamp`）；② `handleLIO` 早于 `handleVIO` 发布 `/aft_mapped_to_init`，导致 `kf['pose']` 为 **Pre-VIO** 状态而 `publish_frame_world` 使用 **Post-VIO** `new_frame_->T_f_w_` 采色；③ 直接执行 **100% 全量 bag 重解码核验** | **CLOSED**：**`6,725/6,725`（`100%`）KF 逐字节一致**（含 `001789` `max_diff=0`）；**`3,743/3,743`（`100%`）点云全对齐 `color_source_uid`**，全部 `1,385` 尾差点云经 VIO 6-DoF 微调（中位 `0.0084°/1.56 mm`，最大 `0.300°/15.40 mm`）后残差全部回落至 PCL `uint8_t` 截断平台（最大仅 `1.597 u8`），零错帧/零泄漏 |
| **2. Provider 旁路缺口 & 真实载荷全链隔离** | 真实 FIX 仅测桥接 `_load`；合成夹具仅 `6` 事件 `.1/.6`；旁路可使 `test` 进入 `_test_cameras`/`_history('test')` 且 `PointCloudProvider` 无门控 | 在隔离 B1 工作副本（[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)，zero new CLI、strictly opt-in）为 `CameraProvider` 与 `PointCloudProvider`（含单帧与 A5 批处理双路径）补齐入口拒收门，并用 **真实 FIX 10,468 事件**驱动全链验证 | **CLOSED**：真实 FIX 10,468 事件零丢包消费（`249` 准入，窗口 `32`，history `249`，池 `32`，A3 `6,656`），与官方 `128` 留出帧全部 **6 项交集均为 `0`**、`test_cameras=0`、`history_test=0`；端到端按 KF/cloud 分模态阻断；**直连旁路 `CameraProvider`（`test_cameras=[]`, `history_test=0`, `bypass_rejected=4`）与 `PointCloudProvider`（单帧+A5 双路径 `4/4` 拒收、`bootstraps=0`）全部闭合** |
| **3. `420 s` 超限 & B1-R1 预算/配置依据** | `READY + 416.807 s` 使 `420 s` 仅余 `3.193 s`；缺实测分解支撑 `450 s` 候选；旧 `140/160/170` 配置不能直接沿用 | 实测 `gs_env` 启动（`1.615 s`）、`FIX _load(10,468)`（热 `6.948 s` / 较冷 `10.592 s`）并结合历史 RTX 3060 `compensation1` 的 bootstrap、DRAIN、`terminal_checkpoint`（`1.999 s @ 299 MB`）与 `FlowLedger.close` 数据完成全分解，并生成剔除 `140/160/170` 的候选 `release_plan` / `r3_manifest` | **READY FOR DECISION**：内部推荐 `work_sec = 419.0 s`（`C = READY + 418.5 s`，晚于末帧 `418.039 s`）。`450 s`（`+180 s = 630 s`）热缓存预计总墙钟 **`434.06–442.71 s`**，仅余 **`7.29–15.94 s`** 紧余量（冷磁盘或大模型保存存在超限风险）；建议 Planner 评估 **`450 s`（紧余量）vs `480 s`（`+180 s = 660 s`，`37.29–45.94 s` 安全缓冲）** 后另批 `B1-R1` GPU |

---

## 2. 物理来源异常根因分析与全量（100%）验证

脚本 [`verify_fix_full_provenance.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py) 以单遍流式读取 `bag0.bag` 结合 4 进程并行重建，首次完成了 **FIX replay 全量 `6,725/6,725` 关键帧（`100.0%`）与 `3,743/3,743` 点云（`100.0%`）** 的物理像素与采色来源核验（总耗时 `258.54 s`），彻底消除了此前 `0.40%` / `0.37%` 抽样范围缺口，并给出两个异常现象的精确 C++/时序根因：

### 2.1 为何 `keyframes/001789.npz` 的 `oxford_publication_ns == 0`？（源码竞态已证实，像素 100% 一致）

1. **源码机制定位**：
   - 在 `FAST-LIVO2` 前端 [`LIVMapper.cpp:1260-1281`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1260-L1281) 的 `publish_img_rgb()` 中，C++ 代码先执行 `pubImage.publish(out_msg.toImageMsg())`（此时 `out_msg.header.stamp` 已从 `current_vio_img_header_ns_` 精确赋值 `cam0:1710256759.177732495`），**之后才调用** `publish_oxford_source_meta(buf)`（而点云发布函数 `publish_frame_world()` 在第 `1414–1416` 行则相反，先发 sidecar 再发点云，且 `ros_bridge.py` 对点云设有 `_oxford_pending` 缓冲等待）。
   - 因此在极偶发 ROS 回调调度下（`1 / 6,725 = 0.015%`），`ros_bridge.py` 的 `/rgb_img` + `/aft_mapped_to_init` ATS 同步回调先于 `/slam_2dgs/source_meta` 执行，`_oxford_image_identity()` 在缓存中未查到图像 sidecar（`meta = None`），按第 `744` 行写入 `oxford_publication_ns = 0`。**关键帧的核心身份 `oxford_source_uid` 与 `oxford_source_header_ns` 直接来源于 `/rgb_img` ROS header，完全不依赖该 sidecar。**
2. **全量与定点像素实证**（[`full_provenance_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/full_provenance_summary.json)）：
   - 全量 `6,725` 关键帧中仅 `keyframes/001789.npz`（`cam0:1710256759.177732495`）一帧 `publication_ns == 0`。
   - 从 `bag0.bag` 提取该精确纳秒时间戳的压缩图像，经 `BGR→RGB` 与 [`pinhole_oxford_320x240.yaml`](../../config/pinhole_oxford_320x240.yaml) `fisheye_to_pinhole` 重建并与落盘图像逐像素对比：**`max_u8_diff = 0`、`exact = true`、`md5_ok = true`（`12eae5d967874eaf2c053380d82e8a88`）**。
   - **全量结果**：**`6,725 / 6,725`（`100.0%`）** 关键帧全部 `exact_byte_equal = true`、`max_u8_diff = 0`、`heldout_uid_hits = 0`。

### 2.2 为何 `pc[340]` 与 `pc[1021]` 出现采色误差尾部？（Pre-VIO Odom vs Post-VIO EKF 位姿差异）

1. **源码机制定位**：
   - 在 `FAST-LIVO2` 主状态估计链路中，每个视觉时刻均先执行 `handleLIO()`（[`LIVMapper.cpp:439`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L439)）：在 LIO 更新完 `_state` 后**立即调用 `publish_odometry(pubOdomAftMapped)`**；随后才进入 `handleVIO()`（[`LIVMapper.cpp:329-358`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L329-L358)）。
   - `handleVIO()` 调用 `vio_manager->processFrame(...)`，其中 [`vio.cpp:1898 -> 889`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/vio.cpp#L889) 运行 `computeJacobianAndUpdateEKF(img)` 并调用 `updateFrameState(*state)` 更新 **`vio_manager->new_frame_->T_f_w_`**（Post-VIO 位姿），随后 `publish_frame_world()`（[`LIVMapper.cpp:1311-1315`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1311-L1315)）正是用该 **Post-VIO `new_frame_->T_f_w_`** 投影点云并对 `img_rgb` 双线性采样着色（同时 PCL `PointXYZRGBNormal` 将浮点颜色截断为 `uint8_t`，产生 `[0, 1.0)` u8 基线均匀截断误差）。
   - **`handleVIO()` 之后不再重新发布 `pubOdomAftMapped`**。因此后端 replay 中 `kf['pose']` 永远是 **Pre-VIO LIO 位姿**，与点云真实采色所用 **Post-VIO `T_f_w_`** 存在每帧 VIO EKF 修正量（典型 `~0.008° / ~1.5 mm`，对应 `0.05–0.15 px`）；当投影落在院落强纹理边缘（`|∇I| ~ 50–100 u8/px`）时，即形成 > `1.1 u8` 的高对比度边缘尾差。
2. **邻帧反证与全量 3,743 点云 6-DoF VIO 步进核验**（[`full_provenance_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/full_provenance_summary.json) & [`tail_clouds_6dof_audit.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/tail_clouds_6dof_audit.json)）：
   - **彻底否定“错帧采色”假说**：在 `pc[340]` 与 `pc[1021]` 精确 `color_source_uid` 的前后 `±1, ±2` 帧（仅差 `50–100 ms`）上投影，哪怕各自使用对应帧位姿，中位误差仍飙升至 **`2.03–4.09 u8`**、最大 **`44.8–112.1 u8`**、超 `1.1 u8` 比例 **`92.4%–98.0%`**（而本帧 `dk = 0` 中位仅 **`0.534 / 0.505 u8`**）。
   - **6-DoF 微小 VIO 步进闭环**：
     - **`pc[340]`**（`2,508` 点）：仅施加 **`0.00451° / 0.808 mm`** 的刚体微调于**完全同一帧 `color_source_uid` 图像**，超 `1.1 u8` 点比例即从 **`20.37%` 骤降至 `0.199%`**，最大误差从 `6.365` 降至 **`1.156 u8`**（p95 从 `1.520` 降至 `0.956 u8`）。（注：预注册曾引用的 `20.41%` 来自早期抽样 `verify_fix_provenance.py` 直接以 `float32` 传入 `kf['pose']`，全量核验 `verify_fix_full_provenance.py` 统一转为 `float64`，仅 `1/2508` 个临界点处于四舍五入边界。）
     - **`pc[1021]`**（`2,959` 点）：仅施加 **`0.00829° / 2.044 mm`** 微调于同一帧图像，超 `1.1 u8` 点比例从 **`15.99%` 骤降至 `0.101%`**，最大误差从 `11.909` 降至 **`1.164 u8`**（p95 从 `1.386` 降至 `0.952 u8`；同上因 `float32` vs `float64` 精度差异与预注册 `11.945 u8` 相差 `0.036 u8`）。
     - **全量 `3,743 / 3,743` 点云统计**：全部 `3,743` 帧点云 `missing_color_source_uid_count = 0`、`heldout_color_uid_hits = 0`，全局中位误差的中位数仅 `0.4888 u8`（严格符合 PCL `uint8_t` 截断）；全序列共有 `1,385 / 3,743`（`37.0%`）帧因上述 VIO 步进存在 `> 1%` 的点数超过 `1.1 u8`（最剧烈帧 `idx = 7` 发生在系统启动第 `0.65 s` VIO 初始收敛瞬态，Pre/Post-VIO 旋转差 `0.2999° / 2.99 mm`，微调后超 `1.1` 比例从 **`80.25%`（`max = 219.15 u8`）降至 `0.056%`（`max = 1.145 u8`）**）。[`full_provenance_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/full_provenance_summary.json) 按固定启发式门槛（`rot > 0.1°` 或 `trans > 10 mm` 或 `post_frac > 2%`）初筛记 `unexplained_tail_clouds_after_6dof_vio_fit_count = 16`；随后的 [`tail_clouds_6dof_audit.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/tail_clouds_6dof_audit.json) 对全部 `1,385` 帧及该 `16` 帧逐一完成核查：在刚体步进中位 `0.0084° / 1.56 mm`（最大 `0.2999° / 15.40 mm`）后，**全部 `1,385/1,385` 帧残差回落至 `post_median <= 0.519 u8`、`post_p95 <= 0.985 u8`、`post_max <= 1.597 u8`**（初筛 `16` 项实为 `7+1` 帧 `0.101°–0.300°` 旋转、`4` 帧 `10.64–15.40 mm` 平移与 `4` 帧有效点仅 `87–150` 个且只有 `2–4` 个点落于 `1.13–1.37 u8` 的截断边界，均无一异常）。
   - **明确边界保留**：上述结果 `100%` 认证了进入后端 FIX replay 的 `6,725` 关键帧图像与 `3,743` 点云颜色仅来自 `train` 源图像；前端 FAST-LIVO2 VIO 上游仍消费 `bag0.bag` 全量帧（含留出帧）以维持状态估计连续性，边界语义不变。

---

## 3. Provider 旁路缺口闭合与真实 10,468 载荷全链隔离

### 3.1 隔离 B1 工作副本修复设计（Architect Landing 合规）

遵照 [`oxf_b1_cpu_fix_landing.md`](../arch/oxf_b1_cpu_fix_landing.md)，主仓库核心文件、`OXF-GATE` 既有产物及冻结源码均零修改；[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 以 `oxf_gate` 为只读底座，引入**零新 CLI flag**、严格绑定 `--oxf_gate_source_continuity` + `--oxford_split_manifest` 的 opt-in 防护（`default OFF`）：
1. **`CameraProvider` 入口拒收**：当 `self._oxf_gate is not None` 且 `self._oxford_split is not None` 时，`_ingest_loop_impl` 在 `_a6_cache_observation` 和 `_append_accepted_camera` **之前**拒绝所有 `split != 'train'` 帧（`official_in/out` 记录 `oxford_bypass_test_frame_rejected`，非法/缺失 UID 记录 `identity_<reason>`，并累计 `bypass_rejected`），彻底杜绝绕过桥接器的 `test` 帧进入 `_a3_queue`、`_test_cameras` 或 `CameraHistory('test')`。
2. **`PointCloudProvider` 双路径入口拒收**：新增默认 `None` 参数 `oxford_split_index`（且当 `slam_args` 同时启用 `oxf_gate_source_continuity` 与 `oxford_split_manifest` 时自动加载 `Cam0SplitIndex`），在 `_process_cloud`（单云路径）与 `_process_a4_batch`（A5 最新批处理路径）调用 `cloud_source_gate()`，早于任何 `bootstrap` / `extend` / `pending` / `a5_attach_matches` 提交拦截 `test` 与 `unknown` 采色点云，并记录 `skipped_oxford_gate`。

### 3.2 CPU 实测结果（[`b1_cpu_fix_isolation_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_cpu_fix_isolation_summary.json)）

1. **真实 FIX 全量 10,468 载荷驱动全链路由（去 stub 化事件流，`PASS`）**：
   - 使用真实 `CausalReplayBridge(speed=60.0)`（**声明**：`60x` 加速**仅**用于 CPU 路由与零泄漏对账，不作任何墙钟可行性声明；`_DummyGaussians` 仅作 CPU 路由桩，CUDA 锁持与写盘仍由将来 GPU 期 `FlowLedger` + `A6` 账本持续验证）驱动 B1 工作副本 `CameraProvider` → `A3ObservationQueue` → `CameraHistory` → `RepresentativeReplayPool` → `PointCloudProvider`：
   - 真实加载与消费：`events = 10,468`（`6,725` KF + `3,743` clouds），`skipped_test = 0`, `skipped_unknown = 0`, `keyframe_dropped_full = 0`, `cloud_dropped_full = 0`；
   - 真实路由输出：准入 `admitted_total = 249`（全为 `'train'`，与 `OXF-RAM-FIX` GATE trace 一致）、滑窗 `window_train_count = 32`、`test_cameras_count = 0`、`history_train_count = 249`、`history_test_count = 0`、`replay_pool_count = 32`、`a3_obs` 累计处理 `6,656` 观测、`PointCloudProvider` 处理 `1,882` 唯一 `color_source_uid`（`bootstrap = 1`, `extend = 522`, `skipped_oxford_gate = 0`）；
   - **全部 6 类输出容器与官方 `128` 留出帧（`23 in + 105 out`）的交集全部严格为 `0`**（`admitted_train_vs_heldout=0`, `window_vs_heldout=0`, `history_train_vs_heldout=0`, `replay_pool_vs_heldout=0`, `a3_obs_vs_heldout=0`, `cloud_color_vs_heldout=0`）。
2. **分模态 E2E 反例 + `Cam0SplitIndex` 语义核对（`PASS`）**：
   - 在显式混合回放夹具中，分别核实 `kf_skipped_test = 2`, `kf_skipped_unknown = 2`, `pc_skipped_test = 2`, `pc_skipped_unknown = 2`（合计 `skipped_test = 4`, `skipped_unknown = 4`），启动前/后快照证实所有拒收发生于写队列与缓存前，仅 `train` 帧/云入窗（`test_cameras_uids = []`, `history_test_count = 0`）。
   - 同时明确验证 `Cam0SplitIndex` 稀疏黑名单合同：合法格式化但未列入官方 128 帧列表的 `cam0:1710256666.123456789` 判定为 `train`（`live_uid_not_in_official_split`）；非 `cam0`（如 `cam1:...`）、纳秒非 9 位数字或空 UID 均失败闭合为 `unknown`。
3. **直连旁路反例彻底闭合（`PASS`）**：
   - 绕过 `CausalReplayBridge` 直接向 `CameraProvider` 送入 `train`、`in`、`out`、`malformed`、`missing`：`train_cameras_uids = ['cam0:1710256665.100000000']`、**`test_cameras_uids = []`**、**`history_test_count = 0`**、`a3_obs` 仅存 1 条 `train`、`bypass_rejected = 4`。
   - 绕过 `CausalReplayBridge` 直接向 `PointCloudProvider` **单帧路径（`_process_cloud`）**与 **A5 最新批处理路径（`_process_a4_batch`）**分别注入伪造 `split='train'` 的 `in`/`out`/`malformed`/`empty` 点云：两路径均 **`4/4` 全拒收**（`bootstraps = 0, extends = 0, skipped_oxford_gate = 4`）。
4. **Default-OFF 等价性、静态单入口锁与回归套件（`PASS`）**：
   - [`verify_b1_cpu_fix.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py) 已显式注入 `OXF_GATE_WORKCOPY=<assembled_b1_wc>`，直接对装配后的 B1 工作副本运行 [`test_oxf_gate_continuity.py`](../../cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py)（`28 checks`）与 [`test_legacy_equivalence.py`](../../cross_dataset/oxford_spires/oxf_gate/tests/test_legacy_equivalence.py)（`24 checks`），**均 `rc=0` / `FAILURES: none`**；`OXF-GATE` 原型 `build_workcopy.py --check` / `test_assemble_safety.py` 与 B1 `build_b1_workcopy.py --check`、`PointCloudProvider(..., oxf_gate_source_continuity=False)` 均通过；静态核查确认 `--causal_replay_dir` 开启时 `train_slam.py` 仅存在唯一 `CameraProvider(`/`PointCloudProvider(` 构造点且队列唯一绑定 `CausalReplayBridge`。

---

## 4. `1x / 360 s` 启动—运行—保存预算拆解与 B1-R1 候选配置

脚本 [`analyze_b1_budget.py`](../../cross_dataset/oxford_spires/oxf_full_b1/analyze_b1_budget.py) 实测了当前宿主 `gs_env` 启动与 FIX `10,468` 事件索引耗时，并结合历史 GPU 运行 [`20261117T_oxf_entry_compensation1`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/phase_ledger.json) 在 RTX 3060 上的实际里程碑给出严格拆解（[`b1_budget_breakdown.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_budget_breakdown.json)）：

| 阶段 | 实测 / 历史参考依据 | 估算范围 (s) | 说明 |
|---|---|---|---|
| **1. Python / Torch / ROS 导入与 YAML 初始化** | 本机 `gs_env` 3 次子进程实测（`1.615–1.623 s`，热缓存） | `1.62` (热) ～ `3.2+` (冷) | `train_slam.py:4490` 历史注记冷盘导入存在 `4–50 s` 波动风险；总墙钟建模固定取实测中位 `1.6152 s` |
| **2. `CausalReplayBridge._load(10,468)`** | 本机 3 次热缓存实测 `6.911–6.990 s`（中位 `6.9484 s`）；此前较冷盘实测 `10.592 s` | `6.95` (热) ～ `10.59` (较冷) | 该值为当前按 `.npz` 逐文件索引的**实测参考，非物理下界** |
| **3. GPU `create_from_pcd` + 首帧 + `mark_ready()`** | 对比 `compensation1` (`launch→READY 6.355 s` 含 `4,043` 事件 `_load ~2.8 s` + 初始化 `~1.6 s`) | `~1.5 – 2.5` | 含 CUDA allocator、首次 `PointCloudProvider._bootstrap` 与 `mark_ready()`；总墙钟建模取居中参考 `2.0 s` |
| **小计：`launch → READY`** | 上述 1–3 项之和（建模基准 `1.6152 + 6.9484/10.592 + 2.0` vs 宽松区间） | **`10.56 – 14.21 s`**（宽松 `10.1 – 16.3 s`） | [`b1_budget_breakdown.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_budget_breakdown.json) 端到端模型精确按 `10.564 – 14.207 s` 计算 |
| **4. `READY →` 内部优化截止与末帧消费** | `360 s` 首帧计划在 **`READY + 416.807294 s`** 释放；replay 末帧（`361.196 s`）在 **`READY + 418.038573 s`** 释放 | **`work_sec = 419.0 s`** | 若设 `deadline_offset_sec = 419.0 s` 且 `stop_margin = 0.5 s`，则停训截断 `C = READY + 418.5 s`（完整覆盖全 `361.2 s` replay） |
| **5. `D` 后 `DRAIN` + Checkpoint + `FlowLedger.close()`** | `compensation1` `[C, D]` 窗口内 `DRAIN 342.822 ms`、`D` 后剩 `0.0008 s` + `ckpt (299 MB) 2.00 s` + `lifecycle 0.14 s` + `FlowLedger.close`（170s 硬截断时已耗时 `>1.31 s`）；360 s 地图与 R4 账本约放大 `2–3×` | **`4.5 – 9.5 s`** | 按 `terminal_checkpoint`（`2–5 s`）与 `FlowLedger.close()`（`2–4 s`）保守合算 |
| **端到端总墙钟 (`launch → exit 0`)** | `10.564 + 419.0 + 4.5` vs `14.207 + 419.0 + 9.5` | **`434.06 – 442.71 s`** | — |

### 4.1 预算评估结论与候选配置包（仅草案，未批准/未跑 GPU）

- **原 `420 s` 预算**：**不可行（净缺口至少 `-14.1 s`）**。
- **`450 s + 180 s = 630 s` 候选预算**：在**页缓存已预热**且 `ckpt + FlowLedger.close()` 在 `<= 10 s` 内完成时，端到端预计 **`434.1–442.7 s <= 450 s`**，可行但仅留 **`7.3–15.9 s` 极窄余量**；若出现冷盘 `torch`/`.npz` 加载延迟（> 18 s）或 `360 s` 终端 checkpoint > 700 MB 写盘/R4 SQLite 读取偏慢，仍存在命中 `--hard-sec 450` 被强杀并浪费唯一 GPU 机会的风险。
- **`480 s + 180 s = 660 s` 缓冲建议**：在不改变 `speed=1.0`、源事件序、`360 s` 源窗口及内部 `work_sec = 419.0 s` 的前提下，仅把外部 `guard --hard-sec`（launch 硬限）放宽为 `480 s`（即 `37.3–45.9 s` 安全缓冲），可显著降低冷启动/写盘波动导致的意外 `exit 124` 风险。
- **已就绪 `B1-R1` 候选配置草案（经校验零 `140/160/170` 残留、`expected_r3_wall_budget_sec == 419.0`）**：
  - [`release_plan_candidate.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/release_plan_candidate.json)
  - [`r3_manifest_candidate.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/r3_manifest_candidate.json)

---

## 5. 给 Planner 的交接清单（GPU 放行仍待审批）

1. **FIX 全窗 replay (`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`) 无需重跑**，`6,725` 关键帧图像与 `3,743` 点云采色来源已实现 **100% 全量 bag 物理认证**。
2. **B1 工作副本（[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)）已消除全部已知 CPU 隔离与旁路风险**，实际启动时必须同时显式传入 `--causal_replay_dir`、`--oxford_split_manifest`、`--oxf_gate_source_continuity`、`--tmr_release_plan` 与 `--tmr_r3_manifest`。
3. **GPU 期持续审计不替代项**：实际 B1-R1 GPU 阶段仍需按 [`oxf_full_b1_prereg.md`](oxf_full_b1_prereg.md) 持续记录 `FlowLedger`（`--tmr_r4_dir`）、`A3/A6` 观测账本与 `frame_identity_probe.jsonl`，并在训练后用实际梯度相机执行 train-only Sim3/TLS 配准与独立 `<= 180 s` 评测。
4. **待 Planner 拍板与用户审批**：选定 **`B1-R1` 训练硬墙钟上限（`450 + 180 = 630 s` 紧余量方案 或 `480 + 180 = 660 s` 安全缓冲方案，均 `<= 2` 触 CUDA 阶段、失败不自动补跑）** 后方可执行 GPU。
