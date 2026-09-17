# T-S6-4 在线 ROS 闭环实验分析（阶段 6 E-S6）

**来源**：plan.md §12/§12.1；review.md §AV/§AW/§AX；运行手册 `docs/stage6/s6_runbook_t_s6_3.md`
**执行说明**：按用户指令由 agent 用 `scripts/s6_run_online.py` 执行五终端等价流程（run001/run002，
`docs/stage6/s6_run00{1,2}_raw_results/`）。本轮为 **review §AW/§AX 返工后的重跑**：
计量口径修正、在线 `header_ts/lidar_cloud_ts` 链路修复、发布 stamp 单调契约、gate③ 严格样本判定、
同窗并行采集与 provenance 补全（见 `s6_full_protocol_history.md` §6D）。时钟模式 = **sim**
（`/use_sim_time=true` + `rosbag play --clock`，与 plan §12 一致；wall-clock 不再使用）。
**四门槛结论**：① 主循环 FPS **失败**（中位 14.1/14.4 Hz，p10 11.0/10.2，覆盖率 0.92，无长停顿）；
② `voxel_source_hz` 中位 **1.1/1.0 Hz**，落 8--12 Hz 区间之外（区间本身仍标「待定依据」→ 正式判定
**无结论**）；③ 发布者可消费性 **通过**（四话题 hz>0、每话题 10 条 stamp 严格递增、
`dynamic_voxels.frame_id=camera_init`）；④ **不 OOM**（峰值 2197/2145 MiB）。**H6 未通过；阶段 6 最终
判定由 Planner 给出。**

## 1. 执行 provenance（重跑）

| 项 | run001 | run002 |
|----|--------|--------|
| 日期/窗口 | 2026-09-17 12:21--12:23 | 2026-09-17 12:24--12:26 |
| 时钟模式 | **sim**（`/use_sim_time=true` + `rosbag --clock`；`ros_params.yaml` 记录 `use_sim_time: true`） | 同 |
| T0 / T1（epoch） | 1789618856 / 1789618870 | 1789619036 / 1789619050 |
| 采集窗口 | 120 s（分析取 T1 起 60 s，12 行，覆盖率 0.92） | 同 |
| bag | `…/datasets/Dynamic01.bag`，2 296 577 132 B，sha256 `a32001be…d7f0` | 同 |
| FAST-LIVO2 | HEAD `b145cbdd…`，dirty（完整 diff + 未跟踪配置内容/sha256 见 `fastlivo2_git.txt` / `fastlivo2_untracked.txt`） | 同 |
| GS 代码 | 本轮含 §6D 修复（metering / 在线时间戳链路 / 发布 stamp 契约 / sim-time stale 门控），dirty 状态见 `gs_git.txt` | 同 |
| train_slam 命令 | 同冻结模板（含动态门控 + `--dynamic_voxel_frame_id camera_init --publish_dynamic_voxels` + `--fps_*`） | 同 |
| 监控 | 四 hz / 四 stamp / TF / gpu 全部 **T1 同窗并行**，逐项记录命令/起止/返回码（`monitor_status.json`） | 同 |

## 2. 四门槛结果（冻结口径）

| 门槛 | 冻结口径 | run001 | run002 | 判定 |
|------|----------|--------|--------|------|
| ① 主循环吞吐 | `fps_log.csv` `fps`，T1 起 60 s 中位数 ≥30 | **14.1 Hz**（mean 13.98，p10 11.0，min 0.0，max 23.4） | **14.4 Hz**（mean 13.95，p10 10.2，min 0.0，max 21.8） | **失败** |
| ② 动态更新频率 | `voxel_source_hz` 同窗中位数；8--12 Hz 标「待定依据」 | **1.1 Hz**（max 1.4） | **1.0 Hz**（max 1.4） | **out_of_band；正式判定 no_conclusion（依据待补）** |
| ③ 发布者可消费性 | 四话题 hz>0；stamp 严格递增（≥3 样本）；frame_id=camera_init | hz 0.32/0.33/0.33/**15.97**；stamp 10/10 递增；frame_id ✓ | hz 0.32/0.32/0.32/**16.04**；stamp 10/10 递增；frame_id ✓ | **通过** |
| ④ 显存 | 不 OOM + 报告峰值（无硬上限） | 峰值 **2197 MiB**（n=122） | 峰值 **2145 MiB**（n=123） | **不 OOM** |
| 可重复性 | 四项波动 <10% | — | — | FPS **2.08%**、`voxel_source_hz` **9.09%**（均 <10%）→ 可重复 |

**窗口覆盖/停顿（review §AX P1）**：60 s 窗口内 12 行、行间隔中位 ~5.00 s、最大 5.04 s、**无 >2.5×
间隔的停顿**、1 行为 0 速率（iter1000 的 SSIM/LPIPS 评估段被背景 logger 如实记录）；累计口径
`841/839` 次迭代 / 58.3 s ≈ **14.42/14.39 Hz**，与中位数一致（中位数未被停顿掩盖）。

## 3. 在线时间戳链路与门槛②语义（§6D 修复后）

- **修复生效**：在线 `_keyframe_to_camera` 现设置 `cam.header_ts`，LiDAR 绑定时经
  `get_lidar_depth_with_metadata` 写入 `cam.lidar_cloud_ts`（匹配点云源时间）。
  两 run 的 `dynamic_voxel_dropped_invalid_ts` 全程 **0**（修复前累计 1289/1278），
  `voxel_cells` 达 **576/643**，`voxel_update_total` **128/125**、`voxel_source_total` **112/106**。
- **门槛②实测 1.1/1.0 Hz 的解释**：`voxel_source_hz` 的定义是"被接受且刷新历史最大源时间戳的
  前进速率"。在线训练循环从 32 帧窗口内**随机采样历史相机**，`ordered=True` 会拒绝源时间倒退的
  更新；因此该指标受"随机采样 + 源时间单调前进"共同限制，约为 `主循环 FPS × 前进采样占比`，
  **不直接等于 LiDAR 输入速率（10--40 Hz）**。本结果说明：按冻结口径，本平台实测为 ~1 Hz，
  与 8--12 Hz 区间不符；但区间依据仍缺失（plan §12.1），故只记观测、正式判定无结论。
- **发布路径仍为空**：`dynamic_voxel_frontend_safe` 两 run 均为 0，`dynamic_voxels` 话题 16 Hz
  但内容为空。量化：`source_to_publish_latency_sec` 中位数 **1.59/1.52 s**（min 0.10/0.17，
  max 55.3/54.0），远超默认 `--dynamic_voxel_frontend_max_latency_sec 0.1` → 按契约发布清空云。
  这是**系统行为限制**（源时间前进慢 + 前门限 0.1 s 过紧），不是消息未发布；是否调整前门限属
  验收口径问题，需 Planner 决定。
- **发布 stamp 契约**：valid 云用源时间、clear 云用当前 ROS 时间，现由单调保护
  （`max(candidate, last+1e-6)`）保证严格递增；sim 模式下两者同 epoch。两 run 的
  `dynamic_voxels` 10/10 stamp 严格递增即为该契约的直接证据。

## 4. 门槛①细节与系统行为限制

- 主循环 `iter_ms_mean` ~61--70 ms，`data_wait_ms` ~0 → 计算受限；FAST-LIVO2 同机实时运行是主要
  竞争来源。60 s 窗口的 p10 仅 10--11 Hz，说明窗口内存在周期性慢迭代而非单点抖动。
- **系统行为计数（`train_stdout.log`，两 run 量级一致）**：
  `pointcloud_queue_full` 24/24、`low_motion_drop` 132/131、`empty_clear_cloud` 85/86、
  `frame_flush` 26/27、`pointcloud_extend` 1432/1469、`eval_pass` 2/2、`lidar_bind_failed` 0/0、
  `stale_keyframe_drop` 0/0。点云队列满、低运动丢帧与空清云是持续存在的负载/契约现象，
  **不作为通过证据，也不隐藏于"通过（附限制）"之后**；门槛①的失败与这些现象同源（在线处理负载重）。

## 5. 门槛③证据（本轮已满足样本要求）

- 四话题 `rostopic hz` >0（图像 0.32--0.33 Hz 由 `iteration % 50` 节流；体素 15.97/16.04 Hz）。
- 四话题各 **10 条** `header` 样本，`(secs,nsecs)` 解析后**严格递增**（run001/run002 均通过）；
  `dynamic_voxels.frame_id = camera_init`。
- rviz 截图：`rviz_screenshot.png`（两 run）；图像面板正常、TF `camera_init→aft_mapped` 存在、
  体素点云为空（与 §3 的发布路径一致）。按项目规则，视觉"无明显异常"的最终确认请用户/Planner
  复核截图；agent 不替代人工视觉结论。

## 6. 门槛④与可重复性

- 显存峰值 **2197/2145 MiB**，全程无 OOM；高于离线基线 1159--1373 MiB（+0.8 GB 量级），
  方向与 FAST-LIVO2 同机、ROS 发布、在线 extend（~1450 次）一致（未逐项归因）。
- 可重复性：FPS 中位相对差 2.08%、`voxel_source_hz` 9.09%，均 <10%；hz、stamp、显存同量级。

## 7. 已知问题与建议（供 Planner 决策，不代判）

| # | 问题 | 影响 | 建议 |
|---|------|------|------|
| P1 | 主循环 ~14 Hz，未达 30 FPS；p10 10--11 Hz，队列满/丢帧/低运动丢弃持续出现 | ① | Planner 决定：接受平台现实并修改吞吐口径（需依据）/ 隔离 FAST-LIVO2 后重测 / E-S6-R2 |
| P2 | `voxel_source_hz`=~1 Hz 受"随机历史采样 + ordered 单调前进"限制，非 LiDAR 输入速率 | ② | Planner 明确"动态更新频率"目标语义（源时间前进率 vs 输入/发布 cadence），并补齐 8--12 Hz 依据 |
| P3 | 发布前门限 0.1 s 导致 `dynamic_voxels` 恒为空（latency 中位 ~1.5 s） | ③（内容）/② | 决定前门限是否按源时钟语义调整；调整需重新预注册 |
| P4 | 点云队列满、低运动丢帧、空清云等系统行为 | ①②③ | 作为范围限制登记；如需消除，另立性能优化任务 |
| P5 | 门槛② 8--12 Hz 区间无追溯依据（plan §12.1） | ② | 补齐依据前不得写入 `paper_evidence.md` |

## 8. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §12 T-S6-3 重跑（review §AW/§AX 返工）+ T-S6-4 分析
代码修改：train_slam.py（MainLoopRateTracker 速率含空闲 + 累计计数 + 后台周期 logger；
  DynamicVoxelMap 速率含空闲 + 累计/窗口计数；loss_log/fps_log 字段扩展；发布 stamp 单调保护）；
  scene/__init__.py（在线 header_ts/lidar_cloud_ts 链路、stale 门控时钟随 sim-time）；
  scripts/test_s6_metrics.py（突发后空闲/长停顿/窗口边界断言）；scripts/s6_analyze_runs.py
  （gate③ 严格样本、窗口覆盖/停顿、系统行为计数）；scripts/s6_run_online.py（同窗并行监控+状态、
  provenance 补全、sim 模式）
实验命令与输入：scripts/s6_run_online.py --run-id run001/run002 --mode full --clock-mode sim
产物路径：docs/stage6/s6_run00{1,2}_raw_results/（九项必交 + provenance + monitor_status.json +
  bag_sha256 + gs_git + fastlivo2_untracked）；output/s6/s6_analysis.json；本文件
实际结果（含失败样本）：
  ① FPS 中位 14.1/14.4 Hz（fail；p10 11.0/10.2，覆盖率 0.92，无长停顿，累计 14.42/14.39 Hz）；
  ② voxel_source_hz 中位 1.1/1.0（out_of_band；正式判定 no_conclusion——区间依据待补）；
  ③ 通过（四话题 hz>0、10/10 stamp 严格递增、frame_id=camera_init、rviz 截图待人工复核）；
  ④ 不 OOM，峰值 2197/2145 MiB；可重复性 FPS 2.08%、voxel_source 9.09%；
  在线链路修复生效：dropped_invalid_ts 0/0、voxel_cells 576/643；
  发布路径 latency 中位 1.59/1.52 s > 0.1 s → dynamic_voxels 仍为空清云
验收门槛：H6 未通过（①失败、②未达标）；③通过；④不 OOM；阶段 6 由 Planner 裁定
边界条件与剩余风险：§7 P1--P5；sim 时钟与 wall-clock 结论未做跨模式比较
阶段性结论：返工关闭了 §AW/§AX 指出的计量、样本判定、采集流程与在线时间戳链路问题；重跑结果
  显示平台吞吐 ~14 Hz、按冻结口径的动态源时间前进 ~1 Hz，均未达计划目标
建议下一步：Planner 裁定 P1/P2/P3（口径修订/性能隔离/E-S6-R2），补齐门槛②依据后再定阶段状态
论文证据更新：无（H6 未通过）
```

## 9. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §12/§12.1；review.md §AW/§AX；runbook |
| 代码修复 | `train_slam.py`、`scene/__init__.py`、`scripts/test_s6_metrics.py`（本提交，见 protocol history §6D） |
| 执行脚本 | `scripts/s6_run_online.py`；分析 `scripts/s6_analyze_runs.py` → `output/s6/s6_analysis.json` |
| 原始数据 | `docs/stage6/s6_run001_raw_results/`、`s6_run002_raw_results/`（含 `monitor_status.json`、`bag_sha256.txt`、`gs_git.txt`、`fastlivo2_untracked.txt`） |
| 环境 | gs_env（rospy Noetic）+ ROS Noetic sim time + FAST-LIVO2 dirty `b145cbdd`；RTX 3060 Laptop 6 GB |
