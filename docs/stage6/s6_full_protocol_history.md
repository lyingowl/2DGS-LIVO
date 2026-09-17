# 阶段 6（E-S6）协议历史与代码交付记录

**来源**：plan.md §12「阶段 6：ROS 发布闭环（E-S6，预注册）」（Planner commit `8a9df88`，2026-09-15 冻结）
**状态**：T-S6-0 / T-S6-1 代码已交付并通过最小可行性测试；T-S6-3 待用户在有 FAST-LIVO2 的环境执行；
T-S6-4 原始数据回传后由 agent 出 `docs/stage6/s6_analysis.md`。**H6 未判定**。

## 1. 本阶段假设与验收（摘自 plan §12）

- **H6**：在 RTX 3060 6 GB 上，以 S0.1 实测派生频率（RGB ~20 Hz / pose ~20 Hz / cloud ~40 Hz）为输入，
  主循环吞吐 ≥30 FPS、动态体素更新 ~10 Hz，四个发布者（`/slam_2dgs/render`、`/render_gt`、
  `/lidar_overlay`、`/dynamic_voxels`）可在真实 ROS 时钟、`camera_init` 坐标系与真实负载下被消费，
  时间戳/帧 ID/TF 链路可溯源。
- **四项独立门槛**：① 主循环 FPS ≥30（≥60 s 稳定窗）；② 动态更新频率 8--12 Hz（≥60 s 中位数）；
  ③ 四发布者可消费（`rostopic hz`>0、时间戳单调、`dynamic_voxels.frame_id=camera_init`、rviz 正常）；
  ④ 显存峰值 <5.8 GB。可重复性：同一 bag 重复 2 次，四项波动 <10%。

## 2. T-S6-0：主循环 FPS 计数器（已交付）

**改动**（`train_slam.py`，不改变训练数值路径）：

- 新增 `MainLoopRateTracker`（滚动窗口事件率）：每次完成的训练循环迭代记录
  `(monotonic_ts, iter_total_sec, data_wait_sec, points)`，`snapshot()` 返回
  `fps`（窗口内事件率）、`n_iters`、`iter_ms_mean`、`data_wait_ms_mean`、`points_last`。
- 新参数：`--fps_log_interval_sec`（默认 5.0，0 关闭周期日志）、`--fps_window_sec`（默认 5.0）、
  `--fps_log_path`（默认 `fps_log.csv`，相对路径写在 `model_path` 下，空串关闭 CSV）。
- 循环末尾（`network_gui` 块之后）`tick()`；每 `fps_log_interval_sec` 输出：
  - `rospy` 日志行 `[FPS] window=... fps=... iters=... iter_ms=... data_wait_ms=... points=... | voxel_...`；
  - TensorBoard 标量 `main_loop/fps`、`main_loop/iter_ms`、`main_loop/data_wait_ms`；
  - `fps_log.csv` 一行（含 T-S6-1 的 voxel 指标，见 §3）。
- 循环退出时输出 `[FPS] final:` 摘要并落最后一行（与上一条周期行去重）。

## 3. T-S6-1：DynamicVoxelMap 更新频率计数器（已交付）

**改动**（`train_slam.py` 的 `DynamicVoxelMap`）：

- `update()` 成功接受一次调用时记录 wall-clock 时间戳（`_rate_window`）并累计 `total_updates`；
  当 `observation_ts` 超过历史最大源时间时额外记录 `_source_rate_window` 并累计
  `total_source_advances`；`ordered=True` 分支的过期 cell 清理累计 `total_expired_removals`。
- 新增 `update_rate_hz(window_sec)`、`source_rate_hz(window_sec)`、`rate_stats(window_sec)`：
  返回 `voxel_update_hz`（`update()` 调用率）、`voxel_source_hz`（源时间前进率）、
  `voxel_expired_total`（累计过期删除 cell 数）、`voxel_cells`（当前 cell 数）。
- 这四个字段写入 `loss_log.csv` 每行，并随 T-S6-0 的周期日志/TensorBoard 输出
  （`dynamic_voxel/update_hz`、`dynamic_voxel/source_hz`、`dynamic_voxel/cells`）。

**与 plan 文字的映射与语义提醒**：

- plan 写"记录 `update()` / `remove_expired_observations()` 调用时间戳"。当前代码**没有**独立
  `remove_expired_observations()` 方法；过期删除内联在 `update()` 的 `ordered=True` 分支
  （`train_slam.py` 中 `stale = [...]` 段）。T-S6-1 以 `voxel_expired_total` 计数该内联清理，
  未新增独立方法（避免改动体素逻辑）。
- **`voxel_update_hz` 是每次训练迭代调用 `update()` 的速率，≈主循环 FPS**；而 plan 门槛②的
  "动态更新频率 ~10 Hz"在物理上更接近 **LiDAR 源时间驱动的更新率**（`voxel_source_hz`）。
  离线 100 步 smoke 实测：`voxel_update_hz`≈45--50 Hz、`voxel_source_hz`≈0--4.8 Hz（unordered
  replay 随机采样源时间）。**Planner 已裁定（§6A.1，2026-09-16）：门槛②正式口径 =
  `voxel_source_hz`；`voxel_update_hz` 只作主循环吞吐交叉检查；8--12 Hz 区间标「待定依据」，
  不得事后截取窗口**。

## 4. 最小可行性测试（已通过）

### 4.1 CPU 单元测试 `scripts/test_s6_metrics.py`

```text
[test_s6] MainLoopRateTracker PASS      # 10 事件/秒合成序列 -> fps=10.00；窗口剪枝
[test_s6] DynamicVoxelMap rate/expiry counters PASS
                                        # fake clock: update 10 Hz/source 10 Hz；
                                        # 过期删除=1；out-of-order 拒绝不计入；
                                        # nan 时间戳拒绝；窗口过期后 rate=0
[test_s6] CLI flags PASS                # --fps_log_interval_sec/--fps_window_sec/--fps_log_path
[test_s6] ALL PASS
```

### 4.2 离线 replay 端到端 smoke（100 步 + 60 步，`/tmp/opencode/s6_smoke*`）

- `[FPS]` 周期日志与 `fps_log.csv` 正常产出（含 `fps/iter_ms/data_wait_ms/voxel_*` 字段）；
  `loss_log.csv` 新增 4 列有数值；`Training complete.` 正常退出；无 NaN/崩溃。
- 100 步带 `--dynamic_mask_from_residual --dynamic_mask_from_depth` 时：
  `voxel_update_hz`≈45--50、`voxel_source_hz`≈0--4.8、`voxel_cells` 增长至 10 358、无过期删除
  （unordered replay 不清理 stale）。
- 60 步不带动态门控时 `voxel_cells=0`（无候选点→不调用 update）——**证明 T-S6-3 若不传动态门控
  开关，T-S6-1 指标会恒为 0**，见 §5 协议缺口。

## 5. 发现的协议缺口（已由 Planner §6A.2 逐项确认）

1. **T-S6-3 命令缺少动态门控开关**：plan §12 的三终端命令只传
   `--dynamic_voxel_frame_id camera_init --publish_dynamic_voxels`，未传
   `--dynamic_mask_from_residual/--dynamic_mask_from_depth`，此时 `dynamic_mask` 恒为 None，
  `dynamic_voxel_map.update()` 从不被调用（smoke 实测 `voxel_cells=0`），门槛②必然为 0。
   **建议**：在线命令补 `--dynamic_mask_from_residual --dynamic_mask_from_depth
  --dynamic_mask_fuse and`（runbook 已按此给出，标注为待确认修订）。
2. **bag 文件名**：plan 写 `dynamic01_2026.bag`；S0.1 provenance 与实际磁盘文件为
   `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`。runbook 按实际路径
   执行并登记该差异。
3. **三终端流程缺 FAST-LIVO2 节点**：`train_slam.py` 订阅的是 FAST-LIVO2 派生话题
   `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`，直接 `rosbag play Dynamic01.bag` 不会
   产生这些话题。S0.1 的正确链路是 `roslaunch fast_livo mapping_m3dgr_mid360.launch` +
   `rosbag play`。runbook 给出 5 终端流程（roscore / FAST-LIVO2 / rosbag / train_slam / 监控）。
4. **`--clock` 与 `use_sim_time`**：S0.1 实测 `--clock` 被忽略（FAST-LIVO2 与录制均未设
   `/use_sim_time`，按 wall-clock 运行）。plan §12 要求"使用 ROS 模拟时钟"。runbook 提供
   sim-time 与 wall-clock 两种变体，要求用户记录实际使用模式；若 FAST-LIVO2 在 sim-time 下
   不可用，按 wall-clock 执行并把该偏差登记为"无结论风险"。
5. **重复 2 次**：门槛含"同一 bag 重复实验 2 次、四项波动 <10%"，但产物路径只列 run001。
   runbook 已要求 run001/run002 两次并分别保存原始数据。

## 6. 下一步（用户执行 T-S6-3 → agent T-S6-4 分析）

- 运行手册：`docs/stage6/s6_runbook_t_s6_3.md`（5 终端流程、监控命令、记录清单）。
- 原始数据模板：`docs/stage6/s6_run001_raw_results/README.md`（run002 同构）。
- 用户回传后 agent 产出 `docs/stage6/s6_analysis.md`，按 §12 门槛给出通过/失败/无结论。

## 6A. Planner 裁定（2026-09-16，响应 review.md §AV）

review.md §AV 审查了本阶段 `a58beec` 交付，结论为：T-S6-0/T-S6-1 代码与最小单元测试**通过**，
离线 smoke 仅支持"指标链路可运行"；T-S6-3/T-S6-4 未完成，**H6 保持无结论**，不得激活阶段 7。
Planner 已按该结论修订 `plan.md` §12，并冻结门槛②口径。以下为裁定要点与依据。

### 6A.1 门槛②「动态更新频率」口径冻结（plan §12.1）

**裁定：门槛②的正式计数口径 = `voxel_source_hz`。**

| 候选口径 | 物理含义 | 裁定 |
|---|---|---|
| `voxel_update_hz`（`train_slam.py:509`） | 每次训练迭代调用 `update()` 的速率，≈主循环 FPS（离线 smoke 44.8–49.9 Hz） | **不得用于门槛②**，仅作主循环吞吐的交叉检查 |
| `voxel_source_hz`（`train_slam.py:515`） | 被接受且刷新历史最大源时间戳的前进速率（离线 smoke 0–4.8 Hz） | **本阶段门槛②口径** |
| 发布/确认 cadence（`train_slam.py:2675-2676`） | `iteration % publish_interval == 0`，按迭代计数节流，无时间基准 | 不采用；当前**无计数器**，补计数器会引入新的未验证代码路径 |
| `voxel_expired_total`（`train_slam.py:595`） | 过期删除**累计**数（内联在 `update()` 的 ordered 分支） | 删除频率单列报告，**本阶段不设阈值**（§4 无依据） |

选择 `voxel_source_hz` 的理由：它对应 S0.1 已实测的**源时间驱动**事件，与"更新"语义最接近，且与主循环
FPS 解耦，能真实反映输入速率受限。用逐迭代的 `voxel_update_hz` 去对 8–12 Hz 判据在物理上无意义。

**8–12 Hz 区间本身标为「待定依据」**：`docs/metrics_protocol.md §4` 只写「动态体素更新与地图删除的
更新频率（约 10 Hz）」，**未定义"更新"指哪次调用，也未给出 10 Hz 的推导依据**。按 plan §0 溯源规则，
该阈值目前不可写入 `docs/paper_evidence.md`。本次实验的用途是判定该区间**能否被本平台达成**，
据此再决定保持、重新推导或判无结论。**不得反向截取 60 秒窗口使中位数落入区间。**

### 6A.2 修正确认（原 §5 五项缺口）

1. **动态门控**：**同意修订**。在线命令必须含
   `--dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and`，
   否则 `dynamic_mask` 恒为 None、`update()` 从不被调用、门槛②必为 0。
2. **bag 文件名**：**同意修订**。以
   `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag` 为准；
   plan 原写的 `dynamic01_2026.bag` 已作废。
3. **五终端流程**：**同意修订**。必须同时启动
   `roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false`，否则三个派生话题不存在。
4. **`--clock` / `use_sim_time`**：**保留为待观测项**。S0.1 实测 `--clock` 输出被忽略（wall-clock 运行）。
   用户须在 `run_notes.md` 记录实际变体及各自 `/use_sim_time`，否则门槛③的时钟结论不可归因。
5. **重复 2 次**：**同意**。run001/run002 分别入 `s6_run001_raw_results/`、`s6_run002_raw_results/`。

### 6A.3 新增登记：两项在线观测缺口（不修代码，待实测定性）

1. **在线 `observation_ts` 来源与代码注释不符**。`train_slam.py:2332` 处注释称
   「Dynamic voxels use the LiDAR sensor clock」，但已核实 `lidar_cloud_ts` **仅离线赋值**
   （`replay_bridge.py:249`，全仓唯一赋值点）；在线路径 `scene/__init__.py:335-355` 经
   `get_lidar_depth_at()` 绑定深度，该函数丢弃 `cloud_ts`，只写 `cam.lidar_depth` /
   `cam.lidar_depth_dt`，**从不设置 `cam.lidar_cloud_ts`**。故在线时 `observation_ts`
   静默回落到 RGB `header_ts`（`ros_bridge.py:134/174`，~20.0 Hz）。
   **后果**：在线 `voxel_source_hz` 理论上界约 20 Hz（而非 `/cloud_registered` 的 40 Hz），
   8–12 Hz 门槛将要求丢弃约 40–60% 的帧。**不得由 agent 自行判为缺陷或自行修复。**
2. **发布路径时钟混用**。`train_slam.py:2668` 的 `frontend_now_ts` 在线取
   `rospy.Time.now().to_sec()`，而 `2677` 的 `stamp` 在 `dynamic_voxel_frontend_safe` 为真时取
   `voxel_now_ts`（源时钟）；两者仅在共享同一 epoch 时自洽。

### 6A.4 门槛④显存口径更正（plan §0 溯源规则）

原 plan §12 写「显存峰值 <5.8 GB，依据 docs/metrics_protocol.md §4」——**该数值在项目任何文档中
均无依据**；`metrics_protocol.md §4` 只规定硬件基准为 RTX 3060 6 GB，未给出余量数值。
已改为「**全程不 OOM + 回传 `gpu_mem.csv` 实测峰值**」，并附可追溯基线：

| 来源 | 实测峰值显存 |
|---|---|
| `docs/stage1/s1_1_r2_summary_20260831.md:48` | 1159–1373 MiB（8/8 训练无 OOM/NaN/中断） |
| `docs/stage1/t5_baseline_report.md` §4（W-C/W-D 各 seed） | 1159–1315 MiB |

这两处是本项目**仅有**的显存实测记录（均为**离线**训练，非在线 ROS 闭环）。阶段 6 实测峰值若显著
高于 1.37 GB，须在 `s6_analysis.md` 中归因（LiDAR depth 绑定、动态体素、ROS 发布缓冲等），
但**不设硬性上限**——任何上限需先有可追溯依据。

**账本影响：无。** `docs/paper_evidence.md` 从未写入 5.8 GB，也从未把阶段 6 记为通过，无需撤回。

### 6A.5 原 §3 T-S6-1 描述更正

原 plan §12 与本文档早期文本提到 `remove_expired_observations()` 方法——**代码中不存在该方法**。
过期清理内联在 `update()` 的 `ordered=True` 分支（`train_slam.py:591-595` 的 `stale = [...]` 段），
以 `total_expired_removals` 累加并暴露为 `voxel_expired_total`。删除**速率**须由相邻记录差分求得。

### 6A.6 当前状态

**阶段 6 未通过；H6 进行中 / 无结论；阶段 7 不得激活。**
`docs/stage6/s6_run001_raw_results/` 与 `s6_run002_raw_results/` 目前**仅有 README 模板**，
`docs/stage6/s6_analysis.md` **不存在**。四项门槛全部未验收。
唯一允许的下一步：用户在真实 FAST-LIVO2 / ROS 时钟 / RTX 3060 环境执行 run001 + run002，
按运行手册 §2 九项清单回传原始产物。

## 6B. T-S6-3 执行前置补强（agent，2026-09-16）

为满足 plan §12 对 provenance 的要求（FAST-LIVO2 HEAD+dirty、`/use_sim_time` 实际取值、
`calib_yaml` 路径核实），本轮补强了运行手册与回传模板：

1. **标定路径疑点已核实**：本仓库 `config/pinhole_m3dgr.yaml` 与 FAST-LIVO2
   `config/camera_pinhole_m3dgr.yaml` 的内参值完全一致（fx=607.79772949218、
   fy=607.83526613281、cx=328.79772949218、cy=245.53321838378，640×480；FAST-LIVO2 侧带
   `scale: 0.5`），是同一相机的两种文件写法。**残余风险降级**：仍需以 run 的 `slam_cfg.json`
   落盘有效内参为准记录，但"两个文件是否同一标定"不再是未决疑点。
2. **运行手册新增 provenance 采集命令**（终端 A/B 附加）：`fastlivo2_git.txt`（HEAD + dirty 前
   30 行）、`ros_params.yaml`（`rosparam dump`）、`ros_graph.txt`（`/use_sim_time`、`rosnode list`、
   `rostopic list`）、`tf_check.txt`（`/tf` 片段 + `view_frames`）。
3. **测量窗口预注册**：T0 = 日志 `Data flowing. Starting training loop.`；稳定 10 s 后记录稳态
   起点 T1（**Unix epoch 秒**）；从 T1 连续采集 ≥90 s；分析窗口固定为 T1 起第一个 ≥60 s，
   **不得回看挑选**；run001/run002 窗口长度与时钟变体必须一致。
4. **回传模板新增 provenance 附加文件**，并明确：缺失时相关结论只能记"无结论/不可归因"。

## 6C. T-S6-4 预注册分析程序（数据回传前冻结）

以下计算方式在 run001/run002 数据回传前冻结，分析时不得更改：

| 门槛 | 数据源 | 计算 | 判定 |
|------|--------|------|------|
| ① 主循环 FPS | `fps_log.csv` | 取 `wall_time ∈ [T1, T1+60s]` 的行，`fps` 中位数；同时报告窗口内 `iter_ms_mean`、`data_wait_ms_mean` 中位数 | ≥30 → 达标；否则未达标 |
| ② 动态更新频率 | `fps_log.csv` 的 `voxel_source_hz` 列（plan §12.1 冻结口径；`loss_log.csv` 同名字段作交叉核对） | 同一时间窗口 `[T1, T1+60s]` 内 `voxel_source_hz` 的中位数 | 报告是否落入 8--12 Hz；区间标「待定依据」，不直接判通过 |
| ③ 发布者可消费 | `rostopic_hz.txt`、`stamp_check.txt`、`rviz_screenshot.png` | 四话题 hz>0；`header.stamp` 单调；`dynamic_voxels.header.frame_id == camera_init` | 全部满足 → 达标 |
| ④ 显存 | `gpu_mem.csv` | `memory.used` 峰值；与离线基线 1159--1373 MiB 比较并归因 | 不 OOM → 不判失败；峰值须报告 |
| 删除频率 | `loss_log.csv` | `voxel_expired_total` 相邻差分 | 只报告，不设阈值 |
| 可重复性 | run001 vs run002 | 四项指标（同窗口长度中位数）相对差 | <10% → 可重复；≥10% → 无结论 |

**缺失处理**：任一必交文件缺失或窗口 <60 s，对应门槛记"数据不足/无结论"，不强行判定。
**禁止**：不得事后挑选窗口使门槛②落入区间；不得用 `voxel_update_hz` 替代门槛②；不得用离线
smoke 作为门槛证据。

## 6D. review §AW/§AX 返工修复与重跑（2026-09-17）

按 review §AW（P1 采集流程/计量/源时间链路、P2 判定封闭性/可复现性）与 §AX（gate③ 宽松判定、
停顿遗漏、系统行为限制、在线链路未修复）逐项返工：

| 项 | 修复 | 位置 |
|----|------|------|
| 计量空闲高估 | 速率改为 `events / elapsed`，`elapsed = now - max(start, now-window)`；突发后空闲、长停顿、窗口边界断言 | `train_slam.py` `MainLoopRateTracker.snapshot`、`DynamicVoxelMap._window_rate`；`scripts/test_s6_metrics.py` |
| 长停顿无记录 | 新增后台 `PeriodicMetricsLogger` 线程，按 `--fps_log_interval_sec` 周期落 `fps_log.csv`/日志/TB（含 0 速率行） | `train_slam.py` |
| 独立重算所需字段 | `fps_log.csv`/`loss_log.csv` 增加累计计数、窗口事件数、窗口起止/实际时长、`sample_source` | `train_slam.py` |
| 在线源时间链路 | `_keyframe_to_camera` 设置 `cam.header_ts`；LiDAR 绑定改用 `get_lidar_depth_with_metadata` 并写 `cam.lidar_cloud_ts`（含真实 `lidar_depth_dt`） | `scene/__init__.py` |
| sim-time 不兼容 | CameraProvider stale 门控在 `/use_sim_time=true` 时用 `rospy.Time.now()`（与消息 stamp 同钟） | `scene/__init__.py` |
| 发布 stamp 倒退风险 | 发布 stamp 单调保护 `max(candidate, last+1e-6)`（valid=源时间 / clear=当前 ROS 时间） | `train_slam.py` |
| gate③ 宽松判定 | 图像/体素 stamp 需 ≥3 样本且严格递增才记 pass，否则 `partial_stamp_evidence_insufficient`；新增窗口覆盖率/停顿与系统行为计数 | `scripts/s6_analyze_runs.py` |
| 采集流程冲突 | 全部监控 T1 同窗并行，逐项记录命令/起止/返回码（`monitor_status.json`）；gpu 采样 `timeout` 限时；bag 在训练节点等待数据后立即启动 | `scripts/s6_run_online.py`、`s6_runbook_t_s6_3.md` |
| provenance 不足 | FAST-LIVO2 完整 diff + 未跟踪配置内容/sha256；GS git 状态；bag sha256；训练节点启动后的 rosparam 快照 | `scripts/s6_run_online.py` |

**重跑**：2026-09-17，run001/run002，**sim 时钟**（`/use_sim_time=true` + `rosbag --clock`，与
plan §12 一致），120 s 窗口、同窗并行监控。结果见 `docs/stage6/s6_analysis.md`：门槛① 14.1/14.4 Hz
（fail）、门槛② `voxel_source_hz` 1.1/1.0 Hz（out_of_band，正式判定 no_conclusion——区间依据待补）、
门槛③ 通过（10/10 stamp 严格递增）、门槛④ 不 OOM（2197/2145 MiB）；在线链路修复生效
（`dropped_invalid_ts=0`、`voxel_cells` 576/643），但发布前门限 0.1 s 仍使 `dynamic_voxels` 为空
（latency 中位 ~1.5 s）。**H6 未通过，阶段 6 由 Planner 裁定。**

## 6E. Planner 最终裁定（2026-09-17，响应 review.md §AY，见 plan.md §12.2）

review.md §AY 确认 §6D 的计量/在线时间戳/gate③判定修复"可以接受"，但**系统实测本身未达标，拒收阶段
6 完成交付**。Planner 据此在 plan.md §12.2 给出最终裁定：

- **H6 未通过**（充分且唯一必要条件：门槛① 14.1/14.4 Hz，远低于有据的 ≥30 FPS，两次独立 sim-clock
  run 可复现，可归因于系统行为，非口径歧义）。
- 门槛②（1.1/1.0 Hz）因 8–12 Hz 区间无追溯依据，判**无结论**而非"失败"，但不影响 H6 整体判定。
- 门槛③"通过附登记限制"（`dynamic_voxels` 内容因发布前门限 0.1 s 恒为空清云）；门槛④通过。
- **阶段 6 关闭（未通过），2026-09-17**——性质为"协议premise 已清白后测得的干净负结果"，不同于阶段
  4 那种因协议前提缺陷导致的封闭式关闭。
- **阶段 7 不得激活。**
- 前进路径（隔离优化重跑 / 改目标重新注册 / 接受负结果并停止投入）留给用户决定，见 plan.md §12.2。

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §12 阶段 6 E-S6，T-S6-0 + T-S6-1（代码任务）
代码修改：train_slam.py（新增 MainLoopRateTracker；DynamicVoxelMap 更新率/过期计数；
  loss_log 新增 voxel_update_hz/voxel_source_hz/voxel_expired_total/voxel_cells；
  新增 --fps_log_interval_sec/--fps_window_sec/--fps_log_path）；新增 scripts/test_s6_metrics.py
实验命令与输入：scripts/test_s6_metrics.py（CPU 单元测试）；离线 replay smoke 100 步 + 60 步
  （命令见 §4.2）
产物路径：docs/stage6/s6_full_protocol_history.md、s6_runbook_t_s6_3.md、
  s6_run001_raw_results/README.md；smoke 证据 /tmp/opencode/s6_smoke*/
实际结果（含失败样本）：
  单元测试全 PASS；离线 smoke fps_log.csv 与 loss_log 新字段正常、无 NaN/崩溃；
  smoke 实测 voxel_update_hz≈45-50 Hz、voxel_source_hz≈0-4.8 Hz；
  发现 5 项 T-S6-3 协议缺口（动态门控缺失/bag 名/FAST-LIVO2 节点/sim-time/重复 2 次）
验收门槛：T-S6-0/T-S6-1 代码交付通过（有可复现测试）；H6 未判定，待 T-S6-3 用户实验
边界条件与剩余风险：§3 语义提醒（门槛②对应指标需 Planner 确认）；§5 协议缺口
阶段性结论：代码侧就绪；T-S6-3 需用户在真实 FAST-LIVO2/ROS 环境执行
建议下一步：Planner 确认 §5 五项缺口 → 用户按 runbook 执行 run001/run002 → agent 出 s6_analysis.md
论文证据更新：无（H6 未判定）
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §12（Planner commit `8a9df88`，2026-09-15 冻结）；**2026-09-16 按 review.md §AV 修订，门槛②口径冻结见 plan.md §12.1** |
| 代码 | `train_slam.py`（T-S6-0/T-S6-1）；`scripts/test_s6_metrics.py` |
| 测试证据 | CPU 单元测试输出；`/tmp/opencode/s6_smoke*`（离线 smoke，含 fps_log.csv/loss_log.csv；**仅供"链路可运行"，不构成门槛证据**） |
| 输入频率依据 | `docs/stage0/dynamic01_runtime_topics.json`（S0.1：19.999/20.004/40.003 Hz 派生频率） |
| 显存基线依据 | `docs/stage1/s1_1_r2_summary_20260831.md:48`（1159–1373 MiB）；`docs/stage1/t5_baseline_report.md` §4（1159–1315 MiB） |
| 性能口径依据 | `docs/metrics_protocol.md` §4/§6（10 Hz 区间本身**无追溯依据**，标"待定依据"） |
| 环境 | gs_env（Python 3.9, rospy Noetic）/ RTX 3060 Laptop 6 GB；无新增依赖 |
