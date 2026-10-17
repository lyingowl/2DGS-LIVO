# SVC-B1-L：33 条 confirmed 未收到反馈的独立只读诊断（无新回放）

独立 Reviewer 只读诊断。未启动 ROS/bag/训练，未新增回放，未修改生产源码、`plan.md`、`review.md`/旧 review 或旧报告，未追加队列容量、线程、延迟优化，未调用其它模型或子代理。B1-P 正在另一会话施工，本诊断不接触其代码，也未把当前工作树当作 A1 运行代码。

产物：

- 本说明。
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/missing_feedback_review/` 下：
  - `missing_feedback_correlation.jsonl`（35 条缺失逐条关联表）
  - `missing_feedback_windows.jsonl`（36 个"一次消费间隔内多条发布"窗口）
  - `missing_feedback_machine_summary.json`（机器摘要）

**无 source diff。** 下方"修法"仅为建议，未执行。

## 1. 输入与代码基线

只读输入（A1 最终运行）：

| 用途 | 文件 |
| --- | --- |
| 发布侧权威日志（588 frame + 268 stale_clear = 856 条 status） | `fast_livo_cleanup_a1/final_run/node_frames.jsonl` |
| 消费侧回调日志（821 条 `status_recv`） | `fast_livo_cleanup_a1/final_run/dyn_cleanup.jsonl` |
| 消费决策账本 | `fast_livo_cleanup_a1/analysis/final_status_dispositions.jsonl` |
| 35 条缺失账本 | `fast_livo_cleanup_a1/analysis/final_missing_statuses.jsonl` |
| D5 计数/时延 | `final_run/node_summary.json`、`d5.log` |
| 会话/时基 | `final_run/node_ready.json`、`run_window.json`、`rosout.log`、`fastlivo.log` |

代码基线：A1 运行代码 14 个文件 hash 见 `final_run/code_hashes.json`。**当前工作树已被 B1-P 改动**（`src/dyn_cleanup.cpp`、`src/LIVMapper.cpp`、`include/dyn_cleanup.h` 的 sha256 与 A1 运行值不同，mtime 01:46–01:48），因此本诊断用 `diffs/task_total_fastlivo.patch` 在 `/tmp` 重建 A1 运行快照（`src/dyn_cleanup.cpp`=16077b7…、`src/LIVMapper.cpp`=5e11d19…、`include/dyn_cleanup.h`=88dfcbe…、`src/dyn_cleanup_core.cpp`=2996ea1…、`src/voxel_map.cpp`=d616150…，与 `code_hashes.json` 逐项一致）。D5 `scripts/tm_dynamic_cloud_d5/detector_node.py` 哈希未变（75897c1…），可直接引用。

## 2. 结论

1. **35 条未收到（33 confirmed + 1 candidate + 1 stale_clear/unknown）全部发生在"一次回调消费间隔内落入了 2–3 条 status"的时刻**；每个这样的窗口只送达最新的 1 条，被丢的 35 条全部是窗口中较旧的那条（33 次"2 条中较早"、1 次"3 条中最早"、1 次"3 条中间"）。这不是随机缺失，而是**按发布先后丢旧留新**。
2. 代码允许的丢点有两处：D5 发布侧 `queue_size=1`，消费侧 `nh.subscribe(status_topic_, 1, …)`（A1 代码 `src/dyn_cleanup.cpp:114`）。**证据更支持消费侧订阅队列**：同一"2–3 ms 内成对发布"结构在前段出现 46 次（45 次两条都送达），在后段出现 49 次（仅 17 次两条都送达）；发布侧行为同构而送达率不同，差异落在消费侧的服务节奏上。
3. 消费侧应用层 latest-one **不是**丢点：821 条 `status_recv` 的 `replaced_pending` 全为 false，`version` 连续 1..821，`replaced/unconsumed`=0，说明每条进入回调的 status 都在下次回调前被 `consume()` 取走；缺口发生在回调之前。
4. **不是启动/订阅就绪问题**：第 1 条 status 就已被接收（发布→回调 0.72 ms），856 条发布全部可对上（821 收到 + 35 缺失），首条缺失在首条 status 发布后 21.80 s。
5. **不是会话切换问题**：821 条收到与 35 条缺失全部是同一 `session_id=fastlivo-18e20423cc4a5f66-446e1`；D5 `session_switches=1`（启动那一次）、`session_invalid/source_unknown/source_duplicate=0`。
6. **不是关闭时机问题**：最后一条缺失比最后一条已收到 publish 仅早 0.42 s，最后一条 status 已被接收；**最后回调之后没有任何发布**，D5 在最后一次 status 发布后约 1.96 s 才停止。
7. **丢失集中在后段**：0–24 s 发布 715、收到 714、缺失 1；24–30 s 发布 141、收到 107、缺失 34，其中 confirmed 发布 61、收到 28、**缺失 33（54.1%）**。整体 confirmed 6.83% 的缺口几乎全部来自这 4.4 s 的 confirmed 连续缺失簇。
8. **机制成立，但丢点层次未计数器闭合**：现有记录没有 ROS 传输层计数，无法把"订阅队列替换"与"发布侧发送队列丢弃"绝对区分开；判为**领先解释 + 已知限制**，不写成已证实的 queue drop。

## 3. 关联方法与账本

`header_seq` **不是**发布唯一键：同一 seq 可能先发 `frame` 再发 `stale_clear`。例如 seq 866 的 frame/confirmed 已收到（version 648），同 seq 的 stale_clear/unknown 缺失；seq 1012 的 frame/candidate 缺失，同 seq 的 stale_clear/unknown 已收到（version 746）。因此关联键取 **(session_id, header_ts/seq, `status_publish_call_mono_ns`) 三元组**，不按 seq 单键合并。

发布与消费同一 `CLOCK_MONOTONIC` 时基（`status_publish_call_mono_ns` 由 D5 写入 JSON，消费侧原样记录）。回调时刻由 `status_publish_call_mono_ns + publish_to_recv_ms` 复原，并与 `version` 单调性交叉校验（821 条 `version` 升序与复原回调时刻升序完全一致），可作消费时刻使用。

账本闭合：

| 项 | 值 |
| --- | --- |
| 发布 status 总数 | 856 = 588 frame + 268 stale_clear |
| 收到 | 821 |
| 缺失 | 35 = 33 confirmed + 1 candidate + 1 stale_clear(unknown) |
| 回调之间的消费窗口 | 820 |
| 窗口内发布条数分布 | 1 条：782；2 条：35；3 条：1；0 条：2 |
| 含缺失的窗口 | 34（35 条缺失，其中 1 个窗口含 2 条） |
| 34 个含缺失窗口中送达的是否为最新发布 | 34/34 是 |
| 缺失在窗口中的位置 | older_of_2：33；oldest_of_3：1；middle_of_3：1 |
| 缺失→下一条发布间隔 | p50 2.99 ms / p95 8.18 ms / max 22.38 ms |
| 这些窗口内"送达那条"的发布→回调 | p50 20.10 ms / p95 28.65 ms / max 30.03 ms（全run p50 0.80 ms） |
| 消费回调间隔 | p50 37.66 ms / p95 73.23 ms / max 145.04 ms |
| D5 publish 调用→返回（缺失 35 条） | p50 0.113 ms / max 0.161 ms（全 856 条 p50 0.100 ms） |

窗口内 0 条发布的 2 个间隔不构成第二次丢弃：它们是边界样本——下一条发布发生在回调前约 3–9 µs，约 1 ms 后送达下一个回调；这两次发布所在的 2 条窗口已列入 `missing_feedback_windows.jsonl`，并标 `delivered_is_newest_publish=false`（两条都送达）。

### 分阶段对比（同一发布结构，不同送达率）

| 阶段 | 发布 | 收到 | 缺失 | 相邻发布 <10 ms 的对数 | 该对两条都送达 | 发布→回调 p50/p95 | confirmed 发布/收到/缺失 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0–24 s | 715 | 714 | 1 | 46 | 45 | 0.775 / 4.056 ms | 422 / 422 / 0 |
| 24–30 s | 141 | 107 | 34 | 49 | 17 | 1.42 / 27.662 ms | 61 / 28 / 33 |

逐秒（20–29 s）：

| 秒 | 发布 | 缺失 | 回调次数 |
| --- | --- | --- | --- |
| 20 | 29 | 0 | 29 |
| 21 | 31 | 1 | 30 |
| 22 | 30 | 0 | 30 |
| 23 | 29 | 0 | 29 |
| 24 | 27 | 2 | 25 |
| 25 | 25 | 6 | 18 |
| 26 | 26 | 8 | 18 |
| 27 | 26 | 5 | 21 |
| 28 | 21 | 10 | 12 |
| 29 | 16 | 3 | 13 |

缺失不是"发布变多"造成：24–27 s 的发布量（25–27/s）不高于前段（28–31/s），末两秒因输入收尾才降到 21/16；同一时段**回调服务次数下降**（30/s → 18/18/21/12/13 次/s）叠加 2–5 ms 成对发布，使一个服务间隔覆盖两条。

### 三个代表样本

| 缺失 | 类型 | 时刻（unix, 估计） | 同窗口后续发布（时间顺序） | 送达者及发布→回调 |
| --- | --- | --- | --- | --- |
| seq 866 | stale_clear/unknown | 1793000178.622 | seq 868 frame/confirmed（+2.167 ms） | 868，1.45 ms |
| seq 990 | frame/confirmed | 1793000181.697 | seq 992 frame/unknown（+4.304 ms） | 992，22.89 ms |
| seq 1010 | frame/confirmed | 1793000182.213 | seq 1012 frame/candidate（+4.550 ms，同样缺失）→ seq 1012 stale_clear/unknown（+22.378 ms） | 1012 stale_clear，2.57 ms |

## 4. 逐项机制核对：代码允许 vs 证据

| # | 可能机制 | 代码允许 | 日志证据 | 判定 |
| --- | --- | --- | --- | --- |
| H1 | roscpp 订阅 `queue_size=1` 在回调未取走时被新消息替换 | 是：`src/dyn_cleanup.cpp:114` `nh.subscribe(status_topic_, 1, …)` | 34 个含缺失窗口全部"多条发布只送最新一条"；窗口内送达者回调延迟 20–30 ms（典型 0.8 ms），说明成对发布时消费端未在排空；前/后段发布结构同构而送达率 45/46 vs 17/49 | **领先解释**（证据强，缺传输计数器） |
| H2 | D5 发布侧 `queue_size=1` 发送队列丢旧 | 是：`detector_node.py:304`；status 由处理线程与 `_stale_loop` 两个线程发布 | 无传输计数；publish 调用→返回 ≤0.161 ms（缺失）/≤0.584 ms（全量），看不到发送线程阻塞；若为发送侧丢，需 loopback 发送线程阻塞 2–27 ms，而同样成对的前段 45/46 全送到 | **不能绝对排除，但不支持** |
| H3 | 单线程 spin，`spinOnce()` 只在主循环每轮一次 | 是：`main.cpp` 无 spinner；`LIVMapper.cpp:588` `spinOnce()`，`:595` `consume()`，`:597` `sync_packages()` | 回调间隔 p50 37.66 ms、max 145.04 ms；后段单间隔覆盖 2 条发布 | **使能条件**（非独立丢点） |
| H4 | 应用层 latest-one（`statusCallback` 覆盖 `pending_`） | 是 | 821 条 `replaced_pending=false`、`version` 连续 1..821、`replaced/unconsumed=0` | **排除**（缺口在回调之前） |
| H5 | 启动时订阅尚未建立 / 连接重建 | 是 | 首条发布即收到（0.72 ms）；856 条全对上；首条缺失在首条发布后 21.80 s；订阅初始化日志 1793000153.446 早于 bag 开始 1793000155.853 | **对本 35 条排除** |
| H6 | 会话失效/切换导致 status 不被接受 | 是（`decideCleanup` 校验会话） | 35+821 全部同一 session；`session_switches=1`、`session_invalid=0`；会话检查在回调内，失效会留下 `status_skipped` 而不是"无回调" | **对本 35 条排除** |
| H7 | 关闭顺序：订阅注销/进程退出时消息在途 | 是 | 最后缺失早于最后已收到 0.42 s；最后回调后零发布；最后一条 status 已收到；D5 在最后发布后约 1.96 s 才 stop | **对本 35 条排除** |
| H8 | 反序列化失败/回调异常 | 运行时故障，回调路径无专门保护分支 | 821 条 `parse_error` 全空；`fastlivo.log`/`rosout` 无 ERROR；但"从未执行的回调"本身不可观测 | **无证据，非领先解释** |

不把 `queue=1` 单独当根因：本诊断的证据是"每个多发布窗口恰好只送最新一条 + 缺失恒为较旧一条 + 送达者回调延迟抬升到 20–30 ms + 前段同构结构 45/46 全送达"，`queue=1` 只是解释这些现象的代码机制。

### 对 A1 账本的影响（口径，不是改判）

- 33 条 confirmed 的缺口是**投递/账本缺口**，不是"没执行最新状态"：`consume()` 在 `spinOnce()` 之后、同一轮循环内执行；若订阅队列大于 1，同一轮内两条回调都会跑完，`latest_` 会被更新的那条覆盖，`consume()` 仍然只执行最新一条。也就是说，**把队列从 1 调大不会让这 33 条被额外执行，只会把它们从"未收到"变成"replaced"**。
- 但这不等于"这些 cell 已被后续状态覆盖清理"：缺失窗口里送达的那条多为 unknown（`stale_output`/`no_dynamic_evidence`）或 candidate，`cleanup_cells` 为空；被丢的 confirmed 所携带的 cell 在当时没有进入清理。要改变这一点需要"在成对发布之间完成排空+消费"，属于调度语义变化，本轮不做。
- `6.83%` 不是确认态的无偏抽样：它几乎全部来自 24.87–29.28 s 的 confirmed 连续缺失簇（33 条，跨度 4.41 s）。B1-R 引用 A1 分母时必须标明这种时间聚集，不能当作均匀丢包率。

## 5. 已知限制与需要的新证据

1. **丢点层次未闭合**：A1 未记录 ROS 逐连接队列/传输计数，无法证明是订阅 `SubscriptionQueue` 还是 rospy 发送队列。要闭合：在成对运行之后单独打一个小补丁，把 `sub_status_` 队列从 1 调到 ≥4（观察到的单窗口最大 3 条），若"未收到"变成"replaced"，即锁定订阅队列；若仍是"未收到"，则丢点在发布侧/传输侧。该实验不改清理语义（见上）。
2. **后段回调服务变慢的原因未测**：`final_run` 未启用 `dynamic_cleanup/runtime_log`，没有逐次地图处理 wall-time；只能看到回调间隔中位数由 ~37 ms 升到后段的 40–99 ms、并出现 90–145 ms 的长间隔（全run p95 73.23 ms、max 145.04 ms），不能区分是自身处理变慢、VIO/输入积压还是与 D5 同机 CPU 竞争。B1-P/R 若要回答，需要逐迭代 wall-time 记录（本轮不新增）。
3. **会话消息时刻未落盘**：`/slam_livo_map_session` 每秒一条，没有逐条时间戳日志；本轮只能靠"会话 id 不变 + 切换计数"排除会话原因。
4. **D5 输入侧另有 5 条 LIO 扫描被自身 latest-only pending 槽替换**（`pending_replaced=5`，`detector_node.py:391–394`；云订阅亦为 `queue_size=1`，`:308`）；这 5 条根本没有产生 status，不属于本轮"已发布未收到"的 35 条，也不解释它们，单独记账以免混淆。
5. 本诊断不重审 A1 已通过的 R2/R3、坐标映射、VIO 范围等专项；上述结论也不改变 A1 三项验收（第 2 项仍为 449/483=92.96%）。

## 6. 简单修法（建议，未执行）

- 变更：`src/dyn_cleanup.cpp:114` 的 `nh.subscribe(status_topic_, 1, …)` 改为 `≥4`（观察到的单窗口最大发布数 3）。不改 latest-one `consume()` 语义，不加线程，不改 D5 检测参数，不动 100 ms 判据。
- 预期：35 条会变成回调可见的 "replaced"，账本从"未收到"变为"替换"，执行集合不变；只提高可观测性，不提高清理覆盖。
- 时机：按 plan §12.8.30.3，**必须放在 B1 OFF/ON 成对运行之后单独 patch**，不能插在两臂之间；本诊断不执行。
- 备注：一旦采用，B1-R 的"未收到"计数不能直接与 A1 的 33 比较，需先声明队列变更。

## 7. 未做事项

未新回放；未改生产源码、plan、review、旧报告或既有实验目录；未扩队列、未加线程、未做 D1–D4 延迟优化；未调用其它模型或子代理；未重跑 A1 定点测试。仅新增本说明与 `missing_feedback_review/` 下三个只读派生文件。

文件名按本轮独立 Reviewer 指定使用 `_independent_note.md`；plan §12.8.30.3 中记作 `tm_fast_livo_cleanup_b1_missing_feedback_note.md`，内容对应同一交付。
