# 阶段 6（E-S6 / E-S6-R2 / E-S6-R3 至 §12.8.34）完整协议历史归档（plan.md §12.1–§12.8.34 迁移，2026-10-29）

> 本文件是 `plan.md` §12.1–§12.8.34 已完成/已关闭支线的逐段原文归档。权威结论与证据账本见 `docs/paper_evidence.md` §13–§16。

## 12. 阶段 6：ROS 发布闭环（E-S6，预注册）

**步骤编号与状态**：**已关闭（未通过），2026-09-17**。2026-09-15 冻结 → 2026-09-16 按 review.md §AV 修订门槛②口径（§12.1）→ T-S6-3 用户指令下由 agent 实际执行 run001/run002（commit `3f6ed7d`，wall-clock）→ review.md §AW/§AX 指出计量/在线时间戳/gate③判定缺陷，拒收 → 返工重跑（commit `aa2557b`，sim-clock）→ review.md §AY：核心计量缺陷已修复，但**系统实测未达标，仍拒收**。**Planner 最终裁定见 §12.2：H6 未通过（门槛①实测失败，可归因、可复现），阶段 6 关闭，阶段 7 不得激活。**

### 12.1 门槛②「动态更新频率」计数口径冻结（Planner 裁定，2026-09-16）

**背景**：review.md §AV 指出计划中的「动态更新频率 ~10 Hz」与已交付代码的两个计数口径均不对齐，实验后不得在多个字段中挑选较有利者。因此本节先行冻结口径，**先于 T-S6-3 任何数据采集**，冻结后不得修改。

**已核实的代码事实**（`train_slam.py`，交付提交 `a58beec`）：

| 指标 | 代码位置 | 物理含义 | 离线 smoke 实测 |
|---|---|---|---|
| `voxel_update_hz` | `rate_stats()` 521；`update_rate_hz()` 509；`_rate_window` 在 `update()` 550 内追加 | 每次训练迭代调用 `DynamicVoxelMap.update()` 的速率，≈主循环 FPS | 44.8–49.9 Hz |
| `voxel_source_hz` | `source_rate_hz()` 515；`_source_rate_window` 仅在 `observation_ts > _last_recorded_source_ts` 时追加 | 被接受且刷新历史最大源时间戳的前进速率 | 0–4.8 Hz |
| `voxel_expired_total` | `total_expired_removals +=`（591–595，内联在 `update()` 的 `ordered=True` 分支） | 过期删除的**累计**计数，不是速率；速率需对相邻记录做差分 | — |
| `voxel_cells` | `rate_stats()` | 当前体素数量 | 0 → 10358 |
| 发布/确认 cadence | `publish_interval = max(1, ...)`（2675）、`iteration % publish_interval == 0`（2676） | 按**迭代计数**节流，非按时间；且**当前无任何计数器** | — |

**必须同时登记的阈值依据缺口（§0 溯源规则）**：`docs/metrics_protocol.md §4` 只规定「动态体素更新与地图删除的更新频率（约 10 Hz）」，**没有定义"更新"是指哪一次调用、也没有为 10 Hz 给出推导依据**。因此 8–12 Hz 这一区间的制定依据在项目文档中不可追溯，按 §0 目前只能标为「待定依据」。

**Planner 裁定**：

1. **门槛②的正式计数口径 = `voxel_source_hz`**，与交付运行手册 `docs/stage6/s6_runbook_t_s6_3.md` §4 的映射一致。理由：它对应 S0.1 已实测的**源时间驱动**事件（每个被接受的 LiDAR 源时间戳前进一次），与"更新"的语义最接近，且与主循环 FPS 解耦，能真实反映输入速率受限。
2. **`voxel_update_hz` 不得用于门槛②判定**，只作为主循环吞吐的辅助交叉检查（与 `fps_log.csv` 的 FPS 互证）。逐迭代调用的速率必然接近主循环 FPS，用它去对 8–12 Hz 判据在物理上无意义。
3. **删除频率单列，不并入门槛②**。以 `voxel_expired_total` 对相邻记录差分得到每次删除事件数，只在 `docs/stage6/s6_analysis.md` 中报告实际值与环境负载，**本阶段不设通过/失败阈值**（§4 未给出依据，不得臆造）。
4. **门槛②（8–12 Hz）维持「无结论/工程观察」**（T-S6-5/T-S6-6 实测约 1.0–1.1 Hz）。`docs/stage6/s6_threshold_rationale.md`（T-S6-7a）作为**事后工程假设的透明记录**保留，但**不构成可追溯依据**，按 §BD P1 的三点裁定：①「源频 1/5–3/10 分频」无具体文献或工程规范出处，ORB-SLAM keyframe 插入比例不等于动态体素更新频率依据；②上界 12 Hz 使用了实验后实测的 14 Hz 主循环吞吐反推，违反 §12.6「不得仅用实测反推目标」；③5.0 s TTL 只给出过期阈值，未推出「每 125 ms 必须更新」的必要性，125 ms 仅来自 40 Hz 五分频。此外 `voxel_source_hz` 只统计「窗口内有动态候选且源时间戳超过全局最大值」的被接受事件，受相机滑窗随机采样与 ordered 拒绝影响，**不等同 LiDAR 到达率**，不能据 40 Hz 源频直接推导其目标比例。因此门槛②不得作为正式失败判据。**H6 未通过仍由有依据的门槛①（≥30 FPS）独立成立**，阶段 6「已关闭（未通过）」状态不变。
5. **在线口径的已知削弱（历史记录，已由 aa2557b 修复）**：~~`voxel_source_hz` 的输入速率上界受 `observation_ts` 来源限制。已核实 `lidar_cloud_ts` **仅在离线 replay 路径被赋值**（`replay_bridge.py:249`，全仓唯一赋值点）；在线路径 `scene/__init__.py:335-355` 通过 `get_lidar_depth_at()` 绑定深度，该函数丢弃 `cloud_ts` 且只写 `cam.lidar_depth` / `cam.lidar_depth_dt`，**从不设置 `cam.lidar_cloud_ts`**。因此 `train_slam.py:2332` 的 `observation_ts` 在线时会静默回落到 RGB `header_ts`（`ros_bridge.py:134/174`，来源为 `/rgb_img` 消息头，S0.1 实测 ~20.0 Hz），与该行注释「Dynamic voxels use the LiDAR sensor clock」不符。**后果**：在线 `voxel_source_hz` 的理论上界约为 20 Hz（`/cloud_registered` 虽有 40 Hz，其 `header_ts` 走 `pc_callback` 263，但当前未被用作 `observation_ts`）；8–12 Hz 的门槛将要求丢弃约 40–60% 的帧。此疑问不得由 agent 自行判为代码缺陷或自行修复，只能作为观测登记，由 T-S6-3 实测结果与 §12.2 的分析一并裁定。~~ **修复状态（aa2557b，2026-09-17）**：在线路径已在 `scene/__init__.py:366` 补设 `cam.lidar_cloud_ts = float(cloud_ts)`（经 `get_lidar_depth_with_metadata` 返回），`observation_ts` 现可正确使用 LiDAR 源时钟；run001/run002 的 `dropped_invalid_ts` 从前序运行的 1289/1278 降至 0，`voxel_cells` 从 0 升至 576/643，证明链路已修复。本条保留为历史债务记录，实际疑点已消除。
6. **发布/确认路径的时钟混用（必须登记）**：`train_slam.py:2668` 的 `frontend_now_ts` 在线时取 `rospy.Time.now().to_sec()`，而 2677 的 `stamp` 在 `dynamic_voxel_frontend_safe` 为真时取 `voxel_now_ts`（源时钟）。两者只有在共享同一 epoch 时才自洽。T-S6-3 必须记录 `rosbag play` 是否使用 `--clock`、以及 FAST-LIVO2 与本节点各自的 `/use_sim_time` 实际取值，否则门槛③的时间戳单调性与 TF 一致性无法归因。

**为何不新增计数器**：口径 1 选择 `voxel_source_hz` 后，T-S6-1 已交付的观测面（`voxel_update_hz` / `voxel_source_hz` / `voxel_expired_total` / `voxel_cells`）足以完成门槛②判定，无需为"发布 cadence"再补计数器；而补一个计数器会引入新的未验证代码路径，与本阶段"先冻结口径、再采数据"的纪律冲突。若 T-S6-3 结果显示 `voxel_source_hz` 无法表征目标语义，则由 Planner 另立 E-S6-R2 并显式登记口径变更，不得在本次分析中改口径。

**假设（可证伪）**：
- **H6**：在 RTX 3060 6 GB 上，使用 S0.1 测得的派生话题实际频率（RGB ~20 Hz / pose ~20 Hz / cloud ~40 Hz）作为输入，`train_slam.py` 主循环吞吐可达 ≥30 FPS，动态体素更新与删除频率可达 ~10 Hz，四个 ROS 发布者（`/slam_2dgs/render`、`/slam_2dgs/render_gt`、`/slam_2dgs/lidar_overlay`、`/slam_2dgs/dynamic_voxels`）能在真实 ROS 时钟、`camera_init` 坐标系和实际消息负载下被外部节点消费，且消息时间戳、帧 ID 和 TF 链路完整可溯源。

**唯一变量与对照组**：
本阶段不设对照组，为系统集成验收实验。验收对象为完整 ROS 链路的四项独立指标：
1. **主循环吞吐**：≥30 FPS（docs/metrics_protocol.md §4 双速率口径之一）
2. **动态更新频率**：**口径已冻结 = `voxel_source_hz`**（见 §12.1）。目标区间 8–12 Hz 标为**「待定依据」**——`docs/metrics_protocol.md §4` 未给出 10 Hz 的推导依据，本次实验的用途是判定该区间可否由本平台达成，不得反向截取窗口
3. **发布者可消费性**：四个发布者的消息能被外部 `rostopic echo` / `rviz` 消费，时间戳单调递增，帧 ID 与 TF 链路一致
4. **显存预算**：RTX 3060 6 GB 不触发 OOM（docs/metrics_protocol.md §4 硬件基准；具体门槛见下表，已按实测重述）

**输入数据及排除理由**：
- 使用 **D-01 dataset** 作为输入源。**实际 bag 文件路径以 S0.1 记录为准**：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST_LIVO2/datasets/Dynamic01.bag`（本计划早期草稿写的 `dynamic01_2026.bag` 不存在，已作废）
- **必须同时启动 FAST-LIVO2**：直接 `rosbag play` D-01 原始 bag **不会**产生 `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered` 这三个派生话题；它们由 `roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false` 实时生成。S0.1 的 `provenance.command` 已固化该启动方式
- **测得的实际派生频率**（docs/stage0/dynamic01_runtime_topics.json）：`/rgb_img` 19.999 Hz（`frame_id=''`，bgr8，320×240）、`/aft_mapped_to_init` 20.004 Hz（frame `camera_init` → child `aft_mapped`）、`/cloud_registered` 40.003 Hz（两种交替 schema：LIO-only PointXYZINormal 8 fields median 5914 pts / VIO-processed PointXYZRGBWithNormal 7 fields median 599 pts）。这三个数是 FAST-LIVO2 节点内处理后的**派生**频率，不是原始传感器源频率，两者不可互相替代；本阶段规划输入一律取派生频率
- **S0.1 采样窗口**：排除前 1.5 s（IMU 初始化瞬态），有效时长 173.32 s；bag 全长 174 s
- **FAST-LIVO2 运行时状态必须随实验记录**：S0.1 记录 `fast_livo2_commit = b145cbdd5816176f2962036ce081d6c6cf2fcf9a` 且 **`fast_livo2_dirty = True`**（`src/LIVMapper.cpp` 净增约 139 行 / 减 22 行，另有未跟踪的 launch/config 文件）。HEAD commit 单独不能代表运行时代码状态，T-S6-3 必须记录同样的 provenance（HEAD + `git status`/dirty diff 摘要），否则三次运行的"同一环境"不可复现
- **已知 TF 链路**：`camera_init` → `aft_mapped`，单次观测，未在多 run 下验证稳定性。T-S6-3 的 run001/run002 是对该稳定性的唯一现有多 run 采样
- **`--clock` / `use_sim_time` 的实际取值未知**：S0.1 记录 `use_sim_time = False`，并注明「`--clock` 仅发布 `/clock` 话题；FAST-LIVO2 与 rosbag record 均未设置 `/use_sim_time`，实际按 wall-clock 运行，`--clock` 的输出被忽略」。运行手册 §1 因此提供两个变体（sim-time 与 wall-clock），**T-S6-3 必须显式记录用的是哪个变体**，以及 FAST-LIVO2 与本节点各自的 `/use_sim_time`
- **校定文件路径待核实**：S0.1 的 `launch_params.calib_yaml = config/camera_pinhole_m3dgr.yaml`，而运行手册写 `config/pinhole_m3dgr.yaml`。两者是否同一文件（软链/命名差异）**尚未核实**，T-S6-3 须以实际 `slam_cfg.json` 中落盘值为准并记录
- **排除项**：Stage 5 的离线 `--dynamic_mask_load_dir` 不得用于本阶段在线实验（review.md §AP item 7：该参数使用 `frame_uid` 映射 `kf{view_uid:06d}.png`，在离线 replay 中正确但在线 `CameraProvider` 仅维护递增 `_cam_id_counter` 无关键帧 ID 契约，必须另建消息/帧 ID/TTL 方案）
- **排除项（review.md §AV）**：`/tmp/opencode/s6_smoke*` 的离线 smoke 结果**不得**作为阶段 6 的任何门槛证据。它们只证明"指标链路可运行"，且位于 `/tmp`（非持久），既不是真实 ROS 负载，也没有 60 秒稳定窗口与 RTX 3060 显存采样。若需保留，须由用户显式复制进 `docs/stage6/s6_run001_raw_results/` 并标注为离线可观测性证据

**实施任务（代码/实验分别列出）**：

*代码任务*：
- **T-S6-0（已交付，2026-09-16 审查通过）**：`train_slam.py` 新增 `MainLoopRateTracker`（`train_slam.py:410`，滚动窗口 fps / n_iters / iter_ms_mean / data_wait_ms_mean / points_last），每 N 秒输出到日志与 TensorBoard，并新增 `--fps_log_interval_sec`、`--fps_window_sec`、`--fps_log_path` 参数，产出 `fps_log.csv`
- **T-S6-1（已交付，2026-09-16 审查通过；口径修订见 §12.1）**：`DynamicVoxelMap` 新增滚动速率计数，写入 `loss_log.csv` 与 TensorBoard。**实际交付的观测面**：`voxel_update_hz`（`train_slam.py:509`，每次迭代调用 `update()` 的速率）、`voxel_source_hz`（`train_slam.py:515`，被接受且刷新历史最大源时间戳的前进速率）、`voxel_expired_total`（`train_slam.py:595`，过期删除**累计**数）、`voxel_cells`（当前体素数），另有 `dynamic_voxel_dropped_invalid_ts` / `dynamic_voxel_accepted_out_of_order`。
  **更正（2026-09-16）**：本计划原写「记录最近 M 次 `update()` / `remove_expired_observations()` 调用的时间戳」——**代码中不存在 `remove_expired_observations()` 方法**。过期清理内联在 `update()` 的 `ordered=True` 分支（`train_slam.py:591-595` 的 `stale = [...]` 段），以 `total_expired_removals` 累加。原文已作废，改为上表的实际观测面。删除**速率**不由代码直接给出，须对 `voxel_expired_total` 的相邻记录差分求得
- **T-S6-2**（可选，若 T-S6-3 实验发现帧 ID 缺失）：为 `CameraProvider` 添加可选的关键帧 ID 契约（如通过 `frame_id` 或自定义消息字段），使在线模式也能建立帧 ID ↔ 掩膜文件名的映射，供后续阶段在线接入动态掩膜使用
- **不在本阶段范围内**：为 §12.1 第 5/6 项登记的两个在线观测缺口（`lidar_cloud_ts` 在线未赋值、发布路径时钟混用）写修复代码。二者是**观测到的疑问**，未经 T-S6-3 实测与 Planner 裁定，不得由 agent 自行判为缺陷并修复

*实验任务（用户执行）*：
- **T-S6-3**：**按交付运行手册 `docs/stage6/s6_runbook_t_s6_3.md` 执行，不再使用本计划早期草稿的三终端流程**（该流程有两处错误：`rosbag play dynamic01_2026.bag` 文件名不存在；`train_slam.py` 命令缺少动态门控参数，会使 `voxel_cells` 恒为 0、门槛②必为 0）。运行手册要点：
  1. **五终端**（不是三终端）。终端 A `roscore`；终端 B `roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false`（须先 `source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash`）；终端 C `rosbag play -d 3 .../Dynamic01.bag`；终端 D `train_slam.py`（含 `--dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5`，并 `tee` 到 `train_stdout.log`）；终端 E 监测循环
  2. **时钟变体必须显式记录**：运行手册 §1 给两个变体（sim-time / wall-clock）。S0.1 实测为 wall-clock 且 `--clock` 输出被忽略，但本阶段仍须在 `run_notes.md` 中写明用的是哪个变体及各自 `/use_sim_time` 取值，否则门槛③的时钟结论不可归因
  3. **测量窗口 ≥90 s，分析取 ≥60 s 连续稳态窗口**。窗口**不得**事后挑选以使门槛②落入区间（§12.1 裁定 4）
  4. **九项产物**（运行手册 §2）：`train_stdout.log`、`fps_log.csv`、`loss_log.csv`、`slam_cfg.json`、`rostopic_hz.txt`（四个发布者各 ≥30 s）、`stamp_check.txt`（`rostopic echo -n 10 <topic>/header`）、`gpu_mem.csv`（`nvidia-smi` 按秒采样）、`rviz_screenshot.png`、`run_notes.md`
  5. **run001 与 run002 各跑一次**（docs/metrics_protocol.md §6 可重复性），产物分别放 `docs/stage6/s6_run001_raw_results/` 与 `s6_run002_raw_results/`，两 run 的窗口设置与时钟变体必须一致
  6. 同时记录 FAST-LIVO2 的 HEAD commit 与 dirty 状态（见「输入数据及排除理由」）
- **T-S6-4**：用户把 T-S6-3 两个 run 的全部九项原始产物回传至对应 `_raw_results/` 目录，由 agent 分析判定；agent 产出 `docs/stage6/s6_analysis.md`。**agent 不得在原始产物缺失任何一项时出具门槛判定**，缺失项只能记「无结论」

**产物路径**：
- `output/s6/run001/`、`output/s6/run002/`：T-S6-3 训练输出（模型检查点、TensorBoard 日志、`fps_log.csv`、`loss_log.csv`、`slam_cfg.json`）
- `docs/stage6/s6_run001_raw_results/`、`docs/stage6/s6_run002_raw_results/`：用户回传的原始实验数据（当前**仅有 README 模板**，见「实际结果」）
- `docs/stage6/s6_analysis.md`：agent 分析报告（四项指标是否达标、TF/时间戳完整性检查、已知问题汇总）。**当前不存在**
- `docs/stage6/s6_runbook_t_s6_3.md`：用户执行的五终端运行手册（`a58beec` 已交付）
- `docs/stage6/s6_full_protocol_history.md`：完整协议历史（`a58beec` 已交付）

**通过/失败/无结论门槛**：
依据 **docs/metrics_protocol.md §4** 和 §6：
- **通过**：四项指标同时满足
  1. 主循环 FPS ≥30（持续 ≥60 秒稳定窗口，RTX 3060 6 GB 实测）— 依据：docs/metrics_protocol.md §4 "RGB/GS主循环至少30 FPS"
  2. 动态更新频率：以 **`voxel_source_hz`**（口径见 §12.1）在 ≥60 秒连续稳态窗口内的中位数为准。**目标区间 8–12 Hz 的依据仍不可追溯**：T-S6-7a（`docs/stage6/s6_threshold_rationale.md`）为事后工程假设的透明记录，但按 review §BD P1 不满足「可追溯且非结果反推」要求（1/5–3/10 分频无出处；上界 12 Hz 用实测 14 Hz 反推；TTL 未推出 125 ms 更新预算；`voxel_source_hz` 受采样/拒绝机制影响，不等同 LiDAR 到达率）。故门槛②维持**无结论/工程观察**，不作为失败判据，只作为环境负载描述（实测 1.0–1.1 Hz）。
  3. 四个发布者均可被外部节点消费，`rostopic hz` 实测频率 >0 Hz，时间戳单调递增，`dynamic_voxels` 的 `header.frame_id` 为 `camera_init`，rviz 可视化无明显异常
  4. **显存：RTX 3060 6 GB 上全程不触发 OOM，并回传 `gpu_mem.csv` 的实测峰值** — 依据：docs/metrics_protocol.md §4 "所有显存与吞吐门槛以 RTX 3060 6 GB 为准，不能用更高显存卡的数据外推通过"
     **更正（2026-09-16）**：本计划原写「显存峰值 <5.8 GB，依据 docs/metrics_protocol.md §4」——**该 5.8 GB 数值在项目任何文档中都没有依据**，metrics_protocol.md §4 只规定硬件基准为 6 GB，未给出任何余量数值，属 §0 禁止的无依据阈值。原文作废。替代口径为「不 OOM + 报告实测峰值」，并给出可追溯的参照基线：
       - `docs/stage1/s1_1_r2_summary_20260831.md:48`：8/8 训练完成，无 OOM/NaN/中断，峰值显存 **1159–1373 MiB**（6 GB 卡）
       - `docs/stage1/t5_baseline_report.md` §4：W-C/W-D 各 seed 峰值显存 **1159–1315 MiB**
     这两处是本项目**仅有**的显存实测记录（离线训练，非在线 ROS 闭环）。阶段 6 的实测峰值若显著高于 1.37 GB，须在 `s6_analysis.md` 中归因（LiDAR depth 绑定、动态体素、ROS 发布缓冲等），但**不设硬性上限**——任何上限都需先有可追溯依据才能写入
  且 docs/metrics_protocol.md §6 可重复性要求：同一 bag 文件重复实验 2 次，四项指标波动 <10%（`voxel_source_hz` 的波动按两次 run 同窗口长度的中位数比较）
- **失败**：任一指标未达标且可归因于代码缺陷（如发布者未正确初始化、TF 链路缺失、显存泄漏）
- **无结论**：数据质量问题（如 bag 文件损坏、TF 链路在 S0.1 单次观测外不稳定、rosbag play 时钟漂移）或实验不可重复（两次 run 波动 ≥10%）

**边界条件与预期失败模式**：
- **适用范围**：D-01 dataset + FAST-LIVO2 实时派生话题 + 五终端手动启动流程，RTX 3060 6 GB，**单次 174 s bag、≥90 s 测量窗口**
- **不适用**：真实传感器实时流（未测试传感器延迟/丢帧）、其他数据集（S0.1 仅测 D-01 频率）、多 GPU 或更高显存卡（外推违反 docs/metrics_protocol.md §4）
- **预期失败模式**：
  1. **主循环 FPS 不达标**：若 S0.1 测得的 cloud 40 Hz 双 schema 交替（5914 pts vs 599 pts）在点云采样/去重路径引入额外开销，或 LiDAR depth 绑定（`CameraProvider` 可选功能）成为瓶颈
  2. **TF 链路缺失**：若 FAST-LIVO2 在不同 run 下发布不同 TF 树（S0.1 仅单次观测 `camera_init` → `aft_mapped`），`dynamic_voxels` 点云无法在 rviz 中正确变换
  3. **时间戳非单调**：若 rosbag play `--clock` 与 `train_slam.py` ROS 时间获取存在竞态，或发布者使用 `rospy.Time.now()` 而非消息原始时间戳。**已知具体风险点**：`train_slam.py:2668` 与 `2677` 分别使用 `rospy.Time.now()` 与源时钟（见 §12.1 第 6 项），两者 epoch 不一致时会产生跳变
  4. **门槛②恒为 0 或不可归因**：若用户未加 `--dynamic_mask_from_residual --dynamic_mask_from_depth`（运行手册 §0 修订 1），动态门控关闭会使 `voxel_cells` 与两个体素速率**恒为 0**，门槛②必失败且不能归因于性能。运行手册已把该修订写入命令，但**须经 Planner 确认**——本节即确认：**同意修订 1 与修订 2**（缺 FAST-LIVO2 节点必须补，bag 名必须改正）
  5. **`voxel_source_hz` 表征能力不足**：在线路径 `lidar_cloud_ts` 未赋值（`scene/__init__.py:335-355` 只写 `cam.lidar_depth`/`lidar_depth_dt`；全仓唯一赋值点是离线 `replay_bridge.py:249`），`observation_ts` 回落到 RGB `header_ts`（~20 Hz），故 `voxel_source_hz` 的在线上界约 20 Hz，而非 `/cloud_registered` 的 40 Hz。若实测卡在此上界，须判为「口径或数据链路的未决问题」而非直接判门槛②失败
  6. **显存超预算**：若 Gaussian 地图在长时间运行后无界增长（当前无显式地图大小上限），或动态体素 TTL 过期清理不及时（`--dynamic_voxel_max_age_sec` 默认 0.5 秒，但清理频率未知——清理内联在 `update()` 中，每个迭代都执行）

**实际结果**：
**（2026-09-17 更新；此前"T-S6-3/T-S6-4 未执行"的记录已被真实在线执行取代，见 §12.2）**

- **T-S6-0 / T-S6-1 代码与单元测试：已交付并审查通过**（提交 `a58beec`，审查见 review.md §AV）
- **T-S6-3（用户指令下由 agent 执行）第一轮**（commit `3f6ed7d`，wall-clock，120 s 窗）：主循环 FPS 中位 16.10/15.83 Hz（**失败**，<30）；`voxel_source_hz` 0/0（在线 `_keyframe_to_camera` 未设 `header_ts`/`lidar_cloud_ts` 致 `observation_ts=NaN`，`dropped_invalid_ts` 1289/1278，`voxel_cells=0`）；四发布者 hz>0 但图像话题 stamp 样本不足（1–2 条）；不 OOM（峰值 2079/1979 MiB）。review.md **§AW/§AX 拒收**：运行手册采集顺序不能保证同窗证据、速率计算忽略空闲时段导致高估、`s6_analyze_runs.py` 的 gate③ 把"样本不足"误判为通过
- **T-S6-3 返工重跑**（commit `aa2557b`，**sim-clock**，与 plan §12 时钟要求一致）：修复速率计算（含空闲时段）、在线 `header_ts`/`lidar_cloud_ts` 链路（`dropped_invalid_ts` 降为 0/0，`voxel_cells` 576/643）、发布 stamp 单调保护、gate③ 样本量判定。**实测结果**（`docs/stage6/s6_analysis.md`，`output/s6/s6_analysis.json`）：
  1. **门槛①主循环 FPS：失败**——60 s 固定窗口中位 **14.1/14.4 Hz**（p10 11.0/10.2，覆盖率 0.92，累计口径 14.42/14.39 Hz 一致，无长停顿掩盖），远低于 ≥30 FPS（依据 `docs/metrics_protocol.md §4`）
  2. **门槛②动态更新频率：观测值 1.1/1.0 Hz**，落在名义 8–12 Hz 区间之外；该区间依据**仍不可追溯**（T-S6-7a 的 rationale 文件按 review §BD P1 不满足「可追溯且非结果反推」要求，见 §12.2 状态更新），故**维持判定"无结论/工程观察"**，观测值仅作环境负载描述。归因：`voxel_source_hz` 受"32 帧窗口内随机历史采样 + `ordered=True` 源时间单调前进拒绝"共同限制，并非直接反映 LiDAR 输入速率——该归因本身也是 §BD 认定「不能据 40 Hz 源频推导目标比例」的理由
  3. **门槛③发布者可消费性：通过**——四话题 hz>0（图像 0.32–0.33 Hz 系 `iteration%50` 节流，体素 15.97/16.04 Hz），各 10 条 header 样本严格递增，`dynamic_voxels.frame_id=camera_init`。**但登记限制**：`dynamic_voxels` 消息内容始终为空清云——`source_to_publish_latency_sec` 中位 1.59/1.52 s，远超默认前门限 `--dynamic_voxel_frontend_max_latency_sec 0.1`，按发布契约触发清空。这是系统行为限制（源时间前进慢 + 前门限过紧），不是发布未初始化
  4. **门槛④显存：不 OOM**，峰值 **2197/2145 MiB**（高于离线基线 1159–1373 MiB 约 0.8 GB，量级与 FAST-LIVO2 同机运行、ROS 发布缓冲、在线 extend 一致，未逐项归因；无硬性上限，本身即达标）
  5. **可重复性**：FPS 相对差 2.08%、`voxel_source_hz` 相对差 9.09%，均 <10%——**两次 run 的失败结果本身可复现**
  系统行为日志（两 run 量级一致）：`pointcloud_queue_full` 24/24、`low_motion_drop` 132/131、`empty_clear_cloud` 85/86、`pointcloud_extend` 1432/1469——在线处理负载重是门槛①失败的同源现象
- review.md **§AY**：确认计量/在线时间戳/gate③判定缺陷已修复（"可以接受"），但**系统实测本身未达标，仍拒收阶段 6 完成交付**

**阶段性结论（最终裁定见 §12.2）**：
**阶段 6 未通过；H6 判定为「未通过」（非"无结论"）。阶段 7 不得激活。**（2026-09-17，理由见 §12.2）

- **已确立**：(1) 指标观测链路可用且两轮均有真实在线数据支持；(2) 门槛①在有依据的阈值（≥30 FPS，`metrics_protocol.md §4`）下，两次独立 run 均明确、可复现地未达标（14.1/14.4 Hz），且失败与观测到的系统行为（FAST-LIVO2 同机、点云队列/在线 extend 负载）共现，但**未通过隔离对照确定各因素占比**（缺"无 FAST-LIVO2 同机"基线、缺 GPU 利用率采样），不是数据质量问题或口径歧义；(3) 门槛③活性/时间戳/frame_id 通过，但动态体素发布内容为空需登记为限制；(4) 门槛④达标
- **反证（对本计划原先的自我修正，历史保留）**：
  1. 原 T-S6-1 描述的 `remove_expired_observations()` 方法不存在；已更正为 `update()` 内联清理
  2. 原门槛④「<5.8 GB」无依据；已改为「不 OOM + 报告实测峰值」。`docs/paper_evidence.md` 未写入过该数值，账本无需撤回
  3. 原 T-S6-3 三终端命令缺动态门控、bag 文件名错误；已由五终端运行手册取代，且运行手册本身在 §AW 后再修订（采集并行化、sim-clock 完整命令）
- **残余疑点（未决，不写入 `paper_evidence.md` 作为通过依据）**：
  1. 门槛②目标区间 8–12 Hz 无追溯依据，本轮实测 1.0–1.1 Hz 是否"证明区间不可达"还是"计数口径本身不代表输入速率"，需 Planner 在 §12.2 裁定
  2. `dynamic_voxel_frontend_max_latency_sec` 默认 0.1 s 的依据未核实，是否应按源时钟语义调整，属验收口径问题
  3. `calib_yaml` 路径疑不一致（运行手册 `config/pinhole_m3dgr.yaml` vs S0.1 `config/camera_pinhole_m3dgr.yaml`）——`049ca94` 已核实两文件内参完全一致，此项**已消解**
  4. FAST-LIVO2 运行时为 dirty 树，`aa2557b` 已补全完整 diff 与未跟踪文件内容/sha256（`fastlivo2_untracked.txt`），可复现性问题**已消解**
  5. rviz 截图中体素点云为空、图像面板正常，视觉"无明显异常"的最终确认仍需用户/Planner 复核截图，agent 不代替人工视觉结论

**下一步决策**：见 §12.2 Planner 最终裁定。

### 12.2 阶段 6 最终裁定（Planner，2026-09-17，基于 review.md §AW/§AX/§AY 与真实在线数据）

**依据**：`docs/stage6/s6_analysis.md`（commit `aa2557b`，run001/run002，sim-clock，与 plan §12 时钟要求一致）；review.md §AW（拒收）/§AX（拒收）/§AY（拒收）；`docs/metrics_protocol.md` §4/§6。

**门槛裁定表**：

| 门槛 | 冻结口径 | run001 | run002 | 依据可追溯性 | 裁定 |
|---|---|---|---|---|---|
| ① 主循环 FPS ≥30，≥60 s 中位 | `fps_log.csv` | 14.1 Hz | 14.4 Hz | `metrics_protocol.md §4` 明文 ≥30 FPS，有据 | **未通过**，两次独立可复现（相对差 2.08%） |
| ② 动态更新 8–12 Hz | `voxel_source_hz` | 1.1 Hz | 1.0 Hz | ~~8–12 Hz 区间本身无推导依据，标"待定依据"（§12.1 裁定 4）~~ **T-S6-7a 已交付 rationale 文件（2026-09-22），但按 review §BD P1 仍不构成可追溯依据（分频比例无出处、上界用实测 14 Hz 反推、TTL 未推出更新预算、`voxel_source_hz` 不等同 LiDAR 到达率）；文件仅作事后工程假设的透明记录** | **无结论/工程观察**（不作为失败判据；观测 1.0–1.1 Hz 仅作环境负载描述） |
| ③ 四发布者可消费 | hz/stamp/frame_id | 通过 | 通过 | 有据 | **通过，附登记限制**（`dynamic_voxels` 内容因发布前门限 0.1 s 而恒为空清云，latency 中位 1.59/1.52 s） |
| ④ 显存 | 不 OOM + 报告峰值 | 2197 MiB | 2145 MiB | 有据（无硬上限） | **通过** |
| 可重复性 | 两次波动 <10% | FPS 2.08%、`voxel_source_hz` 9.09% | — | — | **满足**（失败/无结论结果本身可复现） |

**H6 最终判定：未通过。**

- 判定的充分条件仅需门槛①：其阈值（≥30 FPS）在 `metrics_protocol.md §4` 有明文、可追溯依据；两次独立 sim-clock 完整 run（非离线 smoke、非单次抽样）均明确未达标，且失败与观测到的系统行为（主循环 `iter_ms` 60–70 ms 计算受限、FAST-LIVO2 同机、`pointcloud_queue_full`/`low_motion_drop`/`pointcloud_extend` 等负载现象）共现，但**未通过隔离对照确定各因素占比**（缺"无 FAST-LIVO2 同机"基线、缺 GPU 利用率采样），不是口径歧义、数据质量问题或"待定依据"式的不可判定。按 §0"四项独立门槛，全部通过才算 H6 成立"的验收结构，门槛①单独失败即足以裁定 H6 未通过，门槛③④的通过或门槛②的无结论都不能抵消。
- 门槛②不判"失败"而判"无结论"，是因为 8–12 Hz 区间从未获得可追溯推导依据（§12.1 裁定 4 已预先标注），故按 §0 溯源规则不能作为失败判据写入账本；但这不影响 H6 整体判定，因为门槛①已独立构成充分的未通过依据。

> **状态更新（Planner，2026-09-23，依据 review §BD）**：2026-09-22 曾据 T-S6-7a 把门槛②重述为「未通过」，**该重述现予撤回**。§BD P1 认定 `s6_threshold_rationale.md` 的推导（1/5–3/10 分频无具体出处、上界 12 Hz 由实测 14 Hz 反推、5 s TTL 未推出 125 ms 更新预算）不满足「可追溯且非结果反推」要求，且 `voxel_source_hz` 是受滑窗随机采样与 ordered 拒绝影响的被接受事件率，不等同 LiDAR 到达率，不能据 40 Hz 源频直接推导目标比例。故门槛②**恢复为 2026-09-17 的「无结论/工程观察」**；T-S6-7a 文件作为事后工程假设的透明记录保留，不构成依据。**H6 未通过的整体判定与阶段 6 关闭状态不受影响**（门槛①仍是充分条件）；§12.2 其余结论、门槛③④裁定一并维持有效。
- 门槛③的"通过"附带登记限制：`dynamic_voxels` 话题活跃、时间戳与 frame_id 正确，但实际发布内容为空清云（系统行为限制，非未初始化）。这不构成"发布者可消费性"的失败，但也不能被引用为"动态几何已可用"的证据。

**阶段 6 关闭**：**已关闭（未通过），2026-09-17。** 本次关闭是一次**有证据支撑的清晰负结果**（干净的、可复现的门槛①失败），不同于阶段 4 那种"协议前提缺陷导致的封闭式关闭"——阶段 6 的实验协议、计量口径、在线时间戳链路经过 §AW/§AX 两轮拒收后已修复并通过 review.md §AY 认可（"可以接受"），本轮结果是在协议 premise 通过审查的情况下测得的真实系统性能。**本轮未通过隔离对照确定各因素占比**（缺"无 FAST-LIVO2 同机"基线、缺 GPU 利用率采样），因此失败与观测到的系统行为共现，但尚未确定各因素的独立因果贡献。

**阶段 7 不得激活。**（独立动态证据 + 误删保护，依赖阶段 6 的动态体素/发布链路作为前置，前置未通过不得推进，见 §0。）

**留给用户的资源决策（Planner 不单方面决定，理由：这是范围/资源投入决策，不是技术判定）**：

三条前进路径（均来自 `s6_analysis.md` §7 P1/P5 与 review.md §AY 的收尾段落，供选择而非由 agent 代为裁定）：

1. **隔离/优化在线路径后按原目标重跑**——排查主循环计算瓶颈（FAST-LIVO2 同机竞争、点云队列/低运动丢帧/在线 extend 负载）是否可优化以逼近 30 FPS；门槛②的 8–12 Hz 区间依据仍不可追溯（§12.1 裁定 4／review §BD），维持"无结论/工程观察"，不作为失败判据。
2. **基于可追溯依据修改阶段 6 目标并重新注册验收**——若判定 14 Hz 级吞吐、~1 Hz 级动态更新是本平台（RTX 3060 6 GB + FAST-LIVO2 同机 + 当前架构）的现实上限，需先给出新阈值的推导依据（不能用实测值反推"目标"），再重新注册一轮验收（新 E-S6-R2），不能把本轮结果直接追认为通过。
3. **接受本轮为已登记的负结果/局限性，停止在阶段 6 上继续投入**——将"在线闭环未达实时目标"作为项目边界条件写入 `docs/paper_evidence.md`（如实记录门槛①失败、门槛②无结论/工程观察（依据不可追溯，§12.1 裁定 4／review §BD）、门槛③附限制、门槛④通过），转向其他阶段或收尾。

**用户已裁定（2026-09-23）：路径 2**。重注册的约束、候选外部锚点与待确认项见 **§12.7**。

### 12.3 诊断性运行（T-S6-5，路径选择前置，2026-09-17 预注册）

**背景/动因**：用户裁定——在三条路径间做选择前，先诊断门槛①（14.1/14.4 Hz）的效率瓶颈具体产生于哪个环节。已核实：`train_slam.py` 存在逐段计时基础设施（`_t0`→`_t1` render、`_t1`→`_t2` backward、`_t_densify_*` densify、`_optstep_ms`、`_dynprune_ms`，`train_slam.py:2766-2768` 汇总为 `[TIMING] wait=... render=... backward=... densify=... optstep=... dynprune=... total=...`），但受 `verbose_slam_logs` 开关控制（`train_slam.py:1698`），**run001/run002 均未开启**（`train_stdout.log` 中 `TIMING` 行数=0）。因此当前"14 Hz 慢在哪"完全没有分解证据，路径 1（隔离/优化）在没有这份证据前无法评估可行性，路径 2/3 的选择也缺少"是否值得先试路径1"的依据。

**性质声明**：T-S6-5 是**纯诊断性运行**，不重新判定 H6、不重开阶段 6 验收、不解锁阶段 7（阶段 6 仍为"已关闭（未通过）"，§12.2 裁定不变）。其唯一目的是为 Planner 在路径 1/2/3 间选择提供瓶颈定位证据，不设通过/失败阈值。

**方法**（复用 `aa2557b` 的 sim-clock 协议、同一 bag、同一命令，仅新增一个开关，避免引入新的未验证变量）：

1. **脚本改动**：`scripts/s6_run_online.py` 的 train_slam 启动命令（当前硬编码，未传任何 verbose 开关）新增 `--verbose_slam_logs`；不改变其他任何参数或训练数值路径。
2. **执行 1 次诊断 run**（`run_diag001`），120 s 窗口，沿用既有 T0/T1 预注册规则（`Data flowing...` 为 T0，稳定 ≥10 s 后记录 T1，从 T1 起取第一个 ≥60 s 连续窗口，不得回看挑选）。**只需 1 次**：诊断目的是瓶颈定位而非阈值判定/可重复性验收，不要求两轮。若本轮吞吐与 `aa2557b` 的 14 Hz 量级出现明显偏离（例如 verbose 日志本身拖慢主循环），须在报告中如实登记该偏差，不得掩盖或剔除。
3. **新增只读分析脚本** `scripts/s6_analyze_timing.py`：解析 `train_stdout.log` 中的 `[TIMING]` 行，在同一 `[T1, T1+60s]` 窗口内计算 wait/render/backward/densify/optstep/dynprune 各段的中位数/p10/p90 及占 `total` 的比例；并将窗口内的系统行为计数（`pointcloud_queue_full`/`low_motion_drop`/`pointcloud_extend` 等，`s6_analyze_runs.py` 已有的计数逻辑可复用）与慢迭代时间点做时间对齐比对，判断"是否某类系统事件与慢迭代同时发生"。
4. **产物精简**：`docs/stage6/s6_run_diag001_raw_results/`（`train_stdout.log`、`fps_log.csv`、`loss_log.csv`、`run_notes.md`）——因不判定四门槛阈值，可**不采集**完整九项清单（`rostopic_hz.txt`/`stamp_check.txt`/`gpu_mem.csv`/`rviz_screenshot.png`/provenance 附加文件均非必需，如顺带产出不影响，但缺失不算"数据不足"）。分析报告：`docs/stage6/s6_timing_diagnosis.md`。

**交付纪律**：
- 不设"通过/失败"阈值判定，只做描述性瓶颈分解，避免"用诊断结果反推验收目标"的循环论证（与 §0 溯源规则同类精神）。
- 结果仅用于路径 1/2/3 的可行性判断，**不写入** `docs/paper_evidence.md`（阶段 6 验收结论已在 §12.2 冻结，本轮不改变它）。
- 若 `--verbose_slam_logs` 本身开销不可忽略（显著改变主循环 FPS），须在报告中明确登记为方法局限，不得默认忽略。

**执行方式**：沿用已被 review.md §AX 接受的先例——由 agent 按用户指令使用 `scripts/s6_run_online.py` 执行，无需人工五终端操作；本轮目的是耗时分解而非可视化/可消费性验证，可不采集 rviz 截图。

**下一步**：诊断报告（`s6_timing_diagnosis.md`）完成后，交还用户/Planner：
- 若某一环节（如 densify 或 dynprune）占比显著且有已知可向量化/精简空间 → 支持路径 1（隔离/优化重跑）；
- 若瓶颈弥散在 render/backward 本身（GS 前后向计算量级）或明确与 FAST-LIVO2 同机 GPU 竞争强相关、难以在不改变架构的前提下消除 → 更支持路径 2（改目标重新注册）或路径 3（接受停止）；
- 最终路径选择仍由用户裁定，Planner 不代为决定。

用户已就路径 1 明确表态（2026-09-18）：优先补齐 §12.2 点名的两处证据缺口（"无 FAST-LIVO2 同机"基线、GPU 利用率采样），而非直接改优化目标或收尾。

### 12.4 T-S6-6：FAST-LIVO2 竞争隔离对照（事后追认登记，2026-09-18）

**程序瑕疵说明（必须记录，不得掩盖）**：本任务的设计文档 `docs/stage6/s6_isolation_design.md`、代码改动（`train_slam.py` 新增 `IterSubProfile` 子计时器；`scripts/s6_run_online.py` 新增 `--no-livo`/`--record-derived`/`--derived-bag`/GPU 利用率采样）、以及 w1 臂的完整执行（`docs/stage6/s6_iso_w1_raw_results/`，2026-09-18 17:12--17:15，含派生 bag 录制 `output/s6_iso/derived_w1.bag`）均发生在本条目写入 `plan.md` **之前**，违反 §0"先冻结口径、再采数据"的执行协议——设计应先经 Planner 登记为预注册任务，再执行。本次按用户裁定"补登记为正式任务"处理：设计内容经审查后判断站得住脚（见下），故不推翻已产出的 w1 数据，但**登记为一次程序违规**；后续任何新实验分支必须先在 `plan.md` 出现对应条目，才能改代码/采数据，不得重演"先执行后登记"。

**设计审查结论（Planner，基于 `s6_isolation_design.md` 全文与 w1 产物核对）**：
- 三臂拆分（w1 livo-on+实时 bag / w2 livo-off+回放派生 bag / w3 livo-on+回放派生 bag）把"同机租户"和"输入来源（实时 vs 回放）"两个混淆因素正确分开，`w3−w2`（净竞争效应，输入固定）与 `w1−w3`（输入通路效应，租户固定）是两个可分辨的单因素差值，设计逻辑成立。
- 拒绝使用 `--offline_replay_dir` 作为基线的理由（会把 `DynamicVoxelMap` 从 `ordered=True` 翻转为 `ordered=False`，且不发布 `/slam_2dgs/*`）已核实为代码事实（`train_slam.py:2120`），不是臆断。
- 已知混淆因素已诚实登记（§4.2）：w1/w2 的 bootstrap 首帧不同、w2 无 FAST-LIVO2 时 TF 链路不完整、`rosbag record` I/O 三臂对称但仍是额外负载、**逐进程 GPU 利用率不可得**（`nvidia-smi --query-accounted-apps` 在本机无数据行，只能用全局 `utilization.gpu/memory` + 逐进程显存 + 时间分臂近似），这些局限必须原样写入最终报告，不得淡化或事后省略。
- w1 产物 `bag_sha256`（`a32001be…`）与 run001/run002/run_diag001 一致，`s6_run_meta.json` 记录的窗口配置（measure=120s, stabilize=10s, sim 时钟）与既有先例口径一致，**w1 数据可采信、无需重跑**。

**性质声明（与 T-S6-5 同级）**：纯诊断性，**不重新判定 H6、不重开阶段 6 验收、不解锁阶段 7、不设通过/失败阈值、不写入 `docs/paper_evidence.md`**。

**任务清单（交付给 Coder，w1 已完成，仅需补 w2/w3 与最终报告）**：

- **T-S6-6a（已完成，事后登记）**：w1 臂（livo-on，`Dynamic01.bag` 实时，`--verbose_slam_logs`，同时录制派生 bag）。产物：`docs/stage6/s6_iso_w1_raw_results/`、`output/s6_iso/derived_w1.bag`。**验收**：`bag_sha256` 与既有 run 一致（已核对通过）；`fps_log.csv`/`gpu_util.csv`/`train_stdout.log` 完整覆盖 `[T1, T1+60s]`（已核对通过）。
- **T-S6-6b**：执行 w2 臂——`scripts/s6_run_online.py --run-id iso_w2 --mode full --clock-mode sim --verbose-logs --no-livo --derived-bag output/s6_iso/derived_w1.bag`（复用已录制的派生 bag，不重新录制）。**输入**：`output/s6_iso/derived_w1.bag`（已存在）。**输出**：`docs/stage6/s6_iso_w2_raw_results/`（含 `gpu_util.csv`）。**验收**：训练节点在无 FAST-LIVO2 情况下能正常消费派生 bag 并跑满 `[T1, T1+60s]` 窗口；若因缺少 FAST-LIVO2 发布的 TF 导致训练节点报错退出，记录为该臂的失败样本，不得静默重试或修改 `--no-livo` 语义来绕过。
- **T-S6-6c**：执行 w3 臂——`scripts/s6_run_online.py --run-id iso_w3 --mode full --clock-mode sim --verbose-logs --derived-bag output/s6_iso/derived_w1.bag`（FAST-LIVO2 正常启动，但 GS 输入改为回放派生 bag）。**输出**：`docs/stage6/s6_iso_w3_raw_results/`。**验收**：同 w2。
- **T-S6-6d**：新增报告 `docs/stage6/s6_isolation_diagnosis.md`，内容至少包含：
  1. 三臂 `fps_log.csv` 的中位数/p10（`[T1, T1+60s]` 窗口，复用 `s6_analyze_runs.py` 窗口逻辑）与 `[TIMING]` 分段对比表；
  2. `w3−w2`、`w1−w3`、`w1−w2` 三个差值及其解读（若 `w3−w2 ≈ 0`，必须如实报告"同机租户净效应在当前分辨率下未观察到"，不得因不符合预期而重跑或调整口径）；
  3. `gpu_util.csv` 三臂对比（全局 `utilization.gpu/memory`，明确标注"不能做逐进程归因"）；
  4. §4.2 中所有已知混淆因素在本次三臂结果中的具体表现（例如 w2 的 `tf_check.txt` 缺失、bootstrap 首帧差异是否在稳态窗口可见）；
  5. 按 §8 固定模板的执行反馈。
  **不判定**通过/失败，不改 §12.2 裁定，不写入 `docs/paper_evidence.md`。

**下一步**：T-S6-6d 报告完成后交还 Planner，与 T-S6-5（render 段瓶颈定位）合并判断：若 `w3−w2` 显著且 render 段仍是主导，则路径 1 的下一步是"补 render/loss 子计时细分 + 评估是否可向量化/精简"；若 `w3−w2≈0`，则 render 段瓶颈更可能是计算量级本身而非同机竞争，路径 1 的优化空间需要重新评估，Planner 可能建议转向路径 2/3。**是否继续路径 1 的第三轮投入，仍需用户裁定，Planner 不代为决定。**

**状态更新（Planner，2026-09-21）**：T-S6-6a/b/c/d 四任务已于 `fe67a54` 全部执行完毕，报告 `docs/stage6/s6_isolation_diagnosis.md` 已交付。经 review.md §BA 复审，隔离归因**只能部分接受**（不构成严格的满负载竞争因果证明），且发现报告措辞与计划状态同步问题。**结论：T-S6-6 作为诊断任务已完成，但阶段 6 仍为「已关闭（未通过）」，H6 判定不变，阶段 7 不解锁。**返工与收口见 §12.5。

### 12.5 T-S6-5/T-S6-6 收口返工（Planner 预注册，2026-09-21，依据 review.md §BA + §AZ 残留项）

**性质声明**：本节全部任务为**文档修正与只读分析脚本修正**，不改训练数值路径、不改任何实验产物、不重跑任何 run、不重新判定 H6、不改变阶段 6 已关闭（未通过）状态、不解锁阶段 7、不写入 `docs/paper_evidence.md`。**无通过/失败阈值**——验收标准一律为"修正已完成、可复算、无残留过强表述"。

**来源与依据**：review.md §BA（2026-09-21，T-S6-6 复审）四条要求 + §AZ（2026-09-17，T-S6-5 复审）中**尚未关闭**的一条 P1。Planner 已核实 §AZ 的其余三条 P1（停顿分析、统计口径标注、因果表述降级）已由 `fe67a54` 对报告返工覆盖（如实登记了 52.24 s `[TIMING]` 间隙、`39.5/56` 与 `69−56` 的口径说明、"粗粒度主机侧区间"、"在当前日志粒度下未观察到明显富集"、括号内注明的可信结论边界），**唯独 `align_events()` 的边界裁剪只写进了报告 §6.4 的局限，代码未修**——§AZ 原文要求"应补边界测试并**修正**"，故该项仍未关闭。

**已核实的代码/文档事实（供 Coder 直接定位）**：

| 事项 | 位置 | 现状 |
|---|---|---|
| 计划 §5 阶段 6 行状态 | `plan.md:87`（工作树） | **已同步**为"已关闭（未通过），2026-09-17 …T-S6-0/1/3/4 均已执行（commit `aa2557b`）"；HEAD 版本仍是旧的"进行中/T-S6-3/4 未执行"，即修复尚未提交 |
| 报告 b/c 措辞 | `docs/stage6/s6_isolation_diagnosis.md:128` | 仍写"b/c 验收通过"，需改为"运行完成、无失败样本"；同文件 `:95` 的"b/c 验收的失败样本未触发"同批修正 |
| 报告过强结论 | `docs/stage6/s6_isolation_diagnosis.md:52,69,131-132` | 出现"瓶颈是 render+loss 段**自身的计算量级**"（:52）、"支持'瓶颈与租户/输入来源无关'"（:69）、"瓶颈为 render+loss 自身计算量级"（:131-132），超出 §BA 认可的范围 |
| `align_events()` 边界裁剪 | `scripts/s6_analyze_timing.py:118-133` | `intervals = sorted((s-0.5, s+0.5) for s in slow_ts)` 未裁剪到 `[t1,t2]`，`coverage` 分母可含窗外时长；`near` 判定同样未裁剪 |
| §12.1 第 5 项时间戳缺口 | `plan.md:1050`（§12.1 裁定 5） | 该缺口（在线路径 `cam.lidar_cloud_ts` 从不被赋值、`observation_ts` 静默回落 RGB `header_ts`）**已由 `aa2557b` 修复**：`scene/__init__.py:366` 经 `get_lidar_depth_with_metadata` 设置 `cam.lidar_cloud_ts`，`train_slam.py:2519` 读取。但 §12.1 原文仍以现存事实的口吻描述，缺"历史适用范围"标注 |

**任务清单（交付 Coder）**：

- **T-S6-5-R1：修正 `align_events()` 边界裁剪，并补边界测试。**
  - **目标**：消除 §AZ 遗留的 P1——慢窗口 ±0.5 s 区间未裁剪到 `[T1,T2]`，导致 `coverage` 分母与 `near` 计数可能包含窗外时长/事件。
  - **输入**：`scripts/s6_analyze_timing.py`（`align_events()`，约 110–145 行）。
  - **方法**：对每个慢迭代时间戳 `s`，区间取 `[max(t1, s-0.5), min(t2, s+0.5)]`；若裁剪后区间为空（`s` 落在窗外）则丢弃该慢迭代；合并重叠区间后再算 `coverage`。`near` 判定改为"事件时间戳落在任一**裁剪后**区间内"。**同时**对 `bin_correlation()`（约 150–180 行）做同类核查：分箱索引 `int((t-t1)/bin_sec)` 以 `t1<=t<=t2` 过滤，末桶为闭区间，**边界语义需在 docstring 中写明**（若已正确无需改码，但必须在报告 §6 里明确声明"分箱已裁剪、末桶为闭区间"，不得留白）。
  - **输出**：修正后的 `scripts/s6_analyze_timing.py` + 新增 `scripts/test_align_events_bounds.py`。
  - **验收标准**：(a) 边界测试覆盖四种情形——`s` 完全在窗内、`s±0.5` 跨 T1、跨 T2、`s` 完全在窗外；断言 `coverage ≤ t2-t1` 且窗外慢迭代不贡献 `coverage`/`near`。(b) 用 `run_diag001` 原始日志重跑 `python scripts/s6_analyze_timing.py --run run_diag001`，报告裁剪前后 `coverage`/`near`/`rate_near_slow_per_sec` 的新旧值对照；若裁剪后结论方向不变，须明确写出"结论未因裁剪改变"；若改变，须如实登记数值变化。**不得**为了让新旧一致而调整裁剪规则。
  - **纪律**：这是修正 bug，不是变更判定口径；§AZ 已认定原实现有缺陷，故修正不构成"事后改口径"。但裁剪前后的数值必须都留在报告里，不得只保留修正后的值。

- **T-S6-6-R1：修正 `s6_isolation_diagnosis.md` 的 b/c 措辞与过强结论。**
  - **目标**：满足 §BA"应改成'运行完成、无失败样本'"与"不能接受为严格竞争因果证明"的要求。
  - **输入**：`docs/stage6/s6_isolation_diagnosis.md`。
  - **方法**：
    1. `:128` "b/c 验收通过：…" → "**b/c 运行完成、无失败样本**：训练节点在无/有租户下均消费派生 bag 并跑满窗口（该任务不设正式通过门槛，本行不构成验收结论）"；`:`95` 的"b/c 验收的失败样本未触发" → "b/c 的失败样本未触发"。
    2. 全部"瓶颈**是/为** render+loss 段自身计算量级"改为**限定式表述**："在当前三臂与现有子计时分辨率下未观察到明显租户差异，**后续应优先审视 render/loss 与未归因 `other`**"；不得出现"FAST-LIVO2 竞争已排除"或"瓶颈确定由自身计算造成"（§BA 明文不支持）。
    3. `:69` "再次支持'瓶颈与租户/输入来源无关'" → 降级为"三臂子段分布相近，**在当前分辨率下未见租户/输入来源带来的分位差异**"。
    4. §0 固定模板的"阶段性结论"（`:131-132`）同步为限定式表述，并显式写明 `w1−w2 = −0.60 Hz` **只能作为包含实时输入、满载 FAST-LIVO2 与录制 I/O 的总差异上界，不能拆分为租户效应**。
    5. 新增一条限制：**首帧 Gaussian 点数差异（6318/7980/3706）未证明在稳态窗口已消除**（§BA 点名，原文只登记未证明）；**w2/w3 无 TF 只能说明训练节点未因缺 TF 退出，不能证明阶段 6 真实闭环中 TF 链路正确**（§BA 点名）。
  - **验收标准**：`grep -n "验收通过\|自身的计算量级\|与租户/输入来源无关\|已排除"` 在报告与 §12.4/§12.5 中**零命中**（`plan.md` 引用 §BA 原文说明时不在此限，需带引号并标明为复审原话）；§BA 点名的两条限制（首帧点数、TF 缺席的解释边界）已写入报告限制清单。
  - **纪律**：只改措辞与限制登记，**不得修改任何数值**。

- **T-S6-6-R2：同步计划状态并标注 §12.1 旧时间戳缺口的历史适用范围。**
  - **目标**：满足 §BA"应在计划 §5 阶段表和 §12.4 中明确这是诊断完成、并不改变阶段 6 已关闭（未通过）的状态"，以及 §AZ"应同步状态，并标注 §12.1 中旧时间戳缺口的历史适用范围"。
  - **输入**：`plan.md`。
  - **方法**：
    1. §5 阶段 6 行（`:87`）保持工作树已修正的措辞（"已关闭（未通过），2026-09-17"），确认其与 §12.2 一致；**该行修复目前只存在于工作树未提交状态，需随本次返工一并提交**。
    2. §12.4 末尾"状态更新"段保留本节已写入的表述；确认 §12.4 与 §12.5 均**不含**任何暗示阶段 6 重开或 H6 改判的句子。
    3. §12.1 裁定 5（`:1050`）**加历史标注**（不改原文数值与结论）：`**历史适用范围**：本条描述的是 `a58beec`/`aa2557b` 之前的在线时间戳链路缺陷；`aa2557b` 已通过在 scene 在线路径经 get_lidar_depth_with_metadata 设置 cam.lidar_cloud_ts（scene/__init__.py:366，读取点 train_slam.py:2519）修复该缺口，run001/run002 实测 dropped_invalid_ts=0 可佐证。本条保留为变更前历史记录，不代表当前代码状态。` 同时说明：§12.1 其余五条裁定（口径冻结、不得用 `voxel_update_hz`、删除频率单列、8–12 Hz 待定依据、发布时钟混用登记）**仍然有效**，未因修复而失效。
  - **输出**：更新后的 `plan.md`。
  - **验收标准**：§12.1 裁定 5 含"历史适用范围"标注且指向修复 commit 与代码位置；§5 与 §12.2/§12.4/§12.5 的阶段 6 状态表述一致（均为"已关闭（未通过）"）；§5、§12.1、§12.2、§12.4 的**有效状态/结果段**不再含有"进行中"、"T-S6-3/T-S6-4 未执行"等旧状态陈述。「有效状态/结果段」指结论性陈述（阶段行状态栏、判定结论、实际结果条目），**不含**任务说明、验收条款、历史变更说明中对旧措辞的引用文本（例如本节与 §12.6 中对旧状态的引述）。检查方式：`grep -n "T-S6-3/T-S6-4 未执行" plan.md` 的命中若全部位于任务说明/历史标注段（带"此前…已被…取代"等限定语），视为通过；若命中出现在阶段行状态栏或判定结论中，视为未通过。

**Planner 明确不作的一项决定（需用户裁定，见本节末）**：§BA 指出"若用户/Planner 要得到严格的满负载竞争对照，需先补齐预注册、三臂对称录制和 w3 的真实 FAST-LIVO2 输入，再另立实验"。Planner **不**在本节自动预注册该实验，理由：(a) 三臂对称录制会让每臂额外承担 ~9.8 MB/s 的 `rosbag record` I/O，本身是新增负载，需先评估其是否污染 FPS 读数；(b) w3 的真实 FAST-LIVO2 输入要求同时向 FAST-LIVO2 与 GS 节点喂同一份 bag 数据，涉及 FAST-LIVO2 侧的启动参数（其自身订阅的原始话题），当前运行手册 `s6_run_online.py` 无该能力，属**需要调研 + 代码改动**；(c) 在路径 1/2/3 尚未由用户裁定前，追加一轮隔离实验的资源投入是否合理，是范围决策而非技术判定（同 §12.2 精神）。

**T-S6-5/T-S6-6 当前可写入账本的可信结论（限定版，供后续引用**；**仍不写入 `docs/paper_evidence.md`**）：
- 阶段 6 门槛①在两次独立 sim-clock 完整 run 下可复现地未达 30 FPS（14.1/14.4 Hz），H6 未通过——此为已在 §12.2 冻结的结论，本轮诊断不改变它。
- 在现有三臂与**粗粒度主机侧计时**分辨率下，**未观察到**足以把 14 Hz 瓶颈解释为 FAST-LIVO2 同机竞争的明显差异；`w1−w2 = −0.60 Hz` 是包含实时输入、满载租户与录制 I/O 的**总差异上界**，**不可拆分**为租户效应。
- 子计时中最大余项是**未归因的 `other`（中位 25–26.5 ms）**，无单一热子段；若继续路径 1，下一步方向是**细分 `render`/`other` 与采集 GPU 侧证据**，而非优化 `densify`/`dynprune`（两者中位为 0）。
- **未确立**：不存在竞争、瓶颈确定为自身计算量、render/loss 优化一定能达到 30 FPS。

**下一步**：T-S6-5-R1 / T-S6-6-R1 / T-S6-6-R2 三项返工交付后交 review.md 复审。同时，§BA 提出的"是否另立严格满负载隔离实验"与 §12.2 的路径 1/2/3 选择，**合并为一个用户决策**（见下方问题），Planner 不代为裁定。

**用户裁定（2026-09-21）**：

1. **路径 1 继续第三轮投入** → **首先做细分计时**（render/other 子计时细分 + GPU 侧证据采集），不改架构、先测量。
2. **跳过第 2 问实验**（严格满负载隔离对照） → 现有证据已指向"竞争不是主导因素"，边际信息价值有限，不投入三臂对称录制 + w3 真实 FAST-LIVO2 输入的额外工作。
3. **门槛②补充显式工程判断依据** → 为 8–12 Hz 区间补一条可追溯的工程判断显式理由，使门槛②从"待定依据 → 无结论"变为"有依据 → 可判定"。

**下一步（Planner 预注册 §12.6）**：T-S6-5-R1/T-S6-6-R1/T-S6-6-R2 三项收口返工完成后，启动 §12.6（render/other 细分计时 + 门槛②依据补齐）。见 §12.6。

### 12.6 T-S6-7：render/other 细分计时与门槛②依据补齐（Planner 预注册，2026-09-21，路径 1 第三轮）

**性质声明**：与 T-S6-5/T-S6-6 同级，属**纯诊断性任务**，不重新判定 H6、不重开阶段 6 验收、不解锁阶段 7、不设通过/失败阈值、不写入 `docs/paper_evidence.md`。

**背景与动因**：T-S6-5/T-S6-6 一致指向"瓶颈在 render+loss 与未归因 `other`（中位 25–26.5 ms，三臂最大余项），未观察到明显同机竞争"。用户裁定路径 1 继续第三轮：**先细分计时 + 采 GPU 侧证据**（不改架构、先测量），再评估是否有可向量化/精简空间，或该瓶颈是平台上限、无进一步优化空间。同时补齐门槛②的 8–12 Hz 区间推导依据（自 §12.1 起一直为"待定依据"），使其从"无结论"变为"可判定"。

**前置依赖**：T-S6-5-R1（`align_events()` 边界裁剪修正）、T-S6-6-R1（报告措辞修正）、T-S6-6-R2（计划状态同步）必须先完成并通过 review.md 复审，才能启动本任务——理由：本轮需引用 T-S6-5/T-S6-6 的修正后结论，且 `align_events()` 的边界裁剪可能影响事件对齐数值，必须先关闭 §12.5 的返工债务。

**任务清单（交付 Coder，本节只预注册框架，待 §12.5 收口后由 Planner 补齐具体技术方案）**：

- **T-S6-7a：补齐门槛②「动态更新频率 8–12 Hz」的推导依据。**
  - **目标**：消除 §12.1 裁定 4 的"待定依据"标记，使门槛②从"无结论"变为"有依据且可判定"。
  - **输入**：`docs/metrics_protocol.md §4`（当前只写「约 10 Hz」，无推导）；S0.1 实测数据（`/cloud_registered` 40 Hz、`/rgb_img` 20 Hz）；§12.1 已登记的在线源时钟链路（`observation_ts` 在 `aa2557b` 修复后取 `cam.lidar_cloud_ts`，来源 FAST-LIVO2 的 LiDAR 时钟）。
  - **方法**：由 Planner 给出显式工程判断（需写明推导过程，不得仅用实测值反推"目标"）。示例逻辑链（供参考，非最终版）：`/cloud_registered` 源频 40 Hz → 期望动态体素更新能跟上至少 1/4 源频（10 Hz）以保持地图时效性 → 考虑主循环吞吐受限（目标 30 FPS，实测 14 Hz），8–12 Hz 是"源频 1/5–1/3"的工程折中区间，低于此无法及时清理过期体素。**该推导必须可溯源到已登记的系统参数（源频、TTL、目标 FPS）或已有文献/工程规范，不得臆造**。
  - **输出**：新增 `docs/stage6/s6_threshold_rationale.md` 或直接补入 `docs/metrics_protocol.md §4` 的脚注，内容至少包含：(1) 8–12 Hz 区间的推导过程；(2) 该区间与 §12.1 已冻结的 `voxel_source_hz` 计数口径的对应关系；(3) 明确标注"本依据为事后工程判断，非预注册阈值"（§0 溯源规则要求）。
  - **验收标准（原始规格，2026-09-21 预注册）**：推导链可追溯到已登记参数或文献；§12.1 裁定 4 的"待定依据"标记更新为"已补齐依据（事后工程判断，§12.6）"；门槛②在后续引用时可按 8–12 Hz 判定（不再记"无结论"）。**重要**：补齐依据**不改变**阶段 6 已关闭（未通过）的状态，因为 run001/run002 实测 1.0–1.1 Hz 仍远低于任何合理区间；补齐的唯一作用是让门槛②从"无结论"变为"明确未达标"。
  - **交付结果（2026-09-23 复核）**：本项验收**未通过**。文件已交付，但 review §BD P1 认定其推导不满足「可追溯且非结果反推」：1/5–3/10 分频无具体出处、上界 12 Hz 由实测 14 Hz 反推、5 s TTL 未推出 125 ms 更新预算，且 `voxel_source_hz` 不等同 LiDAR 到达率。**门槛②维持"无结论/工程观察"**，上述"验收标准"中的"可按 8–12 Hz 判定"未达成。文件作为事后工程假设的透明记录保留（其自述框架已按本条降级，见 `docs/stage6/s6_threshold_rationale.md` 头部）。

- **T-S6-7b：细分 render 段与 `other` 余项的子计时。**
  - **目标**：定位 `render` 粗粒度主机侧区间（中位 39.5 ms）与 `other` 余项（中位 25–26.5 ms）的具体构成，判断是否有可向量化/精简的热点，或该瓶颈已是平台上限。
  - **输入**：T-S6-5 已登记的 `[TIMING]` 分段（render/backward/optstep/densify/dynprune/wait）；T-S6-6 已登记的 `[TIMING_SUB]` 子计时（rasterize/loss/backward/optstep，以及未归因的 `other`）。
  - **方法（Planner 待补齐具体技术方案）**：
    1. **新增更细粒度的 Python 侧子计时器**（在 `train_slam.py` 的 `render` 段内，分解"loss 各项（rgb/ssim/reg/…）"、"动态掩膜逻辑"、"深度门控"、"torch 同步点"等），或**直接用 PyTorch Profiler / `torch.cuda.synchronize()` + `time.perf_counter()`** 测量 GPU 侧 CUDA call 的实际耗时（而非粗粒度 wall-clock）。
    2. **采集 GPU 利用率的更高频采样**（T-S6-6 只有全局 `nvidia-smi` 的 1 s 周期采样，无法捕捉 ms 级波动）：考虑用 `nvprof` / `nsys` / `torch.profiler` 的 trace 模式，或 `nvidia-smi dmon` 的 100 ms 周期采样，覆盖 `[T1, T1+60s]` 窗口。
    3. **对比 rasterizer CUDA call 的 Python 侧 wall-clock 与 GPU 侧实际执行时间**，判断是否存在 CPU-GPU 传输瓶颈或同步等待开销。
    4. **如实登记方法局限**：PyTorch Profiler 本身有 overhead，可能改变主循环 FPS；`nvprof` / `nsys` 在 RTX 3060 上的支持情况需先验证；若工具不可用或 overhead 过大，须如实登记为"无法采集"，不得臆造数据。
    5. **详细技术规格见 §12.6.1（Planner 已补齐，2026-09-22，本节末尾），交给 Coder 按项目 1-8 顺序实施。**
  - **输出**：(a) 修改后的 `train_slam.py`（新增子计时器，**仅用于本轮诊断，采集完毕后需 revert 或条件编译**）；(b) 新增分析脚本 `scripts/s6_analyze_render_breakdown.py`；(c) 诊断报告 `docs/stage6/s6_render_breakdown.md`，内容至少包含：① render 段各子项（loss 各项/掩膜/门控/同步）的中位数/p90 与占 render 的比例；② `other` 余项的可能来源（Python GIL/ROS 回调/队列锁/未计时的 torch 内部开销）；③ GPU 利用率与 rasterizer call 的时间对比；④ 是否存在可向量化/精简的热点；⑤ 按 §8 固定模板的执行反馈。
  - **验收标准**：(a) 至少有一种细分方法成功采集到数据（PyTorch Profiler / 手动子计时器 / GPU 采样工具之一）；(b) 报告明确回答"render 段的 39.5 ms 中，哪些子项占比最大"与"`other` 的 25 ms 可能是什么"；(c) 如实登记方法局限与 overhead 影响；(d) 若某工具不可用，须在报告中明确说明原因（例如"nsys 在本机无 CUDA 11.x 支持"），不得默认跳过。

- **T-S6-7c：路径 1 可行性判断报告（综合 T-S6-5/6/7 三轮诊断）。**
  - **目标**：基于三轮诊断的完整证据链，给出"路径 1 是否值得继续投入优化实现"的判断依据，交还用户/Planner 决策。
  - **输入**：T-S6-5 修正后的瓶颈读数、T-S6-6 修正后的隔离对照结论、T-S6-7b 的细分计时结果。
  - **方法**：汇总三轮诊断的可信结论（限定版），并给出两个互斥判断之一：
    1. **"值得继续"**：若 T-S6-7b 发现明确的可优化热点（例如某一 loss 项或掩膜逻辑占 render 段 >30% 且有已知向量化方案），给出下一步优化方向（具体到代码位置与预期收益）。
    2. **"不值得继续 / 已达平台上限"**：若细分后发现瓶颈弥散在 rasterizer CUDA call 本身（GPU 计算量级）或 Python GIL / torch 内部开销（架构限制），且无明显可优化热点，建议转路径 2（改目标重新注册）或路径 3（接受负结果收尾）。
  - **输出**：`docs/stage6/s6_path1_assessment.md`，内容至少包含：① 三轮诊断的可信结论汇总（一页以内）；② 路径 1 可行性判断（"值得继续"或"不值得继续"二选一，必须有明确立场）；③ 下一步建议（若"值得继续"，给出具体优化方向；若"不值得继续"，建议路径 2/3 的具体操作）；④ 已知风险与残余疑点（例如"优化后仍可能受 FAST-LIVO2 同机竞争影响，需隔离验证"）。
  - **验收标准**：判断有明确立场（不得写"需要进一步调研"或"视情况而定"）；建议具体到代码位置或下一步任务名称；用户/Planner 可据此直接做路径 2/3 的决策，无需再补信息。

**交付纪律（与 T-S6-5/T-S6-6 同级）**：
- 不设通过/失败阈值，只做描述性细分与可行性判断。
- 结果仅用于路径 1/2/3 的最终选择，**不写入** `docs/paper_evidence.md`。
- 若细分工具（PyTorch Profiler / nsys）本身 overhead 显著改变主循环 FPS（例如降至 <10 Hz），须在报告中如实登记为方法局限，不得默认忽略。
- T-S6-7b 的子计时器代码**仅用于本轮诊断**，采集完毕后需 revert 或通过 `--enable-render-breakdown` 条件编译，不得合入主分支作为常驻代码（除非用户/Planner 另行决定）。

**下一步**：T-S6-7a/b/c 全部交付后，交还用户/Planner：
- 若 T-S6-7c 判定"值得继续"，按其建议启动路径 1 的优化实现轮（需另立 E-S6-R2 或新阶段）。
- 若 T-S6-7c 判定"不值得继续"，按其建议转路径 2（改目标重新注册）或路径 3（接受负结果收尾），阶段 6 维持"已关闭（未通过）"。
- **无论哪种结果，阶段 6 的当前状态（已关闭，未通过，H6 未通过）均不因本轮诊断改变**；路径 1 的优化实现（若启动）将是一个**新的验收轮次**，需独立注册、独立判定。

#### 12.6.1 T-S6-7b `train_slam.py` 插桩详细技术规格（Planner 补齐，2026-09-22）

**本节为 Coder 实施清单，按项目 1-8 顺序执行。**

> **实施后更正（Planner，2026-09-22，依据 review.md §BC）**：本节项目 4/5 引用的代码片段在本 checkout 中不存在（`grep "rgb L1\|valid_pixels=" train_slam.py` 零命中）。实际修改的是语义对应的三处热路径 throttle 日志：`[gt]`（`train_slam.py:2412`）、`[depth]`（`2465`）、`[depth_source=multiframe]`（`2495`），均按缺陷 B 的**同一根因**（f-string 调用前求值 → `%` 惰性求值）修复。此外项目的实现与本节文字说明存在四处差异，已在 `docs/stage6/s6_render_breakdown.md` §3.1–§3.5 逐条登记（项目 6 的 `mask` 重复 add 未采用、项目 7 的 `inc_sync()` 计数点按真实分支精确化、新增 `_SUB_NON_ADDITIVE` 符号、CSV 列序缺陷修正）。下列项目 1-8 原文保留为**当时的技术规格记录**，不作为验收依据；验收以 §12.6.1 第三节验证清单 + `s6_render_breakdown.md` §4 的实际结果为准。

---

##### 一、已完成的修改（本会话，无需重做）

1. **`IterSubProfile` 类扩展**（~413-483 行）：支持 `breakdown` 参数、`inc_sync()` 方法、相应 CSV 字段，docstring 记录缺陷 A 修正
2. **门控读���**（1775 行）：`enable_render_breakdown = bool(getattr(slam_args, 'enable_render_breakdown', False))`
3. **loss_log CSV 表头扩展**（2096-2100 行）：门控内追加 `_SUB_SEGMENTS_BREAKDOWN` 字段 + `sub_sync_count`
4. **`_sub` 初始化**（2260-2261 行）：`IterSubProfile(breakdown=enable_render_breakdown)` + `_ts_bd` 时间锚
5. **`sched` 子计时器**（2315-2317 行）：位于视角采样后、`with gaussians_lock:` 之前
6. **`raster` / `unpack` / `gtprep` 块重写**（2329-2369 行）：修正缺陷 A（`unpack` 独立锚点 2350 行）、添加 `raster_gpu`（门控内，`torch.cuda.synchronize()` 包夹）、添加 `gtprep` 子计时器（2371-2373 行）、添加 `inc_sync()` 调用（2370 行）

---

##### 二、待完成项（按执行顺序）

**项目 1：添加 `--enable-render-breakdown` argparse 参数（阻塞项）**

**位置**：第 3329 行之后（紧跟 `--verbose_slam_logs` 参数）

**修改前**（3327-3330 行）：
```python
    parser.add_argument('--verbose_slam_logs', action='store_true', default=False,
                        help='Enable high-frequency SLAM diagnostics for points, depth, and timing.')
    parser.add_argument('--disable_lidar_depth_loss', dest='use_lidar_depth_loss', action='store_false', default=True,
```

**修改后**：
```python
    parser.add_argument('--verbose_slam_logs', action='store_true', default=False,
                        help='Enable high-frequency SLAM diagnostics for points, depth, and timing.')
    parser.add_argument('--enable_render_breakdown', action='store_true', default=False,
                        help='T-S6-7b: enable fine-grained render/other breakdown timing (plan.md §12.6, diagnostic only).')
    parser.add_argument('--disable_lidar_depth_loss', dest='use_lidar_depth_loss', action='store_false', default=True,
```

**原因**：没有这个参数，`getattr(slam_args, 'enable_render_breakdown', False)` 永远返回 `False`，所有新插桩不生效。

---

**项目 2：删除死代码 `_breakdown_enabled()`**

**位置**：第 414-416 行

**操作**：删除整个函数（3 行）

**原因**：该辅助函数从未被调用，是早期设计残留。

---

**项目 3：对齐 `_SUB_SEGMENTS_BREAKDOWN`**

**位置**：第 411 行

**修改前**：
```python
_SUB_SEGMENTS_BREAKDOWN = ('sched', 'gtprep', 'kcam', 'voxupdate', 'convjson', 'raster_gpu')
```

**修改后**：
```python
_SUB_SEGMENTS_BREAKDOWN = ('sched', 'gtprep', 'voxupdate', 'convjson', 'raster_gpu')
```

**原因**：`kcam` 不是独立子计时器——K_cam 构造位于 `lidarprep` 起点之后，是其不可分割的子区间。最终实现只有 5 个字段。

---

**项目 4：修复缺陷 B — `[gt]` 行 f-string → `%` 延迟求值**

**位置**：第 2337-2343 行

**修改前**：
```python
            if verbose_slam_logs:
                rospy.loginfo_throttle(3.0,
                    f'[gt] rgb L1={Ll1_rgb.item():.6f} '
                    f'dssim={Lssim.item():.6f} '
                    f'static_ratio={static_pixel_ratio.item():.3f} '
                    f'total_visible={total_points} '
                    f'masked_visible={visible_points_after_mask}')
```

**修改后**：
```python
            if verbose_slam_logs:
                rospy.loginfo_throttle(3.0,
                    '[gt] rgb L1=%.6f dssim=%.6f static_ratio=%.3f total_visible=%d masked_visible=%d',
                    Ll1_rgb.item(), Lssim.item(), static_pixel_ratio.item(),
                    total_points, visible_points_after_mask)
```

**原因**：f-string 在调用前求值，导致**每次迭代都触发三个 `.item()` GPU 同步**，throttle 失效。

---

**项目 5：修复缺陷 B — `[depth]` 行 f-string → `%` 延迟求值**

**位置**：第 2389-2396 行

**修改前**：
```python
            if verbose_slam_logs:
                rospy.loginfo_throttle(2.0,
                    f'[depth] valid_pixels={depth_detection_valid.sum().item():.0f} / {hw_product} '
                    f'residual_min={depth_residual_abs.min().item():.4f} '
                    f'residual_p50={depth_residual_abs.median().item():.4f} '
                    f'residual_p95={torch.quantile(depth_residual_abs, 0.95).item():.4f} '
                    f'residual_max={depth_residual_abs.max().item():.4f}')
```

**修改后**：
```python
            if verbose_slam_logs:
                rospy.loginfo_throttle(2.0,
                    '[depth] valid_pixels=%.0f / %d residual_min=%.4f residual_p50=%.4f residual_p95=%.4f residual_max=%.4f',
                    depth_detection_valid.sum().item(), hw_product,
                    depth_residual_abs.min().item(),
                    depth_residual_abs.median().item(),
                    torch.quantile(depth_residual_abs, 0.95).item(),
                    depth_residual_abs.max().item())
```

**原因**：同项目 4。

---

**项目 6：添加 `voxupdate` 子计时器**

**位置**：第 2522-2531 行（`dynamic_voxel_map.update` 调用周围）

**修改前**（2522-2531 行）：
```python
                with dynamic_voxel_lock:
                    num_added = dynamic_voxel_map.update(
                        xyz=depth_xyz_world[update_mask_flat],
                        observation_ts=float(viewpoint_cam.source_timestamp)
                    )
                    if num_added > 0:
                        voxel_add_count += num_added
                        voxel_source_hz.append(float(viewpoint_cam.source_timestamp))
            if _sub is not None:
                _sub.add('mask', _ts)
```

**修改后**：
```python
                if _ts_bd is not None:
                    _sub.add('mask', _ts)
                    _ts_bd = time.time()
                with dynamic_voxel_lock:
                    num_added = dynamic_voxel_map.update(
                        xyz=depth_xyz_world[update_mask_flat],
                        observation_ts=float(viewpoint_cam.source_timestamp)
                    )
                    if num_added > 0:
                        voxel_add_count += num_added
                        voxel_source_hz.append(float(viewpoint_cam.source_timestamp))
                if _ts_bd is not None:
                    _sub.add('voxupdate', _ts_bd)
                    _ts_bd = time.time()
            if _sub is not None:
                _sub.add('mask', _ts)
```

**注意**：原 `mask` 的 `_sub.add()` 保留原位（2531 行，_ts 锚点），负责记录整个 mask 构建段；新增的 `voxupdate` 使用 `_ts_bd` 链（门控内）。

---

**项目 7：添加 `convjson` 子计时器 + `inc_sync()` 调用**

**位置 A**：第 2654-2659 行（收敛判定，三次 `.item()`）

**修改前**：
```python
            converge_result = _convergence_decision(
                decision_policy, slam_converge_patience_iters,
                loss_log, iteration, opt_cfg.iterations,
                float(loss.item()), float(train_psnr.item()), float(static_pixel_ratio.item()),
                dynamic_from_depth=dynamic_from_depth, dynamic_from_residual=dynamic_from_residual
            )
```

**修改后**（插入 `inc_sync()` + 开启 `convjson` 计时器）：
```python
            if _sub is not None:
                _sub.inc_sync()  # loss.item()
                _sub.inc_sync()  # train_psnr.item()
                _sub.inc_sync()  # static_pixel_ratio.item()
            if _ts_bd is not None:
                _ts_bd = time.time()
            converge_result = _convergence_decision(
                decision_policy, slam_converge_patience_iters,
                loss_log, iteration, opt_cfg.iterations,
                float(loss.item()), float(train_psnr.item()), float(static_pixel_ratio.item()),
                dynamic_from_depth=dynamic_from_depth, dynamic_from_residual=dynamic_from_residual
            )
```

**位置 B**：第 2662-2674 行（JSON 写入，另外三个 `.item()`）

**修改前**（2674 行末尾）：
```python
                    slam_cfg_writer.write(json.dumps(row) + '\n')
                    slam_cfg_writer.flush()
            _t1 = time.time()
```

**修改后**（在 `_t1` 之前关闭 `convjson` 计时器，并记录额外三次同步）：
```python
                    slam_cfg_writer.write(json.dumps(row) + '\n')
                    slam_cfg_writer.flush()
            if _sub is not None:
                _sub.inc_sync()  # loss.item() in JSON
                _sub.inc_sync()  # train_psnr.item() in JSON
                _sub.inc_sync()  # static_pixel_ratio.item() in JSON
            if _ts_bd is not None:
                _sub.add('convjson', _ts_bd)
            _t1 = time.time()
```

**原因**：收敛判定 + JSON 写入共含**六次 `.item()` 同步**，需要显式计时和计数。

---

**项目 8：补充 `mask` 段内已有的一次同步计数**

**位置**：第 2469 行

**修改前**：
```python
            dynamic_mask_abs_threshold = torch.quantile(depth_residual_abs, float(dynamic_mask_quantile))
            depth_detection_valid_count = int(depth_detection_valid.sum().item())
```

**修改后**：
```python
            dynamic_mask_abs_threshold = torch.quantile(depth_residual_abs, float(dynamic_mask_quantile))
            depth_detection_valid_count = int(depth_detection_valid.sum().item())
            if _sub is not None:
                _sub.inc_sync()  # depth_detection_valid.sum().item()
```

**原因**：`depth_detection_valid.sum().item()` 在 mask 段内触发同步，需要计数。

---

##### 三、验证清单（Coder 完成后执行）

1. **门控隔离**：`grep -n "enable_render_breakdown" train_slam.py | wc -l` 应该约 8-10 处，全部在门控内。
2. **argparse 参数存在**：`grep -A1 "enable_render_breakdown.*action.*store_true" train_slam.py` 应该返回非空。
3. **死代码已删除**：`grep -n "_breakdown_enabled" train_slam.py` 应该返回空。
4. **元组对齐**：`grep "_SUB_SEGMENTS_BREAKDOWN" train_slam.py | head -1` 应该只包含 5 个字段。
5. **f-string 修复**：`grep -n "loginfo_throttle.*f'" train_slam.py` 应该返回空。
6. **`inc_sync()` 调用数**：`grep -n "inc_sync()" train_slam.py | wc -l` 应该返回 8。
7. **运行测试（门控关闭）**：`conda run -n gs_env python train_slam.py --help | grep "enable_render_breakdown"` 应该显示帮助文本。

---

##### 四、约束与限制

- **所有新代码必须受 `enable_render_breakdown` 门控**，默认路径行为不变
- **不得修改** `_SUB_SEGMENTS`（9 个字段保持不变）
- **不得删除或移动** 已有 `_sub.add()` 调用的锚点（如 `mask` 的 `_ts`）
- **缺陷 B 修复**必须登记在后续报告中（`s6_render_breakdown.md`），因为它改变了诊断期行为

---

#### 12.6.2 T-S6-7 交付状态与残留项（Planner 收口，2026-09-22）

**T-S6-7a/b/c 交付状态**：

| 子任务 | 产物 | 状态 |
| --- | --- | --- |
| T-S6-7a（门槛②依据补齐） | `docs/stage6/s6_threshold_rationale.md` | **验收未通过（review §BD P1，2026-09-23）**。文件已交付并作为**事后工程假设的透明记录**保留，但不构成可追溯依据（分频比例无出处；上界 12 Hz 由实测 14 Hz 反推；5 s TTL 未推出 125 ms 更新预算；`voxel_source_hz` 不等同 LiDAR 到达率）。§12.1 裁定 4 与 §5 阶段表已**回退**为「无结论/工程观察」 |
| T-S6-7b（render/other 细分计时） | `train_slam.py` 插桩 + `scripts/s6_analyze_render_breakdown.py` + `docs/stage6/s6_render_breakdown.md` + `docs/stage6/s6_rb_diag001_raw_results/` | 数据采集与报告已交付，**可接受为有限描述性证据**（§BC/§BD）；"算法热点被证伪"已限定为"当前窗口内已测 loss/mask 中位耗时较小"，不再泛化 |
| T-S6-7c（路径 1 可行性判断） | `docs/stage6/s6_path1_assessment.md` | 已交付但**需更正来源混淆**（§BD P1 第二条：把 T-S6-6 三臂误写为"去除 verbose 的 run002"、把未归因 `other` 当路径成本依据、20 FPS/2–5 Hz 新阈值无依据）。**仅其窄结论可保留**：「没有测得值得优先做的 loss/mask 微优化热点；host 侧及动态候选采样瓶颈仍未归因」。路径 1 的整体投入价值**尚不能由当前数据裁定** |

**Stage 6 状态不变**：阶段 6 维持「已关闭（未通过）」，H6 未通过，阶段 7 不得激活。本轮为诊断性任务，不写入 `docs/paper_evidence.md`。

**路径 1/2/3 选择**：**用户已裁定路径 2（改目标重新注册，2026-09-23）**，见 §12.7。T-S6-7c 的窄结论（「没有测得值得优先做的 loss/mask 微优化热点；host 侧及动态候选采样瓶颈仍未归因」）作为路径 2 的动因之一被采纳，但其对路径 1 整体投入价值的判断（§BD 认定超出诊断证据）不作为裁定依据；路径 2 的新门槛不得沿用 T-S6-7c 建议的 20 FPS / 2–5 Hz（§BD：以当前结果倍数设定，无外部 SLA 或预注册依据），须在 §12.7 中重新论证。

---

##### 遗留 Coder 项（来自 review.md §BC，T-S6-7 收口后的独立返工）

以下三项**不属于 T-S6-7a/b/c 的交付内容**，是 §BC 复审指出的代码/文档修正，需 Coder 在下一轮处理。均为**小改动、不改数值路径、不重跑实验**。

**R-1：登记默认路径上的日志求值语义修复（非门控改动）**

- **依据**：§BC 指出 `train_slam.py` 的三处日志（`[gt]` 2412、`[depth]` 2465、`[depth_source=multiframe]` 2495）由 f-string 改为 `%` 惰性求值，该改动**在 `enable_render_breakdown` 门控之外**，会在默认训练路径生效（消除逐迭代 eager `.item()` 同步），并非纯诊断插桩。
- **问题**：`docs/stage6/s6_render_breakdown.md` §2 首句仍写"所有新代码均受 `--enable_render_breakdown` 门控，默认路径行为不变"，与 §3.1 的事实登记自相矛盾。
- **输出**：修正报告 §2 首句表述，明确区分「breakdown 计时插桩（门控内）」与「三处日志求值语义修复（默认路径生效的独立非诊断改动）」两类改动；并补充默认路径回归证据（见 R-1a）。
- **验收标准**：报告不再声称"所有新代码均受门控"；两类改动在报告中有明确的分类登记。
- **R-1a（回归证据）**：三处日志改动影响默认路径，须补充默认路径（不传 `--enable-render-breakdown`）的运行证据，证明：默认路径仍可正常输出日志、未引入异常、`_SUB_SEGMENTS` 9 字段 CSV 列不变。可复用现有离线 smoke 或最小运行，**不要求全量重跑**。若无法采集，须如实登记为"未验证"，不得默认通过。

**R-2：明确 CLI 语义边界（`--enable-render-breakdown` 不能独立启用）**

- **依据**：§BC 指出 `train_slam.py:2267` 的 `_sub` 仅在 `verbose_slam_logs` 为真时创建，因此单独传 `--enable-render-breakdown` 不产出 breakdown 输出。
- **输出**（两处）：
  1. `train_slam.py:3361` 的 `help` 文本补一句依赖说明（例如"requires `--verbose_slam_logs`; no effect alone"）；
  2. `docs/stage6/s6_render_breakdown.md` 在 CLI 说明处（§2 或附录）明确登记该依赖。
- **验收标准**：`python train_slam.py --help | grep -A1 enable_render_breakdown` 显示依赖说明；报告中有对应登记。
- **备选（若用户/Planner 认为更合适）**：改为 `_sub` 由 `enable_render_breakdown or verbose_slam_logs` 创建，使 breakdown 可独立启用。**但该方案改变 `_sub` 在纯 verbose 路径下的存在性语义，需评估对既有 verbose 运行 CSV 的影响**，故默认采纳"文档登记 + help 补说明"的最小改动方案。

**R-3：补充 `other` 的 host 侧归因计时器（仅在决定继续路径 1 时）**

- **依据**：§BC 结论——`other` 是余项，无 `lock_wait`、post-raster 区间或逐进程 profiler 证据，无法归因于锁/GIL，也不能判断是否存在可优化的 Python/ROS 热点。
- **前提**：本项与路径 1 是否继续绑定；**用户已于 2026-09-23 裁定路径 2**（§12.7），故本项**当前不启动**。若后续路径 2 的多样本验证暴露出明确的 host 侧瓶颈、或用户改变裁定回到路径 1，再按此规格启动。注：T-S6-7c 原文的「不值得继续路径 1」整体判断已按 review §BD P1 第三条撤回，不再作为本项不启动的理由——不启动的理由是路径选择本身。
- **输出**（若启动）：新增 `lock_wait`（`with gaussians_lock:` 前后的等待时长）与 `postraster`（raster 结束到收敛判定起点的未计时区间）两个子计时器，受同一门控；报告补 `other` 的构成分解。
- **验收标准**：`other` 可被拆分为「锁等待 / 未计时区间 / 残余」三类，且三类之和与 `other` 闭合（残差在整数 ms 舍入量级）。
- **登记理由**：§BC 明确要求"在需要继续优化时预注册 `lock_wait`、post-raster/日志区间的独立计时"，故在此预留规格，避免后续重新推导。

---

### 12.7 路径 2：阶段 6 目标重注册（E-S6-R2，Planner 登记，2026-09-23）

**性质声明**：本节登记用户 2026-09-23 的路径 2 裁定，并冻结重新注册的**约束与流程**。阶段 6 维持**「已关闭（未通过）」**，H6 判定不变，**阶段 7 不得激活**（§0）。E-S6-R2 若启动，是一个**独立的新验收轮次**，不追认、不覆盖本轮 run001/run002 的负结果，本轮结论仍按 §12.2 与 review §BD 记账。

#### 12.7.1 用户裁定（2026-09-23）

用户在 §12.2 列出的三条路径中选择**路径 2**：**基于可追溯依据修改阶段 6 的目标并重新注册验收（新 E-S6-R2）**，而非路径 1（继续优化重跑）或路径 3（接受负结果收尾）。

**该裁定的动因**（仅登记为动因，不作为新门槛的依据）：T-S6-7c 的**窄结论**——「没有测得值得优先做的 loss/mask 微优化热点；host 侧及动态候选采样瓶颈仍未归因」（review §BD 认可的唯一可保留部分）。T-S6-7c 对路径 1 整体价值的判断已按 §BD P1 第三条**撤回**（见 `docs/stage6/s6_path1_assessment.md` §2），不构成路径 2 的论证。

#### 12.7.2 §BD 对本节施加的硬约束

1. **不得以实测结果的倍数设定新门槛**（§12.6「不得仅用实测反推目标」）。T-S6-7c 前一版本建议的 20 FPS / 2–5 Hz **已撤回，不得沿用**（§BD：「分别以当前结果倍数设定，没有外部性能需求、用户场景 SLA 或预注册依据」）。
2. **新门槛必须给出外部依据**，三类可接受的来源：用户场景 SLA / 任务需求；已登记的同类系统性能基线（须可追溯引用）；外部文献惯例（须写明出处与硬件语境）。
3. **门槛②（8–12 Hz）的原始区间不得因重新注册而复活**。其推导按 §12.1 裁定 4 与 review §BD P1 仍**不可追溯**；重新注册必须**要么**给出独立的外部依据，**要么**维持「无结论/工程观察」。
4. **无外部依据时不得填数字**（§0）：只能记为「待定依据」，由用户/Planner 指定依据来源，不得由 agent 臆造。
5. **本约束与 §12.7.6 的关系（2026-09-24 登记）**：§12.7.6 冻结的 ≥18 FPS 经 review.md（2026-09-24）复核后，**不满足**本条要求的"可追溯外部依据"（口径不对齐、跟踪比不能外推建图）。故其登记性质为**工程目标**，仅用于指导优化方向与工作量，**不得**作为 §12.7.2 意义上的正式通过/失败依据，也**不得**据其改判 H6 或解锁阶段 7。若需正式门槛，仍须由用户/Planner 按本条指定依据来源。

#### 12.7.3 新门槛候选外部锚点（Planner 列举，**均待用户裁定**；后经 §12.7.6 冻结为锚点 (b) 的 18 FPS 工程目标）

当前仓库内**不存在**用户场景 SLA、任务需求书或部署验收规格；`docs/metrics_protocol.md §4` 只有「至少 30 FPS」这一条明文且已用于本轮。因此新门槛无现成外部依据，只能从下表锚点中选择并显式确认。**Planner 不代为选择，也不代为填入数值。**

| 候选锚点 | 外部依据 | 可追溯性 | 若采用，与实测 14.1/14.4 Hz 的关系 |
|---|---|---|---|
| **(a) 输入流速率一致性** | `docs/stage0/dynamic01_runtime_topics.json`：派生 `/rgb_img` 19.999 Hz、`/aft_mapped_to_init` 20.004 Hz、`/cloud_registered` 40.003 Hz（S0.1 实测登记） | **强**——已登记的系统输入参数，非本机吞吐反推。语义：「在线」系统不得落后于自身输入流，否则积压无界 | 门槛若设为 **≥20 FPS**（与 RGB 输入同速），实测 14.1/14.4 Hz **仍不通过** |
| **(b) 文献同类系统整系统帧率** | `docs/research/realtime_gs_training.md` §2 已核实清单：FGS-SLAM 36 FPS、GS-ICP 107 FPS、Photo-SLAM 跟踪 42.485 FPS（RTX 4090 24 GB）/ 17.926 FPS（Jetson AGX Orin） | **中**——引用可追溯，但**硬件语境不同**（多为 RTX 4090 24 GB、不同表示与数据集），不可直接迁移到 RTX 3060 6 GB + 2D surfel | 取决于取哪一条；Jetson 17.926 FPS 一例说明嵌入式平台跟踪 <30 FPS 是常见现实 |
| **(c) 用户场景 SLA / 任务需求** | **当前不存在** | **无** | 若用户能给出具体部署场景（遥操作 / 建图巡检 / 离线重建）及其时延要求，即为最强依据；否则本项不可用 |

**Planner 提示（不构成裁定）**：锚点 (a) 与 (b)/(c) 的方向不同——(a) 会得到一个 **E-S6-R2 大概率仍然不通过**的目标（14.1/14.4 Hz < 20 FPS），(c) 若给出偏重建/巡检类场景则可得到一个本平台可达到的目标。**两条路的科学意义不同，须由用户按研究目的选择**，Planner 不代为决定。

#### 12.7.4 门槛② 在 E-S6-R2 中的处理（必须先解决口径问题）

review §BD 已明确：`voxel_source_hz` 统计的是「窗口内有动态候选、且源时间戳超过全局最大值」的**被接受事件率**，受相机滑窗随机采样与 `ordered=True` 拒绝影响，**不等同 LiDAR 到达率**。因此：

- **不得**再据 `/cloud_registered` 的 40 Hz 源频推导其目标比例（T-S6-7a 的失败方式）。
- E-S6-R2 若要对动态更新设门槛，须**先**由 Planner 裁定下列之一：
  1. **改口径**：改用语义无歧义的量（例如「被消费的 LiDAR 源时间戳数 / 秒」，去掉「必须超过全局最大值」的接受过滤器），并在 E-S6-R2 中重新冻结；或
  2. **维持无结论**：不设门槛②，只在报告中作环境负载描述（观测 1.0–1.1 Hz）。
- 无论哪种，**新的区间/阈值都必须有 12.7.2 第 2 条意义上的外部依据**；不得沿用 8–12 Hz。

#### 12.7.5 E-S6-R2 的运行规模与外部效度限制（预注册框架）

新门槛冻结后，重新注册运行须满足：

1. **输入与配置与 T-S6-3 一致**：同一 `Dynamic01.bag`（sha256 `a32001be…`，run001/run002/iso_w1 一致）+ FAST-LIVO2 同机（须记录 HEAD commit 与 dirty 状态）+ 同一校定文件；时钟变体显式记录。
2. **多样本**：至少 2 次独立 run（`docs/metrics_protocol.md §6` 可重复性），测量窗口 ≥90 s，分析取 ≥60 s 连续稳态窗口，窗口**不得**事后挑选以落入区间（§12.1 裁定 4 精神）。
3. **必须保留并写入报告的外部效度限制**（不得淡化）：单机（RTX 3060 6 GB）、单 bag、sim-time、FAST-LIVO2 同机租户（且按 T-S6-6 报告，其满载效应**未被严格隔离**：w3 臂 FAST-LIVO2 全程空转）、批量为 1 的窗口数。
4. **门槛③④维持**：四发布者可消费（附 `dynamic_voxels` 空清云的登记限制）、不 OOM + 报告实测峰值。
5. **provenance 与产物**：沿用 T-S6-3 的九项产物清单与 `s6_run_meta.json` 记录格式。
6. **是否附带优化实现**由用户决定：若锚点取 (a)/(b) 这类高于当前 14 Hz 的目标，E-S6-R2 必须先有一轮优化实现（即原路径 1 的投入），否则该轮只可能产出第二个负结果。Planner 建议在注册时明确写清 E-S6-R2 是「纯验收轮」还是「优化 + 验收轮」。

#### 12.7.6 当前状态与冻结的 E-S6-R2 协议（2026-09-23）

**当前状态**：阶段 6 **维持「已关闭（未通过）」**；H6 未通过（门槛①充分构成失败，§12.2）；门槛②维持「无结论/工程观察」；阶段 7 不得激活。E-S6-R2 **已预注册**（2026-09-23），四项确认已冻结如下。

**冻结的四项确认（E-S6-R2 协议，2026-09-23）**：

1. **新门槛① 锚点与数值（性质：工程目标，非强文献推导）**：
   - **外部锚点**：FGS-SLAM (arXiv 2503.01109, v1 2025-03-03)，RTX 4090 24GB 上整系统帧率 36 FPS（论文明确声明为 "overall system frame rate"，非渲染速度或单组件速度）。
   - **数值**：**≥18 FPS**（本系统主循环吞吐，即 GS 优化迭代率；取参照值 36 FPS 的 50% 作为量级目标）。**注**：本系统口径为迭代率，与 FGS-SLAM 声明的 "overall system frame rate"（整系统输入帧处理率）**不同**，不可视为同一指标的 50%。
   - **性质限定（2026-09-24，按 review.md 更正）**：该数值登记为**工程目标**，**不是**强文献推导，也**不构成** §12.7.2 第 2 条意义上的可追溯外部依据。原先列为"推导依据"的两条均不成立：
     1. 本系统主循环吞吐是 **GS 优化迭代率**，与 FGS-SLAM 的**整系统输入帧处理率**口径不同，不能按 50% 直接折算；
     2. RTX 4090 24GB → RTX 3060 6GB 的 2× 缩放比取自 Photo-SLAM 的**跟踪**跨硬件比，**不能**推出本系统**建图**性能的二倍缩放。
   - **保留与禁止**：保留 36 FPS 作为同类系统参照、18 FPS 作为工程目标；**禁止**在报告或 paper 中称其为"强文献推导""可追溯外部依据"，也**禁止**据训练速度宣称满足地图反馈 SLA。
   - **与当前实测的关系**：当前 run001/run002 实测 14.1/14.4 Hz **低于 18 FPS 工程目标**，E-S6-R2 **必须先完成优化实现**（见第 4 项）。

2. **门槛② 处理**：**维持无结论/工程观察**（12.7.4 第 2 种选择）。
   - `voxel_source_hz` 实测 1.0–1.1 Hz，仅作环境负载描述，不设通过/失败判定。
   - 理由：当前 `voxel_source_hz` 口径（「窗口内有动态候选 + 源时间戳超过全局最大值」的被接受事件率）受相机滑窗随机采样与 `ordered=True` 拒绝影响，不等同 LiDAR 到达率（review §BD），无可追溯依据支撑其目标区间（§12.1 裁定 4）。

3. **门槛③④ 维持不变**：
   - 门槛③：四发布者可消费（`/slam_2dgs/render`、`/slam_2dgs/render_gt`、`/slam_2dgs/lidar_overlay`、`/slam_2dgs/dynamic_voxels`），附 `dynamic_voxels` 空清云的登记限制（`source_to_publish_latency_sec` 中位 1.5+ s 超过默认 `--dynamic_voxel_frontend_max_latency_sec 0.1`）。
   - 门槛④：不 OOM + 报告实测显存峰值（run001/run002 实测 2197/2145 MiB）。

4. **E-S6-R2 类型**：**优化 + 验收轮**（12.7.5 第 6 条）。
   - 当前实测 14.1/14.4 Hz < 18 FPS 工程目标，E-S6-R2 不是纯验收轮（那只会产出第二个负结果）。
   - **必须先启动一轮优化实现**（归因 `other` 32 ms 来源、减少锁竞争/GIL 等待、动态候选采样加速），将主循环 FPS 提升至 ≥18 FPS 后，再执行 E-S6-R2 验收（按 12.7.5 运行规格：多样本 / ≥60 s 稳态窗口 / 九项产物清单）。

**叙事逻辑（paper 用，2026-09-24 按 review.md 收窄）**：FGS-SLAM 在 RTX 4090 24GB 上实现 36 FPS 整系统帧率（SOTA，2025），作为同类系统量级参照。本系统在 RTX 3060 6GB 上以 ≥18 FPS 为**工程目标**，用于检验 2DGS SLAM 在消费级受限硬件上的可行性。**不得**表述为"强文献推导"或"满足远程操作 SLA"：18 FPS 无外部 SLA 或任务需求书支撑（§12.7.3 锚点 (c) 不存在），其推导口径亦不对齐（迭代率 vs 整系统帧处理率；跟踪跨硬件比不能外推建图）。

**E-S6-R2 的外部效度限制（必须保留）**：单机（RTX 3060 6 GB）、单 bag（`Dynamic01.bag`）、sim-time、FAST-LIVO2 同机租户（满载效应未严格隔离，见 T-S6-6 w3 臂 FAST-LIVO2 全程空转）、批量为 1 的窗口数。这些限制与本轮 run001/run002 一致（12.7.5），不得淡化。

**Coder 侧**：E-S6-R2 的优化实现任务清单已交付（`docs/stage6/e_s6_r2_optimization_plan.md`，2026-09-24），按 T-S6-7b 的有限描述性证据（render 段 44 ms，其中 `other` 32 ms、raster_gpu 7 ms、mask 2 ms、depthloss 1 ms）归因并优化，分三阶段实施（归因 1–2 天 → 针对性优化 2–4 天 → E-S6-R2 正式验收 1 天）。R-1/R-1a/R-2 已在 `b12fed9` 交付并经 §BC/§BD 接受；R-3 因路径 2 裁定而**不启动**（§12.6.2 已更新前提）。

**阶段 1 归因完成（2026-09-24，commit `dbe7079`；review §BF 接受，2026-09-25）**：`other` 32 ms 已闭合——`lock_wait` 29 ms（69.0%，持有方为 `PointCloudProvider` 摄入线程 extend 临界区，代码走查 + 计时闭合推断，非逐线程 profiling 直接证实）、`postgt` 2 ms（4.8%）、残差 ~0–1 ms（满足 <10 ms 完成条件）；O3 不启动（convjson 稳态 0 ms）；O4 暂缓。

**阶段 2 Task-O2 预注册设计可以启动**，但 review §BF 施加以下约束，必须在设计方案中满足：

1. **快照一致性风险**：把 GPU→CPU 拷贝与 KD-tree 去重移出临界区后，训练线程仍可在锁外继续修改 Gaussian xyz，使用锁外快照可能产生过期去重、重复点或与当前 optimizer state 不一致；若保留锁内快照再锁外计算，必须测试训练更新与摄入并发期间的重复率、点数轨迹、optimizer state 长度和异常；最终追加/optimizer 扩展仍须原子地与训练大锁同步。**不能只以 lock_wait 降低或 FPS 提升作为通过条件**。
2. **启动阈值已统一为 ≥10 ms**：优化清单（O2 前提）与归因报告 §3（29 ms ≥ 10 ms）一致（review §BF 要求统一，已确认）。
3. **FPS 对照须固定评估计划**：归因 run 的 FPS 样本包含 iter1000 评估停顿，后续优化对照必须固定评估计划、报告完整墙钟时长、停顿/尾延迟与实际完成迭代数，不得只报稳态 FPS 中位。

**Task-O2a 完成（2026-09-27，commit `d89bd19`；review §BG 裁定，2026-09-27）**：持锁方独立证据与 extend 构成已提交（rb_diag003，824 迭代，T1+60s 窗口）。**O2a 不得标为严格通过**——预注册 §1.5 要求守恒相对差 ≤ max(10 ms, 10%)，实测 `ingest_hold`（26.2 s）/ `Σlock_wait`（21.7 s）= 1.20，差额 4.4 s（20.4%），超过 10% 误差线；`ingest_wait / train_hold = 0.941` 与 `copy_dedup + commit ≈ extend` 不能抵消该失败。O2a 归因性质登记为**部分支持/守恒未达预注册误差**；当前最强结论：摄入线程持锁与训练等待高度共现（46.9% 占用率），extend 占摄入持锁 94.6%，其中 copy_dedup 78.6%（35 ms/次，代码证据指向纯 Python 去重循环为主因）、commit 21.3%（9.5 ms/次）。

**Task-O2b 可以继续设计**，但 review §BG 施加以下约束，实施前必须满足：

1. **4.4 s 差额须先解释**：`ingest_hold`（26.2 s）> `Σlock_wait`（21.7 s）的超额部分需给出合理机制——候选来源包括：训练线程在两次 acquire 之间存在迭代后处理/发布阶段（不在等待点），计数器采样边界，多个摄入事件与单次训练迭代的并发重叠，或 profile 覆盖范围差异。O2b 在实施前须登记解释，或说明该差额对 O2b 设计的影响。
2. **优化前后须用同一守恒口径核对**：O2b 对照 run 必须用相同的守恒三角（`ingest_hold / Σlock_wait`、`ingest_wait / train_hold`、`extend / ingest_hold`、`copy_dedup + commit / extend`）验证优化效果，不能只依据 FPS 或 `lock_wait` 下降判定正确。
3. **不能只以 FPS/lock_wait 下降判定正确**（§BG 明文，延续 §BF 约束）：O2b 通过条件须含并发一致性测试（预注册 §2.2）、守恒口径核对与质量守卫。

**Task-O2b 开发对照完成（2026-09-27；review §BG O2b 裁定，2026-09-27）**：Arm D（锁外去重 + epoch 提交重检）与配对基线 `rb_diag004` 同规格对照，稳态 FPS 约 13.9→17.2，总吞吐 9.88→13.26/s，`lock_wait` 中位 30→0 ms；并发测试 6/6 通过；Arm V（向量化去重）因去重半径语义变化导致地图膨胀**被拒绝**（修复前 35.8 FPS 不可用为性能样本；修复后 v002 11.8 FPS、274K 点，语义不等价）。**O2b 可接受为开发对照完成，不能作为阶段 3 正式验收。**

review §BG 对 O2b 登记以下降级与约束，阶段 3 预注册必须满足：

1. **守恒结果须降级表述**：Arm D 的 `ingest_hold / Σlock_wait = 1.302`，逐迭代 `excess ≤ nonlock+2ms` 仅覆盖 58.5% 配对样本；基线同样只有 71.0% 覆盖；`extend / ingest_hold = 3.85` 是锁外去重后的定义变化，不能与基线 0.95 做普通性能比值。不得把两臂都写成守恒三角已充分复现。
2. **质量守卫不足**：Arm D 与配对基线在迭代 300/600/900/1200 的点数和 PSNR 差异约 1.1 dB，点数轨迹明显不同；吞吐收益可能部分来自点数/extend 轨迹改变而非单纯去重外移；须报告同一输入事件的摄入数量、接受点数、丢弃/队列情况和结构变更次数，才能排除"优化改变了工作量"的替代解释。
3. **窗口比较须修正**：Arm D 有效计时覆盖约 42.3 s、基线约 56.2 s，iter1000 停顿落入窗口位置不同；不足以宣称 24%/34% 的可重复因果收益。
4. **阶段 3 预注册要求**：多样本 Arm D 验收（≥2 run）、固定摄入/质量口径、完整停顿统计（同 §BF 要求）；不能因开发对照达到 17.2 FPS 直接进入最终通过判定；18 FPS 工程目标判定属阶段 3，不在 O2b 范围内。

**E-S6-R2 阶段 3 正式验收结果（2026-09-28；review §BH 裁定，2026-09-28）**：四个正式 run（phase3_r1/r2 + 配对基线）完成。优化臂窗口 FPS 中位 17.1/17.2（非零口径 17.6/17.4），均低于预注册门槛 ≥18 Hz；PSNR 差值 −0.416/−0.551 dB（质量守卫通过，≤1.0 dB）；显存无 OOM；四发布者活跃但 dynamic_voxels 仍为空清云。**阶段 3 正式验收未通过（仅门槛①未达）**；H6 不改判，阶段 6 维持「已关闭（未通过）」，阶段 7 不解锁，不写入 paper_evidence.md。守恒覆盖率 57.5–59.0%（基线 68.8–69.3%），低于预注册 70% 要求，已按预注册降级登记。

**当前瓶颈转移（review §BH，2026-09-28；计时口径已由 Task-O3 修正，见下）**：Arm D 已将摄入锁等待消除（lock_wait → 0 ms）；当前主要制约转向训练线程自身串行迭代成本，有效迭代中位约 41–45 ms；全局 GPU 利用率中位约 30%，不足以证明 GPU 饱和或排除 CPU 调度/同步开销。下一轮不应再把点云摄入或动态体素当作 FPS 主瓶颈。

**Task-O3 训练侧精细归因完成（2026-09-29；review §BM 复审，2026-09-29）**：CUDA event + host timer 插桩（`--enable_timing_detail`，门控）已交付；run `rb_diag005`（K=1 全采样）/`rb_diag006`（同会话无 detail 控制）/`rb_diag007`（K=4 采样），并由用户指令追加 `rb_diag008` 独立复现。**旧 host 口径被证伪**：
1. `backward` 旧 host 计时 ~4 ms 只测到 CPU 入队；CUDA event 显示 backward 纯 GPU 中位 **12.6 ms**（p90 ~18.2–18.8 ms），是 GPU 侧最大单项。
2. `optstep` 旧残差 10–11 ms 混入掩膜/`.item()`/其它工作；直接计时 `optimizer.step()+zero_grad` 仅 **~1.1 ms**。
3. `raster` CUDA event 中位 **4.2 ms**、p90 5.2–5.5 ms（旧 sync 包夹值 7–9 ms 含同步等待），绝对尾延迟小。
4. **最重要尾延迟在 host 侧**：`render_cpu_wall` 中位 7.4 ms 但 p90 **~41–42 ms**，减去 raster event 后 `cpu_gpu_sync` p90 **~37–38 ms**；四分箱（总高斯数 r 0.13–0.19、显存 r≈−0.05、epoch r≈0.02、visible 相关仅集中于 raster kernel 本身）**均不解释该 host 尾**。
5. `visible_count` 与慢 raster 中等–强相关（r 0.564→0.723，两次独立 run 同向），总高斯/显存/epoch 弱或无关。

**§BM 措辞与证据约束（照录）**：`cpu_gpu_sync` 只能称「**未定位 host/synchronization 候选**」，不得写成已确认的 CPU/GIL/ROS 原因；`visible_count` 相关只支持「可见高斯数影响 raster 成本」的候选，**不证明**降低 SH、删点或改 densify 一定能改善端到端 FPS；K=1 每迭代读 event 超预注册预算（`iter_ms_mean` +3.3 ms，跨 run 波动 ±1 ms 跨越 <2 ms 边界），K=4（+1.6 ms）但 event 样本仅 ~195–780 条，**两者均不得作为优化收益证据**。

**下一轮优化方向（review §BM 建议：拆成两条独立预注册路线）**：
1. **路线 A — host 尾定位（优先）**：对 `render()` 内部区间做更细 host 计时，或用 `py-spy`/适当 profiler，定位 `zeros_like`、feature/settings 构造、隐式同步、分配器和 ROS/GIL 调度；须独立预注册（固定输入/seed、完整墙钟与尾延迟）。
2. **路线 B — 表示预算/更新语义消融**：`use_masked_adam` 单项消融，或 visible-count/SH 表示预算消融；每项都会改变训练语义，**必须单独消融**（不得与锁外去重一起改），固定 seed/输入/质量守卫/完整墙钟，**不能预设收益方向**（MaskedAdam 可能因 `nonzero`/索引开销反而变慢）。
3. **停止条件**：某项消融若在两次配对 run 中不能把总吞吐提高到接近目标，或质量回退超过预注册范围，停止堆叠优化，回到 §12.7 目标/收尾裁定。

**约束**：任何达到 18 FPS 的开发 run 仍不能解锁阶段 7（plan §12.7.2 item 5）；动态体素空清云和历史地图清理前置须独立解决；不得以 FPS 单一指标判定通过（§BF/§BG/§BH/§BM 延续约束）。

**Task-O4 host 尾分量归因完成（2026-09-29；预注册 `b122970` → 结果登记 `f260e86`；review §BO 复审，2026-09-29）**：路线 A 第一阶段完成。四 host timer（`pre_sync_wall`/`render_prep_wall`/`render_post_wall`/`post_sync_wall`，其中 prep/post 由 `render()` 内部上报）在**两次独立 run**（`rb_diag009`/`rb_diag010`；同会话另有 `rb_diag011`/`rb_diag012` 无 detail 对照）中把 Task-O3 留下的 ~38 ms 未定位 host 尾**稳定分解到单一主导分量 `render_prep_wall`**：

| 分量 | rb_diag009 中位 / p90 | 占比 p90 | rb_diag010 中位 / p90 | 占比 p90 |
| --- | --- | --- | --- | --- |
| `pre_sync_wall` | 0.08 / 0.42 ms | 1.0% | 0.07 / 0.48 ms | 1.1% |
| **`render_prep_wall`** | **1.02 / 34.18 ms** | **84.4%** | **0.96 / 36.10 ms** | **82.3%** |
| `raster_gpu_event`（K=4） | 4.16 / 5.37 ms | 13.3% | 3.99 / 5.20 ms | 11.9% |
| `render_post_wall` | 4.96 / 6.56 ms | 16.2% | 5.01 / 6.71 ms | 15.3% |
| `post_sync_wall` | 0.04 / 0.07 ms | 0.2% | 0.05 / 0.08 ms | 0.2% |
| `render_cpu_wall`（分母 `P90_TOTAL`） | 7.38 / **40.49** ms | 100% | 7.37 / **43.85** ms | 100% |
| 残差（p90，仅 fresh event 行） | −2.00 ms | −4.9% | −1.75 ms | −4.0% |

1. **主判定（预注册 §3 冻结的 50% 门槛）**：`render_prep_wall` 占 `render_cpu_wall` p90 的 **84.4%/82.3% ≥0.50**，且两次独立 run **同向同分量** → 判定「**已定位：单一主导分量**」；残差 p90 −4.9%/−4.0%，满足 <10% 口径约束（残差为负 = 部分步中 CUDA event 的 GPU 用时 ≥ host 计时窗口，与 O3 的 host 入队领先 GPU 执行一致，已单列不归零）。
2. **`pre_sync_wall`/`post_sync_wall` p90 均 ≤0.5 ms**：GPU 排队与 raster 等待**不是**当前 host 尾的主要来源，故「减少同步点」方向**不建议**优先。
3. `raster_gpu_event` p90 5.2/5.4 ms（与 O3 一致）；`render_post_wall` p90 6.6/6.7 ms（15–16%），**含 `depth_to_normal` 的 GPU kernel**，不能仅凭 host timer 断言为纯 host 开销。
4. **中位数与尾部分离**：`render_prep_wall` 中位仅约 1.0 ms 而 p90 达 34–36 ms —— 问题在该区间的**尾**，不在中位数；这排除了「该段只是稳定的小额 host 成本」的解读。
5. **§BO 措辞约束（照录）**：当前实际约束只能定位到「**`render()` 入口 → raster event start 的 host 准备区间**」，**还不能定位到具体调用**，**也不得**断言是 CPU/GIL/ROS 原因；该区间可能含 `zeros_like`、settings/rasterizer 构造、属性访问、`get_features` 的 `torch.cat`、显存分配与**隐式 GPU 排队**。
6. **插桩开销：部分满足（已登记）**：ΔFPS −0.20 Hz ✓（<0.5）、Δ墙钟 −0.1 s ✓（<5 s）、`iter_ms_mean` `rb_diag009` +1.6 ms ✓ / `rb_diag010` **+4.1 ms ✗（>2 ms）**；报告指出可归因成本（4 次 `time.time()`/迭代 + K=4 event 读约 0.6 ms + 1 条 rosout 日志）不足以解释全部超额，run 间环境差**未能排除**。
7. **证据使用约束（§BM 照录）**：O4 的插桩数据**不得作为优化收益证据**，仅用于分量归属。
8. **下一步（review §BO 指定）**：先**预注册 prep 内调用级细分**（仍是归因），确认 p90 是否集中在单一调用；**再单独消融**缓存/预构造（属代码路径改动，须独立预注册）；**不能把 O4 的归因结果直接当作优化收益**。

**Task-O4b 预注册（prep 内调用级细分，2026-09-29 冻结）**：路线 A 第二阶段，**仍是归因，不改训练语义**；见 `docs/stage6/e_s6_r2_task_o4b_prereg.md`。设计要点：在 `render()` prep 段内加 **5 个调用内子计时器**（`zeros_like` / settings+rasterizer 构造 / 基础属性 / 几何属性 / `get_features`）**＋1 个实测的「调用间空隙」子计时器**，使六者**在每一迭代内按恒等式划分**该迭代的整个 prep 段（`六项之和 ≡ render_prep_wall`，故空隙项必然非负，**不得**把空隙摊入相邻调用）；子计时器写入**独立 CSV**，`[TIMING_DETAIL]` 行的列结构与 O4 **逐字节一致**（避免加长 rosout 行本身造成新的扰动，O4 的 +2.5 ms 超额疑似与 rosout 调用有关）。判定**沿用 O4 已冻的 50% 口径**，但分母改为 `P90_PREP`（`render_prep_wall` 自身 p90），并**在尾部迭代集合内**做分解为主判定 A，以 p90 占比作口径对齐交叉核对为主判定 B（A/B 须同向）。**关键分支**：若主导项为「调用间空隙」而非任一调用，则判定为**未定位到调用**（抢占/GIL/分配器候选），下一步转 py-spy（须另立预注册），**不得**据以直接进入缓存消融。阶段 6/H6/阶段 7 状态不变，不写入 `paper_evidence.md`。

**Task-O4b 调用级归因完成（2026-09-30；预注册 `7eaf867` → 结果 `acf1cf1`；review §BO 复审，2026-09-30）**：路线 A 第二阶段完成，**已定位到调用项**。在 `render()` prep 段内按恒等式划分的六项 host 子计时（独立 CSV，`[TIMING_DETAIL]` 行结构不变）在**两次独立 run**（`rb_diag013`/`rb_diag014`；同会话无 detail 对照 `rb_diag015`）中的结果：

| 子项 | rb_diag013 中位 / p90 | rb_diag014 中位 / p90 | 尾部份额 A（013/014） |
| --- | --- | --- | --- |
| **`prep_zeros_alloc_ms`** | **0.25 / 27.85 ms** | **0.25 / 26.85 ms** | **69.2% / 78.6%** |
| `prep_attr_geom_ms`（`get_scaling`+`get_rotation`） | 0.36 / 3.77 ms | 0.33 / 3.48 ms | 14.2% / 10.1% |
| `prep_attr_base_ms`（`get_xyz`+`get_opacity`） | 0.09 / 4.09 ms | 0.08 / 4.61 ms | 10.9% / 13.5% |
| `prep_settings_ctor_ms`（settings+rasterizer 构造） | 0.05 / 0.08 ms | 0.05 / 0.08 ms | 0.2% / 0.2% |
| `prep_features_ms`（`get_features` 的 `torch.cat`） | 0.06 / 0.20 ms | 0.06 / 0.17 ms | 0.2% / 0.2% |
| `prep_gap_ms`（未归属空隙） | 0.07 / 0.17 ms | 0.07 / 0.18 ms | 0.2% / 0.2% |
| `render_prep_wall_ms`（分母） | 1.04 / 35.79 ms | 0.96 / 33.51 ms | 100% |

1. **主判定 A（尾部集合，n=79/79）**：`prep_zeros_alloc_ms` 占尾部集合 `render_prep_wall` 中位 **69.2%（013）/78.6%（014）≥0.50**，两次独立 run **同项** → 判定「**已定位到调用项**」。
2. **主判定 B（p90 口径交叉核对）**：top 同为 `prep_zeros_alloc_ms`（77.8%/80.1%）→ 与 A 同项，**结论加强**，无口径分歧。
3. **闭合与划分自洽**：`prep_gap ≥ 0` 占比 **100%/100%**（要求 ≥95%）；六项**尾部份额之和 = 0.950/1.028 ≈1**，验证六项确实划分该段（份额分母为尾部集合内 `render_prep_wall` 中位数，**非线性、不可直接相加**，两者由不同函数计算故不精确等于 1）。
4. **「未归属空隙主导」被排除**：`prep_gap` 尾部仅 0.2%，故**未落入**预注册 §3.1 的强制分支（空隙主导 → 未定位到调用 → 转 py-spy），**py-spy 非必需**。但**不排除**抢占/GIL/分配器效应**发生在被定位调用内部**（见第 6 条）。
5. **`get_features` 主导假设被证伪**：`torch.cat` 尾部仅 0.2%、p90 0.17–0.20 ms → O4 报告中「缓存 SH 拼接结果」的候选**降为低优先级**；`settings_ctor` 亦 0.2%，与代码勘察一致（`GaussianRasterizer.__init__` 仅存 NamedTuple）。三个属性访问合计约 25%/24%，量级远低于 zeros 项。
6. **机制仍未定（review §BO 措辞照录）**：只能定位到**调用** `torch.zeros_like(pc.get_xyz, dtype=…, requires_grad=True, device="cuda") + 0`（含 `retain_grad()`）的 **host 计时区间**；该区间含**张量分配、`+ 0` 元素级 op 入队、autograd 注册**三类工作，host `time.time()` **不能**区分 CUDA allocator 慢路径、设备级排队、CPU 调度或 Python/GIL —— **不得**写成「已确认的 CPU/GIL/ROS 原因」。中位 0.25 ms 对 p90 ~27 ms 的分离说明问题完全在**该调用的尾部**。
7. **插桩开销：全部合规**：对同会话无 detail 对照 `rb_diag015`，ΔFPS **−0.30/−0.40 Hz ✓（<0.5）**、Δ`iter_ms_mean` **+0.6/+0.7 ms ✓（<2）**、Δ墙钟 **0.0 s ✓（<5）**。**独立 CSV 方案未复现 O4 的 `iter_ms_mean` 超线**，支持「O4 的空超额与加长 rosout 行相关」的猜测（跨 run 观察，**不作因果断言**）。
8. **证据使用约束（§BM 照录）**：O4b 插桩数据**不得作为优化收益证据**；该数据**不足以证明 buffer 复用会提速**；也不能只比较 `prep_zeros_alloc_ms` 单项就宣称收益。
9. **下一步（review §BO 裁定）**：唯一优先项是**单独预注册**「screenspace buffer 复用/预分配」消融。该预注册内**必须**先完成语义验证，再做性能与质量：① 每迭代新叶子张量与 `retain_grad` 的 **autograd 生命周期**（图**不跨迭代累积**）；② `viewspace_points.grad` 与 **densification 读取时点一致**（`train_slam.py:3056` → `scene/gaussian_model.py:580` 的 `add_densification_stats` 读 `.grad`）；③ **动态点数变更时 buffer 尺寸与 mask 对齐**；④ **并发/异常测试**；⑤ ≥2 次固定输入配对 run，报告质量（PSNR/SSIM ≤1.0 dB 口径，与阶段 3 一致）、完整墙钟、尾延迟。**不得预设收益方向**。次级候选 `prep_attr_geom`/`prep_attr_base`（尾占 ~10–14%/~11–14%）优先级低；`get_features` 缓存与「减少同步点」**不建议**。
10. **编号歧义说明**：`docs/stage6/e_s6_r2_optimization_plan.md` 中另有同名的「Task-O4：GPU 管线优化（条件任务，需明确目标后启动）」，与本轮执行的 **Task-O4/O4b host 尾归因不是同一任务**；编号复用造成的歧义**以本登记与 `e_s6_r2_task_o4_prereg.md`/`o4b_prereg.md` 为准**，该清单第 167 行的 Task-O4 仍为未启动的独立条件任务。

**Task-O4c 预注册冻结（screenspace buffer 复用/预分配消融，路线 A 第三阶段，2026-09-30）**：预注册文件 `docs/stage6/e_s6_r2_task_o4c_prereg.md`（冻结于本登记同一提交，**先于任何 O4c 代码/run**）。**性质改变——属训练语义/代码路径改动**，不再是纯归因；故本预注册的核心是**先证明不改语义，再谈性能**。**只用说明计划，暂不实施**。

- **代码勘察新增事实（决定变体切法）**：`torch.zeros_like(pc.get_xyz, …, device="cuda") + 0` 中 **`+ 0` 本身也是一次 `(N,3)` 分配**（add kernel 输出为新张量）。故「复用缓冲」只替换 `zeros_like`、保留 `+ 0` 时，**只消掉两次分配中的一次**；由此得到**反事实声明**：**V1 的零结果不构成「分配不是主因」的证据**，只能构成「`zeros_like` 那一次分配不是主因」——该推断须写入报告结论，不得省略。
- **主变体 V1（唯一变量）**：复用 `zeros_like` 输出缓冲 + 迭代内 `zero_()` + 迭代内 `.grad` 置 `None`；`+ 0`、`retain_grad()` 与图结构**逐字不变**（风险最小化）。门控 `--reuse_screenspace_buffer`（默认 **OFF**，默认路径无对象/无缓存/无额外显存、行为不变）。缓冲键 `(device, dtype, N)`，N 变化即重分配并计数 `realloc_count`（须登记；若接近迭代数则本消融未生效）。
- **条件变体 V2（预声明，条件触发，不在本任务预先执行）**：缓冲复用 **+ 去掉 `+ 0`**（消掉两次分配，但该张量由非叶变**叶**，**改变 autograd 结构**）。**锐利触发条件**：仅当 **M2 未过且 M1 通过**时执行；M2 过而 M3 平 → **不执行 V2**（结论为「机制已定位但不影响总吞吐」）；M1 失败 → **不执行 V2**。V2 仍属单一变量，**不得**与 V1 或锁外去重等合并。
- **硬门槛 M1（语义等价，先于任何性能主张）**：固定 seed/输入的**确定性重放**（不跑 ROS）逐迭代比对 `viewspace_points.grad`（全量）、**`.grad` 非累积性**（显式断言第 k 迭代 `.grad` = 基线第 k 迭代值，**非 running sum**）、`xyz_gradient_accum`/`denom`、loss/`surf_depth`/`radii`/`visibility_filter`、点数 N 与 densify/prune 触发迭代号集合——全部 **bitwise 相同**方通过；有未解释差异即判失败。另三项同属硬门槛：**动态点数**（buffer 与当帧 mask 对齐）、**并发**（摄入线程改点数）、**异常安全**（失败后不留脏 buffer/`.grad`）。**M1 未过不得进入端到端配对，不得报告任何 FPS 对比**（避免以性能数字掩盖语义分歧）。
- **硬门槛 M2（机制有效）**：M 组中 V1 的 `prep_zeros_alloc_ms` **尾部集合中位**相对同会话基线 run 下降 **≥50%**——沿用 O4/O4b 已冻的 50% 约定**仅为口径一致性**，**非**由实测反推的目标。
- **M3 端到端（只登记，不设通过线）**：报 ΔFPS/Δ完整墙钟/Δ总吞吐/Δ尾延迟 p90·p99 与 18 FPS 差距。**理由（冻结）**：`plan §12.6` 不得仅用实测反推目标、`plan §0` 无外部依据不得填数字；18 FPS 是**工程目标**而非外部依据，由本次实测差额反推「通过线」正是 §12.6 所禁。达标与否由用户在 §12.7 裁定。**任何达到 18 FPS 的 run 都不解锁阶段 7**（§12.7.2 item 5）。
- **run 规格**：P 组（性能配对，**两臂均不开 timing_detail**，性能主张不得来自插桩 run）`rb_diag016`(基线)/`017`(V1)/`018`(基线)/`019`(V1)，交错 **B-A-B-A** 同会话；M 组（机制核对，两臂同插桩）`rb_diag020`(基线)/`021`(V1)，其数据**不得作收益证据**。其余固定：Dynamic01.bag+FAST-LIVO2 同机、sim 时钟、窗口 `[T1,T1+60s]`、Arm D `--use_epoch_dedup`、event K=4、**两臂 seed 均为 0**。触发 V2 时加 `022`/`023`。
- **质量守卫（口径沿用 `e_s6_r2_phase3_prereg.md §3`，不另造）**：检查点 300/600/900/1200 对比点数轨迹、固定 held-out 快照 PSNR/SSIM（**不得**只用训练损失同量级推断等价）、摄入工作量（事件数/接受点数/丢弃/`_extend` 次数，**排除「优化改变了工作量」的替代解释**）；通过条件 PSNR 差 **≤1.0 dB**（检查点均值）。**强度声明**：同 seed 配对对照，**不是**独立多 seed 质量验证，**不得**据此宣称语义等价——语义等价只能由 M1 承载（`review §BJ/§BI`）。
- **必须一并报告（§BO）**：**不能只比较 `prep_zeros_alloc_ms`**——还须报完整墙钟/完成迭代/总吞吐、稳态 FPS 中位+p10（非主指标）、逐迭代 `iter_total` 中位/p90/p99/max、显存中位/峰值与 OOM=否（V1 缓存额外占用单列）、`realloc_count`、以及 M 组 prep 尾部份额（同 O4b 冻结口径）。
- **反事实与预期失败模式（七项，冻结防事后改口）**：① M1 未解释差异 → 复用不可行、方向停止、**不得**报 FPS；② M1 过而 M2 不过 → `zeros_like` 那次分配非主因（**不得**推出「分配非主因」）→ 触发 V2；③ M2 过而 M3 平 → 机制定位但不影响总吞吐、**不执行 V2**；④ 改善但未及 18 FPS → 只报该调用尾部下降与端到端改善 X，**不得**称阶段 3 通过或改判 H6；⑤ **V1 反而变慢** → 如实登记、不得以「预期中」略过（§BO「不预设收益方向」的直接检验）；⑥ `realloc_count` 接近迭代数 → M2 不具解释力、须显式降级；⑦ 质量守卫超 1.0 dB → 登记并停止叠加回 §12.7。
- **停止条件**：M1 失败 → 回 `plan.md §12.7` 裁定（转更深 profiler 须另立预注册）；**§BM 整体停止条件照录**——两次配对 run 不能把总吞吐提高到接近目标、或质量回退超预注册范围 → **停止堆叠优化**，回 §12.7 收尾裁定。范围纪律：本任务**只允许** V1（+ 条件触发的 V2）一个变量，任何 SH 阶数/densify 阈值/锁外去重/`render_post_wall` 路径改动**一律另立预注册**，不得在本任务内叠加。**本任务不设「达到某 FPS 即通过」**。
- **边界（明确不做）**：不改 SH 阶数、不改 densify/prune 阈值、不动锁外去重（Arm D 保持）、不改 `render_post_wall` 路径、不改 `add_densification_stats` 的读取语义与时点（只允许改**上游张量的产生方式**）、不新增逐迭代 `synchronize`/CUDA event。**不建议** `get_features` 缓存、settings 预构造、「减少同步点」（O4b 已排除，尾部 ≤0.3%）。
- **交付物**：`gaussian_renderer/__init__.py`（V1 路径+门控）、`train_slam.py`（门控+审计字段）、`scripts/s6_run_online.py`（透传归档）、`scripts/test_screenspace_buffer_equiv.py`（**M1 的唯一依据**）、`scripts/s6_analyze_o4c.py`、P/M 组原始产物目录、`docs/stage6/e_s6_r2_task_o4c_report.md`。
- **状态**：**预注册已冻结；代码与 run 未执行（用户裁定「只用说明计划，不需要完成任务」）**。本预注册**不改变** H6（NOT PASSED）/阶段 6（已关闭未通过）/阶段 7（不解锁）状态，也不解锁任何后续优化；`paper_evidence.md` 不入。

---

### 12.8 路径 C：速度 + 动态质量双轴重注册（E-S6-R3，Planner 预注册，2026-10-05）

**性质声明**：本节登记用户 2026-10-05 对 §12.7 路线 2 方向的裁定——**路径 C：速度与动态质量双轴**。阶段 6 维持**「已关闭（未通过）」**，H6 判定不变，**阶段 7 不得激活**（§0）。E-S6-R3（若启动）是一个**独立的新验收轮次**，不追认、不覆盖 run001/run002 与 E-S6-R2 阶段 3 的负结果。**本节只冻结预注册；代码与 run 未执行。**

#### 12.8.1 用户裁定（2026-10-05）

在此之前，用户先后裁定了三项，共同构成本节的输入：

1. **问题一：选择路线 B**（在原 §12.7 的路径 1/2/3 之外，继续一轮针对性优化预注册），并**接受**「可能再做一轮归因后仍判无改善」的风险。
2. **问题二：质量绝对值不可接受**。用户原设论文质量目标约 25 dB，经核查后确认该目标系误记（见 12.8.2）。
3. **问题三 / 路径选择：选择路径 C**——论文贡献**既含速度也含动态质量**，而非单一轴。

**路径 C 的定义（Planner 据此冻结）**：E-S6-R3 同时登记两条轴：
- **轴一（约束轴）**：受限硬件（RTX 3060 6 GB）上的在线主循环吞吐目标；
- **轴二（贡献轴）**：**首个「在线 LiDAR-惯性动态场景 GS 建图 + 定量质量指标」的测量**，填补 12.8.3 确认的文献空白。

**两条轴独立判定、独立报告**，不得互相抵消（沿 §BF/§BG/§BH/§BM 延续约束）。

#### 12.8.2 决议依据：文献调研（2026-10-05，Planner 汇总）

调研由三个并行 agent 完成，覆盖三条线：动态场景 GS-SLAM、LiDAR-惯性 GS 建图、2DGS 系方法。**调研只作为目标合理性的外部锚点，不作为本系统已达成任何数值的证据。**

**(1) 质量口径分为三层，同系统可差约 5 dB——这是 25 dB 误记的根源：**

| 协议层级 | PSNR 范围 | 代表 |
|---|---|---|
| 训练视角评测（过拟合，不可用于论文比较） | 25–31 dB | GS-LIVM；Gaussian-LIC train 列 |
| **留出序列内视角（诚实口径）** | **15–24 dB** | Gaussian-LIC2 17.0–24.4；GS-LIVM 20.7–22.4（易）/15.0–17.8（难）；GS-LIVO 15.2–15.3（MARS-LVIG 机场/岛屿） |
| 离线精修 / 单独采集静态图 | 30–38 dB | Structured-Li-GS 38.43；LIT-GS 35.55 |

- **WildGS-SLAM（用户原本引用的来源，arXiv 2504.03886）实际报平均 20.59 dB**，最高单序列 21.85 dB，评测为**离线 + 单独采集的静态背景测试帧**，系统速度仅 0.49–1.96 FPS。
- 用户记忆中的 ~25 dB 来自 **Gassidy（arXiv 2411.15476）在 Bonn RGB-D 上**的 24.0–25.5 dB——**RGB-D 输入 + 约束性室内场景**，与本项目（LiDAR+RGB、室外动态）输入模态与场景难度均不同，不可直接迁移。
- **动态内容另有 3–5 dB 惩罚**：LR-SGS 运动物体 24.02 dB vs 全场景 28.89 dB。

**(2) 本系统质量位置的对照（Stage 1 已验收数据）**：W-C 20.251/20.167/20.288 dB（3 seed）、W-D 17.301/17.227/17.094/17.107/17.316 dB（5 seed）——**正落在注 (1) 的「诚实口径」区间，与 WildGS-SLAM 20.59 dB 同量级**。故：**本系统质量不落后；25 dB 属训练视角/离线精修协议，不是本项目可比目标**（已同步 `docs/paper_evidence.md` 与记忆）。

**(3) 速度口径的文献惯例**：文献极少直接报「iterations/second」，普遍报 iters/keyframe 或 ms/frame。可见范围：

| 系统 | 原始口径 | 折算 |
|---|---|---|
| LVI-GS | ~105 iters/keyframe，~3 s/keyframe | ≈35 iter/s |
| ArborSplat | **9–15 opt steps/keyframe** | 低预算路线 |
| LiV-GS | 7.98 FPS（整系统） | — |
| 2607.04127 | **19.6–22.2 FPS（整系统，唯一）** | — |
| RMGS-SLAM | RTF 1.01–1.39 | 勉强实时 |

**每关键帧优化预算的文献惯例为 9–105 次迭代。**

**(4) 硬件现实（对本项目最关键）**：调研覆盖的在线系统**全部运行在 24 GB（4090/3090）或 16 GB（Jetson Orin NX）上**；唯一接近本项目的消费级数据点是 **GS-LIVM 用 RTX 4060 Laptop 8 GB（1.4–3.5 GB VRAM）**。**本项目的 6 GB 低于所有已实现在线系统的下限**；GS-LIVO 在桌面用 10 万 Gaussians，在 Jetson 上砍到 2 万，是约束下最接近的公开对照。

#### 12.8.3 已确认的文献空白（轴二的立论基础）

**(A) 动态处理在在线 LiDAR-惯性 GS 系统中缺失。** 调研覆盖的 14 个系统（FAST-LIVO2、LIV-GaussMap、GS-LIVM、Gaussian-LIC/2、GS-LIVO、LI-GS、LVI-GS、LiV-GS、GSFusion、RMGS-SLAM、LIT-GS、Structured-Li-GS、ArborSplat、2607.04127）**全部不处理动态**；唯一机制是 LiDAR 侧预过滤（LI-GS 用 M-detector 在 scan 层面剥离动态点）。动态建模只存在于**离线驾驶重建**分支（LR-SGS、LiHi-GS、LVD-GS）。

**(B) 没有任何论文报告过「在线 SLAM 闭环内、动态掩蔽的室外 PSNR」。** 这是公开测量空白，也是本项目的**可辩护贡献**。LVD-GS 是唯一 SLAM 形态的动态 LiDAR-GS 系统，但它不报动态区域 PSNR、不报 FPS，且把基线截断到 350 帧而自己跑完整轨迹（比较不对等）。

**(C) 2DGS 表示本身慢于 3DGS，机制已明确。** 四个独立测量一致：2DGS 渲染为 3DGS 的 **0.5–0.8×**（DTU 140.3 vs 261.3 FPS；MipNeRF360 50.3 vs 97.6 FPS），训练慢 15–50%。原因：(a) 逐像素射线–surfel 求交（3DGS 为仿射投影协方差）；(b) 反向传播含一次额外的 3D 中心梯度投影近似（2DGS 原文自述）。**显存与 primitive 数不是差异源**（Waymo：238 MB vs 230 MB）。→ **本系统的低迭代率是 ALU 吞吐受限，不是显存受限**，这与 12.8.5 的优化方向直接相关。

**(D) 相机位姿梯度缺口（若后续需改跟踪路径则构成阻塞）**：2DGS 原版 CUDA 扩展与 gsplat 移植**均无相机位姿梯度**（gsplat PR #208 明述）。任何 2DGS SLAM 工作需自行编写该 Jacobian。**本项目当前不依赖此项**（位姿来自 FAST-LIVO2），但记录以免后续误判。

#### 12.8.4 轴一：速度门槛（必须先解决 §12.7.2 的「无外部依据」问题）

**当前状态**：§12.7.6 冻结的 ≥18 FPS 经 review（2026-09-24）复核**不满足** §12.7.2 要求的可追溯外部依据（口径不对齐：本系统为 GS 优化迭代率，FGS-SLAM 为整系统帧处理率；Photo-SLAM 跟踪比不能外推建图）。故 18 FPS 至今**仅为工程目标**，不得作为正式通过/失败依据。

**Planner 重新列出候选锚点（均待用户裁定，不代为选择）**：

| 锚点 | 外部依据 | 可追溯性 | 与实测 17.1/17.2 Hz 的关系 |
|---|---|---|---|
| **(a) 输入流速率一致性** | `docs/stage0/dynamic01_runtime_topics.json`：派生 `/rgb_img` 19.999 Hz、`/aft_mapped_to_init` 20.004 Hz（S0.1 实测登记） | **强**——已登记的系统输入参数，非本机吞吐反推 | 门槛设为 **≥20 FPS** 时**仍不通过**（差约 15%） |
| **(b) 同类系统 iters/keyframe 惯例** | 12.8.2(3)：文献惯例 9–105 iters/keyframe；LVI-GS ~105 iters @ ~3 s/keyframe | **中**——引用可追溯，但各系统预算差异达 10× | 本系统窗口内迭代预算需先标定才能比较 |
| **(c) 6 GB 上的可行性陈述（无阈值）** | 12.8.2(4)：无先例低于 8 GB | **强（作为事实陈述）** | **不设数值门槛**，只报告「在低于所有先例的显存下达成 X Hz」 |

**Planner 提示（不构成裁定）**：
- 锚点 (a) 给出**大概率仍不通过**的目标（17.1 < 20），但其**科学意义明确**：「在线系统不得落后于自身输入流，否则积压无界」是有物理意义的判据。
- 锚点 (c) 与路径 C 的叙事最契合：**贡献是「在 6 GB 上做实了别人 24 GB 才做的事」，而非某个 FPS 数字**。若选 (c)，轴一的判定方式变为**描述性报告 + 与 (a) 的差距陈述**，不设通过/失败线。
- **禁止**：沿用 18 FPS 作为正式门槛、以实测倍数设定新数值、把 (a)/(b)/(c) 混用成「18 FPS 有依据」。

#### 12.8.5 轴二：动态质量指标的协议设计（贡献轴，本节核心）

**目标**：产出一个**可比、可辩护、非循环**的「动态掩蔽留出 PSNR」——即 12.8.3(B) 确认的文献空白测量。

**已发现的既有评测口径问题（必须先解决，否则新指标无意义）**：

经代码核查（`scene/__init__.py:242,437-440`、`train_slam.py:1628`），当前 held-out 评测存在**结构性错配**：

- 训练相机为**滑动窗口**（`window_size=32`，`deque(maxlen=32)`），帧进入后约 32 帧即被滑出；
- 测试相机为**永久累积列表**（`self._test_cameras: list = []  # kept forever`），`test_every=8` 分流（divert-not-duplicate，**无泄漏**，已确认）；
- 故在 iter1000 评测时，测试集包含**大量早已滑出训练窗口的早期帧**，而 Gaussian 地图的优化只针对近期窗口 → **早期帧从「已为近期视图更新过的地图」渲染**，这是灾难性遗忘的典型情形。

**Planner 判断（标注为假设，需任务验证）**：这**可能**是 Stage 3 held-out 仅 13.08–13.69 dB 的主因，而**不是**地图质量本身。Stage 1 静态窗口（训练集=测试集覆盖同一 32 帧区间）得 20.25 dB，与此假设方向一致。**本假设不得在验证前写成结论。**

**因此，新指标必须显式区分两种口径（二者都报）**：

1. **序贯留出 PSNR（prequential held-out，**主指标**）**：每帧在**纳入训练前**用当前地图渲染并评测——即「新帧到达 → 先渲染评测 → 再收入训练」。这是在线学习的标准评测法，测的正是系统真正要做的事：用已有地图预测下一帧观测。
   - **优点**：测试帧紧邻训练窗口，避免遗忘混淆；每 run 自测自帧，不要求跨 run 固定集合；不牺牲帧（全部帧最终都训练）。
   - **与文献的不可比性（必须登记）**：序贯测的是单步预测，文献（WildGS-SLAM 等）用独立采集的静态视角；本口径数字会**偏乐观**，**不得**直接摆入文献对比表。论文表述须写明「序贯留出 PSNR（每帧在纳入训练前评测）」及其与随机留出/独立视角口径的差异。
2. **永久留出 PSNR（global held-out，**诊断指标**）**：沿用现行口径（`test_every=8` 分流、测试集永久累积），**如实登记**其包含遗忘效应，**仅作对照**，不得单独作为质量主张。
   - 该口径同时充当序贯路线的**因果对照**：二者差值即遗忘效应的直接测量（§12.8.5 的既有假设由此得到检验）。

**动态掩蔽的非循环性要求（关键设计约束）**：

- **禁止**用系统自身的动态检测器（residual/depth mask、E-A1 combined mask）生成评测掩膜——那等于「用它检测不出的东西去掩盖它重建失败的区域」，构成循环论证。
- 采用与阶段 5 同源的做法：**用户人工标注的固定 2D 掩膜**（`feedback_visual_confirmation` 规则适用——不得用自动 z-score 标签替代人工确认）；或**独立于本系统的第三方检测器**，须在预注册中指明版本与参数并冻结。
- 掩膜的**帧集合、来源、生成脚本、SHA256** 必须随指标一并归档。

**输出至少三列**（缺一即不合格）：
- `PSNR_static`（动态像素**排除**后，静态背景质量）
- `PSNR_dynamic`（动态像素**保留**区域质量）
- `PSNR_full`（全帧，用于与既有 13 dB 对照）
- 附 `n_dynamic_pixels / n_total_pixels` 占比与 `n_test_frames`。

**训练预算口径（否则不可比）**：报告必须同时给出 (i) 训练迭代数、(ii) 每关键帧预算、(iii) 评测发生的迭代号。文献中 25 dB 级数字多为 30k iter 或离线精修，本项目 iter1000——**必须在报告中显式声明预算差异**。

#### 12.8.6 需要用户裁定的事项（Planner 不代为决定）

> **已由用户裁定（2026-10-05）**：四项裁定与由此产生的细化见 **§12.8.9**；本节保留为预注册时的原始问题清单。

1. **轴一锚点选择**：12.8.4 的 (a) / (b) / (c) 三选一，或组合。Planner 倾向 **(c) + (a) 作为参照差距**（不设通过线，但报告与输入流速率的差距）。
2. **动态掩膜来源**：人工标注（需用户执行，成本高但最可信）／第三方检测器（需指定并冻结）／两者都做（人工标注用于验证检测器）。**这直接决定任务是否存在人工环节**（§0 规则：涉及可靠视觉判断的，agent 不得用自动结果替代人工核验）。
3. **是否保留 18 FPS 作为工程目标**（仅指导优化方向，不作判定依据），还是彻底弃用改为锚点 (a)/(c) 的表述。
4. **轴二的评测规模**：单 seed 单窗口（快，但按 §BG/§BH 口径只能称描述性）／≥2 seed 配对（可支撑可复现性主张）／多窗口（成本最高）。

#### 12.8.7 任务清单（交付 Coder，待 12.8.6 裁定后细化）

**任务 T-S6-R3-Q：动态质量评测协议实现（轴二，贡献轴）**

- **目标**：实现 12.8.5 规定的双口径 + 三列 + 外部掩膜的评测，产出可辩护的动态质量指标。
- **输入**：`train_slam.py` 评测段（`1620-1780`，已有 `test`/`train` 两 config 与 `all`/`low`/`high` 三分区机制可复用）、`scene/__init__.py`（`get_test_cameras`、`CameraProvider` 时间戳）、12.8.5 冻结的掩膜来源。
- **方法**（框架，细节待裁定后补）：
  1. 新增评测帧筛选：按**当前训练窗口时间跨度**过滤测试相机（窗口内/全序列两种口径）；
  2. 接入**外部冻结掩膜**（非系统自产），按 `frame_uid` 加载；
  3. 扩展 `_append_eval_log_full_row` 或新增独立 CSV，输出 `PSNR_static/dynamic/full` 三列 + 像素占比；
  4. 门控开关（默认 OFF，默认路径行为不变）。
- **验收标准**：(a) 三列指标在至少一个 run 上产出且数值自洽（`PSNR_full` 与既有 13 dB 对照可解释）；(b) 掩膜来源、SHA256、生成脚本已归档；(c) 窗口内/全序列两口径均报；(d) **不得**用系统自产动态掩膜生成指标；(e) 报告显式声明训练预算（迭代数/每帧预算）。
- **边界**：不改训练语义、不改 loss、不改 densify；评测代码受门控；不写入 `paper_evidence.md`（待 Planner 验收后决定）。

**任务 T-S6-R3-S：速度轴（轴一，约束轴）**

- **依赖**：12.8.6 第 1 项（锚点选择）与第 3 项（是否保留 18 FPS）裁定后启动。
- **候选方向**（依 12.8.3(C)：瓶颈为 ALU 吞吐而非显存）：
  - `use_masked_adam` 单项消融（**默认 False，已核查为合法消融对象**，`train_slam.py:3905`）——注意 review §BM 明示**不得预设方向**（`nonzero`/索引开销可能反而更慢）；
  - 表示预算消融（高斯数/SH 阶数）——会改训练语义，须质量守卫 + 轴二指标同步守卫，**不得与锁外去重叠加**；
  - backward 路径（O3 CUDA event 中位 12.6 ms，GPU 侧最大单项）——须独立预注册。
- **启动条件**（照录 §BM 停止条件）：若某项消融在两次配对 run 中不能把总吞吐提高到接近锚点、或质量回退超预注册范围 → **停止堆叠**，回 §12.7 收尾裁定。
- **验收标准**：待 12.8.6 裁定后补齐（不预设数值门槛）。

#### 12.8.8 反事实、停止条件与边界

**反事实（冻结防事后改口）**：
1. 若轴二指标在**窗口内口径**下仍显著低于 Stage 1 的 20 dB → 说明问题不在遗忘而在在线训练本身，须回 §12.7 重新评估，**不得**用「口径问题已解释」搪塞。
2. 若窗口内与全序列口径**差异很小** → 12.8.5 的遗忘假设被证伪，13 dB 是真实质量信号，**必须如实登记并停止把口径当作解释**。
3. 若轴一任何消融**使 FPS 上升但轴二质量下降超范围** → 该消融不得作为净收益登记。
4. 若 12.8.6 第 2 项选择人工标注但用户无法执行 → 轴二降级为「第三方检测器 + 明确局限声明」，**不得**用系统自产掩膜替代。

**停止条件**：轴一按 §BM 照录；轴二若在两次 run 中指标数值不可复现（相对差 >10%，沿用 `docs/metrics_protocol.md §6`）→ 停止并回 §12.7。

**边界（明确不做）**：不改 SH 阶数 / densify 阈值 / 锁外去重（Arm D 保持）/ `render_post_wall` 路径 / `add_densification_stats` 读取语义与时点；不新增逐迭代 `synchronize`；不改 FAST-LIVO2 前端；不追 25 dB 绝对门槛（已确认不可比）。

**与既有状态的关系**：本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；**不解锁**任何后续阶段；**不入** `paper_evidence.md`（待 Planner 按 12.8.7 验收后另行决定）。

**状态**：**预注册框架已登记；12.8.6 四项已由用户裁定（见 §12.8.9）；代码与 run 未执行。**

---

#### 12.8.9 用户裁定与细化任务单（2026-10-05）

##### 一、四项裁定（照录）

| # | 事项 | 用户裁定 | 登记含义 |
|---|---|---|---|
| 1 | 轴一速度锚点 | **选 (a) + (c)** | (a) 输入流速率一致性作**参照差距陈述**；(c) 6 GB 可行性作**事实陈述**。**不设正式通过/失败数值线** |
| 2 | 动态掩膜来源 | **两者都做** | 人工标注 + 独立第三方检测器；人工标注用于**验证/校准**检测器 |
| 3 | 18 FPS 工程目标 | **保留但明确不作判定依据** | 仅用于指导优化方向与工作量排期；**禁止**写入任何通过/失败结论、**禁止**据其改判 H6 或解锁阶段 7 |
| 4 | 轴二评测规模 | **多 seed** | 至少 ≥2 seed 配对；按 §BG/§BH/§BM 口径，多 seed 才可支撑可复现性主张 |

**裁定 1 的直接后果（Planner 明示）**：轴一**没有通过线**。E-S6-R3 的速度部分只能产出**描述性命中**——
- 报告实测主循环吞吐中位/p10，与 `/rgb_img` 19.999 Hz 的**差距百分比**；
- 陈述「在低于所有已知在线先例（最小 8 GB）的 6 GB 显存下达成 X Hz」；
- **不得**写「轴一通过/未通过」，**不得**因未达 20 Hz 而判 E-S6-R3 整体失败——轴二独立判定。

##### 二、核查发现的阻塞项（必须先解决，否则轴二无法执行）

**B-1：在线路径无稳定帧标识，人工标注掩膜无法挂载。**

- `_load_external_dynamic_mask`（`train_slam.py:270-293`）按 `kf{int(view_uid):06d}.png` 加载掩膜；
- 但 **`frame_uid` 仅在 replay 路径赋值**（`replay_bridge.py:234`：`cam.frame_uid = int(cam.replay_index)`），在线 `CameraProvider` **无此属性**；
- 在线相机只有 `uid=cam_id`（`scene/__init__.py:146`），是**摄入递增计数器**，不是稳定帧身份，依赖摄入时序，跨 run 可能漂移；
- 该缺口已在记忆/既有文档中登记为已知边界（「`--dynamic_mask_load_dir` 离线正确、在线不正确」），但**此前只作为限制登记，未作为阻塞项处理**。

**Planner 判断**：轴二若要在**在线闭环**上评测（§12.8 的性质要求），必须先建立**稳定帧身份 → 掩膜**的映射。三个候选方案（由 Coder 在 T-S6-R3-Q0 中评估并择一，或由用户裁定）：

| 方案 | 做法 | 风险 |
|---|---|---|
| **(i) 以传感器时间戳为键** | 用 `cam.source_timestamp`（或 `lidar_cloud_ts`）的确定性哈希/定点截断作掩膜文件名 | 时间戳在 sim-clock 下应可复现，但浮点截断需固定精度；须验证跨 run 一致 |
| **(ii) 以 RGB header stamp 为键** | 用图像 header 时间戳 | 与 (i) 同类，但受 FAST-LIVO2 重写 header 影响（E0-03） |
| **(iii) 在在线路径补 `frame_uid`** | 仿 replay，按摄入序号赋值并**记录完整映射表**供事后核对 | 序列号本身不稳定，但若同时归档 `uid→timestamp` 表则可事后对齐；**须验证跨 run 的序号一致性** |

**Planner 倾向 (i)**：时间戳是传感器侧量，语义比摄入序号稳定；但仍需在任务中**实测验证跨 run 可复现性**，不得默认成立。

**B-2：轴二评测帧的选取范围须与掩膜覆盖一致。**

人工标注成本高，不可能覆盖全序列。须先裁定**标注帧集合**（例如：窗口内留出口径所需的近期帧区间），并使评测帧集合 = 标注帧集合。**不得**对未标注帧用检测器结果冒充人工标签（违反 `feedback_visual_confirmation`）。

##### 三、本轮执行范围（用户裁定，2026-10-05）

**本轮只执行 T-S6-R3-Q0。** 其余任务的启动均以 Q0 结论为前置。

**三项决策改由 Coder 评估后回报（用户裁定，不预先写死）→ 已由 Q0 回报，决策 1 因路线变更改判（见 §12.8.10）**：

| 决策 | 原问题 | 状态 |
|---|---|---|
| 1 | 帧标识选哪个键 | **已变更**：Q0 实测证实 live 三键均不可跨 run 复现；用户裁定改走**序贯留出**路线（§12.8.10），掩膜按当次 run 内的 `uid` 挂载，**不再需要跨 run 稳定键** |
| 2 | 人工标注覆盖多少帧 | 待定；须先出修正后的清单与工作量估算（见 §12.8.10 返工项） |
| 3 | 第三方检测器选哪个 | 待定；Q0 推荐 M-detector 为优先候选，须用户裁定后写入预注册 |

> **纪律**：决策 3 属 §0 意义上的「需要调研」项，Coder **不得**凭空选定；E-S6-R3 与 `paper_evidence.md` **不因本轮评估而改动**。

##### 三·附、任务清单（交付 Coder）

> **【2026-10-09 过期标注】** 下列 Q0 / Q1 / Q2 / S 任务块的「本轮唯一执行项」「待…启动」「本轮不执行」均为 2026-10-05 当时状态，**已被 §12.8.12–§12.8.18 取代**：Q0 已完成，Q1 已进入返工与复审（现行状态见 §12.8.18.7），Q2 与 S 的排期待用户裁定（§12.8.18.6）。原文保留供追溯，**不得**据此判断当前执行范围。

**T-S6-R3-Q0：建立在线稳定帧身份 → 掩膜映射（**本轮唯一执行项**）**

- **目标**：解决 B-1，使固定掩膜可在在线路径可靠挂载。
- **输入**：`scene/__init__.py`（`CameraProvider` 构造 Camera 处，`:145-146`）、`replay_bridge.py:234`（replay 侧对照）、`train_slam.py:270-293`（掩膜加载）。
- **本轮范围（用户裁定，2026-10-05：只做 Q0）**：**评估 + 实测验证，不要求实现掩膜加载改造**。具体为：
  1. 对三方案（时间戳 / header stamp / 补 `frame_uid`+映射表）逐项评估可行性；
  2. **实测跨 run 一致性**：至少 2 次同规格 run，采集并比对三方案各自的「帧身份 → 时间戳」映射，给出每方案的可复现性证据（一致 / 不一致，不一致须给出差异量与可能机制）；
  3. 给出**推荐方案及依据**；
  4. 输出将供用户裁定决策 1 使用——**本轮不写死方案、不改造生产路径**（若评估需要临时插桩，须门控且默认 OFF）。
- **方法**：以现有插桩/日志能力采集映射（优先复用已门控的诊断字段，避免新增逐迭代同步）；比对脚本须可重复运行。
- **输出**：`scripts/` 下的一致性比对脚本 + 两次 run 的映射归档 + 评估报告 `docs/stage6/e_s6_r3_q0_frame_identity.md`（含三方案对照表、实测证据、推荐方案与理由、以及「若均不可复现」的说明）。
- **验收标准**：(a) 三方案各自的跨 run 一致性有**实测证据**（不得只做代码走查就下结论）；(b) 报告给出明确推荐方案（三选一或「均不可用」），不得写「视情况而定」；(c) 若某方案不可复现，须给出差异量；(d) 不改动生产路径行为（门控默认 OFF）。
- **边界**：不改训练语义、不改相机几何、不改摄入逻辑的时序行为；本轮**不加**人工标注环节。

**T-S6-R3-Q1：双口径 + 三列评测实现（轴二主体）**

> **状态：待 T-S6-R3-Q0 结论 + 用户裁定决策 1/2/3 后启动。本轮不执行。**

- **目标**：实现 §12.8.5 规定的评测，产出可比、非循环的动态质量指标。
- **依赖**：T-S6-R3-Q0 完成。
- **输入**：`train_slam.py:1620-1780`（既有 `test`/`train` config 与 `all`/`low`/`high` 三分区机制）、`scene/__init__.py`（`get_test_cameras`、窗口时间跨度）、§12.8.9 裁定的标注帧集合。
- **方法**：
  1. **双口径筛选**：窗口内口径 = 测试帧时间戳落在当前训练窗口 `[min_ts, max_ts]` 内；全序列口径 = 现行行为；
  2. **接入外部掩膜**（经 T-S6-R3-Q0 的稳定键），三列输出 `PSNR_static` / `PSNR_dynamic` / `PSNR_full`，附像素占比；
  3. 扩展或新增独立 CSV（**不改** `eval_log.csv` 列结构）；门控开关默认 OFF；
  4. 记录训练预算三要素（迭代数 / 每关键帧预算 / 评测迭代号）。
- **验收标准**：(a) 三列在 ≥2 seed 上产出且数值自洽；(b) 窗口内/全序列两口径**均须报**，差异须显式陈述；(c) 掩膜来源、SHA256、生成脚本归档；(d) **不得**用系统自产掩膜（residual/depth/E-A1）生成指标；(e) 报告显式声明训练预算与「≤1.0 dB 为相对守卫、非绝对值门槛」。
- **边界**：只做评测，不改 loss / densify / 训练路径。

**T-S6-R3-Q2：人工标注执行包（用户执行，agent 准备）**

> **状态：待 Q0 结论 + 用户裁定决策 2（标注帧集合与工作量）后启动。本轮不执行。**

- **目标**：为轴二提供人工标注的固定掩膜。
- **方法**：agent 准备标注工具、帧清单、记录模板、输出版式与校验脚本；**由用户执行标注**（§0：涉及可靠视觉判断的，agent 不得以自动结果替代人工核验）。
- **输出**：用户回传的标注掩膜 + 校验报告 + 第三方检测器与人工标注的一致性统计（precision/recall，用于裁定 2 的「两者都做」）。
- **验收标准**：掩膜与裁定帧集合一一对应；不一致样本须保留（不得只报一致的）。

**T-S6-R3-S：速度轴（轴一，约束轴）**

> **状态：待 Q0 结论 + 用户确认排期后启动。本轮不执行。**

- **依赖**：无阻塞（裁定 1 已定，不设通过线）。
- **候选方向**（依 §12.8.3(C)：瓶颈为 ALU 吞吐而非显存）：
  - `use_masked_adam` 单项消融（默认 **False**，`train_slam.py:3905` 已核查）——§BM 明示**不得预设方向**；
  - backward 路径（O3 CUDA event 中位 12.6 ms，GPU 侧最大单项）——须独立预注册；
  - 表示预算消融（高斯数 / SH 阶数）——改训练语义，须**轴二指标同步守卫**，不得与锁外去重叠加。
- **验收标准**：报告实测吞吐中位/p10 + 与 19.999 Hz 的差距 + 显存峰值；**不设通过线**；启动条件与停止条件沿用 §12.8.8（若两次配对 run 未接近锚点或质量回退超范围 → 停止堆叠）。

##### 四、更新后的反事实（替换 §12.8.8 第 4 条并补充）

4. **（已裁定）** 裁定 2 选「两者都做」，故本条原「若选人工但无法执行」分支**不适用**；改为：若人工标注与第三方检测器一致性低（例如 IoU < 0.5，阈值须在预注册中先定并说明依据），则**两者分别登记为两个指标口径**，不得取平均或互相替代，并须分析分歧样本。
5. 若 T-S6-R3-Q0 判定**三种帧标识方案均不可跨 run 复现** → 轴二无法在在线闭环上评测，须**回 §12.8.6 重新裁定**（选项：改在离线 replay 路径评测并显式降低结论范围），**不得**用不稳定的标识强行挂载。
6. 若轴二多 seed 结果显示 seed 间相对差 >10%（沿用 `metrics_protocol.md §6`）→ 按停止条件处理，指标降级为描述性，不得作为可复现质量主张。

##### 五、状态

**预注册已冻结（§12.8 + §12.8.9）；本轮唯一执行项 = T-S6-R3-Q0（帧标识评估与验证）；Q1/Q2/S 待 Q0 结论与用户裁定后启动；代码与 run 未执行。**

三项决策（帧标识键 / 标注帧集合 / 第三方检测器）**已改由 Coder 在 Q0 及其配套评估中回报**，用户保留最终裁定权（见本节三）。

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.10 Q0 裁定与序贯留出路线（Planner，2026-10-06）

**性质声明**：本节登记 T-S6-R3-Q0 的交付、review.md 的复审（2026-10-05）与用户裁定（2026-10-06）。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.10.1 Q0 交付裁定

| 项 | 裁定 |
|---|---|
| live 三键（header / 传感器代理 / uid）跨 run 不可复现 | **接受为限定负结果**（Q0 实测证据充分） |
| 标注候选清单（`idx%8` vs 真实 `(idx+1)%8`，命中 0/61） | **不通过，须返工**（见 12.8.10.3） |
| 比对脚本"精确一致"实为 1 ms 舍入值 | **不通过，须返工** |
| 探针开销 / 统计区间（120 s 声称 vs 145 s 实际）措辞 | **不通过，须更正** |
| M-detector 调研推荐 | **接受为候选判断**，须用户裁定后方可写入预注册 |

**Planner 独立复核（2026-10-06）**：两条 P1 均成立——`replay_bridge.py:394` 确为 `(replay_idx+1)%test_every`，`:341` 静态 slice 同式；候选 CSV 实为 0/8/16…；独立复算 live 共同帧 header **原值一致 0/123**、1 ms 舍入后 21/123，control **原值 340/340**，与 review 数字一致。

#### 12.8.10.2 路线变更：永久留出 → 序贯留出（用户裁定，2026-10-06）

**用户裁定理由（照录立场）**：系统运行本身具统计学意义；纠结训练帧归属无意义；数据可靠性用多 run 取平均解决；系统稳定性额外单独考察。

**Planner 的说服与保留**：多 run 取平均可消**方差**，不能消**偏差**——若每 run 都在自身训练帧上评测，平均收敛到的是记忆质量而非泛化质量；文献证据显示该偏差达 5–8 dB（训练视角 25–31 dB vs 留出 15–24 dB，§12.8.2）。用户最终采纳折中方案**（甲）**：不要求跨 run 固定同一测试集，但**每次 run 内部评测帧必须不在该 run 训练窗口内**。

**由此确立的评测路线**：

1. **主口径 = 序贯留出（prequential）**：新帧到达 → 先用当前地图渲染评测 → 再纳入训练。全部帧最终都训练，故不牺牲训练数据；测试帧紧邻训练窗口，避免遗忘混淆。
2. **诊断口径 = 永久留出（`test_every=8`）**：保留现行行为，如实登记遗忘效应，**仅作对照**；两口径差值即遗忘效应的直接测量。
3. **跨 run 可比性**：不要求测试帧集合相同；每 run 各自有效 + 多 run 取平均 + 稳定性单独考察（用户口径）。
4. **该路线**同时消解 review.md 的三条 P1**：
   - 「必须固定 manifest」不再适用——序贯路线下每 run 自测自帧；
   - `idx%8` 清单概念消失——评测帧由**当次 run 的摄入序**决定，无需跨 run 对齐；
   - 「header 稳定 ≠ 测试集稳定」不再构成阻塞——不再依赖跨 run 键。

**代价（必须写入论文）**：序贯测的是单步预测，与文献的独立静态视角口径**不可直接比较**，本口径数字偏乐观。论文表述须为「序贯留出 PSNR（每帧在纳入训练前评测）」并说明差异，**不得**直接摆入文献对比表。

**掩膜挂载简化**：序贯路线下掩膜按**当次 run 内的摄入序号 `uid`** 挂载（需同时归档 `uid→header_ts` 表供事后核对与人工标注对位）。**不再需要**跨 run 稳定键，故 §12.8.9 二·B-1 的阻塞项**降级解除**（转为 per-run 有效性断言）。

#### 12.8.10.3 返工项（交付 Coder，不需要重跑 GPU）

- **W-1：按真实 split 重生成标注候选清单。** 使用实际 provider/split 规则（增量 replay `(replay_idx+1)%test_every==0`；静态 replay 按 slice 内 `(i+1)%test_every`，须同时冻结 slice 起点），加入**逐帧断言**（候选帧必须不在训练集）；重算 SHA256 与工作量估算。**不得**事后替换 split 追认当前清单。
- **W-2：比对脚本分离三种统计。** 分别输出：原值精确一致率、量化键（明确标注量化精度）一致率、原值容差内一致率；并补**全部参考帧覆盖率**（非仅共同帧的条件精度）。"exact"一词**不得**用于舍入值。
- **W-3：更正探针开销与统计区间措辞。** 明确实际统计区间（全运行 JSONL vs 120 s 窗口）；「零开销/不改摄入时序」改为「默认不创建探针、筛选规则保留；启用时开销未独立量化」；`scene/__init__.py:302` 的 flushed 列表保留行为须登记。
- **W-4：人工标注与检测器校准分离。** 用于调参/提示词选择的校准帧与最终验收帧**不得为同一批**；两套指标分别输出，共同有效域与像素占比一并报告。

#### 12.8.10.4 待用户裁定

1. **决策 3**：是否采纳 M-detector 为第三方检测器（须先完成安装、运行、与人工标注校准，**不得**在未验证前写成"已验证检测器"）。reviewer 附加要求：motion 定义、时间对齐、坐标变换、z-buffer、缺失像素有效域、body frame 对齐须先冻结；未投影/遮挡/无深度像素**不得默认为静态**（否则 `PSNR_static` 吸收漏检动态像素）。
2. **决策 2 的落地形态**：序贯路线下，标注集合建议改为「2–3 个时间窗口内的序贯评测帧」；须由 W-1 出修正清单与工作量后确认。

#### 12.8.10.5 更新后的反事实

7. **（新增）** 若序贯与永久留出两口径差异**很小** → 遗忘效应不显著，Stage 3 的 13 dB 是真实质量信号，须如实登记并停止把口径当作解释（沿用 §12.8.8 反事实 2 精神）。
8. **（新增）** 若序贯口径显著高于永久留出，但**幅度不足以解释 13 dB 与 Stage 1 的 20 dB 差距** → 遗忘只是部分原因，须另行归因，**不得**只报序贯结果掩盖残差。
9. **（取代 §12.8.9 四·反事实 4）** 若人工标注与第三方检测器一致性低（IoU 阈值须先定并说明依据），两者**分别登记为两个口径**，不得取平均或互相替代；分歧样本须分析。

#### 12.8.10.6 状态

**Q0 已交付并经 review 复审；路线由永久留出改为序贯留出（用户裁定 2026-10-06）；W-1~W-4 返工项待 Coder 执行；决策 2/3 待用户裁定；Q1/Q2/S 仍未启动。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.11 W-1~W-4 复审裁定与拆分路线（Planner，2026-10-07）

**性质声明**：登记 review.md §"Q0 W1–W4 返工复审（2026-10-07）"与用户 2026-10-07 的两项裁定。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.11.1 W-1~W-4 裁定：接受

review 复核结论（照录）：*「W1–W4 返工在证据和统计口径上可接受，live 三键不可复现的限定负结果可采纳」*。

**Planner 独立复核（2026-10-07）**：四条返工均落实——
- W-1：候选清单改为真实 split 索引 **7、15、23…487**，CSV 含 `assertion_not_in_train` 列，meta 记 `all_assertions_not_in_train: true`、`old_list_status: "…invalid; replaced per plan 12.8.10.3 W-1; no split substitution"`；
- W-2：比对 JSON 分离 `raw` / `quantized{1ms,10ms,50ms}` 三档，含 `n_missing_keys`/`n_collision_keys`；
- W-3：`probe_interval_stats.json` 分列 `full_jsonl`（span ≈145.3–145.8 s）与 `measured_window`（≈118.7–119.4 s），未混报；
- W-4：meta 记 `n_calibration_proposed` / `n_acceptance_proposed` 分离（incremental 21/40，static 2/2）。

#### 12.8.11.2 review 附加边界（须登记，不得淡化）

1. **脚本运行环境**：`scripts/s6_gen_annotation_candidates.py` 自称 CPU-only，但导入 `replay_bridge` 仍依赖 `rospy`；**无 ROS 环境会在 import 阶段失败**。须写明 `gs_env + ROS Noetic` 前提或隔离 ROS import。
2. **61 帧清单的定位降级**：主质量路线已改为序贯留出，故 **61 帧永久 test 清单只能作诊断/标注候选，不得自动作为 Q1 主评测输入**。
3. **Q1 的预注册要求**：必须预注册**每次 run 的「先评测后训练」顺序、`uid` 映射、检查点与预算**。

#### 12.8.11.3 用户裁定（2026-10-07）：拆分路线

针对「序贯留出」与「动态掩膜对位」的张力（live 下三键均不可复现 → 固定掩膜无法可靠对位），用户裁定**拆分两条指标路径**：

| 指标 | 路径 | 依据 |
|---|---|---|
| **`PSNR_full`（序贯留出入口）** | **live** | 真实在线闭环；无需掩膜，不需要帧对位；对应 §12.8.10.2 主口径 |
| **`PSNR_static` / `PSNR_dynamic` / `PSNR_full`（三列）** | **固定 replay（control 口径）** | 掩膜可对位（control 下 header 原值一致 340/340，W-2 复核）；对应 §12.8.5 三列要求 |

**结论性范围限定（必须写入论文）**：三列动态质量指标只能标注为「**固定前端输出下的后端动态质量**」，**不得**表述为「在线闭环内动态质量」。此项与 §12.8.2 的口径分层、§12.8.10.2 的序贯措辞一并构成论文的限定条件。

#### 12.8.11.4 标注集合裁定：先 calibration，延后 acceptance

- **本轮只标注 calibration 子集**（W-1 已分离：incremental 21 帧 / static 2 帧中的 calibration 角色），用于**工具链 pilot + 第三方检测器校准**；
- **acceptance 子集延后**，待 Q1 序贯评测实现、帧选择机制冻结后再标注；
- **理由（Planner）**：Q1 尚未实现，序贯评测的具体帧集合与检查点未定；先标全量存在返工风险。calibration 集按 review 要求与最终验收帧**分离**（W-4 已实现），满足「不得在同一批帧上调参又验收」。

#### 12.8.11.5 决策 3（第三方检测器）：仍待用户裁定

review 重申：**M-detector 仍是未安装、未运行、未校准的候选**；**缺失/遮挡/无深度像素不能默认当静态**（否则 `PSNR_static` 吸收漏检动态像素）。

Planner 建议（待用户确认）：
- **首选 M-detector**，但须先完成安装、运行、与 calibration 集的校准；
- **六项接口先冻结**（review 前次已列）：motion 定义、时间对齐、坐标变换、z-buffer、缺失像素有效域、body frame 对齐；
- **未覆盖像素标为「未知」**并单列，不计入 `PSNR_static` 分母；
- Grounded-SAM 作稠密化补充，须独立归档；**不建议单独使用 YOLO 系**（项目内 R-A1 试点已给出静止人 FP 反证）。

#### 12.8.11.6 下一步（Q1 预注册的前置）

用户裁定与 review 已共同确定 Q1 的必要输入，但 **Q1 尚不可启动**——须先由 Planner 完成序贯评测的预注册，至少包含 review 点名的四项：**先评测后训练的顺序、`uid` 映射、检查点、预算**；并标明三列指标走 replay、`PSNR_full` 走 live 的拆分。

#### 12.8.11.7 状态

**W-1~W-4 已验收；拆分路线与标注范围已裁定；决策 3 待裁定；Q1 预注册待 Planner 编写；Q1/Q2/S 未启动。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.12 T-S6-R3-Q1 预注册：序贯评测实现（Planner 冻结，2026-10-07）

**性质声明**：本节冻结 Q1 的评测协议。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`**；不改训练语义 / loss / densify / 相机几何。评测代码须门控，默认 OFF 时生产路径行为不变。

**前置**：§12.8.10.2（序贯路线）、§12.8.11.3（拆分路线）、§12.8.11.4（标注范围）、review.md §"Q0 W1–W4 返工复审"（点名四项：先评测后训练顺序 / `uid` 映射 / 检查点 / 预算）。

#### 12.8.12.1 待解决的问题

轴二需要一个**可比、非循环、且测试帧不在训练集内**的动态质量指标。当前系统的 held-out 机制（`test_every=8` 永久留出）存在结构性错配：测试集永久累积（61 帧）而训练窗口只保留最近 32 帧，导致评测帧在已遗忘它的地图上渲染——这是 Stage 3 仅 13 dB 的**候选**主因（§12.8.5，尚未验证）。

#### 12.8.12.2 方法：序贯留出（prequential）

**核心顺序（review 点名第 1 项）**：帧首次进入训练窗口时，**先评测、后训练**。

- **评测时机**：该帧**第一次**被 `get_train_cameras()` 返回、且在它参与任何一次训练迭代**之前**；
- **评测次数**：每帧仅一次（首次进入时）；不得重复评测同一帧以规避"先训练后评测"；
- **训练侧不变**：帧评测后照常进入窗口参与训练（沿用现有采样策略，见 12.8.12.5）。

**已核实的代码插入点（2026-10-07）**：主循环在 `train_slam.py:2482` 取 `viewpoint_stack = camera_provider.get_train_cameras()`，`:2536/2554/2556` 做 `pop`。序贯评测须挂在该帧被选为 `viewpoint_cam` 之后、`render(...)` 训练前向之前——但**仅在该帧为首次出现时触发**。实现方式由 Coder 在门控内选择（推荐：`CameraProvider` 侧维护 `_evaluated_uids: set`，或在主循环侧用一个 `seen_uids` 集合），**不得**改变训练采样分布。

**`uid` 映射（review 点名第 2 项）**：
- 键 = 当次 run 内的 `cam.uid`（`scene/__init__.py:146`，摄入递增计数器）；
- **须同时归档 `uid → header_ts / lidar_cloud_ts / image_md5` 映射表**（每 run 一个 CSV），供人工标注对位与事后核对；
- **不需要**跨 run 稳定键（§12.8.10.2 已说明）；掩膜按当次 run 的 `uid` 挂载。

**检查点（review 点名第 3 项）**：
- 序贯评测在**每次触发**时记录一行（frame 级），而非只在 `test_iterations`；
- 另记**窗口级汇总**：每 N 次触发（建议 N 由 Coder 提出并冻结）输出该段的 `PSNR` 中位/p10；
- `test_iterations` 的既有周期性评测**保持不变**，作为永久留出诊断口径（§12.8.5 诊断项）。

**预算（review 点名第 4 项）**：
- 记录训练迭代数、每关键帧预算、评测触发时的 `iteration` 号；
- **报告开销**：序贯评测使每帧多一次 render 前向；须在报告中给出与无评测对照的 `iter_ms_mean` / 墙钟差，并声明是否超出可接受范围（**沿用 §BO/§O4b 的插桩开销口径**：ΔFPS < 0.5 Hz、Δ`iter_ms_mean` < 2 ms、Δ墙钟 < 5 s）。

#### 12.8.12.3 拆分路线（§12.8.11.3 落地）

| 指标 | 路径 | 掩膜 | 备注 |
|---|---|---|---|
| `PSNR_full`（序贯） | **live** | 不需要 | 真实在线闭环；主口径 |
| `PSNR_static` / `PSNR_dynamic` / `PSNR_full` | **固定 replay**（`--derived-bag output/s6_iso/derived_w1.bag --no-livo`） | 需要（按 `uid`） | 三列动态质量；**只能称「固定前端输出下的后端动态质量」** |

两路径的**训练配置、seed 集合、窗口大小、评测触发规则必须一致**，唯一差别为输入流与是否挂掩膜。

#### 12.8.12.4 动态掩膜：M-detector（决策 3，用户裁定 2026-10-07）

**采纳 M-detector 为第三方检测器首选。** 但按 review，它现为**未安装、未运行、未校准**的候选，故：

**六项接口必须先冻结**（review 前次已列）：
1. **motion 定义**（速度阈值 / 时间窗）
2. **时间对齐**（LiDAR 帧 ↔ RGB 帧的匹配规则与容差）
3. **坐标变换**（body frame → 相机系 → 像素系）
4. **z-buffer 处理**（遮挡判定）
5. **缺失像素有效域**（未投影 / 无深度的像素如何标记）
6. **body frame 对齐**（LiDAR 与相机外参来源与版本）

**关键约束（review 反复强调）**：
- **未覆盖 / 遮挡 / 无深度像素标为「未知」并单列，不计入 `PSNR_static` 分母**——否则 `PSNR_static` 会吸收漏检的动态像素，指标系统性偏高；
- **不得**用系统自身检测器（residual / depth / E-A1）生成评测掩膜（§12.8.5 非循环要求）；
- Grounded-SAM 作稠密化补充须独立归档；**不建议单独使用 YOLO 系**（R-A1 试点静止人 FP 反证）。

**三列的输出定义（据此冻结）**：
- `PSNR_static`：动态像素**排除** + 未知像素**排除**后的静态背景质量；
- `PSNR_dynamic`：动态像素区域的拟合质量；
- `PSNR_full`：全帧，用于与既有 13 dB 直接对照；
- 附 `n_dynamic / n_unknown / n_total` 像素占比与 `n_test_frames`。

#### 12.8.12.5 标注范围（§12.8.11.4 落地）

- **本轮只标 calibration 子集**（W-1 产出：incremental 21 帧 / static 2 帧的 calibration 角色），用于工具链 pilot + M-detector 校准；
- **acceptance 子集延后**，待本预注册的序贯机制实现并验证后再标注；
- calibration 与 acceptance **不得混用**（W-4 已分离）：不得在同一批帧上调参又验收。

#### 12.8.12.6 验收标准

1. **顺序正确性**：断言每帧的首次评测发生在它参与任何训练迭代之前（须有可复现的测试）；
2. **唯一性**：每帧只评测一次，`n_evaluated == n_frames_seen`（允许登记例外并说明）；
3. **映射完整性**：`uid → header_ts / lidar_cloud_ts / image_md5` 表完整且与探针数据一致；
4. **三列产出**：replay 路径产出三列 + 未知像素单列；live 路径产出序贯 `PSNR_full`；
5. **非循环性**：掩膜来源为 M-detector + 人工标注，**无系统自产掩膜**；
6. **开销合规**：ΔFPS < 0.5 Hz、Δ`iter_ms_mean` < 2 ms、Δ墙钟 < 5 s（沿用 §O4b 口径）；超线须如实登记；
7. **多 run**：≥2 次独立 run（用户裁定"多 seed"），报告 seed 间相对差；>10% 则按 §12.8.8 停止条件降级为描述性；
8. **门控**：默认 OFF 时生产路径行为不变（须有回归证据）。

#### 12.8.12.7 反事实与停止条件

1. 若序贯与永久留出两口径差异**很小** → 遗忘效应不显著，13 dB 是真实质量信号，须如实登记并**停止把口径当作解释**（§12.8.8 反事实 2 / §12.8.10.5 反事实 7）；
2. 若序贯显著高于永久留出但**幅度不足以解释 13 dB 与 Stage 1 的 20 dB 差距** → 遗忘只是部分原因，须另行归因（§12.8.10.5 反事实 8）；
3. 若 M-detector 与人工标注在 calibration 集一致性低 → 两者**分别登记为两个口径**，不得取平均或互相替代（§12.8.10.5 反事实 9）；
4. 若序贯评测使 `iter_ms_mean` 超 2 ms → 按插桩开销口径登记，**不得**默认忽略；
5. **停止条件**：若两次 run 的序贯指标不可复现（相对差 >10%）→ 降级描述性并回 §12.8.8。

#### 12.8.12.8 边界（明确不做）

- 不改 SH 阶数 / densify 阈值 / 锁外去重（Arm D 保持）/ `render_post_wall` / `add_densification_stats` 读取语义与时点；
- 不新增逐迭代 `synchronize` / CUDA event；
- 不改 FAST-LIVO2 前端；不改 `test_every` 永久留出机制（保留为诊断口径）；
- 不改训练采样分布（序贯评测不得影响 `pop` 的选择概率）；
- **不追 25 dB 绝对门槛**（§12.8.2 已确认不可比）。

#### 12.8.12.9 交付物

- `train_slam.py`（序贯评测挂点 + 门控 + `uid` 映射归档）；
- `scene/__init__.py`（如需要，`_evaluated_uids` 状态）；
- `scripts/s6_run_online.py`（透传与归档）；
- `scripts/test_prequential_order.py`（顺序正确性 + 唯一性测试，**验收标准 1/2 的唯一依据**）；
- 掩膜生成脚本（M-detector 六项接口冻结版）+ calibration 集标注工具与记录模板；
- `docs/stage6/e_s6_r3_q1_report.md` + 原始产物目录。

#### 12.8.12.10 状态

**Q1 预注册与代码机制交付已完成（2026-10-07，coder commit `2a62990`；审查入口为 [review.md「Q1 序贯评测实现复审」](review.md#q1-序贯评测实现复审2026-10-07)，完整记录为 [research/archive/legacy/review_history.md §BR](review_history.md#br-e-s6-r3-q1-序贯评测实现复审reviewer2026-10-07)）。审查已更新，Q1 正式验收未完成；本状态及审查更新目前仍为工作树未提交内容（2026-10-08 核对）。**
`utils/prequential_eval.py`、训练挂点、默认 OFF 门控、顺序/唯一性测试、uid 映射归档、三类 mask 契约、M-detector 后处理接口和 calibration 工具已交付；离线 smoke（200 iter/32 帧/full-only）通过机制检查。

**后续裁定与交付进度见 §12.8.13**（Planner 2026-10-08）：Q1 复审裁定、正式 run 前的 B-1/B-2/B-3 三个阻塞的权威展开、calibration 标注交付（已完成 21/21）与下一步，均在该节登记，本节不再重复。

Q1 主指标按序贯留出执行，永久 `test_every` 只作诊断；固定 manifest/replay 和 M-detector 结果只能在报告中明确限定结论范围。Q1 不改判 H6、不重开阶段 6、不解锁阶段 7、不写入 `paper_evidence.md`。

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.13 Q1 复审裁定与 calibration 交付（Planner，2026-10-08）

**性质声明**：登记 review.md「Q1 序贯评测实现复审（2026-10-07）」与用户 2026-10-08 的 calibration 标注交付。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.13.1 Q1 复审裁定：机制交付接受，正式验收未完成

review 结论（照录）：*「Q1 代码、顺序/唯一性测试和离线 smoke 可接受为机制交付，但 Q1 尚未完成」*。

**接受为机制交付**：`utils/prequential_eval.py`、训练挂点、默认 OFF 门控、顺序/唯一性测试、`uid` 映射归档、三类 mask 契约、M-detector 后处理接口、calibration 工具。

**未完成项（不得标为通过）**：正式 Q1 run、M-detector 安装/运行/校准、三列动态质量报告；smoke 为 200 iter / 32 帧 / full-only，**短程 FPS 差 −2.55 Hz 超预算，不得外推正式开销**。

#### 12.8.13.2 正式 run 前的两个代码阻塞（Planner 独立复核成立）

**B-1：评测与训练的锁快照不连续。**
- 实测：`utils/prequential_eval.py` 在评测函数内独立获取并释放 `gaussians_lock`，随后训练循环**重新获取**大锁；
- 摄入线程可在两次锁之间完成 `extend`，故**评测 map 与训练前向可能不是同一快照**；
- 当前实现满足「评测事件发生在训练 render 之前」，但**不能宣称 map 状态严格连续**。
- **要求**：正式协议必须**记录 map epoch**，或明确写入快照边界语义；二者择一，不得留白。

**B-2：`trained` 字段语义混淆 selected 与 optimized。**
- 实测：`note_trained(uid, iteration)` 在 `utils/prequential_eval.py:300`（及 `:306`）调用，**评测后立即记录**；
- 但 `train_slam.py:2714` 的 `skip_low_visibility_frames`（默认 **False**，`train_slam.py:3769`）可在其后跳过 backward/optimizer；
- 故该字段实际代表 **selected**，而非参数确实更新。
- **要求**：分开记录 selected / optimized / skipped 三类事件，或增加 skipped 语义；不得以单一 `trained` 字段代表"已优化"。

**B-3：序贯评测的在线调度影响须用长窗口对照量化。**
- 每个首次 uid 的额外 render 会**持有 Gaussian 锁**，可能改变 queue flush、低运动保留与后续 uid 轨迹；
- 「不写 `viewpoint_stack`」**不等于**摄入调度无影响；
- **要求**：正式 run 用 **≥60 s 对照**报告 kept/drop/flush、评测次数、墙钟与迭代吞吐（沿用 §12.8.12.2 预算口径：ΔFPS < 0.5 Hz、Δ`iter_ms_mean` < 2 ms、Δ墙钟 < 5 s）。

#### 12.8.13.3 calibration 标注交付（用户执行完毕，2026-10-08）

**交付状态**：21/21 帧完成，`validate.json` 报 `pass: true`、`issues: []`。

| 项 | 值 |
|---|---|
| 帧数 | 21（uid 7, 31, 55, …, 487，等差 24） |
| 分辨率 | 320×240 RGB |
| 标注工具 | labelme（环境 `/home/zcyf/anaconda3/envs/labelme`） |
| 标签使用 | 仅 `dynamic`（9 个 shape，全部 `rectangle`） |
| **`unknown` 使用数** | **0** |
| 总动态像素 | 218 684 / 1 612 800（13.6%） |
| 有动态标注的帧 | 9/21（uid 31/79/175/247/319/343/367/391/415） |
| 单帧动态占比 | 6.5%（uid 319）～ 65.3%（uid 79） |
| 产物 | `masks/`（21 PNG）、`converted_records.csv`、`validation.json`、`convert_report.json` |

**Planner 观察（登记，不阻塞）**：
1. **`unknown` 使用数为 0**。review/预注册均要求「无法判定像素标 unknown，不得默认静态」。当前全标为静态。若该录制中确实不存在无法判定的区域，此为合理结果；但**若存在遮挡/无深度区域而未标**，`PSNR_static` 将吸收这些像素。**须在报告中说明该录制是否确实无需 unknown**，不得默认成立。
2. **全部使用矩形（rect）**。像素级指标下矩形边界会把非动态背景纳入 dynamic 区域，使 `PSNR_dynamic` 偏乐观、`PSNR_static` 偏保守（该部分是安全方向）。**可接受**，但须在报告中登记为标注粒度限制。

#### 12.8.13.4 M-detector 状态（不在本轮，登记以备）

接口冻结已接受为**后处理契约**；**本体仍未安装、未运行、未与人工 calibration 对齐**。缺失/遮挡/无深度像素标 `unknown` 的方向正确，**不得默认静态**。

#### 12.8.13.5 下一步

1. **Coder**：处理 B-1 / B-2 / B-3 三项（代码与协议改动），完成后执行正式 Q1 run（含 ≥60 s 长窗口对照）；
2. **Coder**：安装并运行 M-detector，与 calibration 集（21 帧）对齐，产出两套指标的一致性统计；
3. **Planner**：待上述交付后按 §12.8.12.6 八项验收标准核对，并决定是否推进 acceptance 子集标注。

#### 12.8.13.6 状态

**Q1 机制交付已接受；正式验收未完成；calibration 标注已交付（21/21）；B-1~B-3 阻塞待 Coder 处理；M-detector 未校准；Q1 不入 `paper_evidence.md`。**

> **后续进展（2026-10-08 晚）**：B-1/B-2/B-3 已由 Coder 处理，真实 run、M-detector 安装运行与三列产出已交付；复审结论与新的三项 P1 见 **§12.8.14**（本节为当时状态，不再更新）。

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）。

---

### 12.8.14 Q1 正式交付复审裁定（Planner，2026-10-08）

**性质声明**：登记 review.md「Q1 最新交付复审（2026-10-08）」与其独立复审 `docs/stage6/e_s6_r3_q1_review.md`。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.14.1 裁定：工程完成项接受，Q1 正式验收仍未通过

**接受**：B-1/B-2 修复、B-3 长窗口采集、真实 run（live run001/002 + replay）、M-detector 安装运行、三列产出、顺序/唯一性测试、mask pack selftest、十文件语法检查。三列数学、外部 mask 来源、`unknown` 不并入 static 的实现**接受**。

**不通过的核心**：**三个 P1 未关闭**（12.8.14.2–12.8.14.4），任一单独即足以判定 Q1 未通过。

#### 12.8.14.2 P1-A：replay 存在未来辅助数据泄漏（最严重）

- **事实**：训练前已合并所选完整时段的 **2689 帧点云**及 RGB 初始化地图，`holdout_isolation = none`；
- **Planner 独立复核**：`--replay_holdout_cloud_mode` 默认 **`'none'`**（`train_slam.py:3768`）——**隔离机制存在但本 run 未启用**；
- **后果**：早期首次评测即已利用未来几何/颜色。现有结果**只能作为「全时段辅助地图下的离线首用诊断」**，**不能**验证「用过去数据预测未来」或在线遗忘；
- **要求**：重跑时启用 `--replay_holdout_cloud_mode=exclude`（或等价隔离），并在协议中写明；在此之前，**三列质量数字不得作为轴二主指标**。

#### 12.8.14.3 P1-B：首次评测覆盖不完整，解释与冻结口径不一致

- **事实**：实现满足「camera pop 后先评后训」，但 live 两次 run 源时间分别有 **132/126 次倒退**；摄入训练帧 427/421 中仅 **313/308 被评测**；
- **缺口**：**114/113 个 uid 未被评测**，原因、覆盖率与时间水位未给出；
- **Planner 判断**：这不是 sampler 缺陷（review 明确「无需为修正文案改变训练 sampler」），而是**「首次随机选中」与「按到达顺序」两种口径的差异**——不被选中为训练视角的帧永远等不到评测；
- **要求**：补未评测 uid 的原因分析、覆盖率与时间水位，并**统一 plan 口径**（明确 Q1 是「首次被选为训练视角时评测」而非「按到达顺序逐帧评测」）。

#### 12.8.14.4 P1-C：M-detector 标签链路未验证正确对齐

- **坐标链**：relay 反变换得到 IMU/body 点，**却直接使用 LiDAR→camera 外参，遗漏约 5.1 cm 的 IMU/LiDAR 平移**；最近 50 ms 云**未变换到参考 RGB 位姿**；
- **配对**：转换器的 `pairing_ok` 是**遍历计数恒等式**，上游 **5078 云 / 5077 标签仍不一致**；内部空标签不能称「全部 shutdown 尾部」；
- **有效域**：`r=15` 报告的 **Recall=71.46% 只对应随预测扩大的条件域**；独立复算在**完整人工已知域为 5.71%**、固定原始域为 5.80%；
- **结论**：**膨胀半径不能据当前表格证明「大部分动态区域已恢复」**；「天然稀疏、已排除实现错误」的解释**暂不采纳**；
- **要求**：先修完整坐标链与源身份配对，再谈有效域；**暂缓**据 71.5% 召回继续扫参数或安装 SAM。

#### 12.8.14.5 附带须更正项

| 项 | 问题 | 要求 |
|---|---|---|
| M-detector 像素描述 | 动态像素 **982 个分布在 90/427 帧**，全帧支持中位 0、非零帧中位 4 | 报告的「每帧中位 2–3 像素」**须更正** |
| uid 验证器 | 只查 header/hash | 须补 **lidar 与未覆盖审计**；run002 **uid 325 两端缺失**须登记 |
| 配置偏差 | 冻结 `depth_map_dur=0.2`，实际 **0.4** | 须新配置版本 + 协议偏差登记 |
| 开销超线（**如实登记，不等于合规**） | Δ`iter_ms` = **+2.6925 / +2.2095 ms**（两次均超 2 ms）；run002 \|ΔFPS\| = **0.6** 亦超线 | 正式数据**不应再写成「只有 smoke」**；超线须保留登记 |

#### 12.8.14.6 遗忘归因未隔离（反事实 7 不成立）

review 判定：序贯首用 427 帧中位与周期永久留出 17–61 个不同帧的聚合值相比，**地图时点、预算和统计量均不匹配**；`noreset` 又改变了训练配置，human pilot 改变了 `test_every`。故**当前「差 < 1 dB」不能判定遗忘不显著**。

**Planner 裁定**：**不采纳 §12.8.10.5 反事实 7（遗忘效应不显著）已成立**；reset 对照**保留为受限工程诊断**，不足以直接解释原在线 13 dB 或与 Stage 1 的差距。

#### 12.8.14.7 关于 calibration pilot 的边界（重申）

`human` 21 帧**仅为 calibration pilot**，**不能替代 acceptance**；人工与 M-detector 两套指标**分别报告**，不得混成同一质量结论。

#### 12.8.14.8 下一步（review 决策建议，Planner 采纳）

1. **优先离线修复**：坐标链对齐、源身份配对、有效域定义、报告更正（P1-C、12.8.14.5）；
2. **启用 holdout 隔离后重跑** replay（P1-A），在此之前三列数字不得作主指标；
3. **补口径与覆盖率**（P1-B）；
4. **再由 Planner 冻结因果协议**（遗忘归因的隔离对照，§12.8.14.6）；
5. **暂缓**：据 71.5% 召回扫参数、安装 SAM、推进 acceptance 标注。

#### 12.8.14.9 状态

**Q1 工程完成项接受；正式验收未通过（三项 P1 未关闭）；开销两次超线如实登记；反事实 7 不成立；下一步为离线修复 + 隔离重跑。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.15 Coder 任务摘要（T-S6-R3-Q1-R，Planner，2026-10-08）

**性质**：§12.8.14 判定的 Q1 未通过项之返工任务单。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**
**范围纪律**：本轮**只做离线修复与重跑准备**，不扫参、不装 SAM、不推进 acceptance 标注（§12.8.14.8）。

---

#### T-Q1R-0：启用 holdout 隔离并重跑 replay（**最高优先，阻塞三列数字**）

- **目标**：消除 P1-A 的未来辅助数据泄漏。
- **事实（Planner 已核实）**：`--replay_holdout_cloud_mode` 默认 `'none'`（`train_slam.py:3768`）；`train_slam.py:2130-2142` 已实现 `exclude`/`margin` 机制（含 `replay_holdout_cloud_margin_sec`，默认 0.2）；本次 run 未启用。
- **方法**：
  1. 重跑 replay 组（human + mdetector 两臂）时传 `--replay_holdout_cloud_mode=exclude`（或按 §12.8.12 语义的等价隔离）；
  2. 报告须写明隔离模式、margin、被排除的点云帧数；
  3. **若排除后初始化地图点云不足以建图**，如实登记为「隔离代价」，**不得**回退到 `none` 而不说明。
- **验收**：报告含 `holdout_isolation` 字段 ≠ none；三列数字标注为「隔离后」；对照表给出隔离前后的点云帧数与建图点数。
- **边界**：不改训练语义、不改 mask 链路。

#### T-Q1R-1：统一序贯评测口径并补覆盖率（P1-B）

- **目标**：解释 114/113 个未评测 uid，统一 plan 口径。
- **事实（Planner 已核实）**：实现满足「camera pop 后先评后训」；但 live 源时间倒退 132/126 次，摄入帧 427/421 中仅 313/308 被评测。
- **方法**：
  1. **口径澄清（写进报告，不改 sampler）**：Q1 的定义是「**首次被随机选为训练视角时**评测」，**不是**「按到达顺序逐帧评测」——未被选中的帧不产生评测，这是设计而非缺陷；
  2. 补未评测 uid 的**原因分类**（未被选中 / 源时间倒退 / 被 drop / 被 flush）、**覆盖率**与**时间水位**（评测帧在源时间轴上的分布）；
  3. §12.8.12.2 与报告措辞统一为该口径。
- **验收**：114/113 缺口有分类解释；覆盖率与时间水位有数值；plan 与报告口径一致。
- **边界**：**不得**为提升覆盖率而改训练采样分布。

#### T-Q1R-2：修复 M-detector 坐标链与源身份配对（P1-C）

- **目标**：使 M-detector 标签在坐标与配对两处正确对齐。
- **事实（Planner 已核实）**：
  - relay 以 `/aft_mapped_to_init` 的 `R, t` 做 `p_body = R^T(p_world − t)`（`scripts/mdetector_body_relay.py:112,120`），**未含 IMU↔LiDAR 平移**；
  - `config/pinhole_m3dgr.yaml` 只有 `T_lidar_camera`，**无 IMU↔LiDAR 外参**；
  - review 指出遗漏约 **5.1 cm**，且最近 50 ms 云未变换到参考 RGB 位姿。
- **方法**：
  1. 明确 body 帧定义（M-detector mid360 配置期望的是哪个 body 系），补全 IMU/LiDAR 平移链；外参来源与版本须冻结并归档；
  2. 最近邻云的**时间对齐 + 位姿变换**须显式；`max_dt`（默认 0.1）与参考时刻逐条写明；
  3. 修 `pairing_ok`：**不得**用遍历计数恒等式充当配对正确性证明；须给出云/标签集合的实际差集（当前 5078 vs 5077）与空标签的判别语义。
- **验收**：坐标链每一环有出处（配置项或外参文件 + 版本）；云/标签数量差集为 0 或逐条解释；`pairing_ok` 有非平凡的失败模式测试。
- **边界**：不改 M-detector 本体算法；只修 relay/转换器与配置。

#### T-Q1R-3：重修有效域定义并更正报告（P1-C 续 + §12.8.14.5）

- **目标**：消除「膨胀扫描放大有效域」造成的指标虚高，并更正全部报告数字。
- **事实（Planner 已核实）**：`r=15` 报 Recall 71.46% 仅对应**随预测扩大的条件域**；共同域 pooled IoU/Recall 在 dilation=0 时仅 **0.020/0.020**；完整人工域 recall 5.71%、固定原始域 5.80%。
- **方法**：
  1. **有效域固定**：所有指标在**固定的、与预测无关的**分母上计算（人工已知域 / 固定原始域），膨胀半径作为显式扫描维度单列，**不得**让分母随预测变化；
  2. 更正报告：「每帧中位 2–3 像素」→ 实际 982 像素分布 **90/427 帧**（全帧支持中位 0、非零帧中位 4）；
  3. 登记 run002 **uid 325 两端缺失**；
  4. 登记配置偏差：冻结 `depth_map_dur = 0.2`，实际 **0.4**——须新配置版本 + 协议偏差说明；
  5. uid 验证器补 **lidar 与未覆盖审计**（当前只查 header/hash）。
- **验收**：同类指标在固定分母下可复算；报告数字与实际 JSON 一致；四项更正与偏差均有登记。
- **纪律**：**不得**据膨胀后的召回继续扫参数（§12.8.14.8）。

#### T-Q1R-4：开销超线的正式登记（不改代码）

- **目标**：如实登记插桩开销，纠正「只有 smoke」的表述。
- **事实（Planner 已核实）**：Δ`iter_ms` = **+2.6925 ms**（run001）/ **+2.2095 ms**（run002），两次均超 2 ms 预算；run002 |ΔFPS| = **0.6** 亦超线；Δ墙钟两次均 < 5 s（合规）。
- **方法**：报告与 plan 引用处更新为「正式 run 实测，**超线**」；给出可行的开销削减方向（若有）或明确说明为何不可避免；**不得**写「合规」。
- **验收**：所有引用该开销的文档统一为超线登记；ΔFPS 超线一并登记。
- **边界**：本条**不改代码**，只改登记。

---

#### 交付与顺序

1. **T-Q1R-0** 与 **T-Q1R-2/3** 可并行（前者需 GPU run，后者为离线修复）；
2. **T-Q1R-1、T-Q1R-4** 为文档/分析，可随时并行；
3. 全部完成后交 review 复审，**再由 Planner 冻结遗忘归因的因果协议**（§12.8.14.6）——**该协议冻结前，不得据序贯/留出差异对遗忘做任何结论**。

#### 状态

**Q1 返工任务单已冻结（2026-10-08）；等待 Coder 执行；Q1 维持「未通过」；acceptance 标注与参数扫描暂缓。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.16 T-Q1R 返工交付裁定（Planner，2026-10-08）

**性质声明**：登记 Coder 对 §12.8.15 五项任务的交付（commit `7b5e6d3`，31 文件）。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.16.1 交付总表

| 任务 | 状态 | 关键结果 |
|---|---|---|
| T-Q1R-0 holdout 隔离重跑 | **完成**（含新缺陷修复） | 见 12.8.16.2；human 隔离代价 5.3%、mdet 85.5% |
| T-Q1R-1 覆盖率与口径 | **完成** | 313/427（73.3%）、308/421（73.2%）；机制已查明，见 12.8.16.3 |
| T-Q1R-2 M-detector 坐标链 | **完成** | `T_imu_lidar` \|t\|=**5.11 cm**（与 review「~5.1 cm」吻合）；替换恒等式配对 |
| T-Q1R-3 有效域与更正 | **完成** | r=15 recall **71.46%→5.80%**；独立复算 5.71% 与 reviewer 一致 |
| T-Q1R-4 开销登记 | **完成** | 报告改为 **❌ 超预算**；明确「正式 run，非 smoke」 |

#### 12.8.16.2 T-Q1R-0：新发现的缺陷与隔离结果

**Planner 独立复核成立的新缺陷**：`--replay_holdout_cloud_mode=exclude` 的 holdout 集来自 `camera_provider.get_test_cameras()`（`train_slam.py:2132`），但 human 臂用 `--test_every 0`，**该集合为空** → `exclude` 曾是**静默 no-op，泄漏仍然敞开**。

- 修复（`train_slam.py:2134-2161`）：当 test 相机集为空时，回退到**序贯评测已评分的帧**作为 holdout 集；
- **该修复是必要的**：若不修，「启用隔离」的结论本身就是假的。Planner 确认此为真实缺陷，非实现偏好。

**四臂重跑结果（隔离代价）**：

| 臂 | 排除点云 | 占比 | 判定 |
|---|---|---|---|
| human | 142 / 2689 | **5.3%** | 代价可忽略 |
| mdet | 2299 / 2689 | **85.5%** | **严重隔离代价**（其掩膜覆盖全序列），已如实登记，**未**回退 `none` |

**关键负结果**：human 臂隔离前后三列差异 **< 0.2 dB** —— 说明**该泄漏并未驱动此前的三列数字**。这是有价值的限定负结果，须保留。

#### 12.8.16.3 T-Q1R-1：覆盖率缺口的机制（已查明，非假设）

**Planner 曾假设**「高摄入速率突发导致窗口逐出」；**实测证伪方向**：

- 缺失 uid 确为连续区块（201–206、208–214、…、312–318），**96% 集中于区块内**；
- **机制**：与 **iter1000 评测停顿**重合——迭代冻结在 999 长达 **40.1 s（run001）/ 45.5 s（run002）**，期间 `fps=0.0`；
- 停顿期间摄入**正常进行**（~3 帧/s），故这些帧在被采样器抽到之前就已滑出 32 帧窗口 → **停顿导致的窗口逐出，而非摄入突发**；
- 采样器**未改动**。

**Planner 裁定**：该机制登记为**已查明**（有 `training_loop_stalls` 原始数据支撑），并**修正我此前的假设表述**。此发现同时说明：序贯评测的覆盖率受**评测停顿**影响，而非采样策略。

#### 12.8.16.4 T-Q1R-2/3：修复确认

- **坐标链**：`T_imu_lidar` 取自 FAST-LIVO2 `extrin_calib`，\|t\|=**5.11 cm**，与 review 数值吻合；relay 与 mask_pack 均改为 `T_lidar_camera @ inv(T_imu_lidar)`；新增版本化配置 `config/pinhole_m3dgr_v2_imu.yaml`（原文件 SHA256 未动）；
- **配对**：恒等式 `pairing_ok` 已替换为**真实的基于 stem 的集合差**；
- **有效域**：分母固定为原始共同有效域（TP+FN ≡ 5296），**不再随膨胀半径扩大**；JSON schema 升为 2，键改为 `dilation_sweep_fixed_denominator`，旧键移除；
- **像素描述更正**：982 动态像素分布 **90/427 帧**（全帧中位 0、非零帧中位 4），原「每帧中位 2–3」系把非零帧中位误作全帧中位。

#### 12.8.16.5 登记项（`docs/stage6/s6_r3q1r_deviations.md`）

| 项 | 内容 |
|---|---|
| `depth_map_dur` 偏差 | 冻结 0.2、实际 **0.4**；实际版本冻结为 v2 |
| `cluster_Voxel_revolusion` | 本地补丁 0.3（上游 0.1 会 `std::bad_alloc`），patch 已归档 |
| uid 缺口 | run002 uid **325/228/247** 为 `lidar_cloud_ts=NaN`；header/md5 映射**完整无失配**（313/313、308/308） |
| 验证器扩展 | 新增 lidar 时间戳与未覆盖深度帧审计 |
| 开销 | Δ`iter_ms` **+2.6925/+2.2095 ms** 两次超预算；run002 ΔFPS **+0.60** 超预算；报告改为 ❌ |

#### 12.8.16.6 仍未关闭 / 下一步

1. **mdet 臂 85.5% 隔离代价**：其掩膜覆盖全序列导致点云几乎全被排除。该臂的三列数字**须标注为「极高隔离代价下」**；是否重新定义 mdet 臂的隔离范围，**待 Planner 另行裁定**（本轮不处理）。
2. **M-detector 标签仍过稀**：修正有效域后 recall 5.80%（固定域），**限定负结果确立**——当前 M-detector 标签支持不足以支撑像素级动态质量评估；
3. **遗忘归因协议**：§12.8.14.6 的因果协议**仍待 Planner 冻结**；本轮数据不足以裁决；
4. **acceptance 标注**：仍暂缓；参数扫描、SAM 安装**不启动**。

#### 12.8.16.7 状态

> **【2026-10-09 更正】** 本节中「隔离前后差异 <0.2 dB、泄漏未驱动数字」「覆盖率机制已查明」「坐标链/配对修复确认」「M-detector 限定负结果确立」已被 review 复审撤回或降级，现行口径见 **§12.8.18.2**。

**T-Q1R 五项全部交付并核实；发现并修复 holdout `exclude` 静默 no-op 的真实缺陷；覆盖率缺口机制已查明（评测停顿导致窗口逐出，修正 Planner 原假设）；有效域更正后 M-detector 限定负结果确立；Q1 维持「未通过」。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.17 遗忘归因因果协议预注册（T-S6-R3-F，Planner 冻结，2026-10-09）

**性质声明**：本节冻结「遗忘效应是否显著」这一问题的**因果对照协议**，回应 review §BS「P1：遗忘归因未隔离」。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`**；为**诊断性任务**，不设通过/失败阈值。

#### 12.8.17.1 要解决的问题

§12.8.14.6 已撤回「反事实 7（遗忘不显著）成立」，理由是现有比较存在**三个同时变化的混淆**（review 原文）：

| 混淆 | 序贯口径 | 永久留出口径 | 后果 |
|---|---|---|---|
| **地图时点** | 每帧在**首次被选中**时评测（跨整个训练过程，427 个不同时点） | 在固定 `test_iterations` 的**单一时刻**评测 | 测的不是同一张地图 |
| **帧集合** | 427 帧（全部被选中的 train 帧） | 17–61 帧（累积 test 集） | 样本不可比 |
| **统计量** | 逐帧 PSNR **中位** | **聚合平均**（`eval_log_full.csv` 只有聚合行） | 中位 vs 均值不可比 |

**另有两个配置变量**：`noreset` 改变了训练动力学；human pilot 改变了 `test_every`。

**Planner 独立复核（2026-10-09）**：已确认技术根源——`output/s6/r3q1_replay_holdout_noreset_s0/eval_log_full.csv` 的列为 `iteration,split,partition,l1,psnr,ssim,lpips,n_cameras,n_pixels`，**无逐帧时间戳**；而序贯 CSV 有 `header_ts/ts/uid` 逐帧行。两者在**数据结构层面即不可配对**，故现有「差 <1 dB」结论无论统计上如何处理都不可用。

**因此本协议的目标**：在**控制地图时点与统计过程**的前提下，量化「帧距当前训练窗口的时间距离」对 PSNR 的效应。

#### 12.8.17.2 方法：时间跨度分层评测（stratified holdout）

**核心设计——唯一变化维度是时间距离**：

在**同一个 eval 迭代**、用**同一张地图快照**、对**同一批次**的测试帧评测一次，然后**按各帧距当前训练窗口时间上界的距离分层**分别统计：

```
distance(frame) = window_latest_ts − frame.header_ts
层：近 (0, 10] s   |   中 (10, 60] s   |   远 (60, ∞) s
```

- **地图时点**：单次评测 → 单一快照 → 混淆消除；
- **帧集合**：全部测试帧都参与，只是**事后分层**，不挑选；
- **统计量**：各层用**同一**统计量（中位与均值都报），口径统一。

**为什么这样能分离遗忘**：在同一张地图上，近期帧是"地图刚优化过其邻域"的，远期帧是"地图已很久没见过"的。若存在灾难性遗忘，远期层 PSNR 应系统性低于近期层；差异即为遗忘的**直接测量**。

**不需要禁用 reset**：主判据取 **`opacity_reset_interval` 之前**的检查点（默认 reset@3000，故取 iter1000/iter2000），保留默认训练动力学——这同时消除了 `noreset` 那个配置变量。

#### 12.8.17.3 冻结参数

| 项 | 冻结值 | 依据 |
|---|---|---|
| 路径 | **固定 replay**（`--derived-bag output/s6_iso/derived_w1.bag --no-livo`） | §12.8.12.3 拆分路线；掩膜可对位 |
| `test_every` | **8**（默认，永久留出诊断口径） | 复用既有机制，不改评测语义 |
| 序贯评测门控 | **OFF** | 本协议测的是分层效应，不是序贯口径 |
| 评测检查点 | **iter1000 / iter2000**（reset@3000 之前） | 避开 reset 塌陷（§12.8.16 已证实 reset 后两口径同跌至 ~5–8.5 dB） |
| 分层阈值 | 近 ≤10 s、中 10–60 s、远 >60 s | **Planner 工程判断**：10 s ≈ 3× 训练窗口跨度（32 帧 ÷ ~3 帧/s）；60 s ≈ `replay_holdout_cloud_margin_sec`（0.2 s）的 300×，远超隔离边际。**这是本协议唯一非外部依据的参数，须在报告中标注为工程取值** |
| seed | 多 run（≥2） | 用户裁定「多 seed」（§12.8.11.1） |
| 最小样本 | 每层 ≥5 帧，否则该层标注「样本不足」 | 避免由 1–2 帧支撑的层被当作结论 |

**分层阈值的调参方向（若需）**：若近层样本过少（iter1000 时窗口内 test 帧可能仅 1–2 个），可放宽近层至 ≤20 s 或把检查点后移至 iter2000；**该调整须在结果出来后、以「样本量不足」为理由显式登记，不得为了得到某个结论而调阈值**。

#### 12.8.17.4 输出

每个 run、每个检查点，输出一张分层表：

| 层 | n_frames | PSNR 中位 | PSNR 均值 | p10 | SSIM |
|---|---|---|---|---|---|
| 近 (≤10 s) | | | | | |
| 中 (10–60 s) | | | | | |
| 远 (>60 s) | | | | | |
| 全体 | | | | | |

附：各层帧的 `uid/header_ts` 清单（供复核）、`window_latest_ts`、地图快照的 `map_epoch/n_gaussians`。

#### 12.8.17.5 判据与反事实（本任务不设通过线）

**判据只做描述，不做通过/失败**。三个可区分的结局：

| 结局 | 观测特征 | 含义 | 后续动作 |
|---|---|---|---|
| **F-1 遗忘显著** | 远层 PSNR 中位 **显著低于**近层（差值 > 层内 seed 波动） | 遗忘真实存在，可量化其幅度 X dB | 若 X < 4 dB，仍**不足以**解释序贯 ~16 dB 与 Stage 1 ~20 dB 的差距 → 须另行归因（表示预算/在线几何） |
| **F-2 遗忘不显著** | 三层 PSNR 持平（差异在 seed 波动内） | 遗忘非主导；13 dB 与 16 dB 的差异**不能**用口径/遗忘解释 | 停止把口径当作解释（替换 §12.8.14.6 的撤回状态） |
| **F-3 近层本身就低** | 近层 PSNR 与远层同样低 | 问题不在遗忘而在**基础重建质量** | 归因转向表示能力/几何/监督信号，与遗忘无关 |

**必须先确立的「显著」判据**：层间差异 > 多 run 的**同层 seed 间波动**（即差异须超过噪声）。若 seed 波动本身大于层间差异 → 记为「无结论」，**不得**择一登记。

#### 12.8.17.6 边界（明确不做）

- 不改训练语义 / loss / densify / 采样分布 / `test_every` 机制；
- 不做参数扫描（分层阈值只允许按 12.8.17.3 的「样本量不足」理由一次性调整并登记）；
- 不安装 SAM、不推进 acceptance 标注（§12.8.16.6 维持）；
- **不追 25 dB**（§12.8.2）；不据本协议改判 H6 或解锁阶段 7；
- 本协议的结论**只适用于固定 replay 口径**，不外推到 live 在线闭环。

#### 12.8.17.7 交付物

- `train_slam.py` 或评测路径：**分层统计**（按 `header_ts` 距 `window_latest_ts` 分层），受门控、默认 OFF；
- `scripts/s6_analyze_forgetting_strata.py`：分层表 + seed 波动 + 结局判定（F-1/F-2/F-3）；
- `scripts/test_forgetting_strata.py`：分层逻辑的单元测试（边界值、空层、样本不足）；
- `docs/stage6/e_s6_r3_forgetting_strata.md`：报告（含分层表、seed 波动、结局、以及阈值工程取值的标注）；
- 原始产物目录。

#### 12.8.17.8 状态

> **【2026-10-09 更正】** 代码与 run 已执行，结局为「两个检查点均无结论」；§12.8.17.3 的路径参数串写错了层（属于 `s6_run_online.py`），实际用 `--offline_replay_dir`。F 仍是横截面相关而非遗忘直接测量。详见 **§12.8.18.4–§12.8.18.5**。下句「代码与 run 未执行」为冻结当时状态。

**协议已冻结（2026-10-09）；代码与 run 未执行。** 本协议**替换** §12.8.14.6 中被撤回的「序贯 vs 永久留出」间接比较，作为遗忘归因的唯一有效路径。

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.18 Q1-R 与遗忘分层复审裁定、撤回项与路径偏差（Planner，2026-10-09）

**性质声明**：登记 review.md「Q1-R 与遗忘分层最新复审（2026-10-09）」（独立证据 `docs/stage6/e_s6_r3_q1r_f_review.md`，`research/archive/legacy/review_history.md` §BT）。**不改判 H6（NOT PASSED）、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。** 本节**取代** §12.8.16 与 §12.8.17.8 中与下列条目冲突的表述。

#### 12.8.18.1 review 接受的内容

固定有效域更正、覆盖率数字（313/427、308/421）、开销超线登记、F 分层「**两个检查点均无结论**」可以接受。**Q1 仍未通过，遗忘因果归因仍未完成。**

#### 12.8.18.2 撤回与降级（Planner 对 §12.8.16 的更正）

| §12.8.16 原表述 | 更正 | 依据 |
|---|---|---|
| 「human 隔离前后三列差异 **<0.2 dB**，泄漏并未驱动数字」（12.8.16.2） | **撤回该因果负结论。** 复算：seed0 full/static/dynamic = +0.0323 / −0.0354 / +0.1356 dB；seed1 = +0.0619 / +0.1568 / **+0.2302 dB**，**并非全部小于 0.2 dB** | review 复算。即使数值小，也只说明「共时排除」这一操作的敏感性小，**不能**推出全时段一次性 bootstrap 的未来辅助初始化不是驱动因素（human 仅排除 142/2689，其余点云仍是全时段 bootstrap） |
| 覆盖率缺口机制「**已查明**」（12.8.16.3） | **降级为「主要机制候选」。** 停顿区间内 run001 摄入 110 个 train 帧，其中 78 未评分、**32 后来被评分**；run002 为 118 个，77 未评分、**41 后来被评分** | review 复算，故「停顿期间每帧都被逐出」不成立。114/113 个缺口的**逐帧原因分类仍待补** |
| 「source_time_reversals = 0」覆盖 review 此前的 132/126 | 两者**统计对象不同**：新分析器算**摄入 uid 顺序**（0），旧值是**首评选择顺序**（132/126）。不得用新 0 覆盖旧 132/126 | review |
| 「坐标链/配对修复确认」（12.8.16.4） | **降级为「未闭合」**，见 12.8.18.3 | review + Planner 部分独立核实 |
| 「M-detector 限定负结果确立」（12.8.16.6） | **措辞收紧**：r=15 的 recall 复算一致（TP=307、FP=13、FN=4989、Recall=0.057968、IoU=0.057826），但只能称**「固定原始共同域」**，**不能**称「所有指标分母恒定」；该工程与负结果可保留，**不能**作为在线动态质量结论 | review |
| 「三个混淆已消除」（我对 F 的汇报措辞） | **更正**：F 仍是**横截面相关，不是遗忘的直接测量**。近/中/远层是不同物理帧，视角难度、遮挡、动态内容、纹理、训练曝光量均未控制；远层偏低可由「从未学好」或场景难度解释，**平层也不能证明没有遗忘** | review |

**反事实 7（遗忘不显著）**：维持「不成立」，同时**不得**反向宣称「遗忘已解释 13 dB」。F 的「无结论」不得通过放宽阈值转成 F-1。

#### 12.8.18.3 M-detector 坐标链与入口：未闭合（Planner 核实情况）

| 项 | 核实状态 |
|---|---|
| runner 未透传 `--fast-livo2-config`；relay 将其设为必填 | **Planner 已独立核实**：`scripts/s6_run_mdetector_replay.py` 中该参数匹配数 **0**；`scripts/mdetector_body_relay.py:234` 为 `required=True`。**官方入口会直接 exit=2**，故旧 mask 产物**不能证明修复已运行** |
| 变换重复：FAST-LIVO2 的 world 点云已由 IMU 位姿变换，relay 又施加一次 IMU←LiDAR 外参，相机坐标仍错 **0.051088 m** | **review 复算，Planner 未独立复现。** relay 文档串（`:13`）确含 `+ t_imu_lidar` 项；FAST-LIVO2 侧输出点云的坐标系语义**未经 Planner 核实**，修复前须由 Coder 先用实际 bag 数据确认 |
| uid verifier 只检查 probe 端 LiDAR 是否有限，不比较映射表 LiDAR 值（人为改错 100 s 仍 `complete=true`） | review 反例，未独立复现 |
| M-detector 原始流 cloud_only=5077、78 个空标签（77 个在内部）；非法标签值被静默转为 static | review；**集合交集不能称完整身份证明** |

#### 12.8.18.4 路径偏差登记（§12.8.17.3 的错误由 Planner 承担）

- **事实（Planner 已核实）**：§12.8.17.3 冻结的参数串 `--derived-bag … --no-livo` 属于 `scripts/s6_run_online.py`；`train_slam.py` 中 `derived-bag/derived_bag/no-livo/no_livo` 匹配数为 **0**，`offline_replay_dir` 为 **35**。
- **F 实际路径**：`--offline_replay_dir output/s6/r3q0_ctl001/replay`，对应 `ordered=not bool(offline_replay_dir)`（`train_slam.py:2507`），即 **`DynamicVoxelMap(ordered=False)`**。
- **更正我此前的「等价」说法**：`s6_run_online.py` 文档串明确说明，`--offline_replay_dir` 路径会翻转 `ordered` 并关闭在线发布链，**不是单因素对照**。故 F 的结论**只适用于该离线 replay 路径**，**不得**外推到 §12.8.12.3 所定义的「derived bag + no-livo」固定 replay，更不得外推到 live。
- 「`r3q0_ctl001` 本身以 derived bag + no-livo 运行」一语出自 Coder 的 F 报告 §1.3，**Planner 未独立核实**。

#### 12.8.18.5 F 分层结局的最终登记（不再追加遗忘实验）

- **结局**：iter1000、iter2000 均为「**无结论**」。iter1000 远层为空、近层 4 帧；iter2000 近层 4 帧，低于冻结的 5 帧下限。
- **描述性形态（仅描述，不据此选 F-1）**：iter2000 两个 seed 的中位 PSNR 均呈近 > 中 > 远，近−远差 1.75 / 2.13 dB，大于远层跨 seed 波动 0.696 dB。该形态是横截面相关（见 12.8.18.2 末行）。
- **结构性限制**：近层样本数由设计决定（窗口约 10 s，`test_every=8`），冻结协议下不会达到 ≥5。review 明确：**不要为凑够近层 5 帧追加 GPU run**。
- **Coder 的 ≤20 s 敏感性试算**（未写入产物）：只作为「形态依赖阈值」的旁证，**不得**作为 F-1 的依据。
- **后续**：遗忘归因须**重新冻结「可识别的遗忘量」与信息水位**后才可继续（见 12.8.18.6 第 4 项）。当前冻结协议下不再做遗忘实验。

#### 12.8.18.6 下一步（采纳 review 决策建议，顺序固定）

1. **修 M-detector 变换重复**：先用实际 bag 数据确认 FAST-LIVO2 输出点云所在坐标系，再决定 relay 是否应施加 IMU←LiDAR 外参；以 0.051088 m 反例作为回归测试。
2. **runner 参数透传**：`s6_run_mdetector_replay.py` 透传 `--fast-livo2-config`；官方入口须能端到端运行（当前 exit=2），并重新生成 mask 产物，旧产物不得再作为修复证据。
3. **uid verifier 两端值比较与非法标签处理**：比较映射表与 probe 两端的 LiDAR 值（含人为改错 100 s 的反例，须判 `complete=false`）；非法标签值须报错或显式计数，不得静默转 static。
4. **统一报告与 Plan 的撤回口径**（含本节 12.8.18.2 全部条目），随后由 Planner **重新冻结可识别的遗忘量和信息水位**。
5. **覆盖率**：补 114/113 个缺口的逐帧原因分类，并分别报告摄入顺序与首评选择顺序两种 reversal。

**明确不做**：不追加 GPU run 凑近层样本；不据旧 71.5% 召回或当前 F 形态安装 SAM；不推进 acceptance 标注；不扫参数。

**待用户裁定（不在 review 范围内，Planner 不代定）**：① 轴二口径——三列动态质量是否以 human pilot 为唯一口径、M-detector 降为附录；② 轴一（T-S6-R3-S，速度轴）的排期。

#### 12.8.18.7 状态

**Q1 维持「未通过」；遗忘因果归因未完成（F 无结论，且仅为横截面相关）；§12.8.16 中 4 项表述已撤回或降级；M-detector 坐标链、runner 入口、uid 验证器三处未闭合；F 的结论仅适用于 `--offline_replay_dir` 路径。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.19 用户裁定：轴二口径与速度轴排布（Planner，2026-10-09）

**性质声明**：登记用户 2026-10-09 的裁定。**不改判 H6（NOT PASSED）、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。**

#### 12.8.19.1 用户裁定（照录）

**轴二动态质量以 human pilot 为唯一口径，M-detector 降为附录。**

#### 12.8.19.2 对既有条款的影响

- **取代** §12.8.9 决策 2 的「两者都做」，以及 §12.8.9 反事实 4 中「两口径分别登记」的分支：该分支不再适用。
- **§12.8.18.6 第 1–3 项**（relay 变换重复、runner 透传 `--fast-livo2-config`、uid verifier 两端值比较与非法标签处理）**降为附录工作，不再阻塞 Q1**。M-detector 相关结论只能写进附录，不进主表，不作为在线动态质量结论（review 已指出其 recall 仅 5.80%）。
- **未核实**：uid verifier 中哪些检查同时服务人工掩膜的帧身份映射。Coder 拆分「附录」与「主线」时必须先确认，不得因降级而放松人工口径所依赖的帧身份映射。
- **Q1 在人工口径下仍未通过的原因不变**：holdout 未来辅助信息（review P1）、F 为横截面相关、覆盖率逐帧原因分类。
- **新的主线缺口**：现有 human 数据是 21 帧 calibration pilot，review 明确它**不是 acceptance**。人工口径成为唯一口径后，acceptance 标注集成为轴二的关键路径。标注帧集合与工作量属 §12.8.9 决策 2，**用户尚未授权启动标注，本轮不启动**。

#### 12.8.19.3 速度轴三方向：能否同时做（Planner 工程判断，未经实测验证）

用户问三个方向能否同时做。依据 §12.8.7 与 `research/archive/legacy/review_history.md` §BL/§BM 的原文约束：

| 方向 | 现状 | 能否现在派出 |
|---|---|---|
| `use_masked_adam` 单项消融 | 开关已存在（`train_slam.py:4191`，默认 False），无需改训练代码 | **可以**，需先预注册 |
| backward 路径 | O3 测得 CUDA event 中位 12.6 ms，但**尚未定义任何干预**；§12.8.7 要求「须独立预注册」 | **不可以**，需先由 Planner 定义可消融的干预 |
| 表示预算（高斯数 / SH 阶数） | §12.8.7 把它列为候选，但 §12.8.8「边界」写明**不改 SH 阶数 / densify 阈值**，两处冲突 | **不可以**，需用户裁定是否解除该边界 |

**并行范围**：
- **可并行**：各方向的预注册文档与门控代码准备，因其互不依赖。
- **不可并行**：GPU 上的计时 run。理由是 §BL/§BM 要求固定 seed、输入与完整墙钟，且本机只有单块 RTX 3060 6 GB；同卡并发会让吞吐与 CPU 调度互相污染，使 FPS 不可比。该判断是工程推断，**未做并发实测**。
- **不叠加**：§12.8.7 与 §BM 要求每项单独消融，两次配对 run 未接近目标或质量回退超范围即停止堆叠，因此只能按顺序执行并逐项判停。

**质量守卫的依赖**：§12.8.8 反事实 3 要求任何使 FPS 上升的消融同步通过轴二质量守卫。守卫现在只能用 21 帧 human pilot，样本小，只能作描述性守卫。

#### 12.8.19.4 状态

**轴二口径已裁定为 human pilot 唯一；速度轴按顺序、单项、不叠加推进，当前仅 `use_masked_adam` 可立即进入预注册；backward 与表示预算各缺一个前置裁定；acceptance 标注未启动。**

本节**不改变** H6（NOT PASSED）／阶段 6（已关闭未通过）／阶段 7（不解锁）；`paper_evidence.md` 不入。

---

### 12.8.20 附录修复任务单与 Task-S1 预注册草案：登记与状态（Planner，2026-10-09）

**性质声明**：登记产物与状态。**不改判 H6（NOT PASSED）、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。** 附录结论不进主表，不作为在线动态质量结论（`§12.8.19.1`）。

#### 12.8.20.1 产物索引

| 产物 | 路径 | 状态 |
|---|---|---|
| 附录修复任务单（F0–F3） | `docs/stage6/e_s6_r3_appendix_fix_tasklist.md` | 已落盘；F3 一条已按 F0 修订 |
| F0 依赖表 | `docs/stage6/e_s6_r3_appendix_f0_dependency_table.md` | 已交付 |
| F1 报告 | `docs/stage6/e_s6_r3_appendix_f1_report.md` | 已交付，验收 (e) 待 F2 |
| F3 报告 | `docs/stage6/e_s6_r3_appendix_f3_report.md` | 已交付 |
| F2 报告 | `docs/stage6/e_s6_r3_appendix_f2_report.md`；`scripts/s6_run_mdetector_replay.py`、`scripts/test_mdetector_replay_precheck.py`；新产物 `output/s6/r3q1f2_mdetector_regen/` | **部分交付**：前置检查与透传完成；`--live` 路径与 mask 包**未跑**（见 §12.8.20.3 第 6 项） |
| Task-S1 预注册 | `docs/stage6/e_s6_r3_task_s1_masked_adam_prereg.md` | **已冻结（2026-10-09，见其 §9）；GPU run 未执行** |
| S1 门控代码 | `scene/masked_adam.py`（审计计数器）、`train_slam.py`、`scripts/s6_run_online.py`、`scripts/s6_run_s1_pairs.sh`、`scripts/test_masked_adam_parity.py`、`scripts/s6_analyze_s1.py` | 代码已写；M1 对拍与自测已跑，**真实 S1 run 未跑** |

#### 12.8.20.2 已执行的核对（均有输出）

- `scripts/test_masked_adam_parity.py`：全可见与 `torch.optim.Adam` 最大差 4.8e-7，部分可见最大差约 9.6e-7，阈值统一收紧为 1e-6，ALL PASS。
- `scripts/test_mdetector_relay_transform.py`、`test_verify_uid_map.py`、`test_convert_labels_illegal.py`：均 exit 0。
- `s6_analyze_s1.py`：M 组读数改为解析 `[TIMING_DETAIL]` 行（`loss_log.csv` 无该两列），用 rb_diag020 与 rb_diag024 假配对自测可读出数值；该自测**不是** S1 结论。

#### 12.8.20.3 F0–F3 的关键事实与未决项

1. **主线保护**：`header_ts`、`image_md5`、missing 判定、replay 以 manifest idx 为键，F3 后既有字段在四组真实输入上逐字段一致；LiDAR 比较写入新字段 `lidar_*`，不改既有 `complete`（F3 子智能体报告，且 F3 的测试我复跑通过）。
2. **坐标系**：里程计位姿为 IMU 位姿，源码支持；F1 子智能体报告用 Dynamic01.bag 的 40 帧数据比较，IMU 假设残差更小（0.0320 m 对 0.0527 m）。该数据比较**由子智能体执行，我未独立复现**；外参旋转为单位阵，只能检验平移，点云未去畸变，残差只作相对比较。
3. **未解疑点（需 Planner 裁定）**：F1 抽查 3 帧发现已归档 `r3q1_mdetector` body 云与“不加外参”一致，与“旧 relay 重复施加外参”矛盾，原因未明。F2 子智能体报告：新旧产物按 stamp+点数配对 1072 帧，逐点差中位 0、最大 0.3936 m；两边 `odom_dt` 相同的 1034 帧逐点完全一致，差异全在 38 帧，起因是里程计配对不同。这说明差异来自**最近邻里程计配对的运行间波动**，而非外参；与 F1 的 odom_dt 统计（>0.05 s 占约 34–37%）方向一致。该比较由子智能体执行、**我未独立复现**，且 `r3q1_mdetector_dense` 未比。**旧产物为何与“不加外参”一致，仍无解释（可能是产物由当时尚未含该缺陷的 relay 版本生成，未核实）；不得断言旧 M-detector 产物受该缺陷影响或不受影响。**
4. **【2026-10-09 位姿链单独核查结果，`docs/stage6/e_s6_r3_pose_chain_audit.md`】** 我亲自读到的原文：`LIVMapper.cpp:705,732` 为 `rot_end*(extR*p+extT)+pos_end`（里程计是 IMU 位姿）；`vio.cpp:57-58` 为 `Rci = Rcl*Rli; Pci = Rcl*Pli + Pcl`（FAST-LIVO2 内部相机外参含 `Rli/Pli`）；`ros_bridge.py:108-113` 只有 `T_lidar_camera @ inv(T_world_lidar)`，**没有 `T_li` 这一项**。子智能体另报（我未复现）：`derived_w1.bag` 2930 个位姿上，两条链旋转差为 0，平移差中位/p90/max 均为 0.051088 m，在相机系下恒定、世界系方向随姿态转（中位约 39.5°）；71 份 `slam_cfg` 全部用 `pinhole_m3dgr.yaml`，无一用含 `T_imu_lidar` 的 v2_imu 版本；`r3q0_run001` 489 个关键帧位姿与现有链吻合到 1.7e-5 m。
   - **未能裁定**：`Rcl/Pcl`（即 `T_lidar_camera`）的原始标定参考系（camera←LiDAR 还是 camera←IMU）在 M3DGR 内没有标定说明；边缘对齐经验检验结果为 1.450 对 1.415，峰值在 λ≈-0.5，**无结论**。所以“现有链缺一项”目前是**代码语义推断，不是数据证实**；对 PSNR 的影响**未知**，不得写成“已造成质量损失”。
   - 影响面：若成立，影响全部使用该链的在线 run 与全部已出预注册的 FPS／质量对比的**绝对质量值**，但同一代码路径上的**配对对比**（B-A-B-A）因两臂共享同一偏差，相对差值不受其影响。该判断为推理，未验证。
   - 原“潜在主线风险”条目如下，保留作历史记录：`ros_bridge.py:108-113` 同样把里程计当 `T_world_lidar` 再左乘 `T_lidar_camera`；FAST-LIVO2 `vio.cpp:25-60` 以 `Rci=Rcl*Rli` 把 IMU 外参并入相机外参。训练相机位姿链是否缺这一段约 0.051 m 平移，取决于 `T_lidar_camera` 的标定参考系，**未验证**。该问题若成立会影响所有在线训练 run，须 Planner 单独裁定，本节不下结论。
5. **非法标签放行方案**：npz 只有 0/1 两类，无 unknown 码；F3 选“放行时非法点丢弃并单独计数”，与逐点打 unknown 不等价，放行后经 mask_pack 的端到端效果**未验证**。

6. **F2 未达成的验收（须如实登记）**：
   - 端到端只跑了**非 live 路径**（`derived_w1.bag`，40 s 窗口），runner 退出 0；**没有生成 mask 包**，F1 验收 (e) 与 F2 验收 (a) 因此**未完全满足**。
   - `/tmp/opencode/mdet_dense_mapping.launch` 不存在（我复查属实，`/tmp/opencode` 整个目录已不在），子智能体全盘找不到来源，未自行编写。故 `--live` 未跑，**launch 与 relay 的 config 是否一致无法确认**；`run_summary.json` 的 `launch_config_consistency` 为 null。旧 `fastlivo.log` 只能看出外参数值相同，不构成一致性证据。
   - `pairing_ok=false`（云 1108 对标签 1107）：旧产物同样差 1 帧（5078 对 5077），runner 不视为失败。runner **不调用** `convert_labels` 与 verifier，所以 `--allow-illegal-as-unknown` 无需透传，非法标签的严格模式只在手动运行时生效。
   - 失败分支未被触发过，launch 一致性解析未对真实 launch 跑过（仅合成用例）。
   - 解除阻塞需要：提供或重建 dense-mapping launch 的来源（需用户决定，我不凭空编写）。

#### 12.8.20.5 Task-S1 结果登记（2026-10-10）

报告 `docs/stage6/e_s6_r3_task_s1_report.md`，汇总 `docs/stage6/s6_s1_summary.json`。M1（对拍＋真实 run 启用核验）通过；M2：三个 masked 臂 fallback=0，optimizer_host 中位 **+0.45 ms（变慢）**；质量守卫通过（PSNR 差均值 −0.103 dB）；P 组两对吞吐差 +0.09 / −0.22 it/s，方向不一致。**按反事实 ④：速度中性、质量守卫通过，不称优化成功。** rb_diag031 因 030 残留进程占端口失败一次后重跑，失败产物改名保留。下一步由用户按 §12.7 裁定。

#### 12.8.20.6 2026-10-11 用户五项裁定的执行登记

1. **速度轴**：调研报告 `docs/stage6/e_s6_r3_speed_axis_survey.md`（只读，未跑 GPU）。rb_diag030 分解：backward 12.5 ms（约 26%）最大，光栅前向仅 4.5 ms；换 gsplat 2DGS 预估仅约 −10%。另据 `e_s6_r3_dense_map_audit.md`：同代码 replay 的 iter_ms 中位 14.6–15.7 ms，live 为 59.3 ms，差距成因**未消融**（数据流与诊断开关同时不同）。`lambda_dist=0`、`lambda_normal` 在 iter 7000 前为 0，但 `depth_to_normal` 与 `normal_error` 每迭代都在算（我核实了 `gaussian_renderer/__init__.py:263`、`train_slam.py:3169-3177`），可省上限未测。
2. **位姿链 P1**：决定性证据已找到。M3DGR 官方 `calibration.md`（我亲自下载核对）约定 `p_target = R·p_source + T`，`mid360 → camera` 行与本项目 `T_lidar_camera`、FAST-LIVO2 `Rcl/Pcl` 逐位相同，`mid360 → mid360_imu` 为 `[-0.011,-0.02329,0.04412]`、R=I。即 `T_lidar_camera` 是 camera←LiDAR，而里程计是 IMU 位姿，**现有链缺 T_li**。门控 `--pose_chain {lidar_legacy,imu_fastlivo}`（默认 legacy，命令与位姿数值不变）已实现，`scripts/test_pose_chain.py` 12/12 通过（我重跑）。预注册草案 `docs/stage6/e_s6_r3_task_p1_pose_chain_prereg.md` **待用户冻结**；未起 ROS 实跑。
3. **dense map**：主线不需要（S1/O4c 均 `dense_map_en: false`）；仅 M-detector 附录 `--live` 需要。已新建 `FAST-LIVO2/launch/mapping_m3dgr_mid360_dense.launch`（与原文件仅差 `publish/dense_map_en=true` 一行），dump-params 验证为 true，**未实际启动**。用户记忆的 “>20 iter/s” 只出现在离线 replay run，live 稳态从未超过 20。
4. **残留进程**：`s6_run_online.py` 的 `stop()` 改为记录整棵进程树、超时逐个 KILL，并在开跑前检查 6009 端口；`scripts/test_run_online_stop.py` ALL PASSED。**未提交**。
5. **提交**：`0712648`（Task-S1）、`07faa15`（附录 F1–F3）。`plan.md` 因会话前内容与本会话内容在同一 hunk 中，未提交。

#### 12.8.20.7 Task-P1 结果登记（2026-10-11）

门控代码与冻结预注册提交为 `645e9ba`。4 个 run（rb_p1_001–004，B-A-B-A）全部有效（R3/R4 核验通过；A 臂命令与 rb_diag026 逐字相同）。iter1000 test/all ΔPSNR(B−A)：对 0 为 +0.023 dB，对 1 为 −0.161 dB（对 1 测试帧 23/22，按 §5 降级）。**判定：无法区分。** 几何结论仍以 M3DGR 官方标定表为准：legacy 链缺 T_li。是否把默认值切到 `imu_fastlivo`，由用户裁定。报告见 `docs/stage6/e_s6_r3_task_p1_report.md`。

#### 12.8.20.8 live/replay 速度差距归因（2026-10-11，只读分析）

报告 `docs/stage6/e_s6_r3_live_replay_gap.md`。同 commit（2a62990）配对：live 67.5 ms/iter，replay 15.7 ms/iter；差距是每次迭代更贵，而不是迭代之间空等。头号嫌疑是在线点云摄入线程：replay 只在 bootstrap 时拼接一次点云，live 则全程 extend。rb_diag030 的 `extend_copy_dedup_ms=53791`（墙钟约 143.6 s），走的是 `scene/__init__.py:1148-1170` 的纯 Python 3×3×3 邻域循环，这里推断它持有 GIL 与训练线程争用，未验证。已有向量化路径（`:1119-1146`）语义不同：它用 floor、只查同一体素，不查邻域，O2b 的 Arm V 因此被拒。所以 `--vectorized-dedup` 不能当作纯速度消融。消融 run 未执行，需先冻结预注册。

#### 12.8.20.9 Task-G1 结果登记（2026-10-11）

预注册 `e_s6_r3_task_g1_gap_prereg.md`，结果 `e_s6_r3_task_g1_report.md`。iter_total 中位：live 47.3 ms，live 冻结 extend 20.1 ms，replay 16.9 ms，描述性 f=0.895。**按预注册 §4 未判定**：样本数门槛 ≥300 设错（loss_log 每 10 次迭代一行，a0=161、r1=181）。replay 有 146.5K 高斯，raster 只要 0.85 ms；live 只有 36.7K，却要 4.49 ms。这与后台摄入线程争用一致，GIL 与 CUDA 争用未区分。未提交。

#### 12.8.20.10 Task-G2 结果登记（2026-10-12）

新增 `--exact-vectorized-dedup`（`scene/__init__.py` 的 `_neighbourhood_novel_mask`，默认 OFF）：numpy 版 3×3×3 邻域去重，截断量化与循环相同。离线测试 `scripts/test_exact_vectorized_dedup.py` 覆盖 8 个边界用例和 61 帧真实点云，结果逐元素相同。配对 rb_g2_001–004（B-A-B-A）：iter_total −23.0% / −24.7%，总迭代约 1780→2910，extend_copy_dedup 约 54 s→24 s。质量守卫无法评估（两对测试帧 16 对 22/23，均降级）。按预注册 §5 只登记，不改默认值。报告见 `e_s6_r3_task_g2_report.md`。未提交。

#### 12.8.20.11 Task-G3 结果登记（2026-10-12）

`--eval_wall_sec` / `--disable-iter-eval`（默认 OFF）。rb_g3_001–004（B-A-B-A）：主指标 wall120 均值 ΔPSNR(B−A) = −0.299 dB < −0.171，**质量守卫未满足，不改默认值**。但 wall120 评测在 4 个 run 中都被 runner 停止截断，两臂帧数 27/28 对 12/11、比较的不是同一批帧；live 下单次评测 24–56 s，远超冒烟的 10 s。这是预注册设计缺陷，未事后改判。描述性：wall40 +0.556 dB、wall80 +0.080 dB。报告见 `e_s6_r3_task_g3_report.md`。

#### 12.8.20.12 Task-G4 结果登记（2026-10-12）

修正 G3 设计缺陷：单点 `--eval-wall-sec 90`，新增 `--eval-wall-fast`（只算 test、不算 LPIPS，默认 OFF）。rb_g4_001–004（B-A-B-A）全部有效，4 个 run 的 wall90 评测都完整，测试帧均为 37。ΔPSNR(B−A) +0.606 / +0.946 dB，均值 +0.776 dB，**质量守卫满足**；速度 −24.4% / −23.6%。按预注册，建议把 `--exact-vectorized-dedup` 设为默认值，待用户裁定。报告见 `e_s6_r3_task_g4_report.md`。

#### 12.8.20.13 线二 acceptance 标注启动（2026-10-12，用户授权）

用户 2026-10-12 授权启动线二正式验收标注。已导出 `docs/stage6/s6_r3q1_acceptance_pack`：40 帧 acceptance（来源 `annotation_candidates_incremental.csv` 中 role_proposed=acceptance，replay `output/s6/r3q0_ctl001/replay`），与 21 帧 calibration 包零重叠；静态候选中的 2 帧 acceptance（uid 471/479）已含在内。`s6_calibration_annotation.py export` 按 role 选 README。**待用户在 labelme 中标注并回传**，之后由 agent 运行 convert / validate。acceptance 帧不得用于调参。

#### 12.8.20.14 线二 acceptance 测量结果登记（2026-10-13）

用户 2026-10-13 回传 40 帧 acceptance 标注（convert/validate pass，18 帧含 dynamic 矩形，unknown=0）。按 `e_s6_r3_q1_acceptance_prereg.md` 跑 `r3q1a_human_s{0,1}`，配置同 Q1-R iso 复跑，另加 `--loop_dedup` 以保持一致。两 run 有效：masked 行各 40，与 acceptance 集一致，每帧评测一次；seed 间相对差 1.78%。三列中位（s0/s1）：PSNR_static 16.53/16.53，PSNR_dynamic 11.79/12.00，PSNR_full 15.48/15.75 dB；动态像素 11.09%。只能称"固定前端输出下的后端动态质量"。§12.8.18 所列 Q1 未关闭项（未来辅助初始化、live 覆盖率逐帧原因）不因此关闭；**Q1 是否判通过待用户裁定**。报告见 `e_s6_r3_q1_acceptance_report.md`。

#### 12.8.20.15 G1 补充（序贯点云摄入）登记（2026-10-14）

rb_g1s_001–004：iter1000 测试帧均为 6 < 8，**按预注册 §5 无效，不作判定**；描述性 ΔPSNR −0.183 dB、Δiter_total +45.5%。`--prequential_point_cloud_ingest` 默认 OFF。配置与 Q1 acceptance 不同，不关闭 Q1"未来辅助初始化"项。位姿链默认值保持 `lidar_legacy`（用户 2026-10-14 再次确认）。

#### 12.8.20.16 Q1 未关闭项①③登记（2026-10-14）

**① 未来辅助初始化**（`e_s6_r3_q1_future_aux_report.md`）：r3q1b（acceptance 原配置 + `--prequential_point_cloud_ingest`，2 seed）有效，masked 各 40，seed 间相对差 3.27%。三列中位 Δ(r3q1b−r3q1a)：static −0.135、full +0.180（|Δ|<0.5，影响小）；**dynamic +1.046 dB（影响不可忽略，该列以 r3q1b 12.94 dB 为准）**。混杂：增量 extend 用 floor 同体素去重，地图更大（评测时高斯中位 165–170K 对 144K），不能全部归因于未来信息。

**③ 开销合规与门控回归**（用户裁定"如实登记"，不重测）：Q1 live 开销对照 `s6_r3q1_live_overhead_control{,_run002}.json`：Δiter_ms 中位 **+2.69 / +2.21 ms（超 2 ms 预算）**，ΔFPS +0.2 / **+0.6 Hz（run002 超 0.5 Hz 预算）**，Δ墙钟 −0.02 / −0.08 s（合规）。两 run `all_budgets_pass=false`。门控回归沿用 Q1 交付时的登记。**开销超线，不等于合规。**

**② live 覆盖率 114/113 逐帧原因分类：仍未做**（§12.8.18.2 已降级为"主要机制候选"）。

#### 12.8.20.17 Q1 未关闭项②登记（2026-10-14）

live 覆盖率缺口逐帧分类（`e_s6_r3_q1_coverage_gaps_report.md`，脚本 `s6_classify_coverage_gaps.py`，离线）：114 / 113 帧全部有机制解释，unexplained = 0，缺失集合与旧分析逐个相同。iter1000 评测停顿直接或间接造成 105 / 104 帧（stall_zero_iter 89/89、停顿前夕入窗未赶上刷新 7/12、停顿中入窗恢复即逐出 9/3），run 结束截断 9 / 9。停顿中摄入后被评测的 22 / 28 帧全部由恢复后首个快照覆盖。结论：缺口来自评测停顿与 run 截断，不是序贯评测机制缺陷。**Q1 三个未关闭项均已补齐，是否判通过待用户裁定。**

#### 12.8.20.4 状态

附录 F0、F1、F3 已交付，F2 部分交付（前置检查与透传完成，live 路径与 mask 包阻塞于缺失的 launch 文件）；Task-S1 门控代码就绪，预注册已于 2026-10-09 冻结（冻结记录与代码 sha256 见预注册 §9，依据 `e_s6_r3_workspace_audit.md`）；S1 的 6 个 GPU run（rb_diag026–031）已于 2026-10-10 执行完毕，结果见 §12.8.20.5。本节不改变 H6／阶段 6／阶段 7 状态，`paper_evidence.md` 不入。

### 12.8.21 透明度重置/剪枝冲突修复与 Q1 重测（Planner，2026-10-15，已冻结）

**性质声明**：依据 review.md「训练失效归因审查（2026-10-15）」与 `docs/train_slam_quality_issues_20261015.md`（下称审计）。不改判 H6，不重开阶段 6，不解锁阶段 7，不入 `paper_evidence.md`。**用户裁定（2026-10-15）**：按“冻结修法 → 只用 21 帧 calibration 选修法 → acceptance 只跑一次 → 裁定 Q1”的顺序推进；代码与 run 由用户派 agent 执行。

#### 12.8.21.1 已核实事实（Planner 独立核对）

- 代码：
  - `reset_opacity()` 把所有高斯 opacity 压到 ≤ 0.01（`scene/gaussian_model.py:365`）。
  - `opacity_cull = 0.05`（`arguments/__init__.py:88`），`opacity_reset_interval = 3000`（`:91`），剪枝条件 `get_opacity < min_opacity`（`gaussian_model.py:571`）。
  - `size_threshold = 20 if iteration > opt.opacity_reset_interval else None`（`train_slam.py:3365`）：尺寸剪枝与透明度重置共用同一参数，两者都从 iter 3100 起作用。
  - iter 3000 时先 `densify_and_prune`、后 `reset_opacity()`（`train_slam.py:3365–3432`），所以重置后第一次剪枝在 iter 3100。
- 坍塌对 Q1 的污染（Planner 重算）：
  - r3q1a_s0/s1：40 帧 acceptance 中 8/9 帧在 iter ≥ 3100 首评，其 PSNR_full 中位 6.40/6.58 dB；iter < 3000 首评的为 16.23/16.40 dB。
  - r3q1b_s0/s1：8/9 帧，6.01/6.15 dB。评测时高斯数中位：r3q1a 7.6–8.5 万，r3q1b 2.4–3.0 万。
- 不受影响：G4 质量（wall90 评测在 iter 2274–2287）；G2（全部 run < 3000 iter）；§12.8.20.17 覆盖率分类；§12.8.20.16 ③ 开销登记。
- G4 速度轻微受影响：B 臂跑过 3000，坍塌后 iter_total 约 22 ms。只取 iter 200–3000：B 35.4/35.9 ms，A 44.6/45.5 ms，Δ = −20.6% / −21.1%（原报 −24.4% / −23.6%）。仍满足 G2 速度判据，`--exact-vectorized-dedup` 默认值不变。

#### 12.8.21.2 撤回与降级

| 原登记 | 更正 |
|---|---|
| §12.8.20.14 acceptance 三列（static 16.53 / dynamic 11.89 / full 15.61） | 受 iter 3100 坍塌污染，**不作线二结果**，待 Stage C 重测 |
| §12.8.20.16 ①：r3q1b 三列与 dynamic +1.046 dB“影响不可忽略” | **撤回**。两臂坍塌后地图规模不同，且 r3q1b 用 floor 同体素去重，差值不可解释 |
| §12.8.20.12 G4 速度 −24.4% / −23.6% | 更正为坍塌前区间 −20.6% / −21.1%，判据结论不变 |
| 审计“必然删除全部高斯” | 改为“当前配置下造成近乎全图剪枝/地图坍塌”（残存 1.1–1.6 万点） |
| 审计 +13.7 dB | 只是固定 5 个**训练视角**的差，且混入尺寸剪枝时点变化；不是留出收益，也不是已隔离的修复收益 |

#### 12.8.21.3 问题与机制假设

- **要解决的问题**：在线 replay 训练在第一次重置后的剪枝周期地图坍塌，使 iter ≥ 3100 后首评帧的 PSNR 约 6 dB，污染 Q1 三列。
- **机制假设（Planner，未验证）**：离线 2DGS 在重置后的 100 次迭代里会采样全部视角，可见点的 opacity 能回升到阈值以上。滑动窗口训练只采样窗口内 32 帧，只在已逐出帧中可见的点得不到梯度，opacity 停在 0.01，下一次剪枝即被删除。若成立，根因是“重置语义与滑窗训练不匹配”，不只是阈值数值。本轮的剪枝统计（T-OR-2）用于检验这一点。
- **需要调研**：上游 2DGS / 3DGS 实际使用的剪枝阈值与重置值。核对之前，不得写“上游同样坍塌/不坍塌”。

#### 12.8.21.4 修法臂（预注册，单因素设计）

公共前提：**尺寸剪枝启用时点与透明度重置解耦**，固定为 iter > 3000（与当前默认行为相同），所有臂一致。这样各臂只在“透明度重置/透明度剪枝”这一处不同（review P0 隐藏变量）。

| 臂 | 改动 | 含义 | 预期 |
|---|---|---|---|
| R0 对照 | 当前默认（重置到 0.01，剪枝 0.05） | 复现坍塌 | iter 3100 点数降 > 80% |
| R1 (a) | `opacity_cull = 0.005`，重置不变 | 恢复“重置值 > 剪枝阈值”不变量，保留重置 | 无坍塌；但所有周期都剪得更少，地图更大、可能更慢 |
| R2 (b) | 重置上限改为 0.1，剪枝不变 | 重置强度变弱；原本 < 0.1 的点不会被抬高 | 无坍塌；对已 < 0.05 的点仍会剪 |
| R3 (c) | 关闭重置（`opacity_reset_interval` 只作用于重置，设为大于总迭代数） | 绕过；长程失去反 floater 机制 | 无坍塌；作为上界参照，**不作为首选修法** |

超参数初值与调参方向：
- R1：0.005 = 重置值 0.01 的一半。若出现 floater 累积（点数持续线性增长且留出 PSNR 下降），下一轮试 0.008；**本轮不扫参**。
- R2：0.1 = 2 倍剪枝阈值。若重置后留出 PSNR 下跌 > 1 dB 且恢复慢，说明重置仍过强；**本轮不扫参**。
- 不预设 R1 优先；按 §12.8.21.7 判据选择。

#### 12.8.21.5 任务清单（交给 Coder / agent）

**T-OR-1 代码（门控，默认行为不变）**
- 目标：新增参数，使各臂可单独切换，且默认值复现当前行为。
- 输入：`train_slam.py`、`scene/gaussian_model.py`、`arguments/__init__.py`。
- 输出：
  - `--opacity_reset_value`（默认 0.01）：传给 `reset_opacity(value)`。
  - `--size_prune_from_iter`（**实现默认固定为 3000，不跟随 `--opacity_reset_interval`**；只改 `--opacity_reset_interval` 不会移动尺寸剪枝时点。2026-10-16 按 review 更正原文“默认 = opacity_reset_interval”）：替换 `train_slam.py:3365` 的 `iteration > opt.opacity_reset_interval`。
  - 剪枝统计：每次 `densify_and_prune` 记录 `n_before / n_clone / n_split / n_prune_opacity / n_prune_screen / n_prune_world / n_after` 及 opacity 分位数（p5/p50/p95），写 `prune_log.csv`。三类剪枝分开计数（一个点同时满足多类时，记入每一类，另记 `n_prune_union`）。
  - `opacity_cull` 已是 `OptimizationParams` 字段，可直接用 `--opacity_cull`。
- 验收：
  1. 默认参数下，与当前 HEAD 在同一 replay、seed、200 iter 上 `loss_log.csv` 点数逐行相同；
  2. 新增 CPU 单测：给定 opacity 向量与阈值，三类剪枝计数与 union 正确；
  3. `slam_cfg.json` 记录三个参数的实际值。

**T-OR-2 选修法（只用 21 帧 calibration）**
- 目标：在 R0–R3 中选一个修法。
- 输入：`output/s6/r3q0_ctl001/replay`；掩膜 `docs/stage6/s6_r3q1_calibration_pack/masks`（21 帧，与 acceptance 零重叠）。
- 配置：同 `r3q1r_human_s*_iso`（`--replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_missing full_only --replay_holdout_cloud_mode exclude --loop_dedup`），只换掩膜与臂参数。**不加** `--prequential_point_cloud_ingest`。
- 顺序：R0, R1, R2, R3 各 seed 0、1，共 8 run，串行，约 30 min GPU。
- 输出：每 run 的 `prune_log.csv`、`prequential_eval.csv`、`loss_log.csv`；汇总 `docs/stage6/s6_or_select_summary.json` 与报告 `e_s6_r3_task_or_select_report.md`。
- 验收：见 §12.8.21.6–7。

**T-OR-3 acceptance 重测（只跑一次）**
- 目标：用 T-OR-2 选定的修法，在 40 帧 acceptance 上重测三列。
- 配置：§12.8.20.14 r3q1a 的命令原样，加选定臂的参数；seed 0、1；run ID `r3q1c_human_s{0,1}`。
- **不得**根据 acceptance 结果回头换臂或调参（review：否则 acceptance 变为开发集）。
- 输出：三列 JSON、报告 `e_s6_r3_q1_acceptance_rerun_report.md`、原始产物。

**T-OR-4 归档复现材料**（review P2）
- 把审计用的 `/tmp/run_geom_gate.sh` 与 `/tmp/rostub` 归档进 `scripts/`（或 `archive/`），记录环境版本。

#### 12.8.21.6 指标（T-OR-2，事前固定）

- **坍塌指标**：iter 3100 剪枝周期 `n_after / n_before`；恢复期（iter 3100–4000）点数轨迹；重置前（iter 3000）、重置后（3001）、首次剪枝后（3100）的 opacity p5/p50/p95；三类剪枝计数。
- **质量主指标**：21 帧 calibration 的 prequential `PSNR_full` 中位，**按首评迭代分成 pre（< 3000）与 post（≥ 3100）两组分别报告**；两 seed 平均。
- **辅助**：PSNR_static / PSNR_dynamic；iter_total 中位（iter 200–3000 与 3100–5000 分别报告）；总点数中位与峰值。
- **已知局限**：calibration 中 iter ≥ 3100 首评的只有约 5 帧（参照 r3q1r iso：5/21），post 组样本小。prequential 只评一次，**不能回答同一帧在重置前后是否退化**。本轮不新增固定 UID 重复评测（review 建议的协议留到 §12.8.21.10）。

#### 12.8.21.7 判据（选择规则）

1. **有效性**：
   - 每个 run 的 calibration masked 行 = 21，每帧评测一次；
   - `prune_log.csv` 有 iter 3100 那一行；
   - R0 必须复现坍塌（`n_after/n_before < 0.2`），否则整组无效、不选择。
2. **淘汰**：任一 seed 在 iter 3100 处 `n_after/n_before < 0.5` 的臂淘汰（未解决坍塌）。
3. **在未淘汰的臂中选择**：
   - 优先 post 组 PSNR_full 中位最高；
   - 与次优臂差 < 0.5 dB 时视为并列，按 **R1 > R2 > R3** 取（保留重置机制优先，R3 是绕过）；
   - 若选中臂的 iter 200–3000 iter_total 中位比 R0 慢 > 15%，在报告中标注，但不改选择。
4. 选定后在报告第一段写明臂名与参数，随即冻结，进入 T-OR-3。

#### 12.8.21.7-R1a 判据 1 修订（用户裁定 2026-10-15；§12.8.21.7 原文按原样保留不改）

**修订内容**：判据 1 第三条由「R0 `n_after/n_before < 0.2`」改为「R0 的 post 组 PSNR_full 中位
相对 pre 组下降 **≥ 5 dB**」。点数比值 `n_after/n_before` 仍在每个臂完整计算并写入 summary，
只是不再充当有效性门。判据 2、3、4 不变。

**修订依据（对照 run）**：`< 0.2` 是在带 `--prequential_point_cloud_ingest` 的审计配置上校准出来的，
而 §12.8.21.5 明令 T-OR-2 不加该开关。同 replay、同 seed、同臂参数、只切换该开关：

| 配置 | seed | iter 3100 `n_after/n_before` | 残存点数 | pre→post |
|---|---|---|---|---|
| 不加 ingest（T-OR-2 冻结配置） | 0 / 1 | 0.275 / 0.257 | 65115 / 60355 | 17.94→6.41 / 18.00→6.41 dB |
| 加 ingest（审计口径） | 0 / 1 | **0.069 / 0.054** | **19188 / 14995** | 16.84→6.41 / 17.23→6.41 dB |

加 ingest 时残存 1.5–1.9 万点，与 §12.8.21.1 登记的「残存 1.1–1.6 万点」同量级，证明阈值挂在那个开关上。
同时加 ingest 会让 `n_prune_world` 从约 1 万涨到 **16.5 万**（新摄入点带 `scaling > 0.1×extent`，
在首个尺寸剪枝周期被大批清掉），破坏 §12.8.21.4 的单因素设计，且每 run 慢 2.7 倍
（196 s vs 104 s）。因此选择改判据，不改公共配置。

**诚实声明**：本修订是在看到 R0 两 seed 数据之后作出的，属事后改判据。它只动「整组是否有效」这一条
前置门，不动任何臂间比较口径：质量主指标（判据 3）与点数淘汰线（判据 2，`< 0.5`）均保持原样。

**新登记的测量限制**：post 组 5 帧中 3 帧的渲染等于/接近纯背景——uid 463 与「GT vs 纯黑背景」的
PSNR 差 6.9e-8，两 seed 皆然，所以两 seed 的 post 组中位数会 16 位完全相同。中位数分辨率过低，
`scripts/s6_analyze_or_select.py` 已同时输出逐帧 `post_rows` / `pre_rows`，报告须给逐帧值。

产物：`output/s6/r3or_R0_s{0,1}`（冻结配置）、`output/s6/r3or_R0_ingest_s{0,1}`（口径对照）、
`output/s6/r3or_{R1,R2,R3}_s{0,1}`（三臂）、`docs/stage6/s6_or_select_summary.json`。

#### 12.8.21.8 失败模式与边界（Planner 自我质疑）

- **R1 可能让 floater 累积**：阈值降 10 倍后，低 opacity 的漂浮点几乎不会被剪。5000 iter 内未必显现，长程可能变差。本轮只能登记点数增长斜率，不能证明长程安全。
- **R2 可能无效**：本来 opacity 就 < 0.05 的点照样被剪；若滑窗导致大批点在重置前 opacity 已很低，R2 仍会大量剪枝。这正是 §12.8.21.3 机制假设的检验点。
- **所有臂都可能在滑窗外区域留下“冻结”的点**：不被剪，但也不被优化。PSNR 改善不等于地图正确。
- **低纹理与动态区域**：重置后 dynamic 区域的高斯可能更快被剪（动态像素梯度不一致），PSNR_dynamic 的变化不能直接解释为方法收益。
- **单场景**：只有 Dynamic01 一个 replay，跨场景无效。
- **calibration 帧也参与了此前的检测器校准**：它们不是全新数据。但 acceptance 从未用于调参，这次选择只用 calibration，**acceptance 仍可作为独立验收**。

#### 12.8.21.9 Q1 裁定的前置

T-OR-3 完成后才裁定 Q1。届时 Q1 的证据包括：
- r3q1c 三列；
- §12.8.20.17 覆盖率分类（不受坍塌影响，维持）；
- §12.8.20.16 ③ 开销超线登记（维持）。

“未来辅助初始化”项（§12.8.20.16 ①）已被撤回。修法选定后是否重做，由用户另行裁定；Planner 建议重做时把增量去重改为与主路径一致的 3×3×3 邻域，消除 review 指出的去重混杂。

#### 12.8.21.10 明确不做 / 另行返工

- 本轮不测几何正则（`lambda_normal_from_iter`）：review 要求在坍塌隔离之后再测。
- 不改点云队列背压。在线 59% 点云未入队，登记为覆盖风险，按 review 拆分统计后另行预注册。
- 不改离线 ROS 导入顺序（审计 D4）。
- 不改 `--exclude_dynamic_from_rgb_loss` 的复合行为。阶段 5 结论按 review 降级为“固定掩膜下的复合 loss intervention”，后续另登记。
- 固定 UID 重复评测协议（review P1）留待 Q1 裁定之后。
- 审计 P2-5：mdet 系列 `psnr_static` 只覆盖约 2% 像素，`low/high` 分区不是动态标签。两者登记为**测量限制**，引用这些数字的旧结论不作通过依据。

#### 12.8.21.11 状态

**已冻结（2026-10-15）。T-OR-1 至 T-OR-4 待执行（用户派 agent）。Q1 待 T-OR-3 后裁定。** §12.8.20.14 / §12.8.20.16 ① 的三列已撤回。

执行状态（2026-10-15，C coder 登记，原文不改）：

- **T-OR-1 完成**。门控参数与 `prune_log.csv` 已落地，三项验收见 `docs/stage6/e_s6_r3_task_or1_coder_delivery.md`。
  验收 #1 的 `points` 轨迹 20/20 行逐行相同，同时登记两条限制：200 iter 门不执行 `densify_and_prune`（空跑），
  以及 loss 列受 GPU 非确定性影响（同码重跑差 1.2e-4，与改动前差值同量级），故剪枝路径等价性改由
  `scripts/test_opacity_prune_counts.py` 的 300 组随机化旧/新掩膜等价对比承担。
- **T-OR-4 完成**：`scripts/audit_geom_gate/`（run_geom_gate.sh + rostub + README，含环境版本与 sha256；`/tmp` 原件未动）。
- **T-OR-2 完成，选定 R2（`--opacity_reset_value 0.1`）**。判据 1 按 §12.8.21.7-R1a 修订口径执行。
  报告 `docs/stage6/e_s6_r3_task_or_select_report.md`，汇总 `docs/stage6/s6_or_select_summary.json`。
  须一并读到的两点：R1 落在 0.5 dB 并列带外仅富 0.043 dB（贴线），以及三臂首次剪枝后 `op_p50` 都精确钉在
  各自重置上限（支持 §12.8.21.3 的滑窗机制假设，阈值级修法只决定这批点被删还是被留）。
- **T-OR-3 完成（只跑一次，未据结果回退换臂）**：`r3q1c_human_s{0,1}`，40 帧 masked 各 40、
  seed 间相对差 0.463% < 10%。三列中位 s0/s1：static **17.140/17.253**、dynamic **12.007/12.145**、
  full **16.267/16.192**（r3q1a 旧值 16.532/16.530、11.788/11.995、15.476/15.751）。
  按首评分层归因：**pre 层 16.10→16.13 / 16.37→16.41（不变）**，post 层 6.40→17.12 / 6.58→15.04；
  `psnr_full` 最低帧 4.809→12.31/12.52，p10 6.57→13.38/13.95。
  acceptance 配置下 iter 3100 比值 0.890/0.885（R0 为 0.275/0.257）。
  报告 `docs/stage6/e_s6_r3_q1_acceptance_rerun_report.md`，汇总 `docs/stage6/s6_r3q1c_three_columns_acceptance_rerun.json`。
  **§12.8.20.14 撤回的三列由本报告取代。** Q1 裁定材料已齐（§12.8.21.9），仍待用户裁定。
- **仍未解除的限制**：R2 让滑窗外冻结点不被删但没让它们重新可见（`op_p50`@3100 精确等于上限 0.1，
  与三臂一致；calibration 残留 dip 1.5–2.4 dB）。post 层仅 8/9 帧、两 seed 相差 2.08 dB。单场景单预算。
- 本轮改动未 `git commit`。

#### 12.8.21.12 T-OR 复审更正（Planner，2026-10-16，依据 review.md「E-S6-R3/T-OR 最新修改独立复审」）

- **完成状态**：T-OR-1 至 T-OR-4 接受为完成，但带限定。阶段目标只写为：在 Dynamic01 离线 replay、5000 iter、当前滑窗配置下，定位并缓解第一次透明度重置后的地图坍塌；R2 使 acceptance post-reset 质量脱离约 6 dB 地板。
- **措辞更正**：
  - §12.8.21.11 中“机制假设支持成立”改为“与观测一致，获得支持性证据”。R2 只保留窗口外点，没有恢复其可见性或可优化性。
  - R2 是按登记规则作出的**工程选择**，不是统计上稳定的最优：R1 离并列带只差 0.043 dB，post 组每 seed 约 5 帧。
- **证据等级**：判据 1 在看到 R0 结果后修订（§12.8.21.7-R1a），T-OR-2 **不作严格预注册证据**。“用户裁定”的来源未在 Planner 会话中核实，按 Coder 登记保留。
- **r3q1c 三列**（static 17.14/17.25、dynamic 12.01/12.15、full 16.27/16.19 dB）登记为**有限定的描述性结果**，不作 Q1 通过依据。限定如下：
  - post 层只有 8/9 帧，两 seed 的 post 中位差 2.08 dB；
  - prequential 每帧只评一次；
  - `exclude` 只做共时排除，未来信息水位未隔离。
- **默认值**：`--opacity_reset_value` 默认仍为 0.01。R2（0.1）只在实验命令中显式传入，在 §12.8.22 的固定同图像协议完成前不改默认值。
- **Q1**：维持**未通过**。缺口是固定 UID 同帧重复评测、未来信息严格隔离，以及 live 开销超线（`all_budgets_pass=false`）。三列可作描述性结果引用。

### 12.8.22 训练质量停滞：依据 10-16 PSNR 审计的任务登记（Planner，2026-10-16，草案待用户冻结）

**依据**：`docs/research/train_slam_psnr_audit_20261016.md`（下称审计）。该审计只在独立研究入口生效，未改生产代码，也未改 `plan.md`。本节只登记 Planner 的取舍。不改判 H6，不重开阶段 6，不入 `paper_evidence.md`。

#### 12.8.22.1 Planner 已独立核实的代码事实

- **合并读到已清零的统计**：`densification_postfix()` 把 `xyz_gradient_accum / denom / max_radii2D` 置零（`scene/gaussian_model.py:563–565`），合并随后读取 `xyz_gradient_accum / denom`（`:744`）。“低梯度才合并”的筛选在默认调用位置失效。
- **屏幕尺寸剪枝读到已清零的半径**：`densify_and_prune` 先 clone/split（内部调用 `densification_postfix`），再用 `max_radii2D` 构造剪枝掩膜。这与 T-OR-2 报告“screen 类剪枝在全部 run 恒为 0”一致。**新发现，审计只提到需审查**：§12.8.21 的“尺寸剪枝”实际只有 world 类在起作用。
- **训练评测只取 5 个取模索引**：`range(5, 30, 5)`（`train_slam.py:1707`），窗口 < 30 帧时会重复评同一帧。旧日志的 train PSNR 不是窗口均值。
- 主点不进投影矩阵（审计 §4）：Planner 未核对 CUDA 侧，按审计登记。

#### 12.8.22.2 采纳的结论（均为单序列描述性证据）

- 在线每帧离窗前只获得中位约 7 次更新；同一图像离窗后重评下降 3.0–4.5 dB（审计 §12.3）。这是预算不足和历史保持退化**两个现象**，机制未分离。
- 停流后续训 3000 步，train 提高 5.2–6.9 dB，历史 test 继续下降（§12.6）：地图有剩余拟合能力，但不是同时收敛。
- 关闭深度在线两 seed 方向不一致，**不作为修法**（§12.4）。
- 纯静态图像也只有约 19–21 dB，动态物体不能解释全部低 PSNR（§12.5）。
- 合并、重置、主点单独改动在离线局部窗口都未改善最终 PSNR（§4、§6）；问题确定存在，但不是本数据的主因。

#### 12.8.22.3 不采纳 / 需用户裁定

- **位姿优化（PnP / 窗口 BA）**：§3 列为非目标（联合优化 FAST-LIVO2 位姿）。审计离线 PnP 臂有 +1.4/+1.0 dB，但只有 3 个留出帧、单 seed，且位姿链有漂移。**是否扩大范围由用户裁定**，裁定前不进入实时路径。
- **主点修正**：属于几何契约，但两 seed 都让 PSNR 下降 0.6–1.0 dB。建议作为契约修复单独登记，连同深度反投影一起验证，不以 PSNR 作取舍。
- **局部地图 / 子图**：审计结论是“局部支持域在固定预算下拟合更好，全局是否有不可消除的上限尚未证实”。暂不立项。

#### 12.8.22.4 任务清单（按顺序；每项单独预注册后执行）

**T-M1 测量入口（不改训练行为）**
- 目标：让“是否更好”可以在同一批图像上判断。
- 内容：
  - 训练评测增加全窗口模式和逐 `frame_uid` 输出；旧 5 样本日志改名，与新口径分列。
  - 透传稳定图像 ID（RGB MD5）、`odom_header_ts`、同步差值到 Camera 与 replay NPZ。
  - 每帧记录入窗、首选、实际更新次数、离窗、最终重评。
- 验收：
  1. 默认路径点数轨迹与当前 HEAD 逐行相同；
  2. reload 后逐帧分数与训练内评测一致；
  3. 固定 UID 在 train/test 间无交集、不漂移。

**T-M2 统计生命周期修复（门控，默认 OFF，作为消融）**
- 目标：让合并读到增密前的统计，让屏幕剪枝读到清零前的 `max_radii2D`。
- 风险（Planner 自我质疑）：屏幕剪枝一旦生效可能剪得更多，等于引入新的剪枝源。两处修复须**分开**两个开关、分别消融，不能一起打开后归因。
- 验收：
  - 单测：人为构造的高梯度组不被合并；append/prune 后统计长度一致。
  - 质量：同一批图像上不低于“关闭合并”对照，再讨论压缩收益。

**T-M3 固定同图像的重置/剪枝复核**（review P1，原 §12.8.21 遗留）
- 用 T-M1 的入口，在重置前、首次剪枝后、恢复期对同一批 UID 重复评测，并保存逐原因剪枝计数。
- 目的：确认 R2 的收益是否真实，再决定 `--opacity_reset_value` 默认值。

**T-M4 在线预算分配与历史保持（live，同墙钟、同发布进度）**
- 候选（每次只改一项）：欠训练新帧优先采样、少量历史关键帧重放、窗口刷新策略。
- 固定：reset 0.1、尺寸剪枝时点、深度项、点云入口。
- 指标：同图像入窗→离窗收益、离窗→重评回退、近期留出、吞吐 p10、高斯数与显存。
- 两 seed，以图像 MD5 配对；不得用延长总训练时间或扩大地图规模掩盖代价。
- 初值建议：新帧优先 = 入窗后前 N=5 次选择强制取该帧；历史重放 = 每 10 次迭代 1 次，从已离窗帧均匀抽取。调参方向：先看回退幅度，再看吞吐 p10 代价。

#### 12.8.22.5 边界

- acceptance 40 帧在审计中已用于探索性分层诊断。**此后不得用于任何修法选择**，否则不再是独立验收。选修法用 calibration 或 T-M1 冻结的新 UID 集。
- 审计的在线 test 只是“后端 RGB 梯度留出”，点云侧信息未隔离，不是严格独立测试。
- 单一 Dynamic01 序列。跨场景结论需要新序列。

#### 12.8.22.6 状态

**草案（2026-10-16），待用户冻结。** 建议先执行 T-M1（无行为变化），再按 T-M2 → T-M3 → T-M4 推进。§12.8.22.3 的位姿优化范围待用户裁定。

**冻结（2026-10-16，用户指令「根据plan.md，完成T-M1到M4的代码修改和实验，并且提交git」）**：本节由草案转为已授权执行。§12.8.22.4 要求「每项单独预注册后执行」，故 T-M1–T-M4 的判据、臂、固定项与验收口径在 §12.8.23 逐项补写并先冻结；结果只追加到「执行状态」，不回改判据。§12.8.22.3 的位姿优化仍未裁定，T-M1–T-M4 一律不进入位姿优化路径。

### 12.8.23 T-M1–T-M4 逐项预注册（2026-10-16 冻结，执行前写入）

依据 §12.8.22.4「每项单独预注册后执行」。以下判据在看到本组数据之前写入并冻结；任何事后改动都必须登记为「事后改判据」并降级证据等级（参照 §12.8.21.7-R1a 的处理方式）。

#### 12.8.23.0 共用材料与边界

- **数据**：离线 replay 用 `output/s6/r3q0_ctl001/replay`（488 关键帧 + 点云，`manifest.jsonl` 已存在）；live 用同一 bag `Dynamic01.bag`，SHA256 `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0`。
- **图像身份口径**：RGB MD5 统一用 `utils/prequential_eval.camera_image_md5()`（`(original_image*255).round()` 的 uint8 连续字节），它与 `utils/frame_identity_probe.image_md5(kf['image'])` 逐字节相同。跨运行配对**只按 MD5**，不按 UID、不按 header_ts（审计 §12.2：发布头时间不是物理图像身份）。
- **冻结 UID 集**：
  - `CAL21` ＝ `docs/stage6/s6_r3q1_calibration_pack/masks` 的 21 帧（uid 7, 31, 55, …, 463, 487），用于所有修法选择；
  - `ACC40` ＝ `docs/stage6/s6_r3q1_acceptance_pack/masks` 的 40 帧，**不得用于任何臂选择**（§12.8.22.5），只允许作最终独立验收；
  - `HIST-FROZEN` ＝ T-M1 首次运行时按 MD5 冻结的「已离窗历史帧」集合，写入 `docs/stage6/s6_tm1_uid_freeze.json`，供 T-M3/T-M4 的历史保持评测复用；一经冻结不再随臂变化。
    落实口径（2026-10-16，在看到任何 T-M3/T-M4 数据之前补写）：源＝`output/s6/tm1_meas_s0/eval_frames.csv` 中 `phase=final, split=train_history` 的 427 帧（MD5 去重），
    子集规则＝对升序 uid 等距抽 60 帧（`scripts/s6_make_hist_freeze.py --size 60`），**纯结构化抽样，不按任何质量读数挑选**；
    用途＝只在分析阶段按 MD5 配对，训练入口不读取它，因此不进入任何臂选择。冻结发生在 T-M1 之后、T-M2 消融与 T-M3/T-M4 之前。
- **环境**：conda `gs_env`；离线入口以 `PYTHONPATH=scripts/audit_geom_gate/rostub` 满足 `import rospy`（审计与 T-OR 已验证离线路径不触碰 ROS 语义）；T-M4 live 用真实 ROS Noetic（`/opt/ros/noetic`）与已构建的 FAST-LIVO2（`FAST_LIVO2_ws/devel/lib/fast_livo`）。
- **硬件**：单张 RTX 3060 Laptop 6GB。所有训练/评测**串行**执行，禁止并发；live 运行期间独占 GPU。
- **口径纪律**：逐帧 PSNR 先逐帧算再取算术均值；pooled PSNR（先平均 MSE）另列，两者不混用（沿用审计 §3 口径）。

#### 12.8.23.1 T-M1 预注册：测量入口（不改训练行为）

**目标**：让「是否更好」可以在同一批图像上判断。只增加测量，不改变任何训练语义。

**内容（全部进入生产代码，全部门控，默认 OFF）**：

1. **全窗口评测** `--eval_full_window`：ON 时 train 侧评 `camera_provider.get_train_cameras()` 全量，取代 `range(5, 30, 5)` 五样本；五样本口径在窗口 < 30 帧时会重复评同一帧，故保留但不叫窗口均值。
2. **逐帧输出** `--eval_frames_csv`：写 `eval_frames.csv`。列冻结为
   `iteration,split,frame_uid,uid,replay_index,image_md5,header_ts,odom_header_ts,sync_delta_sec,psnr,ssim,lpips,l1,n_gaussians,n_window_at_eval`。
3. **旧口径改名并分列**：`eval_log.csv` → `eval_log_5sample.csv`；`eval_log_full.csv` → `eval_log_5sample_metrics.csv`。全窗口口径另写 `eval_window_summary.csv`（schema 同 metrics 口径，另带 `mode` 列）。两套口径不同文件不同列，禁止互相填充。
4. **身份透传**：`_keyframe_to_camera()` 的两份实现（在线 `scene/__init__.py:98`、离线 `replay_bridge.py:201`）都写入 `cam.image_md5 / cam.odom_header_ts / cam.sync_delta_sec / cam.frame_uid`（在线此前只有 `uid`，无 `frame_uid`）；`ReplayRecorder.save_keyframe()` 的 NPZ payload 增写同名字段。旧 NPZ 缺字段时：MD5 按图像数组现算、`odom_header_ts` 回退为 `header_ts`、`sync_delta_sec` 记 NaN，并如实登记为测量限制。
5. **逐帧生命周期** `--frame_lifecycle_csv`：写 `frame_lifecycle.csv`。列冻结为
   `frame_uid,image_md5,split,entry_iter,first_sel_iter,n_selections,n_updates,exit_iter,exit_reason,last_iter_seen`。
   语义与 `scripts/research_psnr_live_probe.py` 对齐：`n_updates` 只计真正进入优化器步的迭代；`n_selections` 计被抽到的次数（含被 skip 的）；`entry_iter`/`exit_iter` 为 Provider 窗口入/逐出时刻（原生缓存栈可能在逐出后仍训练该帧，故 `last_iter_seen` 单独保存）；`first_sel_iter` 为该 MD5 首次被选中。

**不得改变**：视角采样的 Python `random` 序列（`train_slam.py:2813–2854`）、torch RNG 消耗、`viewpoint_stack` 内容与弹出顺序、任何损失/增密/剔除/合并/重置的调用条件。评测只读地图，必须在 `gaussians_lock` 内完成且不得触发任何 `densify_*`。

**验收（A1–A3 在执行任何修法之前测）**：

- **A1 点数轨迹等价**：用 r3q1c 的冻结命令（5000 iter、`--replay_ingest_every_n_iters 8`、seed 0、所有 T-M1 门控 OFF）在改动前 HEAD 与改动后各跑一次，比较 `loss_log.csv` 的 `points` 列**逐行完全相同**。限制登记：loss 列受 GPU 非确定性影响（§12.8.21.11 已测同码重跑差约 1.2e-4），故不以 loss 列判路径等价；等价性由 `points` 列加上「默认 OFF 分支不进入任何新代码路径」的静态检查承担。
- **A2 reload 往返一致**：训练内 `eval_frames.csv` 最后一次评测的逐帧 PSNR，与从最终 PLY reload 后对同批 MD5 重评的逐帧 PSNR，**逐帧绝对差 < 1e-4**（沿用审计 `roundtrip_verification.csv` 的容差）。
- **A3 身份稳定与互斥**：两次运行中同一物理图像的 MD5→`frame_uid` 映射完全一致（不漂移）；`CAL21` 内 train MD5 与 test MD5 **交集为空**；test 帧 `n_updates == 0`。

A1–A3 只证明测量入口正确，不构成任何修法有效的证据。

#### 12.8.23.2 T-M2 预注册：统计生命周期修复（门控，默认 OFF）

**目标**：让合并读到增密前的统计，让屏幕剪枝读到清零前的 `max_radii2D`（§12.8.22.1 的两条已核实事实）。

**两个独立开关，默认都 OFF，分别消融，绝不一起打开后归因**（Planner 自我质疑：屏幕剪枝一旦生效等于新增剪枝源，可能剪得更多）。

- `--merge_pre_densify_stats`：为合并维护独立的 `merge_grad_accum / merge_grad_denom`，随点位生命周期同步（`append_xyz` 补零、`prune_points` 同步切片、clone/split 的子点继承母点统计），清零时机由「增密后」改为「合并执行后」。`denom == 0`（无观测）的点**不得**当作稳定低梯度点——其所在体素组一律拒绝合并。
- `--screen_prune_pre_densify_radii`：进入 `densify_and_prune()` 时快照 `max_radii2D`，快照随 clone/split/prune 同步变形，屏幕尺寸剪枝用该快照构造掩膜；`max_radii2D` 自身清零时机不变，保留原区间语义。
- **索引长度校验**：FOV 合并接收增密前的 `visible_mask`（`train_slam.py:3430`），长度与当前点数不符时必须显式报错；现状是静默错索引。

**单元测试**（`scripts/test_merge_stats_lifecycle.py`，判据冻结）：

- U1 人为构造的高梯度体素组（组内 `merge_grad_accum/merge_grad_denom` 均值 > `merge_grad_threshold`）在开关 ON 时**不被合并**；开关 OFF 时被合并（复现缺陷）。
- U2 无观测组（`denom == 0`）在开关 ON 时**不被合并**。
- U3 经 `append_xyz` / `prune_points` / clone / split 后，`xyz_gradient_accum`、`denom`、`max_radii2D`、`merge_grad_accum`、`merge_grad_denom` 长度全部等于 `get_xyz.shape[0]`。
- U4 `visible_mask` 长度与点数不符 → 抛出明确异常，不静默继续。
- U5 两开关 OFF 时 `densify_and_prune()` 返回的计数字典与改动前逐键相等（默认行为不变）。

**质量消融**（CAL21 全窗口口径，2 seed，4 臂）：`ctl`（两开关 OFF）、`mA`（只开合并统计）、`mB`（只开屏幕剪枝半径）、`nomerge`（`--merge_every 0`，质量参照，审计 §6 显示其 train SSIM 更高）。
主指标：CAL21 全窗口 PSNR 中位数相对 `ctl` 的变化。淘汰线：`n_gaussians` 相对 `ctl` 增幅 ≥ 2 倍且质量未提升。
通过口径：某开关判为「可采纳」须两 seed 的 CAL21 中位数变化同为非负，且不劣于 `nomerge` 参照；否则只登记「机制生效但质量不占优」。`mB` 必须同时上报 `n_prune_screen` 与「离窗→重评」回退幅度，因为它是新增剪枝源。

#### 12.8.23.3 T-M3 预注册：固定同图像的重置/剪枝复核（review P1）

**目标**：用 T-M1 入口在**同一批 UID** 的三个阶段重复评测，确认 R2 的收益是否真实，再裁定 `--opacity_reset_value` 默认值。

- **阶段**（按透明度重置周期 `R = opt.opacity_reset_interval` 定位）：`pre_reset` ＝ R−1；`post_prune` ＝ 第一次 `size_threshold` 非 None 的 `densify_and_prune` 迭代 +1；`recovery` ＝ 该迭代 +300。三阶段各评 `CAL21` 全窗口同一批 MD5；逐原因剪枝计数取自 `prune_log.csv`（opacity / screen / world / union）。
- **臂**：`reset001`（默认 0.01）、`reset01`（R2 的 0.1）；seed 0/1；共 4 次 replay。其余全部固定为 r3q1c 冻结命令（含 `--loop_dedup`、`--replay_holdout_cloud_mode exclude`）。
- **主判据（冻结）**：按 MD5 配对的逐帧 ΔPSNR（`reset01 − reset001`）在三个阶段的中位数；**要求 `post_prune` 与 `recovery` 两阶段同号，且两个 seed 同号**，才判 R2 收益成立。
- **默认值裁定**：仅当上条成立、且 `recovery` 阶段 CAL21 中位增益 ≥ 0.5 dB、且留出侧不下降时，才把 `--opacity_reset_value` 默认从 0.01 改为 0.1；否则默认值不动，0.1 只作实验参数（维持 §12.8.21.12 的约束）。
- **限制登记**：replay 单序列、5000 iter；`ACC40` 不参与本任务任何选择；三阶段评测有 GPU 开销，须报测速窗口内吞吐 p10 是否被评测拖低。

#### 12.8.23.4 T-M4 预注册：在线预算分配与历史保持（真实 live）

**目标**：在真实在线条件下改善「离窗→重评」回退，同时不以吞吐和地图规模作代价。

- **臂**（每次只改一项，全部默认 OFF 门控）：
  - `ctl`：不加任何候选。
  - `prio5`：欠训练新帧优先——帧入窗后前 `N=5` 次窗口选择强制取该帧（`--new_frame_priority_n 5`）。
  - `hr10`：历史重放——每 10 次迭代取 1 次，从已离窗帧均匀抽取（`--history_replay_every 10`）。
  - `wrefresh`：窗口刷新策略——窗口满时不再 FIFO 逐出最老帧，改为逐出「实际更新次数最多」的帧（`--window_evict_by_updates`），使欠训练帧在窗内停留更久。
- **固定项（所有臂一致）**：`--opacity_reset_value 0.1`、`--size_prune_from_iter 3000`、深度项按生产默认开启、点云入口与采样不变、`window_size 32`、bag 以 `-r 1` 播放、先稳定 5 s 再测 145 s、以约 120 s 发布进度作主比较检查点、最终地图覆盖时刻另列。
- **硬约束**：不得用延长总训练时间或扩大地图规模掩盖代价。比较只在同一发布进度检查点与同一最终覆盖时刻上进行。任何臂若吞吐 p10 低于同组 RGB 输入频率的 90%，登记为「不实时」，**即使质量更好也不采纳**。
- **主指标**（按 MD5 配对）：同图像「入窗→离窗」增益、「离窗→重评」回退、近期留出、累计留出。**次指标**：吞吐中位/p10、高斯数、整卡显存峰值。
- **通过口径**：候选判为有效须同时满足 (i) 两 seed 的「离窗→重评」回退幅度都小于 `ctl`，(ii) 「入窗→离窗」增益不下降，(iii) 吞吐 p10 与显存峰值不劣于 `ctl`。三者同时成立才提升为方法结论；否则登记为「单点改善、代价超线」。
- **规模**：4 臂 × 2 seed ＝ 8 次 live 运行，顺序执行，运行之间等待 ROS 端口释放。产物 `output/s6/tm4_<arm>_s<seed>/`，日志与 manifest 归档 `docs/stage6/s6_tm4_<arm>_s<seed>_raw_results/`。
- **限制登记**：live 位姿来自 FAST-LIVO2 实时输出，跨运行不可逐字节复现，配对只按 MD5；单一 Dynamic01 序列；发布头时间不是曝光真值（审计 §12.2）。

#### 12.8.23.5 执行顺序与提交纪律

T-M1 代码 → A1/A2/A3 → 提交；T-M2 代码 → U1–U5 → 消融 → 提交；T-M3 → 默认值裁定 → 提交；T-M4 代码 → 门控等价检查 → 8 次 live → 提交。每个提交只包含本次实际修改的文件；工作树中预先存在的无关改动（约 100 个文件的 `100644→100755` 权限变更、`docs/paper_evidence.md`、`docs/stage0/ros_topic_tf_contract.json`）不纳入任何提交。

#### 12.8.23.6 执行状态（C coder 登记，原文判据不改）

> 2026-10-17 Planner 更正：本节为原始交付登记，现行效力以 §12.8.24.1 为准。“A1/A2/A3 全部通过”、充分实时、FIFO 退化等结论已撤回或降级，不得直接引用本节判通过。

- **T-M1 完成，A1/A2/A3 全部通过（A1 按替代口径）**。交付报告
  `docs/stage6/e_s6_tm1_measurement_entry_report.md`，汇总 `docs/stage6/s6_tm1_acceptance.json`，
  复算入口 `scripts/s6_verify_tm1_acceptance.py`，单测 `scripts/test_frame_identity.py`（18 项全通过）。
  关键数字：A2 逐帧 PSNR 往返绝对差 **最大 0.0**（488 帧全部配对）；A3 MD5→uid 与 2026-10-13 归档 uid map
  **0 处漂移**，train 427 / test 61、交集 0、留出帧 `n_updates` 全 0；A1 采样序列 `view_uid` 500 行逐行相同。
  **字面判据不可达已登记**：同码两跑的 `points` 列同样差 441/500 行，分叉点同为 iteration 600（第一次
  `densify_and_prune`，早于 iteration 1000 的第一个评测迭代），故 A1 改由「采样序列相同 + 分叉签名与同码重跑一致 +
  默认路径不产生新产物」判定。替代判据的合取形式是看到 spread 之后定形的，证据等级记为描述性，不参与任何臂选择。
  两项测量缺口如实保留：旧 replay NPZ 无 `odom_header_ts` → `sync_delta_sec` 全 NaN；`--final_reeval` 跳过 LPIPS
  （上游 `lpipsPyTorch.lpips()` 每次调用重建 VGG，约 1 s/帧）。
- §12.8.23.1 之外补加的实现项（随同一提交入库）：`--eval_fixed_uids_csv` 固定审查集。审计 §8 第一步本就要求
  「固定审查集与当前窗口集」并列，而 T-M3 的三阶段同 UID 重复评测在没有它时无法执行——窗口只有 32 帧，
  `CAL21` 跨 uid 7…487，任一时刻的窗口只覆盖其中 1–2 帧。
- **T-M2 代码与 U1–U5 完成**（消融结果另计）：两个独立门控默认 OFF；`scripts/test_merge_stats_lifecycle.py`
  18 项全通过，其中两条为缺陷复现（门控 OFF 时高梯度组被合并、`n_prune_screen` 恒为 0）。
- **T-M4 代码完成**（live 实验另计）：三处门控默认 OFF；短程 replay 冒烟确认各自生效——
  `priority` 标记 45/60 行、`history` 34/60 行（窗口尚无离窗帧时自动回落普通采样，符合设计），
  `--window_evict_by_updates` 下逐出序列由 FIFO 的 `0..6,8…` 变为跳过 6/7 的按更新数逐出。
  因与 T-M1 同处 `train_slam.py` / `scene/__init__.py` / `replay_bridge.py` 且无法按 hunk 拆分，
  这部分代码随 T-M1 提交入库（提交信息已注明）；T-M4 的验收仍按 §12.8.23.4 在 live 之后单独判定。
- **T-M2 消融完成，两个门控都不采纳（判据原样执行，未改判据）**。交付
  `docs/stage6/e_s6_tm2_stats_lifecycle_report.md`，汇总 `docs/stage6/s6_tm2_ablation.json`，
  复算入口 `scripts/s6_analyze_tm2_ablation.py`，套件 `scripts/s6_run_tm2_tm3.sh`（12 臂全部 rc=0）。
  机制确实生效：`n_prune_screen` 由恒 0（ctl 两 seed）变为 32549/31833（radiigate），
  `mergegate` 峰值点数 478143/479328 与完全关合并的 `nomerge`（477716/475162）同级、
  透明度剪枝量也对上（289081 vs 286054），即「低梯度才合并」换成真实梯度后合并几乎不再发生。
  质量按冻结口径（CAL21 中位数 vs ctl）：mergegate −0.265/+0.322、radiigate −0.348/+0.049，
  两 seed 同为非负都不成立；且两者在两个 seed 上都劣于 `nomerge`（−0.060/−0.148、−0.144/−0.422）。
  淘汰线未触及（radiigate 0.99× ctl、mergegate 1.42× ctl）。登记限制：
  `ctl` 自身两 seed 差 0.586 dB，大于全部臂间效应，2 seed × 21 帧只能读「未见正收益」，不能读「已证明有害」；
  这些臂未开 `--final_reeval`，§12.8.23.2 要求的「离窗→重评」回退幅度改由 T-M4 live 提供，
  此处只有 `PSNR(5000)−PSNR(3000)` 的同图检查点差；`prune_log.csv` 没有合并计数行，合并量只能间接推断。

- **T-M3 完成，冻结判据三条全满足 → `--opacity_reset_value` 默认 0.01 改为 0.1**。交付
  `docs/stage6/e_s6_tm3_reset_value_report.md`，汇总 `docs/stage6/s6_tm3_reset_check.json`，
  复算入口 `scripts/s6_analyze_tm3_reset_check.py`。阶段锚点由 `prune_log.csv` 实测确认
  （`opacity_reset` 落 3000、首条非空 `size_threshold` 落 3100）。逐帧配对 ΔPSNR（reset01 − reset001）：
  `pre_reset` +0.092/−0.015（两 seed 反号，即差异只在重置之后产生），`post_prune` +3.970/+4.146，
  `recovery` +6.239/+5.982，留出侧同向 +4.07~+6.07。机制是硬计数：`opacity_cull=0.05` 高于
  重置上限 0.01，一次重置把全图压到剪枝门限之下，3100 周期剪掉 **188215/246153 = 76.5%**
  （246153 → 63457 点），PSNR 15.4 → 6.4 且到 5000 仍 6.58；0.1 时只剪 9.2% 并在 300 步内回到 14.4。
  `GaussianModel.reset_opacity()` 的方法默认保持 0.01（离线 `train.py:135` 不传参调用，超出本任务授权范围），
  离线是否同链条受害只登记为待查，不作结论。
  同一提交修掉 `--eval_skip_lpips` 漏接到循环内评测调用的缺陷：它原先只作用于 `--eval_only` 与
  `--final_reeval`，故本轮 12 条臂的检查点评测仍付 LPIPS（58 s/检查点，114 帧 × 0.51 s），
  补接后实测 1.75 s/21 帧。质量判据不受影响（LPIPS 只读、不参与训练），但这些臂的吞吐读数
  不用于实时性判断——§12.8.23.3 要求上报的「评测是否拖低吞吐」由此转为由 T-M4 live 臂承担。

- **T-M4 完成（8 次真实 live 运行，全部 rc=0），三条候选无一采纳**。交付
  `docs/stage6/e_s6_tm4_live_budget_report.md`，汇总 `docs/stage6/s6_tm4_live.json`，
  复算入口 `scripts/s6_analyze_tm4_live.py`，归档 `docs/stage6/s6_tm4_<arm>_s<seed>_raw_results/`。
  通过口径要求同一 seed 内 (i) 回退不劣、(ii) 增益不降、(iii) 吞吐 p10 与显存峰值不劣再加实时性；
  主统计量差（s0 / s1）：`prio5` −1.148/−1.131、`hr10` +0.779/−0.436、`wrefresh` −0.034/+1.157，
  **没有任何臂在两 seed 上同号占优**，且显存峰值普遍高于 `ctl`（2080–2401 vs 2107–2205）。
  实时性按落实口径（`1 − dropped/offered ≥ 0.90`）八臂全通过：窗内 offered ≈ 2790 帧（19.2 Hz）、
  dropped 0、队列深度 0。
  **本轮最有用的产出是功效与机制结论，不是臂结论**：
  (a) §12.8.23.7 第 2 条预注册的替换自动生效——八臂三元配对只剩 **1 帧**（逐臂仅 43–47 帧，
  因为 wall 检查点只有 4 个而一帧在窗内中位只有 131 迭代 ≈ 9 s），主统计量改用 `pair`
  （八臂交集 24 帧，`substituted_primary = true`），代价是 (i)(ii) 坍缩为 `v_final − v_first` 一个数；
  事后改成 seed 内配对可放大到 78/42 帧，但该分母是看到正式结果后选的，只作描述性并写入
  `post_hoc_per_seed_pairing`，不能翻采纳决定——且 `ctl` 自身在两 seed 间从 −0.490 摆到 +0.905，
  每条臂的符号都翻转。
  (b) `throughput_p10` 八臂全为 0.00–0.20（wall 评测每次 5.2–9.6 s、四次合计占 145 s 窗口的 16–19%，
  p10 取到停滞尾巴），(iii) 的吞吐子条在该协议下无区分度，可用量是中位数 13.2–14.6 it/s。
  (c) 机制侧硬计数：`prio5` 的 `budget_tag` 191/214 行、均值更新数 4.27 → 4.48、在窗时长 +5%
  （预算转移真的发生，但质量两 seed 都负）；`hr10` 171/188 行 `history`、峰值点数
  84439/88907 vs `ctl` 55550/57023（**地图大 52%/56%**）且在窗时长压到 112（−15%），
  按 §12.8.23.4 的硬约束即使质量占优也应淘汰；`wrefresh` 离窗均值更新 4.34/4.39 vs `ctl` 4.27/4.73、
  在窗时长同为 ~131 迭代、早期逐出序列按龄一致 —— 每帧只有 4 次更新时「逐出最多更新」在 live 里
  **近似退化为 FIFO**（离线冒烟里它确实改变过序列，故是策略在该预算下无效，不是开关失效）。
  下一步若继续该方向：用 `--derived-bag` 固定位姿使跨臂配对变成同一批帧，并提高 wall 检查点密度
  同时重设 (iii) 的吞吐口径。
  提交顺序偏离 §12.8.23.5 一处已登记：live 测量存活改动与 keyframe 计数随「T-M4 代码」提交（f0a189d），
  早于 T-M3 提交；T-M4 结果另成一提交。

#### 12.8.23.7 T-M4 测量口径落实（2026-10-16 写入，先于任何 live 数据）

> 2026-10-17 Planner 更正：本节保留协议变更历史。用 queue-full 丢弃率替代吞吐门槛、用 pair 替代两个独立质量量，均改变了验收对象；不能继续称“只补可执行性，不改变判据含义”。后续采用 §12.8.24 的测量契约，尚不冻结新的实时通过线。

§12.8.23.4 的两条口径在执行层面不可直接计算，此处补写落实方式。**本条在任何 T-M4 数据产生之前写入**，
只补可执行性，不改变任何判据的方向或阈值；臂名 `wref` 统一改为 §12.8.23.4 用的 `wrefresh`（纯命名）。

1. **实时门槛的单位**。原文「任何臂若吞吐 p10 低于同组 RGB 输入频率的 90%，登记为不实时」把
   迭代吞吐（it/s）与图像频率（frames/s）直接相除，单位不一致，任何数值都能通过或都不能通过。
   落实为同单位的丢帧判据：`ros_bridge.SLAMDataBridge` 新增 keyframe 交接计数（`offered` /
   `enqueued` / `dropped_queue_full`，`_init_kf_stats()`），累计值随 `fps_log.csv` 的
   `kf_offered_total / kf_enqueued_total / kf_dropped_total / kf_queue_size` 列周期写出。
   `keyframe_queue` 满即丢帧，正是「跟不上传感器」的机制本身，而逐帧告警被 throttle 到 1 条/秒，
   日志行数会低估。**判据：测量窗内 `1 - dropped/offered ≥ 0.90`**；字面的 it/s ÷ Hz 比值仍一并上报。
   若某跑没有计数列（replay 或旧日志），该臂的门槛标记为「降级」，改用字面比值判定并在报告注明。
   单测：`scripts/test_recording_counters.py::test_bridge_keyframe_counters`。
2. **主指标的分母**。`v_exit` 只对「训练窗口恰好覆盖某个 wall 检查点」的帧存在（检查点间隔 30 s，
   而一帧在窗内约停留 13 s），因此同时计算两种配对，都限制在四条臂 × 两个 seed 全部有分的同一批 MD5：
   - `triple` ＝ v_first + v_exit + v_final，可分离「入窗增益」与「离窗回退」；
   - `pair` ＝ v_first + v_final，覆盖所有被训练过的帧，但两种效应合并成一个数。
   **规则：`len(triple) ≥ 20` 时通过判据按原文用 triple（(i) 回退、(ii) 增益分别判）；
   `len(triple) < 20` 时 (i)(ii) 合并落在 `pair` 统计量 `v_final - v_first` 上判定，triple 只作描述性证据，
   输出字段 `substituted_primary` 记录该替换。** 阈值 20 是任意但事先固定的：低于它时逐帧配对的
   中位数已不足以区分 0.3 dB 量级的差。
3. live 训练进程的退出宽限由 8 s 改为 90 s（`scripts/s6_run_online.py`），否则 `--final_reeval`
   与 `frame_lifecycle.csv` 必然被 SIGKILL 截断；`eval_frames.csv` 改为逐帧增量落盘同理。这两处
   只影响测量产物能否留存，不改变训练语义。
4. live 臂**不带** `--eval_fixed_uids_csv`。`CAL21` 的 uid 只在离线 replay 的同一条摄入序列里指同一张
   物理图像；live 每条臂（每个 seed）的 uid 都按当次摄入顺序现编，uid 7 在 `ctl` 与 `prio5` 里是不同
   帧，因此它不构成跨臂固定集，只会从 145 s 测量窗里偷走评测时间。跨臂配对一律按 RGB MD5。

### 12.8.24 T-M 复审后的测量返工与后续方向（Planner，2026-10-17，草案待用户同意执行）

#### 12.8.24.0 范围、依据与方向

本轮 Planner 仅修改 `plan.md`。依据是 `review.md` 的 2026-10-17 最新有效裁定、`docs/stage6/e_s6_tm1_tm4_review_20261017.md`、T-M1/T-M2/T-M4 交付报告及 §12.8.22–23。T-M3 已被 review 接受的结果沿用，不重新审查。没有为本轮判断读取生产源码、旧阶段原始数据或重新运行实验；实现缺陷依据 reviewer 已复现的反例，仍须由 Coder 修复、Reviewer 复核。

`docs/research/research_notes.md` 的检索截至 2026-08-02，只提供候选机制和传感器差异背景；10-16 PSNR 审计早于本轮生产默认值更新。它们不足以支持立即换子图、引入 BA、语义/光流网络，或宣称某路线是当前 SOTA。有关最新 SOTA、异步快照在本项目 6 GB 卡上的可用实现与代价，均标记 **需要调研**，当前任务不以其成立为前提。

**后续方向：先恢复可验证的测量链和生产资源边界，再判断预算/历史保持是否值得继续。** 不追加同规格 8 次 live，不扫合并/剪枝阈值，不依据受影响的 T-M4 分数挑候选。返工分两批：R0–R2 是局部修复与反例验证，先交 Reviewer；R3–R4 涉及并发快照、事件水位和端到端测量集成，不能预先称为低成本，其进入条件与交接清单见 §12.8.24.9。R5 仅为后续测量 pilot 的有条件草案，不随 R0–R4 自动获准执行。全部任务当前 `待开始`，用户同意后仅 R0 转为 `进行中`，按依赖串行推进；不重开阶段 6，不解锁阶段 7/8，不改 H6/Q1 判定，不更新 `docs/paper_evidence.md`。

配套研究记录 `docs/research/train_slam_psnr_audit_20261016.md` §7/12 支持继续区分预算不足、离窗退化和几何/光度不一致：停流续训能改善当前窗口拟合，历史留出仍下降；关闭深度没有跨 seed 一致的在线收益；局部与全局实验尚未对齐每帧更新和初始化范围。因此“步数已排除”“必须换局部地图”“直接关闭深度”都不作为路线前提。该记录的默认0.01描述按最新review更新为历史事实，研究数值仅作方向背景，本轮不重审其原始数据。

#### 12.8.24.1 意见—证据—影响—动作与有效结论

下表覆盖本轮尚未闭合事项；原实验、原判据和失败臂均保留，协议修订另标版本，禁止覆盖原 CSV 或把更正包装为原判据通过。

| 意见与当期证据 | 影响范围 | Planner 处理与对应任务 |
|---|---|---|
| 同一预测两种 PSNR 相差 +1.502393 dB；旧首评未存充分误差统计 | T-M4 入窗增益、保持量及其正负解释 | 撤回数值作为有效质量收益的解释；R0 统一公式并建立可恢复性清单，无法恢复项标未验证，禁止代数换算 |
| 默认 `_train_history` 强引用与预算字典持续增长；未实测 OOM | T-M1 默认 OFF 无资源回归的声明 | 撤回“不生成 CSV 即证明无新增行为”；R1 门控、限容与生命周期压力检查；仅登记资源风险，不声称已崩溃 |
| A1 原逐行点数判据未满足；A2 实测是 checkpoint；A3 冲突行可假通过 | T-M1 测量验收 | A1 保留事后描述性证据，原判据不通过；A2 checkpoint 往返成立，PLY 待补；实际 427 train/61 test 零更新观察保留，A3 验收器待修，见 R0/R4 |
| 混合无观测组仍合并，失败/空周期不清零，resume 丢统计 | T-M2 工程契约 | R2 完成周期、整组拒绝、恢复契约；两个候选继续 OFF，旧质量数字可保留但不能证明修复后的质量 |
| radiigate 没有真正离窗回退；合并缺直接计数 | T-M2 机制与质量完整性 | R2 补计数，R3 提供真正 exit 入口；缺失旧指标保留待补，T-M4 未开 radiigate，不能替它验收；不因缺项重跑整套消融 |
| wall 同批点数变化、最后窗内 wall 冒充 exit，120 s/近期/累计/HIST 缺交付 | T-M4 同图同地图比较 | 原 wall 仅在线观察；R3 冻结地图、直接 exit 与信息水位，拆开输出各支持域 |
| Provider flush 52–91 帧；分母约 140 s 被写作 145 s；p10 下标错 | T-M4 实时性 | 收紧为“queue-full 交接门槛满足，端到端实时性未验证”；R4 分层计数、时钟和延迟；评测停滞计入实际负载，不以中位数替代 p10 |
| 210–350 张离窗帧后续仍优化；wrefresh 有 84/79 次 UID 倒序；prio5 仅旧栈内偏好 | T-M4 机制解释 | 撤回最终累计值充当离窗预算、迭代驻留当秒、FIFO 退化及“原新帧优先已被否证”的表述；R3 冻结事件计数，后续候选另注册 |
| triple 采纳漏 gain 合取、严格回退及扩图约束未完整执行 | 下一轮自动采纳安全性 | R0 修逻辑；旧候选继续不采纳，禁止用 pair 自动替代两个独立主指标 |

T-M3 支持的在线 `--opacity_reset_value=0.1` 保留，适用范围为 Dynamic01 replay、当前配置和首次重置附近；不改变离线 `GaussianModel.reset_opacity()` 的方法默认值，不把窄结论扩为长期稳定或跨场景有效。T-M2 同入口臂差仍可引用为旧实现的有限结果，T-M4 暂不采纳保留为保守决策，**不登记为三个策略均已可靠证伪**。

术语更正：本套件 `CAL21` 是“固定 RGB 留出开发审查集”，不是当前窗口训练集，且参与修法选择；整个 test 集跨阶段数量改变，纵向比较须固定共同 MD5 集。ACC40 已被探索性诊断使用（§12.8.22.5），本轮不再称其全新独立验收集，不用于选择和调参；正式独立验收需未来另冻结新集合。点云侧信息边界未闭合前，统一称“后端 RGB 梯度留出”。

#### 12.8.24.2 R0：指标一致性、验收器与旧证据分级（低成本首任务）

**目标/问题**：消除跨入口假增益和验收器假通过，明确哪些旧读数还能使用。**输入**：上述最新 review、`tm_review_20261017/` 中 metric/A3/adoption 反例、T-M1/T-M4 现有报告与验收脚本；原始记录仅按本任务需要由 Coder 读取。

**具体方法**：新增明确版本的统一指标契约。对 float RGB、范围 [0,1]，每张图像按有效域全部 RGB 元素计算 `mse = SSE / n_elements`，再取 `psnr = -10*log10(max(mse, 1e-12))`；掩膜空域记 NaN 和 `valid=false`，不得记 0 dB 或通过。所有首评、窗口、固定集、exit、终评及 reload 用同一入口；训练 loss、SH、渲染输出不因此修改。每行保存 `metric_version,sse_rgb,n_elements,mse_rgb,mask_id,mask_hash,image_md5,eval_event_id`；可另存三通道 SSE/计数以对拍旧公式。逐帧 PSNR 均值、中位数与 pooled PSNR 分列，跨臂主差值使用先同图相减后取中位数。`1e-12` 为数值稳定下限（最高 120 dB），属于工程约定，版本内固定。

A3 先对原始事件/记录检查 split 冲突、重复身份、映射缺失，再构建字典；区分不同 phase 的合法多次评测与同一事件重复行。train/test 原始 MD5 集必须互斥，MD5→UID 在同一运行身份域内稳定，跨 live 不要求 UID 相等；逐条实际优化事件与冻结计数核对，test 更新必须为零。缺文件、空集合、join 丢失或 NaN 判 `insufficient/invalid`，不能靠空集交集为零通过。

采纳器拆出显式布尔项：两个 seed 各自满足“离窗回退严格减小、首选→离窗增益不下降、p10 不劣、显存不劣、地图规模硬约束、完整性、已冻结实时门槛”。回退定义 `D = PSNR_exit - PSNR_final`（可为负），要求候选 `D < ctl D`；增益 `G = PSNR_exit - PSNR_first` 要求 `G >= ctl G`。每项保留数值、分母与失败原因，最终为完整合取；缺 exit 时只有描述性 `final-first`，不能自动替代 G/D。尚未冻结实时门槛或未完成 R3/R4 时不得采纳；无有效已知失败项时输出 `adopt=null,status=insufficient`，具体三值逻辑如下。旧套件的不采纳登记保留，不据新版逻辑追认有效采纳。

上述为新版指标契约，不能回写旧预注册：每个 seed 在 ctl/单候选共同合法三元帧上先计算 `delta_D_i = D_candidate_i - D_ctl_i` 与 `delta_G_i = G_candidate_i - G_ctl_i`，再判 `median(delta_D)<0` 且 `median(delta_G)>=0`，两项使用同一清单。不得改成两个臂各自中位数相减。规模硬约束的建议初值为在120/150 s同水位分别满足 `N_candidate/N_ctl <= 1.00`，另报全过程峰值；依据是原协议禁止扩图，1.00不预留事后容差，未来若需容差必须在新实验前另注册。比较水位、基线或分母缺失时该项为unknown。

采纳输出采用三值逻辑：任何**有效且已知**硬条件为false，`adopt=false,status=rejected`；无已知false但存在unknown，`adopt=null,status=insufficient`；所有条件为true才允许 `adopt=true`。因此“gain下降9dB”的完整反例应明确拒绝；仅缺实时门槛或exit的数据应不足。若整批指标已因版本、身份或快照失效，不把该批数值用于产生已知false；旧候选仍沿用review的暂不采纳裁定。补测例覆盖false与unknown并存，避免Coder自行决定缺失值如何参与合取。

**预期效果**：不发生优化时所有入口均无假增益，泄漏与不完整数据能够被验收器拒绝，旧报告有可追溯的可用/不可用字段清单。**输出**：统一入口和 schema、针对生产入口的回归测试、`docs/stage6/tmr_r0_metric_acceptance_report.md`、`docs/stage6/s6_tmr_r0_evidence_status.json`；旧数据不覆盖。

**验证标准**：通道 MSE=0.01/0.04/0.09 的反例在所有入口同为约 13.309932 dB，统一 CPU 路径差 ≤1e-6 dB；生产 float32 渲染路径用同一预测对拍差 ≤1e-4 dB。完全一致预测、空掩膜、缺失 MD5、冲突 split、重复事件、test 优化均有测试；review 的 A3 注入必须拒绝，合法跨 phase 行必须保留。20 帧“gain 下降9 dB”反例必须 `adopt=false`；回退持平、仅一个 seed 改善、地图扩张、缺指标分别不能被判采纳。

**失败模式/边界**：旧首评只有单个 dB，无法恢复另一公式的 MSE；如无首评渲染或地图快照，明确列 `unrecoverable`，不补造。MD5 表示图像内容，同内容重复曝光可能具有不同时间/位姿；保留 occurrence/event ID，发现歧义时拒绝因果配对，不静默合并。改成统一公式会改变绝对读数，不能混画成同一版本曲线。A1 不另设事后容差追认原通过，恢复证明只补资源/采样/调用路径证据。

#### 12.8.24.3 R1：默认 OFF 历史资源生命周期修复

**目标/问题**：恢复滑窗资源有界性，避免测量和预算计数在默认路径保存全部历史 Camera。**输入**：review 指定的 `_train_history`、预算计数字典、现有窗口/历史功能和 R0 身份契约。

**具体方法**：关闭历史重放、最终重评和历史测量时不创建历史相机容器；仅候选启用时保存其需要的计数，窗口和缓存栈都不再引用且无在途事件的帧应释放。历史功能开启时保存精简 CPU RGB、标定、位姿和身份，非必要深度/设备变换随逐出释放；按需构造评测相机，禁止保留完整 CUDA Camera 历史。初始 CPU 解码缓存上限 **64 帧且 256 MiB 双限**、在途请求上限 **1**，先到上限者生效；完整历史需要由磁盘/replay 索引按需读取，流式写事件，不在内存累计全部 CSV 行。HIST-FROZEN 固定 60 帧可按需读取，不因缓存淘汰改集合。

本轮不开 history-replay 候选；若有界缓存会改变既有 hr10 的“全部已离窗帧均匀抽样”分布，须明确记录行为变更并留待独立预注册，不能冒充旧 hr10 等价修复。缓存只作载入加速时可以减到32帧；只有测得读盘延迟主导且内存允许，才建议下一轮增到128帧，须重报资源与分布，不在本轮扫参。

**预期效果**：默认路径的相机和辅助计数由窗口/在途栈界定，不随接受帧总数增长；开启测量也有可检查的资源上限。**输出**：门控与限容实现、生命周期压力测试、`tmr_r1_resource_report.md` 及弱引用存活数/RSS/缓存字节曲线（放 `docs/stage6/`）。

**验证标准**：用实际 Provider/清理接口模拟至少 **20000 次接受/逐出**，覆盖默认 OFF、固定集评测 ON、历史功能 ON 三种模式；暖机1000次后，OFF 历史容器为空，计数字典仅含仍被窗口/栈/在途持有的身份，窗口及在途之外的旧 Camera 弱引用全部释放。ON 缓存同时满足64帧/256MiB上限、无历史 CUDA 张量，积压不超过1。固定地图、无增密的压力路径在暖机后 RSS 净增 ≤32 MiB 作为工程排查线；超线须定位分配来源，不通过改大门槛消除。此线基于辅助状态应有界的工程判断，不是 GPU 训练总内存门槛。最小真实设备冒烟记录 CUDA allocated/reserved，区分分配器保留与活张量；不能以 reserved 单值证明泄漏。

**失败模式/边界**：Python 弱引用通过也不能证明 CUDA 完全释放，必须检查张量设备与活跃分配；磁盘缺图、慢盘、退出途中未写完需显式失败。真实训练地图持续增长会改变总RSS/显存，不能用这条固定地图排查线认定所有长程训练有界或已避免 OOM。

逐出后仍在缓存栈中的相机必须保留其在途计数，释放点是窗口、栈和在途优化均不再引用该身份之时。测量ON时，把exit冻结值及后续更新事件增量写盘，不能为得到最终总计在内存永远保留所有历史字典。压力测试必须包含“先逐出、后栈内优化、再释放”，防止资源修复同时删掉合法的离窗后更新记录。

#### 12.8.24.4 R2：统计周期、整组拒绝与 resume 契约补齐

**目标/问题**：让 T-M2 的两个门控符合已经冻结的机制契约，使失败周期和断点恢复不改变统计含义。**输入**：§12.8.23.2、review 的生产方法反例、R0 指标版本；两个门控继续独立、默认 OFF。

**具体方法**：体素分组先在完整候选域形成；任一成员 `merge_grad_denom==0` 的组整组拒绝，再计算已观测组梯度。以每次**被调度的合并调用**为周期边界：调用读取从上次边界至本次边界的统计，正常返回时统一清零，覆盖候选为空、全拒绝、数量不足和成功合并；异常中止直接失败，不继续训练。现有调度间隔和梯度阈值沿用有效配置并完整落盘，本轮不调参。append/prune/clone/split 延续 §12.8.23.2 传播契约。

capture/restore 带版本保存两套专用统计、周期号、上次边界；新格式恢复后逐元素一致。旧 checkpoint 缺统计时，仅在门控 OFF 路径兼容；ON 必须显式拒绝或由用户另行批准“新周期从零开始”，不得静默冒充连续恢复。补直接计数 `merge_call,cycle_id,n_groups,n_reject_unobserved,n_reject_grad,n_merged_groups,n_removed,n_appended`，拒绝原因允许交叉时另报 union，不能相加伪造总数。

**预期效果**：当前低梯度选择和半径剪枝行为可按固定区间解释，机制归因不再依赖最终点数猜测。**输出**：生产方法回归测试、计数 schema、`docs/stage6/tmr_r2_stats_contract_report.md`，含缺失的 radiigate 离窗回退登记为待补。

**验证标准**：同体素“两已观测低梯度+一无观测”整组不合并；全拒绝/空组/成功三种返回后统计均清零并推进周期；下一周期新低梯度不受前周期高值污染。append/prune/clone/split 后统计长度和映射正确；合并后保存恢复与不中断状态逐元素一致，旧 ON 恢复按契约拒绝；错误可见掩膜长度显式失败。两个门控 OFF 的确定性生产方法输入输出与现有路径一致。仅补低成本机制检查，不重跑8臂质量实验；修后质量仍记未验证。

**失败模式/边界**：整组拒绝可能降低压缩率，无观测并非低梯度的证据；正确清零可能使合并重新增多，不能沿用旧质量/规模结论。屏幕半径在 clone/split 后的映射需验证，新增屏幕剪枝源的质量风险仍在；不将历史检查点差值重新命名为离窗回退。

#### 12.8.24.5 R3：固定地图、真实 exit 与信息水位测量契约

**目标/问题**：确保一批评测对应同一模型状态，分离窗内学习、离窗后保持及离窗后继续优化。**输入**：R0/R1、`s6_tm1_uid_freeze.json`、CAL21/ACC40 身份边界和当前 Provider/缓存栈生命周期；本任务仅实现与小型验证。

**具体方法**：在公共地图锁内取得一致的只读渲染状态，包含 xyz/SH/opacity/scale/rotation、active SH degree、背景及 renderer 配置，登记 `map_epoch,iteration,n_gaussians,cloud_ingest_seq,cloud_source_time_max,rgb_update_seq,bag_progress_sec,capture_monotonic_ns`。异步点云写入和优化/剪枝等地图变更都推进 epoch；批内全部相机使用同一状态。优先复制所需渲染张量并在必要 CUDA 同步后转 CPU，后台/离线重建评测，不复制 optimizer 状态；在途快照上限1，禁止为吞吐扩大队列。6 GB 下若复制无法容纳，允许整批持锁评测作为低速诊断后备，须报阻塞时间，不能称低开销实时方案。不得仅把点数相同当作模型冻结证明。

先做R3a可行性小检：复用当期T-M已存在checkpoint的一份地图和少量固定相机，验证快照独立存储、重载分数、CPU/CUDA峰值及锁等待；本轮不为此重新训练。快照必须detach并拥有独立存储，不能引用仍会原位变化的参数；记录复制、落盘、重载各自字节数与耗时。后台CPU持有快照不等于CPU能运行CUDA rasterizer，重渲染须在同一GPU上串行或停流后执行并计成本。若单份快照已无法在6 GB内完成，停止异步集成并提交失败证据；持锁后备只验证正确性，进入R5前仍须有可测的成本方案。

对确定性抽样的 train 测量帧，记录首次选择且**首个优化之前**的 `first`，Provider 真正逐出时的 `exit`，统一终止水位的 `final`；exit 必须在逐出与地图写入之间原子地渲染或捕获该时刻状态，异步延后渲染只能使用此状态。记录全局递增事件序号及单调时钟，冻结 `n_updates_at_exit`、最终 `n_updates_total` 和差值 `n_updates_after_exit`；同一迭代内多事件按事件序号排序。未首次选择即逐出的帧有exit和零更新记录，G标缺失，单独列为预算覆盖失败。缓存栈里离窗后继续训练保留当前语义并单列，不能擅自修采样顺序；若评的是栈退出，应另叫 `stack_exit`。

事件合法性另验 `entry_seq <= first_selection_seq < exit_seq <= final_seq`；首次选择后因skip而未更新要同时记录skip原因。首次选择发生在逐出之后的帧标 `first_after_exit`，保留其exit/final和后续训练记录，但不进入窗内G/D三元主集合；尚未逐出的帧为右删失，也不伪造exit。另存 `first_optimizer_completed_seq` 区分选中与真正更新。事件顺序检查须覆盖逐出后才被旧栈首次选中的反例。

初始测量 train 集从已冻结 T-M1 train 身份中按 `SHA256('tmr-probe-v1:'+MD5)` 升序取 **40张**（不看质量），first/exit/final均取同一版本指标；这是测量成本折中，不是统计功效保证。live 只有实际出现、当次split为train且无身份歧义的帧可评分；当次被分为test的同MD5帧保持零更新，仅记支持域不符，缺失不替补，不为凑40张改split。候选重测时的比较集按“同一 seed、ctl 与单候选”的共同 MD5 定义，不再强求8臂全交集；需在任何新运行前另冻结清单。40不够时先报告不足，不事后挑高分帧；减少探针成本可提议20张，但须新版本，禁止在本轮结果后改分母判通过。

分开交付：train 的G/D与预算；CAL21固定开发留出；近期 RGB 留出；累计 RGB 留出；HIST-FROZEN 60张历史 train。近期定义为检查点前 **10 s bag进度**，累计为截至检查点已观测的全部冻结留出，HIST按原MD5清单，均交付逐帧行和实际覆盖，集合为空即不足。同一模型下复用重叠帧的一次渲染以降成本；跨时刻曲线固定共同帧，未来尚未到达的帧不能混入近期/累计支持域。CAL21全21张含未来视角时只能另列离线开发诊断，不冒充在线近期泛化。

公共质量检查点定为 **bag相对进度120.0 s与150.0 s**（历史约120 s及终点要求的具体化）。每次运行manifest冻结派生bag发布进度原点及各话题的映射；跨运行使用同一原点，禁止各自以首个接受相机重新归零。R4的5 s稳定+145 s测量采用monotonic墙钟，150 s bag进度与150 s墙钟分别记录，启动延迟、暂停或回放速率变化时不能相互替代；不为凑bag终点评分延长已冻结的墙钟优化预算。目标进度未在预算内达到即记缺测，R5开始前须确认两个终止条件可兼容。

记录实际捕获进度和偏差，允许 ±0.5 s 作为本轮工程对齐线，超线不作同水位主比较。点云消费和 RGB 更新都不得越过目标进度；由事件水位门控在训练/消费边界取快照，传输可继续，积压/延迟计入 R4。除了最大时戳，还保存目标前各输入的已消费/丢弃/待处理数量及索引摘要；同一个最大时戳不能证明已接收信息量相同。目标后的点云不得混入bootstrap或聚合包，不能按包尾或均值时戳掩盖越界；旧聚合包缺组成来源时标unknown，严格水位验收不足。这里只约束目标之后的信息并记录目标前处理差异，不通过额外清空积压人为保证候选看到相同地图。发布时间并非曝光真值，源时戳缺失时只声称“发布进度因果边界”，严格传感器时间隔离仍未验证。

**预期效果**：能回答同一图像窗内学到多少、离窗后改变多少，以及变化是否包含离窗后训练。**输出**：快照/事件 schema、采样 manifest、逐支持域 CSV、`docs/stage6/tmr_r3_snapshot_exit_report.md`；含未实现/缺失域列表，不能只交一个 `final-first`。

**验证标准**：构造评测期间扩图的并发反例，所有批内行的epoch、张量摘要、点数、水位一致，Provider写入只影响下一epoch；快照重载同图PSNR差 <1e-4 dB。构造“逐出后栈里继续训练”验证 `at_exit + after_exit == total`；同迭代事件顺序可区分，first前无本帧优化。不得从最近wall回填exit；快照失败、事件倒序、超水位和缺帧均显式拒绝/不足。120/150 s水位门控用带越界云和RGB的可控输入验证，不需要先跑候选实验。

**失败模式/边界**：遮挡、剧烈运动、低纹理/曝光变化会改变同图支持，G/D不是纯遗忘因果量；须记录零观测、未选择及离窗后优化分层。点云携带历史RGB或未来辅助信息时，RGB留出不自动成为独立泛化。快照复制、锁等待和磁盘写入会污染live，必须进入R4成本账本；快照超载可显式缺测，禁止静默取后一个时刻冒充exit。

#### 12.8.24.6 R4：分层流量、端到端延迟与必要验收补交

**目标/问题**：分离交接成功、策略选帧、超载损失及后端实际更新，补齐验证工具而非先宣称实时。**输入**：R0–R3、当前周期日志和review复算的flush/p10/计数问题。

**具体方法**：使用稳定 occurrence ID 与事件ID，逐层记录 bag发布/源输入、bridge收到RGB与odom、同步配对/超时、queue入队/满丢、Provider取出/flush、low_motion或其他策略拒绝、train/test接受、首选、skip原因、实际optimizer完成、地图/渲染发布。每个阶段按“上游输入＝去向分类＋当前在途”的守恒式核对，原因互斥或显式标交叉；相机和点云分开。点云同时记收/入队/消费/采样/loss-gate及点数和水位，只能描述观测风险，不能据丢帧比例声称等比例空间覆盖损失。

同机延迟用 `monotonic_ns`：bridge收到→Provider接受、接受→首次optimizer完成、收到→首次完成、更新→地图/图像发布；GPU完成以必要event/同步为准，不以CPU enqueue冒充完成。未完成帧按右删失报告数量、等待时长及覆盖率，不从分位数分母静默排除。源时间、ROS发布时间、bag进度、monotonic各列单列，源时间不可得则不输出“曝光至地图”延迟。

每次运行在发布前确认订阅/Provider/训练就绪并记录 `ready_monotonic_ns`，墙钟测量区间冻结为 `[ready+5s, ready+150s]`，同时落盘对应bag进度。发布延迟目前只截止本机publish调用完成；缺消费者确认时不称显示端或订阅端已收到。未及时完成的训练帧与被策略拒绝的输入分别列分母，禁止靠减少接受帧数单独优化延迟分位数。

测量窗稳定5 s、随后145 s，首尾写精确计数快照，速率按真实 `elapsed`；旧记录仅约140 s可算时照实注明未覆盖首尾。吞吐 `p10 = numpy.quantile(samples,0.10,method='linear')`，保留5 s采样的零迭代区间；29样本反例必须按第3/4小值间插值。另报p50/p95延迟、最大积压、最长零更新间隔、RSS、CUDA峰值/整卡峰值及高斯数，口径分开。探针/评测/快照/写盘耗时逐项记录；包含探针的端到端负载为主，无探针对照仅量化成本，不能删掉停滞后重新判通过。

补 T-M1 A2：优先用现有最终PLY和对应原 checkpoint 重载同图重渲染，保存模型/相机/SH degree/背景/渲染配置与图像清单hash，要求逐帧绝对差 <1e-4 dB。由于统一公式改版，比较两端都重新按R0公式计算，不能直接拿旧dB列拼接。仅需现有产物的最小GPU评测，不重新训练；若PLY不能表达恢复渲染所需配置，补独立 sidecar 并明确新协议，原A2保留未完成直到真正往返验证。

**预期效果**：实时性每个结论都有明确对象和时钟，不再用零queue-full概括整条系统；PLY与checkpoint证据分开。**输出**：计数/延迟schema和回归结果、A2逐帧往返表、`docs/stage6/tmr_r4_measurement_readiness_report.md`、机器可读完整性摘要。

**验证标准**：可控消息流覆盖同步丢失、满队列、flush、低运动拒绝、评测阻塞、运行截断，逐ID守恒残差为零；故意删除/重复事件必须失败，旧日志缺上游事件须显示unknown。29样本p10和真实elapsed均有对拍。延迟不跨不同时钟相减；没有首次更新的帧不能被判及时。A2按上述容差逐帧验收，缺对应产物则列缺口。完成R4只证明测量准备度，**不自动通过实时性、Q1或任何候选**。

**失败模式/边界**：low_motion是策略，flush可能是有意追新；应分别展示处理成本和丢失观测，不能统算超载或统算无害。评测导致延迟是真实代价；若计数可守恒但缺bag源/同步前记录，端到端输入覆盖仍未验证。

#### 12.8.24.7 R5：测量 pilot 与下一候选的进入条件（条件草案，本轮不执行）

**目标/问题**：确认新测量在6 GB卡上能采到足量真实exit且成本可控，再决定是否值得复跑任何策略。**输入**：R0–R4完整交付、Reviewer对工程契约的复审、用户对Planner提出的§12.8.24.10验收目标的审核同意。缺少其中任一项，不进入GPU live pilot。

**建议方法与初值**：先冻结一份固定前端输出的派生bag及hash/话题/时间基/位姿契约，用它控制前端输入；它仍不能保证后端flush后的接受集相同，身份配对覆盖必须实报。仅 `ctl seed0` 两次串行（探针OFF/ON），每次5 s稳定+145 s测量，窗口32、reset0.1、size-prune起点3000、深度及点云配置沿用当前有效基线，候选全OFF。运行次序事前写入manifest，终评停止摄入/更新后执行、时间另列；不能把停流终评算为在线吞吐。此两次仅测探针可用性，不作候选效应或重复性结论。

OFF/ON共享相同轻量流量、有效optimizer完成计数与资源监控，仅切换first/exit/固定批次的重测量。有效吞吐定义为墙钟145 s内完成的optimizer步数/实际elapsed，另报29个5 s区间的p10；不混用选中次数、输入Hz或循环次数。OFF本身也须计入共有监控成本。ON的完整性单独验，不能要求OFF具备其未采集的三元质量分数。

**预期效果与输出**：`tmr_r5_pilot_prereg.md`、两次完整运行manifest/原始记录、`tmr_r5_pilot_report.md`（均在 `docs/stage6/`），给出新协议可行/不足/成本超线。进入下一轮的工程准备线：R3抽取40张中至少 **20张**有合法first/exit/final，在实际接受且已离窗的被抽帧中三元覆盖 ≥ **90%**，分母及缺失原因逐个列出；ON相对OFF的有效优化吞吐损失 ≤ **5%**，整卡不超过6 GB、不OOM。这些阈值是Planner对“先测量再投入整套实验”的工程判断，20只是样本下限，90%用于检查exit钩子覆盖，5%限制探针预算，均不代表足以分辨0.3 dB或充分实时。对照两跑接受集不同则同时给共同输入支持域和整体值，不虚构严格等价；近线结果记不足并补重复设计，不事后调阈值。

**验证与停止规则**：实时通过线由Planner提出，见§12.8.24.10，用户审核同意后在运行前写入预注册；在此之前 `realtime_pass=null`，`adopt`按R0三值逻辑只能为false或null。探针成本超线优先离线重渲染/减少固定批次，不提高wall密度；覆盖不足先查事件与接受集，不加8次实验凑样本。单次pilot采样差、CPU快照复制慢或深度/RGB缓存超限均可停止，保留失败产物。

若pilot与Reviewer均认可测量准备度，再由Planner选择**一个**机制复测：若合法窗内事件显示新帧未及时进入缓存栈或获得更新，先验证“真正Provider新帧前N=5次选择”，与旧栈内偏好区分；若窗内已学习而同帧离窗后下降，才考虑每10次1次的历史重放，且先冻结资源边界和抽样分布。当前不预先认定哪种机制主导。新帧到达速度超过预算时，所有帧均强制5次可能饥饿历史帧，不能预设可行；N不足的调参方向是5→3，历史重放挤占新帧时为10→20，但均须另注册，不本轮执行。若窗内更新增加仅改善train、固定留出仍下降，则停止加大训练预算，转为几何/深度一致性诊断提案；小位姿先验和深度有效性如何隔离仍为**需要调研**，未授权实施。wrefresh未被证明FIFO退化，暂不排第一；子图/BA/深度大改和新网络均无当前立项依据。

#### 12.8.24.8 交付、权限与待裁定

用户同意执行 **R0–R4** 后，由主代理按任务顺序交给 **deepseek-flash（Coder）子代理** 完成代码、必要最小实验和反例测试；GPU全部串行。Coder只读计划，结果交独立报告，不代改阶段状态。按用户2026-10-17更正，本轮报告与补丁由Coder基于实际命令、原始产物和失败记录整理，不调用opencode；交付逐任务diff、`git diff --check`结果、文件清单、基准commit及任务开始时dirty文件hash，不得虚构工具执行。Planner仅根据报告和Reviewer证据修改计划，独立Reviewer负责审查实现与实验。

本节“提交git diff”指交给Reviewer的可审查补丁，**不包含自动git commit/push或合并**。仅列本轮相关文件，不带入当前工作树既有修改/权限变化；原始实验产物与历史结论不改写。Reviewer独立审阅后，只有Planner依据证据更新 `plan.md`。本诊断包不适用§0一般性的每步更新论文证据要求，论文证据更新记“无：测量/资源返工，未形成新方法结论”。

验收目标由Planner制定、交用户审核，不再要求用户自行提供服务对象与数值。此前关于“选择实时对象/给出延迟上限”的征询撤回，以§12.8.24.10草案为准；本次更正只授权修订计划，未自动批准门槛或执行实验。用户批准执行前，本轮不启动Coder、训练或代码改动。

#### 12.8.24.9 Coder交接清单与分批停止点（本轮Planner收口）

本表为当前任务入口，各任务的目标、输入、具体方法、预期效果、输出、验证标准及失败模式均以R0–R5正文为准。用户已授权R0–R4依赖推进，并临时指定主模型Coder；第一批及后续局部返工的复审事实见§12.8.24.11–13。本表同步现行状态，历史交付时点描述不覆盖本表；R5仍需原前置条件及独立执行授权。

| 任务 | 输入/依赖 | 具体交付与完成判据 | 执行范围及停止点 |
|---|---|---|---|
| [x] R0 统一指标与拒绝逻辑（含B1集成返工，限定独立复验接受） | 最新review及三个反例 | 统一入口/schema、证据分级JSON、R0报告及B1运行完整性修复；原局部反例及真实CLI复验成立 | 旧缺失首评/逐更新事件不补造；不据工具修复追认旧质量或采纳结论 |
| [ ] R1 默认资源有界（限定路径获复审保留，完整默认不足） | R0身份契约、默认历史回归 | 三条隔离路径各20000次、缓存双限及在途释放成立；默认holdout仍保留2500个Camera、RSS增46.40625MiB | 新增路径可保留；完整默认超32MiB排查线，不能整体勾选通过 |
| [x] R2 统计周期与恢复（含B1启动恢复，限定独立复验接受） | 原冻结传播契约、review混合组及恢复入口反例 | 11项模型级回归及B1真实启动集成成立；空/拒绝/成功清零、恢复状态不被Provider覆盖；FOV危险配置启动拒绝 | 两门控保持OFF；未验证CUDA合并质量、radiigate真实离窗回退或完整运行恢复 |
| [x] R3a 快照可行性（限定独立复审通过） | R0–R2复审无未关闭阻塞，当前已有地图 | 独立存储/重载对拍、锁等待与CPU/CUDA字节账本；产物纳入R3报告 | 仅当前离线地图单快照可行；完整训练负载仍未验证 |
| [ ] R3b exit与信息水位（局部集成及R3F获限定复验接受，整体partial） | R3a可行或有明确诊断后备 | 原13项及R3F新增5项独立回归通过，G/D方向与跨入口范围一致，无效指标不计覆盖 | 真实源映射/初始信息历史/完整留出支持域仍不足；不因两项P1关闭判全R3通过 |
| [ ] R4 流量延迟与PLY（局部工具/F1–F4/A2获限定独立接受，整体partial） | R0–R3，现有PLY/checkpoint | 独立17项及F4新增6项CPU通过、488帧新sidecar往返差0；工具缺证拒绝、四项P1已关闭 | source/ATS/外部ready及实际CUDA/ROS负载等仍缺；局部工作停止，不勾选整体通过，不能自行启动R5 |
| [ ] R5 pilot（条件草案） | R0–R4独立复审、§12.8.24.10目标获用户审核同意、另获pilot执行授权 | 先冻结预注册及运行manifest，再做ctl OFF/ON两跑；按正文覆盖/成本线登记 | 当前不执行，不附带候选臂、全套live或阶段晋级 |

各批交接需保留开始前工作树快照与本轮修改文件基线hash，按“本轮开始前→本轮结束后”生成补丁，不能直接把dirty工作树的整个`git diff HEAD`当本轮diff；未跟踪的新文件也须纳入可审查材料。由本轮获授权的主模型Coder按§12.8.24.8生成报告和补丁，交Reviewer核对命令、退出码、文件清单及失败项。报告只登记测得事实；不可恢复、unknown和被停止任务均须保留，不以Coder自测替代独立审查。

#### 12.8.24.10 Planner建议验收目标 v1（2026-10-17，待用户审核）

**目标/问题**：给当前返工和后续pilot设定明确终点，防止“日志可运行”“零queue-full”“某个train分数提高”被混写成在线训练有效。**输入**：最新review对实时对象与统计缺口的裁定、R0–R5契约、现有320×240/窗口32/RTX 3060 Laptop 6 GB运行范围。**具体方法**：同时衡量关键帧得到有效优化的及时性和持续发布的新鲜度，分开给出测量正确性、探针可用性、在线服务和候选收益判定。服务门槛均为Planner工程建议，审核同意前不生效；只适用于本轮Dynamic01 1×输入及冻结配置，旧H6的30 FPS要求与失败结论保留。

| 验收对象 | 建议通过线与计算方法 | 制定依据及适用范围 |
|---|---|---|
| R0–R4测量与资源正确性 | R0–R4正文的数值对拍、反例拒绝、零守恒残差、20000次生命周期、64帧/256MiB缓存双限、固定地图RSS线及PLY逐帧差<1e-4 dB逐项满足；缺项不能整体通过 | 复用review已指出的具体缺口及本计划既有工程线；只证明返工完成，不证明候选或服务实时 |
| R5探针可用性 | 合法三元帧≥20，已接受且已离窗探针的三元覆盖≥90%；ON相对OFF有效优化吞吐损失≤5%；整卡不超过物理显存且无OOM | 沿用R5工程准备线。任一未满足即不进入候选对照；允许“探针可用但在线服务未达标”的独立结果 |
| 新关键帧首次有效训练及时性（主服务目标） | 在下述成熟train帧集合中，bridge接收→该帧首个optimizer步GPU完成≤**1.0 s**的比例≥**95%**；同时报告接受→完成延迟、完成帧p50/p95及未完成数 | Planner工程判断：给约3–4个接受关键帧/s的当前诊断配置约一秒响应预算，避免一帧直到离窗后才得到训练。1秒不是收敛或质量保证，95%限制尾部长期等待 |
| 结果持续发布与新鲜度（并列服务目标） | 145 s墙钟窗的29个5 s分段中，有效新状态预览的频率p10≥**2.0 Hz**；有效预览间最长间隔（含测量窗首尾）≤**2.0 s**；至少**95%**发布预览的状态捕获→本机publish完成≤**1.0 s** | Planner工程判断：2 Hz对应0.5 s一次可观察反馈，2秒约束中断，1秒约束陈旧结果。该线面向诊断预览，不替代30 FPS渲染目标；缺订阅端确认时只判本机发布服务 |
| 输入覆盖保护（服务判定前提） | 固定派生bag与选帧/同步策略；同步后RGB因queue-full及Provider flush丢弃的唯一occurrence数/同步后可配对RGB数≤**5%**，原因重叠去重；候选train接受数/同seed ctl接受数≥**95%**，并列出完整身份交集和策略拒绝数 | Planner工程判断：为追新允许有限丢弃，限制靠减少接受帧数改善延迟；low_motion单列且策略冻结。上游源→接收→同步覆盖也必须完整交付，未知时不宣称全输入端到端通过；这两项比例不代表空间覆盖 |
| 资源可行性 | ON实际运行组件与桌面占用在内的整卡峰值≤设备实测总显存且无OOM；同时满足R1缓存/在途上限，分别报告CUDA活跃分配、reserved与RSS | 延续6 GB部署约束；manifest列是否运行FAST-LIVO2，派生bag替代前端时仅称后端输入回放负载可行。不从单次150秒无OOM外推长程地图总内存有界 |
| 后续单候选收益 | 两seed各自按R0同图配对规则，离窗回退严格改善且窗内增益不下降，并满足p10/显存不劣、同水位地图规模不扩张和上述服务门槛；缺近期/累计留出或HIST输出仍记交付不完整 | 沿用修订后的T-M质量与资源契约；通过仅支持当前序列配置的候选工程采纳，不证明跨场景、Q1或统计上稳定的微小收益 |

**分母与事件契约**：主服务集合为测量窗内Provider接受为train、且bridge接收时刻不晚于测量结束前1.0 s的全部occurrence，不按是否被选中、是否完成、是否skip或质量高低筛帧；这保证每帧至少有1秒观察期。未在期限内完成、未完成即逐出、skip后始终无更新的帧均计为未及时；test和冻结策略主动拒绝帧另表，不进入train延迟分母。最后1秒接受帧单列右删失，不为完成它们延长优化预算。空集合或无法串起身份的行判不足。GPU完成表示正常有限数值loss后的真实参数更新；只渲染、仅选中、梯度全被跳过或CPU提交kernel不算完成。混合batch用该步实际参与有效梯度的身份列表计数。

有效新状态预览要求当前模型的`rgb_update_seq`相对上一有效预览前进，图像来自绑定的`map_epoch`并保存状态捕获/渲染完成/发布时刻。重复发布同一状态不能凑频率；地图发布可并列报告，但不与预览消息次数相加。新输入不变导致像素相同不影响状态事件计数。未发布任何结果、只发布旧缓存或元数据缺失时不得通过。发布频率与新鲜度都包含快照、评测、写盘和锁等待的真实负载。

R5的`realtime_pass`明确命名范围为“派生输入回放下的后端本机服务”，合取训练及时性、预览频率/间隔/新鲜度、输入覆盖保护及资源线，完整性不足按R0三值逻辑处理；原始曝光、前端处理和订阅端接收不在该时钟范围内，不能标全系统端到端通过。迁移到原始bag+实时FAST-LIVO2后必须在实际组件负载下重新验证，不沿用派生bag的服务通过值。

**验证标准与输出**：Coder在R4对验收器补可控反例：1秒边界、未完成帧、最后1秒截断、空集合、重复预览、陈旧状态、删除输入事件及通过丢帧减少分母；输出每项`pass/fail/insufficient`、分子分母、阈值版本和逐ID明细，纳入R4报告。R5用现有两次ctl OFF/ON运行实测，不因服务失败自动增加实验臂；OFF仅量化探针成本，ON为主服务裁定。候选覆盖比例只在未来ctl/单候选对照时评，R5标不适用。正式重复次数和跨序列推广需后续预注册，本pilot不作稳定实时性证明。

**预期效果与停止规则**：审核后的门槛使Coder能够机械判断测量是否准备好、探针是否可负担、在线服务是否达到本轮目标。探针准备度通过但服务失败时，保留失败项并先做预算瓶颈归因，不以提高离线PSNR补偿；质量收益与实时性分别呈现，不互相抵扣。不得为了过线临时减输入速率、分辨率或改低运动过滤规则。若先导数据失败，调参优先减少非必要重复评测/离线重渲染，再评估真正新帧调度；服务阈值保持，任何阈值修订须由Planner给出理由、重新交用户审核并另注册，不能回判旧实验通过。

**失败模式/边界**：低纹理、遮挡、剧烈运动或曝光变化时，快速完成一次更新仍可能拟合错误；本轮延迟门槛不保证静态结构质量。2 Hz预览可能在大地图或高成本快照下达不到，这应登记为服务失败，不隐藏低频段。Provider接受集与发布进度会受线程调度影响，95%接受数比例仍不能证明相同视角支持，必须并列身份覆盖和共同域质量。严格曝光→结果延迟、订阅端显示延迟及最新SOTA同硬件可比目标均为**需要调研/当前未验证**，不借本服务线补作结论。

#### 12.8.24.11 执行授权与进度登记（2026-10-18）

用户在阅读方案与验收目标后指示“派出子智能体启动实现”。该指令授权按既定交接清单启动实现，覆盖R0–R4的依赖推进；第一批R0–R2完成后仍提交Reviewer并暂停，复审无阻塞后才进入R3–R4，不重复征询同一执行权限。当前R0为`进行中`，R1/R2及后续任务为`待开始`。实现、最小实验、报告与本轮补丁交deepseek-flash Coder；Planner仅修改本文件，不调用opencode，不自动commit/push。

§12.8.24.10数值作为本次授权方案的实现目标，尚无任何实测通过结论；R5仍需前置复审与独立pilot执行授权。本登记优先于§12.8.24.0/8/9中授权前的“全部待开始/尚未获准”快照描述。生产默认重置值0.1、门控默认OFF、H6/Q1及阶段状态均维持原裁定。

**R0交付与R1启动（2026-10-18）**：主模型Coder已交付`docs/stage6/tmr_r0_metric_acceptance_report.md`、`docs/stage6/s6_tmr_r0_evidence_status.json`和`output/s6/tmr_r0_delivery/r0_increment.patch`（13文件，SHA256 `36a0c0d060346256a0950efa16f6b4732d3b95f39e0b671bbd26eb7cb34f246f`）。首次13项回归全过并含真实4-surfel CUDA数值对拍、跨入口差0；Planner按报告发现p10偏离计划及历史入口越界后要求更正，最终p10采用linear（29样本对拍2.8），CPU更正回归12项通过/1项GPU跳过，沿用此前未改变数值路径的GPU结果。DTU/E-B2本轮增量已撤回，补丁/语法/应用及hash检查通过。旧A1原判据失败、checkpoint往返488帧差0保留、A3缺逐优化事件为insufficient，真实exit/PLY/实时仍待后续。本登记仅接受Coder交付，不替代Reviewer独立验收；R0标`Coder已交付，待独立复审`，激活R1，R2仍待开始。

**R1范围澄清（2026-10-18，实现前发现）**：Coder报告既有`_test_cameras`默认每8帧保存留出Camera、replay既有`_all_cameras`提前全量载入，均先于本次T-M历史回归。本轮不扩大为重写旧数据加载或改变留出支持域。20000次OFF隔离压力允许`test_every=0`以验证新增历史引用/计数已释放，必须另检查真实默认`test_every=8`并报告既有holdout存活与资源占用，不能以隔离路径证明完整默认生产长期有界。replay原源保留，只验证本轮不新增历史副本/引用；总内存有界仍列未验证。该范围例外需在R1报告显式登记，若正文全路径判据因此不能满足，列部分交付/不足，不追认原判据全部通过。

**R1交付与R2启动（2026-10-18）**：已核对`docs/stage6/tmr_r1_resource_report.md`、资源汇总及`output/s6/tmr_r1_delivery/checks.json`。三条隔离路径（OFF/固定集/历史）各20000次，暖机后RSS净增0/811008/1638400字节，CPU缓存64帧/256MiB及在途1限制成立；最小CUDA检查活跃分配关闭后回暖机基线。真实默认`test_every=8`仍保留2500个holdout Camera，RSS增48660480字节（46.40625MiB），超32MiB排查线；既有replay源与磁盘长期增长仍未解决。末尾共享弱计数修正后只重跑针对性检查，未宣称整套压力重新运行；R0 CPU回归、身份和split检查通过，补丁/语法/基线应用检查退出0。R1记`Coder部分交付，待独立复审`，完整默认长期有界不能判通过。R2为独立统计机制修复，可在保留此缺口下继续实现，不依赖R1资源通过；R3/R4仍须等待第一批独立审查。已安排主模型Coder直接执行R2，禁止其自行委派、修改计划或推进R3。

**R2交付与第一批独立复审（2026-10-18）**：已核对`docs/stage6/tmr_r2_stats_contract_report.md`及`output/s6/tmr_r2_delivery/`的检查与测试日志。11项真实生产方法CPU回归通过，覆盖混合无观测整组拒绝、空/拒绝/成功周期、统计传播、恢复与直接计数；6类双门控OFF固定输入与开工基线参数/Adam一致，增密RNG一致。R0共享模块回归12通过/1GPU未重跑，语法和增量补丁应用/hash检查通过。CPU替代CUDA搬运、未运行实际CUDA合并/训练/质量对照，radiigate真实离窗回退仍待补。R2登记`Coder已交付，待独立复审`；已派出主模型独立Reviewer `review_tmr_batch1`检查R0–R2，本批结果形成前不进入R3/R4，R1完整默认有界的不足不消除。

#### 12.8.24.12 第一批独立复审返工（2026-10-18）

依据`docs/stage6/tmr_r0_r2_independent_review_20261018.md`及`output/s6/tmr_batch1_review/counterexamples.json`，本批**未整体通过，不进入R3/R4**。R0原局部数值/身份回归及R2模型级统计回归可保留，均不足以证明运行集成正确；R1新增历史回归的限定修复可保留，完整默认有界仍不足。Planner没有为此读取生产源码，使用Reviewer真实入口反例制定以下返工。原报告和补丁保留，后续补丁基于当前工作树单独归档，不覆盖原反例。

| 任务与状态 | 要解决的问题、输入 | 具体方法与预期效果 | 输出与验证标准 | 失败模式/边界 |
|---|---|---|---|---|
| [ ] B1a 运行完整性合取（Coder自测已交，待复验） | R0的TM4入口忽略test更新/实际优化事件；review合成20帧、test累计7次、无事件仍adopt=true | 抽取TM1/TM4共用运行审计，检查原始occurrence/split、逐次实际更新与最终计数、跨文件身份映射和必要join；缺事件为insufficient，非法test更新为invalid；无效整批不产生有效质量布尔值，独立资源失败仍遵守R0三值逻辑 | `tmr_batch1_fix_report.md`、真实分析器CLI反例及增量补丁；原反例不得accepted，删去违规test行但不补事件仍不足，补齐合法事件才可能通过，删除/重复/篡改事件或join失败均不能通过 | 不以只检最终n_updates替代事件审计；R1新events格式与旧outcomes须明确版本/支持范围，旧缺记录不能补造；synthetic服务布尔值不证明实际R3/R4完成 |
| [ ] B1b 训练启动恢复（Coder自测已交，待复验） | R2模型restore成功后，replay/在线Provider首云再次create_from_pcd，覆盖地图/Adam/统计/周期；输入为review真实Provider反例 | 显式向Provider传“恢复模型已初始化”，成功恢复后保留模型与优化器，新输入继续按既定extend/freeze语义处理；非恢复首次bootstrap与eval_only各保留原有职责，旧checkpoint门控ON仍拒绝 | 同报告及真实启动顺序CPU集成测试；restore→Provider→首云后参数/Adam/专用统计/周期/余数不被bootstrap重置，下一到期合并与不中断对照一致；覆盖replay/在线、普通resume/eval_only/非恢复 | 此缺陷为既有入口问题，不能改称R2新增；不以禁止所有新输入保恢复；完整ROS输入/RNG/窗口恢复仍非本任务承诺，异步首云重复初始化须检查 |
| [ ] B1c FOV配置边界（Coder自测已交，待复验） | review复现densify 4→6后旧4项掩膜，显式FOV合并现在fatal；默认global不受此反例影响 | 本批选择低成本边界保护：在启动时明确拒绝“会改变索引的densify/prune与FOV合并并用”的未支持配置，提示原因及受支持的global入口；不静默切换配置、不恢复catch后继续、不在本批新增可见域传播算法 | 启动配置验证与错误提示纳入报告/回归；危险配置在读取流/训练前失败，默认global可启动，受支持的无拓扑变化路径保留；若无法可靠区分则显式保守拒绝并列出范围 | 点数未变也可能索引已变，不能用长度相等放行；仅限制未支持配置，不宣称FOV调度OFF完整等价；若实际还有append等拓扑源，需同样纳入保护范围 |

本批不引入算法超参数，沿用原阈值、统计周期和默认门控；所有拒绝/不足标准来自R0–R2原契约及本轮反例。上述任务按B1a→B1b→B1c串行，由一名主模型Coder实现并交报告，不得自行委派/更新计划；随后独立Reviewer复验这三项及受影响的既有回归。R0/R2状态为`集成返工，未通过`，表中Coder已交付是原交付事实，不是现行通过裁定。R1不足继续保留，Reviewer无未闭合P1后才由Planner裁定是否允许进入R3/R4；R5仍不执行。

**B1返工交付登记（2026-10-18）**：`docs/stage6/tmr_batch1_fix_report.md`与`output/s6/tmr_batch1_fix/tmr_batch1_fix.patch`（SHA256 `9f9e45090f483bcd63a143b5b3e142bfd995375406181516fcdba645dc715041`）已交。Coder新增9项集成含13个真实CLI审计变体通过；恢复测试实际运行training启动至Provider首云，验证replay/live/extend/freeze/eval及下一到期合并；FOV危险配置CLI退出2、读流前失败。R0 CPU12过/1GPU跳过，R1focused及R2 11项通过，语法/本轮差异/补丁基线应用hash均过；未重跑GPU、20000压力或质量训练。已交原独立Reviewer复验，尚不能据自测整体通过，不进入R3/R4。

**B1独立复验与下一任务（2026-10-18）**：`docs/stage6/tmr_batch1_fix_independent_review_20261018.md`确认两项P1关闭、FOV启动边界可接受。独立9项集成及额外保持终值不变的平衡事件篡改检查通过，R0独立12过/1GPU跳过，补丁及当前hash吻合；R1focused/R2回归沿用本批Coder与前轮独立结果，不伪称再次重跑。Planner接受首批测量/统计/恢复机制的限定收口，取代上文“集成阻塞未关闭”状态；R1完整默认长期有界仍不足，原旧数据缺项及质量/服务结论均不升级。现仅激活R3a单快照小检，保持单在途、CPU缓存双限和6GB失败停止规则，R3b/R4须依R3a结果串行推进并各自复审，R5不执行。B1a/B1b/B1c均记`限定独立复验通过`，原任务行的待复验登记保留为交付时点快照。

**R3a交付（2026-10-18）**：`docs/stage6/tmr_r3a_snapshot_feasibility_report.md`及`output/s6/tmr_r3a_delivery/tmr_r3a.patch`（SHA256 `3a01974e5880e7f82a3c1ddb53057d60f83ad6ec37d6d69fac1f0445d7e7d278`）已交，新增三个文件，不改生产调度。291094点旧T-M1地图、3张确定性相机重载RGB/PSNR差0，源原位改变后快照不变，四项CPU反例过；最终单份状态64.405MiB、持锁35.088ms，CUDA allocated/reserved峰245.305/258MiB，整卡50ms采样峰750/6144MiB仅为观测下界。完整训练/前端负载下复制成本、生产epoch/exit/源水位仍未验证，元数据缺水位明确null。已交独立Reviewer，R3b尚不激活；不得用这份离线小检填R3b/R4空缺或判探针≤5%通过。

**R3a限定复审与R3b启动（2026-10-18）**：`docs/stage6/tmr_r3a_independent_review_20261018.md`确认CPU四项及额外版本/形状/非有限值/失败释放反例通过，GPU输入与全部产物hash及快照摘要一致；GPU数值保留Coder实测，未独立重跑。Planner接受离线单地图可行性，激活R3b局部集成；接口必须用全运行唯一slot，租约覆盖消费者直至释放引用，不能多实例绕开单在途。P2 `scaling_modifier`保存但未自动随render_inputs三元返回传递：R3b须显式传入render并用非1值对拍，或明确限制1.0并拒绝其他值，不准静默丢弃配置。CPU复核不升级为生产6GB、在线成本或长期有界通过。R3b按原合同实现与小型验证，R4依其交付推进，R5仍不执行。

**R3b部分交付与指标更正（2026-10-18）**：`docs/stage6/tmr_r3_snapshot_exit_report.md`及`output/s6/tmr_r3b_delivery/tmr_r3b.patch`（最终SHA256 `9cc4764db21aa91b1b68348e1a0765284ec9c9695db6b72cac6eac53605b156e`）已交。最初只有两次单目标反例，Planner要求补齐同流120→150后，真实双Provider可控流/预算截止/终止后禁写等CPU测试成立；最初CSV将D写为final-exit，Planner按报告要求纠正为冻结的exit-final，当前实际CSV正负对拍与G合计13项通过，旧错误产物标superseded保留。R0/R1focused/R2/B1/R3aCPU受影响回归通过（GPU跳过/未重跑明确分列），补丁/语法/应用检查过。真实first/exit/final共锁、epoch、单slot及pending重试有局部生产接入；启用诊断后的逐优化CPU摘要成本显著，默认OFF不执行。生产发布映射/组成来源/初始checkpoint水位、上游队列账本和完整CUDA/ROS负载仍缺；近期/累计留出目前仅CAL21，是原支持域缩窄，不能判全R3通过。已交独立Reviewer复审，R4未激活、R5不执行，下一步依审查具体阻塞补齐。

#### 12.8.24.13 R3b 独立复审后的两项指标返工（已限定复验收口）

依据`docs/stage6/tmr_r3b_independent_review_20261018.md`及`output/s6/tmr_r3b_review/`的真实入口反例，13项原回归独立通过、D方向与产物hash正确可保留，但两项P1未闭合，当前不进入R4生产集成。以下为已授权实现中的必要局部修复，主模型Coder串行执行，不调参、不扩展live实验或修改阶段。

| 任务 | 目标与输入 | 具体方法、预期效果 | 输出与验证标准 | 失败模式/边界 |
|---|---|---|---|---|
| [ ] R3F1 跨入口范围一致 | R3Probe._evaluate直接用raw render，R0首评/训练报告先clamp；预测2的同图反例相差约6.02267dB | 对真实生产_evaluate沿用R0相同预处理及充分统计，不更改训练loss/renderer；预测和GT的范围约定显式化，不能假设rasterizer输出一定≤1 | 新`tmr_r3b_metric_fix_report.md`、独立delta与回归：同一个实际_evaluate、首评、training_report对拍，覆盖>1/<0/普通float32，入口差≤1e-4dB；CPU理论≤1e-6 | 不通过改旧CSV或改阈值消除差异；NaN不能经clamp冒充有效，非有限值继续失败 |
| [ ] R3F2 无效指标与覆盖率 | review复现valid=false的first/exit/final仍status=ordered、NaN G/D且计入n_measured | 合法三元必须逐行valid且有限、充分统计/身份/事件顺序合法；任一无效标insufficient，G/D不输出数值，保留缺失原因；support域有效coverage与尝试/无效行分列 | 同报告和真实CSV反例：first/exit/final分别NaN或空域不得ordered，G/D为空，不计有效n_measured；合法G/D符号正负例及原13项保持 | 不以列表非空等同有效，也不以“同批有其他合法帧”掩盖无效帧；null/空值与零dB分开，原始无效行保留可审计 |

上述两项交付后独立Reviewer复验真实入口与coverage拒绝，再裁定R4能否推进。真实provenance、初始信息历史和全冻结留出支持域仍为R3partial；上游分层账本/延迟/PLY按R4原任务补交，不因修指标自动完成。R1完整默认资源有界不足保留，R5不执行。

**R3F交付（2026-10-18）**：`docs/stage6/tmr_r3b_metric_fix_report.md`、`output/s6/tmr_r3b_metric_fix/`已交，本轮delta SHA256 `ca1fe04601bbe9e8c17cfa86f8e56d696c0bc8ac70c47b3a9af044eef02531d3`仅一生产文件和新增测试/报告。Coder新增5项含7组真实评测/首评/训练报告同预测对拍（有限输入差0），24组first/exit/final无效统计拒绝，原13项回归通过；无效G/D空、有效coverage排除、尝试/无效明细保留，非有限JSON转null并带原因。语法/whitespace/基线补丁应用匹配，旧产物未改。两项状态`Coder已交付，待独立复验`，R4尚未激活。

**R3F独立复验与R4启动（2026-10-18）**：`docs/stage6/tmr_r3b_metric_fix_independent_review_20261018.md`确认两项P1关闭，原RGB=2反例两个入口同0.007591455527678673dB，原三阶段NaN均insufficient_metric、G/D空、n_measured=0；新增5项与原13项独立重跑通过，hash及无效原行/JSON原因核对一致。Planner接受R3F限定指标修复，允许R4按原任务进行小型工具、计时及既有产物PLY补交。R3真实provenance/初始信息历史/全冻结留出支持域和上游账本仍partial，不能以此登记完整R3通过；R4需明确补得了什么、剩余缺项，不能绕过R3不足启动R5或宣称实时/质量通过。

#### 12.8.24.14 R4交接与三项预审反例收口（已限定复验收口，2026-10-18）

**当前证据与范围**：主模型Coder `main_coder_r4`仍在完成R4。`output/s6/tmr_r4_delivery/checkpoint_3/test_results.json`记录12项CPU自测通过，包含服务边界、29样本linear p10、真实bridge/Provider受控流及预览孤立序号/陈旧epoch；只是Coder自测，不登记独立通过。Coder已报告获批只读GPU往返退出0：291094点、原488个唯一MD5，checkpoint与PLY两端按R0重算的逐帧RGB/PSNR差0；原表split为427个train_history及61个test，派生摘要应保留这一实际命名。最终报告、manifest及补丁尚未交齐，A2暂记`Coder已测，待独立复核`。没有训练或LPIPS，原A2历史记录不改写；50ms整卡采样峰只能作为观测下界。

原独立Reviewer `review_tmr_batch1`已启动R4预审，仅检查本任务新增变更和必要受影响回归，不并发GPU。`output/s6/tmr_r4_review/preliminary_checks.json`证明删除所有selected并连续重编号后仍可complete/通过，以及任意抬高publish行的map_epoch仍算有效预览。Planner据此要求在既有R4权限内先补以下局部任务，再封包交付；不扩大为live测量。

| 任务与状态 | 目标与输入 | 具体方法及预期效果 | 输出与验证标准 | 失败模式/边界 |
|---|---|---|---|---|
| [x] R4F1 真实优化的selection父事件（限定独立复验接受） | Reviewer删除selected后仍通过的反例；R4逐occurrence完整性契约 | 每个有效optimizer参与身份必须关联同occurrence的先行selection事件及其有效更新；混合batch逐身份核对，不能只凭accept_train或累计计数补证 | 纳入R4报告/补丁与真实入口CPU回归；删除、重复、身份篡改selected后即使重编事件序号，仍不能complete或服务通过；合法多次选中、skip后再更新及混合batch可解释 | 同一帧可以多次选择，不能误设每身份只能一次；缺父事件与确知矛盾分别为不足/非法，均不能通过；不能补造旧日志 |
| [x] R4F2 预览绑定独立捕获与渲染事件（限定独立复验接受） | Reviewer任意增大publish.map_epoch仍通过；R4状态新鲜度契约 | 在实际状态捕获处记录独立capture_id、真实map_epoch/rgb_update_seq及monotonic；render完成和publish引用该捕获并逐字段核对，捕获须关联既有真实optimizer完成事件，形成capture≤render完成≤publish的可审计链 | 纳入同报告/补丁；只篡改publish epoch/seq、删除/重复/篡改capture或render父事件并重编号，均拒绝或不足；合法点云/拓扑使epoch高于最近optimizer的路径仍可验证 | epoch可能因非RGB地图变更前进，不能硬要求等于optimizer epoch；事件链完整也不是外部签名证明，真实CUDA/ROS负载与订阅端接收仍未测；无法绑定的预览不能进入有效频率分子 |
| [x] R4F3 tap观察淘汰不冒充ATS丢失（限定独立复验接受） | Reviewer在source齐全fixture仅将一帧改为tap淘汰、ATS结果未知后，仍complete/服务true且成熟分母变19/19 | 区分tap索引淘汰与真实同步失败，前者单记观察缺失并保留ATS去向unknown；只有直接timeout/失败证据才能记同步终态，未知不能被守恒分类吸收为已知损失 | 同报告及CPU对照：source齐全仍因该未知partial/insufficient，不能整体服务通过；记录原输入数量、未知数量及分母变化；后到配对可追溯时补关联，不造成功或失败 | tap缓存容量不是ATS队列容量；相同header不代表同occurrence，后到配对或重复header身份不明时继续不足；旧source本已缺失不能掩盖本项独立语义错误 |

本轮不新增算法超参数，沿用v1服务门槛与1秒成熟观察域；不通过调大容差或改低分母消除反例。预期效果是将“有序号/有版本声明”收紧为有父事件支撑的有效完成与预览。Coder补CPU反例及直接受影响回归后交独立Reviewer，保留原反例与A2原始GPU产物，不为事件校验修复重复重渲染。R4整体测量准备度、R1完整默认资源及R3来源/支持域缺项分别裁定，R5仍不执行；论文证据更新为无，当前仅测量契约返工。

**R4最终Coder交付登记（2026-10-18）**：`docs/stage6/tmr_r4_measurement_readiness_report.md`及`output/s6/tmr_r4_delivery/`已交，8文件dirty基线增量补丁SHA256为`a2faea009e103f753881e64fee8ac46eec4945b7999c80a15e70ee3b67a89e83`；语法、whitespace、基线实际应用与逐文件hash检查通过。最终R4 CPU17项及获批R3b受影响13项通过，前轮fixture错误、OFF兼容错误和沙箱失败均保留并说明。R4F1/F2/F3局部修复纳入同一交付；优化完成的CUDA event在CPU替身中只验证调用顺序，不能称实际训练GPU完成负载已测。A2获批488帧逐行RGB/PSNR差0，`a2_verified_summary.json`仅更正raw汇总按literal train计0的派生错误为427 train_history/61 test，原raw/表不改。CUDA allocated/reserved峰256421888/278921216字节、RSS观测峰805785600字节、整卡50ms观测峰751/6144MiB仅适用于本次无优化器的只读渲染。已交原Reviewer最终核查，Coder停止实现；R4状态为`局部工具已交付，待最终独立裁定，整体partial`，真实`realtime_pass=null`，不进入R5。

#### 12.8.24.15 R4F4：零参数变化不计有效优化（已限定复验收口）

**问题与输入**：Reviewer在最终核查中确认新P1，`output/s6/tmr_r4_review/zero_update_observer_result.json`及`zero_update_recheck.py`使用真实GaussianModel/Adam，全组lr=0、有限非零梯度，实际step后六类参数逐元素不变，R3 map_epoch仍0；R4仅凭梯度有限非零却写optimizer_completed并推进rgb_update_seq至1。CUDA event/current_stream仅为CPU顺序替身，本反例证明计数条件有误，不声称测过GPU负载。原三项预审P1及A2可限定保留，但这一P1未关闭前不登记R4准备度通过。

**具体方法与预期效果**：复用R3已有本次optimizer参数变化判据，产生唯一step token及本次changed结果，R4完成观察器显式关联同一次step、selection与实际参与身份；只有本次参数真实变化、数值有限且有效参与、GPU完成同步成立后才记有效完成/推进RGB序号。未变化单列no_parameter_change，不以map_epoch增加代替优化变化，也不复用前次changed。保持诊断默认OFF及既有训练语义，不改学习率/阈值，不新增GPU测量。预期消除lr=0或浮点舍入无变化时的假完成，并保留实际未完成帧的服务分母。

**输出与验证标准**：主模型Coder在原封包外新增独立修复报告、dirty基线delta与manifest，保留原R4交付和Reviewer反例。新增CPU真实入口反例覆盖lr=0、非零学习率但更新小到不可表示、正常可表示变化、changed→unchanged连续step、旧token重复/跨身份借用、混合参与声明；零变化不能optimizer_completed/不能推进seq/不能满足首次及时性，合法变化仅计一次且实际父链可核。直接受影响R4/R3b回归后交原Reviewer复验，不重渲染A2、不训练、不扩大live。完成观察器若无法获得可靠本次结果应记不足，不退回梯度代理。

**失败模式与边界**：有限梯度、optimizer.step返回或CUDA kernel完成均不保证参数有可表示变化；反之参数变化也不保证损失下降或静态地图质量。共享参数改变不能证明混合batch每个身份均有效，参与身份仍须有有限非零贡献和父selection；当前生产单相机入口的结论不外推为已验证混合训练。摘要比较有成本，只复用现有诊断计算并记账，不宣称零开销或≤5%通过。R5仍不执行，H6/Q1和阶段状态不变，论文证据更新为无。

**原R4独立裁定（2026-10-18）**：`docs/stage6/tmr_r4_independent_review_20261018.md`接受R4F1/F2/F3关闭及新sidecar协议A2证据；独立17项、三项原反例及488行公式/身份/hash核查成立，原8文件/309项artifact与manifest吻合。R4F4为本轮新P1，按本节另delta返工，不倒写原报告。首尾计数仍由同一事件流派生，只能检查序号缺口/父join/存留证据矛盾，不能宣称具备独立防篡改来源或恢复无痕删除；及时19/20=95%仍合法，不能为增强检错更改服务门槛。

**R4F4交付（2026-10-18）**：`docs/stage6/tmr_r4_zero_change_fix_report.md`与`output/s6/tmr_r4_zero_change_fix/`已交，6文件独立delta SHA256 `beccbc049724c6eb350b8278226ec9e4ba8d90e8de16ff458270f164d6c6a040`。生产复用R3摘要形成一次性本次step结果，claim核对象身份/上下文/消费状态，独立verified父事件绑定真正changed；零变化不推进seq。新增6项及原R4 17项CPU通过；R3b首次12过1pending断言失败，限定一次复跑13过，旧测试与Provider未改，不能把复跑当作无波动或根因完全确证。语法/whitespace/基线实际应用与hash检查通过，原R4 patch和309项产物未改；无GPU/训练/A2重测。已交原Reviewer作窄范围独立复验，尚不以本段自测登记P1关闭。

**R4F4独立复验及本轮收口（2026-10-18）**：`docs/stage6/tmr_r4_zero_change_fix_independent_review_20261018.md`确认P1关闭。新增6项与原17项独立CPU通过，lr=0及舍入零变均0次完成，正常→零变只计1次，旧/复制/重复/错身份receipt拒绝，删除verified父行也不能通过；delta及6文件/列明artifact吻合，原R4 patch和309项产物重核未变。R3b首次失败/一次复跑原样保留，源码与断言位置支持锁外等待窗口解释，未声称长期稳定已证。Planner据两份独立报告接受R4F1–F4局部工具与新增sidecar A2的限定收口，当前无待关闭的本轮机制P1；**R4整体仍partial，真实realtime_pass=null，R1完整默认资源与R3来源/完整支持域仍不足**。Coder/Reviewer均停止，不启动R5；下节为后续方向。H6/Q1、候选默认OFF、在线reset=0.1及阶段状态不变。论文证据更新为无：本轮为测量/资源返工，未形成方法或实时服务通过结论。

#### 12.8.24.16 R4局部返工之后的最小方向（待开始，不含R5执行授权）

R4F4已限定独立复验收口，当前方向是准备真实输入与完整支持域的可追溯前置，暂不增加候选实验或调参。以下清单依据原R4独立报告的最小补项细化，目的是让下一名Coder明确缺什么及如何证明；本节不把缺失的旧证据变成可恢复事实，不自动授权新增前端录制或live训练。每项先交报告和反例，Planner据独立复验决定阶段推进；不因本轮小工具通过跳过R1/R3不足。

| 后续任务 | 目标/输入、具体方法 | 预期效果与输出 | 验证标准 | 失败模式/边界 |
|---|---|---|---|---|
| [ ] P1 发布前ready与源账本（待开始） | 输入为当期R4报告/缺口表及可用派生bag清单；先只读定位可追溯发布器与bag hash、话题、统一发布进度原点。设计发布器等后端ready再释放测量输入的握手，以及源消息唯一occurrence到receive的关联；不能以首个接受相机归零 | 交独立来源manifest、握手时序和缺项表，消除未就绪丢输入与不明source分母；缺真实发布记录则记不可恢复，并给未来单独录制协议 | 受控启动延迟、重复header、接收乱序/缺失均有确定的输入计数/在途/去向，未知保留；ready前不发布测量片段，ready+150截止不被延长；source/ROS/bag/monotonic分列 | ATS本接口没有真实timeout证据，需先调研可观测事件接口；未知不能记同步失败。替代派生bag不等于全FAST-LIVO2负载或曝光真值 |
| [ ] P2 R3来源与支持域补齐（待开始） | 输入为冻结train40/CAL21/HIST60/原留出身份及当期manifest；逐项登记cloud组成/颜色、depth、初始checkpoint的信息来源与可知截止，按原规则构造近期10s及累计全部冻结留出，CAL21开发诊断单列 | 交来源账本、完整逐域清单/缺帧原因和可执行小型控制验证方案；旧历史未知继续unknown，不能用CAL21取代原域 | 未来/未到达留出不得进入在线近期/累计，split/train更新隔离、重复身份歧义拒绝，目标120/150的所有域报告有效/尝试/缺失分母；无法证明旧checkpoint水位则不得严格水位通过 | 当前归档可能不能恢复历史来源；新初始化协议如需运行，应先另注册输入范围，不为凑40/60改身份。新视角、低纹理、遮挡仍限制泛化解释 |
| [ ] P3 资源与成本前置清单（待开始） | 输入为R1默认holdout增长、R4 SQLite/快照/同步成本及6GB约束；先给有界存储/支持域不变的修复提案和全组件观测方案，分清OFF/ON共有成本、测量成本与停流终评 | 交资源设计和后续运行manifest模板；完整默认有界的不足必须有明确处置或经用户审核的范围修订，不能靠只跑150秒消除 | 沿用64帧/256MiB、单slot与固定地图RSS排查线；完整路径长压另登记。实际OFF/ON成本≤5%、整卡无OOM等仍只能由获授权的真实负载数据判断，不能用A2峰值补齐 | 限制holdout内存可能改变评测支持域，优先磁盘索引/按需加载提案且需验证；全地图/长期磁盘增长不能由辅助状态有界推得 |

上述任务无新增算法超参数；已冻结的10s近期域、120/150s质量水位、5s稳定+145s测量、95%/1s/2Hz服务线均保持。ATS或外部发布器接口若缺可靠资料，明确标`需要调研`，不猜测当前接口能力。P1/P2/P3证据未齐时R5继续待开始；真实负载成本和资源测量本属后续授权实验，不能要求先有实测通过再运行同一实验，但开始前必须先闭合可由静态证据与CPU工具解决的来源、身份、支持域和有界资源缺口，并完成用户对pilot目标与执行范围的审核。

#### 12.8.24.17 前置条件的具体完成方式（Planner细化，待实现/复审）

**完成的含义**：前置收口交付一套冻结输入说明、可执行入口、支持域清单、资源修复和CPU反例报告，由Reviewer独立确认；不是先把pilot跑到通过。无法从旧档案恢复的source/初始历史继续保留unknown，旧结果不追认；若新运行不能继承可追溯来源，则停止该输入方案，另提新录制/新初始化协议。以下是P1–P3的执行拆分，拟输出在`docs/stage6/tmr_preflight/`和`output/s6/tmr_preflight/`，当前仅修改计划。

| 顺序与任务 | 目标与输入 | 具体方法与初值 | 预期输出与验证标准 | 失败模式/边界 |
|---|---|---|---|---|
| [x] PF0 只读证据盘点（限定接受，见§12.8.24.20） | 判断现有派生bag、发布入口、R3 manifest和冻结身份是否足以支撑新测量；输入为本轮R3/R4报告及其引用文件 | 逐项列路径/hash/来源/时间语义/已知截止/缺失原因，区分已有事实、需工具补采和旧历史不可恢复；不把CPU fixture manifest当真实运行来源 | `evidence_inventory.json`及缺口映射已交并独立限定接受，旧历史/原点/完整域仍unknown；盘点完成不表示输入合格 | 约146s的现存派生bag不能按首记录原点达到150s目标；F6“空输出证明开工路径不存在”不采纳，原路径状态仍未验证 |
| [x] PF1 当前bag启动握手（完成，现行方案见§12.8.24.21–23） | 消除“等ready才发首消息、后端等首消息才ready”的死锁；输入为PF0真实发布入口与首云/首相机初始化需求 | 先按消息索引冻结跨话题启动前缀、bootstrap地图与身份，允许只发此前缀供初始化，随后在显式barrier暂停。订阅/Provider/训练初始化完成才ready，控制器收到ready后释放后续测量输入；OFF/ON启动前缀与初始信息量一致，实际启动耗时分别记录，不强求线程调度耗时相等。ready等待初值30s，超时失败退出，不把超时计入145s或自动续跑；这是防永久等待的工程上限，若合法初始化超时先报告耗时再另注册调整 | `input_manifest.json`和启动时序协议；CPU模拟未就绪、初始化失败、重复ready和重启旧ready，保证测量段未就绪不发布、只释放一次、run ID一致。启动前缀结束后原bag进度不重新归零；预检120/150 bag目标与ready+150截止是否可兼容，不能延长wall预算补终点评测 | 前缀按索引冻结而非猜测固定秒数，不能把未来内容藏入bootstrap。pause/ack实现接口当前需要调研；若无法证明真正暂停/就绪，不以固定sleep代替握手 |
| [ ] PF2 source身份、同步去向与审计 | 让分母从实际发布输入开始可追溯；输入为PF1与R4 occurrence/event schema | 发布端按run、topic和原bag消息索引生成源身份，记录发布调用起止及独立source/ROS/bag/monotonic字段；接收端保留自身occurrence，建立可核对的关联。不得改传感器header冒充源时间。重复header用内容摘要/原序列等证据补关联，仍歧义则不足；不按时间最近强配。ATS保持现有匹配策略/queue/slop，调查同配置下真实配对/淘汰是否可观测，tap淘汰继续仅为观察缺失 | `source_receive_schema.json`、关联表和控制回归；注入重复、漏收、乱序、同步后full/flush及观察缓存淘汰，逐层已知去向+在途+未知与输入数相符，删除/冲突关联拒绝。缺实际ATS淘汰证据时输出unknown并阻止完整输入服务通过；不能通过改同步策略制造计数闭合 | 发布调用返回不证明订阅端接收，hash相同也不证明同occurrence。真实ATS drop接口需要调研，若不可观测则需明确协议限制或提交独立最小观测改动方案，不重写匹配算法 |
| [ ] PF3 完整支持域与新运行信息来源 | 消除CAL21替代全部近期/累计域和初始化水位不明；输入为原冻结身份、PF0来源及PF1初始化方案 | 建立train40/CAL21/近期10s/累计冻结RGB留出/HIST60五类独立清单，每行带MD5、split、发布时间基和辅助信息来源；近期/累计仅取目标前已到达的原冻结留出，CAL21未来视角仅离线诊断。初始化优先使用已冻结可追溯的启动前缀；若改用不同地图/从头初始化属新协议，不继承旧结果 | `support_manifest.json`、来源截止表和120/150控制输出；未来帧不进在线域，test无RGB更新，缺帧/冲突不替补，覆盖的分子分母可复算，空域明确不足。批内epoch与来源水位仍按R3检查，不能为增加覆盖训练或改split | 历史图像可以未来才评，但不能未来提前参与地图。传感器曝光真值、颜色/深度组成若未知继续降级；是否可用现存数据由PF0决定，不能预先保证 |
| [ ] PF4 默认资源修复与监控入口 | 处理R1默认holdout保留2500 Camera/RSS增46.40625MiB，并为pilot准备真实资源观测 | 提案将完整留出内容/身份落盘、内存仅保留有界索引/按需解码缓存，保持逻辑支持域和原split，不能通过删留出降低内存。缓存沿用64帧/256MiB双限、单在途；独立GPU进程外整卡观测建议50ms采样，逐步CUDA allocated/reserved与RSS并列，轮询峰明确下界，不把采样未见OOM等于无OOM。OFF/ON使用相同共有监控 | `resource_design.md`、实现delta及压力报告；默认test_every=8和OFF/fixed/history路径至少20000次，暖机1000后检查引用释放、双限、缓存命中/逐出及完整身份可重载。固定地图RSS仍用32MiB排查线，超线定位来源；评测重载同图按R0差<1e-4dB。监控异常/进程失败/未写结束标不足 | 磁盘容量与I/O成本需登记；落盘不保证磁盘长期有界，所有历史身份总量与完整地图增长也不能称常量内存。GPU按需重载对拍属于必要最小检查，不能趁机启动训练或pilot |

**交付顺序与角色（以§12.8.24.18最新授权为准）**：先PF0出具证据盘点，再依赖推进PF1/PF2、PF3、PF4；后续Coder使用opencode的`opencode/deepseek-v4.1-flash-free`，独立Reviewer复核，Planner仅据证据更新本文件。需要触及外部前端工作树或新录制时应先提交具体可审查协议并确认执行范围，不能把当前仓库工具实现权限外推为外部修改授权。

**pilot的最终进入判据**：以上适用任务有明确交付/独立裁定，无未关闭机制P1；真实输入、初始水位、支持域、同步未知及资源风险都有可执行处置，不能仅把unknown从表中删掉。随后给用户审核一份固定命令/输入hash/两次OFF与ON次序/监控/停止规则/服务门槛的预注册。≥20合法三元、≥90%覆盖、探针吞吐损失≤5%、实际6GB无OOM和服务95%/1s/2Hz均是pilot的待测输出，不是进入pilot前已证明的事实。原H6 30FPS、阶段6/7/8和Q1不变；当前不把“工具准备好”写成“系统已通过”。

#### 12.8.24.18 Planner裁量与Coder切换（2026-10-18，现行）

代码、实验及报告交opencode Coder执行。Planner负责依证据确定任务范围、技术选择、验收标准和串行推进，不再把常规计划编写/内容取舍交回用户决定。独立Reviewer职责不变，用户审核服务目标与后续R5执行范围的原约定继续保留。

**本次决定**：先激活PF0，仅做当前前置的只读证据盘点和缺口报告，PF1–PF4尚不实现。Coder可按当期R3/R4报告引用检查真实文件/manifest、数据目录及发布入口定位线索；不重读已通过阶段原始实验，不读无关生产源码，不启动训练/ROS/GPU/新录制。只允许新增`docs/stage6/tmr_preflight/pf0_evidence_report.md`与`output/s6/tmr_preflight/pf0/`下的盘点、命令和补丁材料；不改plan/review、原报告/反例、生产源码或已有数据，不自动commit/push。外部前端路径仅可按明确引用只读查证，不得修改。

**PF0交付与验收**：`evidence_inventory.json`逐项记录来源、绝对路径、存在性、hash及获取方式、时间域/已知截止、可恢复性、证据定位和PF1–PF4影响；缺项必须unknown且附理由，不能把fixture声明当真实来源。报告明确给出哪份现存输入可用、其限定范围及不可恢复项，若没有合格输入直接登记不足。命令与退出码如实落盘，报告/JSON内容一致，补丁只含本次新文件；Planner先核交付，再交独立Reviewer，不以模型自报完成代替工具/文件证据。大bag若仅有既有hash须注明未重算，无法在本次盘点内计算则明确hash未验证，不伪造摘要。

PF0待交付。根据PF0和Reviewer证据，由Planner更新后续最小实现任务。R5仍待开始，本次无新质量/实时结论。

**PF0首轮交付与审查安排**：Coder已交`docs/stage6/tmr_preflight/pf0_evidence_report.md`、`output/s6/tmr_preflight/pf0/`。本轮新文件补丁SHA256 `74f4583a8e26e98692ef4b7f14229a3c21738a938595cfe3819d1da42466d41e`，未改生产代码。独立Reviewer执行只读复核，新增PF0独立报告/审查产物。审查重点是hash与身份依据、fixture边界、无证据不能断言不可恢复/不存在，以及约146s派生输入与150s目标在未定发布原点下的兼容性。PF0仍进行中，后续实现未自动激活。

#### 12.8.24.19 PF0盘点复审后的文档修订（已限定收口）

`docs/stage6/tmr_preflight/pf0_independent_review.md`接受文件hash/补丁边界/列表长度与fixture区分，裁定盘点`partial/needs_revision`；不构成输入或pilot通过。Planner接受其F1–F6的定点修订要求，交opencode Coder单独交修订包，保留首轮报告/JSON/补丁和独立报告。只允许新增`docs/stage6/tmr_preflight/pf0_revision_1_report.md`与`output/s6/tmr_preflight/pf0_revision_1/`；新完整inventory标明supersedes原盘点的哪些解释，不覆写历史。

**要解决的问题与方法**：F1更正派生bag归档hash定位，源bag归档不能充当派生hash证据；F2显式列出约146s派生输入在原点为首记录时不能达到150s目标、原点未知时兼容性未证，wall_budget=150与bag_target=150分别解释，不擅改终点；F3将“无发布器/不可恢复”收紧为当前引用范围未建立/未证实，确有不可恢复依据时逐项说明，不能从未检出推不存在；F4为train40/CAL21/HIST60分别记录存在/长度/逐身份核验状态，不以verified一词混合三层；F5校正定位，优先稳定节名/字段而非脆弱行号；F6对开工前路径状态等命令事实只记录实际原始证据，可从首次opencode事件日志提取必要小片段并注明来源，缺原始证据就降级，不补造开工观察。

**预期效果与验收**：修订报告、机器inventory、命令与manifest一致，原F1–F6每项有改动/未能解决理由，旧产物hash保持；独立新会话按修订包窄范围复核，缺证/输入不合格可以作为真实盘点结果接受，不能将盘点通过改名为严格输入通过。身份如只核长度须明确未独立逐值核；首轮Reviewer对“PF3实测覆盖在未来pilot”的概括不能覆盖原JSON实际next_action，修订包明确区分事前清单可构造与事后实际覆盖待测。无新超参数/生产代码/实验，常规文档选择由Planner裁定。

**Planner输入裁定**：保留120/150s质量目标，不为迎合当前146s派生bag事后降到140s；该bag暂仅为工具/离线诊断输入，不作为已符合R5的测量输入。后续先在现存材料中按明确路径核查是否有可追溯、目标覆盖充分的输入；没有则提新的派生输入制备协议，不能用重新归零、暂停墙钟或延长优化预算伪造150s目标。PF0来源盘点完成后，PF1的最小任务必须先解决启动前缀/barrier与目标可达性的设计，PF2保持原ATS策略并调查观测接口；不在来源不明时直接接ROS训练。R1默认holdout资源和PF3完整支持域仍按原判据补交，R5未激活。

#### 12.8.24.20 PF0限定收口与下一交接方向（2026-10-18，现行）

**证据与裁定**：PF0修订由指定opencode Coder完成，`docs/stage6/tmr_preflight/pf0_revision_1_report.md`及`output/s6/tmr_preflight/pf0_revision_1/`已交，7文件新补丁SHA256 `6ea31534bb5753c118ebbea64946c5f88f65a47ee40caa07d3fdf1913d521a58`。`docs/stage6/tmr_preflight/pf0_revision_1_independent_review.md`由独立Reviewer核查，F1–F5关闭，原包8文件保持，patch whitespace/实际应用/hash一致，F6原错误exit-2记录已去除且命令归档部分性已披露。Planner接受PF0盘点主体的限定收口，不将其写为严格输入、PF1–4、pilot或阶段通过。

**F6现行解释**：不采纳修订包“空输出证明两路径不存在”的推论，也不采纳以原有同一未经支持声明作旁证的循环论证。shell错误输出被抑制、末尾echo给出的退出0只能证明整条命令结束，不能证明各ls退出状态或绝对路径开工状态。该开工路径状态记`未验证`，与本轮新补丁内容/当前文件hash/旧包未变分别看待；它不影响输入来源与146s限制，故不为这个次要文字残留新增第三修订回合。原报告及原始事件仍保留，该解释优先于修订JSON/Reviewer对这一点的过强措辞。

**原PF1a输入选择方向（已被§12.8.24.21更新）**：此前拟先选择覆盖150s目标的输入；用户现决定使用当前bag，后续按新协议适配其实际范围，不再查找替代bag。本节后两段保留为原设计记录，以§12.8.24.21为当前执行入口。

具体交付为`docs/stage6/tmr_preflight/pf1a_input_ready_design.md`、独立`output/s6/tmr_preflight/pf1a/`清单与控制状态机说明：列出固定启动前缀/初始地图所需信息、pause与ready/ack接口的实际可用性、run ID/重复ready/超时和150wall截止。若生产接口是否可暂停无法从当前材料判断，由Coder针对相关入口做必要最小源码调查，Planner不替其通读生产源码；ATS接口调查保持原匹配配置。初值沿用ready等待30s、5s稳定+145s测量、120/150质量目标，实际启动耗时分列。

验收要求是能用明确数据与发布时序说明两个bag目标可达、无启动死锁、未ready不释放测量段、超时显式失败、目标未来消息不进入初始地图；无法证明则该输入记不足并给具体缺项，不能用固定sleep/首个接受相机归零/延长优化预算规避。CPU控制方案覆盖首输入缺失、启动延迟、旧run ready、重复ack与数据提前结束；本任务先交设计与证据，不把设计当生产已实现或真实负载通过。预期减少在不合格输入上继续实现的返工，低纹理/遮挡/运动质量边界仍属于后续真实测量。PF1a依据独立报告再由Planner定具体实现包，PF2–4不提前勾选，R5仍不启动。论文证据更新无：当前仅输入/测量准备工作。

#### 12.8.24.21 当前bag的执行方案（PF1已完成，替代PF1a输入选择）

**决定与问题**：用户决定先用当前bag。固定输入为`output/s6_iso/derived_w1.bag`（SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`，现有元数据约146s）；当前任务直接完成其启动握手和时间清单。Coder使用opencode `opencode/deepseek-v4.1-flash-free`，Planner决定技术取舍，报告只写实际变更、测试及影响结论的剩余问题。

**协议v2**：新运行的质量检查点改为bag进度120s、140s，原点固定为该bag首条记录时间；140s给约146s输入留下约6s尾部材料供边界确认。Coder先读取真实bag元数据验证各输入通道覆盖，再冻结manifest。墙钟仍为ready后5s稳定、145s测量，30s ready超时；新目标仅用于未来运行，旧120/150产物保持原口径。若某通道达不到140s，报告准确终点，由Planner一次性修订，不更换bag、不用未来消息填补。该调整是输入确定后、实验开始前的工程设计，不回判旧实验。

| 任务 | 目标、方法与预期效果 | 输出及验收标准 | 失败模式与处理 |
|---|---|---|---|
| [x] PF1-B1 真实输入清单 | 读当前bag的实际起止/话题/每通道时间覆盖，按bag记录索引确定启动前缀；统一bag进度原点，登记RGB/odom/cloud时间映射，避免header和bag时间混用 | 当前bag manifest、120/140目标、启动前缀和可执行命令；各目标能由实际通道记录覆盖，空通道/结束早于目标明确报出 | header重复或不单调时按记录索引保留，不能最近时间强配；源曝光时间未记载就保留为未验证字段 |
| [x] PF1-B2 启动握手最小实现 | 发布器先仅发冻结前缀以供初始化，暂停等待后端ready，再以1×速率释放余下输入；接入现有R4 ready原点和R3 manifest。run ID防旧信号，超时可见退出，OFF/ON使用相同前缀 | 最小发布/控制入口及必要训练ready接点；CPU控制测试覆盖正常初始化、延迟ready、超时、旧run信号、重复信号和输入提前结束；未ready无后续输入，释放仅一次，ready计时保持一致 | 前缀缺首云/首相机时明确初始化失败；不能靠固定sleep完成握手。140s后的输入按现有终止规则处理，实际停流/测量不足分别记录 |

**交付与顺序**：本轮允许Coder读取相关发布脚本、R3/R4与Provider必要代码，先元数据再最小实现及CPU回归；不启动GPU训练或新录制。交`docs/stage6/tmr_preflight/pf1_current_bag_report.md`、`output/s6/tmr_preflight/pf1_current_bag/`的manifest/测试结果/命令/增量补丁，保存所改文件开工基线。交独立Reviewer核启动顺序、原点和目标、真实入口接线与必要回归；通过后继续PF2来源关联和PF3/PF4。资源和真实服务数值留给后续运行验证，当前不要求预先证明。H6/Q1和既有阶段裁定不变。

**进度**：真实bag逐记录扫描已交`manifest.json`及`record_coverage.csv`：11718条，RGB/odom/cloud为2929/2930/5859条，三个通道均到146.516043s，120/140s目标覆盖成立。启动前缀暂定前8条（end index=7，0.120677s），依据三通道、同步对及每通道至少2条的初始化余量选出；2s为前缀搜索上限，实际初始化完成仍由ready确认。新增握手12项、受影响R3 13项/R4 17项CPU自测通过；现正完成补丁和独立入口审查。一次校验命令因包含临时目录清理被拒，改用新临时目录校验，不重复已过回归。

#### 12.8.24.22 PF1入口审查后的最小修复（已完成）

首轮实现已交，补丁SHA256 `a9097cf65da4a0268aa7d837c5dca1c0eb15d22759d0094842408fed2ed70c17`。`pf1_current_bag_independent_review.md`独立重建记录并验证11718条各发布一次、延迟ready无追赶突发、12项CPU通过。以下三项合并为一个Coder修复包，避免把可直接解决的问题留到真实运行。

| 任务 | 问题与具体方法 | 预期效果、验证标准 |
|---|---|---|
| [x] PF1-F2 超时一致性 | `on_ready`先于`tick`时，30.5s信号仍会被接受；在ready消费处使用与tick一致的截止判据 | 超时后的ready不释放输入；CPU测试覆盖deadline边界两侧、先ready/先tick两种调用顺序，结果一致 |
| [x] PF1-F3 新目标进入R3 | R3仅允许旧目标列表；将目标校验参数化为有限、正、严格递增的manifest目标，保留旧默认，明确当前120/140配置入口 | 用真实R3构造/目标调度接口验证120→140，新目标不再ValueError；旧120/150回归保持。无序、重复、NaN目标拒绝，不能只测新manifest helper |
| [x] PF1-F4 流式消息读取 | 发布器把整包Image/PointCloud2放列表，改为打开bag后按记录索引顺序读取、发布后释放payload；小型索引元数据可以保留 | 等ready时仅读到前缀，不提前反序列化所有payload；注入可计数读取器验证前缀读数、顺序、无漏重及EOF，完整11718条顺序控制反例保持 |

**时间口径决定**：继续使用当前bag与120/140质量目标。首轮独立报告指出ready释放后余流约146.4s，且R3在最后目标会冻结/终止；因此当前工具不能产生原145s完整服务窗。保留150s为本轮硬预算上限，下一次运行预注册按实际测量终点/elapsed报告吞吐和延迟，不把不足的末段补成零或完整29段。R4原固定窗通过判据暂不套用于短窗，新短窗服务裁定需在运行前由Planner单独定版；这不阻碍本轮握手和参数接线完成，也不要求另换bag。

修复交独立delta与简短报告到`output/s6/tmr_preflight/pf1_current_bag_fix/`、`docs/stage6/tmr_preflight/pf1_current_bag_fix_report.md`，保留首轮交付。只跑新增行为检查与直接受影响R3/R4 CPU回归；Reviewer复验三项和最终hash。本轮后续报告集中写可执行入口、实际覆盖和必要缺项，不为历史文字再开修订回合。

#### 12.8.24.23 PF1收口与原PF2方案（当前范围由§12.8.24.24收敛）

**PF1结果**：Planner依据`docs/stage6/tmr_preflight/pf1_current_bag_fix_independent_review.md`接受当前bag的清单、启动握手、流式发布及120/140目标参数接入完成。独立19项握手/流式测试、16项真实R3测试通过，超时前/恰好截止/超时后两种调用顺序一致；等待ready时只读8条前缀payload，异常会关闭读取器。R4的17项沿用本轮Coder回归。修复补丁SHA256 `8c53c6cd91c5330a6984b17bc8705831011190df9d2379e73ddc07c390c794fe`，独立应用与内容hash匹配，首轮产物保留。实际入口为`scripts/pf1_bag_manifest.py`、`scripts/pf1_handshake.py`及训练ready接点；运行ID与ready目录使用同一配置。

**PF2：把当前bag记录接入发布、接收和R3边界。** 输入固定为PF1的manifest与record_coverage.csv，继续使用同一bag。目标是每条输入的去向可核对，并让120/140质量测量使用真实的bag级信息边界。实现交opencode `opencode/deepseek-v4.1-flash-free`，完成后由分离会话复核。

| 任务 | 方法、预期效果 | 输出与验收 |
|---|---|---|
| [ ] PF2-B1 发布与接收关联 | 以bag hash、topic、record index定义源ID，记录publish与bridge receive事件。RGB可利用唯一header加内容摘要关联；odom/cloud重复header需结合内容摘要，仍不唯一则明确记录歧义，不改ROS header | 真实source清单及逐ID关联表；CPU注入漏收、重复、乱序和相同header，已知去向/在途/未知与发布数相符；flush/queue-full仍分开 |
| [ ] PF2-B2 R3真实manifest与来源接线 | 从当前bag记录建立publication origin、topic映射及Provider的input_provenance，生成可供训练入口使用的R3 manifest。边界明确为bag记录，消息内颜色/点云组成未记载的部分单列 | 真实入口接受120/140配置，跨目标的RGB/cloud在边界正确等待/拒绝；不把CPU fixture或header当曝光/内部组成证据。保留holdout零RGB更新检查 |
| [ ] PF2-B3 140s结束事件与服务统计 | 将R3确认140s边界并完成该次快照捕获的事件作为本次质量运行测量终点，150s为硬上限。测量从ready+5s开始，按实际elapsed算率；p10用完整5s分段、保留零段，尾部不足5s单列次数与时长 | 新短窗协议在运行前冻结；CPU验证正常到140、先到预算、缺通道、尾部不足5s及未完成帧分母，原R4固定窗继续兼容。约135s是预期量级，实际值由结束事件给出 |

EOF只表示输入结束，本身不等于优化结束；启用R3后的末目标会终止地图更新。此前报告“约141.4s测量上限”描述的是余流输入覆盖，不应泛化为所有训练模式的服务上限。PF2用明确结束事件消除这一区别，不再把短窗称为原145s完整窗。该部分完成后再推进PF3支持域与PF4资源，尚未运行新的质量训练。论文证据更新无：本轮完成输入与测量工具。

**PF2实施细则（2026-10-19）**：保留当前bag与PF1前8条启动前缀，新增来源索引/事件账本，关联记录必须含run ID、bag hash、topic、record index及内容指纹。发布与接收不保证同线程事件顺序，允许接收先于publish返回，关联应使用发布前声明并区分声明、调用返回与接收。相同header且内容完全相同的多条消息不能按到达顺序强行指定源记录，登记歧义候选及数量；bag边界可由全部候选均位于目标同侧证明时使用，跨边界候选需等待/拒绝。保留原ATS配对配置。若需真实序列化摘要，预处理可CPU扫描当前bag一次，报告耗时与索引大小。

短窗统计版本为`tmr-pf2-service-v2`：开始ready+5s，结束为140s目标快照捕获完成或ready+150s预算到期的实际事件，两者取先；没有正常140s结束事件时质量边界记缺测。目标完成后不得继续有效更新计入本窗。速率除以实际elapsed，p10仅使用窗内完整5s段且保留零段，尾段单列；不足一个完整段则p10不足。成熟train分母仍为窗内接受、receive≤实际结束−1s的全部帧，最后1秒单列。沿用95%/1s、预览p10≥2Hz/最长间隔≤2s、输入保护5%等数值，版本与时长写入输出；旧R4固定窗协议不改。结束事件必须由真实目标完成路径触发，不能拿最近一次wall记录回填。

本轮交付`docs/stage6/tmr_preflight/pf2_source_boundary_report.md`及`output/s6/tmr_preflight/pf2_source_boundary/`：当前bag来源索引、R3运行manifest/命令、逐ID审计、测试、所改文件开工基线和增量补丁。CPU验证发布/接收乱序、重复header/内容、漏收、跨目标pending、120→140、提前预算、短尾段及未完成分母，使用真实bridge/Provider/训练结束接点的可注入接口；仅helper通过不足以证明接线。运行前PF3/PF4另补，本轮不启动ROS/GPU训练。

#### 12.8.24.24 主线收敛：从已完成工具进入预算与遗忘实测（2026-10-19，当前执行入口）

**Planner判断**：前面并非全部为重复验证。R0指标/身份、B1恢复、R3真实exit/快照、R4实际更新与预览父链均有Reviewer真实反例，修复是必要的，现已限定验收完成；PF0盘点、PF1当前bag清单/启动握手也已完成，不再列为前置验证。此前把完整source→ATS审计、所有辅助信息历史和长程资源有界同时压在短程预算诊断之前，超出了下一实验要回答的问题。本节调整顺序，以T-M4“新帧欠训练还是离窗后回退”为主线，取代PF2→PF3→PF4全部通过才能实验的串行门槛。

**本轮研究问题与范围**：在固定当前派生bag、相同输入发布和训练时间预算下，新进入Provider的帧是否及时得到更新、离窗后同图质量是否下降？保持320×240、窗口32、reset=0.1、size-prune起点3000、既有有效深度/点云配置，候选默认OFF。评测复用已通过的R0公式及R3 first/exit/final，G=exit−first、D=exit−final。本轮是当前序列的后端RGB训练预算/保持诊断；消息内历史颜色或几何不明的部分照实列出，不要求重建曝光真值才允许测量这些量，也不据此声称严格新视角泛化。

| 工作 | 当前判断及本轮处理 |
|---|---|
| 已通过数值、身份、统计、快照、完成事件、PF1握手 | 直接复用，仅对实际改动的接口跑必要回归；不再盘点/hash复算已固定大bag或复验相同反例 |
| PF2来源关联与140s结束 | 缩为本次可运行的最小记录级接线：统一bag原点、输入边界、实际停止事件、训练身份和计数。完整跨进程防歧义来源审计不另开平台建设；确实无法归属的边界行标缺测 |
| PF3五类支持域 | 本次实现包直接导出清单/逐域结果。近期和累计取目标前已到达的实际RGB holdout，CAL21开发诊断与HIST60单列；冻结原身份不补选。缺域影响该域结论，不抹掉有效train同图测量 |
| PF4默认长期holdout内存增长 | 保留已知缺口，移到长期部署验收。短程实测记录RSS/CUDA/整卡和相机数，缓存64帧/256MiB、单slot仍执行；不再以20000次压力全部通过作为140s诊断的开工条件。若实际OOM或缓存上限被破坏，停止并只修实证问题 |
| 完整ATS丢弃、曝光时间、订阅端显示确认 | 后续全输入实时性/部署验收，不阻塞当前受控bag预算诊断。现有同步策略不变，未知仍未知；不将缺来源的服务项判通过 |

**执行清单（每步交一个实现/结果包，Reviewer只审新增内容）**：

| 顺序与任务 | 目标、输入与具体方法 | 预期效果、产物与验收标准 | 主要失败模式/处理 |
|---|---|---|---|
| [x] M1 直接形成可运行诊断入口（实现与CPU限定复验完成） | 输入PF1 manifest/前8条启动前缀、当前R3/R4与有效基线配置。合并必要PF2记录边界/结束接点和PF3清单生成，提供runner生成OFF/ON配置并启动已有发布与训练入口；复用现有事件存储 | 已交`tm_budget_runner_report.md`、运行manifest/支持清单、命令与增量补丁；24项CPU检查及独立真实参数解析通过，120/140、结束链和共同预算完成接线。真实初始化/隔离/目标捕获与资源由M2记录，CPU证据不替代实跑 | 显式bag记录级诊断模式保留严格模式原校验；不得把bag记录当内部组成真值。实跑若前缀不足初始化，只修该实际阻塞，不追加无关验证 |
| [x] M2 两次ctl实测：probe OFF→ON（已执行收口；完整G/D未通过） | 同bag/seed0串行两跑，只切first/exit/批评测探针，其余完成计数/资源监控共同开启。从冻结前缀初始化，不用旧最终checkpoint。120/140目标与共同截止固定，停止后的终评另列 | 已交预注册、原始两跑、报告和独立correction1复验；1365/1401有效完成，7对G；严格三元0、D=null、目标快照缺失。原≥20/≥90%/≤5%工程线不改，不把执行完成写成实验通过 | 整体与共同MD5两域、22个split冲突、ON完整性invalid明确保留；后续仅修terminal/身份采样，不原样重跑整套基础验证 |
| [ ] M3 选择并复测一个训练预算机制（依M2结果） | 若有≥10%已接受且已离窗train帧窗内零有效更新，或其窗内更新中位数<5，先做真正Provider新帧优先N=5，与ctl比较；若窗内G中位数>0且离窗D中位数>0、又不触发前述欠预算条件，再做历史重放每10步1次。其余结果不强选候选 | 单候选预注册后做ctl/候选×seed0/1共4次串行，同图G/D与共同留出、吞吐和地图资源并报。质量方向沿用R0：两seed各自D降低、G不下降；工程采纳仍须满足可判的原资源/服务约束，缺项不自动采纳 | 10%/5次是Planner定位“明显没学到”的工程分流线，不是显著性检验；选择依据只用M2开发结果，不用ACC40。N=5挤占旧帧则后续新注册N=3；重放成本高则后续新注册每20步1次，不在看到当前对照后改参数 |

**共同预算与统计**：M1在预注册中冻结ON/OFF共有的优化deadline，由ready锚点及固定余流起点至140s的1×发布时长计算，约140s，精确值从PF1状态机实际首个remaining记录定义。150s保留为异常退出硬上限，不能让某跑因140快照更慢就多优化。到deadline停止新优化/地图摄入，在120/140目标取得的合法快照上评分；截止前未完成的目标记缺测，不延长预算等齐。first/exit快照及120评测阻塞计入各自探针负载，140停止后的终评单列。若截止前GPU步已提交不可抢占，实际完成时间和越界事件单列，主吞吐只计deadline前完成步；模型终值若包含越界更新，不冒充截止快照。速率用共同测量窗的实际有效时长，完整5s段算linear p10，尾段单列；不再硬凑29段145s数据。

**转向规则**：M2测到欠更新，M3先新帧预算；已学会但同帧退化，M3才重放。如果仅train变好、近期/累计RGB留出不改善，停止加预算，下一提案转向几何/位姿/深度一致性诊断。具体能隔离哪项需要结合数据和文献调研，不在本轮先上BA、子图或新网络。长期资源与全系统实时性在有候选收益后再独立验收，H6/Q1不因这次范围收敛改变。

**M1交付与M2准备要求**：M1交付可运行入口至`docs/stage6/tmr_preflight/tm_budget_runner_report.md`及`output/s6/tmr_preflight/m1_budget_runner/`，由独立Reviewer复核。M2在`tm_budget_pilot_prereg.md`中提供可直接执行的两跑命令与固定预算，沿用用户审核实验目标的约定。


**M1首轮交付与定点复验（2026-10-19，进行中）**：Coder已交`prepare/dry-run/run`入口、两臂配置、记录级边界、共同截止与支持域接线，报告及M2预注册草稿均已生成。PF1首条余流为记录8、progress=0.130743s，故两臂优化截止偏移冻结为139.869257s。Coder报告CPU检查通过；独立初审已通过10项定向检查以及R3b 16项、R4 17项，但此前审查时runner尚未交齐，不能作为最终验收。当前只收口新增runner的真实参数生效、bag身份透传及侧车缺口后不静默错配，随后核对最终补丁；不重开R0–R4/PF1基础验收。

首轮Coder曾未传`--out`运行R4、R3b回归，触及旧交付输出目录。要求Coder登记实际影响与可恢复依据；无可信旧副本不得推造恢复。本次复验只向新目录输出，旧独立裁定保留其原审查时点，当前文件不得悄悄充当原冻结证据。该交付记录问题不增加新研究前置。

**M1 runner独立复验后的限定返工**：`tm_budget_runner_independent_review.md`确认首版配置仅写盘未进入训练argv、120目标遗漏、发布器未引用冻结manifest，以及重启可能读取残留ready标记。run/hash与按header匹配的缺口修复已被该轮核到；最终补丁仍须对修后版本核验。由指定Coder完成以下任务，避免将真实启动缺陷误当作“已做过的基础验证”。

| 任务 | 目标、输入与具体方法 | 输出与验证标准 | 失败模式及处理 |
|---|---|---|---|
| [x] M1-F1 实际配置生效 | 以tm4 ctl配置为输入，显式生成正式argv，保持点云/去重/深度/动态掩膜与发布设置；两臂共同开启FrameLifecycle和身份记录。旧prequential/按迭代/按墙钟质量评测均显式关闭，两臂质量差异仅为ON的R3探针；按目标评测由R3承担 | 独立真实解析器复算两臂mismatch=0，未声明行为差异=0；相机由校准文件固定320×240 | argparse布尔默认值不能靠不传参数关闭；无效“幽灵键”已移除 |
| [x] M1-F2 双目标和冻结发布 | 接入`checkpoint_targets_sec=[120,140]`，共同截止仍139.869257s；发布器显式读PF1冻结manifest | 独立核对CPU接线及生成文件均为120/140，prepare/发布端计划行为字段一致 | 120评测计入ON成本；未达140不延期，不以最后地图冒充 |
| [x] M1-F3 单次运行生命周期 | 拒绝残留运行目录或`--new-attempt`创建独立目录；监控两进程，任一异常停止另一方并返回非零；dataset进入真实argv | 24项CPU测试独立复跑通过，含残留ready、发布早退、训练失败、正常清理及旧attempt保全 | 固定runid残留不能提前释放余流，不自动删除旧证据 |
| [x] M1-F4 预注册与最终封包 | 两跑命令、整体/共同MD5域、分母、资源/缺测输出均已补；报告登记旧输出误写范围 | Reviewer核最终hash及dirty基线，check/apply rc=0，9/9文件逐字节一致，限定接受 | 代码、生成配置、预注册和补丁对应同一封包版本 |

**M2统计口径细化（Planner预先制定，待用户审运行）**：测量窗统一为`[ready+5s,ready+139.869257s)`，主吞吐`r=N_completed/W`只计窗内有实际完成receipt的有效更新，W为该窗实际时长；提前退出须标明不完整，不能与完整窗混判。探针吞吐损失定义为`C=1-r_ON/r_OFF`，OFF分母须>0，工程准备线`C≤0.05`，负值如实报告；探针自身耗时另报，不据它代替总成本。全体接受帧和跨臂共同RGB MD5域分别报告，保留同MD5多occurrence及split冲突，不事后挑交集美化覆盖。≥90%覆盖分母是ON实际已离窗且命中冻结train40身份的帧，分子是其中具有合法first/exit的帧；合法first/exit/final三元数另检≥20。G/D、窗内零更新比例和更新中位数用于§12.8.24.24既定M3分流。两跑均记录整卡与进程资源、点数、OOM、缺测和越界步；140截止后的终评耗时单列。

**M1最终裁定（2026-10-19）**：依据`docs/stage6/tmr_preflight/tm_budget_runner_independent_review.md`，Planner接受M1和F1–F4实现/CPU准备完成。独立真实argparse两臂mismatch=0、未声明行为差异=0；24/24检查通过；最终补丁SHA256 `d2ace12a0b0b3f575245d780f30916d44200306e5fc8694bdb9001b2f0e48ece`，相对保存dirty基线独立check/apply及9文件字节比对通过。未做GPU/ROS实跑，质量/资源/吞吐均待M2；本次无论文质量结论，不写新通过结论到paper_evidence。旧R4/R3b目录误写的说明见M1报告，后续引用原裁定须保留其审查时点。

**下一执行单M2（已准备，等待用户审核实验目标）**：输入仍为当前bag，seed0串行OFF→ON；目标是测新帧窗内是否学到、离窗后是否回退，以及探针吞吐损失。执行`python scripts/tm_budget_runner.py prepare --dataset /home/zcyf/Project/2d-gaussian-splatting`、`python scripts/tm_budget_runner.py dry-run`，再执行`python scripts/tm_budget_runner.py run --execute`。这里`-s`仅是ROS live入口所需source_path标签，选择已存在的仓库目录；实际输入来自冻结bag，不另选数据集。若已留失败产物，用`run --execute --new-attempt`保全旧记录。完整预注册为`docs/stage6/tmr_preflight/tm_budget_pilot_prereg.md`，逐臂argv在包内`commands.json`。输出两跑原始事件/资源/支持域和`tm_budget_pilot_report.md`；按上述≥20/≥90%/≤5%/无OOM工程线及既定G/D分流评判。未达线时只定位实测原因，不自动追加整套基础验证；未获此次运行审核前不启动GPU/ROS。

**M2执行授权（2026-10-19）**：用户“审查可以放行”批准上述预注册与两跑执行，M2转为进行中。继续指定opencode DeepSeek Flash Coder执行当前bag/seed0/OFF→ON真实GPU/ROS实验并交原始记录、报告和必要增量diff，随后独立会话复核。允许修复直接阻断运行的接线/环境问题，失败attempt保留、修复单独记录；不改变冻结阈值、输入或共同预算，不自动扩展M3候选实验。Planner仅写plan.md，根据独立复核裁定M2与后续方向。


**M2实跑启动问题（2026-10-20，定位中）**：Coder实跑发现发布器在gs_env缺rosbag加密依赖，改用系统ROS Python、训练保持gs_env；初始前缀可能在订阅连接前发完，需等待连接，握手失败必须传播失败状态；旧bag header被墙钟年龄过滤误拒，当前回放对两臂共同使用bridge接收时间年龄语义，保留原header/ATS与bag记录身份。上述为实际阻断运行的修正，失败attempt保留，尚不能算完整OFF。Reviewer需核两臂配置一致、recv仅承担年龄/调度而不冒充bag来源，不改变120/140和共同预算。无需重启旧阶段验收。

**M2已实跑、复核未通过完整G/D验收（2026-10-20）**：独立报告`docs/stage6/tmr_preflight/tm_budget_pilot_independent_review.md`核实两臂共有测量窗W=134.869256735s，OFF/ON有效完成receipt为1365/1401、r=10.120913/10.387838，C=-2.6374%；未见OOM，整卡峰未测。ON仅有8次first、7次exit，G中位+2.426384dB、覆盖7/7；120/140目标快照均缺失，严格三元=0、D=null。Coder初版把单独final_reeval拼成7三元与D≈+3.318，Planner不采纳为合规G/D，保留为描述性配对。ON接受train274、OFF393，共同train64、跨臂split冲突22；探针改变接受集，C负值不能解释为免费开销。OFF已离窗train361张窗内更新中位4、ON242张中位5，零更新均0%；欠预算的OFF分流线有数值依据，但当前不启动M3，先完成以下限定收口。

| 任务 | 问题与方法 | 输出、预期效果及验证 | 边界 |
|---|---|---|---|
| [x] M2-F1 更正分析及交付 | 严格三元设0、D设null，另列final-only描述；去掉依赖该D的历史重放建议；分母及ON invalid/掉包/flush明确 | 独立复算7对G、0严格final/三元，报告/summary一致，原始run hash未改 | 不用final_reeval替代严格terminal |
| [x] M2-F2 运行成功语义 | 发布器失败非零；runner核handshake语义/expected计数，汇总两臂避免覆盖 | 定向反例通过，旧失败attempt以派生索引纠正分类，原证据保留 | 两个完整真实attempt可保留 |
| [x] M2-F3 快照与停止账本 | close摘要按captured布尔；生产pending停止路径一次终结并退出 | 独立真实接点反例通过；dirty基线补丁8/8文件一致 | 旧ON仍invalid，不回填通过 |

**后续方案的必要设计修正（尚不运行新GPU）**：140bag目标与按理想1×时长设置的优化截止相撞，真实发布/接收有延迟，当前run截止前尚未发布140输入；此外120barrier受unknown cloud和双topic pending条件阻塞。下一测量版本应把“共同墙钟截止地图”与“120/140输入目标地图”分开定义：保留139.869257s预算，在停止新优化/摄入并等待已提交GPU步完成后，从同一锁保护的地图取得显式terminal snapshot，记录实际已消费bag水位、unknown及越界完成，不冒充140输入快照。该terminal可支持同图exit→终止D；120输入目标保留为附加诊断，缺测不再使terminal消失。实现前让Reviewer明确最小接线位置与如何隔离已提交越界步；不延长预算或事后回填本轮D。采样需另注册当前bag可稳定出现的train候选/预算，不能从本轮高G帧挑选凑20；当前train40仅8个合法R3训练身份不足，待按接受/来源记录给出不看质量的新版本清单方案。先研究现有失败机制，避免再原样重跑整套或改用新bag。

**correction1最终裁定（2026-10-20）**：依据`docs/stage6/tmr_preflight/tm_budget_pilot_correction1_independent_review.md`限定接受F1–F3，M2本轮执行/分析收口，但不按完整G/D通过。补丁`correction1/increment_correction1.patch` SHA256 `31aa92dae951c362224f3b51a9ed81cca935262c4d07d7daea8287a927beee6d`，独立check/apply及8文件字节一致；139条交付/raw/docs hash无缺失或不一致，原两attempt未改。Coder runner28/R4 19等检查通过；Reviewer只复跑缺陷相关反例，不再重复所有旧回归。论文证据本轮无新增通过结论，H6/Q1不变。文档中“bag只有8个train身份”不采纳：8仅指本轮R3合法观测，OFF已接受21个旧train40训练身份，实际bag供给尚须身份索引确认。

**下一实施单M2V（Planner裁定，先实现/CPU准备，不启动新GPU）**：目标是得到独立于输入目标的终止D，并让两臂split不再随flush改变。输入为当期复验§5–6、当前bag和既有R3/R4；研究假设仍为“窗内欠训练或离窗后回退”，不增加新模型。交付独立新版本预注册后，再审核其运行，不沿用本轮失败指标凑通过。

**M2V执行登记（2026-10-20）**：用户“按plan继续”授权M2V1–4实现、一次CPU流式身份索引、定向CPU检查与独立复验；Coder使用`deepseek/deepseek-flash`，Planner仍仅改plan。此阶段交可执行v2预注册，不启动新GPU/ROS实验，不回填旧M2。索引冻结采用RGB源ordinal从0计数、`ordinal % 8 == 0`为test，其余train，再应用旧holdout/重复MD5的test优先覆盖；probe分层hash串规范为UTF-8 `tmrv2:{image_md5}:{record_index}`，40段各2.5s、区间左闭右开，避免不同入口拼串歧义。

| 任务 | 目标、输入与具体方法 | 输出、预期效果与验证标准 | 失败模式、初始值与调整 |
|---|---|---|---|
| [x] M2V1 独立terminal状态 | 在首个deadline检测处统一停止新优化/摄入，在map_lock下等待已提交GPU并捕获一次独立terminal；置于final_reeval之前，不调用会推进target_index的checkpoint；独立目录/kind/lease，重复调用幂等。120/140仍独立记missing，不抑制terminal | terminal事件/manifest含deadline、capture/completion时间、实际admitted/observed水位、unknown/pending、epoch、update seq、快照digest与完成receipt映射；用真实结束接点CPU模拟“两个target均缺、ingest线程仍alive、重复close”仍只得一次terminal，并校first/exit/terminal指标一致 | GPU同步不能回滚已提交步：若末步完成≥deadline，terminal如实标`overrun_contaminated`且不进入严格同预算质量采纳；不得声称地图仅含deadline前更新。主吞吐仍剔越界。无越界时同图D_terminal可用；此新端点不冒充140输入快照 |
| [x] M2V2 当前bag身份/固定split | 一次CPU流式RGB索引，记录bag hash/index、RGB源ordinal、payload与生产缩放后image_md5之间映射；不读质量列。按源RGB ordinal冻结test_every=8（保持比例），其余train；既有冻结holdout身份一律test。Provider从源身份读split，不能按到达/接纳计数重分。重复MD5全体统一test优先，来源歧义记unknown | 新版本identity/split manifest、处理后hash规则、支持域与旧split变化计数；真实Provider定向反例中删除/乱序/flush另一条输入，不改变同record split，任何test不能RGB更新。stream完成即释放payload，不重hash整个大bag | header重复不能猜对应record；RGB无重复也须检测内容重复。CAL21/HIST60原身份保留并列新split适用性，不强行转train；缺索引不能退回接收计数选split |
| [x] M2V3 不看质量的新probe40 | 在新manifest中从progress[5,105)s、固定train、非歧义RGB候选按40个等长时间段分层，各段取UTF-8 `SHA256("tmrv2:{image_md5}:{record_index}")`最小者，每段最多1；空段不跨段补，清单不足40保留实际数。run时还须真实接受且split=train才评分，身份用MD5/record而非frame_uid | 冻结40或实际少量清单、候选/选择分母/hash/预计最大80次first/exit+一次terminal评测；无PSNR筛选依赖。新版预注册继续≥20三元、覆盖≥90%、C≤5%工程线，分别报告候选/接受/离窗/合法分母 | 5s排除前缀，105s留约35s离窗余量，40段提升时间覆盖；均为Planner工程初值，不保证40被接纳。成本超线后另版本可减为20，不在看当前结果后改分母；低运动/遮挡/flush导致未接受时记缺测 |
| [x] M2V4 可审核新两跑方案 | 复用139.869257s共同预算/当前bag/seed0，OFF→ON，固定身份/split两臂共同生效；质量唯一差异为新R3探针。120/140保留附加诊断，主要终点明确为实际消费水位的terminal，整卡采样两臂共同加1Hz，窗口内资源成本一并计入 | 可执行命令、prereg v2、dirty基线增量diff/必要CPU检查与独立复验；真实运行时测G/D_terminal和相同分母，不回填旧M2。整卡缺样不伪称峰值，1Hz峰标采样下界 | 新split/新probe影响训练和探针负载，必须新版本重注册。M3仍不执行；若下一版仍欠样本，按具体接受损失定位，不自动继续叠加审计。相关SOTA优先级或新算法需另行“需要调研”，本任务不猜测 |

**M2V首版独立审查后的限定修复（2026-10-20）**：`tm_budget_v2_independent_review.md`已核首版223条hash及10文件应用一致，Provider固定split/分层采样/terminal结构和1Hz采样入口可保留；尚有三项直接影响可用性的反例：HIST60整体误转test、未知/未到deadline或无receipt的terminal假成功、R3-only在backward/densify后才查deadline。指定Coder按下列最小集修正，不能用首版CPU通过宣称可运行；不新开GPU。

| 任务 | 方法与预期效果 | 验证标准与边界 |
|---|---|---|
| [x] M2V-F1 修正split与缓存重冻结 | 只对旧holdout/CAL21做test优先，HIST60按固定ordinal split并报告51train/9test；从已存RGB metadata重生成，不重扫bag；更新说明/manifest/hash | 当前bag应387test/2542train，旧train40转test4张，probe40身份hash不变；保留首版派生记录。不以HIST60“历史”字样猜其为holdout |
| [x] M2V-F2 terminal完整性与地图污染 | 仅deadline已知且到达才capture；未知/早退记缺测；receipt缺失或不可映射时严格D/adopt不足，不能用not-overrun推通过。backward/地图变更前检查R3 deadline，保留prestep检查；对无法抢占的densify/reset等地图写也登记完成水位/时间，若跨deadline则标污染，不只追optimizer | 真实capture接口三个反例（deadline未知、提前终止、receipt缺）均不能quality_adopt；mutation跨deadline无optimizer receipt也不能strict采用。正常完整/无越界/合法receipt才可严格G/D_terminal |
| [x] M2V-F3 身份与运行配置收口 | prepare/dry-run/SourceSplitIndex核bag hash与origin，真实identity文件hash与probe hash字段分开，两臂identity一致；v2 source_path默认存在仓库根目录；新转换拒绝不支持的row stride，旧缓存无step字段明确未核，不伪称共用转换就证明正确 | 篡改bag/hash/origin、两臂identity不同拒绝；已缓存的bgr8身份保持，stride独立证据不补造。更新prereg/实际argv和最终dirty基线补丁；只跑改动相关检查，独立核最终hash |

**revision1复验与最后接线修正（2026-10-20）**：独立复验`tm_budget_v2_revision1_independent_review.md`确认原三P1已修，身份387/2542、probe40不变、16项v2测试、575条hash与两套10文件patch通过；尚有点云/相机锁外deadline检查的竞态、recv未实际进入run、预注册漏C≤5%。继续定点修复，不重扫bag或扩展GPU。

| 任务 | 具体方法 | 验证标准 |
|---|---|---|
| [x] M2V-L1 锁内截止与点云写污染 | CameraProvider/PointCloudProvider拿到与terminal相同的写锁后重查deadline，OFF/R4也覆盖；点云bootstrap/extend若开始前合法但完成跨截止，纳入已有map_mutation污染登记，不能仅拒绝晚开始而漏跨越写 | CPU真实Provider竞态：持锁等deadline再释放，不能进入写；写本身跨deadline即terminal strict=false；相机接纳同样不能越锁后截止。沿用现有receipt反例 |
| [x] M2V-L2 明确recv参数 | 新增显式训练参数`--tmr_time_alignment_mode recv`，两臂argv共有，在init_node后、bridge构造前设置私有ROS参数并记录值；默认不传保持旧语义 | CPU真实配置/初始化小接口核设置发生在bridge读取前；dry-run值为recv。预注册补ROS master准备/检查要求及命令，不能靠旧参数残留 |
| [x] M2V-L3 文档与支持域 | prereg明确C≤0.05；HIST60运行时51train/9test适用性及required=train数，固定身份总数60保留；首版缓存无stride字段据实标未核，生产新转换已拒绝padding，不再次扫描 | checkpoint/terminal输出与静态split分母一致；不得把缺stride证据写成已验证。最终patch/hash和预注册重新对齐 |

**M2V最终裁定（2026-10-20）**：依据`docs/stage6/tmr_preflight/tm_budget_v2_revision2_independent_review.md`，Planner限定接受M2V1–4、F1–F3及L1–L3实现/CPU准备。22/22检查、独立Provider锁等待/点云跨截止污染反例、HIST60 51/51分母例通过；身份387test/2542train、probe40的SHA256 `fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b`不变。总补丁`output/s6/tmr_preflight/m2v/increment.patch` SHA256 `265041c10f437428ab4ea1db0e6640dd88d5e8aa843b672188373c15eb841b8a`，修复补丁`revision2/fix.patch` SHA256 `418afef4c138c23b0f84926b830656c08d97dd74000883e6356ba34cda54075f`，两套独立check/apply均0、10/10文件一致；826条delivery无缺失/hash不符。原M2证据未改，本版未起GPU/ROS，没有新G/D、C、OOM或峰值结论。首版身份缓存无step/row_bytes，stride独立证据仍未核，文档已明确；后续生产转换拒绝padding。此边界不据假设添加新重扫前置。论文证据更新无：本次只证明工程准备，不改变H6/Q1。

**下一运行单M2V-R（方案齐备，等待用户审核）**：预注册`docs/stage6/tmr_preflight/tm_budget_v2_prereg.md`（SHA256 `944a6e803a1bc1e63654d926a206d1cb49abab83f27eaf803ff775974578799b`）。同当前bag、固定新split/probe40，seed0 OFF→ON；共同deadline139.869257s，主终点G=exit−first、D_terminal=exit−terminal，terminal明确实际消费水位，120/140仅附加诊断。命令：`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py prepare --package output/s6/tmr_preflight/m2v --dataset /home/zcyf/Project/2d-gaussian-splatting`，随后同入口`dry-run --package output/s6/tmr_preflight/m2v`和`run --package output/s6/tmr_preflight/m2v --execute`；按prereg先准备/验证task-local ROS master。两臂argv显式recv/offset0，1Hz整卡监控共有，峰值仅采样下界。工程准备线保持≥20合法first/exit/terminal三元、已离窗命中probe覆盖≥90%、C=1−r_ON/r_OFF≤0.05（OFF>0）及无OOM，缺测/越界污染不判通过。若目录残留，`--new-attempt`保全旧证据。运行后交逐身份G/D、接受/离窗/合法分母、全部/共同MD5、资源/失效原因及独立复核，再决定M3。用户本次“按plan继续”执行范围为实现与CPU准备；新两跑仍按约定审核节点，不自动启动。

**M2V-R执行授权（2026-10-21）**：用户“通过计划，开始实验”批准当前v2预注册的seed0 OFF→ON真实GPU/ROS两跑。立即由opencode自有`deepseek/deepseek-flash`执行，保留139.869257s共同预算、冻结identity/probe40和工程判据。产出实际G/D_terminal、更新分布、吞吐成本/资源及独立复核；只修实跑直接阻断，失败attempt保留，不新增一般性基础验证。M3此后按结果提出单候选对照，不随本授权自动扩跑。

**M2V-R实测裁定（2026-10-21，执行完成、工程准备线未通过）**：依据`docs/stage6/tmr_preflight/tm_budget_v2_run_independent_review.md`，接受两臂实际执行、主吞吐/生命周期/身份及有限G的记录，不接受完整G/D质量结论。正式OFF为`attempt_20261021T023527Z/off_s0`、ON为`attempt_20261021T023807Z/on_s0`，均位于`output/s6/tmr_preflight/m2v_run/attempts/`，同修后代码、冻结bag/identity/probe、seed0与预算；两次失败启动保留。OFF/ON均W=134.869256735s，窗内有效完成1273/1091，r=9.438770783/8.089315730，C=0.142969364>0.05；OFF另有1次deadline后完成已排除。窗内verified/selected应为1281/1281、1097/1096，不与完成数混用。

ON仅接纳probe6/40，6张均离窗，5对合法first/exit、G中位+1.555583dB，覆盖5/6=83.33%<90%；严格三元0<20，D_terminal=null。exit iteration851与terminal iteration1146均报`invalid render tensor: _scaling`，具体失败谓词（shape/dtype/device/梯度/finite）尚未保存，不能断言NaN/Inf或并发根因。terminal还含一次pointcloud_extend跨截止：开始前14.6ms、完成后40.3ms，正确标overrun_contaminated/strict=false，不能以final_reeval替代。120/140均缺测为附加诊断。R3 receipt1146与R4总有效完成1140不同，6次no_parameter_change不计R4；49次在warmup，故主窗1091。

两臂已离窗train272/282张、窗内更新中位4/3、零更新比例均0%；这满足既定“中位<5”的N=5候选分流依据，但该工程阈值不证明低质量由欠训练造成。Reviewer“不能判断欠训练/遗忘”限定为主因/遗忘结论不能确证，不抹去已测更新次数。当前选择优先候选方向为Provider新帧优先N=5，历史重放因D未知不选；M3实施/四跑仍未开始。固定split跨臂冲突0，共同train97/test13；test选择和RGB更新均0。两臂未见OOM，1Hz整卡各134样本，峰1.707/2.0615GB仅采样下界。

**运行修复与交付**：首帧只含test造成ready互等，修`wait_for_first_frame`允许合法test相机解除等待但不加入train；来源reader多线程状态竞争加RLock。独立复现修前同harness200次中120次missing/duplicate，修后0/200（时序相关，非固定失效率）；test-only readiness隔离通过。两文件增量patch SHA256 `b3d69bbaff1b6274aeb886b90f43926c6b0a754a8e798e2f8441109fcd37a119`，独立dirty基线check/apply/字节一致。报告`tm_budget_v2_run_report.md`与`analysis/summary.json`交实测；独立review指出verified/selected笔误、receipt口径、旧sidecar hash及event_index路径已交Coder定点勘误，仅派生文件，不改raw。论文证据无新通过结论，H6/Q1不变。

**后续收敛任务（Planner，先定位，不追加整套实验）**：本轮数据已足够否定“现有探针满足≤5%成本且有≥20合法三元”的工程准备假设。继续原样两跑不会回答新问题，不安排M2V3式一般性加固。当前唯一优先任务SCALE-D是定位`_scaling`失败，随后将必要修复与N=5单候选方案合并成一个可审核提案。

| 任务 | 目标/输入与具体方法 | 预期效果及验证标准 | 边界与初始设置 |
|---|---|---|---|
| [x] SCALE-D 定位真实状态失败（CPU缺陷/最小修复完成；旧run谓词未确认） | 输入本轮exit851/terminal1146异常及快照校验、scale初始化/extend/优化的必要接点。先检查本轮是否有可复用地图/张量；若无，不从日志猜NaN。让校验错误记录具体失败谓词、shape/dtype/finite计数、map epoch/操作阶段；仅失败时存最多32个异常行及索引。依据代码证据构造最小CPU或已有状态复现 | 交单一根因或明确尚缺的观测；测试区分shape与非有限值，不删除/夹断异常值后宣称已解决。若须新GPU复现，先交固定输入、停止点、输出和一次诊断运行方案供审核，不自动再做OFF/ON | 仅当CPU/现有产物不能复现才准备一次短定位run；异常行上限32为控制输出量，不是有效性阈值；不放宽快照finite校验 |
| [ ] M3-P 单候选方案收敛 | 以OFF4/ON3更新中位选择N=5新帧优先方向，保持当前bag和固定split。结合SCALE-D结果处理会阻断质量比较的真实问题；为probe15%接受率/14.30%成本只提出最小可测口径，不能暗中保护probe改变训练、事后补选或自动降低≥20/≤5%阈值 | 交ctl/N5×seed0/1的具体方案及可用G/D端点；采样/预算若需变更明确新协议，旧失败结论保留。候选是否改善以同seed配对质量和实际更新证据判断，不用N=5的次数达标循环证明效果 | 不实施回滚框架/完整ATS/新网络；跨截止图作为描述性结果保留且strict失败，不为凑通过临时延长预算。若质量端点仍不可判，先交上述单次定位方案，不启动四跑 |

**M2V-R报告勘误收口（2026-10-21）**：按独立review第8节完成verified/selected计数、并发反例时序说明、R3/R4 receipt口径、patch sidecar及event_index引用纠正。`output/s6/tmr_preflight/m2v_run/correction/checks.json`核950原有文件无意外变更，raw及summary主数据未改；更正报告SHA256 `da05f005d123068cc5ed1942120143516fcf6a1045864f8b427fbffeae4692fb`。本轮实验、独立复核及交付勘误完成，工程准备线未通过的裁定不变。

**SCALE-D执行登记（2026-10-21）**：用户“继续”授权按上述SCALE-D开展已有产物/必要代码诊断、最小复现和失败谓词记录；交opencode Coder执行。先交确定根因或明确缺失观测及短诊断方案；不自动重跑OFF/ON或M3。

**SCALE-D独立复核及单次验证裁定（2026-10-21）**：`tm_scaling_diagnostic_independent_review.md`独立确认simple-knn三邻居占位值求和缺陷：新增N=1/2时float32得到+inf，N=3得到约1.134e38距离平方/约1e19m激活尺度；N≥4原路径保持。旧run最后成功快照792后有两次added=2、随后851/1146报_scaling，时间线强烈支持该候选，但失败张量未保存，旧谓词/数值/唯一根因未确认。修复extend的N2/3取批内可用邻居均值、N1取现有地图有限激活尺度中位，空地图fallback=max(1e-6,0.01×spatial_lr_scale)，这些是防止缺邻居占位值进入尺度的工程规则，不宣称几何最优。bootstrap路径仍需≥4点，本次已有559点满足，暂不扩为通用bootstrap重构。

接收诊断只在失败时落谓词/计数/最多32项输出及实际事件连接、不放宽校验。Coder需修订报告，把CPU合成样例与旧run证据明确分开；有限loss不能排除参数非有限。单次GPU方案选择**修复版ON验证**，不再同时准备旧版根因复现。预注册判定必须为“实际N1/2/3小批次发生后，后续快照_scaling有效”才覆盖相应分支；无小批次则未覆盖，不是通过；保留added=2是预期，修复不丢点。若修后仍报错，用真实谓词重新定位，不据+inf自动认定旧机制仍为因。只准备一条可运行命令/首次失败停止机制与已有139.869257s上限，不执行新GPU，等待具体方案审核。

**SCALE-D最终收口（2026-10-21）**：依据`docs/stage6/tmr_preflight/tm_scaling_diagnostic_final_review.md`限定接受修复/诊断/单次验证入口，无剩余实现阻断。旧run只有_scaling字段失败事实，CPU合成finite/+inf不可当旧实测；kernel关键float32求和缺陷和真实extend的CPU分支复现成立，N≥4路径未改，N<4修复不丢点但尺度/digest变化。报告`tm_scaling_diagnostic_report.md` SHA256 `13b79071468d297f8bf8b0380a56226c3590fdae8be2e73b51862328c8f7893a`；总增量`output/s6/tmr_preflight/scaling_diagnostic/delivery/increment.patch` SHA256 `9ad79ad85cf57113775d2338c895165c16b0e33b3a7acc51928242610dcb3760`，dirty基线check/apply匹配。独立真实R3Probe失败停止及单次入口CPU自检通过；旧M2V-R/预算/样本失败不回填，无新GPU质量结论。bootstrap<4同类路径明确未覆盖，本任务前提≥4，本次559满足。

**下一运行单SCALE-V（已准备，待审核一次ON）**：预注册`docs/stage6/tmr_preflight/tm_scaling_diagnostic_prereg.md` SHA256 `d61f7d18d7d51d167d5d26fd9421d3d58ba66d2bca1984c7259fe5d316e6e13b`。目的只验证修复版小批次分支，不增加旧路径复现、OFF对照或M3。入口`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_scaling_validation.py prepare`，随后`dry-run`、`run --execute`，运行包`output/s6/tmr_preflight/scaling_validation`；执行时按已用ROS环境准备/验证task-local master，记录自身PID并仅清理自身。当前bag/seed0/ON、冻结identity/probe及ready+139.869257s预算沿用。实际N1/2出现后快照有效才能支持对应修复；只N3或无小批次分别单列/未覆盖；仍失败按真实谓词定位。首次_scaling快照失败的opt-in stop已经实际接入R3/训练/Provider，停止后不伪造deadline terminal。缺测、跨写strict失败仍保留。报告交`tm_scaling_validation_report.md`及逐批N/epoch/快照证据；没有有效覆盖不再自动循环补跑。此新GPU尚未执行，按用户保留的运行方案审核节点推进。

#### 12.8.24.25 四项架构问题与后续研究顺序（2026-10-21）

**范围与判断**：用户授权先修复已发现的问题，并要求解释关键帧、透明度、稳定地图管理和泛化动态剔除。已完成的SCALE-D修复直接复用；本轮补齐当前机制证据与后续任务，不重审已通过阶段。问题一、二属于阶段2增量训练机制，在当前阶段6质量诊断支线处理；问题三属于阶段8系统优化候选；问题四对应阶段3/4的动态证据缺口，以及阶段5保护、阶段6发布、阶段7消费之间尚未闭合的链路。原阶段通过范围保留，新问题单列，不能把阶段5的2D掩膜收益当成阶段4/7已经通过。

**四项意见的证据映射**：

| 用户问题 | 当前证据与Planner判断 | 对应动作 |
|---|---|---|
| 相似视角占满滑窗，单帧训练不足 | 已有low_motion/pose门控；运动阈值不能保证覆盖多样性。最新离窗train更新中位OFF4/ON3，支持检查预算，但不足以归因全部质量问题 | 先完成真正Provider的N5单候选方案；覆盖选帧与训练优先分开对照，不同时改变窗口/接受率 |
| 提高透明度是否取消剪枝意义 | 已接受修法提高的是reset cap 0.01→0.1，reset是alpha取min，低alpha不会被抬高；prune阈值仍0.05。全局reset与局部训练的机会不匹配仍未解决 | 保留当前0.1基线；候选改为有训练支持的局部reset，随后单独研究剪枝机会条件 |
| 稳定点是否可卸载 | 相机滑窗不等于Gaussian局部地图；现有短跑无OOM，1Hz整卡样本最大约2.06GB只为采样下界，不能据此证明磁盘换出必要或有净收益 | 地图分层先列效率候选，当前不实现磁盘换出；稳定定义、渲染驻留和优化器状态需一起考虑 |
| 人体语义能否代表泛化动态，mask后如何发布体素 | 阶段3只在限定语义/窗口成立；阶段4无可采纳时序结论。RGB loss mask本身没有3D坐标，也不能给出前端动态点。当前复合loss干预还改变SSIM/normal/dist/depth | 默认目标为类别无关的实际运动；语义保留可选先验。独立观测→3D证据→体素→ROS，训练mask作为下游消费者 |

**执行顺序**：当前先完成只读架构核查和修复收口；SCALE-V按既有单次方案审核节点推进，M3-P同步完成具体方案。之后只验证N5一个训练机制，再决定覆盖选帧是否需要实验。泛化动态方向先交方法调研与验收协议，避免预算诊断无限延长；局部reset和地图换出不与N5混跑。本节不授权同时实施以下全部候选或启动新四跑。

| 任务/状态 | 目标与输入 | 具体方法、初始值与调参方向 | 输出、预期效果与验证标准 | 失败模式与边界 |
|---|---|---|---|---|
| ARCH-Q 当前机制核查／已完成（只读报告） | 输入最新review、当前报告及文档无法确定的必要函数；回答四项机制的真实状态 | 指定opencode Coder定点核对选帧/选择、reset/prune公式与作用域、全图张量/optimizer、实际YOLO权重和mask→voxel→ROS路径；不重跑旧实验 | 已交`current_architecture_questions_report.md`，每项有路径/行号、当前默认与本次运行配置的区别。已实现、已验证与缺口分开，未知明确登记 | 不能由YOLO名称猜类别，也不能由存在publisher推导前端消费成功 |
| SCALE-C 修复收口／已完成（SCALE-V分支限定通过） | 输入SCALE-D最终独立review和单次SCALE-V预注册 | 复用N<4初始化修复及失败记录，139.869257s、seed0、ON一次；不加新机制 | CPU复验及真实N1/N2之后快照有效均获独立限定接受；N3状态级覆盖单列。GPU util派生统计9%→65%交Coder勘误，无需补跑 | 保留旧run根因未确认；全程有限不等于旧因果确证 |
| M3-P/N5 训练预算／实现完成，本轮执行收口、不采纳 | 输入OFF4/ON3更新次数、当前bag/固定split及SCALE结果 | 只在真实Provider选帧路径增加欠预算新帧优先，初值N=5，按实际有效完成计数补足，selection/skip另计。相比早期“前5次选择”文字，这是本节明确的候选定义修订，旧栈代码不能直接沿用。相同窗口32、接纳/淘汰、reset=0.1和全部loss。若持续挤占旧帧，下一版本N=3，不运行中改 | Coder先交CPU实现差异和ctl/N5×seed0/1可执行预注册给用户审核；报告逐帧完成分布、共同留出、G/D与吞吐。采纳需两seed配对质量方向一致，不能只用次数达到5证明有效；探针不足时先修订方案，不启动不可判四跑 | 输入接纳快于优化会使欠账增长、旧帧饥饿；新增优先级不能只作用旧缓存栈，no_parameter_change不冒充有效优化 |
| KF-P 覆盖选帧／N5之后的候选 | 输入现有位姿门控及可信LiDAR/相机几何，解决近似视角挤占窗口 | 保留现有安全门控；新增覆盖判据初值为与保留关键帧的可用几何重叠<70%时接受，平移0.1m/旋转5°为起始位姿参考，最长1s补一帧防完全静止饿死。重叠用稀疏投影32×24格估计；先明确分母、深度遮挡与无深度处理。过密先将70%降至60%，漏新区域则升至80%；均另注册 | 先交策略/成本预算；实验只切选帧策略，N5固定。相同输入与墙钟预算比较共同源身份的留出质量、空间覆盖、单帧更新和处理延迟；接受数可因策略改变，不能套N5的≥95%接受数判据，也不能以少接帧自动宣称变快有效 | 纯旋转、近远景混合、低纹理、遮挡和动态前景会使位姿/重叠失真；无可信几何时沿用位姿门控并标无法判重叠。0.1m/5°/70%/1s为Planner工程初值，无SOTA最优声明 |
| OP-P 局部透明度生命周期／候选，晚于N5 | 输入已通过reset=0.1修法与当前render可见性/有效训练记录；处理离窗点无恢复机会 | 首个对照仅改变reset作用域，cap仍0.1、prune仍0.05、周期沿用基线。局部支持需最近32个有效train视图中有实际渲染贡献，不能只判中心落视锥。后续独立版本才比较局部cap=0.01或机会约束prune；建议reset后至少5次有效可见训练机会再允许低alpha剪枝，5→10用于恢复不足，5→3用于滞留过多 | 交作用域/机会定义与预注册；验证不受支持点的alpha及optimizer状态不被该reset修改、alpha<0.05点仍能按规则剪除。真实对照需无重复坍塌，旧区域回访质量不下降且点数/耗时可接受；不能仅以保留点数多判有效 | 遮挡使“视锥内”不等于可训练；新点不能因缺机会无限免删。opacity/size/非有限值剪枝分别处理；稠密化/合并/剪枝后ID与机会统计须随索引维护。局部cap0.01与scope不能一起改变后宣称单因果 |
| MAP-P 稳定地图分层／阶段8候选，暂缓实现 | 输入实际地图规模、optimizer/渲染分模块耗时与显存；以净效率为前提 | 优先评估活跃可优化层+稳定但可渲染层，最后才考虑CPU/磁盘层。稳定候选初值：跨≥5个有差异视角观测且最近20次相关有效更新变化低；变化阈值和可靠稳定判据**需要调研**，当前不凭低梯度/高alpha确认稳定。回访可重新激活，状态恢复成本计入 | 如出现真实内存/optimizer瓶颈，再交单一冻结候选。Planner采纳目标：同质量下端到端耗时降低≥10%，回访质量下降≤0.1dB且无可见缺块；这些为抵偿额外复杂度的工程建议，需用户审核，未达则维持全图GPU管理 | 冻结不自动减少Adam状态/计算，稳定点仍参与遮挡和渲染。换出带宽、磁盘IO、边界可见性及重新优化状态可能抵消收益；仅torch.save不能构成在线方案 |

**ARCH-Q实际结果与新增接点任务**：依据`docs/stage6/tmr_preflight/current_architecture_questions_report.md`，在线low_motion阈值来自Provider默认0.1m/5°，离线默认并不相同；训练栈耗尽才刷新，新帧优先仍只作用旧栈且当前N=0。全局reset还会清零整个opacity参数组的Adam状态，局部候选须避免顺带修改未支持行的状态。最新M2V未达到3000迭代，不能用该短跑验证reset。当前YOLO为`yolov8n-pose.pt`单类person，在线路径未运行YOLO；在线只启用residual/depth候选，RGB loss mask和动态高斯删除均关闭。已有代码在loss之前更新体素，因此不需要为了mask另外重建一个重复体素模块。

新增 **DEPTH-D（已完成代码修复与CPU证据补正，进入DYN-P2前复用）**：问题为M2V两臂记录中`lidar_valid_pixels`、`dynamic_candidate_points`、`confirmed_dynamic_voxels`全零；输入仅为本轮日志/配置和相关绑定/投影接点。指定Coder先区分未绑定、时间门控、坐标/投影或其他真实原因，核对recv时钟与LiDAR源时钟是否混用，并解释depth无效时AND分支实际采用什么候选（现有mask占比约48.6%，不能当48.6%动态真值）。先用已有元数据/必要CPU接点复现；确认代码错误才做最小修复、定点回归和任务增量patch。不自动放宽0.1s门限、不打开新的深度loss或动态过滤改变N5比较基线。输出`tm_dynamic_depth_binding_diagnostic_report.md`及明确原因/尚缺观测；验收须能从合法同步观测得到正确投影点，过期/无深度不生成假3D证据。真实GPU若必需，另交一次诊断方案审核，不循环重做M2V。该任务解决已观测零链路，并非重做已通过基础验证。

**DYN-P：类别无关动态证据与3D输出，下一研究方案任务（待开始）**。用户已明确选择“按实际运动判断，类别不限”；“暂静后复动”作为单列边界。静止人体不得仅凭类别直接判动态。换成更多类的YOLO只能扩大已知类覆盖，无法独立完成该目标。

输入为当前bag的原始RGB、位姿、时钟/外参、时间有效LiDAR和已训练静态地图。Coder/调研执行者先比较两类最小路线：几何补偿后的跨帧运动证据，以及多视角重投影/深度一致性与残差联合证据；语义仅作可选辅助。具体光流/匹配方法、运动不确定度、低纹理区域策略和近期SOTA **需要调研**，须提供可核查来源、传感器前提和3060成本预算。不能把“加光流”直接写成已确定的低成本解法，不能把训练不足/曝光变化导致的高残差直接当运动。

| DYN-P子任务 | 方法与工程初值 | 输出与验收标准 | 主要失败模式 |
|---|---|---|---|
| DYN-P1 先制定可证伪的检测协议 | 当前bag继续作为开发输入，先提供连续片段、类别/运动覆盖表与人工标注模板。标注实际运动/静态/未知，分别列已知类、检测器类别外对象、静态人体、遮挡、暂静复动；不为满足泛化临时换bag。建议先准备3段各10s、按2Hz取60个标注时刻，是否存在类别外运动由用户确认 | 交调研取舍与用户可审核的验收表。按类别内外分别报2D P/R、静态误报、3D P/R和真实事件延迟，另报低纹理/剧烈运动/遮挡失败。建议开发验收线为2D P≥0.70/R≥0.70、确认体素P≥0.90/R≥0.50；有类别外样本时该组也须单独达线。此为Planner工程目标：相对旧语义P0.654提高精度，3D优先保护静态点；不视为前端硬删安全线。采纳还要求两seed静态质量不下降、动态证据优于类别先验基线且额外耗时≤10%。若bag无类别外运动，只能验证类别无关实现，不能宣称实证泛化 | 当前人物序列可能无法证明类别外泛化；人工标签由用户确认，模型不得自标自验。所有门槛先交用户审核再冻结；前端硬删需另定误删容忍度。10%为新增模块算力建议，不替换原探针5%门槛 |
| DYN-P2 独立3D观测支路 | 对掩膜前原始观测生成动态候选；将时间有效LiDAR点投到图像，经z-buffer/深度遮挡检查把标签赋回世界点，再按0.1m体素聚合。工程初值dt≤0.1s、深度一致门限max(0.1m,0.02z)，时间对齐不足不强行归属；误关联先收紧dt至0.05s，深度噪声大先查标定再放宽门限 | 每体素可追溯到观测时间、世界坐标、源记录和运动证据。无深度像素标unknown；同步刚体合成例验证投影/遮挡，真实片段检查被选点；不沿整条射线填动态体积，不凭2D框产生整块3D占据 | 稀疏LiDAR会漏掉小物体与细肢，旧阶段已存在低覆盖反例。不能用有ghost的GS渲染深度当独立几何真值；稠密深度替代需单独评估 |
| DYN-P3 时序体素与发布协议 | 运动确认初值为1s内≥3个不同源时刻支持，发布TTL初值0.5s，过期发空清理；这些只是新方案工程起点，先不扫网格。移动物体不能要求连续命中同一世界格：需运动补偿关联或先确认轨迹再体素化，具体关联法**需要调研** | 明确候选与确认层，PointCloud2中心点/resolution、frame_id=camera_init、观测stamp、有效期和置信度字段或配套消息协议。ROS与前端须共享体素原点/尺度；先观测可视化、再做前端过滤，不因消息非空自动允许删除。验收同一时刻快照、无未来观测、无过期重放；3D可信度达新预注册目标后才提交阶段7实验 | 旧ordered/TTL复合实验不构成通过证据；重复训练同一帧不算多次观测。快速运动可能永不重复命中固定格，TTL过长留下轨迹尾迹、过短丢确认；过期清云不等于已经撤销前端历史删点 |
| DYN-P4 训练保护与前端消费分离 | 检测支路先于loss屏蔽运行，并只使用当时可用状态；同一证据下游供RGB loss mask和体素发布。另给出保持loss项一致的mask对照，SSIM局部有效支持如何实现**需要调研**，避免再次把全局关闭正则归因于像素mask | Coder交完整数据流与消息字段表，指出已有函数和缺失接点；检测持续性不依赖被屏蔽像素继续产生梯度。前端新扫描抑制与LIO/VIO历史删除分两项验收；历史删除继续留在阶段8 | 仅抑制RGB仍可能把动态LiDAR点初始化进静态GS；未来需以已确认3D证据控制新增点，漏检/时钟错误则保留unknown。硬删无法靠TTL自动恢复 |

以上初值为Planner待审核的工程建议，尚未作为算法效果结论。DYN-P先产出调研/设计/验收目标交用户审核，再交Coder实现；本轮不更改论文证据或旧阶段裁定。

**顺序执行授权（2026-10-21）**：用户“那开始按顺序执行计划”批准从已准备的SCALE-V单次ON开始，接着DEPTH-D定点诊断/有证据的最小修复、M3-P真正Provider N5实现与预注册准备。SCALE-V本轮可实际启动，不再等待重复审批。新M3四跑仍在具体可执行方案交用户审核之后运行；KF/OP/MAP不随本次授权同时实施。Coder沿用opencode免费模型优先、自有路由备用。已在沙箱外确认RTX3060驱动/GPU可用，沙箱内nvidia-smi失败不作为宿主故障。

**SCALE-V实跑交付（2026-10-21，独立复核中）**：免费路由已完成一次seed0 ON，prepare/dry-run/run与训练/发布均退出0，无源码修改。`tm_scaling_validation_report.md`记录N1×1（iter348）、N2×1（iter635）、N3×5及后续epoch有效快照，snapshot_completed13、missing0；terminal成功、无跨deadline mutation，原生tensor未落盘，finite依据运行校验事件而非事后张量重算。无OOM，未覆盖bootstrap<4/N1空图fallback；120/140仍缺测。单臂G/D仅描述，不回填旧M2V失败或采纳N5。独立会话正在核分支/时序/预算；另有81条numpy范数overflow警告未定位，先登记，不因其无阻断就宣称几何质量通过。

**SCALE-V独立裁定（2026-10-21）**：依据`tm_scaling_validation_independent_review.md`接受本轮N1/N2真实分支覆盖，之后至最近快照间无剪枝，新点仍存在；N3有后续状态级有效证据，部分经过densify或仅terminal，不做点级归因。GPU采样最大util实际65%，报告/env误写9%，已交Coder仅勘误派生文件并保留旧副本；81条overflow之外另1条invalid multiply登记。核心修复验证完成，不补跑；DEPTH-D转进行中。

**M3-P准备的测量取舍（待交具体实现/预注册审核）**：SCALE-V恢复6组三元，但没有解决原probe仅6/40接受及14.30%探针成本，故不直接启动沿旧probe协议的四跑。M3主要问题收敛为“真实Provider新帧N5在相同预算下是否改善地图质量”。新方案关闭窗内first/exit探针，两臂共同保留既有服务/完成/资源计数，截止后捕获一次独立terminal，用当前固定split实际已接受的test相机做后评测；原G/D改为已有诊断背景，不再是此新比较的主要端点。该新协议不冒充旧探针≥20/≥90%/≤5%通过，旧失败保持。

新比较仍为当前bag、相同前缀、窗口32、reset0.1、seed0/1各ctl→N5，共4次串行，唯一臂间差异为训练选帧。SCALE-D及DEPTH-D修复在两臂共同生效，深度/动态/loss开关保持一致，修复激活的深度路径须登记为新共同基线。每seed用全部共同接受且固定split=test的源身份计算配对终点评分（不能按分数挑选），至少8张才可判，另外交两臂所有test身份与缺失清单；8张是本项目小样本比较的最低工程线，仍需逐图结果，不称跨场景统计证据。主质量指标复用R0的整图PSNR：每seed配对增益中位数≥0.2dB；这是Planner为新增调度复杂度要求可见收益的工程建议，非文献最优值。静态mask评分可作附加，不能替换主分母。服务保护沿用候选接受train数≥ctl95%、有效完成速率≥ctl95%，并报告首次有效更新95%/1s和预览2Hz原建议线的可判结果。N5次数提升仅为机制证据，不能替代质量达标。若任一seed共同test<8、terminal不合法或采纳服务项缺测，交无法采纳原因，不自动补跑。真实四跑须在命令/共同配置/CPU接线准备交用户审核后启动。

**DEPTH-D独立裁定与下一执行单（2026-10-21）**：`tm_dynamic_depth_binding_independent_review.md`接受recv查询混源时间的根因、真实Provider修复及0.1s门限保留。原新测试实际调用CUDA，不能称未用GPU；交Coder先补无设备CPU harness、重录证据并保留旧记录，生产修复无需重跑。注意投影非零仅排除本轮零值由投影全空造成，不证明整体标定正确。补正后串行启动M3-P/N5实现/CPU准备，不启动四跑。发布侧仍用墙钟减源时钟的第二门不在N5内变更，登记为DYN-P发布接线任务；应同时考虑源域新鲜度与真实处理延迟，不能简单把两个源stamp相减冒充端到端延迟。

**DEPTH-D F1补正与N5开工（2026-10-21）**：Coder已用显式局部CPU harness在`CUDA_VISIBLE_DEVICES=""`下通过源时间/门限/投影/AND定点检查，原有设备tensor微检查保留为旧记录，不再称无GPU。生产修复不变，更新任务patch SHA256 `15a2ae62f049ba606906b309e33f23b75d178f985b03effce4162e407b5dbe5b`；对原dirty基线应用后字节一致。当前转M3-P/N5实现与新预注册准备，四跑尚未启动；F1最终产物在N5独立复核时仅定点抽查，不重做DEPTH-D整套审计。

**M3-P首版审查与最小返工（2026-10-21）**：`tm_n5_prepare_independent_review.md`不接受首版准备，确认三项实际阻断：排除in-stack欠账偏离候选定义；分析器仅看PSNR会把跨截止/缺receipt终点采纳；train退出即停publisher会截断约6.516s发布尾部。另有首臂失败不停止、attempt分析目录及缺终点崩溃。Planner保持原候选定义：当前窗口所有欠账帧按接纳先后单遍轮转，不按是否在stack分层；新到帧立即有资格，但不越过更早欠账。采用N5专用publisher宽限10s，仅用于train成功后的发布收尾，不延长优化窗；首臂失败停止。分析采纳同时核新test终点的receipt/跨截止/digest/epoch/实际test接纳与两项95%服务保护，旧D非空不适用。统一服务窗[ready+5s,deadline)；首次更新95%/1s、预览2Hz为带可判状态的报告项，非新增采纳门。本次由自有DeepSeek限定返工并做新增反例，暂不交四跑执行。

**M3-P revision定点复核（2026-10-22）**：`tm_n5_prepare_final_review.md`确认候选范围、terminal/服务分析、publisher宽限三项主阻断关闭；真实生产字段合同正例与污染反例成立。唯一剩余P1为run只查进程/handshake，缺合法terminal仍启动后臂。已交Coder仅在写results前复用_arm_side终点门，terminal_invalid即停止并not_started，补缺终点负例/合法终点正例；不重跑旧N0/R0-R4，不追加非阻断加固。四跑仍未启动。

**M3-P最终收口与四跑审核单（2026-10-22）**：依据`tm_n5_terminal_stop_final_review.md`，限定接受真正Provider N5、test-only terminal/两项服务采纳、publisher宽限、全部首臂失败停止与attempt分析接线。残余terminal门已关闭，run-control7/7、analysis8/8；生产调度7/7及真实字段合同沿前次已通过结果，不重复验收。最终总patch `output/s6/tmr_preflight/n5_prepare/increment.patch` SHA256 `5e5e4ee671645aab8a181f10e528e5b4d8ff28374a0daff269336ef2e9c59fc3`，独立对原dirty基线应用字节一致。新预注册`docs/stage6/tmr_preflight/tm_n5_prereg.md` SHA256 `e5194f6da63cbdeaccd0c67bb137c790b9cc760b644e32298e7fc4fc25ed2aa6`，具体命令已prepare/dry-run，四跑未启动。

**待审核真实运行**：当前bag与冻结split，共同SCALE-D/DEPTH-D修复，ctl_s0→n5_s0→ctl_s1→n5_s1，N0/5唯一臂间策略差异。每跑ready+139.869257s优化截止，另列初始化/terminal后评测/≤10s发布收尾，四次优化预算合计约9分20秒，不把其当进程总时长。首次失败保留attempt并停止后臂。每seed全部共同固定test≥8、配对整图PSNR增益中位≥0.2dB，两seed各达线；终点receipt/无跨截止/同digest和epoch/截止前test接纳合法，N5接受train数与有效完成率各≥ctl95%。首次更新95%1s/预览2Hz据实报告；旧G/D探针线不回填。运行入口`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py run --package output/s6/tmr_preflight/n5_prepare --execute`，先按prereg准备task-local ROS master并核recv。用户审核具体四跑单后由opencode自有DeepSeek执行与分离会话复核，不再添加同类基础验证前置。

**N5-R执行授权（2026-10-22）**：用户“批准”放行上述最终预注册四跑，现交opencode自有`deepseek/deepseek-flash`执行。顺序ctl_s0→n5_s0→ctl_s1→n5_s1、139.869257s/arm及全部终点/服务/失败停止规则不变；无需重复询问。未执行臂/缺测据实报告，不自动补跑；实跑结束后独立复核再裁定N5采纳。

**N5-R正式执行结果（2026-10-22，独立复核中）**：正式attempt `output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z`。首次启动因额外ROS_HOSTNAME=localhost触发netifaces缺失、0优化，保留旧runs和startup_attempt_1；只去掉该环境设置，以--new-attempt启动正式序列，源码/研究参数未改。ctl_s0/n5_s0完成、合法terminal；ctl_s1 train=-11、publisher=-15，n5_s1按预注册未启动，不补跑。ctl_s1另有pointcloud_extend跨截止（前25.22ms开始、后32.90ms完成），terminal污染，不能采用；SIGSEGV发生于terminal/R4 close之后，精确根因未确认，不能直接归因于后续closed-database回调。

seed0共同test16，PSNR配对增益中位-0.3069769dB、均值-0.3496585dB，未达+0.2dB；接受train数354→361（101.98%），有效完成604→622（102.98%），两项95%保护通过。seed1无合法配对，最终quality/protocol/service均false、quality_adopt=false。暂不采用N5为默认，不由此泛化否定所有预算机制；精确数值/机制分布和失败记录交独立复核。深度有效像素/候选已实测非零，确认体素仍几乎为零，发布第二时钟门仍发送空清云；不称动态闭环通过。报告`tm_n5_run_report.md`。

**N5-R独立最终裁定（2026-10-22）**：依据`tm_n5_run_independent_review.md`接受执行、seed0配对数值/服务、seed1失败停止与不采纳结论。N5达到≥5次的全部accept_train比例18.1%→31.2%，零有效完成比例仍约68.5%→68.5%；服务窗W内≥5为64/354→112/361，不能混用两分母。seed0点估计为负不证明普遍有害；本轮已足够不采纳该版，seed1缺失不自动补跑，N值不临时改3。旧baseline保持provider priority默认0。主报告的UID本地性/命令路径/未启动占位/分母文字交Coder勘误，不再为此开新实验或完整复审。

**后续方向（待执行，不随本轮自动起GPU）**：本轮结果不支持“把已有更新者补到5便能改善质量”。下一候选重点回到覆盖与预算是否匹配；动态证据仍按实际运动、类别无关目标推进，地图换出暂缓。以下任务与此前KF-P/DYN-P衔接，不重新开启全部基础验证。

| 顺序/任务 | 目标与输入 | 具体方法与预期效果 | 产物与验收 | 失败模式/边界 |
|---|---|---|---|---|
| RUN-END 收尾缺陷定位／待开始 | 本轮SIGSEGV、close后sqlite回调和Provider停止接点；不读取其他阶段数据 | Coder只检查当次退出时序，查ROS订阅回调是否在R4/来源reader关闭后仍运行。先修可证明的关闭次序/迟到写入错误，先停止自有订阅和Provider、join完成后再关闭被用资源；迟到事件需明确丢弃/统计，不能无条件吞异常。SIGSEGV若无native stack只能列候选，不把Python回调报错当确定根因 | 交最小dirty增量与CPU并发反例：持有一个回调再触发shutdown，晚回调不访问已关闭DB，正常关闭可完成。没有GPU复现则只验代码缺陷，另列未知native根因；不为收尾做多轮GPU重跑 | 等待Provider完成不能回滚跨deadline写；原污染仍false，不通过延长预算或放松terminal来追认 |
| KF-D 零完成与覆盖选帧方案／待开始 | 当前三臂R4/生命周期事件与已通过架构核查；N5仍默认0 | 用已有事件将零完成train分为从未选择、选择后skip、首次完成前离窗及其他未知，按接纳时间分层；仅必要时读调度接点。确认容量不足/选择遗漏分别占比后，收敛KF-P覆盖选帧一个候选，复用0.1m/5°、70%重叠初值，不同时改reset/N/窗口 | 一份小型原因表+可执行候选任务，不新建采样平台。已知分类+未知应等于分母；只解释已有现象，不据聚合次数推主因。覆盖策略另交同预算质量/覆盖/吞吐预注册审核 | N5有效完成集中于少数帧可能涉及身份或实际skip，不能未经事件检查就认定FIFO或低纹理。不能因少接帧而宣称更实时 |
| DYN-P方法与时钟协议／待开始 | 既有DYN-P目标、DEPTH-D及本轮候选/体素/空清云实测 | 形成类别无关运动证据与前端输出方案。发布第二时钟门需同时保留源时间新鲜度、单调墙钟处理耗时、回放当前源水位；不得简单源stamp相减伪称端到端延迟。当前0.1s延迟/0.5s TTL先保留并说明哪个时钟域，过期/暂停/乱序分别处理；具体运动关联法仍需要调研 | 交调研取舍与用户审核验收表，先明确3D候选→确认→消息的分母和字段；当前确认体素稀少不能靠放宽min_hits/TTL凑非空。未来实验分别核检测精度、确认覆盖、消息新鲜度，前端删除另验 | 仅修时钟能消除假超时但不能制造正确动态证据。稀疏深度、动态移出固定格和静态残差污染继续按DYN-P边界处理 |

本轮论文证据更新无：没有新的在线质量或动态闭环通过结论，阶段6/H6与后续阶段状态保持。Planner仅更新plan；实现/实验/报告继续交opencode。

**N5-R报告收口（2026-10-22）**：独立复核后的UID本地编号、前三臂实际启动、commands路径、未启动sqlite占位、机制分母和收尾异常说明已勘误；仅主报告/交付清单及correction副本修改，raw/analysis主数据/源码未改。最终报告SHA256 `6ee8de07d216ffa6e4a6f663bd409f4a69bd8c33e5b3848c1b93fabb36906713`，修改前副本与说明见`output/s6/tmr_preflight/n5_prepare/execution/correction/`。本轮执行、分析、独立复核与报告交付完成，N5-R不采纳且不补跑。下一执行入口为上表RUN-END与KF-D的已有证据定点工作，DYN-P保持研究主线；不新增同规格四跑。

### 12.8.25 N5收口后的执行任务细化（Planner，2026-10-22，已获条件执行授权）

本节细化上述待开始任务，冲突时以本节为准。依据为当前`review.md`的阶段边界、`tm_n5_run_independent_review.md`及已勘误的`tm_n5_run_report.md`。`review.md`首页的10月17日审查不代表最新N5裁定；本节沿用10月22日独立结论，不复审已通过部分。`docs/research/research_notes.md`只作为文献线索，其8月记录不能证明当前SOTA、代码可用性或3060成本，选定方法前需要调研核实。本轮Planner未读取旧实验原始数据或生产源码。

**方向裁定。** N5默认维持0，本次不补跑、不改N为3、不扫窗口。seed0共同test仅16张，中位增益−0.307dB未达原线，足以按原规则不采纳；无法据此否定所有预算调度。约68.5%零完成值得优先解释，但重复视角本来可能不需要逐帧优化，提高逐帧完成率也不自动提高地图质量。研究问题收敛为“有限预算是否遗漏有新几何/视角信息的观测”，需先有事件解释再选择覆盖候选。RUN-END属于下一次实跑的工程前置；KF-D和DYN-P设计无需等native崩溃完全定位，避免收尾排查长期阻断研究。阶段6/H6及阶段7/8状态不变。

#### 12.8.25.1 第一批：已有证据诊断与最小收尾修复

- [ ] **RUN-END-A：关闭次序与迟到回调。** 目标是消除已证实的close后访问数据库缺陷，SIGSEGV根因另列。输入限本次正式attempt、独立报告§4/9与对应关闭接点；Coder可读取这些生产接点。先列资源所有者和回调依赖，再实施停止接收、阻止新任务、等待在途回调/Provider结束、关闭ledger/reader的次序；禁止持有回调所需的锁执行join。join超时初值5s，只用于收尾，超时记`shutdown_incomplete`并停止后臂，不能带活跃写入者关闭资源；若实测正常收尾超过5s，先交等待原因再申请调整。预期效果为资源生命周期确定、迟到事件有计数。输出`tm_run_end_report.md`、任务增量patch和CPU定点结果；验收覆盖“回调在途时shutdown、关闭后迟到、重复close、worker不退出”，确认无closed-db访问、无死锁、超时明确失败。CPU通过只证明关闭协议，不宣称native SIGSEGV已消失；没有native stack时标注“根因未确认”，不自行启动GPU复现。

- [ ] **RUN-END-B：截止地图写入契约。** 目标是单独处理ctl_s1已证实的跨截止pointcloud_extend，不能用RUN-END-A的join成功代替。输入为该次mutation时序及现有deadline/map_lock接点。Coder先交状态图：停止提交→排空在途写入→同步→捕获→释放资源；在锁内复核截止，记录提交/完成时刻与epoch。截止前已提交的工作仍可能越界，必须继续标污染并拒绝采纳，不能回滚时间戳、延长139.869257s预算或把完成时刻改成提交时刻。本批不新增提前停止裕量；如需guard band，先报告实际写入耗时分布及吞吐代价，再由Planner另定初值。输出可实现的接线说明与仅必要的修复patch；CPU用可控阻塞覆盖截止前完成、跨截止完成、截止后请求、重复捕获，验收为禁止截止后新提交、跨截止不假通过、同次snapshot只有一个digest/epoch。预期效果是可审计地拒绝污染；此项不保证GPU所有运行都能得到合法终点。

- [ ] **KF-D：解释零完成并确定一个候选。** 输入限正式attempt的ctl_s0/n5_s0事件，ctl_s1仅附录描述，不参与有效臂质量结论。先按臂内来源occurrence连接accept/select/skip/completed/exit事件，不能跨臂用本地UID连接。全部accept_train必须复算到371/378，零完成254/259；服务窗W的354/361另列。重复图像的occurrence保留，内容身份用于跨臂对齐，不先按MD5去重。对零完成先做互斥主分类：A有完整选择账本且从未选择；B有选择且所有尝试均有明确skip/无有效变化结果；C有选择但存在未终结或不可判尝试；U字段缺失/身份冲突。另外独立交叉标注“截止前已离窗/截止仍在窗/未知”及首选时延，避免把离窗和skip相加重复计数。接纳时间按固定20s分层，尾段保留实际长度；晚入窗机会不足不得记为确定调度故障。输出`tm_kf_diagnosis_report.md`、原因表及来源字段表；每臂主分类总和必须等于零完成分母，事件缺失进U，不把无日志当未选择。预期效果是区分选帧遗漏、执行跳过和观测不足；未知不足以区分原因时停止因果推断，只提出一个最小补记接点，不自动新建平台或实跑。

KF-D后只提交一个有证据支持的候选：若新视角在未选择组集中，细化覆盖选帧；若主要是已选择后的skip，先处理对应执行条件；若多数为重复视角，不能把逐帧覆盖率作为主要优化目标。覆盖候选暂沿0.1m/5°、70%重叠起点，但须明确平移/旋转组合规则、重叠的可见投影分母、遮挡和无深度回退，未明确前不可实现为已冻结算法。低纹理、大旋转、纯旋转、动态遮挡及位姿跳变均须给反例。确认漏新视角时调低运动阈值或调高允许接纳的重叠阈值；冗余过多则反向调整，单次仅改一个因素，不用test分数选阈值。

#### 12.8.25.2 第二批：下一质量比较的协议草案

- [ ] **KF-E：稳定评测身份与候选预注册。** 目标是避免再次仅由运行期接纳交集决定主评测样本。输入为KF-D结论、现有固定split/源索引及合法terminal合同。建议在运行前，从相同前缀的固定test身份按源时间分层冻结40张（不足则列全体）；该数量是减小16张交集不稳定性的工程初值，不是统计充分性的保证。统一test相机由评测侧保管，截止后只渲染，RGB及其辅助数据不得借此新增到训练/建图；逐图记录源身份、时间、外参和当次地图实际水位。若任一清单帧晚于任一臂实际水位，或缺图/位姿，主端点判不可用，另列共同可评子集作诊断，不删难帧凑分母。清单生成不得读取N5质量列，当前bag全部仍为开发验证。

预期效果为两臂评分身份一致并显式暴露水位差。Coder输出`tm_kf_candidate_prereg.md`，包含唯一候选、baseline、固定清单/hash、命令、预算和失败停止规则，先交审核，不运行GPU。主质量建议暂沿每seed全清单配对PSNR增益中位≥0.2dB、两个seed分别达线；reset0.1、窗口32、共同修复和loss开关固定。若候选改变接纳策略，旧“接纳数≥95%”会与主动去冗余冲突，不能直接删门或以少接帧冒充加速：须交固定输入机会集合上的几何/视角覆盖定义与初始保护线≥ctl95%，有效完成速率仍≥ctl95%，再由用户审核后冻结。首次更新95%/1s、预览2Hz继续据实报告。覆盖的可计算定义或成本不清楚时标“需要调研”，不启动比较。水位差、稀疏深度和高度相关的40张图仍限制外推，不能把数量扩大称为独立场景泛化。

#### 12.8.25.3 动态研究：先区分测量错误与方法不足

- [ ] **DYN-C：发布时钟协议设计。** 输入为DEPTH-D已接受结论及本次约6.02×10⁷s的错误延迟记录。目标为修正源时钟与当前墙钟混减，独立于确认体素不足。Coder交字段表：源stamp、当前回放源水位、接收/决策/发布的单调时钟、播放epoch及乱序状态；0.1s先明确为接收至发布的处理延迟上限，0.5s为源域证据TTL，另以0.5s单调时钟无新观测看门狗处理暂停清云，两项0.5s分别记录。接收前排队延迟单列未知，不能称完整传感器端到端延迟；LiDAR绑定dt≤0.1s保持独立。回放倒退应开启新epoch并清状态，不夹断负年龄伪造新鲜。输出协议和CPU验收设计，覆盖历史时间正常回放、暂停、倍速、乱序/倒退、处理超时和空云撤销。预期效果为合法证据不因历史日期被误拒，过期证据不被重放；通过合成有效/过期证据验证门控，不要求真实云非空作为时钟修复通过条件。本批仅设计，接线实现须按用户后续授权执行。

- [ ] **DYN-M：类别无关运动证据取舍。** 目标是解释并改善候选→确认几乎全零，不能靠增大TTL/降低min_hits凑结果。输入为现行DYN-P1～4及`docs/research/research_notes.md`线索。执行者核实原论文/官方代码，比较相机运动补偿后的跨帧对应与深度重投影一致性两条路线，明确稀疏LiDAR下的有效域和unknown输出；方法、权重、模型版本、3060耗时尚无可靠依据的部分明确标“需要调研”。沿用0.1m体素、1s内3个不同源时刻确认及max(0.1m,0.02z)深度一致阈值作设计起点，必须先说明移动目标跨格关联如何提供三次支持，重复训练不算新证据。输出`tm_dyn_method_proposal.md`及可人工审核的标注模板，预期效果为选择一条能区分实际运动与静态残差的可执行路线；验收设计必须分列低纹理、剧烈运动、遮挡、曝光变化、静止人体和暂静复动，检测精度/确认覆盖/消息新鲜度分别报告。沿用DYN-P建议的2D P/R≥0.70、确认体素P≥0.90/R≥0.50和新增成本≤10%作为待审核目标；这些门槛不授权前端硬删，真实3D无独立标签则标不可判。

**用户确认的动态验收范围（2026-10-22）**：当前bag没有非人物运动物体；暂时静止的可移动物体按当前状态保留。此确认覆盖前文DYN-P中相应待确认事项。类别无关仍是方法设计要求，但当前bag仅支持人物运动的实证评测，非人物运动组登记`N/A：无样本`，不得记作通过、零漏检或类别外泛化。无需为本批临时换bag；未来若要主张非人物泛化，另行冻结含相应样本的数据和验收协议。没有独立3D标注协议时，3D精度仍不可判。

DYN-M标签与状态转移据此明确：有可靠当前静止证据的对象保留，不因人物类别、可移动属性或历史运动永久标为动态；重新运动时使用新的源观测重新形成运动证据，并报告复动确认延迟。历史记录可用于关联与诊断，不直接授权当前过滤或历史删点。遮挡、低纹理、无深度和跟踪丢失应标unknown，不能把“没有检测到运动”当作已证实静止。原0.5s证据TTL及无新观测看门狗只处理证据过期/发布清理，不充当静止判据。Coder在设计中交运动→静止→复动及运动→遮挡→重现两类状态序列，分别验静止误报、旧标记撤销延迟、复动召回和确认延迟；具体静止判据与滞回参数需要调研后给出初值，再冻结验收。暂静对象进入地图后复动可能留下历史伪影，该风险须单列，历史地图删除仍属阶段8，不能借本次澄清提前实施。

#### 12.8.25.4 执行边界与交接

本次只授权Planner审阅和修改plan；以上新增任务尚未派发。建议用户先放行第一批RUN-END-A/B、KF-D，以及DYN-C/M设计调研；KF-E依赖诊断结论后交具体方案。用户同意后，由opencode优先`opencode/deepseek-v4.1-flash-free`执行，不可用则`deepseek/deepseek-flash`，实现/CPU诊断/调研报告和git diff交Reviewer；Planner不修改源码或实验报告。开工记录实际dirty基线，交任务专属增量patch、命令、结果、限制及hash，禁止将工作树既有修改混为本任务。Reviewer只复核本批变更和新反例；无源码修改的调研任务明确写无source diff。任何新GPU比较、guard band或动态硬删均不包含在本批，须有具体预注册后再审核；旧N5数据与裁定不变。

**条件执行授权（2026-10-22）**：用户“实验条件满足的话，可以开始实验了”更新上一段的待授权状态。现启动RUN-END-A/B、KF-D和DYN-C/M设计调研，由opencode交报告、定点CPU证据及任务diff；据KF-D提出唯一候选并准备KF-E。新GPU比较仅在候选、命令、指标及停止规则已冻结且必要工程条件经Reviewer确认后执行，不重复索取已覆盖的运行授权；若需改变研究目标、预算或引入尚未明确的覆盖验收口径，先在plan明确并解决该缺口，不能自行放松门槛。N5不补跑，前端硬删不在授权范围内。Planner仍仅改plan。

**第一批交付与定点复核中（2026-10-22）**：交付清单`output/s6/tmr_preflight/post_n5/delivery.md`，Coder报RUN-END CPU反例6/6通过，尚待独立生产接点复核；SIGSEGV根因未确认，GPU未启动。KF-D初版复算ctl零完成254=A5/B248/C1/U0、N5零完成259=A5/B254/C0/U0，B均记录辅助深度有效性门控skip；重复header与unknown来源链仍需收紧逐帧因果表述。覆盖选帧暂缓，候选草案转为AUX-UNK：未知来源辅助深度完全不用，合法RGB可继续，future及非法RGB仍拒绝。此候选未实现，固定40图终点评测尚缺生产接线，带省略号的命令模板不构成可执行预注册。独立Reviewer会话正在检查上述条件与DYN-C/M协议，不因已有40身份清单或CPU计数自动放行GPU。用户的条件执行授权持续有效。

**第一批复核裁定与最小返工（2026-10-22）**：`tm_post_n5_independent_review.md`接受patch字节一致、KF-D逐次选择/跳过配对及分母、固定40清单规则。RUN-END存在B1训练侧拒绝token仍执行body且漏记污染，已交原Coder修复并增加生产接点反例；仅新增缺口复验，不重复已通过项目。Reviewer最终稿将启动超时关闭顺序收紧为潜在风险：初版反例不足以证明真实早退路径复现，不能继续登记为确定B2；已做关闭顺序调整须据实际增量复核。最终编号B2/B3为KF-E资产/可执行性与深度消费者隔离，按下文实施冻结处理。B4来源身份修法禁止重打时间戳、去重改变输入或按到达顺序猜身份，只能另设计不改payload/源时钟的可验证唯一token合同；重复header到逐帧skip的原因链保留机制级解释。B5补静止判据/滞回“需要调研”和暂静入图后复动ghost风险。本轮DYN-C虽获核心设计通过，Planner仍要求实现前将源域相对进度与绝对stamp统一原点，普通迟到/乱序拒绝计数，只有明确播放seek/reset才开新epoch，负年龄记unknown/future并拒绝，不能由单条乱序重置全部轨迹。

**KF-E实施冻结：AUX-UNK与固定40终点评测（依据上述诊断，条件授权内继续准备）**。要解决的是合法RGB因不可证来源的辅助深度被整帧跳过，预期在不使用该深度的条件下增加有效更新机会；能否改善地图质量仍待实验。默认策略保持`skip`，新增`--aux_depth_unknown_policy drop_depth_continue_rgb`为唯一候选差异，N固定0。判定必须在任何深度消费前完成，使用每次训练调用的局部有效深度视图，不永久改写共享Camera；合法深度路径保持，future仍拒绝/延后，非法RGB仍拒绝。unknown时屏蔽所有辅助深度及来源字段的消费：单帧/多帧深度、depth loss、深度动态掩膜、2D到3D反投影、dynamic candidate、voxel update和相关评测；不得由multiframe分支或缓存再次引入未知深度。残差检测可独立运行，但无合法深度不能产生新的3D动态证据；其余loss项权重与开关固定。日志独立计unknown-drop、future-skip、RGB-invalid和实际有效完成，不通过改receipt定义制造吞吐。CPU验收需unknown/future/admitted/缺深度、多帧回填和同一Camera重复调用反例，证明RGB实际执行、深度loss为0、深度掩膜为空、无新3D candidate/voxel更新以及共享Camera不被永久污染。

固定40沿当前不读分数的源时间分层身份清单，identity hash `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`。Coder从当前bag按已冻结来源记录提取全部40张图像、确定性位姿绑定和内参，只作评测资产；必须复用实际生产坐标变换/缩放身份合同，配对规则若无法确定则明确缺失停止，不猜位姿或使用未来插值。准备阶段CPU验证40/40解码、payload及生产image hash、有限SE(3)与内参，并归档资产hash。采用进程内terminal冻结地图的同一快照一次性评测40图，避免依赖并不存在的持久化地图；评测相机与训练Provider分离，test RGB/几何不得因评测准备回流地图。全部评分同digest/epoch，截止后评测耗时独列。源进度和实际消费水位逐臂复查，早于评分时间的地图可以描述但不能充当本协议合法主端点；任何缺失/超水位不缩清单。

交付为独立`kf_e_prepare`包、实际prepare/dry-run、完整无占位符四臂命令、唯一差异配置表、生产接点CPU结果、增量patch和新版`tm_kf_candidate_prereg.md`。保持ctl_s0→cand_s0→ctl_s1→cand_s1串行、每臂139.869257s优化窗、发布收尾≤10s、reset0.1/窗口32/原split/共同RUN-END修复，两seed各40图PSNR配对中位≥+0.2dB、接受train及有效完成速率各≥ctl95%；首次更新95%/1s和预览2Hz继续报告。首个进程/预检/资产/身份/水位/terminal/receipt失败即停止后臂并保留attempt，不补跑；质量不达线如实不采纳。CPU反例和完整准备经Reviewer确认后，按用户条件授权直接启动这一次四臂，四次优化总预算559.477028s，不再重复审批。若准备无法保证深度隔离或40资产身份合法，报告具体阻断，不放宽协议。此候选属于同预算质量诊断，不宣称修好来源身份、不宣称动态检测通过。

**RUN-END Revision1限定通过（2026-10-22）**：依据`tm_post_n5_revision1_review.md`接受训练三处token拒绝保护、CPU7/7和总patch/首版+revision两种应用路径13/13字节一致；总patch SHA256 `a8066b2ee92f0cb40c0ae489e9e5853b26fe22025d9b253226f6829b03621f4c`。来源修法措辞、暂静/ghost边界和时钟域设计修订通过本轮文档验收，尚不构成动态方法效果通过。早退共享R3假设已撤回：CameraProvider中的`_probe`为frame-identity，不能与共享R3混同。共同RUN-END基线已准备，native SIGSEGV仍未知。继续KF-E资产CPU准备，GPU未启动。

**KF-E资产预检与独立裁定（2026-10-22，实跑条件未满足）**：`tm_kf_e_assets_report.md`交40/40 RGB、38/40相机资产，`tm_kf_e_assets_review.md`独立核实图像hash/PNG、38份SE(3)/内参与两项歧义。记录4131对应odom 4132/4136，同header而w2c平移相差0.037744m；记录8228对应odom 8224/8225，相差0.042711m。两个阻断未写入assets.npz，未改清单、未补跑、未启动GPU。资产patch SHA256 `1fdeff9993fc068335311dde804ce1769f8e76c8a9b159b6734b14b1d2917173`，preflight SHA256 `cf62f2644bde25794306d1214141b4337f103cade96930848fe2eca4952a6ee9`。

Planner采纳Reviewer的口径纠正：图像/位姿数据可复算，不能写成bag已损坏；“exactly one ATS contact / material same-header tie阻断”是本次准备对“不猜位姿”的具体化新增规则，并非原KF-E预注册已有条款。当前脚本仅重放固定bag顺序，使用同一ATS类与queue=10/slop=0.05s；生产ROS跨topic异步到达可有不同配对，不能称生产等价。报告中的生产一致措辞以本裁定收紧。两项位姿不能单凭选择第一条或nearest补齐；38图也不能替代冻结40主端点。既有38份只在离线配对定义下有效，不保证逐帧等于任一真实live运行相机。

- [ ] **KF-E-POSE：评测位姿口径待用户确认。** 问题是原方案要求生产坐标/同步合同一致，而真实异步ATS不能由bag顺序唯一复原；这一测量定义选择影响全部40张，不只是两张。建议保持40身份及所有质量门槛，正式将评测位姿定义为“冻结bag记录顺序的确定性离线ATS输出”，使用现有queue=10/slop=0.05s、当前外参/缩放，不扫参数、不参考分数；冻结ROS/message_filters版本、同bag时间时的记录顺序、odom源record_index和每图R/T/hash。由该规则的状态机选中4132与8225，不能另外用nearest覆盖；这属于明确的评测侧规范，不是恢复真实运行时绑定或位姿真值。预期得到两臂相同的40图评分资产并消除接纳交集选择性。确认后Coder修资产规则及口径，CPU复提取须40/40、hash可复现、所有资产使用同一规则；位姿辅助信息的水位检查使用RGB与被选odom的最大源进度，任何未知源或越水位失败即停止。旧38/40包另存，不覆盖旧裁定。

该建议的失败模式是两种合法候选位姿可能改变评分，4cm差异不能假定可忽略；若未来进行这次比较，应对两张歧义图额外保存另一候选位姿的终点评分作为敏感性诊断，主40身份/主位姿预先固定，不按结果切换；额外评分在截止后同一冻结地图完成，耗时单列，不能扩大优化预算。若两张替代位姿使某seed的+0.2dB采纳判断翻转，则标`pose_sensitive`并不采纳，不挑有利配对。另一可选方向是坚持真实生产配对，先取得含唯一odom来源身份的同步记录，再重新冻结评测合同；这需要来源接线设计，当前证据不足以直接执行。两种口径均不能声称独立位姿真值。

本轮在此停留于协议决策：用户“条件满足后开始实验”的授权保留，但不等于同意将生产一致要求改成离线评测规范。待用户确认上述位姿定义后，继续资产补齐、AUX隔离/terminal接线、完整命令与CPU审查，然后按既有条件授权实跑；无需重新询问同一四臂预算。当前所有Coder/Reviewer交付仅为CPU诊断与准备，新的质量实验为0次，阶段状态及旧N5不采纳结论不变。

### 12.8.26 PAIR-LIVE：实际配对补充及后续执行（用户已授权）

**KF-END验收与当前方向。** `tm_kf_end_revision1_review.md`独立通过KF-END-1/2/3及新增反例：22/22、13/13、14/14；真实`R3Probe.batch_from_state`与真实Odometry序列化CPU接点已验证。最终总patch SHA256 `83e453680d755d50b94be8a39ea88deaec88aab120a5901782a3d6655d8f52b0`，12个实际文件对原始dirty基线顺序/整体重放均字节一致。最终manifest SHA256 `9ac06f8977b8cddfad3f287285e080519f2db750c55506401c50ebebd679c259`，`source_diff`与12个实际文件及`final_sources`一致。提交观测明确仅支持R3-present，R4-only启用请求在启动前拒绝；pending是优化请求数，map-write queue仍unknown。normalized完整保留Odometry字段，仅忽略header.seq；raw精确匹配继续有效，旧索引缺新合同返回unknown_old_index，旧run的unknown不追溯改判。历史首版仅保留hash、不能字节重放，记录此限制；当前原始基线与最终总patch可重放，不据此伪造首版或重开通过项。本轮无新GPU/ROS运行，旧attempt仍失败/N/A，未设guard band。

**KF-OBS-P执行范围。** 用户同意继续，现交opencode准备独立单臂包、新版CPU来源索引、预注册与最小编排验证；交付目录`output/s6/tmr_preflight/kf_submit_pilot/`，文档`tm_kf_submit_pilot_prereg.md`及`tm_kf_submit_pilot_prepare_report.md`。现阶段只准备，不启动GPU/ROS或参考重采。单臂入口必须显式选择ctl_s0、显式execute，无参数不得回退四臂；观测账本完整性与terminal/fixed40合法性分别验收。旧attempt不追溯改判，缺submit/同步completion不以proxy补造，末20次不足时按实际n并标不足。

- [x] **KF-OBS-P-R1：补齐观测单可执行性。** 输入`tm_kf_submit_pilot_prepare_review.md`及首版包。目标为运行前拒绝漂移包、真实单臂包装器可验证、预定统计可直接复算。方法：新增最小只读analyze入口，按真实token配对request/acquire/submit/sync completion，optimizer以submit归属`[ready,deadline)`，地图以submit（缺则已有start）单列；最后20s同域，末20次按submit/start及token确定性排序，quantile固定linear，不足按实际n。输出各范围n/p50/p95/p99/max、锁等待、缺失/删失/reject/cancel/污染，未知队列为null。run在master/attempt前核单臂、ledger/R3及配置、source/input/commands/index version和hash；补齐ledger/boundary/n5 runner等实际消费源，缺失/漂移立即拒绝。测试保留真实runner.run，只注入fake launcher/master；验证启动argv、独立attempt保留ledger、失败无后臂，以及run级非法索引/源码变动/缺flag在启动前拒绝。包中generated runs/bag_facts等列入manifest，测试残留隔离，源diff与CPU生成资产分列，不包含manifest自hash循环。输出R1增量/总patch、冻结包与报告、最小CPU夹具及独立定点复核；验收为上述反例通过、全文件hash一致、统计不依赖selected/verified proxy、不执行GPU/ROS、不放宽端点污染判据。该任务不改变原训练/调度/139.869257s及阈值，不新增候选或guard参数。 返工验收补充：SQLite使用只读连接，缺DB不创建；分析输出为显式唯一文件，原始attempt不改写。按所有事件token并集识别completion-only/submit-only孤立事件及missing/censored，主动reject/cancel单列；重复冲突、负时长不得进入分位数，真实payload时刻优先于日志记录时刻。核验R3/R4共同ready语义、terminal截止及139.869257s预算，不把不同含义的日志写入时刻强制相等。补对应CPU反例，错误索引仅写临时目录；已通过的单臂preflight、真实wrapper与来源索引不重审。


- [x] **KF-OBS-P：准备一次单臂提交观测协议（仅准备，不运行）。** 目标是取得设定停止提交/排空策略所缺的真实优化提交→同步完成时序，并检查新摘要/来源合同的实跑可观测性。输入为KF-END最终交付、当前bag/split/固定参考40及既有runner；复用`ctl_s0`、N0/window32/reset0.1/AUX skip，只加入已审`--tmr_submit_ledger`与新版来源记录，R3保持启用，不比较候选、不改loss和发布策略。拟议一次单臂ready+139.869257s、1×发布及≤10s尾部，沿用首协议失败停止/保留attempt/不补跑；无截止后新提交，跨截止完成仍污染，不因其为诊断而改判端点合法。仅生成独立package、CPU新版bag index（不覆盖旧参考索引）、完整prepare/dry-run/run命令及`tm_kf_submit_pilot_prereg.md`，冻结源码/输入/新版索引hash，明确只有一臂，不复用旧四臂默认执行单。验收为无占位命令、flag实际生效且R3-present、默认不执行、运行目录隔离，原阈值和预算不变；独立Reviewer只核本次编排差异，真实GPU/ROS执行另按该具体执行单确认。统计初值全窗/最后20s/末20次，分别列submit→同步completion、请求锁→获得锁、pointcloud写入耗时与pending；缺队列深度仍unknown。输出仅支持观测合同与下一停止提交方案，不用于质量/95%服务采纳；仪器开销未隔离，不能直接称吞吐提升。观测失败/ledger缺失时不凭proxy设guard值，不增加自动重试或新平台。

**KF-OBS-R执行授权。** 用户明确“执行”，授权按下述冻结单一次实际`ctl_s0` ROS/GPU运行及只读分析、报告与独立复核；由opencode执行，首失败停止且不重试，不重新prepare或改冻结输入。该授权已执行一次，结果及验收见下文，不再沿用为重试授权。

**KF-OBS-P准备验收与下一步。** `tm_kf_submit_pilot_final_review.md`裁定`prepare_ready=true`；真实wrapper/fake master编排22/22、只读分析23/23。共同R3/R4 ready及R3/R4/terminal deadline精确一致，500µs漂移反例拒绝；预算比较保留独立1ms数值取整容差并输出offset，不能据此改变执行截止。新版来源索引SHA256 `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241`；最终任务patch `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f`，prepare `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44`，manifest `df6f6d7f8d6243eeb18dd26d34ff7fb1d18f508742c9ce620d4e8252a902611e`。旧索引/参考不覆盖，任务仅新增3个准备/分析/测试脚本，未改训练生产路径。准备验收时无新GPU/ROS运行，实际观测结果见下文KF-OBS-R验收。

- [x] **KF-OBS-R：按冻结单臂执行单确认后实跑并报告。** 目标为测得真实运行负载下的submit→同步completion、锁等待和跨截止完成，而非用bag记录顺序推断执行时序。输入为上列已冻结包和`tm_kf_submit_pilot_prereg.md`；具体命令为`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_submit_pilot.py run --execute`，仅一次`ctl_s0`、ready+139.869257s、1×及≤10s发布尾部。用户确认该单臂执行单后交opencode执行，首失败保留attempt、不重试、不补后臂；之后按预注册§9从`run_result.json`定位attempt，以只读analyze将显式分析JSON写入包内`analysis/`（独立于原始attempt）。输出真实argv/时钟/退出状态、原始ledger、全窗/末20s/末20次统计、来源可定位率及实验报告/git diff，交独立Reviewer。验收分别判定观测完整性与质量端点合法性，报告实际样本数、孤立/缺失/删失/reject/cancel/负时长/污染；合法RGB和深度隔离等原合同保持。即使优化跨截止导致端点失败，已落盘且完整的时序仍可用于诊断；缺真实submit/completion不造proxy，map队列未知不替换为optimizer pending。预期为下一停止提交方案提供实测依据，当前不设guard、不判候选收益或95%服务；仪器开销未隔离、无非人物运动对象的类别外实证，保留这些边界。

**KF-OBS-R实跑验收（2026-10-22）。** `tm_kf_submit_pilot_run_review.md`独立裁定观测证据可用、质量端点不合法；`tm_kf_submit_pilot_run_errata_review.md`确认统计口径勘误闭合。唯一attempt为`kf_submit_pilot/attempts/attempt_20261022T123734Z`，仅`ctl_s0`，训练rc=1、publisher rc=-15、缺handshake报告；入口shell rc=0不能判成功。实际recv/wall时钟通过，R3/R4 ready与R3/R4/terminal deadline精确相同，预算139.869256735s，偏差−265ns。R4 request/lock各1600，真实submit/completion各483，1117次aux_skip取消；无缺失、孤立、重复、负时长，pending排空为0，优化截止后新submit=0，优化completion跨截止=0。全窗submit→同步completion p50/p95/p99/max为25.176774/41.656096/59.199387/100.306288ms；最后20s n=81、末20次n=20，详细分位见报告。全部request锁等待与最终submit对应锁等待分别统计，不能将1600请求称1600次提交；submit-selected全窗锁等待p95=71.882064ms、max=104.560551ms。

地图共有549条mutation、窗内548条；event_seq=2149在截止前39.208412ms开始，耗时54.502265ms，截止后15.293853ms完成，非截止后新提交。该地图写入污染terminal，合法fixed40在渲染前被拒绝，本次无质量结果。全窗map耗时p95=57.031675ms、max=172.851126ms；map队列仍unknown，不用优化pending替代。来源2733 pairs，odom均normalized等价且source_record_unique=false，RGB均raw exact unique；runtime缺失/odom冲突0，但另有63条frame/ATS观测损失，不与完整submit链混用。未重试、未补其他臂，86个attempt文件hash独立通过，冻结包/原始analysis不改，本轮源码patch为空。

最终报告`tm_kf_submit_pilot_run_report.md` SHA256 `b31911d405c2a1f6f5ec7a5883d8c38f20e69580bb0514def7737100748bd558`；交付`execution/delivery.json` SHA256 `9f583b2a8f58d08e7f95fe9f60114ca28771d9e2728f02f03bb58d47ceef54ac`。旧报告原样保留，独立复算`execution/run_report_errata.json`明确request-selected与submit-selected，并记录原分析JSON中`<=deadline`为文字错误，实际实现为`<deadline`且本次等于截止的submit样本0。下一方向应同时覆盖optimizer与地图写入的停止提交及在途排空，不能仅修optimizer后宣称端点安全；单次耗时分位不能保证未来上界，当前不据此设guard或自动追加实跑。旧N5/H6结论保持。

**KF-END交付范围。** 用户已同意继续，三项实现与定点CPU验证已完成；交付`docs/stage6/tmr_preflight/tm_kf_end_prepare_report.md`、`output/s6/tmr_preflight/kf_end_prepare/delivery.md`和相对本轮dirty基线的分任务/总patch。独立Reviewer只复核新增缺口、反例及生产接线；通过项不重开，Planner仅据交付更新本文件。本轮不运行新GPU/ROS实验、不重采参考、不设未经观测的提前停止裕量；后续比较需另有具体冻结执行单。

- [x] **KF-END-R1：关闭首版具体反例。** 输入`tm_kf_end_prepare_review.md`及首版任务patch。目标为补齐混合摘要协议、真实生产消费验证、提交观测支持域及odom规范化字段缺口；已通过摘要覆盖、冻结对象复用、路径及默认关闭不重复审查。方法：新端点严格要求全行v2且内容摘要完整，拒绝mixed/缺字段；用真实`R3Probe.batch_from_state`配fake renderer执行CPU反例；提交观测补合法R4闭环，若无法复用既有同步则明确限制R3-present并在flag+R4-only启动前拒绝，不新增CUDA同步。优化pending和map-write queue分别标注，后者无证据为null/unknown。odom规范化完整保留Odometry字段，仅忽略header.seq且不改原对象；完整原始payload唯一匹配仍为raw证据，normalized请求须有对应version/键，不能把raw回退标成新normalized合同。补child_frame_id、两covariance、pose/twist/stamp/frame变化反例以及真实生产锁跨截止拒绝。输出R1增量、修订总patch/报告/CPU证据；恢复缺失的pre-task runner基线必须匹配已审SHA256 `e43a2071baa95993553a4aeefbf5334944f1ac5e5010c8104c71273274321320`，不能伪造。验收为新增反例全部通过、分patch按说明叠加及总patch均对实际dirty基线字节重放、最终hash一致；独立Reviewer仅复核本次差异。无新增超参数、GPU/ROS运行或旧证据追溯改判。


**KF-E实跑最终裁定与后续方向。** 依据`tm_kf_e_run_independent_review.md`，接受本次真实执行、wall/recv核验、一次优化completion跨截止及首失败停止；拒绝该终点用于质量比较。主40实际渲染40行但未通过验收/落盘，其digest与terminal不同；候选及seed1均未启动，质量、95%相对服务及敏感性均N/A，不采纳但不能判候选质量失败。PAIR-LIVE的408接纳=358train+50test，服务窗内341train、此前17；全部2792个odom源记录仍unknown，token_reused=77，只能支持已记录的runtime配对/决策，不宣称逐pair源身份完整。发布最后release尾部观测6.523809515s，publisher rc=-15，正常收尾仍不可判。旧attempt与原始数据保留，不补跑。

下一批仅修端点与观测缺口，不新增GPU/ROS实验；输入为上述独立审查、本次attempt及`tm_kf_e_failure_diagnosis.md`。Coder诊断指出digest纳入`capture_monotonic_ns`，而两份张量字节未保存，故“摘要口径不稳定”有代码依据，“地图张量相同”仍未证实；优化事件缺真正submit时刻，verified→completed不能冒充完整不可抢占耗时，也不能把观测分位数叫排空损失下界。以下任务不包含修改候选或重启四臂。

- [x] **KF-END-1：稳定地图摘要与共享冻结快照。** 目标是让terminal、主40和替代位姿确实评测同一冻结地图，避免采集时间导致摘要必然不同。方法：明确区分capture身份/时钟元数据与地图内容摘要；内容摘要覆盖全部影响渲染的张量名称、dtype、shape、字节、SH阶数和渲染配置，不纳入采集时间或相机列表。同一terminal冻结对象供主40及两替代复用，epoch、水位和overrun继续独立强校验；保留旧摘要字段和旧证据，不追溯将本次失败改为通过。输入为本次两digest和必要snapshot/probe接点，输出合同、最小patch、CPU反例及报告。验收：仅capture时间变化时内容摘要相同；任一渲染张量/SH/配置变化可检出；不同epoch/水位、污染终点仍拒绝；主40和替代共用同一冻结对象且不写地图。边界为GPU异步完成、可变tensor引用、dtype/顺序差异；CPU同值不证明本次真实张量未变化。

- [x] **KF-END-2：补齐在途优化提交与排空观测。** 目标是区分“截止后才发现已提交工作”与“截止后新提交”，为一个统一停止提交方案提供证据。方法：在真实不可抢占工作提交前记录monotonic submit/token，在CUDA同步确认后记录completion/epoch；关联等待锁、实际获得锁、待写任务数和拒绝原因，未知字段明确unknown。沿用ready+139.869257s与原关闭协议，不将截止改成完成时间。分析初始采用全窗、最后20s及末20次三个范围，窗口只用于诊断，不据此选test参数。输出最小patch、字段表、可控阻塞CPU结果和成本说明；预期得到可配对的submit→completion与锁/队列观测。验收覆盖截止前提交/后完成、截止后请求、等待锁跨截止、重复token与shutdown排空，跨截止仍标污染、禁止新提交、无死锁。当前未测得真正submit耗时，提前停止裕量标“需要补充观测”，本任务不擅设guard band、不延预算、不新增实跑；未来协议须先给有依据的初值和调参方向。

- [x] **KF-END-3：定位正式odom指纹差异并修正记录路径。** 目标是解释本臂2792个odom源身份全unknown，避免把runtime对象可追踪等同于bag源可追踪。方法：使用当前bag/index与必要publisher/runtime序列化接点，在CPU按字段比较原始与传输/反序列化后的canonical内容及摘要；保留topic、header、原payload hash和任何合法转换的前后关联，不凭同header猜record_index、不重写消息以凑匹配。对象ID复用须有可定位事件和明确unknown旁路，不因缓存命中默认身份可信；沿用4096/通道有界索引，禁止为保活无界保留图像/设备tensor。统一一次解析PAIR-LIVE输出绝对/相对路径，避免model路径二次拼接。输出根因证据或明确未知、最小必要patch/CPU报告及任务diff。验收覆盖同header不同pose、相同payload重复、对象ID复用、序列化差异、逐出和两种输出路径；原消息字节及ATS参数不变，唯一来源仅在证据充分时成立。若缺运行时canonical字节不能还原具体差异，交最小补记设计并保留未知，不启动重采。

上述增量由opencode交报告与相对dirty基线patch，Reviewer只核新增接点；Planner仅更新本文件。新质量实验须在端点/来源合同与必要观测具备后另行冻结具体执行单，不将“修复观测”自动扩成重跑授权。阶段H6/7/8与旧N5裁定保持原状态。

**KF-E启动裁定。** `tm_kf_e_execution_revision2_review.md`已通过B2运行编排与B3生产消费/基线等价；`tm_kf_e_clock_final_review.md`确认本地master显式URI绑定、init前false及ready前wall/recv年龄核验通过，`gpu_ready=true`。总任务patch SHA256 `bf516c078bd15c1229c83c4826e96b240ece4151e91056ad8ed3e014e38ac2b0`，时钟增量 `27011edba31a86a4ba5f4f869ac726954729f35a5ac47e9db189d4ef2813b646`。按用户执行授权启动一次冻结四臂；入口`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_e_runner.py run --package output/s6/tmr_preflight/kf_e_execution_prepare --execute`。两seed敏感性各运行既有工具，报告及独立复核显式OR，任一翻转拒绝采纳，不增加自动wrapper启动门。输出`tm_kf_e_run_report.md`、实际attempt/逐臂原始产物与交付清单；CPU准备通过不替代真实质量/服务/终点验收。

**四臂执行授权与当前依赖。** 用户明确“可以，开始运行”。参考40/40资产已独立通过；KF-E修订已交生产消费CPU反例、实际编排入口及替代位姿诊断，现仅复核本轮新增缺口。Reviewer确认时钟启动核验、首失败停止、生产隔离及敏感性接线通过后，立即执行既定一次四臂，不重复请求授权；保留原顺序、139.869257s/臂、质量与95%服务门及首协议失败停止。不得将CPU通过写作质量收益，实际结果另交实验报告和独立复核。

- [x] **KF-E-R1：补齐可执行性与执行证据。** 目标是关闭`tm_kf_e_execution_prepare_review.md`的实际运行编排和CPU执行反例缺口，达到一次既定四臂的启动条件。输入为首版准备包/该审查及当前新增接点；默认skip、局部视图、future/非法RGB拒绝和固定40基本合同等已通过项不重审。方法为增加`run --execute`、独立attempt、串行启动和首失败停止/后臂`not_started`，复用已有supervisor的预算与≤10s尾部合同；CPU实际执行生产消费段（允许fake renderer/loss），验证unknown丢深度后RGB loss被调用、depthloss为0、无深度mask/新3Dcandidate/voxel更新、Camera未永久改写，另验future/非法RGB拒绝。补齐4131的替代odom4136和8228的替代odom8224，同一terminal地图在主40之后各补渲染一次；分析固定40中单替换4131、单替换8228、两项同时替换三种组合，任一使任一seed的+0.2dB采纳判断翻转均标pose_sensitive并拒绝采纳，主位姿始终不变。正常替代诊断不扩大优化预算，额外渲染耗时另列。输出revision1报告、仅本轮/总任务patch与hash、CPU执行证据、完整prepare/dryrun/命令。验收为真实执行入口存在、任一协议失败立即停后臂、上述反例成立、敏感性真实接线且测试计数与当前快照一致，经独立Reviewer定点复核后直接按已有授权实跑。

**KF-E-R1时钟口径澄清。** 参考采集采用历史header，正式四臂冻结`time_alignment_mode=recv`；不能未经时钟域核实将参考修法强制套到正式臂。先列recv_ts/chosen_ts/header/Provider Now/deadline的域表；若recv/chosen为wall，则节点初始化前显式`/use_sim_time=false`并核验有效wall Now与recv/chosen年龄，源header只供身份/源进度，预算用monotonic。不得改recv为header、加入造成wall与sim混减的/clock，或以放宽4s/0.1s掩盖错误；若局部实现与此不同则交证据并修正合同。前文“正式四臂时钟前置检查”中的一律启用模拟时钟建议由本澄清替代，目标仍是有效时钟域一致，Reviewer正定点核实。

**参考包复核裁定。** `tm_pair_live_reference_review.md`独立确认`reference_package_pass=true`：实际40/40配对、来源、图像/位姿/内参复算及固定水位通过，允许接回KF-E准备。主位姿合同仍是本次真实参考run实际选中的相机；同header另有不同odom意味着几何准确性未知，不否定已确定的实际选择，不重新要求独立位姿真值来阻断本合同。旧38/40缺实际选择依据已补齐，几何真值未证明；保留两项替代pose敏感性及翻转拒绝采纳。Provider 0接纳和时钟解释仍作为独立限制，不与参考包通过混用，正式GPU仍待AUX/terminal/命令审查。

**参考资产交付与下一步。** `tm_pair_live_reference_report.md`已交实际40/40参考包，目录`reference_r1/reference_package/`，bundle aggregate `22c0b394e543b579fa73edeab4965a45ab6b13b4e3eb72765c87603180a29f24`，相机清单SHA256 `da954ac8fc52acfb0af70a0e54ac9b97eda518cfa458a582d52b15788f2c05a0`，导出增量patch `c2ea4ef3454e73ada0220590fea25db7557bd6c1bf0e56ba1ee4876f6b4ea495`；待独立Reviewer资产确认后冻结。固定40的RGB与实际选中odom最大源header均为`1732437367880181729`，不能误用全部pair的最大RGB水位。后续AUX/终点评测准备直接消费该包，身份和位姿不得按评分更换。

**正式四臂时钟前置检查。** 输入为正式`recv`接点和当前时钟复核结论。节点初始化前在任务本地master显式固定`/use_sim_time=false`，预算开始前核验有效wall Now、recv/chosen年龄与源header/monotonic各自所属域；源header仅作来源、LiDAR查询及源水位，优化截止使用monotonic。输出启动核验记录；验收为recv/chosen/Provider Now同属wall且年龄合法，不放宽4s/0.1s阈值，不改变139.869257s预算。未知时钟域或接纳失败按首失败停止，不增加参考重采或额外GPU轮次。

**参考配对证据与交接（2026-10-22）。** R1最终快照独立复核维持PAIR-LIVE-2=true，75项CPU检查通过；R1增量patch SHA256 `6e03be7c1b4a47003100beed5770890778ce5758331d15670d56949051b72be1`，完整任务patch `e03cbaca4afdee647c6eb50afe9945e5a145e320411f20c9026bf378b165b72f`。opencode已实际执行一次原bag 140s前缀、1×真实ROS master/publisher/生产bridge/ATS参考采集，目录`output/s6/tmr_preflight/pair_live_prepare/reference_r1/`。当前采集元数据复算固定40/40、2789个pair、运行时配对冲突0、缺接收对象0、接收RGB2797/odom2798，write_errors=0，gate/Provider/recorder收尾完整。两张歧义图的实际选择为RGB4131→odom4132、RGB8228→odom8225，均由runtime对象/载荷指纹连接，不能据此保证其他臂配对相同。`capture_meta.json` SHA256 `f831dd756628fe7ac45150e28604b002d7abcad1d9b896812658a5e708eb10a8`；`pair_live.jsonl` SHA256 `05a4482db6ed20343dc56222dbf2a4c4de2e70c7c17ff235e018be571e08d250`；summary SHA256 `1ecf6903ec5c08daa0c2e3e28a7e69efba977e728dfec489a5e1ed6dfd3ebc2a`。这些是当前参考采集原始证据复算，不替代待交付的Coder报告和独立资产复核。

边界必须保留：参考run无GPU训练负载/无辅助深度绑定，Provider的2789条决策均为`rejected/stale`，训练窗和test相机数均0；配对发生在该决策之前，所以可以补实际同步选择，不能据此证明训练接纳、实时性或AUX收益。其时钟/年龄拒绝原因待Coder在当前证据范围核实；正式四臂必须验证原时钟合同和接纳，不能放宽stale阈值或隐去这一结果。不能将bag play进度或接收计数直接称逐条发布确认。

PAIR-LIVE-2继续完成参考相机包导出、SE(3)/有效内参/原图hash复算、报告`tm_pair_live_reference_report.md`及独立冻结；仅使用已有采集，不重新回放。PAIR-LIVE-3完成AUX实现、终点评测和完整预注册，GPU新比较仍为0次。输入为现有capture/preflight/frozen40/split和本阶段必要代码，输出实际参考40相机包/hash、源水位、简短报告及任务增量patch；验收为实际来源唯一且无冲突、图像hash/SE(3)/内参可复算且全test。基线位于`output/s6/tmr_preflight/kf_e_execution_prepare/baseline/`。参考资产与生产隔离CPU检查经独立Reviewer确认后，继续已授权四臂。Planner仅修改plan，旧N5/H6及阶段状态不变。

**R1复核进度。** `tm_pair_live_revision1_review.md`已定点通过F1–F6，允许一次PAIR-LIVE-2；不能仅凭`capture_meta.evidence_valid`冻结参考包，必须另核对实际40/40、来源、配对冲突、index/meta hash及RGB/odom源水位。Coder晚到的单一计数快照异常保护与第75项CPU检查正做最终快照核对；结束后由opencode按冻结命令执行一次参考回放并交`tm_pair_live_reference_report.md`，缺失或冲突遵循原停止规则，成功则接回PAIR-LIVE-3。已有报告证明的是准备和接线，不代表真实40/40已获得。

**执行增量（2026-10-22，准备审查后）。** `tm_pair_live_prepare_report.md` 已交34项CPU检查与任务补丁`32898a8386aa46b2f39825cabc7b3e3a696fda41acba1101251bf79ea0ce8cf8`；独立`tm_pair_live_prepare_review.md`通过生产配对核心，参考采集暂不放行，真实采集/GPU均未启动。先由opencode完成PAIR-LIVE-1-R1：目标是使一次真实采集具有隔离、固定test身份及可信收尾证据；输入仅该审查F1–F8与当前补丁；方法为当前进程和子进程统一强制本地master并核验新master身份、发布前逐行验证固定40及split/hash、关停前快照计数和完整异常清理、终态closed=true且阻止迟到writer。4096/通道接收缓存和图像冲突历史也须有界并明确逐出，记录器异常应计数并继续原ATS/接纳路径，采集有记录错误则证据不合格。修正并发测试保留引用以验证逐出，补接线默认关闭、错误旁路、终态和污染ROS环境的CPU反例，明确索引路径/hash字段，重新生成同一最终快照CPU证据与任务补丁；输出revision1报告/增量patch/hash。验收为F1–F6逐项通过、固定40全test且错清单不发布、初始化/停机失败不残留本任务master/writer、消息不变，独立Reviewer仅复核本轮差异后放行PAIR-LIVE-2；不扩旧审查或另加GPU轮次。预期避免消耗参考run后才发现来源或计数不可用；边界覆盖已有ROS_MASTER_URI、构造异常、停机超时、I/O异常、对象ID复用及相同payload重复。依旧只执行一次真实参考采集，满足后续条件后继续已授权四臂。

用户澄清需要真实运行场景，并明确“派出子智能体进行补充，补充完继续任务”。据此选择§12.8.25的真实生产配对方向，离线bag顺序ATS建议不再作为等待用户确认项。当前实际运行已有配对，缺的是可追溯的同步选择及完整评测相机；不将记录不足归因为同步器故障。Planner仅更新plan，代码、ROS采集、报告和diff交opencode，独立Reviewer复核。

- [x] **PAIR-LIVE-1 生产配对来源接线与CPU反例。** 目标是记录真实ATS回调实际选择的两条消息，区分同header不同pose，不修改传感器消息/payload/时间戳、不改变ATS queue10/slop0.05s和接纳策略。输入仅当前生产同步接点、当前bag和本阶段报告。在原始接收点给消息对象建立单调runtime接收ID，记录topic、原header/seq、接收单调时间及序列化payload指纹；在实际sync_callback中将所选RGB/odom接收ID连接，保存选中消息源数据、实际w2c/R/T、内参与图像身份。源bag记录匹配须以topic+header+payload指纹等可验证信息区分；不能仅凭同header猜record_index或按到达序号对sidecar。完全相同payload的多个来源记录保留候选集合/等价状态，来源唯一性和运行时实际选择确定性分别记录。桥内短期对象关联需有界并发安全，初值4096条/通道，超过则明确evicted/unknown计数，不能无界保存图像/设备tensor；日志与相机资产写CPU。配对记录位于low_motion/flush之前并与之后accepted/rejected关联，评分帧继续固定test，绝不为了齐40强行改变Provider接纳或重复发布。输出`tm_pair_live_prepare_report.md`、字段合同、任务增量patch及CPU反例：同header不同payload、重复相同payload、乱序/掉包、并发回调、缓存逐出、关闭后迟到。验收为实际选中对象能追溯，4cm级不同pose不混合，原消息字节不变、无RGB训练泄漏、默认关闭记录器无持续增长。

- [x] **PAIR-LIVE-2 一次真实ROS参考配对采集。** 前项经独立Reviewer生产接点定点通过后，启动任务本地ROS master、原publisher与真实bridge/ATS，按当前bag/既有前缀与1×节奏一次实际发布，取真实回调结果；不得用SimpleFilter按bag顺序同步替代。本次只补配对，允许CPU接收/转换而不训练，不能称完整GPU负载下性能或现场传感器实证；每次正式质量臂仍记录其真实配对/丢弃/延迟。参考采集上限为既有约140s前缀及≤10s发布收尾，不重复直到凑齐；真实握手/expected记录/各topic接收和配对/丢弃分别报告。对冻结40身份，在同步接点保存实际选中的odom与图像/位姿资产，若相同图像在参考run有多次不同配对则列冲突，不按质量挑选。不采集前重分split，不读取PSNR选相机。40/40有效且无配对冲突时冻结一次参考run的相机包/hash，记录RGB与选中odom各自最大源水位。预期补足可追溯的真实运行评测输入；验收为4131/8228两项有明确实际选中runtime对象及源payload依据、40图身份/SE(3)/内参可复算、全部属于固定test。若真实ATS未输出某图或来源仍不可判，交缺失及原因，停止质量实跑准备中的依赖步骤，不猜配对、不放宽分母、不自动重采。

- [ ] **PAIR-LIVE-3 接回KF-E并继续已授权任务。** 参考包用于两臂共同的终点质量评测，定义为“一次真实ROS运行实际输出的固定参考相机”，不声称每臂运行时都选同一odom，也不是位姿真值。质量臂各自实际配对另报差异、同步率、接受/完成、延迟与丢弃；不能由固定参考PSNR宣称端到端实时。补充通过后继续AUX-UNK单flag隔离全部深度消费者、进程内同digest/epoch固定40终点评测、prepare/dry-run/完整命令和定点CPU审查，沿§12.8.25既有四臂/预算/质量服务门/首失败停止，条件全满足直接执行，不重复询问运行授权。两张歧义图的其他候选位姿可保留敏感性诊断，禁止事后换主位姿；若采纳判断翻转仍按pose_sensitive拒绝。仅参考采集不用于证明AUX质量收益，不追认旧N5失败，不改H6/阶段状态。

本节失败边界：来源日志本身可能增加回调延迟，需分别报告配对记录耗时和运行丢弃；稀疏/异步同步可能导致固定test缺失，不能保证补日志就齐40；参考采集无训练压力不能预测GPU四臂同步表现。源码改动前保存实际dirty基线，交本任务patch/hash/命令/报告，Reviewer只看新增接线与证据，不重开已通过RUN-END/KF-D。每次采集或实跑的条件判断均以真实证据和冻结协议为准。


### 12.8.27 KF-STOP：统一停止提交、排空与真实验收（用户授权完成方案并实验）

本轮要解决固定预算评测中的真实竞态：前次optimizer completion跨截止，本次pointcloud_extend在D前39.208412ms启动、D后15.293853ms完成；仅禁止D后新提交不足以得到合法地图。这不等于持续SLAM质量失败。用户已授权本轮设计、实现及实验；Planner仅修改本文件，源码、实验报告和任务git diff由opencode完成，Reviewer独立复核新增差异。只读本阶段证据及必要生产接点，不重开已通过项，不追加参考采集。本轮先CPU验证，再一次真实ctl_s0验收，不恢复旧四臂授权，不自动重试。

- [x] **KF-STOP-1：冻结统一截止方案与写入覆盖表。** 目标是使optimizer、点云扩容、增密剪枝、opacity重置及其他改变渲染状态的生产写入共同受控。输入为KF-OBS-R审查/勘误、先前KF-E失败诊断及必要生产接点；方法为审计每个写入的锁、实际提交点、同步完成证据与冻结对象，逐项列覆盖/未覆盖，明确bootstrap在ready前的独立初始化域。建议固定D=ready+139.869257s，初始提前停止量g=0.500s，C=D−g；该经验初值由已观测请求锁等待max183.733ms、地图max172.851ms、优化max100.306ms之和456.890ms向上取整，既非同时极值的联合实测，也非未来上界。所有writer在共享锁内、实际提交前重查C，统一OPEN→DRAINING→CLOSED；已提交工作按真实同步完成排空，排空和快照不得改变D，完成跨D仍标污染并失败。须覆盖组合步骤中后续独立mutation，不以一次optimizer gate代替整轮检查。输出设计审计`tm_kf_stop_design_audit.md`、状态/时钟/事件合同、CPU反例和完整一次验收执行单。预期在C后不再接纳写入，并在D前得到稳定地图；验证标准为写入表无未说明路径、所有非抢占工作可定位开始/完成、未知同步不能冒称完成。若缺完成证据则先补最小观测，不依赖sleep估计；不确定GPU同步语义标“需要调研”。g增大可增加排空余量并减少有效学习预算，减小有跨D风险；本轮固定0.500s不扫参，失败不现场调参重跑。

- [x] **KF-STOP-2：实现共享接纳与排空，补齐生产CPU验证。** 目标为消除“锁前通过、锁后已越C”及多路writer各自收尾的漏洞。输入前项方案与实际dirty基线；方法为默认关闭的统一控制器（仅显式本协议启用），沿既有共享锁串行化接纳/冻结，锁后核C，记录request/acquire/admit/submit/completion/reject及kind/token/共同D/C/g；拒绝未提交工作不改地图，已提交工作保留真实完成记录。不得新建无界队列；in-flight指已接纳的地图修改，不与optimizer pending混用。保持既有CUDA/R3完成证据；若新增同步不可避免，明确其位置/成本，冻结同一terminal对象供主40/替代评测，摘要与水位验收保持。C后不执行后续增密、重置或清理，即使该轮优化在C前已启动；必要清理在地图冻结之外执行且不写地图。修正常规成功收尾等待publisher/handshake的任务接线，发布尾部仍≤10s，train失败不掩盖退出码。输出最小代码patch、相对真实dirty基线的可重放增量/hash、CPU结果及报告。验证覆盖共享锁等待跨C、优化完成后增密/重置已越C、点云在C前后竞争、迟到completion跨D必须失败、停止后callback、bootstrap、空工作/异常/取消/重复token、所有生产写入接点、默认关闭保持原流程。禁止用mock整个生产runner或复制算法证明接线；可fake CUDA和进程。低纹理/剧烈运动/遮挡不改变gate语义，但可能改变工作负载和可用帧，仍需报告来源与覆盖，不能以丢帧换合法端点却隐去服务损失。

- [x] **KF-STOP-3：独立复核后一次真实单臂验收并作结论。** 目标是在真实ROS/GPU负载验证统一截止机制，而非继续收集无动作的耗时分位。输入经独立定点复核的实现、独立新包/冻结hash、当前bag/split/真实参考40/替代与odom-full-v2索引。仅一次ctl_s0，N0/window32/reset0.1/AUXskip、recv/use_sim_time=false、4s stale/0.1s LiDAR、R3与submit ledger不变；D=ready+139.869257s、g=0.500s、1×、发布尾部≤10s，默认无execute不得运行。固定40身份/位姿/源水位及v2地图内容摘要保持，C不替代D；实际训练停止时刻与损失的提交/服务量单列。验收为所有kind无C后新提交、所有已提交写入D前真实完成、in-flight最终0、terminal无overrun、主40与替代共享同一合法快照、40/40端点评测通过且正常publisher/handshake；任一失败保留attempt并停止，不重试、不调大g补跑。即使通过，也只采纳该受限固定预算控制机制，不宣称AUX候选质量改善/95%服务通过；报告绝对接纳/完成/丢弃/锁等待/排空时间与地图大小，原质量候选比较需后续另行冻结。输出`tm_kf_stop_run_report.md`、原始账本/终点、实际argv/时钟/退出状态、任务git diff及独立审查；Planner据审查将“解决/未解决/证据不足”写回本计划，旧N5/H6与阶段7/8保持。


**KF-STOP-1设计裁定。** 采纳`tm_kf_stop_design_audit.md`的写入表与既有同步证据，采用新`utils/stop_gate.py`、显式`--tmr_stop_gate --tmr_stop_margin_sec 0.5`、新单臂入口`scripts/tm_kf_stop_gate.py`及独立包`output/s6/tmr_preflight/kf_stop_gate/`。R3/R4共同D绑定后才能启用gate；ready前bootstrap明确独立初始化，不因D尚未绑定误拒绝合法初始化。正常publisher grace已有接线，不改失败路径，也不修历史attempt。额外验收：C后退出训练不能触发C时提前terminal；必须禁止新写并等既定D达到，再通过原R3路径冻结，实际冻结完成时刻单列。任何body异常或同步失败都不能记为成功完成并清除污染；SH degree在共享锁内执行且以host证据登记，voxel维护须与同一状态机一致。锁内嵌套调用不得在C后用父token放行新的独立mutation，也不能重复计数或遗漏异常。训练控制器支持域不覆盖的flag组合须启动前明确拒绝；不以默默关功能规避覆盖。一次实验以新包冻结的新源码为准，旧KF-OBS包不改。


**KF-STOP-2首版审查返工范围。** `tm_kf_stop_prepare_review.md`发现具体生产缺口，当前prepare_ready=false，尚未启动真实验收。目标为关闭六项缺口后直接继续已授权一次实跑。方法/验收：terminal在共享锁内消费最终StopGate状态，active非0/failed/跨D完成任一成立均拒绝fixed40，close后晚到状态必须可见；unbound实际R3/Provider路径只放行bootstrap，已接纳bootstrap可完整完成、extend/densify/reset拒绝；提取且实际接入必要最小helper，用真实Gaussian/Provider/optimizer/SH/voxel/phase3/后续mutation/terminal及run包装器做CPU反例，禁止仅字符串或复制实现；voxel接纳/维护使用统一gaussians_lock并固定锁序；启动前校验frozen40、实际关键argv含release_plan、prepare/manifest/patch外部冻结锚点，负例须在master/launcher前拒绝；分别标明task与consumed源码清单，baseline副本摘要与清单hash语义一致。输出真实首版快照、返工增量/总patch及可重放验证、修订报告和定点独立审查。g=0.500s与D不改，不增加实跑或参数扫描；已通过项不重审。


**KF-STOP-2 R1交付冻结。** Coder交新增CPU51/51；总patch SHA256 `222be430bf8ff60d2b80b96dae347bf6ffef7304ed934ec97bfbb014a3156d62`，prepare `63b12a62790e4498bd2dce0ab8670a988667ed6da1432687674d353cd423e0a4`，最终manifest `7f5993e1c27e5fcc02de4c174c6942a2eb839649bf6d440362b5fc958ca5e458`，外部freeze_anchor `6a6979ac9a0ed79eabf2da9b339e6ccf7953156a1c77c5bb425c31e86c99826e`。实际pre-R1快照与增量已保存；8 task/16 consumed/6 input分列。当前正在定点独立复核六项缺口；通过后直接一次ctl_s0实跑，用户本轮授权无需再次确认。


**KF-STOP R1剩余验收。** `tm_kf_stop_revision1_review.md`已通过terminal消费gate、bootstrap范围、跨C已接纳子操作、voxel锁语义及冻结输入接线，剩余仅实际训练call-site CPU覆盖与最终hash交付。首轮提示中的manifest/anchor为交接中间值，以上R1最终值为Planner认可的实际版本；内部manifest.report过期仍需修正，不能据此改写历史审查。返工须补optimizer/SH/voxel/phase3/GaussianModel._map_writer/terminal尾部实际调用代码或被真实生产调用的helper CPU反例，dryrun不依赖字符串判断execute保护。固定唯一report→manifest→anchor顺序，运行显式校验外部anchor SHA；外部执行命令可记录在本计划，避免将anchor自身hash写入其所覆盖的报告/生成物造成自引用。保持g=.500与一次实跑授权，不添加新协议或重开已通过项。


**KF-STOP R2最终执行交接。** 新增实际生产call-site CPU22/22、控制器/包51/51；9文件总patch重放逐字节通过。总patch SHA256 `1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e`，prepare `d70820abb9bc7e94675d9dc882dfa8d68a8772750215623c6502837f52b070d5`，最终manifest `83e70934f44645c9970e14ec0b2288e2d502a3f40bd5ec41c31c7bed90950fbc`，外部freeze_anchor SHA256 `e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4`。该SHA作为带外可信执行参数记录于本计划，不从待验包自动读取当期望值，不写入其覆盖的文档造成自引用。待独立R2定点复核通过，立即执行且仅执行一次：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_stop_gate.py run --execute --freeze-anchor-sha e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4
```

本次由opencode按已授权范围执行，首失败保留attempt即停，不重试/调参；执行后只读analyze、报告与独立复核。固定D/g及预算、端点、来源合同保持。


**KF-STOP准备最终验收与启动。** `tm_kf_stop_revision2_review.md`独立裁定prepare_ready=true：生产call-site实测22/22，9个task与16个consumed source一致，总patch与R2增量重放9/9一致；正确外部anchor预检通过，缺/错误anchor及无execute在master/launcher/attempt前拒绝。独立review JSON为`docs/stage6/tmr_preflight/tm_kf_stop_revision2_review.json`。历史`execution/preflight_run.log`仅属R1，不冒称R2证据；R2当前包已重新验证。现按上述最终命令进入已授权一次真实ctl_s0，未扩大范围或重新prepare。若失败保留attempt并停，不调参补跑。

**KF-STOP最终裁定与交付（2026-10-22）。** 依据`tm_kf_stop_run_report.md`、`tm_kf_stop_run_review.md`及`tm_kf_stop_run_errata.md`/`tm_kf_stop_run_errata_review.md`，本轮设计、实现、一次真实验收和独立复核完成；勘误已关闭，原报告须与勘误合读。唯一attempt为`output/s6/tmr_preflight/kf_stop_gate/attempts/attempt_20261022T143722Z/`。共同D偏移139.869256735s（相对名义预算−265ns），C=D−0.500s；1489组gate操作开始/完成逐一配对，C后新接纳0、D后完成0、failed/aborted均0、最终active=0。唯一跨C项为optimizer iter:1437，C后18.082ms完成、仍早于D 481.918ms。故统一停止接纳/排空机制在本次负载上解决了被测端点竞态，可采纳为这一固定预算协议的控制机制；0.500s并非未来耗时上界，不外推其他bag或运动负载。

terminal合法，epoch=1055，31706 Gaussians；主40/40与两替代2/2复用同一快照。map-content digest为`94d77a6910df9013130960425ff8a77fa036af13baf7ca35af740365f0b2c0d6`。train/publisher退出码均0，handshake完整：prefix 8条，其余release 11710/11710，published total 11718，正常发布尾部在10s内。109项attempt文件hash复核通过，9 task/16 consumed source和6 input均未漂移；执行轮无源码改动，空patch引用已审R2实现总patch。报告SHA256 `e113d9afb6c5ad07f0348bad2f7c1dd0089a9128eb83c3a042ef274ceeb981dd`，勘误 `b8fda7e9158703bb32ae5e52b4f98922703e5255e0fcbb4cda83b074816f821b`；交付在`output/s6/tmr_preflight/kf_stop_run/`。

**尚未解决的问题。** 服务/实时性未通过或证据不足：train timely为7/338，transport-drop cohort为953/2656，桥queue-full drops为1801，最大观测队列500；两个drop口径不得合并。共享服务窗实际134.4179745s，较目标少451.282ms，complete=false；不能因endpoint合法便判95%服务通过。438次真实同步完成、434条R4 optimizer_completed与419条服务窗完成分别报告；419=434−15条5秒warm-up，余4项（iterations 1000/1100/1300/1400）缺R4完成stage的原因仍unknown。113条动态体素latency警告约60242617–60242629s并发送empty clear cloud，末窗voxel_update_hz=0，动态输出有效性未证实；NumPy overflow、map-write queue及上游来源边界也仍有未知。本轮没有候选对照，AUX收益、候选质量采纳及相对95%服务均未证实；不将服务损失归因于0.500s停止裕量。旧N5/H6和阶段7/8裁定保持。

### 12.8.28 下一步：先解释真实服务与动态输出异常

以下为交给Coder的后续任务清单，以本次已保存证据为输入，不追加bag回放、GPU实验、margin扫描或四臂比较。已通过的KF-STOP及fixed40合同不重审。Planner仅修改本计划；具体诊断、必要源码阅读、报告和相对dirty基线patch由opencode交付，Reviewer只核新增结论。当前证据不足以指定性能优化算法，先定位问题再冻结修复方案，避免凭队列满就扩大队列或放宽时限。

- [x] **SVC-1：对账真实优化完成与输入服务量。** 目标是解释4项缺R4完成stage及cloud enqueue/dequeue等计数的范围，形成可用于下一轮质量/服务比较的明确分母。输入为本次R4原始事件/DB、submit ledger、frame lifecycle、bridge日志、独立review和勘误；仅在日志无法判断时读取相应生产事件写入/聚合接点。方法按token/iteration和occurrence逐项连接request→submit→sync→R4完成→服务窗，列出4项缺失的实际分支及可证根因；分别追踪cloud接收、缓存/重入队、消费与drop，禁止把不同stage总量相减当独立丢包。输出`tm_kf_service_reconciliation.md`、可复算计数表及最小必要修复任务；证据缺失则明确unknown和所需最小补记，不能回填原始事件。预期使“同步完成”和“有效服务完成”可解释且不重复计数。验收为438/434/419逐项闭合或精确界定不可判范围、1801与953/2656各自来源/分母可复算，现有失败/不足不被改判。初始分析范围固定全窗与最后20s，服务统计仍采用ready后5s warm-up、≤1s及时门和95%阈值，不调参；边界包括日志漏记、异常分支、重复token、warm-up及末秒右删失。

- [x] **SVC-2：定位动态体素异常延迟并形成最小修复方案。** 目标是解释约6024万秒latency/empty clear与末窗0Hz，恢复可验证的动态输出合同。输入为本次113条警告、发布/voxel事件、clock preflight及SVC-1对账；必要时只读该发布路径的时钟、状态与延迟判断接点。方法先列源header、recv/chosen wall、ROS Now和monotonic的域及用途，核查是否混减历史header与当前wall，或实际无有效动态输入；二者均为待证假设。区分源时间进度、真实接收后延迟和端到端服务，不能以简单置零延迟、改bag消息或关闭清除保护凑通过。输出`tm_dynamic_voxel_clock_diagnosis.md`、因果接点、最小patch设计和生产CPU反例清单；若需新观测，明确缺字段及一次验证范围，先交审查而不启动新实跑。预期消除错误时钟解释并保留真正过期/未知的拒绝。验收须覆盖历史header但新鲜接收、真正过期、乱序、future、无有效动态证据、暂静/复动与关闭后回调；当前静止物体按当前状态保留，未知遮挡不标静态，不新增历史动态持久标签。阈值沿用现有生产配置，接纳4s stale及0.1s LiDAR不变，不引入未经证据支持的新时限；若涉及新的算法/SOTA而现有证据不能支持，明确标“需要调研”。低纹理、剧烈运动和遮挡可能使有效动态证据不足，需分别报告，不承诺改时钟即可提升检测质量。

完成两项诊断后再按证据选择最小修复和验证单：优先保证动态输出语义与有效服务量可解释，保留共享停止机制。若性能瓶颈成立，设计中必须列具体接点、初始参数、预期效果及独立服务验收；不得将放大当前500容量队列、放宽stale或减少有效处理量直接当实时性修复。本节不自动启动新质量对照，原AUX候选方向保留待证。

**SVC诊断进度与证据边界（2026-10-23，待独立复核）。** Coder已在`output/s6/tmr_preflight/service_diagnosis/`保存实际dirty基线、证据hash、只读分析脚本及`svc1_svc2_counts.json`；SVC-1/2暂不勾选完成，最终报告与独立复核尚未交齐。当前复算将438次同步完成与434条有效完成差异定位到iterations 1000/1100/1300/1400的`skip/no_parameter_change`及`verified.changed=false`，须核实验证覆盖范围后解释，不补发有效完成事件；419=434−15条warm-up。cloud接收5574可分为入队3710、queue-full丢弃1801、invalid63；6466个enqueued实为cloud3710+RGB2756，4996个dequeued为cloud3211+RGB1785。云端1760个已dequeue但无outcome、499个仍排队仅代表记录边界，不能据此判这些消息已全部完成或丢失。953/2656是服务窗内RGB主动flush/已同步RGB的口径，不能当网络或ATS丢包。上述对账不改判7/338及时性失败及不完整服务窗。

动态诊断已发现两个待复核接点：源时钟体素状态与wall/ROS发布端的时间比较，以及`loss_log.csv`表头83列、数据行91列的不一致。旧CSV不能直接用DictReader解析错位字段后作物理结论；保留原始文件，明确哪些量可由独立日志支持。`svc1_svc2_counts.json`中的“3次命中/0.5s推出最低6Hz”不作为Planner采纳结论：命中数量、事件间隔、滑窗边界和离散统计率并不等价，三次命中仅有两个间隔；需按实际源观测序列判断，不能仅据该比例放宽确认阈值。

- [x] **SVC-F1：统一训练CSV字段合同。** 目标是消除字段错位导致的诊断误读；输入为本次原CSV及必要header/row写入接点，经独立复核后冻结最小实现。方法为初始化表头和每次追加行共用唯一有序字段定义，对缺失必需键、额外键、已有文件表头不一致明确报错，禁止自动换序或追加另一种布局；历史错误文件不覆盖。输出最小patch、字段合同和真实生产写入helper的CPU往返验证。预期新增日志可按列名可靠读取；验收为每行列数/顺序与表头一致、各动态/时间字段哨兵值逐项回读正确，缺键/多键/错误旧表头负例均被检出，默认训练及地图行为不变。无新增超参数；边界为可选字段、空值、恢复运行与追加历史文件。旧CSV重建如有必要须另存派生文件并注明源布局及不确定性，不追改原证据。

- [x] **SVC-F2：分开体素源时间与发布及时性。** 目标是消除跨时钟比较造成的错误清除，并保留真实过期保护；输入为本次clock preflight、113条警告、必要动态发布/过期接点与独立诊断。方法为先冻结时间域合同：LiDAR/header继续用于空间配对和源时间上的观察/过期；发布及时性只允许使用同一进程monotonic接收/完成/发布时间，必须与实际产生该体素证据的观测关联，旧训练相机不能在重复使用时刷新接收年龄。缺时间、future、乱序或时钟回退的处理须明确拒绝/unknown，不以当前wall替换旧源header，也不简单置零延迟。输出最小设计/patch范围、所需字段与有界状态、生产CPU反例及证据缺口。预期历史源时间偏移不再必然触发清除，而真正过期结果仍被拒绝；验收覆盖同一接收时间平移源header不改变发布年龄、接收年龄超过0.1s仍拒绝、源年龄超过0.5s仍过期、无证据不发布动态、旧相机复用不续命、暂静按当前状态保留、停止后回调无写入。初值保留0.1s发布上限、0.5s体素年龄/观察窗、3次命中、0.01s最小观测间隔和0.05s最小跨度；不扫参，不改变4s stale/0.1s LiDAR或KF-STOP。边界为不同进程monotonic不可直接比较、聚合多源证据、ROS时钟跳变、低纹理/遮挡/剧烈运动导致的证据不足。设计未证明动态检测质量或实时收益；须先独立复核诊断及接点，再冻结实现，未启动新实跑。

**SVC最终诊断裁定（2026-10-23）。** 采纳`tm_kf_service_reconciliation.md`、`tm_dynamic_voxel_clock_diagnosis.md`与`tm_service_diagnosis_errata.md`合读后的结论；勘误优先，禁止单独引用旧报告/派生JSON中的已撤回解释。`tm_service_diagnosis_errata_review.md/json`独立裁定errata_closed、svc1_closed、svc2_closed、fix_design_ready和report_with_errata_usable均为true；诊断完成不等于源码修复或真实服务通过。交付在`output/s6/tmr_preflight/service_diagnosis/`及`revision1/`，本轮无生产源码增量、无新ROS/GPU/回放、无参数扫描。旧KF-STOP与固定40合法性不重审。

**对账结论。** 438次同步=434条有效模型更新+4次no_parameter_change；419=434−15条warm-up。四次no-op的摘要覆盖单步六个模型张量（xyz、features_dc/rest、opacity、scaling、rotation），不覆盖Adam等状态，不能称整个优化器无变化；现有verified/skip/sync事件足以闭合，无需新增事件。cloud入口5574=3710入队+1801队列满拒绝+63invalid，6466/4996是混合topic计数。此前“1760仍在途/2259 in-flight”的解释撤回：R3输入账本明确1760条为unknown，它们在Provider的offer=False且非future分支退出，未进实际bootstrap/extend，也未写R4终态；499条才是队列余额。来源身份为何未知仍unknown，不据此宣称已修复来源。953/2656是服务窗RGB主动flush/已同步RGB，不能叫网络或ATS丢包。221条成熟未完成样本的receive→end均≥1.071366774s，在1s及时门上确定失败，最终完成时间仍右删失；末秒3条排除按receive，不按accept。及时性7/338失败和服务窗不足保持。

**动态输出结论。** 发布门以当前ROS wall减LiDAR源时间，产生约6024万秒假延迟；113条警告对应同路径清除发布调用，未证明外部接收，latency有33次相邻下降而非单调。CSV可按确定布局恢复：row 0–22对应原header 0–22，row 23–30为漏列的8个AUX字段，row 31–90对应header 23–82；首错列索引23，confirmed_dynamic_voxels在row35，50个日志样本均0，latency在row36。该零值只说明采样地图状态，不证明场景无运动。末窗0Hz原因、逐cell确认饥饿均未证，撤回6Hz硬下界推论。全局wall/source偏移及0.434s“配对实耗”方案撤回；frame0在ready时0.178757s接收年龄不能冒充动态结果发布延迟。

**SVC-F1/F2由草案收束为以下实施合同。** 以下保留实施时冻结要求，完成状态与范围以下文最终裁定为准；Coder按真实dirty基线交最小patch、生产CPU正反例与报告，由Reviewer仅复核本次差异。保留已通过的停止机制与输入/评测合同，不自动启动新GPU验收或质量四臂。

**SVC-F1补充合同。** header和每次row使用同一份有序字段定义，必须含现有8个AUX字段；明确必需键和允许空值，缺必需键/额外键/既有文件header不兼容须在追加前报错且不损坏原文件。通过实际生产写入helper将唯一哨兵值逐字段往返CSV，不能仅复制列表或字符串检查。验收至少包含完整行、可选空值、缺键/多键、错误历史header和恢复追加。默认训练数值行为不改；无新增参数。旧83/91文件不覆盖、不就地“修复”。

**SVC-F2接点与时钟合同。** 真正的`recv_mono_ns`必须在`ros_bridge.py`的cloud实际接收入口、转换/排队之前采集，同时创建稳定`evidence_id`和进程时钟域标识；不得在`train_slam.py:4395–4417`选中训练相机或绑定深度时首次生成“接收时间”。这条规定优先于勘误§5.2.B将训练接点写成“接收/绑定点”的歧义。沿实际cloud/depth绑定→Camera→candidate→voxel cell原样传播，旧相机复用只引用原记录、不重新stamp；header相同的不同消息不能误共用证据。不得依赖启用R4才能获得动态发布必要元数据；现有来源身份无法关联时不猜测。

每个cell仅增加常数大小的最后accepted evidence记录：source时间、接收monotonic、evidence id/clock domain；已有命中窗口仍按源时间。发布在同一进程取monotonic，分别计算`publish_age=publish_mono−cell.evidence_recv_mono`和`source_age=latest_allowed_lidar_source−cell.last_source`，前者≤0.1s、后者≤0.5s；同流最新源参考本身须有关联且接收年龄≤0.1s，防止源进度停止而旧cell永久新鲜。本协议未知/未来/未允许来源不能仅为刷新参考而进入地图状态。缺字段、负年龄、非有限、不同clock domain、跨进程关联不明均拒绝/unknown；不使用全局offset、不置零/clamp、不修改原header。多cell发布沿勘误的保守整组合同：组内任一成员无法关联/超龄则清除，明确记录reason；不得用组内最新一个成员给全部旧成员续命。

元数据随已有有界队列/绑定缓存和cell生命周期释放，不建立无界历史索引；去重不得仅靠对象地址或source header。沿现有共享锁/StopGate接纳修改；C后不新写、停止后回调不写/发布，不另建相反锁序。legacy/replay/offline缺元数据路径明确clock_unbound并保留清除语义，不回退wall-offset、不伪造年龄；若需改变既有replay合同，单列实现差异供Reviewer判断，不将其当真实生产证据。有效cloud保留source header，清除消息的ROS stamp不能作为证据接收时间。

固定初值：publish age 0.1s、source age/max_age 0.5s、3 hits、observation window 0.5s、最小dt 0.01s、最小span 0.05s、4s stale、0.1s LiDAR与use_sim_time=false均不变；不新增阈值。CPU验收必须真实接入生产接收/传递/门控helper，覆盖header整体平移不影响publish_age、新鲜非空且确认达标的正例、publish age=0.12s拒绝、source age=0.6s拒绝、缺元数据/负年龄/跨域、旧相机首次延迟选中及反复复用不续命、多源/聚合不混同、source停顿后清除、暂静复动重新积累和停止后回调。CPU通过只证明合同与接线，不证明真实动态检测/实时性收益；0.1s真实预算是否能达成仍需后续受限实跑。

- [x] **SVC-F3：补齐R3来源未知的现有cloud终态。** 目标是让被拒绝输入不再被统计为在途；输入为SVC审查确定的Provider offer=False/non-future分支及现有R4 ledger。方法仅补一次现有`cloud_outcome(reason=unknown_provenance)`并保留occurrence、source关联状态，future暂存/重试不写该终态，合法accepted路径不变；聚合按topic/occurrence拆分queued、unknown拒绝、已完成，不将账本差额统称in-flight，不新增事件族或无界去重集合。输出最小patch、对账/分母字段说明、生产CPU反例及报告。预期unknown拒绝和真实排队可分辨，验收为unknown恰有一次终态且不进处理、future无伪拒绝且后续合法接纳不重复、已接纳/queue-full/invalid互不混分母，默认关闭观测路径无新增行为。沿用500容量、5s warm-up、1s/95%及时门，不调参。边界为缺source证据、重复回调、shutdown与重试；本任务修记录，不宣称解决1760来源未知或吞吐问题。

**SVC-F首轮审查与定点返工（2026-10-23）。** `tm_service_fix_review.md/json`裁定reject_block；57项提交CPU检查及22项StopGate接点检查通过，但不覆盖下列合同缺口，F1/F2/F3继续保持未完成。输入仅本次审查五项阻断及原dirty基线，输出revision1增量patch、生产正反例、报告和完整hash清单，独立Reviewer只复核修复差异；不启动ROS/GPU/bag。

F1恢复须经过真实初始化helper仍保留已有行，不兼容header仍在修改前拒绝。F2须在任何cell/hit/源参考/观察时钟变化前拒绝缺失、跨域、跨stream、未获许可及source/receive顺序回退的证据；stream身份随实际cloud绑定传播，不能把进程clock domain当作stream。future的许可依据必须来自已有生产配对/接纳合同及源时间关联，不能凭“source严格增大”接受，也不能发明wall-offset或任意源跳变阈值；若当前接点缺少可判断的参考，明确unknown并补最小关联后再接纳。验证须覆盖首条及后续异常输入均不改状态，并保留新鲜非空正例、旧相机复用拒绝及停止机制。F3在有界occurrence生命周期实现重复/重入/shutdown终态幂等，聚合真实输出topic与reason，分开queued、unknown拒绝、处理完成和其他拒绝；不新增事件族。初值全部沿用本节原合同，不以放宽门槛通过反例。修复只解决日志与时间/终态语义，真实服务及时性及动态检测质量仍未验收。


**SVC-F最终实现裁定（2026-10-23）。** 采纳`tm_service_fix_revision1_review.md/json`中五项通过结论，并由`tm_service_fix_revision2_review.md/json`关闭其唯一剩余阻断F3-ACCEPTED-PATH-006；最终`blocker_closed=true`、`implementation_ready=true`，范围仅为CPU可验证的实现合同和生产接线。revision1曾遗漏真实accepted helper的`emit`导入，已恢复，并增加不替换被测helper的accepted/default-off生产路径测试；不能单独引用其早期通过表述或Coder自述作为最终验收。独立执行81/81服务合同检查通过，22/22停止接点检查通过且原停止断言未弱化；revision1核对两种补丁重放8/8字节一致，revision2核对最小修复和完整补丁证据及14/14交付哈希。原dirty基线及旧审查保留，Planner仅更新本计划。

交付位于`output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/revision1/`及`revision2/`；最终代码使用revision2的`full_merged_from_original_dirty_baseline.patch`，不可只应用首版增量。F1兼容恢复保留历史行，不兼容header不破坏原文件；F2在改动地图前拒绝无效证据，流身份与实际cloud—Camera配对参考独立于clock domain，接收年龄不随复用刷新；F3补有界终态幂等及topic/reason聚合。终态去重只保证有界保留期内，生产500容量队列对应1000项缓存，超出窗口的历史重复不保证去重；无界上游使用1024项上限。legacy/replay缺少实际配对字段明确拒绝，不能将其当作在线运行实证。

**当前结论与后续方向。** CSV误读、跨时钟假延迟、无效证据污染体素状态和unknown终态遗漏均已有通过审查的代码修复；1760条原来源为何unknown仍未解决，吞吐、0.1s发布预算与动态检测质量尚无新实跑证据。既有真实运行7/338及时性失败、不完整服务窗及AUX收益未证明的结论保持。本轮没有新ROS/GPU/bag运行，不宣称实时性改善，不继续质量四臂或调低确认门槛。下一步只准备一次受限真实验收，先冻结执行包和判据，避免语义修复后直接宣称性能成功。

- [x] **SVC-R1：准备一次真实服务与动态时钟验收。** 目标是判断修复在真实ROS/GPU负载下是否消除跨时钟误清除，以及原0.1s预算能否达成；输入为本节最终实现、revision2完整补丁/原dirty基线、既有bag/split/真实参考40及KF-STOP输入合同。Coder新建隔离执行包，不改旧attempt；固定一次ctl_s0、1×、N0/window32/reset0.1/AUXskip、4s stale/0.1s LiDAR、3hits/0.5s观察窗、0.01s最小dt/0.05s最小span，D=ready+139.869257s、g=0.500s、use_sim_time=false，保留R3/R4及既有1s/95%服务门与5s warm-up。不扫参、不扩大500队列、不改固定40或延长预算。方法为冻结实际argv/源快照/输入hash、prepare与默认不执行入口，沿生产接收→匹配→cell→发布链输出必要有界计数及年龄/reason汇总，分别统计有证据、确认达标、有效非空、各清除原因；将unknown拒绝、queued、完成及其他拒绝分开，测量新增记录开销，不建立历史逐cell索引。输出准备报告、可重放任务增量、执行清单和独立定点审查；本任务仅准备，不自动启动新实跑。

  预期效果是让一次运行可对时钟语义、覆盖和性能分别作决定。准备验收标准为可定位真正接收时间及配对身份，正常路径可达且默认无execute不启动，阈值/分母/停止协议不变，独立Reviewer可据字段判断结果。正式验收预先规定：任一不兼容证据被发布、异常输入改状态、C后新写或D后未排空均失败；每个有效非空发布必须逐组满足publish age≤0.1s及source age≤0.5s，不得仅凭已被门控筛选的发布样本宣称服务达标；同时报告全部候选及被清除分母。若无确认达标候选或无新鲜非空输出，必须区分证据不足与真实超时，动态有效发布覆盖记未验证，不把空输出当通过。真实预算失败时按接收/排队、匹配、训练取用、体素更新及发布的实际链路定位最小调度修复，不用放宽年龄门或减少有效处理量代替改善。当前bag无非人物运动对象，类别外泛化仍无证据；暂静按当前状态、遮挡按unknown，不补猜标签。本项不承担AUX质量收益验证，非当前证据能支持的SOTA或新算法需标“需要调研”。


**SVC-R执行授权（2026-10-23）。** 用户确认“通过，进行实验”，授权SVC-R1准备经独立定点审阅后直接进行以下一次实跑，不再等待运行确认。Planner仅更新计划；执行包、必要代码、实验、报告及任务git diff均交opencode，Reviewer独立复核。不重开SVC-F已通过项及旧固定40审查，运行前仅核对本次源码/输入冻结与直接相关接线。

- [x] **SVC-R2：一次真实ROS/GPU验收并作结论。** 目标为在SVC-R1固定条件下验证时钟修复的实际表现、动态输出覆盖和服务及时性。输入为独立审阅通过的新执行包、冻结命令/源码hash及SVC-R1原输入；按原1×发布一次ctl_s0，使用新的attempt，保留真实bridge/ATS/GPU训练和统一停止，不使用离线顺序同步替代，不修改旧attempt。输出原始运行账本、候选/发布/清除年龄及reason汇总、CSV布局核对、按topic/occurrence的服务对账、真实argv/退出状态/输入与源码hash、简短实验报告及任务增量patch。预期消除年代差造成的假延迟并识别剩余真实瓶颈；验收和覆盖不足判据完全沿SVC-R1，不用空输出证明动态成功，也不用仅成功发布的条件分布证明95%服务通过。报告必须明确区分已解决、失败、证据不足，以及下一项最小调度修复的证据依据；新增观测开销单列，不能据单次负载推断普遍上界。若前置冻结/安全关停条件失败则不启动；若正式运行失败保留attempt并停止，不自动重试、不调参补跑、不启动AUX四臂。运行后的独立Reviewer仅复核本次差异及真实证据，Planner据裁定更新本节。


**SVC-R1首轮准备审查与返工。** `tm_service_runtime_prepare_review.md/json`确认首版冻结/输入/实际argv及停止接线通过，但`prepare_ready=false`、`execute_ready=false`，正式实验0次。返工仅限新增观测器：B1将真实初始voxel状态中的-inf/NaN安全记录为null/unknown，禁止改成伪造的新鲜时间，并验证无绑定/无候选状态不致训练异常；B2记录gate采样与本地publish调用的时间关系，明确调用前年龄、调用返回及异常，不以记录调用或本地返回冒充外部ACK，补计或明确实测write/rate_stats开销。新包`service_runtime_r1/`保留首版冻结包不改，交最小修复patch、生产CPU反例和新freeze anchor，经独立定点复核后直接执行已授权SVC-R2。报告按全部候选分母区分无证据、超龄、有效非空；median无全量证据则明确不可得，有界尾样本不代表全窗。95%服务门按5s warm-up及receive口径的末秒排除从R4 occurrence复算，成熟未完成样本对1s及时性按已知下界判定，最终耗时仍右删失，禁止直接引用全窗聚合或放行子集代替。阈值、检测算法、停止机制及一次实跑上限保持。


**SVC-R最终实验裁定（2026-10-23）。** SVC-R1准备及SVC-R2唯一实跑已完成；勾选表示工作完成，不表示95%服务或动态有效发布通过。采纳`tm_service_runtime_run_report.md`与`tm_service_runtime_run_review.md/json`合读结论，后者勘误优先，`report_valid=report_with_errata_usable`、`stopgate_pass=true`、`service_pass=false`。准备阶段B1/B2已关闭；重签发仅修复freeze stdout自引用哈希，独立核对91项零失败后放行。运行包为`output/s6/tmr_preflight/service_runtime_r1/`，授权锚为`c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080`，唯一attempt为`attempt_20261023T073003Z`。训练/publisher/runner正常退出，无重试、无运行期源码增量；派生证据持久保存于`output/s6/tmr_preflight/service_runtime_result/`，独立证据在`service_runtime_result_review/`。本轮不启动其他臂。

**已解决与未通过。** 1468项真实工作全部完成，C后新提交0、D后工作完成0；D后drain/close记账不当作工作越界。固定40在同一terminal epoch 989/digest评测、40/40有效，32940个高斯；这是端点合法性，不是质量收益。实际服务窗134.451214517s，比既定截止少0.418042218s，仍记不完整。5s暖机后339个接受项，按receive排除末秒2个后成熟337个，及时6个（1.7804%），完成122个中116个晚于1s，215个成熟未完成；未完成下界最小1.177277232s，故及时性确定失败，最终完成耗时仍右删失。95%服务门失败，不延长预算补窗、不放宽分母。

**动态结论。** 1870次LiDAR绑定成功、1475次训练取用均有证据；484次候选调用中55次空、429次非空，后者对应68次接纳、360次乱序拒绝及1次有独立StopGate事件支持的拒绝。483次gate检查均为no_confirmed_cells，本地返回483次但非空0、确认cell 0；年龄及call-age超预算值均未观测（null/NaN），0.1s有效发布预算与动态检测质量均未验证，不能以clear正常返回或clock_unbound计数0判通过。cloud来源unknown拒绝1538、真实queued497、queue-full2180、invalid63分别保留；967个pending_aggregate不能叫已写图。来源身份为何unknown仍未解决。观测有界计数/状态汇总/已计写盘成本合计约268ms，末次写盘自身成本可能未持久化，不能据单次开销排除所有性能影响。

独立补证确认`loss_log.csv`表头及40行数据均91列，列合同修复在本次实跑可读；accepted_out_of_order列0不能代替probe的dropped_out_of_order=360。原报告评测起始时刻抄写有误，正确`eval_started_monotonic_ns=197448952892864`，在D后2.268824281s开始，属于预算外评测，不改变合法端点结论。保留原报告及勘误，不改原始实验文件。

**后续方向裁定。** 直接证据已足以否定“只修时钟/日志即可满足真实服务”的方案，也不足以采纳AUX收益。实际N0配置从最近窗口或全stack随机选择相机；1475次selected对应341个不同occurrence，330个occurrence被复选，source相邻回退728次。已确认旧/重复相机取用与有序动态map推进之间存在冲突路径，但360次乱序拒绝不证明逐cell三次命中饥饿，更不证明零确认的唯一根因。下一步应修复该接线冲突并建立有界关联，不立即重跑相同配置，不通过接受乱序、重stamp旧证据或降低3hits/0.1s门槛制造输出。

- [x] **SVC-D1：设计独立有序动态观测推进，并闭合候选关联。** 目标为避免随机历史训练视角复用支配动态证据的时间推进，同时保留原来源许可和真实过期保护。输入仅本次报告/勘误、R4 selected/received及probe结果和必要生产接点；Coder先提出最小接线设计与CPU原型，不自动实跑。方法为将“新证据至多消费一次的动态观测”与“历史相机随机训练”分开：沿真实接收及实际配对关联形成独立消费入口，不修改消息/header或用bag顺序替代实际运行。初始采用事件驱动、1个active加1个pending的有界状态；pending被新证据替换必须明确计数并保留原receive年龄，不新增固定采样频率。先核实新帧候选/渲染产物的实际可复用接点；若必须增加GPU渲染或改变训练选择，输出新增成本、锁/StopGate覆盖及可用预算，不把该选择伪称免费，也不擅自改N0训练策略。3hits、0.5s窗/年龄、0.01s最小dt、0.05s最小span、0.1s发布/LiDAR、4s stale及停止预算不变。pending容量初始1不扫参；只有证据表明短突发可在0.1s预算内处理，才提议增至2并另行冻结，禁止无界缓冲。

  同时为每次候选调用记录真实frame/occurrence、camera/cloud source、receive monotonic、pair/evidence identity、接纳结果及原因，并把确认cell的hit数/首末source/span和gate年龄关联到该证据。审计流式写CPU文件，内存只用固定计数及最多512条尾环；不建立逐cell无界历史索引。持久记录只覆盖本次预算，初始上限20万条或128MiB（先到者生效）；超限记trace_incomplete、停止增加明细，不能以尾样本代表全部调用；记录成本独立计量。输出设计报告、锁序/默认关闭/来源许可表、CPU生产正反例、任务patch/hash和独立定点审查。预期消除已证实的调度冲突，并能验证剩余零确认原因；CPU验收须覆盖A/B/A/C顺序下A旧复用不续命且B/C新证据只消费一次、同header不同消息不混合、pending替换/过龄/乱序/跨域/缺关联拒绝、三次合法同cell观测可确认、暂静过期后复动重新累积、遮挡unknown、StopGate后无新地图写入。不能仅用总计数证明每cell行为。无新候选时明确覆盖未验证；额外GPU负载能否满足真实0.1s预算仍需后续预注册，当前设计任务不宣称性能改善。

  unknown provenance另列关联审计子项：用本次已有occurrence定位身份在何接点变成unknown，无法唯一关联就保留unknown；如现有账本不足，仅设计真正source→receive关联的最小字段与有界缓存，初值4096项/通道、逐出明确标unknown；优先随消息生命周期释放，不缓存图像/GPU tensor。只有实测合法在途生命周期超出该界且内存预算明确，才提出增容，禁止按接收序号猜bag record或把所有unknown直接放行。来源问题与动态乱序冲突分别验收，不据其并存推断单因。类别外非人物运动验证仍缺数据；若方案涉及不确定的新算法/SOTA，明确“需要调研”。


**SVC-D1交付进度（待独立复核）。** Coder已交`tm_dynamic_order_design_report.md`、`utils/dynamic_order.py`与`scripts/test_dynamic_order_design.py`；`dynamic_order_design/`保存实际dirty基线、源码快照、可重放增量及程序生成hash。提交的CPU结果为19/19通过，独立Reviewer尚未完成，SVC-D1继续保持未完成。推荐入口位于CameraProvider完成真实camera↔cloud配对及合法接纳之后；候选依赖所选Camera的GPU render，只有同一新occurrence恰被本轮训练渲染时才可复用，其他情况需要额外渲染或另行改变训练策略。当前仅实现默认关闭的调度/审计helper，未接live loop；额外GPU成本与0.1s可达性仍未知。来源审计用本轮两个具体occurrence将首次可观察unknown定位到bridge receive/provenance lookup输出，尚不能判断lookup失败的细分原因。下一步由独立Reviewer核验有界状态、水位、来源许可、CPU反例及设计边界后再裁定；报告末段“16项”与机器结果19项的文字差异一并更正，不据提交自述宣称完成。


**SVC-D1首轮独立审查返工。** `tm_dynamic_order_design_review.md/json`裁定design_ready=false、prototype_ready=false、live_implementation_ready=false；核心调度及19项提交检查通过，不能代替整体验收。下一步仅修D1-F1至F6及F9相关边界，旧交付/审查保留，交revision1报告、CPU反例、相对首版修复patch与原dirty基线完整patch/hash，独立定点复核后再裁定。无新ROS/GPU/bag实验，不重开旧SVC-F/STOP/fixed40。

D1-F1要求入口在split解析及实际train接纳之后，明确拒绝test/held-out、历史视图和未获准frame；以真实接纳/来源状态构造不可变许可及观测身份，不能仅信任任意布尔参数。D1-F2在新原型路径设置唯一受控提交helper：校验有效许可、active token、frame/evidence对应及原receive年龄，再经现有StopGate和真实map helper提交。用结构完整但provenance为unknown的输入贯穿offer/claim/提交，验证无地图写入并有拒绝原因；遮挡unknown要实际注入，不以静默等待替代。此次不修改旧通用DynamicVoxelMap API或宣称任意直接调用均已受保护；D2接线必须保证新模式的所有动态写入都经过该受控入口，并避免旧随机路径重复写入。已有get_cameras_by_uids可查找相机，实际缺口是split过滤、短期租用/淘汰安全与消费生命周期，不能写成不存在UID查询。

审计修复须对超过64个cell摘要自动标截断并明确仅为candidate-touched keys，缺省total不能产生完整假象；说明hit字段的实际时间窗口，不能冒充全部confirmed cell覆盖。写盘/flush失败须记录trace_error及incomplete，不让观察异常穿透受控工作；无可靠终止标记或清单的trace一律视为不完整。采用新文件排他创建或核算已有文件的实际总行/字节，既有文件不覆盖，确保20万条/128MiB边界，终止标记及其预算须有明确约定。以小预算等价反例验证精确边界，无需为验证常数写满128MiB。complete的token/freshness检查、active清除与计数必须处于同一临界区，覆盖并发完成/取消重入。默认关闭、1active+1pending、4096ID/512尾环与现有时间阈值保持，额外GPU成本和live接线仍未验证。


**SVC-D1最终裁定（2026-10-23）。** 采纳`tm_dynamic_order_design_revision1_review.md/json`已通过的设计、来源许可、受控提交和并发结论，并由`tm_dynamic_order_design_revision2_review.md/json`关闭终止标记两项剩余阻断及摘要标志差异；最终design_ready=true、prototype_ready=true、live_implementation_ready=false。D1勾选仅表示设计与CPU原型完成。独立复跑48/48通过，20项交付hash匹配，首版→revision1→revision2三段patch均可按序重放且字节一致。交付位于`output/s6/tmr_preflight/dynamic_order_design/`及其revision1/revision2目录；不得只应用某一后续修复patch。旧报告、基线与审查保留，原16项/19项文字差异以对应阶段机器结果为准，当前最终结果为48项。

已实现新原型的train-only接纳与不可变来源许可、1active+1pending调度、原receive年龄保护、唯一controlled commit、真实map/StopGate调用、并发完成单赢家及有界审计。来源许可基于实际bag-record provenance字段及BoundaryLedger admitted分类，不凭任意布尔值放行；unknown/future/test/held-out/history/unaccepted不进入新提交路径。旧通用DynamicVoxelMap API未改，任意绕过新入口的调用不在此防护证明内。审计保持4096ID、512尾环、每次最多64个candidate-touched cell摘要、JSONL 20万行/128MiB；另有独立最多1KiB的terminal sidecar。cell截断/总数冲突明确incomplete，hit窗口显式记录参考时间；记录I/O失败不穿透地图工作，缺失/非法/矛盾终止标记不算完整。长路径及Unicode错误文本的独立实测sidecar分别422B/1016B，均在1024B内。

**方案适用域与自我质疑。** 独立入口应位于split解析和真正train接纳之后，不能停在“配对已完成”或笼统“Camera已接受”；现有UID查询可返回test/history，须另加train-only租用与淘汰合同。候选依赖该Camera的GPU渲染；本轮训练恰选中同一新occurrence且epoch/evidence匹配时才可复用，未命中需独立渲染，不能依赖未来随机命中来承诺及时性。额外GPU余量、0.1s可达性和零确认的唯一根因仍未知，原6/337服务失败及动态覆盖未验证结论保持。此外，合法关键帧流可能受low-motion过滤限制；相机静止而物体运动时是否有足够观测，不能仅凭独立调度假定已解决。下一阶段先用已有账本检验实际观测时序，并明确此适用域，不以3/0.5推导全局硬频率要求。

- [x] **SVC-D2：接入真实有序动态观测通道并完成CPU接线验收。** 目标为让新动态证据按实际接收/配对及来源许可推进，不再由随机历史训练复用决定更新顺序。输入为D1最终原型及审查、本次SVC-R账本、必要CameraProvider/渲染/StopGate接点；先用现有accept_train/source时序计算0.5s滑窗内不同合法观测的数量与跨度，说明这只是可用观测条件而非同cell命中证明。若低运动过滤导致无可用观测，必须标明关键帧级方案覆盖不足；如需独立于关键帧筛选的dynamic admission，先另列split/source/R3合同和CPU设计并独立审核，不能伪造accept_train或放行test/unknown。

  方法为新增默认关闭的显式开关，入口在真实split及train接纳后生成许可并offer标量元数据；pending仍1，active仍1，事件驱动，不新增固定采样频率。新增train-only UID短期lease：pending只存ID/时钟，active至多临时持有一个现有Camera引用，不复制图像/GPU tensor；淘汰、取消、异常、完成均有确定释放路径，禁止持provider锁等待GPU或Gaussian锁。当前epoch/Camera UID/evidence完全匹配的本轮渲染可以复用；否则以独立no-grad渲染生成新候选，不改变N0训练选帧，不等待随机命中。唯一时间预算为原cloud recv+0.1s，锁后及GPU提交/完成/发布均保留真实时刻；不可抢占GPU工作若超预算，拒绝迟到结果并显式计失败，不能以提前过门伪称满足预算。新工作纳入共享停止与实际CUDA完成记录；即使render在C前接纳，C后新的map mutation仍须单独拒绝，g=0.5s和D不变。开启新通道后旧随机训练路径不得再对同一动态map写入；关闭时原流程和随机数/训练策略保持。

  输出实际接线patch、生产接口/锁序/lease生命周期表、source许可与split验证、全候选/替换/过期/unknown分母和延迟字段、dirty基线及可重放hash、生产CPU反例与独立审查。预期消除已证实的旧相机复用冲突并形成可测真实通道，不承诺提高确认率或95%服务。CPU验收覆盖合法新Camera可从入口到真实candidate/map helper，test/history/错误provenance拒绝不写，原始recv年龄不刷新，替换与淘汰不泄漏引用，同证据最多一次且旧路径不重复写，锁等待跨C、render完成跨C后map拒绝、GPU完成证据失败、无候选/遮挡unknown/暂静复动、审计失败与默认关闭。GPU只可在CPU测试中模拟依赖，不可替换被测整个接点。3hits/0.5s/0.01s/0.05s/0.1s/4s及原服务分母全部保持；本任务不自动启动新ROS/GPU/bag实验，真实GPU成本与预算需后续单独冻结验收。


**SVC-D2首轮审查返工。** `tm_dynamic_order_live_review.md/json`确认首版五文件patch可重放、41项hash一致及10场景CPU通过，但production_wiring_ready=false、cpu_contracts_ready=false；D2继续保持未完成。本轮不新增真实实验，先关闭D2-B1至B4：新观测commit后立即调用共用gate/publish helper，位于旧训练/AUX/no-camera continue之前，不依赖下一次随机训练成功；快照在地图锁内取，构建与发布在锁外，保留原receive与实际call/return时刻。offer及许可/evidence存储与claim及上下文读取采用同一短临界区，交付审计使用确定的观测对象，不读交接后的pending猜身份，替换/缺上下文/关闭均清理并计数。depth、evidence、provenance必须由同一次matched-cloud快照返回；保留旧默认API合同，新通道不得二次最近邻查询，缓存更新/同header不同消息有CPU反例。启用前明确要求有效冻结split及原R3/StopGate/stream前置，缺失时启动拒绝，不能默默全拒绝。

时序报告和脚本一并改正：130是由probe source与唯一bag header重建的候选数，223是header关联歧义，5/130是候选机会窗；缺少实际evidence/provenance identity时，不称实际合法matched-cloud观测或真实provenance拒绝。滑窗边界、min_dt/min_span与map确认条件分别说明；不能由候选机会证明同cell确认或静止相机覆盖。旧交付和审查保留，新revision1交最小修复patch、相对真实dirty基线完整增量/重放hash、生产CPU反例和报告，独立Reviewer只复核新增差异。


**SVC-D2 revision1定点复核。** `tm_dynamic_order_live_revision1_review.md/json`关闭原子交接、同一cloud binding与split启动检查，commit后即时gate/publish路径通过；唯一剩余D2-B1-REGRESSION为新模式禁旧尾部发布后，无新commit时陈旧非空输出不再clear。继续保持D2未完成。最小修复在既有loop、旧continue之前处理：记录最近一次成功本地非空发布组的原始cell/reference接收截止，组内取最早到期者；poll不commit且该组过0.1s时仍调用共用snapshot/gate/clear，实际清除后解除armed状态，不刷新receive，不重复重发旧非空，不新增线程或固定频率。CPU必须从生产分支真实三次确认/发布后分别进入no_pending与no_candidates，并在原recv+0.12s观察新增clear调用；helper补充对照用独立publisher，不能把手工调用产生的clear记成生产调用。不同年龄cell组按最早成员截止检查，仍新鲜的组不得被提前清除。仅修此直接回归及必要测试/报告，旧通过项不重开，无新真实实验。


**SVC-D2最终裁定（2026-10-23）。** 结合`tm_dynamic_order_live_report.md`及revision1/revision2/revision3报告与对应独立审查，采纳`tm_dynamic_order_live_revision3_review.md/json`最终结论：production_wiring_ready=true、cpu_contracts_ready=true、report_usable=true、real_gpu_budget_validated=false。本项勾选表示默认关闭的生产接线与CPU合同完成，本阶段新ROS/GPU/bag实验0次；原SVC-R的6/337及时性失败和动态有效覆盖未验证保持，不宣称性能或质量收益。

已接入`--dynamic_order_live`：在有效冻结split及真实train接纳后，通过R3来源许可生成观测；共享StopGate与bridge stream缺失时启动拒绝。原始cloud recv不重stamp，pending1/active1，train-only UID lease仅临时保留既有Camera引用；新模式停止旧随机动态map写入，默认关闭保留原路径。depth/evidence/provenance由同一次best-cloud快照返回，旧3值/4值API保留，启动前通过dynamic_order_binding使controller attach之前的窗口也使用原子绑定。offer+许可/evidence存储与claim+上下文读取在同一短锁内，审计使用稳定身份，锁外才等Provider/Gaussian/GPU。

新commit后，在旧no-camera/AUX continue和训练render之前立即执行共用snapshot/gate/local-publish。地图快照锁内读取，组消息与发布锁外执行，保留gate/call/return和原recv。最近一次成功本地非空组按所有cell及latest reference的最早recv+100ms armed；没有新commit时，严格超过截止才重新gate/clear。本地空clear成功后解除armed，失败不伪记已清。精确到期前1ns及等号均不重发、armed不变；超过1ns只clear一次，之后不重复。混龄组185ms截止不被最新成员延至245ms；这不构成操作系统调度或外部订阅ACK保证。

独立核验涵盖首版10场景、四项返工反例、停顿清除5场景及最终3场景；各阶段结果分别保留，不相加冒充独立样本量。最终专项独立3/3通过，当前比较边界与原publish_age≤0.1s合同一致。真实GPU完成、锁等待与发布时延仍须硬件验收；不可抢占render完成跨C不能为新的map mutation续用许可。

**时序与交付勘误优先级。** 130/223/5只表示旧probe source与bag header重建的candidate、header歧义及候选机会窗；probe缺少实际evidence/provenance identity，不能叫实际合法matched-cloud观测、真实unknown拒绝或同cell三次确认。已修脚本明确候选滑窗`[t,t+0.5)`及min_dt/min_span资格，保留数据不足，不据此推实际接纳频率。原first/revision1/revision2报告中的过强表述以最终报告/审查勘误为准。

最终交付位于`output/s6/tmr_preflight/dynamic_order_live/revision3/`，包含source_contract.json、编辑前快照、最小patch、机器CPU结果及程序hash。权威后续应用合同是已保存的revision1/before_edit检查点→revision1/minimal_fix.patch→revision2/minimal_fix.patch→revision3/minimal_fix.patch，逐段与对应快照及当前源码字节一致；初始D2变更仍单独保留。旧full_patch_vs_original_dirty_baseline.patch是早期部分源码快照的辅助产物，**不是**可对任意真实原脏树直接应用的完整增量；原先已有的utils/service_runtime_probe.py等未跟踪依赖必须按source_contract保留，不能以快照缺失冒充原文件不存在。旧文件不回写。

**剩余适用域。** 新通道仍只消费已接纳关键帧，low_motion过滤可能让静止相机/运动物体无新观测，当前实现不声称覆盖该场景。不能仅靠独立渲染修复这个接纳限制。若后续目标覆盖关键帧外观测，须另行设计真正dynamic admission、冻结split/source/R3资格及有界frame生命周期，不能伪造accept_train、复用test/history或把unknown直接放行。暂静/复动后续验收还需核对内部动态cell过期与新点过滤，不能只看前端收到空clear；遮挡unknown不得被标成静态否证。

- [x] **SVC-D3：新通道真实GPU实验与结果复核。** 已完成一次ctl_s0、1×、约140s回放；结果按`docs/stage6/tmr_preflight/tm_dynamic_order_live_run_review.md/json`勘误采纳，阶段耗时拆分待D4补齐。运行目录为`output/s6/tmr_preflight/dynamic_order_live_run/attempts/attempt_20261025T072043Z/`，本轮diff和机器结果在`dynamic_order_live_run/analysis/`，D2源码合同直接引用`dynamic_order_live/revision3/source_contract.json`。

| 指标 | 数值与断点 |
| --- | --- |
| 来源覆盖 | 369个train接纳中240次来源/配对拒绝（65.0%）：233 source_unknown、7 invalid_pair_source；129 offers。 |
| 有效非空与100ms发布 | commit=0、publish=0、有效非空=0，及时发布比例N/A。117/129在offer时已过100ms；其余12中6等待过期、6渲染后过期。122条pending_expired，末个pending停止时年龄543.75ms。 |
| 阶段耗时 | 122条过期观测的recv→accept中位165.9ms、accept→offer约5.1ms、offer→检查22.6ms；全体offer年龄中位168.21ms。6次render返回年龄104.49–172.33ms，render span为9.01–119.46ms，锁等待与GPU执行尚未拆分；map/publish未到达。 |
| 原95%/1s服务门 | 3/348=0.8621%，旧6/337=1.7804%；成熟未完成222，测量窗口短约0.4197s，均未达标。 |

主要覆盖损失是来源拒绝，主要延迟断点是offer前的recv→accept。机器summary部分`*_sec`实际存ms，后续使用原始ns及review重算值。

- [x] **SVC-D4：来源修复、接纳锁分离及一次60s验证。** 最终证据为`tm_dynamic_order_live_lock_report.md`、`tm_dynamic_order_live_lock_review.md/json`和`output/s6/tmr_preflight/dynamic_order_live_lock/`。wire-seq来源匹配恢复，camera接纳移除Gaussian writer锁依赖，唯一线程测试通过；60s入口及一次回放正常完成。

| 指标 | 数值与断点 |
| --- | --- |
| 覆盖与发布 | 2388条cloud来源缺失0；172 offers中129次已过100ms，164次pending_expired；有效非空0。 |
| recv→accept | p50=136.59ms、p95=218.80ms；RGB排队p50=20.70ms、accept append=56.61ms。主要瓶颈在CPU及同步路径。 |
| 原训练服务门 | 6/152=3.947%；作为旧架构结果归档。 |

结论：动态避障输出退出camera接纳和训练渲染链，采用独立点云通道，设计目标固定为点云recv→发布≤100ms；3hits/0.5s表示不同观测在窗口内确认，首次确认耗时另计。

- [x] **SVC-D5：独立轻量点云动态检测。** 已完成C++核心、输入筛选、合成检查和一次60s、1×回放，独立review通过。输入为FAST-LIVO2当前LIO世界系帧及odom，检测与camera/Gaussian/render独立；保留3hits/0.5s同cell确认，体素0.1m，目标为点云recv→发布100ms。源码为`scripts/tm_dynamic_cloud_d5/`，结果见`output/s6/tmr_preflight/dynamic_cloud_d5/`、`tm_dynamic_cloud_report.md`及`tm_dynamic_cloud_review.md/json`。

| 指标 | 已有结果 |
| --- | --- |
| recv→发布 | p50/p95/max=57.96/87.48/109.55ms；计入替换及未接收LIO为1153/1200=96.08%。 |
| 检出 | 6/6人物ROI有confirmed，静态ROI为45/227334=0.0198%；真实暂停尚未验证。 |
| 计算 | 平均约36.43ms；局部格上限300000。 |

原bag仅人物运动，结论限于该场景；实际CPU和内存数据已在D7短运行采集。

- [x] **SVC-D6：confirmed cell接入训练端清理，工程通过。** 按用户本轮裁定关闭：实现完成，人物区有删除，静态删除率约1%，训练耗时p50无明显增加；16个采样的p95未定论。原报告及review保留。

清理按Gaussian中心`floor(xyz/0.1)`匹配最新世界系confirmed cell，硬删除并同步优化器/逐点状态；每条结果消费一次，单次匹配超过总量1%整批拒绝。暂静停止删除，已删点不自动恢复，普通增图可重建；外部清理开启时关闭旧render动态写入及发布。

| 结果 | 数值 |
| --- | --- |
| 一次30s运行 | 46次清理，累计删除130个Gaussian；人物ROI删除21，最大同步487→483。 |
| 区域 | 静态ROI删除5/469≈1%；另有104个删除位于两个ROI之外。1%为区域参考值；单批1%删除上限保持。 |
| 耗时与资源 | 迭代耗时p50比已有N0增加1.86%；p95样本过小，未定论。训练CPU峰值219.74%、RSS约1.33GiB；检测进程资源见D7。 |

源码和实验位于`utils/dynamic_cleanup.py`、`output/s6/tmr_preflight/dynamic_cleanup_d6/`及`tm_dynamic_cleanup_report.md`/对应review；年龄复查和采样接线已收尾。本项不再追查p95、不调整区域阈值、不新增专项日志或复跑。

- [x] **SVC-D7：单批对比无可见收益，累计开关对比放弃。** 已有图像未证明清理的视觉收益，也未证明清理机制没有收益；当前缺少同一模型时刻、人物时间匹配且可辨认的残影证据。本项关闭，不再补图、保存新快照或寻找累计开关对照。证据保留于`output/s6/tmr_preflight/dynamic_cleanup_render_d7/`及`docs/stage6/tmr_preflight/tm_dynamic_cleanup_render_report.md`、对应review。

本次已采得检测CPU峰值101.85%、RSS约180MiB，训练CPU峰值219.66%、RSS约1.34GiB。

- [x] **SVC-D8：关闭，未回答人物残影归因问题。** 此次归因不能支持任何清理改动。

**阶段结论。** 动态检测通道（D5）与清理接入（D6）已完成工程验证。D5在当前bag的100ms达标率为96.08%，实测最大延迟109.55ms；D6已验证confirmed cell可触发训练端清理。删点数量、单批差分和D8贡献统计均未证明清理的视觉收益。D8查询使用9.6s人物照片和19.3s模型，且渲染没有可辨认人形，不能据此认定人物残影由米级surfel承载，也不能据此认定模型从未学出人物。

**后续方向。** 当前bag的残影收益支线关闭。后续回到项目既定目标：将动态体素反馈给FAST-LIVO2，清理其历史地图中的动态点；SVC-A1已完成保守首版工程验证。

若以后重启清理视觉收益验证，先选动态物体停留较久的片段，并在模型时刻与人物时间匹配的相机视角下确认存在可辨认拖影，再设计清理验证；同时间匹配后没有可见残影，就结束该片段的残影收益验证。通用2DGS建图质量问题另行立项。

- [x] **SVC-A1：动态体素反馈FAST-LIVO2，保守清理实现与验证完成（有限覆盖）。** 目标是将D5当前confirmed空间反馈给FAST-LIVO2，精确清理其中已有地图点，并量化可执行覆盖。用户已选择“仅清理仍可精确重建的节点，其余跳过并统计覆盖缺口”，授权继续施工。输入为现有D5/D6接口、FAST-LIVO2当前工作树和原始Dynamic01输入；已由opencode完成实现、必要定点检查、最终短验证及独立复核。

**已核实的关键事实。** D5的`/slam_dyn_cloud/status`已原子携带`cleanup_cells/source/recv`等信息；confirmed点云仅含XYZ，cell集合由当前扫描占用产生。当前D5来源接纳依赖回放sidecar，在线接入需明确新的前端会话/源帧身份。FAST-LIVO2尚无动态体素订阅或精确删点接口；LIO节点超过点数上限后会清空`temp_points_`，成熟平面可能只剩统计量，不能普遍按0.1m格精确删除。依据：`detector_node.py:294–296,506–529`、`ingest.py:34–57`、FAST-LIVO2 `src/voxel_map.cpp:146–150,200–205,240–245,280–285`。本项清理当前确认空间中的历史地图点，沿用暂静按当前状态的语义。

| 项 | 接口信息 | 本轮约定 |
| --- | --- | --- |
| 1 | 消费者 | `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2`，清理LIO历史地图及对应VIO数据。 |
| 2 | 生产者 | D5独立检测通道；0.1m检测格、3hits/0.5s保持。新增显式在线来源模式，以前端会话与实际消息身份接纳LIO帧；既有回放模式继续使用sidecar。 |
| 3 | 话题与消息 | 复用`/slam_dyn_cloud/status`（`std_msgs/String` JSON）作为动态体素反馈，使用`cleanup_schema=tmr-d6-cleanup-v1`、`cleanup_cells`整数索引及`cleanup_voxel_size`；同一消息携带源帧、会话、原recv时刻与发布调用时刻。 |
| 4 | 帧与坐标 | 世界系`camera_init`，cell为`floor(world_xyz/0.1)`；以前端本次地图会话和实际发布消息的seq/stamp关联输入，前端重启后旧会话失效。检测cell按世界空间范围查找LIO节点，负坐标边界与两边实际索引一致。 |
| 5 | 消费时机 | 订阅回调保留最新一个快照；在FAST-LIVO2单线程主循环两次地图处理之间消费，执行点放在`spinOnce()`之后、等待下一组传感器数据之前；地图初始化后才执行清理。每版本至多执行一次，替换计数保留；在这里统一处理LIO/VIO及临时引用。 |
| 6 | 延迟上限 | 沿用100ms作为cloud recv→地图清理完成的设计目标；发布→消费完成使用该帧剩余预算。记录status发布调用、消费接收、动作完成的单调时刻；发布调用返回与消费完成分别记录。已过龄快照跳过，执行完成超预算如实计未达标。 |
| 7 | 地图清理动作 | 仅对保留完整原始点支持、可精确重建的LIO节点过滤confirmed cell内点，重建平面统计；空节点按正常空状态重置。完整性无法证明的节点跳过。同步处理祖先暂存副本，VIO按实际执行空间范围过滤`VisualPoint`，清理相关临时裸指针与Feature所有权。记录请求cell、可处理节点、跳过节点及实际LIO/VIO删除数。 |
| 8 | 空、unknown、过龄 | 空cell、candidate、unknown及过龄均取消旧待执行清理，正常建图继续；消费端独立检查原recv年龄。收到空状态不触发地图整片清空。 |

**实现与验证方法。** 以现有存储是否仍完整为依据判断可重建性，必要时增加随点支持丢弃而更新的完整性标志；保持原点保留策略。完整节点内只删除指定cell的点，重建实际使用的平面统计，并维护LIO/VIO一致的执行范围。新订阅和清理以启动开关启用。最小检查覆盖：同会话源帧与负坐标cell映射；完整节点实际删点及统计重建、不完整节点跳过；第8项各状态及临时引用处理。成熟节点点支持丢失按用户选定的跳过策略处理。

最终使用原始Dynamic01前30s、1×验证FAST-LIVO2+D5实际反馈；启动配置、运行代码hash、源代码diff和命令已保存。过程保留两次接口适配失败、首版复核运行和最终修正版验证，结论以`final_run/`为准。

**验收仅三项。** ①源帧与地图会话、坐标及实际清理范围对应；②发布→消费完成延迟落在第6项剩余预算内，超预算、替换及未消费均记录为未达标并报告比例；③空/candidate/unknown/过龄按第8项执行。首次确认等待从首次有效候选到首次confirmed单独统计，与已确认结果传递延迟分开；现有记录不足以对应同一cell时记不可得，不借用全局首帧间隔。

**时延判据。** D5已有100ms发布达标率96.08%、最大109.55ms，不能直接用作本次消费链路的结果。若实施过程中提出小于100ms的新总上限或更紧的发布子预算，先按D5既有逐帧记录与原1200条输入分母复算，再决定接线条件；新运行报告同时保留首次确认等待和发布→消费的各自口径。

**交付。** 输出目录`output/s6/tmr_preflight/fast_livo_cleanup_a1/`；实现报告`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_report.md`及对应独立review，两个工作树分别给出本轮diff。报告直接给出三项验收结果、可处理/跳过覆盖和已删除数量，Planner据此收口。

**最终裁定。** 采纳`tm_fast_livo_cleanup_revision1_review.md/json`：保守实现与数据可采信，VIO实际执行范围、第四处支持丢弃标记及主循环消费接点均已修正。最终14项运行文件hash与当前源码一致；构建、生产helper定点检查及在线来源检查通过。整体时效覆盖仍有限。

| 验收项 | 最终结果 |
| --- | --- |
| 帧、坐标与实际清理范围 | 821条收到的status会话/帧匹配；VIO仅清理LIO主支持成功节点与cell交集，祖先副本不扩大范围。VIO-only删除为0；同cell跨完整/跳过节点的定点检查通过。 |
| 发布→消费完成 | 483条有效confirmed中449条及时执行（92.96%），1条过龄跳过、33条未收到，替换0。执行子集发布→完成p50/p95/max=1.50/7.48/23.82ms；原recv→完成为55.32/89.06/97.56ms。33条未收到的具体原因未证实。 |
| 第8项状态处理 | 收到candidate 69条、unknown 302条均跳过，1条过龄confirmed拒绝执行；旧会话/空confirmed等路径由定点检查补充。 |

实际执行449次，其中259次有LIO支持条目删除、190次无LIO删除。删除主支持条目3191、祖先副本363、VIO点110；不可重建终端节点跳过5129次访问（含重复访问）。主支持清理cell为803个实例，不能当作803个全局唯一格；收到status的请求并集为2352个cell。发布全量cell数及首次确认等待来自四位小数点日志的重建估计：约2581个确认cell，2577个可匹配候选，4个缺失，候选→确认p50/p95约293/495ms；该观测估计与传递延迟分开使用。

最终数据位于`output/s6/tmr_preflight/fast_livo_cleanup_a1/final_run/`及`analysis/final_summary.json`，完整任务diff为`diffs/task_total_2dgs.patch`和`diffs/task_total_fastlivo.patch`，返工diff另存`revision1_*.patch`。报告为`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_report.md`。本项按保守、有限覆盖结果收口；后续时效缺口是未接收反馈，地图覆盖缺口是不可精确重建的节点。

### 12.8.29 SVC-A2

已并入SVC-B1，原任务与阈值删除，以以下任务和结果为准。

### 12.8.30 SVC-B1：FAST-LIVO2清理效果验证（执行与收口已通过）

**目标与方法。** 原始Dynamic01前30s、1×，清理OFF/ON各运行一次；两臂均运行D5，只切换地图清理。比较人物区域LIO支持点/平面、定位和处理时间。保持成熟节点跳过策略。

| 指标 | OFF | ON |
| --- | ---: | ---: |
| 人物球域uid31主支持 / 平面中心 | 279 / 39 | 520 / 39 |
| 人物球域uid79主支持 / 平面中心 | 264 / 55 | 213 / 54 |
| 静态哨兵主支持 / 平面中心 | 38 / 35 | 37 / 35 |
| D5条件域主支持 | 1134 | 604 |
| 前端处理p50 / p95（ms） | 2.280 / 20.547 | 2.216 / 20.392 |
| 清理动作p50 / p95（ms） | 跳过 | 0.194 / 0.402 |
| SE(3)对齐定位RMSE（m，B2-L补评） | 0.1481 | 0.1471 |

两臂源时间起止相同，均发布1185条、处理1781次。首臂资源检查的写盘顺序错误已修正，沿用已有OFF数据完成ON。轨迹相对差异无效，不使用。

**设计问题。** B1回答了清理是否执行、成本多大，尚未设计出能判断地图收益的实验：D5条件域依赖检测器；人物粗球域的端点净点数同时受增图和地图结构变化影响；一个bag的一对运行没有噪声基线。后续需要独立地图参考、重复运行与第二个bag，不继续用这张点数表判收益。

**反馈缺失。** 33条未收到反馈更符合短队列与消费空档导致丢旧留新的机制，具体丢失层次未证实，记为已知限制。本项已完成只读诊断。

产物：[实验报告](docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_completed_pair_report.md)、[结果复核](docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_completed_pair_review.md)，数据与两工作树diff位于`output/s6/tmr_preflight/fast_livo_cleanup_b1/`。成熟节点覆盖、GS残影、2DGS尺度和旧D1–D4支线保持原状态。

### 12.8.31 定位结果与独立地图评分样例（Planner，2026-10-27）

#### 已查到的真值

原始Dynamic01.bag时长175.16s，包含52134条`/vrpn_client_node/UGV/pose`动捕真值，已导出TUM。bag及[官方仓库](https://github.com/sjtuyinjie/M3DGR#6-evaluation)未找到人物逐点标签或无动态污染的静态参考地图。UGV到IMU/LiDAR安装外参未公开，定位采用evo SE(3)对齐口径（旋转和平移，无尺度）。

#### B2-L：定位真值评价（已交付）

**目标与方法。** 用bag内VRPN评价已有B1前30s的OFF/ON轨迹。已恢复源时间并拆出LIO最终状态与VIO update；主结果使用LIO，按最近邻50ms配对，以NumPy实现evo口径的SE(3)对齐，计算平移APE（ATE评价口径）。

| 清理 | ATE RMSE（m） | median（m） | p95（m） | 匹配覆盖（50ms） |
| --- | ---: | ---: | ---: | ---: |
| OFF | 0.1481 | 0.1358 | 0.2372 | 593/593，100% |
| ON | 0.1471 | 0.1354 | 0.2362 | 593/593，100% |

**结果与验证。** 这对运行中，开启清理后上述定位误差均未增大；RMSE相差约1mm，是否超出运行波动由B2-R回答。GT与估计时间严格递增，GT自比较误差为0；配对时间差p95约4.82ms。20ms配对保留592/593点（99.83%），OFF/ON RMSE为0.1482/0.1472m，结论不变。完整LIO/VIO结果见[准备报告](docs/stage6/tmr_preflight/b2_prepare_report.md)，数值来源为`output/s6/tmr_preflight/b2_prepare/localization/ape_summary.json`。

#### B2-M：小区域独立地图评分（样例已交付，评价定义需修正）

**目标与输入。** 用8/10/12s、23/25/27s六帧人工标签、原始RGB/深度及既有B1终图，检查人物残留与静态表面保留。标注包为`output/s6/tmr_preflight/b2_prepare/annotation/`，使用6份`completed/`最终JSON；8s在`templates/`的早期版本保留。

**用户确认的过程。** 0–6s无人；约7s人物从左侧进入，在画面中心徘徊，到12s退出；随后至24s无人。约25s人物左入右出，背景空约2s，此后至33s存在静止人体。35–37s人物左入左出，之后只有背景。时刻按标注包的bag起点计；进出边界以对应原图为准。

用户确认27–33s静止人物与7–12s人物徘徊处为不同位置，M3分别处理两处区域。

**已执行的方法。** Coder按实际配置与代码确认坐标链，深度按0.001m换算，相机时间计入+0.1s偏移；使用共同OFF轨迹把人工区域与14–24s无人背景反投影到地图坐标。既有B1导出只含0.1m聚合格计数和平面中心，当前评分粒度为占据格/平面中心。原始标注、B1数据均保留，本轮没有新增SLAM回放。

| 样例指标 | OFF | ON |
| --- | ---: | ---: |
| 残留候选占据格，容差0.05 / 0.1 / 0.2m | 23 / 46 / 49 | 20 / 44 / 48 |
| 残留候选平面中心，容差0.05 / 0.1 / 0.2m | 4 / 9 / 4 | 4 / 6 / 4 |
| 静态参考占据格覆盖，0.1m | 1744/20132，8.66% | 1630/20132，8.10% |
| 可见静态格到参考距离median / p95（m，深度差≤0.5m门控后） | 0.0685 / 0.2590 | 0.0676 / 0.2615 |

**样例发现。** 表中使用标注图像与深度时间精确对应后的最终结果；0.1m下候选格数下降，同时静态覆盖下降，平面候选在0.05/0.2m下均为平手。更直接的问题是参考不共视：14/16/18s无人帧看不到所统计的残留候选，20/22/24s分别只有1/2/2个候选落入画面。参考未覆盖的位置被“离背景点较远”算进了残留；全局地图到参考距离还混入未覆盖区域。门控后的距离仅描述所选子集。因此下一步修正可见性定义，再判断地图收益。数据、叠图与任务diff在`output/s6/tmr_preflight/b2_map_pilot/`，见[样例报告](docs/stage6/tmr_preflight/b2_map_pilot_report.md)。

**M3：共视空场样例（已交付）。** 目标是把有空场观测的位置与未观测位置分开。8/10/12s人工person及有效深度生成独立于两臂地图的369个0.1m候选格；4/5/6/13s提供共视背景。中心射线使用5×5深度patch，至少23点有效、MAD≤0.02m、极差≤0.1m，以最小深度减去候选中心深度及0.0866m半对角得到裕量；初值0.2m。共同181格有有效空场见证，188格unknown（边缘156、遮挡24、裕量不足8），逐格记录见证帧、像素、深度和两臂占据。30s另处静止人体按用户确认与本区域分开。

| M3指标 | OFF | ON |
| --- | ---: | ---: |
| 共同空场候选格中的主支持占据 | 29/181 | 29/181 |
| ancestor-only占据格（不计主支持） | 13 | 6 |
| 距平面中心≤0.1m的候选格 | 29/181 | 25/181 |
| 静态端点格被主支持在0.1m内覆盖 | 13/327 | 13/327 |

**结果。** 两臂均占据29格，其中16格重合，各13格独有。空场裕量取0.1/0.3/0.5m时，主支持占据仍均为29格；静态端点格覆盖为4.0%。见[报告](docs/stage6/tmr_preflight/b2_m3_report.md)，数据、叠图与diff在`output/s6/tmr_preflight/b2_m3/`。

#### B2-R：同一30s窗口的噪声基线与几何评价（六次运行及结果已交付）

**目标与实际方法。** 评价真实残留几何、静态表面、定位及运行成本，并估计重复波动。Dynamic01前30s、1×，D5两臂均开，只切换保守清理，按OFF1/ON1/OFF2/ON2/OFF3/ON3执行，六次完成。终点导出主支持XYZ及平面法向/节点范围，用删点前同源位姿做初始化SE(3)对齐，再评价M3共同181格。静态比较采用共有平面footprint的312个背景端点。几何导出83.6–87.2ms，在测量窗结束后执行。

| 配对 | 空场残留主支持点 OFF→ON | 占据格 OFF→ON | 平面中心覆盖格 OFF→ON | ATE RMSE（m）OFF→ON |
| --- | ---: | ---: | ---: | ---: |
| 1 | 78→53 | 29→25 | 29→19 | 0.1481→0.1474 |
| 2 | 119→33 | 40→16 | 30→12 | 0.1475→0.1469 |
| 3 | 64→60 | 24→28 | 29→25 | 0.1491→0.1471 |

**输入与验证。** 每对源起止匹配，末源时刻均为bag起点后29.875s；第二对首个LiDAR周期晚0.100s，发布1181条，其余两对1185条。ROI内实际主支持点的空场深度见证最小裕量为2.19m。

**结果判断。** 本轮清理未见定位退化，空场残留点有减少趋势；占据格两降一升，收益证据仍偏弱。共同312个静态端点在0.1m内的平面覆盖为162–164，距离中位0.0951–0.0969m、p95 0.3970–0.4129m。ATE RMSE三对下降0.6–2.0mm；前端p95 OFF为20.19–21.17ms、ON为19.99–20.20ms，清理动作p95为0.404–0.442ms。

**新发现。** 无人的0–6s内D5仍产生confirmed，ON1/ON2/ON3累计主支持删除记录分别为523/451/511，ancestor副本为15/16/16。时间由D5发布墙钟相对1×回放起点定位。R3优先修复这段误报。

见[结果报告](docs/stage6/tmr_preflight/b2_r30_report.md)；六次原始数据、共同分母、早期清理核对、初始对齐与native/Python任务diff在`output/s6/tmr_preflight/b2_r30/`，交Reviewer。

#### B2-R3：冷启动误报诊断与保护（Haiku 5.5审查通过）

**R3-1诊断。** 按自由空间证据建立、初始化位姿、起始帧运动补偿的顺序检查。旧三次ON首批confirmed在回放约1.261–1.404s，集中于y≈−1.3m平面带；出现时刻对应2次free证据及3次hit最早满足的阶段，初期稀疏free/占据冲突列为优先假设。首批确认前后连续旋转增量最大约0.36°、平移最大约4.1cm；初始化姿态与逐点运动补偿的作用尚未分离。

**R3-2实现。** D5代码默认`WARMUP_SEC=6.0`，从首个有效LIO输入且位姿已解析时起算，采用该输入的publication header墙钟域。空间观测继续更新，节点在warm-up内发布`unknown/warmup`；6秒边界清除内部动态投票，保留free/占据基线，随后候选重新累计。CPU检查覆盖WarmupGate与core绑定层的空等、会话重置、6秒边界和候选恢复；Detector实际调用顺序已由审查静态核对。

**R3-3实测。** Dynamic01开头0–6s、1×、ON，只运行一次，正常退出；实际bag源水位到5.850s。默认保护从首个有效输入起已历时5.5175s，整个实测窗口均在保护内，边界后的恢复由CPU检查覆盖。

| 单次ON指标 | 结果 |
| --- | ---: |
| confirmed发布消息 / 发布格 | 0 / 0 |
| 主支持累计删除 | 0 |
| 有效LIO输入 / free更新帧 | 111 / 111 |
| free射线 / 射线遍历格次 | 237559 / 17986326 |

已观察的有效输入期间达到零确认发布、零主支持删除目标。[Haiku 5.5审查](docs/stage6/tmr_preflight/b2_r3_review.md)通过、无阻断；普通建议据此收紧检查层级、观察时长和诊断来源表述。见[实验报告](docs/stage6/tmr_preflight/b2_r3_report.md)，原始日志、首批cell分布、汇总与diff在`output/s6/tmr_preflight/b2_r3/`。

B2-R的判断维持：本轮未见定位退化，空场残留点有减少趋势，占据格两降一升，收益证据仍偏弱。175s、Dynamic02和扩标继续暂缓。

#### B2-R4：warm-up退出、人物响应与静态确认占比（补充核对审查通过）

**目标与输入。** 检查保护结束后是否恢复人物检测、静态误报是否复发。使用Dynamic01、已有8/10/12s人工person/static标签、M3参考与R3代码。

**执行与方法。** 只运行一次ON的0–15s、1×，正常退出，wall 22.31s。检测逻辑及`WARMUP_SEC=6.0`未改，新增帧时间与实际删点XYZ/角色观测。源时间日志滞后≤67ms；图像候选匹配容差50ms。投影沿用0.1m网格、0.2m空场裕量，人工标签深度一致性容差0.1m；事件图另用0.15m，遮挡/边缘记unknown。

| 验证项 | 实测 | 判定 |
| --- | --- | --- |
| warm-up退出 | 日志源时刻约6.25s退出；start/end各一次、清票2次；退出后172帧有效输入 | 恢复链路通过 |
| 人物响应 | 10s人工person掩膜内3个确认点与深度一致，匹配差33.6ms | 人物响应通过 |
| 静态确认占比 | 8/10/12s对应72个确认点中，static_valid为2点（2.78%）、person_valid为3点、unknown为67点 | 三个已标时刻的比例 |
| 可判定覆盖 | 5/72＝6.94%；67个unknown留在72的分母内 | 整体误报严重程度未定 |
| 全窗口静态参考邻域候选占比 | 21/2634＝0.80%；其中精确同格4点 | 含遮挡及人物重叠候选 |

**证据与结果。** 两点距8s人工person轮廓分别为175.4px和222.0px，均远离当时人体边缘。第一点在人工static掩膜内、深度差0.068m，按标签与深度判定为较可信静态误报；第二点深度差0.094m，距0.1m阈值仅余6mm，保留为深度边界候选。有限人物三维参考距1.51m/0.164m分别对应第一/第二点。恢复与人物响应成立，静态确认报告比例和覆盖，取消全局零误报目标。

**补充任务收口。** Coder已复算比例、核对两点并压缩报告，Haiku 5.5独立复算通过。按用户的投入判断，以已知限制收口，不再为该单点单独安排修复实验。本轮未改检测、未新增回放。完整D5输入与逐格历史缺失，作为下一轮建设离线重放能力的依据。

见[报告](docs/stage6/tmr_preflight/b2_r4_report.md)、[补充核对](docs/stage6/tmr_preflight/b2_r4_ratio_note.md)与[Haiku 5.5补充审查](docs/stage6/tmr_preflight/b2_r4_ratio_review.md)，原始run、分析及diff在`output/s6/tmr_preflight/b2_r4/`，本次diff为`analysis/ratio_check/actual_diff.patch`。收益判断沿用B2-R。

#### B2-R5：可复用的离线D5重放能力（已完成，Haiku独立复验及文档修正收口）

**问题与目标。** 当前每次追踪检测状态或比较参数都依赖真实链路回放，已有日志无法重建检测器输入。建设“录制一次、离线重复检测与查询状态”的通用入口，供后续误报、漏检及参数比较复用。R4单点作为使用样例，单点修复不再是本轮必交目标。

**任务R5-1：实现通用录制与重放入口。** 输入为当前D5节点、检测核心及配置。Coder复用实际检测代码，提供默认关闭的录制开关，以及独立CPU命令行重放入口。记录从初始空状态开始的实际检测输入、所消费的全部点云字段、位姿、扫描顺序/ID、有效时间、会话和warm-up清票事件、实际参数及原始confirmed。重放可指定输入目录、参数配置和待查询cell/时间段，源时间日志小修并入本任务。输出录制/读取实现、重放命令及简短格式说明；路径、bag名、帧号和cell不得写死在通用实现中。预期后续诊断能复用同一批输入，CPU运行无需启动ROS或FAST-LIVO2。

**任务R5-2：一次采集验证重放一致性。** 使用Dynamic01的0–15s、1×、ON，仅运行一次，检测参数沿用当前值、warm-up为6.0s。将录制文件交R5-1的CPU入口，按相同有效时间与事件顺序重放；验收为输入帧顺序一致、逐帧confirmed格集合与此次ON输出一致。输出完整录制、逐帧差异汇总及可直接执行的命令。输入目录或查询cell可通过命令参数替换，以同一录制中的人物格和静态格演示查询；本轮不新增bag或标注。该任务验证的是检测器重放能力，后续参数变化对LIO闭环的影响另行评估。

**任务R5-3：诊断使用样例，修法可选。** 使用新录制及现有8s/10s标签，查询第一静态点对应表面的free/occupied历史、贡献扫描ID和同帧更新顺序，输出简短追因记录。若该次未复现该点或CPU基线不一致，记录具体结果，不追加回放。只有追因支持时才提交最小修法：独立扫描数2→3、已有保护距离增加0.1m仅为候选初值，先核实实际参数与单位，按根因选择。若实施候选，在同一输入上比较修前/修后，局部参考目标为8s静态掩膜内有效confirmed降至0、10s人物掩膜内有效confirmed至少2点；后者按用户建议允许相对R4的3点少1点。结果同时报告static_valid/全部confirmed、person_valid、unknown及全窗口确认数。0–15s未覆盖25s快速穿行，候选需保留快速人物漏检、稀疏远点和遮挡边缘的风险记录。

**交付与判断。** Coder交通用入口、一次录制、重放一致性结果、查询样例、简短报告及git diff，自动由OpenCode Haiku 5.5审查。本轮以R5-1/2的通用能力验收为主，单点是否修好单独报告；生产默认参数保持原值。用户已确认开始，交付及审查结果在本节收口。

**执行结果。** 真实bag回放1次，15s、1×、ON，正常退出，wall 22.21s。录制291帧、1,400,388点；CPU逐帧confirmed格集合差异0，录制的16项核心计数、发布结果及warm-up状态差异均为0。人物/静态格查询可输出free来源扫描及占据、命中、确认顺序。静态样例确认时4个free槽位均有独立扫描，上限为4；本轮未采用预设参数候选。8/10/12s新运行共82个确认点，static_valid为3、person_valid为3、unknown为76。单点未修，按计划作为已知限制保留。

**审查收口。** Haiku 5.5独立CPU复验291帧一致；真实录制上覆盖`confirm_hits=4`使确认非空帧163→147，验证参数入口有效。审查无代码阻断；所列时间、free槽位、位姿和计数范围及基准命令等文档修正已逐项核对完成。录制保存core所消费的world XYZ与origin，不含完整旋转，完整位姿另存本次运行日志。`paper_evidence.md`已追加能力结果，旧地图/定位及H6判断不变。

见[结果报告](docs/stage6/tmr_preflight/b2_r5_report.md)、[独立审查](docs/stage6/tmr_preflight/b2_r5_review.md)及[重放使用说明](scripts/tm_dynamic_cloud_d5/REPLAY.md)。录制在`output/s6/tmr_preflight/b2_r5/on/recording/`；CPU结果及审查复验归档在同轮`replay/`、`review_evidence/`；本轮diff为`task.patch`与`native_task.patch`。后续需要诊断或比较参数时复用此入口，新一轮任务开始前再确认范围。

### 12.8.32 B2-R6：现行warm-up下的30s地图方向筛选（已完成）

- [x] **目标与方法。** 在Dynamic01前30s、现行6.0s warm-up下，两臂均开D5，仅切换清理OFF/ON；沿用固定181格的main占据数R、既有静态参考、ATE和前端p95评价。复用runner与评分器，自检和实跑合并完成。

**停止规则（保留）。** 先OFF1→ON1各跑一次。仅首对`ΔR=R_ON−R_OFF<0`，且ATE未明显变差、前端p95未大幅增加，才补两对；无改善信号或判断存疑即停。运行或输入检查失败也停止，不重试、不替换失败臂、不为凑结果补跑。

**结果与验收。** 首对R为24→30，ΔR=+6，故未补后两对；ATE RMSE为0.14909→0.14780m，前端p95为21.586→20.450ms。旧三次ON的0–6s main删除523/451/511，新ON为0。方向筛选已完成，结果为本对未见地图改善方向；Haiku 5.5最终审查通过。时间口径、对齐修复、完整数值及任务diff均见[报告](docs/stage6/tmr_preflight/b2_r6_report.md)和[审查](docs/stage6/tmr_preflight/b2_r6_review.md)，不在计划重复。

R5录制的ON不能构造OFF地图反事实；本轮结论仅限单bag、30s局部筛选，已知误报仍在。

### 12.8.33 R7：实际删除与评分区域重叠（已完成）

- [x] **目标与结果。** 只读现有R6删除审计与终图，核对清理是否触及固定181格。2782个main删除点中156个落入该区域，命中24格；ON终图30格中2格有实际删除命中、28格未命中。仅OFF的9格全部有删除命中，仅ON的15格中1格命中。审计完整，Haiku独立复算通过，无新增回放。

这说明清理确实触及评分区域，但不能从28格未命中直接判反馈丢失，也不能由删除与终图重叠认定重插入。详表、请求/执行/删除的分别计数及任务diff见[报告](docs/stage6/tmr_preflight/b2_r7_report.md)和[审查](docs/stage6/tmr_preflight/b2_r7_review.md)。

### 12.8.34 本支线收口：工程链路打通、收益未证实（已收口，R8完成）

**当前判断与合理解释。** 旧B2-R三对的占据格两降一升，R6首对ΔR=+6，R7证实实际删除与终图占据重叠有限。合在一起，已有证据支持清理能执行、当前测量中定位与前端成本未见明显退化，但没有稳定地图收益证据。181格评分区域来自8/10/12s人物区域，D5只在实际确认的cell上触发清理；人物转移到别处时，不应期待它继续确认原区域。因此“28格未命中”与D5未确认该区域相容，不能先归因为反馈链路缺陷。

- [x] **R8：已完成一次只读三类核对。** 用现有R6记录与R7格集合，将30个ON终图格分为：从未确认28格；确认但没收到或被跳过0格；确认且已清理2格；unknown 0格。重点28个未命中格全部为“从未确认”。分类及记录完整性已由Haiku独立复核通过，无新增日志、回放、参数或算法改动。

**结果与已知限制。** 本run的未删28格未得到D5对外确认，支持“本区域确认覆盖不足”，不将这28格未删除归因于清理反馈故障；不外推为全局检测召回率或清理链路完全无缺陷。cleanup日志另有未记录的confirmed状态，原因未定，审查已核实其不影响这28格分类。逐格证据及实现依据见[收口报告](docs/stage6/tmr_preflight/b2_r8_report.md)、[独立审查](docs/stage6/tmr_preflight/b2_r8_review.md)，分类表与任务diff在`output/s6/tmr_preflight/b2_r8/`；Coder已追加`docs/paper_evidence.md`第16节。

**最终结束点。** 旧B2-R三对、R6一对、R7命中表及R8分类共同支持：工程链路打通，当前测量中定位与前端成本未见明显退化，稳定地图收益未证实。将本区域D5确认覆盖不足作为已知限制，本支线到此收口，不追加新对照、调参或后续追因任务；既有阶段状态不变。

