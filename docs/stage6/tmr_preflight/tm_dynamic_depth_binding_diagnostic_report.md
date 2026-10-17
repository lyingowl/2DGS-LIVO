# DEPTH-D：动态深度全零的定点诊断与最小修复

日期：2026-10-21  
范围：仅本轮 M2V 的日志/配置、相机深度绑定与投影接点。未启动 GPU/ROS 重放，未改 plan/review/旧 raw，未推进四跑/新检测算法。  
输入：`output/s6/tmr_preflight/m2v_run/attempts/attempt_20261021T023807Z/on_s0/`、`attempt_20261021T023527Z/off_s0/`，冻结 bag `output/s6_iso/derived_w1.bag`，`config/pinhole_m3dgr.yaml`。

## 1. 结论

**根因已确认：LiDAR 深度绑定把“接收墙钟”当成“点云源时钟”去查表，0.1 s 门限因此对每一帧都失败。** 不是没有点云、不是点云未入缓存、不是投影/坐标错误，也不是线程竞争。

- M2V 两臂都显式使用 `time_alignment_mode=recv`（`slam_cfg.json:278`）。`ros_bridge.sync_callback` 在该模式下把关键帧调度时间设为 `recv_ts = rospy.Time.now()`（`ros_bridge.py:324-325`）。
- 点云缓存却按消息头时间入表：`pc_callback` 的 `ts = header.stamp`（`ros_bridge.py:455`），`get_lidar_depth_with_metadata` 用 `abs(cloud_ts - query_ts)` 算 dt（`ros_bridge.py:585-592`）。
- 旧 `CameraProvider` 把 `kf['ts']`（recv 墙钟）直接传给该查询（修改前 `scene/__init__.py` 的绑定块）。于是 `dt = 2026 年墙钟 − 2024 年 bag 头`，ON/OFF 两臂的最小 dt 分别约 **60,113,060.30 s** 与 **60,112,900.04 s**，远超 0.1 s。
- 结果：`cam.lidar_depth=None` → `lidar_depth` 分支整体跳过 → `depth_detection_valid_pixels=0` → `dynamic_candidate_points=0` → 体素永不更新。训练里的 `lidar_depth_loss` 也一直是 0。

**最小修复**：只在 `recv` 模式下改用**源时间 `header_ts`** 查 LiDAR 缓存，保留 0.1 s 门限和所有阈值/开关；`recv_ts` 与 `lidar_query_ts` 分开记录，不把接收时间说成物理同步。修改见 `scene/__init__.py:100-124, 191-192, 599-600`。

**CPU 定点复验通过**：同一冻结 bag 的 3 个抽样帧，源时钟 dt 为 0.010–0.020 s，前向相机点可生成 381–1689 个有效投影像素，深度范围 1.28–11.37 m；越时限、相机后方、被更近点遮挡的点不会成为有效对应。**没有运行 GPU，不能把本 CPU 修复等同于真实动态体素通过。**

**F1 证据补正（2026-10-21）**：旧 `evidence/cpu_test_new.log`（rc=0）并非无设备 CPU 运行；它在有效匹配路径实际调用了 `ros_bridge.py:601` 的硬编码 `.cuda()`，只能称为“GPU tensor 微检查（无 rasterizer/训练/ROS）”。本次保留旧记录，另在测试内用局部 context 将 `torch.Tensor.cuda` 替换为返回自身、`finally` 恢复，并以 `CUDA_VISIBLE_DEVICES=""` 重录新结果（`cpu_test_new_nodevice.log/.rc`，rc=0，4 行全过）。旧测试在同样无设备环境下失败于同一 `.cuda()`（`cpu_test_new_before_f1_nodevice.log/.rc`，rc=1）。新无设备结果与旧 GPU 微检查分开登记，不追认旧测试为 CPU。

## 2. 证据

### 2.1 两臂帧级 probe：356/359 帧全部未绑定

`frame_identity_probe.jsonl` 的 `frame` 记录直接给出“帧→绑定→dt”：

| 臂 | 帧数 | `lidar_depth_bound=true` | `lidar_depth_dt` 最小/最大 (s) | `time_mode` |
|---|---:|---:|---|---|
| ON `on_s0` | 356 | **0** | 60,113,060.3029 / 60,113,060.7029 | recv |
| OFF `off_s0` | 359 | **0** | 60,112,900.0432 / 60,112,901.0455 | recv |

ON 第 0 帧：`ts=1792550290.1664016`（= `recv_ts`），`header_ts=1732437229.8434126`，`lidar_depth_dt=60113060.30287123`，`lidar_depth_bound=false`。  
`ts − header_ts` 的 356 帧范围为 **60,113,060.3230–60,113,060.8086 s**，与 bag 源时间到运行墙钟的 epoch 差一致。

### 2.2 loss_log：零链路与 48.6% mask 同时存在

`on_s0/model/loss_log.csv` 共 114 行：

| 列 | 值 |
|---|---|
| `lidar_valid_pixels` | 0（全部行） |
| `depth_detection_valid_pixels` | 0 |
| `dynamic_candidate_points` | 0 |
| `confirmed_dynamic_voxels` | 0 |
| `voxel_update_total` | 0 |
| `lidar_depth_loss` | 0 |
| `lidar_depth_dt` | 均值 60,113,060.5211 s；最小/最大 60,113,060.4268 / 60,113,060.6783 |
| `dynamic_mask_ratio` | 均值 0.4857；最小 0.4056 / 最大 0.5570 |

stderr 中关于 LiDAR 的拒绝告警是节流后的（两臂成功 attempt 各 28 条），例如：

```text
[SLAMDataBridge] No lidar cloud within 0.1s of keyframe
(closest dt=60113060.303s). Skipping depth map.
```

告警本身证明缓存里**有**最近点云，只是时间门限拒绝；不是空缓存。冻结 bag 的 `rosbag info` 也显示 `/cloud_registered` 5859 条、`/rgb_img` 2929 条、时长 146 s，输入侧有持续点云。

### 2.3 不是投影/外参/内参问题

CPU 用同一固定外参（`config/pinhole_m3dgr.yaml` 的 `T_lidar_camera`）、输入内参（320×240：fx=303.8989, fy=303.9176, cx=164.3989, cy=122.7666）和真实点云做 z-buffer 投影：

| 抽样（bag 偏移） | 图像头 (s) | 最近云头 (s) | 源 dt (s) | 云点数 | 相机前方 | 有效投影像素 | 深度 min/median/max (m) |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0 s | 1732437229.8434 | 1732437229.8635 | 0.0201 | 8492 | 5031 | 1689 (2.20%) | 1.277 / 6.424 / 11.366 |
| 60 s | 1732437289.7630 | 1732437289.7730 | 0.0101 | 2328 | 1169 | 381 (0.50%) | 1.518 / 2.234 / 4.008 |
| 120 s | 1732437349.7461 | 1732437349.7663 | 0.0202 | 7854 | 4963 | 1395 (1.82%) | 1.499 / 5.585 / 8.437 |

因此坐标/内参/外参能产生合理的稀疏 LiDAR 深度；失败点在绑定查询的时间戳。

## 3. 具体断点与值（帧 0）

| 阶段 | 修复前 | 修复后（CPU 可验证部分） |
|---|---|---|
| 帧源时间 | `header_ts=1732437229.8434`，`recv_ts=1792550290.1664` | 不变；两者分开保留 |
| 绑定查询 | `query_ts=recv=1792550290.1664` | `query_ts=header=1732437229.8434` |
| 最近点云 | `cloud_ts=1732437229.8635`（缓存非空） | 同 |
| 时间门限 | `dt=60,113,060.3029 > 0.1` → **拒** | `dt=0.0201 ≤ 0.1` → **过** |
| 相机深度 | `cam.lidar_depth=None`；`lidar_valid_pixels=0` | 投影出 1689 个有效像素（该帧）；`lidar_depth_dt/cloud_ts` 可写入 |
| depth mask | 分支条件含 `lidar_depth is not None`（`train_slam.py:3784`），整体跳过 | 分支可进入；`depth_detection_valid_pixels` 取决于渲染 alpha 与 `|render−lidar|>0.3` |
| 3D 候选 | 0（`train_slam.py:3825` 未执行） | `AND mask ∩ 有效深度`；需 GPU 渲染后才知真实值 |
| 体素 | 0 | 还需 ≥3 个不同源时刻、跨度 ≥0.05 s；CPU 不能断言 |

这里的“修复后可进入”不等于“已产生候选/体素”：候选和体素需要真实渲染深度、alpha、动态残差，而本轮没有 GPU。

## 4. 为什么 `dynamic_mask_fuse=and` 仍有约 48.6% mask

关键在**分支是否执行**，而不是 AND 的语义：

1. 残差 mask 先由 `_build_residual_dynamic_mask` 生成：阈值取残差 `dynamic_mask_quantile=0.7` 分位，`dynamic_mask_abs_threshold=0.0`，再做 `dynamic_mask_dilate=5`（`train_slam.py:336-356`）。因此**膨胀前就按构造选出约 (1−0.7)=30% 的高残差像素（并列值时略少）**，与“真实动态比例”无关。
2. 只有 `lidar_depth is not None and lidar_depth_dt <= 0.1` 时，才构造 `depth_dynamic_mask` 并执行 AND（`train_slam.py:3784-3807`）。M2V 中该条件恒假，AND **根本没有执行**，`dynamic_mask` 保持为残差 mask；随后只更新 ratio（`train_slam.py:3807` 不执行，保留 3779 的值）。
3. 观测到的 0.4056–0.5570（均值 0.4857）应描述为“0.7 分位选择加 5×5 膨胀后的空间扩张”；本次没有单独测量膨胀贡献的精确份额，不能把 0.4857 当作可精确归因的膨胀/动态数值。代码里没有任何“真实动态比例”测量能支持 48.6%。
4. CPU 测试进一步排除了“AND 后恰好 48.6%”的解释：当深度全部无效时，`depth_dynamic_mask` 全 False，真正的 AND 结果为 0；所以 48.6% 只能是深度分支被跳过后留下的残差 mask。

## 5. 最小修复

修改文件：`scene/__init__.py`（仅此一个源文件）；新增测试 `scripts/test_dynamic_depth_binding.py`。

- 新增纯函数 `_lidar_query_ts(kf)`（`scene/__init__.py:100-124`）：
  - `time_mode=recv` → 用 `header_ts` 查 LiDAR；
  - `time_mode=header` → 保持原 `ts`（本就等于 header）；
  - `time_mode=offset` → 保持 `header+time_offset_sec` 的既有语义，不擅自丢弃显式修正；
  - 无可用 header → 回退 `ts`，不造时间戳。
- 绑定调用改用该源时间（`scene/__init__.py:599-600`），`get_lidar_provenance` 用同一时间。
- 在相机上分别保留：`cam.ts`（调度时钟，recv 模式下是接收时间）、`cam.recv_ts`、`cam.header_ts`、`cam.lidar_query_ts`、`cam.lidar_cloud_ts`（`scene/__init__.py:191-192` 及绑定块）。
- **未改**：`lidar_depth_max_dt=0.1`、`dynamic_depth_abs_threshold=0.3`、`dynamic_mask_quantile=0.7`、`dynamic_mask_fuse=and`、`dynamic_mask_from_depth/residual`、`use_lidar_depth_loss`、`prune_dynamic_gaussians`、`exclude_dynamic_from_rgb_loss`；没有倒填 stamp、没有扩大 dt。

## 6. CPU 定点复验（F1 后：真实无设备运行）

新增 `scripts/test_dynamic_depth_binding.py`，3 组检查全部通过：

```text
source-clock query test passed
time-gate + projection test passed (CPU tensor harness)
AND-fuse / quantile-mask test passed
dynamic depth binding CPU tests passed
```

**运行方式与证据分层。** 测试仍直接调用生产函数 `get_lidar_depth_with_metadata`，但只在测试作用域内把 `torch.Tensor.cuda` 替换为返回自身，并在 `finally` 恢复；这不是另写一个 helper，生产代码和 `.cuda()` 行为均未改。实际命令：

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
  scripts/test_dynamic_depth_binding.py
# rc=0 -> evidence/cpu_test_new_nodevice.log/.rc
```

同一条测试在 F1 修改前、同样无设备环境下失败于 `ros_bridge.py:601` 的 `.cuda()`（`RuntimeError: No CUDA GPUs are available`），日志为 `evidence/cpu_test_new_before_f1_nodevice.log/.rc`（rc=1）。因此旧 `evidence/cpu_test_new.log/.rc`（rc=0）保留为**GPU tensor-only 微检查**（无 rasterizer/训练/ROS），不作为无设备 CPU 证据；本次不追认旧记录。新无设备结果 rc=0，且断言 `depth.device.type == 'cpu'`，证明该次运行确实没有 CUDA 设备。

覆盖：

- **源时钟选择**：M2V 的 recv/header 组合返回 header；header/offset 语义保持不变。
- **门限**：源 dt=0.05 s 通过；dt=0.11 s 返回 `None` 且保留 dt；用 recv 墙钟查询返回 `None`、dt>6e7；同一帧改用 header 查询通过。
- **投影**：`project_lidar_to_depth` 的近点 z-buffer 胜出；相机后方与画面外点被排除；空点云返回全 `inf`。
- **AND 解释**：0.7 分位无膨胀时 mask≈0.30；深度全无效时真正 AND=0。

对 M2V ON 的全部 356 条帧 probe 重放新 helper：356/356 返回 `header_ts`；旧 query 的 `lidar_depth_dt` 356/356 大于 0.1 s（`evidence/frame_query_recheck.json`）。边界不变：CPU 通过只证明源时钟选择/门限/投影接口与 AND 解释，不证明真实渲染深度一致性、动态候选或体素确认。

既有 `scripts/test_depth_projection.py` 也复跑通过（z-buffer/空云/同像素遮挡）。相邻输入/相机路径的 `test_cameras_extent_bootstrap.py`、`test_replay_train_test_split.py`、`test_recorder_manifest_dedup.py` 均 rc=0。

## 7. 对 M3 / N5 基线的影响

- 这是**共享输入接线修复**：M2V 两臂的 `time_alignment_mode=recv` 配置相同，因此必须把修复后的 `scene/__init__.py` 同时用于 ctl 与 N5 两臂；只修一臂会把“时钟错配”当成臂间差异。
- 修复会同时恢复此前被静默关闭的 `lidar_depth_loss`（M2V 的 `use_lidar_depth_loss=true`、权重 0.1/0.05，但实测 loss 恒 0），并让 `dynamic_mask_from_depth` 分支真正有机会执行。也就是说 **M3 的训练输入与 ON 臂的动态链路都会相对 M2V 改变**，不能把 M2V 的绝对数值直接续用；两臂必须共用同一份修复和同一组检测阈值。
- 建议在两臂配置中显式固定并记录：`lidar_depth_max_dt=0.1`、`dynamic_mask_from_depth=true`、`dynamic_mask_from_residual=true`、`dynamic_mask_fuse=and`、`dynamic_depth_abs_threshold=0.3`、`dynamic_depth_min_alpha=0.5`、`dynamic_voxel_min_hits=3`、`dynamic_voxel_min_observation_span_sec=0.05`、`dynamic_voxel_max_age_sec=0.5`、`use_lidar_depth_loss`（两臂一致）。若 M3 要与 M2V 严格比较预算/质量，需要在预注册中明确“M2V 是 pre-fix 输入接线，深度 loss 实际为 0”，不能回填。
- 不回填 M2V 实测；不声称本修复已让真实体素通过。

### 7.1 下游同类时钟门（本次未改，GPU 确认前必须决定）

同一“源时间 vs 接收墙钟”问题还存在于 ROS 发布侧，但它**不解释**本轮 `lidar_valid_pixels`/候选/体素为零：

- 体素确认用 `dynamic_voxel_map.confirmed(voxel_now_ts)` 计算 `confirmed_dynamic_voxels`（`train_slam.py:4252`），这一步只用 LiDAR 源时间，和发布门无关。
- 发布门随后把 `voxel_now_ts`（LiDAR 源时间，2024）与 `frontend_now_ts = rospy.Time.now()`（在线路径；本 run 的 ROS 日志时间是 2026 墙钟）比较（`train_slam.py:4256-4263`）。一旦体素非空，`source_to_publish_latency_sec` 会是约 6×10^7 s，`frontend_clock_safe=False`，只发布空清云。
- 本任务不改它：它不是本轮零链路的成因，且属于第二个时间门；在未做真实运行前改它容易变成“为了让发布通过而调门限”。GPU 确认前应二选一并在方案中写明：(a) 让 `/use_sim_time=true` 且有 `/clock`，使 `rospy.Time.now()` 与 bag 源时间同域；或 (b) 把发布门改成源时间对源时间并加独立测试。无论哪种，0.1 s 门限本身保持不变。

## 8. 仍需 GPU 确认的一次方案（未运行）

若要确认真实链路，建议**一次**短程、单臂、固定输入的审核方案，而不是重做四跑：

1. 固定同一 bag SHA256、identity、seed 0、`ready + 139.869257 s` 预算；`time_alignment_mode=recv` 保持不变。
2. 只跑一臂（ON 或 ctl），启用现有 `dynamic_mask_from_depth/residual=true`、`fuse=and`、`publish_dynamic_voxels=true`；不新增检测算法、不改阈值。
3. 验收列：`lidar_valid_pixels>0`、`depth_detection_valid_pixels>0`、`dynamic_candidate_points>0`；同时 `lidar_query_ts` 与 `lidar_cloud_ts` 的差 ≤0.1 s，且 `lidar_query_ts` 等于该帧 `header_ts`，`recv_ts` 单独保留。
4. `confirmed_dynamic_voxels` 可能仍为 0（取决于真实运动、≥3 次不同源时刻和 0.05 s 跨度），因此**不能**把 voxel=0 直接判为绑定失败；绑定验收看前三列与时间字段。
5. 若 `confirmed_dynamic_voxels>0` 但 `/slam_2dgs/dynamic_voxels` 为空，先查 §7.1 的发布侧时钟门，不要回退本修复或扩大 0.1 s。
6. 结束时只记录该臂的日志/配置，不派生新检测算法或四跑。

## 9. 未确认项

- 真实渲染深度与 LiDAR 投影深度的逐像素一致性、`rend_alpha>0.5` 的有效比例：CPU 无渲染，未测。
- 真实动态候选/体素确认：CPU 未测；本修复只保证绑定和投影接口可用。
- `time_alignment_mode=offset` 且 `time_offset_sec≠0` 的 LiDAR 匹配语义：M2V 未使用，保持旧 `ts` 行为，未做实机验证。
- 外部前端是否消费 `/slam_2dgs/dynamic_voxels`：仍属既有未确认项，本任务未扩展。

## 10. 产物

目录：`output/s6/tmr_preflight/dynamic_depth_diagnostic/`

| 文件 | 内容 |
|---|---|
| `before/scene__init__.py` | 修改前 dirty 基线（SHA256 `eda74a0c…07cc`） |
| `increment.patch` | 相对该基线的增量 patch，含新增测试；已用临时目录 `patch -p1` 验证可应用并复现当前文件 |
| `evidence/m2v_zero_chain_summary.json` | 两臂帧 probe、loss_log、stderr 统计 |
| `evidence/trace_frame0.json` | 帧 0 的“帧→绑定云/时间→像素→候选”断点值 |
| `evidence/frame_query_recheck.json` | 356 条帧 probe 重放新 helper 的结果 |
| `evidence/real_bag_projection.json` | 3 个真实 bag 抽样帧的投影结果 |
| `evidence/real_bag_samples.npz` | 上述 3 帧的点云/位姿/时间小样本（非整 bag） |
| `evidence/provenance.md` | 证据来源：bag/run 路径、抽样与投影方法、测试命令 |
| `evidence/cpu_test_new.log` / `.rc` | **旧**测试输出，rc=0；保留但改标为 GPU tensor-only 微检查，不能作为无设备 CPU 证据 |
| `evidence/cpu_test_new_nodevice.log` / `.rc` | F1 后无设备 CPU harness 输出，rc=0；`CUDA_VISIBLE_DEVICES=""` |
| `evidence/cpu_test_new_before_f1_nodevice.log` / `.rc` | F1 前同一测试在无设备环境下的负向复现，rc=1，失败于 `ros_bridge.py:601` |
| `evidence/cpu_test_existing_projection.log` / `.rc` | 既有投影测试复跑，rc=0 |
| `evidence/test_cameras_extent_bootstrap.log` 等 3 个相邻回归日志 | 均 rc=0 |
| `f1_cpu_evidence/before/` | F1 修改前的 test/patch/report/provenance/manifest/log/rc 副本及 SHA256SUMS |
| `delivery_manifest.json` | 本任务产物与源文件 hash |

代码差异：`scene/__init__.py` 修改前后 SHA256，以及新增 `scripts/test_dynamic_depth_binding.py` 的 hash，见 `delivery_manifest.json`。
