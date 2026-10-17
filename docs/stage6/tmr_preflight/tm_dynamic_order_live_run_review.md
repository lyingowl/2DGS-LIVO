# SVC-D3 独立复核裁定

- 任务：`D3_REVIEW_20261025`
- attempt：`attempt_20261025T072043Z`（唯一真实启动）
- 裁定：**report_usable_with_errata**；实验有效，核心负结论成立，但报告需按下列勘误收窄表述。

## 1. 总体结论

`experiment_completed=true`：单臂 `ctl_s0`、1×、target 140、deadline=ready+139.869257s、g=0.5、`dynamic_order_live=true`，train/publisher rc=0，自检全过，源码未改（仅新增 runner/报告），trace 552 行且 `trace_complete=true`。

有效非空发布 **0**；commit/publish **0**；6 次 render 全部 `render_deadline`。因此 `gpu_budget_pass=false`，`service_pass=false`。这不是“0% 及时”，而是没有可核验的非空发布：指标 1 的 publish 年龄比例应为 **N/A**，零计数不能判通过。

**可采纳范围**：实验身份、单臂/预算、trace 完整性、计数与 0 commit/0 publish 可采纳；“本次没有 0.1s 有效非空路径”可采纳；“GPU 硬件太慢”“动态检测质量通过”“新通道导致服务下降”不可采纳。**D3 完成程度**：实验与复核完成；指标 1 计数完成但比例 N/A；指标 3 通过/失败完成但成本子项不完整；指标 2 未完成。

## 2. 关键数字与分母

- 418 accepted = 369 train + 49 test；289 denied = **233 source_unknown + 7 invalid_pair_source + 49 test**；129 offers。233+7=240/369（65.0%），240+129=369。
- **117/129 个 offer 在 offer 时已 >100ms**；仅 12 个 ≤100ms。12 个中 6 个 claim 前过期、6 个被 claim 但 render 返回 104.49–172.33ms。122 个 `pending_expired` 的 recv→accept 中位 **165.9ms**，offer→检查中位 **22.6ms**：主要等待在 offer 前（recv→accept），不在 poll 前。
- 剩余 1 个是 `dynamic:129`/frame 418：offer 时已 **472.83ms**，measurement_stop 时 **543.75ms**，并非新鲜 pending。故“122 过期”应补为 **123/129 在 offer 时已超龄或随后过期**，加上 6 个 render 迟到，129/129 均未及时。
- 6 个 render 的 `complete_mono_ns` 在真实 `torch.cuda.synchronize` 之后，GPU 完成证据成立；但 render span 9.01–119.46ms 含未单独打点的 lock wait，`submit→complete` 不能拆成纯 GPU。不能据此说 GPU 硬件太慢。

## 3. 关键勘误

1. 指标 1：publish call/return 分母为 0，比例 **N/A**，不是 0%；报告“0/0”应改为 N/A。失败发生在 publish 之前，不能称“已测得的 0% 发布达标率”。
2. 指标 2 只覆盖 6 个已 claim 的快速子集（offer 年龄 52.8–99.2ms），不能把其 recv→accept 中位 80.82ms 外推到全部 129 个；全体 offer 年龄中位 **168.21ms**、p90 **606.13ms**。
3. JSON 单位：`d3_summary.metric2.per_observation.*_sec` 实际是 **ms**（如 50.585），而 `d3_metrics.stage_timings.*_sec` 是秒（0.050585）；报告表格用 ms 正确，机器字段需改名为 `_ms` 或除以 1000。
4. 报告“GPU sync 基本就是 render span 主体”不成立：lock wait 未打点，`render_return−complete` 仅 0.07–0.12ms，只证明候选计算很小。不得由预算失败单独推断 GPU 硬件过慢。
5. 服务门：本次 **3/348=0.8621%**，旧 **6/337=1.7804%**，均失败；窗口 134.4495s，比目标 134.8693s 短 **0.4197s**，222 个 mature-uncompleted 按 R4 口径计失败。单次差异不能证明新通道造成服务损害；本次动态发布为 0，额外成本是 6 次独立 render 与约 54.73ms 观测开销（28 次写盘 29.67ms），纯 GPU 成本不可得。
6. 启动计数：首次入口自检异常未启动 ROS/GPU/bag，不计真实 launch；**1 次真实启动**，剩余 2 次是**非算法故障重跑额度**，不是可随意消耗的两次新实验额度，不能用于凑样本或扫参。
7. trace 内容哈希 `3de335…` 与 552 行一致；terminal 的 `trace_path_sha256` 是路径摘要（`744a…`），不是内容哈希。map/publish 是“未到达”，不是“缺 trace”。
8. accept_train 与 offer 按 frame_uid 全部同 occurrence、同进程单调时钟；trace 的 recv 是 cloud 接收点，比 R4 `cloud_received` 早 1.5–20.6ms，使用它更保守。`dynamic:51` 的 cloud 与 camera 源时间差 30.17ms，仍在 0.1s 配对界内。

## 4. D3 完成程度与下一步

D3 的实验与复核已完成；指标 1 的计数与 N/A 边界成立，指标 3 的通过/失败成立但成本项不完整，指标 2 **未完成**（lock/GPU 不可拆、仅 6 行）。结论应表述为：**本次没有出现 0.1s 内有效非空路径；最早覆盖断点是 240/369 来源/接纳拒绝，最早延迟断点是 recv→accept/offer 年龄；render 不是唯一瓶颈，GPU 硬件过慢未被证明。**

下一步：先查 provenance lookup 失败的根因（不止统计 233），再把 recv→accept→claim 改为事件驱动/优先级路径；补 `lock_wait` 与 `gpu_sync` 两个独立 stamp 后，另行授权一次验证。不要重跑同一配置、不要降低 3hits/0.1s 门槛、不要用单次服务差异宣称因果。
