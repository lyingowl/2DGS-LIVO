# SVC-A1：动态体素反馈 FAST-LIVO2 保守精确清理（最终修正版）

## 结论

已完成首轮复核后的同任务修正 R1–R6，并用最终代码完成一次新的 30 s 原始 bag 验证。此前三次尝试全部保留，最终结果独立放在 `final_run/`，未覆盖旧 `run/`。

三项验收的最终结果：

1. **帧坐标与实际执行范围对应：行为通过，证据仍为集合级。** 821 条收到 status 全部 session 匹配、frame 为 `camera_init`；D5 会话 `cloud_publish_count=1185` 与实收 cloud 1185 一致。VIO 已改为只使用 LIO **主支持节点实际删除的 cell + 节点空间范围**，祖先副本不扩大执行范围。最终 449 次执行中 259 次有 LIO 删除、190 次零 LIO 删除，**VIO-only 删除 0 次**（旧版 19 次）。同一 0.1 m cell 跨完整/丢失支持节点的边界由生产 helper 定点测试覆盖。仍缺逐 cell 删除 key，故负坐标只能给请求集合级证据：2352 个唯一请求 cell（来自收到 status 的精确 cleanup cell 集合，其中 1053 个含负坐标），367 次执行含负坐标请求格，其中 232 次同时发生实际 LIO 删点，不能给出每个负坐标格各自删除数。
2. **发布→消费完成延迟：执行子集通过，总体按生产 confirmed 分母未达 100%。** 483 条生产 confirmed 中 449 条执行（92.96%），1 条在消费前已过 100 ms 被跳过（0.21%），33 条未在消费端出现（6.83%）。449/449 执行总年龄 ≤100 ms：原 cloud recv→动作完成 p50 55.32 ms、p95 89.06 ms、max 97.56 ms。消费点前移后无 consumer replacement；status 发布→消费接收 p50 0.80 ms、p95 16.86 ms；发布→动作完成 p50 1.50 ms、p95 7.49 ms。33 条 confirmed 未接收的具体原因**未证实**，只记录“无回调/无传输计数”；不把 queue=1 推断写成事实。
3. **空/candidate/unknown/过龄：通过。** candidate 69、unknown 302 全部跳过；1 条 confirmed 在接收时年龄 100.26 ms，按第 8 项过龄跳过；没有清图。821/821 session 匹配、frame 匹配，单会话；旧会话/帧不匹配由测试覆盖。

首次候选→首次确认的观测间隔已按最终 frame 日志单独给出：2581 个 confirmed cell（由 confirmed_points 四位小数日志重建的估计，取整可使边界 cell 迁移，不是原始精确 cell 追踪），2577 个有前置 candidate、4 个不可得；p50 0.293 s、p95 0.495 s、max 2.207 s。该值只作 cell 观测估计，cell 复用会形成长尾，不是物体真实运动起点；与发布→消费延迟分开。483 帧级确认分母与 92.96% 不受该重建影响。

## 本轮修正

- **R1 最小主循环接点**：`consume()` 从 `processImu()` 之后移到 `spinOnce()` 之后、`sync_packages()` 等待之前；仍单线程串行、地图初始化后才执行，latest-one，不累计历史动态 cells、不扩队列、不新增调度参数。最终运行 consumer replacement=0，等包等待显著缩短。
- **R2 VIO 执行范围**：`filterVoxelMap` 仅对**无子节点的主支持节点**生成 `LioPruneRegion{cell,node center,half}`；`pruneVisualMap` 要求 `VisualPoint::pos_` 同时命中该 cell 和该节点空间范围。祖先副本删除不生成 region；同一 cell 跨完整/跳过节点只处理完整侧。新增生产 helper 定点 case：请求 cell 无 LIO 删除时 VIO 不删；同 cell 一侧完整一侧丢失支持时只删完整侧。
- **R3 第四处丢弃路径**：`cut_octo_tree()` 中 `leaves_[i]->temp_points_` 的 swap 也置 `supports_complete_=false`；新增实际走该路径的测试（>max_points 的 leaf plane），验证标志清除。
- **R4 首次确认估计**：从 `node_frames.jsonl` 的 `candidate_points/confirmed_points` 按同 cell、严格前置 candidate、0.5 s 连续 streak 计算；结果写入 `analysis/first_confirmation_wait.json`，与传递延迟分开。
- **R5 覆盖定义**：记录 449 次执行中 LIO 删除/零删除/VIO-only/no-op 分类；给出请求 cell 实例/唯一格、删除 cell 实例上限、发布/收到/缺失 confirmed 唯一 cell 的各自口径。`skipped` 改为“请求 cell 与不可重建终端节点空间范围相交的节点访问数”，并明确是重复访问、非唯一节点、非物理点。
- **R6 缺失原因**：`analysis/final_missing_statuses.jsonl` 只写“无回调记录、原因未证实”，保留 33 条 confirmed 缺失账本，不推断 queue drop。
- **R7 运行代码一致性**：最终运行前所有代码修改完成，`final_run/code_hashes.json` 记录 14 个实际运行文件 hash；运行后复核全部 hash 与当前源码一致，之后只做分析/报告/diff。

## 定点检查

- C++ `test_dyn_cleanup`：负坐标/边界 cell、祖先副本、plane 重建、空节点、成熟/不完整/终端空间相交 skip、VIO 无 LIO 不删、同 cell 完整/跳过分侧、`cut_octo_tree` 第四处丢弃、状态路径，全部通过。
- Python `test_online_source.py`：无 session、合法 session、重复/回退 seq、frame 不匹配、旧 session 迟到 cloud、心跳过期、sidecar 绕过，全部通过；原 `test_schema.py`、`test_freshness.py` 仍通过。
- 构建：`catkin_make --pkg fast_livo -j4` 成功；最终运行前测试通过。

## 最终 30 s 运行

- 独立 ROS master `127.0.0.1:11347`；原始 `Dynamic01.bag` 前 30 s、1×；无 RViz、无 2DGS 训练、无模拟下游。FAST-LIVO2 正常 `done`，D5 正常 summary，无 segfault/terminate。
- 目录：`final_run/`；命令、输入 hash、实际运行代码 hash 均在 `final_run/commands.json`、`final_run/code_hashes.json`。

### D5

| 项 | 值 |
| --- | --- |
| cloud / LIO accepted / VIO rejected | 1185 / 593 / 592 |
| processed / core errors | 588 / 0 |
| confirmed nonempty / timely | 483 / 483 |
| source_unknown / duplicate | 0 / 0 |
| session messages / switches | 34 / 1 |
| stale clears / stale drops / late | 268 / 5 / 5 |
| 发布 status 总数 | 856 = 588 processed + 268 stale_clear |
| core p50/p95/max | 33.52 / 70.46 / 112.71 ms |
| recv→D5 publish total p50/p95/max | 56.35 / 80.98 / 122.53 ms |

### 账本（生产分母）

| 项 | 值 |
| --- | --- |
| 发布 confirmed | 483 |
| 收到 confirmed | 450 |
| 执行 confirmed | 449（92.96% of 483） |
| 过龄跳过 confirmed | 1（0.21%） |
| 未接收 confirmed | 33（6.83%） |
| 收到 status | 821 = 449 executed + 372 skipped |
| skipped 决策 | 371 not_confirmed + 1 stale |
| consumer replaced / unconsumed | 0 / 0 |
| 发布 status 856 / 收到 821 / 缺失 35 | 35 = 33 confirmed + 1 candidate + 1 unknown stale_clear |

账本闭合：`483 = 449 + 1 + 33`；`821 = 449 + 371 + 1`。35 条缺失均无回调记录，原因未证实。

### 清理覆盖

| 项 | 值 |
| --- | --- |
| 执行版本 | 449 |
| 有 LIO 删除 / 零 LIO / VIO-only / no-op | 259 / 190 / 0 / 190 |
| eligible LIO 节点访问 | 843 |
| skipped 不可重建终端节点访问 | 5129（空间相交；重复访问，不是唯一节点） |
| skipped 不完整且有目标点 | 0 |
| LIO 支持条目删除 | 3554（祖先副本 363，主支持 3191） |
| VIO `VisualPoint` 删除 | 110 |
| VIO prune region | 3191（主支持条目，允许重复 cell/range） |
| plane 重建 / 清空 | 593 / 2 |
| 请求 cell 实例 / 唯一请求 cell | 4804 / 2352（收到 status 的精确 cleanup cell 集合） |
| 唯一含负坐标请求 cell / 含负坐标执行版本 | 1053 / 367 |
| 负坐标且实际删点的执行版本 | 232 |
| 删除 cell 实例求和 / 全局唯一实际删格 | 803（主支持 cell 实例）/ ≤803 |
| 803/4804 请求实例；803/2352 已知收到分母上界 | 16.7% / 约 34.1% |
| 803/2581 重建估计分母条件比值 | 约 31.1%，不是原始全量 published cell 精确覆盖上界 |
| 发布 confirmed 唯一 cell | 2581（confirmed_points 四位小数重建估计） |
| 收到 confirmed 唯一 cell | 2352（status 精确 cleanup cell 集合） |
| 缺失 confirmed 唯一 cell | 320（缺失消息点日志重建并集估计） |

LIO 的 3554 是 `temp_points_` 支持条目，不是去重物理点；祖先副本 363 单独列出，主支持条目 3191。VIO 的 110 是独立 `VisualPoint` 对象。skipped 5129 是每次执行的终端节点访问数，包含空终端/无完整原始支持节点；不能当作唯一 map 节点或“已证明丢弃支持”的数量。另有 13 个退化 plane 按合法非平面空状态重置，未对空 vector 调用 `init_plane`。

2581 来自 `confirmed_points` 四位小数日志重建，取整可能使边界 cell 迁移，因此只能称重建估计；803/2581≈31.1% 仅是在该估计分母上的条件比值，不能称为原始全量 published cell 的精确覆盖上界。320 同样是缺失消息点日志重建的 cell 并集估计，不能把 `2581-2352` 当作精确集合差。803/2352≈34.1% 才是基于“收到 status 的精确 cleanup cell 集合”这一已知分母得到的上界。

### 延迟

| 口径 | n | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| status 发送 call→return | 821 | 0.099 ms | 0.169 ms | 0.584 ms |
| status 发布→消费接收（全部收到） | 821 | 0.804 ms | 16.860 ms | 30.027 ms |
| status 发布→消费接收（confirmed） | 450 | 1.084 ms | 6.873 ms | 23.465 ms |
| status 发布→动作完成（执行） | 449 | 1.499 ms | 7.485 ms | 23.824 ms |
| 原 cloud recv→动作完成（执行） | 449 | 55.324 ms | 89.060 ms | 97.559 ms |
| 清理动作本身 | 449 | 0.196 ms | 0.416 ms | 0.695 ms |

- 449/449 执行总年龄 ≤100 ms；总体 confirmed 仍有 1 条过龄跳过、33 条未接收，因此按生产分母不是 100% 通过。
- 消费接收后到动作完成的等待约 p50 0.38 ms（逐条差值中位）；与 D5 自身 recv→发布、cloud 处理耗时分开报告。
- 旧第三次运行的 848/473/251 仅作为历史证据保留，不用于本次总体分母。

## 首次确认等待（与传递延迟分开）

- 2581 个 confirmed 唯一 cell；2577 个可匹配前置 candidate，4 个不可得。该 2581/2577/4 来自四位小数点日志重建的 cell 观测估计，不是原始精确 cell 追踪。
- 观测间隔 p50 0.293 s、p95 0.495 s、max 2.207 s。
- 定义：每个 confirmed cell 的首次 confirmed；只取严格早于它的 candidate，连续 candidate gap ≤0.5 s，最后一个 candidate 距首次 confirmed ≤0.5 s；从 streak 起点计。
- 仅作 cell 复用/重入下的观测估计，不是物体真实运动起点；不用于发布→消费验收。

## 前三次尝试（保留）

1. attempt1 `run_attempt1_core_error/`：在线 source 缺 `bag_record_index`，591 次 core error、0 status。
2. attempt2 `run_attempt2_nested_cells/`：消费端误把嵌套 `cleanup_cells` 当扁平数组，732 次解析失败、0 执行。
3. attempt3 `run/`：修复后 30 s 成功，但 VIO 使用全请求集合；483 confirmed 中 251 执行、222 替换、10 未接收，仅作历史证据。

最终验收只使用 `final_run/`，未追加相同配置样本。

## 证据

- 最终运行：`final_run/commands.json`、`code_hashes.json`、`node_ready.json`、`node_summary.json`、`node_frames.jsonl`、`dyn_cleanup.jsonl`、`fastlivo.log`、`d5.log`、`repo_state.json`
- 分析：`analysis/final_summary.json`、`final_status_dispositions.jsonl`、`final_missing_statuses.jsonl`、`first_confirmation_wait.json`
- 检查：`checks/final_build.log`、`final_test_dyn_cleanup.txt`、`final_test_online_source.json`、`final_test_schema.json`、`final_test_freshness.json`、`final_self_check.json`
- 历史：`run_attempt1_core_error/`、`run_attempt2_nested_cells/`、`run/`

## Diff 与源码

- 原开工到最终完整任务 diff：`diffs/task_total_2dgs.patch`、`diffs/task_total_fastlivo.patch`
- 本轮返工 diff：`diffs/revision1_2dgs.patch`、`diffs/revision1_fastlivo.patch`
- 旧第三次 diff 保留：`diffs/attempt3_repo_diff_2dgs.patch`、`diffs/attempt3_repo_diff_fastlivo.patch`
- 逐文件 baseline/pre-rework/current hash：`diffs/diff_stat.json`；开工 baseline 索引：`baseline/INDEX.json`
- HEAD：2dgs `630f0f9ca334084647d4ec5207d41896f2e9f18a`；FAST-LIVO2 `b145cbdd5816176f2962036ce081d6c6cf2fcf9a`。开工 dirty 见 `start_2dgs_status.txt`、`start_fastlivo_status.txt` 及两份 `*_tracked_start.patch`。
- `plan.md` 未由本任务修改；未 commit/reset。
