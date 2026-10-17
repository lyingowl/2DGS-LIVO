# KF-OBS-R 报告勘误验收

日期：2026-10-22  
范围：只验收 `tm_kf_submit_pilot_run_review.md` 提出的三项文字/统计口径修正；
不重审实跑、source、质量端点或旧已通过项。未启动 CPU 套件/GPU/ROS，未改任何
source/报告/delivery/plan/原始 analysis/attempt/冻结包/旧 review。

## 裁决

**`errata_closed = true`。** 三项勘误均已按原问题闭合：

1. `statistics_semantics` 上界文字；
2. 锁统计的 request/submit 归属及 submit-selected 三范围；
3. 跨截止精确耗时及截止后新提交为 0。

## 1. `statistics_semantics` 文字

报告 §3 已明确：冻结 analysis JSON 的
`statistics_semantics.full_window` 仍写 `ready <= scope time <= deadline`，但实现是
`ready <= scope time < deadline`；原始 analysis 保持
`b75d0fb5…6c43` 不改。实际最大 submit 为 `129496891490782`，deadline 为
`129497162055209`，恰好等于 deadline 的样本数为 **0**，full n=483 与分位数不受影响。

**闭合：是。**

## 2. 锁统计归属与 submit-selected 三范围

报告 §3.3 保留原 request-selected 结果，并明确全窗 1600 / last20s 146 是 request；
1600 中包含 1117 次没有真实 submit 的 `aux_skip` 取消，不能读成 1600 次提交。

新增 submit-selected 复算与原始 R4 SQLite 独立复算一致：

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---:|---:|---:|---:|---:|
| full `[ready,deadline)` submit | 483 | 13.961946 | 71.882064 | 79.476142 | 104.560551 |
| last 20 s submit | 81 | 15.544883 | 76.049809 | 80.481644 | 84.266709 |
| last 20 submit events | 20 | 15.465338 | 67.933674 | 70.173918 | 70.733979 |

末 20 个 token 与报告 §3.2 的 `iter:1565…iter:1600` 一致，均有对应 request/acquire。
`run_report_errata.json` 含同一三范围复算，报告数值为四舍五入到 6 位小数。

**闭合：是。** 没有把 request 等待与 submit 样本混读，也没有假定 1600 个请求都有 submit。

## 3. 跨截止细节

报告 §4 已补：

- R3 `event_seq=2149`，kind `pointcloud_extend`；
- start/submit `129497122846797`，早于 deadline `129497162055209`；
- completion `129497177349062`，晚 **15,293,853 ns = 15.293853 ms**；
- `submitted_after_deadline=false`，`map_mutation_after_deadline=true`；
- 483 个真实 optimizer submit 的最大值为 `129496891490782`，`submit_ns >= deadline`
  数量为 **0**；截止后没有新 optimizer 提交。

这明确了污染来自截止前开始、截止后完成的 map 写入，而不是新的优化提交。

**闭合：是。**

## 4. Hash 与不变性

| 项 | SHA256 |
|---|---|
| 勘误报告 | `b31911d405c2a1f6f5ec7a5883d8c38f20e69580bb0514def7737100748bd558` |
| `execution/delivery.json` | `9f583b2a8f58d08e7f95fe9f60114ca28771d9e2728f02f03bb58d47ceef54ac` |
| `execution/run_report_errata.json` | `d74057f6d331af50a72d0cdd38fe695ebfed4cc89f7ef464e9e021856c55c6c3` |
| 旧报告 `execution/run_report_v1.md` | `5f2593aac8a0f3b25d11b5d1909a39ab481afc20f9ba8504a2555d05418f6de5` |
| 原始 analysis | `b75d0fb5ae988e26a5ee8efcae7bc41fb75bd838dedf1f9582f31bccda6c5c43` |
| attempt 86-file manifest | `f96208230be683d5c955bf653a61dec476decaad0eada31d81fe9723f03d92a5` |
| task patch | `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f` |
| prepare | `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44` |
| manifest | `df6f6d7f8d6243eeb18dd26d34ff7fb1d18f508742c9ce620d4e8252a902611e` |

- delivery 的 `run_report` / `superseded_run_report` / `run_report_errata` 条目 hash
  与实际文件一致；
- 旧报告 v1 保留且 hash 与勘误前一致；
- 原始 analysis、attempt 86 文件及冻结 patch/prepare/manifest 均未改变；
- 本轮 review 只新增本文件与对应 JSON，没有改其他文件。

## 5. 结论

勘误闭合；三项文字/统计口径已修正，未引入重跑、source 变更、新 guard 或额外任务。
此前实跑结论保持：观测账本可用；质量端点不合法；真实单臂失败且未重试。
