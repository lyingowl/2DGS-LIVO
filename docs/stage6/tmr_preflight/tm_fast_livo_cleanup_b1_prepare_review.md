# SVC-B1-P 独立复核：是否可按 §12.8.30 启动 OFF→ON

**审查日期：2026-10-26。角色：独立 Reviewer（与 Coder 分离）。**
**快照：2026-10-26 02:30 PDT。只读审查；未启动 ROS/rosbag/回放，未修改生产源码、`plan.md`、原报告或旧实验，未调用其它模型/子代理。**
**审查对象：`tm_fast_livo_cleanup_b1_prereg.md`、`tm_fast_livo_cleanup_b1_prepare_report.md`、`prepare/` 合同与检查、两棵工作树任务增量、`analysis/` 与 B1-L 只读诊断。A1 已通过结论未重审；仅把 A1 `final_run` 的同一 bag 启动水位和当前 `Log/mat_out.txt` 用作 ROI 跨会话坐标核对的参照。**

## 结论

**当前仍不能按 §12.8.30 启动 B1-R 的 OFF→ON；`can_run = false`。**

最新 02:23–02:29 的编辑已经关闭了此前最关键的三个逻辑问题：

- runner 的 `main()` 在 `--arm both` 下先跑 OFF，OFF 失败时写 `pair_stopped.json` 并**不启动 ON**；`archive_old_products()` 会把旧产物移到 `attempts/previous_*`。
- runner 已检查 bag 正常退出、D5/fastlivo SIGKILL、`census_unix` 新鲜度、精确三个区域名、`cloud_publish_count`/`map_processing_count`、`started_lidar_stamp`/`last_source_stamp`、`census_total_ms`、D5 `core_errors/publish_errors`、`runtime.jsonl` 及两进程资源样本。
- analyzer 的 `validate_pair()` 已在 `main()` 中调用（`:503`）；`valid=false` 时只写“不可分析”并退出，不再生成三项结论表；`map_delta()` 的缺失字段在 valid 路径下由配对门保证存在。
- analyzer 已输出 `person_domain_kind = conditional_human_label_sphere`、`roi_alignment`（B1 OFF 与 r3q0 同 `T_cam_imu` 的 p95 ≤ 0.2 m 检查）；`census_total_ms`/`post_decision_action_ms` 也已加入 C++。

**剩余阻断不是清理/地图逻辑，而是“可执行冻结包”还没有再次形成：**

1. `code_hashes.json` 仍是 02:17；当前 runner（02:23）、analyzer（02:28）、C++（02:22–02:24）又改动，17 个 hash 只有 13 个匹配；两个 task patch 仍是 02:19，`diff_stat`/README、prepare report/readiness 也没有覆盖最新编辑。当前 C++ 也没有在 02:22 之后重新构建/测试（build/test 日志是 02:16）。
2. 预注册/`measurement_contract.json` 仍把人物域写成“independent human label + r3q0 world lifting; sphere”，没有落实条件域降级；analyzer 虽然已按 `conditional_human_label_sphere` 输出，但准备合同和报告与代码不一致。B1-R 若按合同文字写“独立人物 3D”，仍属过度声明。

修好这两类即可运行；不需要新回放、新标注工程或改清理策略。

## 1. OFF/ON 合同：通过

### 1.1 OFF 保留 D5/解析/时效，且不修改 LIO/VIO

- `src/LIVMapper.cpp:586-614`：`spinOnce()` → `maybePublishSession()` → `consume()` → `sync_packages()` → `stateEstimationAndMapping()`；两臂共用。
- `src/dyn_cleanup.cpp:669-677`：先 `decideCleanup`、session/frame/cell-size/confirmed/empty/时效判断，再 `decodeCells`；`if (!apply_)` 在 `filterVoxelMap` 之前 `logOffSkipped()` 并返回。
- `src/dyn_cleanup.cpp:681-688`：只有 `apply_==true` 才调用 `filterVoxelMap` / `pruneVisualMap`。
- OFF 日志只写 JSONL，不写 `voxel_map_` 或 VIO `feat_map`；D5 命令与 ON 相同，仅 `--run-id`/输出路径不同。

**判定：通过（源码级）。** 仍没有专门的 `apply=false` 单元测试；现有 70 项 `test_dyn_cleanup` 能覆盖清理/census 语义，但不能动态证明 OFF 路径完全不触碰地图。可加一个最小 sentinel 不变测试，但不是当前运行阻断。

### 1.2 ON 未改成熟节点支持策略

`task_fastlivo.patch` 对 `src/dyn_cleanup_core.cpp` 是只增 `mapCensus`；`filterVoxelMap` 的 `supports_complete_`/祖先/终端跳过逻辑未改；`include/voxel_map.h` 的 `supports_complete_` 语义未改。`test_dyn_cleanup` 的 mature/incomplete/ancestor 用例通过。

**判定：通过。** ON 仍走 A1 既有保守路径。

### 1.3 两臂命令

`commands_off.json` / `commands_on.json` 仅在 `apply`、master 端口、`run-id` 和输出路径不同；bag 数组、30 s、1×、D5 数组、`m3dgr_mid360.yaml`、core hash 相同；无 RViz、无 2DGS。OFF `apply=false`，ON `apply=true`，D5 均 `enabled=true`。

**判定：方向正确。**

## 2. 终点 census：对象与分类可信，语义需收窄

### 2.1 实际地图元素

`mapCensus()` 遍历 `voxel_map` 的根和 `leaves_`，计数 `VoxelOctoTree::temp_points_`；`writeMapCells()` 同样遍历实际地图；不是本轮输入 cloud。`roi_qualification.json` 的 `input_cloud_check` 明确只作输入覆盖。

**判定：通过。**

### 2.2 祖先/不完整/成熟无支持不冒充 0

`support_entries` 是区域内所有存活 `temp_points_`；`main_support_entries`（无子节点且 `supports_complete_`）、`ancestor_copy_entries`（有子节点且 complete）、`incomplete_support_entries`（`supports_complete_=false`）分列；`unavailable_terminal_nodes` 对终端 cube 与区域相交但没有可证区域内支持的情况单独计数，不输出为 0；同时给 `planes_on_unavailable_terminal_nodes` 和 `plane_centers_in_region`。

**必须收窄的语义：**

1. `unavailable_terminal_nodes` 是**保守并集**，不只包含“成熟节点”：`src/dyn_cleanup_core.cpp:341-347` 也会把 `supports_complete_=true` 但 `temp_points_` 为空的终端计入；`testEndpointCensus` 明确期望 `unavailable_terminal_nodes == 2`，其中包含空终端。报告不能把它写成“成熟节点数”，只能写“不可证支持的终端节点（保守上限）”。
2. `plane_centers_in_region` 是**节点平面中心落入区域的计数**，不是唯一平面对应的人物点数；`plane_nodes_intersecting` 是 AABB 敏感性。两者都不能当作人物精确点数。
3. `support_entries` 包含祖先副本和不完整支持；主指标应使用 `main_support_entries`，报告不得把 `support_entries` 当作主支持删除量。

**判定：对象可信；报告语义需按上述收窄。** 这不是运行阻断，但 B1-R 报告若把 `unavailable_terminal_nodes` 当成熟节点或把 `plane_centers` 当人物点数，就是错误结论。

### 2.3 终点时序、source 水位与导出耗时

`src/LIVMapper.cpp:616-618` 在 `while (ros::ok())` 退出后先 `exportCensus()`，再 `shutdown()`，再 `savePCD()`；满足“最后输入后、`savePCD()` 前冻结”的代码位置。

- census 记录 `cloud_publish_count`、`cloud_seq_last`、`cloud_stamp_last`、`started_lidar_stamp`、`last_source_stamp`、`census_unix`、`map_processing_count`；`LIVMapper.cpp:613` 在每次地图处理后记录 `last_lio_update_time` 作为 source stamp。
- `cloud_stamp_last` 仍是 `publish_frame_world()` 的 `ros::Time::now()` 发布时间，不是 source 时间；配对必须用 `last_source_stamp`，不能用 `cloud_stamp_last`。
- `census_ms` 只测 `mapCensus()`；当前已增加 `census_total_ms` 包住 `.cells/.planes/.vio` 写出（`src/dyn_cleanup.cpp:376-378`）。
- `exportCensus` 在 SIGINT 退出循环后执行；runner 已等待 bag 正常退出/超时；source 水位和 map processing 计数已进入配对门。

**判定：地图 census 主对象可信；source 水位和总导出耗时已有字段并已接线。**

## 3. 运行门与成对比较：runner/analyzer 已补齐

### 3.1 已具备

- 同一原始 bag、同一 sha256 `a32001be…`、同一 `--duration=30`、1×、同一 D5/core/calib。
- OFF/ON 各自新 ROS master（11351/11352）、新 session、空地图；顺序 OFF→ON。
- 两臂都不启动 RViz/2DGS；D5 均在线运行；OFF 只把 `apply=false`。
- runner 的 `main()` 在 `--arm both` 下先执行 OFF；`if not off.ok` 写 `pair_stopped.json` 并退出，**不启动 ON**。
- `archive_old_products()` 把旧 `census.json`、`dyn_cleanup.jsonl`、`runtime` 等移到 `attempts/previous_*`，降低旧产物假通过。
- runner 已检查 `bag_rc`、D5/fastlivo SIGKILL、`census_unix` 新鲜度、精确三个区域名、`cloud_publish_count`/`map_processing_count`、`started_lidar_stamp`/`last_source_stamp`、`census_total_ms`、D5 `core_errors/publish_errors`、`runtime.jsonl` 和 D5/FAST-LIVO2 资源样本。

### 3.2 analyzer 的配对门已接线

`scripts/tm_fast_livo_cleanup_b1_analyze.py:503` 在 `main()` 中调用 `validate_pair()`；`:506-517` 在 `valid=false` 时只写“不可分析”并 `SystemExit(1)`，不再生成三项结论表。`validate_pair()` 检查：

- 两臂必需文件、`exit.json.ok`、`census_rois_ok`、apply 匹配、精确区域名和所有 census 字段；
- `census_unix` 不早于本次 attempt；
- `cloud_publish_count`/`map_processing_count` 非零；
- `started_lidar_stamp`/`last_source_stamp` 存在且两臂差 ≤0.1 s；
- 两臂 `cloud_publish_count`/`map_processing_count` ratio 在 [0.5, 2.0]；
- D5 `cloud_messages`/`processed` 非零、`core_errors`/`publish_errors` 为 0；
- `runtime.jsonl` 非空、两进程资源样本存在。

**判定：通过。** 此前“缺失字段默认 0、无条件写结论”的假通过路径已关闭。仍需注意：`map_delta()` 本身仍使用 `int(a.get(field, 0))`；因为 `validate_pair()` 已要求两臂字段存在，valid 路径下不会触发；若未来绕过 `validate_pair()` 直接调用 `map_delta()`，仍需改为 null/unavailable。这是维护性问题，不是当前运行阻断。

## 4. 人物 ROI：代码已降级为条件域，合同/报告文字尚未降级

### 4.1 已有资产

- `kf000031`（+10.0006 s）与 `kf000079`（+25.6381 s）的人工 labelme 动态矩形是独立于 D5 的人工标签，来源可追踪。
- 世界 lifting 使用更早的 `r3q0_ctl001` replay keyframe pose + `cloud_registered` 世界点，沿用 D5 `eval_rois` 的 `depth<=p10+0.7 m`、median、`radius=min(1.1,max(0.9,p95+0.2))` 规则；没有按 B1 ON 删点或删点数量选 ROI。
- 两处中心分别是 `[4.538871, 0.355088, 1.941601]`（r=0.9）和 `[4.113552, 3.308774, 1.468837]`（r=1.1）。

### 4.2 世界系对应：不能只凭同名 `camera_init`/hash

准备报告自己承认“B1-P 未实跑验证该对齐”。我补做了一次**只读、无回放**的跨会话核对：

- 取 r3q0 replay 前 30 s 的 94 个 keyframe；
- 用固定 `T_cam_imu = T_lidar_camera * T_imu_lidar`（取自 `output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json` 的校准）把 keyframe 的 camera pose 转成 IMU 世界位置；
- 与 A1 同 bag 的当前 `Log/mat_out.txt`（A1 00:36 运行）在同一 bag-relative 时间插值比较。

结果：**p50 0.068 m、p95 0.097 m、max 0.118 m（n=94）**。这比“同名 camera_init”强：它支持 r3q0 录制/回放的世界位姿与 A1（同一原始 bag 的另一次 FAST-LIVO2 运行）在相机-IMU 固定外参下一致。但它仍不是 B1 本次 OFF 会话的验证；B1 尚未运行。

### 4.3 analyzer 已输出条件域和对齐检查

`scripts/tm_fast_livo_cleanup_b1_analyze.py:544-550` 已输出：

- `person_domain_kind = conditional_human_label_sphere`
- `person_domain_usable = alignment.available and alignment.pass`
- `roi_alignment`：B1 OFF 与 r3q0 同 `T_cam_imu` 的 p95 ≤ 0.2 m 检查

**这是正确的方向。** 但 `tm_fast_livo_cleanup_b1_prereg.md`、`measurement_contract.json` 仍写“independent human label + r3q0 world lifting; sphere”，没有明确降级；准备报告仍把人物域作为“独立人工参考”。B1-R 若按合同文字写“独立人物 3D”，仍属过度声明。

### 4.4 旧 2D 矩形 + 自动球域不是“真实人物 3D 域”

即使坐标一致，当前域仍是一个以 2D 矩形内点中位数为中心、半径 0.9/1.1 m 的球：

- 不是人物三维分割，可能包含背景/地面，也可能漏掉肢体；
- 只覆盖两个参考时刻的位置，不是完整人物轨迹；
- 只能支持“人工标签导出的参考球域内实际地图支持变化”，不能支持“独立真实人物 3D 精度/完整性”。

**判定：可作为条件参考球域，不能作为严格独立真值。** 最小修法：在 prepare report/measurement contract 加 addendum，明确 `conditional_human_label_sphere`；保留 analyzer 的 `roi_alignment` 检查；若 p95 >0.2 m 或 OFF 支持为 0，只保留 D5 条件域。不新增标注/回放。

## 5. 定位：未验证口径正确

`localization_qualification.json`、预注册 §6.2 和 analyzer 都明确：

- VRPN `/vrpn_client_node/UGV/pose` 的 frame/坐标、刚体外参、源时间覆盖未验证；`/tf` 只有 `camera_init→aft_mapped`；派生发布时间不能替代源观测时间。
- 不计算 ATE、不伪造漂移；只报告有限/非有限轨迹行、最大平移步长、共同相对时间上的位置差（不是 ATE）。
- 不把轨迹接近、终点距离或正常退出当作无定位伤害。

**判定：通过。** 最终只能声称第 1、3 项有数据、第 2 项未验证，不能声称三项均验收。

## 6. 计时/资源：在线部分可用，报告语义需同步

- `noteMapProcessing()` 记录 `stateEstimationAndMapping()` 的 wall-time、LIO/VIO flag；analyzer 按 flag 分列 p50/p95/max 和总和；这条链可用。
- 当前 C++ 已增加 `post_decision_action_ms` 和 `census_total_ms`；`action_ms` 仍保留。OFF 的 `action_ms` 只包含 `if (!apply_)` 分支+日志，**不包含**预注册/旧报告所说的“解析/决策”；ON 的 `action_ms` 也只含 post-decision 的 LIO/VIO 地图修改。报告必须使用 `post_decision_action_ms` 并另报 `snapshot_age_ms`/`decision_age_ms`；不能再用“OFF 动作只含解析/决策”的旧表述。
- `census_total_ms` 现在覆盖 `.cells/.planes/.vio` 写出；报告应使用它作为终点导出耗时，`census_ms` 只作 map pass。
- CPU/RSS 采样 0.5 s，p95/max 只能作指示；runner 现在要求 FAST-LIVO2 和 D5 资源样本都存在。analyzer 应输出两臂 `cloud_publish_count`/`map_processing_count`/D5 processed 的输入覆盖表，并注明 p95 的样本数。
- `unavailable_terminal_nodes` 的保守并集语义见 §2.2；报告必须随之解释，不能把它当成熟节点或 0 点。

**判定：在线计时可用；报告措辞和输入覆盖表需同步。非运行阻断。**

## 7. 冻结与交付一致性：当前再次不一致

`code_hashes.json` 是 02:17 生成；runner 02:23、analyzer 02:29、C++ 02:22–02:24 又改动。当前 17 个 hash 中只有 13 个匹配：

| 文件 | code_hashes | 当前 |
| --- | --- | --- |
| `scripts/tm_fast_livo_cleanup_b1_run.py` | `0922b9ce…` | `26cf329c…` |
| `scripts/tm_fast_livo_cleanup_b1_analyze.py` | `86ee0b86…` | `c38dbdbf…` |
| `include/dyn_cleanup.h` | `03a663dd…` | `a8e453f2…` |
| `src/dyn_cleanup.cpp` | `2887adb6…` | `c612c16f…` |

`task_fastlivo.patch`/`task_2dgs.patch` 仍是 02:19；`diff_stat`/README、prepare report/readiness 也没有覆盖 02:23–02:28 的 runner/analyzer 编辑。`readiness.json` 02:20 仍写 `blockers: []`、`ready_for_b1_r: true`，与当前代码不符。`checks_build.log`/`checks_test_dyn_cleanup.txt` 是 02:16，早于 02:22–02:24 的 C++ 编辑；当前 C++ 没有对应构建/测试。

**判定：当前没有与运行代码逐文件一致的冻结清单，也没有对最新 C++ 的构建/测试。** 必须重新生成 `code_hashes`、两个 task patch、`diff_stat`、README、prepare report/readiness，重建并重跑 70 项检查，重跑反向检查和 dry-run。

## 8. 必须修复的阻断（最小集）

| ID | 级别 | 阻断 | 最小修复 |
| --- | --- | --- | --- |
| B1 | critical | `code_hashes`（02:17）与 runner/analyzer/C++（02:22–02:28）、task patch（02:19）不一致；最新 C++ 未构建/测试 | 停止编辑，重建/测试当前代码，重生成 code_hashes、task patch、diff_stat、README、prepare report/readiness；重跑 reverse apply/dry-run |
| B2 | blocking_for_interpretation | 预注册/`measurement_contract.json` 仍写“independent human label ... sphere”，与 analyzer 的 `conditional_human_label_sphere` 不一致 | 在 prepare report/measurement contract 加 addendum 明确条件域；保留 analyzer 的 `roi_alignment`（p95 ≤0.2 m）；不新增标注 |

**B1 是实际运行阻断；B2 是结论表述阻断。** analyzer 的 `validate_pair()`/`valid=false` 已接线，runner 的 OFF 失败停止、旧产物归档、bag/D5/source 水位/资源门已补齐；这些不再是阻断。

## 9. 可接受的限制（不升级成大工程）

- 定位未验证，只报相对轨迹；不能宣称 ATE 或“无定位伤害”。
- 人物域只有两个参考时刻，球域粗；不能外推到全时段或严格人物 3D。
- 静态哨兵来自早前 D5 `eval_rois` 的固定盒/派生 bag 窗口，只是粗哨兵；不是语义静态分割。
- D5 条件域是检测器条件区域，不是独立真值；OFF confirmed 的并集不等于实际执行集合。
- `unavailable_terminal_nodes` 是保守并集；`plane_centers_in_region` 是节点平面计数；`support_entries` 含祖先/不完整；报告需按此解释。
- `census_ms` 只是 map pass；`census_total_ms` 才是导出总耗时；`action_ms` 的 post-decision 语义需在报告中改名/另报；CPU/RSS 0.5 s 采样的 p95 仅指示。
- 一次 30 s OFF→ON 只能作描述性工程证据；无统计功效、无长期/暂静复动结论。
- B1-L 的 35 条缺失诊断仍为“代码允许 + 时间位置一致，根因未证实”；不插在 OFF/ON 之间，不作运行前置。
- 没有专门的 `apply=false` 单元测试；源码检查足以证明当前分支位置，但若要更强证据可加一个最小 sentinel 不变测试（不阻断）。
- `map_delta()` 内部仍用 `int(..., 0)`；当前由 `validate_pair()` 保护，后续不要绕过该门。

## 10. 复核判定

- **can_run = false。** 逻辑路径已基本就绪；剩余是“冻结/构建/测试”和“ROI 合同文字降级”。
- **修复 B1–B2 后**，B1-R 可以按原命令启动一对 OFF→ON；不需要新回放或新标注工程。
- 不重审 A1 已通过项；不因本复核改判 H6/阶段状态；不启动新回放、不改清理策略、不扩成熟节点支持。
