# SVC-D5 独立复核（D5_CLOUD_REVIEW_20261025）

**首轮裁定（保留，已被 §7 收尾覆盖）：D5 本轮不按“完全通过”收口，暂不进 D6。** 工程/时延试验可接受：代码隔离、LIO/VIO 筛选、wire-seq 源身份、唯一 60 s 回放和 6/6 ROI 检出均有可核对证据；但“到期即 clear/unknown”未实现，6 个超龄 confirmed 仍作为有效结果发布，stale 计时从 publish 而非原 recv 起算。这是最小、必须修复项，不是报告措辞。

## 1 代码与输入

C++ 仅 std，无 Gaussian/torch/render；Python 节点只订阅 `/cloud_registered`、`/aft_mapped_to_init`，不订阅 RGB，不调用 camera/Gaussian/train。`eval_rois.json` 仅分析读取，检测器不读；ROI 19:13 固定，19:18 才运行。只接受 intensity+curvature 且无 rgb 的 LIO；1171 条同戳 VIO 在入口拒绝；schema 的 LIO/VIO、重发、缺 provenance 用例通过。

回放发布 1200 LIO/1200 VIO/1200 odom，node/replay rc=0；node 实收 2352 cloud（1181 LIO+1171 VIO），19 LIO/29 VIO 未到。source_unknown/duplicate/pose_unknown/mismatch 均 0，1160 帧 record/seq/stamp/bag_time 与发布日志一致。源身份通过。

## 2 100 ms 与 40 ms

| 分母 | 及时 | 比例 |
| --- | --- | --- |
| 已处理 1160 | 1153 | 99.40% |
| 已收 LIO 1181（含 21 替换） | 1153 | 97.63% |
| 已发 LIO 1200（含 19 未到） | 1153 | 96.08% |

p50/p95/max=57.96/87.48/109.55 ms；confirmed 非空 1067，其中及时 1061（99.44%）。最保守 1153/1200=96.08% 仍 >95%，100 ms 门成立；报告应补 1200 分母和 19 条未到 LIO，不能只写 99.40/97.63。

7 个 late 中有 **6 个 confirmed、1 个 candidate**。6 个 confirmed 在 100.23–105.77 ms 仍按有效 confirmed 发布；`_stale_loop` 以 `last_output_mono+100 ms` 计时，实测 66 次 stale clear 在原 recv 后 110.09–192.53 ms 才发生。到期语义不成立，不是“仅 5% 允许 late”可忽略的问题。这 7 帧均不在 6 个 ROI 窗口内，故检测表不直接受影响，但新鲜度合同仍不成立。另，status 的 `timely` 在 publish 前取样、frame log 在 publish 后取样，临界 100 ms 可能给出不同结论；stale status 也没有 source/recv，元数据不足以追溯。

40 ms 是**平均计算目标**，不是含排队的 recv→publish p50。实际 mean：core 35.6824 + parse 0.4696 + pose 0.1285 + publish 0.1534 = **36.43 ms < 40 ms**；ray 34.34 ms 超其 25 ms 子预算。总时延 mean 59.76 ms、queue mean 23.32 ms；p50 57.96 ms 不能判 40 ms 计算目标失败。报告“40 ms 未通过”应勘误为“平均计算 36.43 ms 达标，ray 子项和排队为主成本”。

## 3 检出与暂停

6/6 ROI 有 confirmed；叠图红点主要落在人物，343/367/415 最明显，247/319/391 也见少量地面/背景点。247 仅 4/7 原始有人帧确认，319 最大 12 点、总 41 点，检出较薄；静态盒 45/227334=0.0198%、candidate 1989/227334=0.875%，只是局部参考，不是全局误报率。

**0 ms 首次确认不能成立**：所有 ROI 首帧已有 candidate/confirmed，属窗口左删失；只能报“窗口开始时已跟踪”。全程 532.6 ms 的 candidate→confirmed 也不是同 cell/同人物级。node_frames 只导出聚合点/计数，没有逐 cell hits/span；C++ 的 `scan_id` 去重和合成“重发不计 hit、第三次确认”通过，但真实逐 cell 三观测身份未导出，不能写成已独立验证。

真实 bag 无运行前固定停顿标签，暂停记 **N/A**；事后 0.10–0.20 s 稳段 confirmed 未清空，不能宣布真实暂停通过。合成 `run_pause` 中 0.3 首确认、0.75 末确认、0.8 清空、final=0，符合 0.5 s hit 窗 + 连续 2 帧撤销的状态逻辑；它只证明核心状态机，不是真实暂停响应时延。

## 4 资源与容量

CPU 99.95%（单核）/RSS 455 MB 来自事后 1200 帧离线探针（无 ROS/发布/训练），不是唯一实际 ROS 节点的直接测量；20 Hz 约 69% 是 core+parse 外推下界，不是实测。真实 run 外仅有离线小段调试和资源探针，未再跑 60 s。

容量另有需登记的量级：`n_tracked_cells` 末值 300,000（上限），`n_evicted` 末值 **14,214,659**（约 12,254 次/帧），`n_ray_cells` 峰值 327,102。满时 LRU 回收符合设定，但 2 s TTL 在容量压力下不是主路径；报告只写“满时回收并计数”，未写这个量级，属实现/容量边界，不是本轮崩溃。若 D6 前要稳定 free history，可另做最小容量/射线建格优化，不作为本次 100 ms 数字重跑理由。

## 5 最小修复与 D6

在 `detector_node.py`：①保存 `last_output_recv_mono_ns`，stale deadline 用原 recv+100 ms，不用 publish+100 ms；②`_process` 发布前检查 `now-item.recv_mono_ns>100 ms`，超龄发布空 confirmed/candidate + `state=unknown, reason=stale_drop`，不得发有效 confirmed；③status 与 frame log 使用同一 publish 时间戳，stale status 补 source、recv、header_ts。加 CPU 回归即可，不需新 60 s 回放。

修复前 **D6 不启动**；修复后本轮 60 s 数据仍可作为工程/时延证据（100 ms 分子不变，6 个 late confirmed 应改记为过期 unknown）。若强行先做 D6，D6 必须按 recv 年龄硬拒绝超龄 confirmed，不能把本轮 confirmed 当作已验收。

## 6 本轮实际遇到的问题

1. 首次 ROS smoke 全 source_unknown：rospy 序列化覆盖 Header.seq；锁内预测 wire seq 后正式 run mismatch=0。
2. 核心初版 68–69 s 离线小段 200–400 个静态 confirmed；加历史空闲/占用 streak 保护后降到 21，最终静态 ROI 45。
3. 正式 run 21 pending replaced、66 stale clear、7 late；集中在 20 Hz 压力下，未重跑。
4. 247 叠图首版缺 label cloud；改为分析阶段独立保存，6 张齐全。
5. 2400 cloud 中 19 LIO/29 VIO 未到 node，queue 1/停止边界丢包。
6. 复核新增：6 个 late confirmed 未按到期清空；stale 从 publish 起算；14.2M 回收未报告；40 ms 分母口径错误；首次确认 0 ms 左删失。

首轮结论（历史，已被 §7 覆盖）：代码/输入/源身份/100 ms 统计/6 ROI 检出可作为 D5 工程试验证据；**首轮 D5 合同未完全通过，D6 暂缓**。不为数字参考 1% 重跑，先做上述最小修复和报告勘误。

## 7 收尾复核（D5_FRESHNESS_FIX_20261025）

**最终裁定：D5 首版独立节点/本 bag 工程验证关闭；D6 可进入但本轮未执行，不等于避障系统整体通过。** 首轮两阻断已修，首轮记录保留。

- **两 finding 状态**：`late_confirmed_published_as_valid` → 当前 `_publish` 在发布前按原 recv 年龄复查，超 100 ms 转 `unknown/stale_drop`，confirmed/candidate 置空；`stale_deadline_from_publish` → `PublishFreshness` 以原 recv+100 ms 计时，旧组到期清除，不刷新 recv。`_process→_publish`、`_publish→decide_output/arm/disarm`、`_stale_loop→expired_group` 已真实接线，不是只改 helper。
- **数组与命名**：`stale_drop` 分支 `conf/cand=np.zeros((0,3))`，recheck 与 `_stale_loop` 也传零数组，`make_cloud` 的 width 由点数决定，故实际 ROS 数组为空，不只是 counts 归零。status/log 共用 `publish_call_mono_ns`/`publish_return_mono_ns`，latency 用 return−recv；stale 用组内原 recv，不刷新。**但 CPU `freshness_test.py` 只 import helper，不调用 `_publish/_stale_loop`、不检查 PointCloud2.width；它是 helper 合同测试，不能冒充生产接线/ROS 数组实测。** 本轮无新 ROS 回放，数组空是代码审查结论，生产接线由代码路径确认。
- **CPU 一次**：重跑 `test_freshness.py`，rc=0，20/20 checks、messages 与产物一致，0.87 µs/iter；`freshness_test.json`/`cpu_result.json` hash 一致。
- **保留**：core cpp/so 仍为 `fd17…`/`62a0…`；原 node_frames/metrics/report-before hash 未改；报告已追加 1153/1200、36.43 ms、左删失、离线探针、pause N/A、14.2M 回收等勘误（after `526881…`）。旧 60 s 仅是旧版本时延/检出证据，新版本只有 CPU 合同。
- **剩余生产边界（非首轮两阻断）**：`expired_group()` 在空清除成功前先解除 armed，publish 异常会失去重试；`_stale_loop` 与 `_publish` 无共享发布锁，旧组空清除可能覆盖刚发布的 fresh confirmed；`publish_valid` 在 publish 返回后未再降级，极端跨 100 ms 仍可能发非空且不 arm；`_emit_unknown` 发空但不 disarm。此轮 `publish_errors=0`，CPU 测试单线程未覆盖。D6 前建议加发布锁/失败重试或明确接受这些边界，不要求重跑 60 s。

结论：D5 首版工程验证可交付；D6 未执行；不能把本轮当作避障系统整体通过。
