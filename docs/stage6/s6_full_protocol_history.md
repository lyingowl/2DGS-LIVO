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

**与 plan 文字的映射与语义提醒（需 Planner 注意）**：

- plan 写"记录 `update()` / `remove_expired_observations()` 调用时间戳"。当前代码**没有**独立
  `remove_expired_observations()` 方法；过期删除内联在 `update()` 的 `ordered=True` 分支
  （`train_slam.py` 中 `stale = [...]` 段）。T-S6-1 以 `voxel_expired_total` 计数该内联清理，
  未新增独立方法（避免改动体素逻辑）。
- **`voxel_update_hz` 是每次训练迭代调用 `update()` 的速率，≈主循环 FPS**；而 plan 门槛②的
  "动态更新频率 ~10 Hz"在物理上更接近 **LiDAR 源时间驱动的更新率**（`voxel_source_hz`）。
  离线 100 步 smoke 实测：`voxel_update_hz`≈45--50 Hz、`voxel_source_hz`≈0--4.8 Hz（unordered
  replay 随机采样源时间）。**若按字面用 `voxel_update_hz` 对 8--12 Hz 门槛判定，代码的逐迭代更新
  必然超上限**；请 Planner 在 T-S6-3 前确认门槛②对应哪个指标（建议用 `voxel_source_hz`，或把门槛
  ②改为"发布/确认 cadence"）。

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

## 5. 发现的协议缺口（T-S6-3 前需 Planner 确认）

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
| 要求来源 | plan.md §12（Planner commit `8a9df88`，2026-09-15 冻结） |
| 代码 | `train_slam.py`（T-S6-0/T-S6-1）；`scripts/test_s6_metrics.py` |
| 测试证据 | CPU 单元测试输出；`/tmp/opencode/s6_smoke*`（离线 smoke，含 fps_log.csv/loss_log.csv） |
| 输入频率依据 | `docs/stage0/dynamic01_runtime_topics.json`（S0.1：19.999/20.004/40.003 Hz） |
| 性能口径依据 | `docs/metrics_protocol.md` §4/§6 |
| 环境 | gs_env（Python 3.9, rospy Noetic）/ RTX 3060 Laptop 6 GB；无新增依赖 |
