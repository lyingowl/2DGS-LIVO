# SVC-B1-P 准备报告：FAST-LIVO2 清理 OFF/ON 对照

**日期：2026-10-26。角色：opencode Coder；Planner 仅写 plan。**
**状态：B1-P 准备完成，并已按独立复核 B1–B5 做最小修复与重冻结；是否放行 B1-R 由独立 Reviewer/Planner 复核，Coder 不自行判定。定位 ATE/漂移未验证，最终不能声称三项均验收。本次未运行 ROS、rosbag 或任何新回放，未执行 B1-R。**

## 1. 结论

- 已按 §12.8.30 冻结原始 Dynamic01 前 30 s、1×、OFF→ON 的完整命令、输入 hash、代码 hash、人物条件球域/静态哨兵和三项判读口径。
- 已实现最小 OFF 开关：`dynamic_cleanup/apply=false` 时保留 D5、status 订阅、JSON 解析、session/frame/cell-size/confirmed/empty/100 ms 时效判断和日志，只跳过 LIO/VIO 地图实际修改。
- 已实现终点只读 census：在最后一个输入后、`savePCD()` 前冻结地图，按人物条件球域/静态哨兵统计主支持条目、祖先副本、不完整支持、平面中心/节点相交、不可得终端节点和 VIO 附表；`census_map_ms` 与 `census_total_ms` 分开。
- 已实现前端 `stateEstimationAndMapping()` wall-time、清理动作时间、census 导出时间和 CPU/RSS 采样。
- 构建与 CPU 定点检查通过；未进行任何真实运行。
- 已按独立复核 B1–B5 修复：OFF 失败即停止、旧产物归档/新鲜度门、bag 自然退出与源水位配对、analyzer 缺项即 `valid=false`、人物域降级为 `conditional_human_label_sphere` 并增加 B1 OFF→r3q0 对齐检查；C++ census/动作计时语义收窄并重冻结。
- 定位：`/vrpn_client_node/UGV/pose` 的 frame/坐标、刚体外参、源时间对应和覆盖未验证；本轮**不计算 ATE、不伪造漂移**。B1-R 只报告工程轨迹差异。
- B1-L 只读诊断已完成：35 条未收到（33 confirmed + 1 candidate + 1 unknown）全部 session 匹配、且都不是下一回调前的最后一条发布；这与 latest-one 覆盖一致，但无传输计数器，**根因仍未证实**；无 source diff、无修复。

## 2. 两个工作树与开工基线

| 树 | HEAD | 开工 dirty 条目 | 受保护文件 |
| --- | --- | ---: | --- |
| 2dgs | `630f0f9ca334084647d4ec5207d41896f2e9f18a` | 427 | `plan.md` `2766f94f…`、`review.md` `90379cb0…`（与开工一致） |
| FAST-LIVO2 | `b145cbdd5816176f2962036ce081d6c6cf2fcf9a` | 27 | 无 plan/review |

基线目录：`output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/baseline/{2dgs,fastlivo}/`。含 `status_start.txt`、`tracked_start.patch`、`untracked_start.txt`、`head.txt`、触及文件原始副本及 `touched_hashes_start.txt`。既有 dirty 修改未计入本轮，未 commit/reset/push。

## 3. 必要最小实现

### 3.1 FAST-LIVO2

| 文件 | 变更 | 是否改检测/清理语义 |
| --- | --- | --- |
| `include/dyn_cleanup.h` | 增加 `apply_`、census/runtime 参数、`noteMapProcessing`、`exportCensus` 及私有写出函数 | 否 |
| `src/dyn_cleanup.cpp` | 读取 `apply`/census/runtime 参数；OFF 在 decode 后、`filterVoxelMap` 前返回并记 `status_off_skipped`；终点 census/JSONL 导出；记录首/末 source stamp、`census_map_ms`/`census_total_ms`、`post_decision_action_ms` | 否（OFF 不调用 LIO/VIO 清理） |
| `include/dyn_cleanup_core.h` | 增加只读 `CensusRegion`/`CensusRegionStats`/`mapCensus` | 否 |
| `src/dyn_cleanup_core.cpp` | 只读遍历 `voxel_map_` 与 `feat_map`，按主支持/祖先副本/不完整/平面/不可得终端分类 | 否 |
| `src/LIVMapper.cpp` | 计时 `stateEstimationAndMapping()`；循环退出后 `exportCensus` 再 `shutdown` | 否 |
| `launch/mapping_m3dgr_mid360.launch` | 增加 `dyn_cleanup_apply`、`dyn_cleanup_census`、`dyn_cleanup_census_rois`、`dyn_cleanup_runtime_log` | 否 |
| `tests/test_dyn_cleanup.cpp` | 增加 `testEndpointCensus` 定点检查 | 否 |

未增加成熟节点支持存储、未改 0.1 m/3hits/0.5 s/100 ms/latest-one/不可重建节点跳过；未改 ROS 订阅队列、线程或关闭顺序。

### 3.2 2dgs

新增（不改既有生产代码）：

- `scripts/tm_fast_livo_cleanup_b1_roi.py`：从既有 labelme + r3q0 replay 冻结人物/静态 ROI。
- `scripts/tm_fast_livo_cleanup_b1_run.py`：OFF/ON 成对运行器；`--dry-run` 只写命令/hash。
- `scripts/tm_fast_livo_cleanup_b1_analyze.py`：三项指标、D5 条件域、定位未验证说明。
- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_prereg.md`、本报告、B1-L note。

## 4. 检查结果

| 检查 | 命令/产物 | 结果 |
| --- | --- | --- |
| FAST-LIVO2 构建 | `catkin_make --pkg fast_livo -j4`；`prepare/checks_build.log` | 成功，`fastlivo_mapping` 已链接 |
| 定点测试 | `test_dyn_cleanup`；`prepare/checks_test_dyn_cleanup.txt` | 70 个 PASS，`ALL_CHECKS_PASS failures=0`，含新增 census 检查 |
| Python 语法 | `py_compile` 三个 B1 脚本；`prepare/checks_py_compile.txt` | OK |
| launch XML | `prepare/checks_source_contract.txt` | 解析 OK；4 个新 arg 存在 |
| OFF 早退顺序 | 同上 | `if (!apply_)` 在 `filterVoxelMap`/`pruneVisualMap` 之前并返回 |
| census 只读 | 同上 | `mapCensus` 段无 `temp_points_.swap` |
| ROI 冻结 | `prepare/roi_run.log`、`rois.json`、`roi_qualification.json` | 成功；人物 31/79 与静态盒已写入 |
| 命令 dry-run | `prepare/dry_run.json`、`commands_{off,on}.json` | 成功；未启动 ROS/rosbag |
| `git diff --check` | `prepare/git_diff_check_fastlivo.txt`、`git_diff_check_fastlivo_task.txt`、`git_diff_check_2dgs_task.txt` | 全树检查有 7 处**既有** `LIVMapper.cpp` 行尾空白；任务增量检查无空白错误；2dgs 新文件无错误 |
| 最终自检 | `prepare/final_self_check.json` | code hashes 17/17、预注册/addendum/ROI hash 匹配、两 patch hash、plan/review 未变、构建/70 PASS |

## 5. 完整命令与 hash

运行器入口（B1-R）：

```bash
python3 /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_fast_livo_cleanup_b1_run.py \
  --arm both --duration 30.0 --exit-timeout 30.0
```

OFF/ON 完整 launch 行、D5 数组、bag 数组、master 端口、输出路径、退出规则：

- `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/commands_off.json`
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/commands_on.json`

关键输入：

| 输入 | sha256 |
| --- | --- |
| Dynamic01.bag | `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0` |
| D5 core | `62a07b18b84a9181ea3892fcac01c809719fcb26ffc999231e72cc677b430817` |
| D5 calib | `8c8cfa871ce461778e0aa6a2745b5621186b68835973472731b21ab87126c87f` |
| ROI 合同 | `996161381c801d7281892df901594d0ed0a0038576807fe126d6427eab5a0c86` |
| 预注册 | `33d2ed3ad5041368782ee2b4734e9f70bad49716e5a12a4e13f0e2dac5064e63`（`prepare/prereg_hash.json`） |
| 预注册 addendum | `2275c9974c9196c759226fb311081b2f30cb8edfed2e2c85eab6c81ab229e378`（`prepare/prereg_addendum_hash.json`） |

运行代码 hash：`prepare/code_hashes.json`（17 个文件，含两树触及文件和数据脚本）。注意：`code_hashes.json` 在最后一次脚本编辑后由 dry-run 重写；以该文件为准。

## 6. 人物/静态参考域

### 6.1 人工标签导出的条件球域（`conditional_human_label_sphere`）

前 30 s 内可用的人工 labelme 动态矩形只有 `kf000031`（+10.0006 s）和 `kf000079`（+25.6381 s）。用更早的 `r3q0_ctl001` replay keyframe pose + `cloud_registered` 世界点 lifting，规则沿用 D5 `eval_rois`。它是**人工标签导出、经跨会话坐标核对的参考球域**：独立于 D5，但不是人物 3D 分割，也不是严格独立真值。

| 区域 | 中心 (m) | 半径 (m) | 矩形内点 / 近点 | 参考时刻 |
| --- | --- | ---: | ---: | ---: |
| `person_uid31` | `[4.538871, 0.355088, 1.941601]` | 0.9 | 62 / 38 | +10.0006 s |
| `person_uid79` | `[4.113552, 3.308774, 1.468837]` | 1.1 | 557 / 153 | +25.6381 s |

没有按 B1 ON 删点位置或删点数量选 ROI。两处只是参考时刻的人物世界位置，不是完整轨迹；计数不外推到全时段人物污染。

世界lifting 使用 `r3q0_ctl001` 的 `camera_init`。独立复核用固定 `T_cam_imu = T_lidar_camera * T_imu_lidar` 对 r3q0 与 A1 同 bag 会话做了只读核对，p50 0.068 m / p95 0.097 m / max 0.118 m（n=94），支持两会话世界位置一致；但这不是 B1 本次 OFF 会话的证明。B1-R 分析将用 B1 OFF `fastlivo_mat_out.txt` 与 r3q0 在相同 bag-relative 时间做同规则对齐检查，阈值 p95 ≤ 0.2 m；不通过则 `person_domain_usable=false`，只保留 D5 条件域，不重选 ROI。若 OFF 人物域支持为 0 或只落在明显背景，同样记“无可检验删点/空间对齐不合格”。

### 6.2 静态哨兵

`lo=[-2,-4,0]`、`hi=[1,-1,2.5]`，复用 D5 `eval_rois` 固定 back-left 盒；与两个人物中心距离 3.79 m / 5.32 m。前 30 s 输入 cloud 在该盒内有 79,474 点（1,024 个 cloud、3,146,107 点），说明该域在片段内可观测；它只作粗哨兵，不是语义静态分割。

### 6.3 D5 条件域

OFF 臂 confirmed cleanup cells 并集，固定于 OFF 后、ON 前；两臂复用。分析中单列“检测器条件区域”，不称为独立真值。该域坐标只能在 OFF 运行后生成，属于预注册规则而非当前坐标。

## 7. 定位资格

**未验证。** 已检查：

- `research/archive/legacy/review_history.md`：历史 `rosbag info` 列出 `/vrpn_client_node/UGV/pose`（52,134 条），但无源时间/外参验证。
- `docs/dataset_registry.md`：明确 VRPN 坐标变换、时间戳关联和覆盖未验证，不能用于定位评估。
- `docs/stage0/dynamic01_tf.yaml`：运行时 `/tf` 只有 `camera_init→aft_mapped`，没有 world/UGV VRPN frame。
- `docs/stage0/dynamic01_runtime_topics.json`：`/aft_mapped_to_init` 在 `camera_init`，派生发布时间不是源观测时间。

缺项：VRPN frame/坐标约定、UGV 到 LiDAR/IMU/camera 的刚体外参、前 30 s 源时间覆盖、冻结的 50 ms（或运行前收紧的 20 ms）匹配与插值策略、保持度量尺度的对齐策略。独立复核补充（`prepare/localization_metadata_review.json`）确认 VRPN 在前 30 s 有 8,566 个有限位姿、frame=`world`、与 bag 时基同源，但仍缺 UGV→IMU/LiDAR 刚体外参和 `world→camera_init` 对齐，因此仍判 **unverified**。B1-R 只报告有限/非有限轨迹行、最大平移步长、共同相对时间位置差（不是 ATE）；不把轨迹接近/终点距离/正常退出当无定位伤害。详见 `prepare/localization_qualification.json`。

## 8. 运行时间口径

- 前端：`stateEstimationAndMapping()` 每次同步包的 wall-time，按 LIO/VIO 分列，p50/p95/max + 总和；不含 `sync_packages()` 等待。
- 清理动作：`post_decision_action_ms`（兼容别名 `action_ms`），p50/p95/max；它不含 parse/decision/decode。ON 为 LIO/VIO 地图修改，OFF 为 `if (!apply_)` 分支与日志。
- census：`census_map_ms` 只包 `mapCensus()`；`census_total_ms` 包 map pass + 三个 JSONL 写出；报告“末端导出总耗时”用后者。
- 资源：runner 采样 FAST-LIVO2 与 D5 `/proc` CPU%/VmRSS，p50/p95/max；D5 summary 给 processed/errors。
- 关注线：前端 p50 相对 +5% 仅为工程提醒，同时看 p95/max 与覆盖；不作为统计非劣证明。

## 9. B1-L 只读诊断

- 缺失 35 = 33 confirmed + 1 candidate + 1 unknown stale_clear。
- 35/35 session 匹配；缺失发布相对时刻 9.343–16.825 s，最后收到回调 17.142 s；不是关闭阶段。
- 35/35 缺失之后、下一消费者回调之前仍有 status 发布；即缺失都不是该空档最后一条。回调间隔 p50 6.815 ms、p95 99.505 ms、max 124.743 ms。
- 代码允许 latest-one 覆盖：D5 `status` publisher `queue_size=1`，前端 `subscribe(..., 1, ...)`，单线程 `spinOnce`，无 AsyncSpinner。
- 不能证明 queue=1 是根因：无 transport counter/per-message trace；不能排除传输丢失/调度等。
- 无 source diff、无修复、无新回放。详见 `tm_fast_livo_cleanup_b1_missing_feedback_note.md` 与 `analysis/b1l_missing_correlation.json`。

## 10. 可跑性、阻断与缺项

**按 Coder 自检可执行；独立 Reviewer 已给出 `can_run=false`，本轮已按 B1–B5 修复并重冻结，是否放行必须由 Reviewer/Planner 复核，Coder 不自行判定。**

| 复核项 | 处理 |
| --- | --- |
| B1 OFF 失败仍继续 ON / 旧 census 复用 | runner 在 OFF `ok=false` 时写 `pair_stopped.json` 并停止；每臂启动前把旧产物移入 `attempts/previous_*`；census 必须 `census_unix >= started_unix`。 |
| B2 成功门/analyzer 假通过 | runner 增加 bag 退出、D5 errors、session、精确三区域、`cloud_publish_count`/`map_processing_count`/`totals.nodes`/`runtime`/资源样本门；analyzer 先 `validate_pair`，失败写 `valid=false` 且不生成结论表；缺失字段不再默认 0。 |
| B3 源水位配对 | runner 等待 bag 自然退出并检查 `bag_exit_code=0`；两臂 `started_lidar_stamp`/`last_source_stamp` 差 ≤0.1 s；`cloud_publish_count`/`map_processing_count` 均 >0 且比值在 `[0.5,2.0]`，否则 pair invalid。 |
| B4 冻结不一致 | 重新构建/测试当前 C++，重写 `code_hashes`、两个 task patch、`diff_stat`、README、本报告；重跑 reverse apply 与 dry-run。 |
| B5 人物域表述 | 降级为 `conditional_human_label_sphere`；addendum 冻结；B1 OFF 做 r3q0 对齐检查（p95 ≤0.2 m），不通过则只用 D5 条件域。 |

缺项/风险（不阻断第 1、3 项，但不允许最终宣称三项全验收）：

1. **定位 ATE/漂移未验证**；B1-R 只能给工程轨迹差异和“未验证”。
2. **人物条件球域只有两个时刻**（uid31/uid79），不是完整人物轨迹，也不是真实 3D 人物真值。
3. **D5 条件域**需在 OFF 结束后生成，当前只有规则与路径；它是条件域，不是独立真值。
4. **runner 真实执行路径未在 B1-P 实跑**（按用户要求未运行 ROS/rosbag）；首臂若失败，按冻结规则停止，不自动重试。
5. 全树 `git diff --check` 的 7 处 `LIVMapper.cpp` 行尾空白为既有 dirty；任务增量检查无空白错误。

## 11. 产物路径

- 预注册：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_prereg.md`
- 预注册 addendum（B1–B5 收口）：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_prereg_addendum.md`
- 准备报告：本文件
- B1-L note：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_missing_feedback_note.md`
- 准备资产：`output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/`（含 `readiness.json`、`measurement_contract.json`）
- 任务 diff：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/`（`README.md`、`task_2dgs.patch`、`task_fastlivo.patch`）
- B1-R 输出（待执行）：`output/s6/tmr_preflight/fast_livo_cleanup_b1/{off,on,analysis,diffs}/`

## 12. 边界

未修改 `plan.md`、`review.md`、旧报告/旧实验；未 commit/push；未运行 ROS/rosbag/新回放；未调用其它模型或派子代理。B1-R 需 Planner 核对本报告与预注册后放行。
