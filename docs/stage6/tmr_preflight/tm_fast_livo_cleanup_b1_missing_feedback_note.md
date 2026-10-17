# SVC-B1-L：33 条 confirmed 未收到反馈的限定诊断

**日期：2026-10-26。范围：只读 A1 `final_run/`、`analysis/final_missing_statuses.jsonl`、`analysis/final_status_dispositions.jsonl` 与相关生产代码；未启动 ROS/rosbag/回放，未修改传输行为、检测/清理语义、plan 或旧报告。无 source diff。**

## 结论

现有材料能闭合到“代码允许发生”和“缺失消息的时间位置一致”，但**不能证明 queue=1 是根因**，也不能证明发生了 ROS 传输丢包。缺少 per-message 订阅回调/传输计数器，因此最终仍记为**原因未证实**。本轮不提出传输修复；任何修复都应放在 B1 成对运行之后单独 patch，避免混入唯一变量。

## 输入与总量

| 项 | 值 |
| --- | ---: |
| A1 发布 status 总数 | 856 |
| 收到 status | 821 |
| 缺失 | 35 |
| 其中 confirmed | 33 |
| 其中 candidate | 1 |
| 其中 unknown stale_clear | 1 |
| 缺失 header_seq 范围 | 866–1166 |
| 缺失发布相对时刻 | 9.343–16.825 s |
| 最后收到回调相对时刻 | 17.142 s |
| 会话匹配 | 35/35 |

缺失不是集中在运行末尾：最后一条缺失发布在约 16.8 s，最后收到回调在约 17.1 s；A1 的 30 s bag 在约 30 s 才结束。因此不能用“关闭阶段 D5/前端先退出”解释这批缺失。

## 关联方法

1. 从 `dyn_cleanup.jsonl` 取 821 条 `status_recv`，按消费者回调时刻排序。
2. 从 `final_missing_statuses.jsonl` 取 35 条发布记录，按 `status_publish_call_mono_ns` 与收到的发布时刻合并排序。
3. 对每条缺失，找它之后的下一条 status 发布、之后的下一个消费者回调，以及两者之间的发布数。
4. 逐条核对 session、header_seq、发布相对时刻；结果落在 `output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/b1l_missing_correlation.json`。

## 逐项证据

| 检查 | 结果 | 能说明什么 |
| --- | --- | --- |
| session_id 与活动会话一致 | 35/35 | 不是旧会话/会话切换导致 |
| 缺失发布落在消费者回调间隔内 | 35/35 | 缺失发生在两次 `spinOnce` 之间 |
| 缺失之后、下一回调之前仍有 status 发布 | 35/35 | 缺失都不是该间隔最后一条；latest-one 覆盖在代码上可发生 |
| 缺失处前后回调间隔 | p50 6.815 ms，p95 99.505 ms，max 124.743 ms | 存在约 100 ms 的消费空档 |
| 缺失前一条回调到缺失发布 | p50 68.7 ms，p95 79.9 ms，range 4.2–81.5 ms | 缺失不是紧接回调之后发布 |
| 缺失发布到下一回调 | p50 29.3 ms，p95 36.5 ms，range 3.8–36.8 ms | 下一回调前还有一次或多次发布 |
| 缺失发布到其后最近一次发布 | p50 3.0 ms，p95 9.1 ms，max 22.4 ms | 同一空档内出现更新的 status |
| 缺失后到下一回调之间的发布数 | 1–2 条（p50 1，p95 2） | 缺失不是该空档最后一条 |
| 关闭顺序 | bag → D5 → 前端 → master | 缺失在 17 s 前，早于 30 s 结束，不是关闭顺序导致 |
| 订阅启动晚 | D5 ready 后 1 s 才起 bag | 缺失在运行中段，不能用“订阅启动晚”解释 |

## 代码允许的路径

- D5 发布端：`scripts/tm_dynamic_cloud_d5/detector_node.py` 中 `/slam_dyn_cloud/status` 为 `rospy.Publisher(..., String, queue_size=1)`。
- 前端订阅端：`src/dyn_cleanup.cpp` 中 `nh.subscribe(status_topic_, 1, ...)`，队列长度为 1。
- 调度：`src/LIVMapper.cpp::run()` 为单线程 `ros::spinOnce()`；`main.cpp` 没有 `AsyncSpinner`/`MultiThreadedSpinner`。消费点在 `spinOnce()` 之后、`sync_packages()` 等待之前，仍为 latest-one。
- 因此“同一回调空档内先发布旧 status、再发布新 status，旧 status 在消费者取走前被覆盖”在代码上**允许发生**。但这只是代码可能性，不是发生事实。

## 不能证明的部分

- 没有 ROS transport counter、publisher/subscriber connection 统计、per-message subscriber trace 或 `ros::TransportHints` 记录；无法区分“订阅队列覆盖”和 TCP/UDP 传输丢失、序列化异常、callback 未被调度等替代原因。
- 35 条缺失都满足“之后还有发布”这一覆盖必要条件，但不是充分条件；因此不能写成“queue=1 已导致丢队列”。
- 1 条 candidate 和 1 条 unknown 与 33 条 confirmed 落在同一模式；没有证据表明它们有独立原因，也没有证据表明原因相同。
- 本轮没有新增回放、没有扩队列、没有加线程、没有重启延迟路线。

## 已知限制与需要的新证据

要把原因从“未证实”推进到“已证实”，最小新增证据是：

1. 在发布端记录每条 status 的 `seq`、发布调用/返回、publisher connection 数；
2. 在订阅端记录每条进入 callback 的消息 `seq`/发布时刻，以及 `ros::Publisher::getNumSubscribers()`/`getNumConnections()` 或 ROS topic statistics；
3. 用同一 A1 日志的 seq/publish 时刻对齐，区分“未连接/未发布/传输丢失/队列覆盖/callback 未调度”。

这些属于传输可观测性改造，**不在 B1-P 实施，也不插在 OFF 与 ON 之间**。B1-R 仍按原计划先完成唯一变量对照；若 Reviewer 认为需要，再在成对运行后单独评估。

## 状态

- B1-L 诊断边界：已闭合到“代码允许 + 时间位置一致”，根因未证实。
- 传输行为修复：**无**。
- source diff：**无**。
- 新回放：**无**。
- 关联产物：`output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/b1l_missing_correlation.json`。
