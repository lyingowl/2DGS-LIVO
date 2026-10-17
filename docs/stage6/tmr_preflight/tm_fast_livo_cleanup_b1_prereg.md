# SVC-B1-P 预注册：FAST-LIVO2 清理 OFF/ON 描述性成对验证

**状态：B1-P 冻结，先于任何 B1-R 新回放。写入后不再修改；执行前以 `prepare/prereg_hash.json` 的 sha256 为准。**
**日期：2026-10-26。角色：opencode Coder；Planner 只写 plan。未运行 ROS/rosbag/回放，B1-R 未执行。**

## 1. 范围与非目标

本轮只回答 FAST-LIVO2 清理开关在**原始 Dynamic01 前 30 s、1×、一次 OFF→ON 成对短运行**中的三项描述性效果：

1. 人物参考域内实际 LIO 地图支持条目/平面/节点数，以及静态哨兵；
2. 合格 ATE/漂移，或明确“定位未验证”及资格不足说明；
3. 前端地图处理时间、清理动作耗时、CPU/RSS 与未处理/失败数。

不做的内容：不验证 GS 残影、2DGS 尺度、D1–D4 延迟优化、成熟节点支持扩展、检测/清理语义修改、全地图长期质量、暂静复动、通用 SOTA 比较。不因缺 ATE 阻塞地图计数和耗时；不因一对运行宣称统计非劣或普遍有效。

## 2. 冻结输入

| 输入 | 值 |
| --- | --- |
| 原始 bag | `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag` |
| bag sha256 | `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0` |
| 片段 | 前 30.0 s，1×，无暂停/无换段 |
| bag 起点 lidar stamp | `1732437229.341162`（A1 会话首 LiDAR stamp） |
| D5 core sha256 | `62a07b18b84a9181ea3892fcac01c809719fcb26ffc999231e72cc677b430817` |
| D5 calib sha256 | `8c8cfa871ce461778e0aa6a2745b5621186b68835973472731b21ab87126c87f` |
| 2dgs HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| FAST-LIVO2 HEAD | `b145cbdd5816176f2962036ce081d6c6cf2fcf9a` |
| 运行代码 hash | `prepare/code_hashes.json`（含两树任务触及文件） |
| ROI 合同 | `prepare/rois.json`，sha256 `996161381c801d7281892df901594d0ed0a0038576807fe126d6427eab5a0c86` |
| ROI 资格 | `prepare/roi_qualification.json` |
| 定位资格 | `prepare/localization_qualification.json` |

## 3. 两臂定义

| 项 | OFF | ON |
| --- | --- | --- |
| `dyn_cleanup_enabled` | true | true |
| `dyn_cleanup_apply` | **false** | **true** |
| D5 检测 | 运行，同一 core/calib/topic | 运行，同一 core/calib/topic |
| status 订阅/JSON 解析/session/frame/cell-size/confirmed/empty/100 ms 时效判断 | **保留** | 保留 |
| LIO `filterVoxelMap` / VIO `pruneVisualMap` | **不执行** | 执行既有 A1 保守路径 |
| 地图清理日志 | `status_off_skipped`（记录请求 cell 数） | `status_executed` |
| 终点 census/导出 | 执行 | 执行 |
| 初始地图/会话 | 空地图、新 session | 空地图、新 session |
| ROS master | 独立端口 11351 | 独立端口 11352 |

两臂顺序固定 OFF → ON；每臂先正常退出并保存产物，再启动下一臂。两臂原始输入、D5、订阅/解析/导出、日志负载相同；OFF 只跳过地图实际修改。派生 cloud/检测可因闭环位姿变化而不同，不宣称固定检测输出的单因素机制证明。

## 4. 命令（无省略；数组全文以 prepare JSON 为准）

运行器入口（B1-R 才执行，B1-P 只用 `--dry-run`）：

```bash
python3 /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_fast_livo_cleanup_b1_run.py \
  --arm both --duration 30.0 --exit-timeout 30.0
```

OFF launch（完整一行）：

```text
roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false play_bag:=false dyn_cleanup_enabled:=true dyn_cleanup_apply:=false dyn_cleanup_log:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/off/dyn_cleanup.jsonl dyn_cleanup_census:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/off/census.json dyn_cleanup_census_rois:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/rois.json dyn_cleanup_runtime_log:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/off/runtime.jsonl
```

ON launch（完整一行）：

```text
roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false play_bag:=false dyn_cleanup_enabled:=true dyn_cleanup_apply:=true dyn_cleanup_log:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/on/dyn_cleanup.jsonl dyn_cleanup_census:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/on/census.json dyn_cleanup_census_rois:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/rois.json dyn_cleanup_runtime_log:=/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/fast_livo_cleanup_b1/on/runtime.jsonl
```

OFF/ON 的 D5、bag、master 完整数组见：

- `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/commands_off.json`
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/commands_on.json`

两臂 D5 使用同一 `detector_node.py`、`libdynamic_cloud_core.so`、`m3dgr_mid360.yaml`、`--source-mode online`、`--session-topic /slam_livo_map_session`、`--session-max-silence 5.0`、同一 bag sha；仅 `--run-id` 与输出路径按臂区分。bag 命令均为 `rosbag play --quiet --duration=30 <Dynamic01.bag>`。无 RViz、无 2DGS、无下游模拟。

## 5. 人物/静态参考域合同

### 5.1 独立人工人物域

来源：既有 calibration pack 的人工 labelme 动态矩形，位于前 30 s 内的 `kf000031`（约 +10.0006 s）和 `kf000079`（约 +25.6381 s）。世界lifting 使用**更早的** `r3q0_ctl001` replay keyframe pose 与 `cloud_registered` 世界点，沿用 D5 `eval_rois` 的规则：矩形内点、`depth<=p10+0.7 m`、取中位数为中心、`radius=min(1.1,max(0.9,p95+0.2))`。不使用 B1 ON 删点、删点数量排序或 B1 运行结果选 ROI。

| 区域 | 中心 (camera_init, m) | 半径 m | 参考时刻 |
| --- | --- | ---: | ---: |
| `person_uid31` | `[4.538871, 0.355088, 1.941601]` | 0.9 | +10.0006 s |
| `person_uid79` | `[4.113552, 3.308774, 1.468837]` | 1.1 | +25.6381 s |

这两处是“人物在参考时刻的世界位置”，不是完整人物轨迹；计数只覆盖这两个固定域及它们的并集，不外推到全时段人物污染。

### 5.2 静态哨兵

复用 D5 `eval_rois.json` 的固定 back-left 世界盒：`lo=[-2.0,-4.0,0.0]`，`hi=[1.0,-1.0,2.5]`，与两个人物中心距离 3.79 m / 5.32 m。它只作粗粒度误删哨兵，不是语义静态分割；其变化不单独证明质量。

### 5.3 D5 条件域

规则：OFF 臂 `dyn_cleanup.jsonl` 中 `event=status_recv`、`status_state=confirmed` 的 cleanup cells 并集，固定于 OFF 结束后、ON 开始前；ON 复用同一集合。该域必须标注“检测器条件区域”，**不是独立人工真值**；其删点只支持执行作用，不单独支持质量改善。

### 5.4 计数规则（终点、冻结地图）

- 计数对象：实际 LIO `voxel_map_` 的 `VoxelOctoTree::temp_points_` 条目，不是本轮输入 cloud，也不是只导出某个临时缓冲。
- 主支持条目：无子节点且 `supports_complete_=true` 的节点内、落在区域内的条目；祖先副本：有子节点且 complete 的条目，单独列；不完整支持：`supports_complete_=false` 的条目，单独列。
- 平面：主计数规则为**平面中心落在区域内**；另报“节点 AABB 与区域 AABB 相交”的平面节点数，作为边界敏感性，不把整平面数当精确人物点数。
- 成熟/终端节点无可证支持：记 `unavailable_terminal_nodes`，点数为**不可得**，不记 0；同时报该节点上可观测平面数。
- VIO：`VIOManager::feat_map` 的 `VisualPoint` 区域计数只作附表。
- 共同终点：最后一个输入后冻结地图；census 在 `savePCD()` 之前、在线循环之外执行；`census_ms` 与在线处理时间分开。
- source 水位：census 记录 `cloud_publish_count`、`cloud_seq_last`、`cloud_stamp_last`、`started_lidar_stamp`、session id、`census_unix`。
- 同时导出 `census.json.cells.jsonl`（全图 0.1 m cell 聚合，供 D5 条件域联接）、`census.json.planes.jsonl`、`census.json.vio_cells.jsonl`；导出量不按 ROI 事后裁剪。

## 6. 三项指标与判读

### 6.1 人物区域实际 LIO 支持点/平面

报告 OFF/ON 各自：区域内 `support_entries`、`main_support_entries`、`ancestor_copy_entries`、`incomplete_support_entries`、`cells_with_support`、`candidate/eligible` 节点、`unavailable_terminal_nodes`、`plane_centers_in_region`、`plane_nodes_intersecting`、`visual_points`。给原值、差值和相对变化；两个人物域分别列，并给并集口径（若可计算）。不设 10%/1 个百分点/20/100 格门槛。若 OFF 人物域本来无支持，记“无可检验删点”，不算通过；若 ON 减少但静态哨兵同时明显减少，不判地图改善。

### 6.2 定位

当前 `/vrpn_client_node/UGV/pose` 的 frame/坐标、刚体外参、源时间对应和覆盖未验证；`/tf` 仅有 `camera_init→aft_mapped`；因此**不计算 ATE、不伪造漂移**，定位记“未验证”。B1-R 只报告工程指标：轨迹有限/非有限行数、每臂最大平移步长、共同相对时间上的位置差（不是 ATE）、日志中可见的丢跟踪/重定位标记（若有）。不把两轨迹接近、起终点距离或正常退出解释为无定位伤害。若未来要算 ATE，50 ms 是初始时间容差（约半个 10 Hz LiDAR 周期）；收紧到 20 ms 必须在运行前重新冻结。定位缺项不阻塞第 1、3 项。

### 6.3 运行时间

- 前端每次地图处理：`stateEstimationAndMapping()` 的 wall-time，按 LIO/VIO 分列，给 n、p50/p95/max、总和；不含 `sync_packages()` 等待。
- 清理动作：`status_executed` / `status_off_skipped` 的 `action_ms`，给 p50/p95/max；OFF 的动作只含解析/决策，不含地图写。
- 总处理时间：前端处理总和 + 清理动作总和分别列，不用“处理得更少的一臂”的均值代替。
- census 导出：`census_ms` 单列，不计入在线处理。
- 资源：runner 采样 FAST-LIVO2 与 D5 的 `/proc` CPU% 与 RSS，给 p50/p95/max；附同输入总预算与未处理/失败数（D5 summary、帧日志）。
- 初始关注线：前端处理 p50 相对增加 5%（工程预算提醒），同时看 p95/max 与处理覆盖；不足以估计尾延迟时明确“无结论”，不据中位数代替。该线不随结果修改，也不作为一对运行的统计非劣证明。

## 7. 失败、停止与收尾

- 每臂从空地图/新会话启动；先跑 OFF，正常退出并落盘后再跑 ON。
- bag 30 s 结束后最多 30 s wall-time 等待正常退出；超时记失败。失败退出、非有限状态、关键产物（census/node_summary/commands/code_hashes）缺失时停止后续臂，保留 attempt，不补跑、不换段、不延长。
- 关闭顺序：bag → D5 → 前端 → ROS master；先 SIGINT，再按需 SIGTERM/SIGKILL；保存 `exit.json`。
- 不自动 commit/push；不修改 `plan.md`、`review.md`、旧报告/旧实验；不派其它模型或子代理。

## 8. 产物

- `output/s6/tmr_preflight/fast_livo_cleanup_b1/{off,on}/`：命令、hash、日志、census、runtime、resource、FAST-LIVO2 `mat_out` 快照、exit。
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/`：`analysis.json`、`summary.md`、`b1l_missing_correlation.json`。
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/`：两树任务专属增量 patch 与 `git diff --check`。
- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_prepare_report.md`（本准备阶段）。
- B1-R 后：`tm_fast_livo_cleanup_b1_run_report.md`（由 Coder 写，Reviewer 独立核对）。
- B1-L：`tm_fast_livo_cleanup_b1_missing_feedback_note.md`（本准备阶段只读诊断，无 source diff、无修复）。

## 9. 结论边界

一次 30 s 成对运行最多支持该片段的描述性工程效果；不能宣布全地图质量、长期定位、暂静复动或统计非劣。定位未验证时，最终只能声称第 1、3 项有数据、第 2 项缺项；不能声称三项均验收。任何阈值都不因结果修改。
