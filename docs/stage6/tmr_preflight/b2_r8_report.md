# B2-R8：ON 终图 30 格的确认/接收/清理三类核对（只读 CPU）

日期：2026-10-29。实际路由：`opencode-go/deepseek-v4.1-flash`。范围：只读现有 `b2_r6/on1` 的 D5 逐帧/发布记录、cleanup 接收/跳过/执行日志、`removed.jsonl` 逐点删除、终图 census，以及 R7 的 181 格与 v2 对齐；未启动 ROS/GPU/bag 回放，未采集新日志，未修改检测/清理/评分参数或标签，未补跑、未换 bag、未新增对照。分类沿用 R7 的 `floor((R@XYZ+t)/0.1)` 与格中心近似，只新增必要分类逻辑。

## 口径与记录完整性

“确认”只取实际对外可消费的 cleanup 状态：`dyn_cleanup.jsonl` 中 `event=status_recv`、`status_state=confirmed`、`status_reason=confirmed_cells` 且带非空 `cells` 的事件。D5 逐帧记录里的 `counts.n_confirmed_cells` 是内部统计，`warmup_core_counts` 是 warm-up 被抑制的内部计数，二者都不当作对外 confirmed。`status_skipped` 的 `decision=not_confirmed` 与 `n_cells=0` 也不冒充 confirmed 跳过。类 3 只认 `removed.jsonl` 中 `role=main` 的实际逐点删除；`ancestor` 单列且不计入。

发布事件级记录**不是 100% 全量**：D5 逐帧 589 条 + stale_clear 209 条 = 798 次状态发布，cleanup 收到 783 次 = 574 个唯一帧序号 + 209 个 stale 重发；**15 个 confirmed 状态（15/386 = 3.89%）未收到**。这 15 个事件集中在 run 后段（seq 970–1162，时间 1793258634.215–1793258639.009），是真实的确认接收缺口，不是“从未确认”证据。直接 cell 级记录只覆盖已收的 371 个 confirmed 状态（2100 个唯一格、4237 个格事件）；15 个缺失状态没有逐 cell 日志。为判断 absence，使用其 `confirmed_points` 做保守边界：已收的 4237 个格事件中 4230 个与点格完全一致、7 个因浮点边界差 1 格，最大偏差 1；15 个缺失状态的点格到 28 个目标格的最近 Chebyshev 距离为 14–20 格，因此这 15 个状态不可能包含任一目标格。该 1 格上限由 D5 的输出结构保证（每个 confirmed cell 至少含一个当前点，日志点坐标仅做 4 位小数舍入），不是经验阈值；它是本次判定 28 格“从未确认”的关键依据，若未来出现 >1 格的状态/点偏差，则这些格应改记 unknown。

其他完整性：`status_publish_return > call > 0`（589+209 全满足），`publish_errors=core_errors=0`；最大单帧 42 个 confirmed cell / 54 个 confirmed point，远低于 20000/40000 输出缓冲，故无 cell/point 截断。371 个已收 confirmed 状态全部有对应 `status_executed`；412 个 skipped 全部 `n_cells=0`，没有“confirmed 但被跳过”的事件。逐点审计仍完整：3148 = main 2782 + ancestor 366，事件声明与逐点文件一致、`removed_audit_complete=true`。v2 变换未改变任何已收状态格（0 个），也未改变 30 格 ON 占据集合（10 个点格变化但集合不变），故格中心近似不引入本轮分类歧义。

## 分类汇总

| 集合 | 格数 | ①从未确认 | ②确认但没收到/被跳过 | ③确认且已清理（有 main 删除） | unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| 28 个未命中 ON 格（重点） | 28 | **28** | 0 | 0 | 0 |
| 30 个 ON 终图格（含 2 个参照） | 30 | 28 | 0 | **2** | 0 |

## 结果说明

**28 个未命中格全部为①从未确认。** 在已收的 371 个 confirmed 状态、2100 个唯一格中，28 格一次都没有出现；它们也不在 skipped（无 cell）、不在请求格（请求格与已收 confirmed 格是同一集合，2100 个唯一格）、不在 main 删除格中。15 个未收到的 confirmed 状态按上述点格边界也不覆盖它们。因此这 28 格不是“确认过但清理没收到/被跳过”，而是 D5 在本 run 内没有对它们发布过可消费的 confirmed cell。

**2 个参照格均为③确认且已清理。** `(34,0,16)`：confirmed 事件 `seq=294`、`header_ts=1793258617.297299`、`last_source_stamp=1732437237.052523`，同事件 `removed_main_points=64`，该格实际 3 条 main 删除点；`(41,2,22)`：`seq=358`、`header_ts=1793258618.900183`、`last_source_stamp=1732437238.651065`，同事件 `removed_main_points=19`，该格实际 11 条 main 删除点。后者另有一次 `seq=360` 的 confirmed 但 `executed_cells=0`、0 条 main 删除，不影响 `seq=358` 已实际删除的归类。

**事件级接收缺口与格级类别分开。** 15/386 个 confirmed 状态未收到是实际限制，但按点格边界，其可能格集合不触及 28 个目标格，所以目标格的②计数为 0；这不能反过来证明“清理链路坏了”，也不能证明这些缺失状态的内容。warm-up 期间 119 个状态均为 `unknown`、`n_cells=0`，未计入 confirmed。

## 收口判断与边界

R8 支持：**28/30 个 ON 终图格在本 run 内从未得到 D5 的对外 confirmed 覆盖**，这与 `ΔR=+6` 主要落在评分区域未确认部分相容；因此只登记本区域 **D5 确认覆盖不足**，不据此归因清理链路缺陷，也不继续调检测参数。已有旧三对、R6 首对与 R7 数据仍支持“清理能执行”，当前测量中定位与前端成本未见明显退化，但没有稳定地图收益证据。总体固定为：**工程链路打通、收益未证实**；R8 后不追加对照、调参、回放或追因任务。

限制：单 bag、30 s、单一固定 181 格区域；15 个 confirmed 状态缺逐 cell 日志，absence 依赖已收状态的“状态格到点格最大 1 格”边界；类 3 的“有删除”只说明 main 删除点落入该格，不证明该格曾被清空、未重插入或动态判断正确；终图占据不等于动态真实新增；不宣称全局静态安全或地图收益。

## 产物

- 脚本：`scripts/tm_b2_r8_classify.py`（复用 R7 的格集合、v2 变换、量化与逐点审计；含输入哈希与完整性/分类断言）。
- 结果：`output/s6/tmr_preflight/b2_r8/classification_summary.json`、`classification_table.csv`、`per_cell_classification.csv`、`missing_confirmed_events.csv`、`classification_console.log`、`commands.txt`。
- 基线/增量：`output/s6/tmr_preflight/b2_r8/baseline/`、`output/s6/tmr_preflight/b2_r8/task.patch`（相对开工 dirty 基线，排除既有 dirty 改动；未 stage/commit）。
- 论文证据：`docs/paper_evidence.md` 第 16 节（追加，不覆盖旧结论）。
