# T-S6-4 在线 ROS 闭环实验分析（阶段 6 E-S6）

**来源**：plan.md §12 / §12.1（`f2709a5` 冻结）；review.md §AV；运行手册 `docs/stage6/s6_runbook_t_s6_3.md`
**执行说明**：T-S6-3 原定用户执行；本次按用户 2026-09-16 明确指令，由 agent 用
`scripts/s6_run_online.py` 执行五终端等价流程（run001/run002，`docs/stage6/s6_run00{1,2}_raw_results/`）。
时钟变体 = **wall-clock**（sim-time 变体经实测不可用，见 §5）。rviz 截图已保存，供人工复核视觉部分。
**分析结论（四门槛）**：① 主循环 FPS **失败**（中位数 16.10/15.83 Hz <30）；② 动态更新频率
`voxel_source_hz` **out_of_band**（0.0/0.0，根因见 §4）；③ 发布者可消费性 **通过（附证据限制，§6）**；
④ 显存 **不 OOM**（峰值 2079/1979 MiB）。**H6 未通过；阶段 6 最终判定由 Planner 给出，本报告不关闭阶段。**

## 1. 执行 provenance

| 项 | run001 | run002 |
|----|--------|--------|
| 日期/窗口 | 2026-09-16 21:39--21:41 | 2026-09-16 21:42--21:44 |
| 时钟模式 | wall-clock（`/use_sim_time` 未设置，`rosbag play` 不加 `--clock`） | 同 |
| T0（Data flowing） | 1789565962 | 1789566135 |
| T1（稳态起点，epoch） | 1789565972 | 1789566146 |
| 采集窗口 | ≥120 s（分析取 T1 起 60 s） | 同 |
| bag | `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`（2 296 577 132 B，mtime 2026-01-15） | 同 |
| FAST-LIVO2 | HEAD `b145cbdd…`，dirty（`CMakeLists.txt`/`include/LIVMapper.h`/`src/LIVMapper.cpp` + 未跟踪 config，见 `fastlivo2_git.txt`） | 同 |
| train_slam 命令 | `-s dummy -m output/s6/run00X --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5` | 同 |
| 分析脚本 | `scripts/s6_analyze_runs.py` → `output/s6/s6_analysis.json` | 同 |

## 2. 四门槛结果（冻结口径）

| 门槛 | 冻结口径 | run001 | run002 | 判定 |
|------|----------|--------|--------|------|
| ① 主循环吞吐 | `fps_log.csv` 的 `fps`，T1 起 60 s 中位数 ≥30 | **16.10 Hz**（mean 16.76，min 12.85，max 20.97，n=9） | **15.83 Hz**（mean 16.67，min 12.41，max 20.68，n=9） | **失败** |
| ② 动态更新频率 | `fps_log.csv` 的 `voxel_source_hz`，同窗口中位数；8--12 Hz 标「待定依据」 | **0.0 Hz** | **0.0 Hz** | **out_of_band（且未达标）** |
| ③ 发布者可消费性 | 四发布者 `rostopic hz`>0；stamp 单调；`dynamic_voxels.frame_id=camera_init`；rviz 无异常 | hz：render/render_gt/lidar_overlay **0.347 Hz**、dynamic_voxels **17.29 Hz**；stamp 单调（见 §6 限制）；frame_id=camera_init；rviz 截图 | 同（0.350 / 17.14 Hz） | **通过（附 §6 限制）** |
| ④ 显存 | 不 OOM + 报告峰值（无硬上限） | 峰值 **2079 MiB**（n=120，1 Hz 采样），无 OOM | 峰值 **1979 MiB**，无 OOM | **不 OOM** |
| 可重复性 | 四项波动 <10%（同窗口长度中位数） | — | — | FPS 相对差 **1.68%**、`voxel_source_hz` 0/0、hz 与显存同量级 → **可重复** |

## 3. 门槛①细节与归因（失败）

- `iter_ms_mean` 中位数 **61.0/61.6 ms**，`data_wait_ms_mean` 中位数 **0.0** → 主循环是**计算受限**
  （不是等数据），单迭代 ~61 ms；对照离线 replay（T-B2-2）约 15--20 ms/iter。
- 在线新增开销的候选来源：FAST-LIVO2 与本训练同机运行（CPU 竞争）、CameraProvider 的 LiDAR depth
  绑定（`get_lidar_depth_at`）、PointCloudProvider 在线 extend/采样、动态 mask 计算与 ROS 发布。
- 结论：在「单 RTX 3060 Laptop + FAST-LIVO2 同机实时运行」的 H6 设定下，主循环吞吐约 16 Hz，
  **未达 30 FPS**。该失败是平台/负载层面的实测结果，不是计数器错误（`voxel_update_hz` 与 `fps`
  互证一致：run001 中位数分别 0 与 16.1——`voxel_update_hz` 为 0 是因为 update 被拒，见 §4）。

## 4. 门槛②根因（关键发现，登记不修）

**实测**：`loss_log.csv` 的 `dynamic_voxel_dropped_invalid_ts` 随迭代单调增长（run001 末值
**1289**、run002 **1278**），`voxel_cells` 全程 **0**，`voxel_source_hz` 与 `voxel_update_hz` 均为 0；
`dynamic_voxels` 话题仍在发布（17 Hz）但内容为空（`dynamic_voxel_frontend_safe=0`）。

**代码链路**（`train_slam.py`）：
`observation_ts = getattr(viewpoint_cam, 'lidar_cloud_ts', nan)` → 在线未赋值 → 回退
`getattr(viewpoint_cam, 'header_ts', nan)` → **在线 `_keyframe_to_camera` 只设置 `cam.ts`
（`scene/__init__.py:149-159`），不设置 `cam.header_ts`/`cam.lidar_cloud_ts`** → `observation_ts=NaN`
→ `DynamicVoxelMap.update()` 在 `not np.isfinite(observation_ts)` 分支全部拒绝。

**与 plan §12.1 第 5 项的差异**：plan 预期"回退到 RGB `header_ts`（~20 Hz），故在线
`voxel_source_hz` 上界约 20 Hz"；**实测回退值同样未赋值，在线上界是 0 而非 20 Hz**。这是已登记
观测缺口的更强版本。按 plan §12.1「不得由 agent 自行判为代码缺陷或自行修复」，本报告**只登记**，
不修代码；是否修复并重跑（E-S6-R2）由 Planner 裁定。

## 5. 新登记观测：ROS 模拟时钟变体不可用（不修代码）

首次以 `--clock-mode sim`（`/use_sim_time=true` + `rosbag play --clock`）执行时，CameraProvider
对每个关键帧报 `Drop stale keyframe: age=57128360 s`（bag 时间 2024-11 vs wall-clock 2026-09），
**全部帧被丢弃**，train_slam 无法进入训练循环。根因：`scene/__init__.py:308` 的 stale 门控用
`time.time()`（wall），而 sim-time 下消息时间戳随 ROS 时钟（bag 时间），两者 epoch 不同。
改用 wall-clock（S0.1 已验证模式）后全链路正常。**该不兼容属新观测，未修改代码**；plan §12
"使用 ROS 模拟时钟"的要求在当前代码下无法满足。

## 6. 门槛③证据与限制

- **hz>0（通过）**：`rostopic hz` 实测 render 0.347/0.350、render_gt 0.347/0.350、
  lidar_overlay 0.347/0.350、dynamic_voxels 17.29/17.14 Hz（图像话题按 `iteration % 50` 节流，
  约 3 s 一条；体素话题每迭代发布）。
- **stamp 单调（部分证据）**：`dynamic_voxels` 10/10 样本严格递增且 `frame_id=camera_init`
  （两 run 一致）；图像话题因 ~3 s 发布周期 + 25 s echo 超时只采到 1--2 个样本（run002 两个样本
  单调），**图像话题的单调性证据不足**，需在 E-S6-R2 延长 echo 时间或由发布代码路径佐证
  （`_numpy_rgb_to_ros_image` 使用 `rospy.Time.now()`）。
- **rviz（截图供人工复核）**：`rviz_screenshot.png` 显示三个 Image 面板正常渲染、TF
  `camera_init → aft_mapped` 存在、Grid 正常；`dynamic_voxels` 点云为空——与 §4 的
  `voxel_cells=0` 一致。按项目规则，视觉"无明显异常"的最终确认请用户/Planner 查看截图。

## 7. 门槛④细节

- 峰值显存 **2079 MiB（run001）/ 1979 MiB（run002）**，全程无 OOM/崩溃。
- 对照离线基线 1159--1373 MiB（`docs/stage1/s1_1_r2_summary_20260831.md:48`、
  `docs/stage1/t5_baseline_report.md` §4）：在线闭环高约 **+0.6--0.9 GB**，与同时运行
  FAST-LIVO2、ROS 发布缓冲、在线 LiDAR 深度绑定与点云 extend 的额外占用方向一致（未做逐项归因）。
- plan 未设硬性上限（原 5.8 GB 阈值已作废），本报告只给实测峰值。

## 8. 已知问题汇总（供 Planner 决策，不代判）

| # | 问题 | 影响门槛 | 建议 |
|---|------|----------|------|
| P1 | 在线 `observation_ts` 链路断裂（`header_ts`/`lidar_cloud_ts` 均未赋值） | ② | Planner 决定是否授权修复并重跑 E-S6-R2；修复后需重新冻结口径再采集 |
| P2 | 同机运行 FAST-LIVO2 时主循环 ~16 Hz，未达 30 FPS | ① | Planner 决定：接受平台现实/修改吞吐口径（需新依据）/隔离进程后重测（E-S6-R2） |
| P3 | sim-time 变体与 CameraProvider wall-clock stale 门控不兼容 | 实验模式 | 已登记；若后续要求 sim-time，需另立任务修复 |
| P4 | 图像话题 stamp 单调性证据样本不足（1--2/10） | ③（限制） | E-S6-R2 延长 echo 时间至 ≥45 s |
| P5 | 门槛② 8--12 Hz 区间仍无可追溯依据（plan §12.1 标「待定依据」） | ② | Planner 补齐依据前，即使实测落区间也只能记「待定依据」 |

## 9. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §12 T-S6-3（在线实验，agent 按用户指令执行）+ T-S6-4（分析）
代码修改：新增 scripts/s6_run_online.py（五终端等价编排：roscore/FAST-LIVO2/rosbag/train_slam/
  rviz + 监控 + provenance + 产物收集）；新增 scripts/s6_analyze_runs.py（只读门槛计算）；
  未修改 train_slam.py/scene 等被测代码
实验命令与输入：scripts/s6_run_online.py --run-id run001/run002 --mode full（wall-clock，120 s 窗口，
  hz 40 s）；输入 Dynamic01.bag + FAST-LIVO2 实时派生话题
产物路径：docs/stage6/s6_run001_raw_results/、s6_run002_raw_results/（九项必交 + provenance 四项 +
  s6_run_meta.json + s6.rviz + rviz_screenshot.png + _logs/）；output/s6/s6_analysis.json；本文件
实际结果（含失败样本）：
  ① FPS 中位数 16.10/15.83 Hz（fail）；② voxel_source_hz 0/0（out_of_band；dropped_invalid_ts
  1289/1278、voxel_cells=0，根因=在线 observation_ts 链路断裂）；③ 四话题 hz>0（0.35/0.35/0.35/17.2 Hz）、
  dynamic_voxels frame_id=camera_init、stamp 单调（图像话题样本不足）；④ 无 OOM，峰值 2079/1979 MiB；
  可重复性 FPS 1.68% <10%；sim-time 变体实测不可用（已登记）
验收门槛：H6 未通过（①失败、②未达标）；③通过（附限制）；④不 OOM。阶段 6 状态与下一步由 Planner 裁定
边界条件与剩余风险：§8 P1--P5；单次 174 s bag；wall-clock 偏离 plan 的 sim-time 要求；rviz 视觉
  部分请人工复核截图
阶段性结论：在线闭环链路可运行且发布者可消费、显存安全、结果可重复；但主循环吞吐与动态体素更新
  频率两项未达标，其中②的根因是已登记观测缺口的更强版本，按纪律未修代码
建议下一步：Planner 裁定 P1/P2（修复+E-S6-R2 或修订口径），并补齐门槛② 8--12 Hz 依据
论文证据更新：无（H6 未通过，不写入通过结论）
```

## 10. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §12/§12.1（`f2709a5`）；review.md §AV；runbook `docs/stage6/s6_runbook_t_s6_3.md` |
| 执行脚本 | `scripts/s6_run_online.py`（本提交） |
| 分析脚本 | `scripts/s6_analyze_runs.py` → `output/s6/s6_analysis.json` |
| 原始数据 | `docs/stage6/s6_run001_raw_results/`、`docs/stage6/s6_run002_raw_results/`（九项必交 + provenance） |
| 训练输出 | `output/s6/run001/`、`output/s6/run002/`（PLY/checkpoint 未保存，online 无 save_iterations） |
| 环境 | gs_env（rospy Noetic）+ ROS Noetic + FAST-LIVO2 dirty `b145cbdd`；RTX 3060 Laptop 6 GB |
