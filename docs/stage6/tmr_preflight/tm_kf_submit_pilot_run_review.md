# KF-OBS-R 单臂实跑独立复核

日期：2026-10-22  
范围：只读复核 `tm_kf_submit_pilot_run_report.md`、`execution/delivery.json` 与
`attempt_20261022T123734Z` 原始 R4/R3 证据；不重审已通过项，不启动 GPU/ROS，不改
source/plan/原始 attempt/analysis/package manifest/其他 review。

## 裁决

- **观测证据可用性：`true`。** 唯一 `ctl_s0` 的 R4 账本有 483 个真实
  `submit → optimizer_sync_completed` 配对，锚点有效，无 missing/orphan/duplicate/
  negative；取消、policy reject、sync observation loss 均按原分类保留。
- **质量端点合法性：`false`。** terminal 被 `map_mutation_after_deadline=true` 污染，
  且本 attempt 没有 `terminal_fixed40/manifest.json`；训练在 fixed-40 前以
  `TerminalEvalError: terminal map is overrun contaminated` 退出。不得主张质量通过。
- **真实执行结果：失败。** 唯一 attempt、唯一 `ctl_s0`，`train_rc=1`、
  `publisher_rc=-15`、`no_retry=true`；shell 记录的 `0` 只是 wrapper 返回码，不是训练
  成功。Reviewer 未重跑。

## 1. 唯一执行、时钟与预算

### 1.1 执行与退出

| 项 | 实际值 |
|---|---|
| attempt | `attempt_20261022T123734Z`（唯一） |
| arm | `ctl_s0`（唯一） |
| attempt 文件 | 86 个，`attempt_files.sha256` 逐项核对通过 |
| shell 返回码 | `0`（`delivery.shell_exit_code`） |
| 结构化结果 | `ok=false`，`status=train_failed` |
| 训练返回码 | `train_rc=1` |
| publisher | `rc=-15`，`polls=2937` |
| handshake | `ok=false`，`missing handshake_report.json` |
| 重试/后臂 | `no_retry=true`，`first_failure_stops=true`，`not_started=[]` |
| 失败异常 | `utils.terminal_eval.TerminalEvalError: terminal map is overrun contaminated` |

因此“shell 0”不能写成运行成功；报告 §1 的口径正确。

### 1.2 时钟

`ctl_s0/model/clock_preflight.json`：

- `mode=recv`，`use_sim_time=false`，`ok=true`，`rows=1`；
- `now_minus_wall_sec=-1.621246337890625e-05`；
- `chosen_age_sec=0.19225215911865234`，`max_age_sec=4.0`；
- `header_age_sec` 约 60,235,428 s，仅作 source clock，不参与 wall 比较；
- task-local master 记录 `/use_sim_time` 在 node init 前为 false；ROS log 明确没有
  simulated time/`/clock` 订阅。

该项满足本单臂的 recv/wall-clock 预检；没有把 header 时间当 wall。

### 1.3 预算锚点

| 字段 | 值 |
|---|---:|
| R4 ready | `129357292798474` |
| R3 manifest ready | `129357292798474` |
| R4 deadline | `129497162055209` |
| R3 deadline | `129497162055209` |
| terminal deadline | `129497162055209` |
| `deadline-ready` | `139869256735` ns |
| 名义 `139.869257 s` | `139869257000` ns |
| `budget_offset_ns` | `-265` ns |
| anchor valid | `true` |

R3/R4 ready 与 R3/R4/terminal deadline 均 0 ns 相同；`-265 ns` 是 release-plan
浮点/取整，不改变预算。`ready/ready.json` 的 marker 为
`129357327593438`，晚于共同 ready `34,794,964` ns，是独立握手日志，未当作共同锚点。

## 2. R4 optimizer 与锁（原始账本独立复算）

### 2.1 事件与完整性

| 项 | 数量 |
|---|---:|
| submit request | 1600 |
| lock acquired | 1600 |
| step submitted | 483 |
| sync completed | 483 |
| paired submit → completion | 483 |
| cancelled | 1117（reason 全为 `aux_skip`） |
| optimizer `optimizer_submit_rejected` | 0 |
| missing submit / missing completion | 0 / 0 |
| pending requests | 0 |
| orphan / duplicate / negative / invalid | 0 |
| optimizer drained | 1，`pending=0` |

另有 `policy_reject=1348`，原因分拆为 `low_motion=1346`、`r3_common_deadline=1`、
`measurement_budget_end=1`；以及 `sync_observation_lost=63`（receive id reuse 33，
tap cache eviction 30）。这些不是 optimizer submit rejection，也没有被当作 missing
submit/completion 的 proxy。

### 2.2 submit → sync completion

独立复算与报告一致：

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms | missing | contaminated |
|---|---:|---:|---:|---:|---:|---:|---:|
| full `[ready,deadline)` | 483 | 25.176774 | 41.656096 | 59.199387 | 100.306288 | 0 | 0 |
| last 20 s | 81 | 31.114343 | 42.667585 | 51.689838 | 52.557820 | 0 | 0 |
| last 20 events | 20 | 30.330875 | 42.667925 | 42.673087 | 42.674377 | 0 | 0 |

末 20 个提交 token 顺序与报告 §3.2 一致，从 `iter:1565` 到 `iter:1600`。最大 submit
为 `129496891490782`，仍早于 deadline `129497162055209`；**没有截止后新 submit**。

### 2.3 锁等待归属

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---:|---:|---:|---:|---:|
| full window（request→acquire） | 1600 | 13.630089 | 69.042461 | 81.848840 | 183.733030 |
| last 20 s（request） | 146 | 17.642130 | 75.863246 | 93.008684 | 95.187414 |
| last 20 events（request） | 20 | 18.192058 | 62.813355 | 69.149854 | 70.733979 |

**1600 是 request→acquire，不是 1600 次 submit。** 只有 483 次真实 submit；
1117 次在锁后取消（`aux_skip`）。报告表头已写 request→lock，没有把 1600 误称为
优化提交；但 `last20events` 的锁行是 **按 request 时间选的 20 个请求**，不是按 submit
选的 20 个提交。若按预注册 §5 的“末 20 次 optimizer 按真实 submit”解释，锁的
last20events 应使用最后 20 个 submit token；那时独立复算为 n=20，
p50=15.465338、p95=67.933674、p99=70.173918、max=70.733979 ms，与报告的
18.192058/62.813355/69.149854 不同。预注册 §9 写的是
`lock_request_to_acquire`“同三范围，request→acquire”，语义存在歧义；报告必须明确
该行是 request-selected，不能默认为 submit-selected。

## 3. Map 写入与跨截止

R3 `map_mutation` 共 549 条：`pointcloud_extend=543`、`densify_and_prune=5`、
`pointcloud_bootstrap=1`。bootstrap 的 start 在 ready 前，full window 为 548 条。

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms | missing | contaminated |
|---|---:|---:|---:|---:|---:|---:|---:|
| full window | 548 | 40.947723 | 57.031675 | 63.469502 | 172.851126 | 0 | 1 |
| last 20 s | 88 | 46.812709 | 59.824812 | 64.947460 | 67.828188 | 0 | 1 |
| last 20 events | 20 | 45.957036 | 55.108975 | 62.635400 | 64.517006 | 0 | 1 |

唯一的跨截止事件是 R3 event 2149：

- kind `pointcloud_extend`，start/submit `129497122846797`（早于 deadline
  `129497162055209`，早 39.208 ms）；
- completion `129497177349062`，比 deadline 晚 **15,293,853 ns = 15.293853 ms**；
- `submitted_after_deadline=false`，`crossed_deadline=true`，
  `map_mutation_after_deadline=true`。

terminal manifest 的截止检测时刻为 `129497303136051`（比 deadline 晚约 141.081 ms），
这是检测/终止流程，不是新的 submit。**地图 start/submit 没有混入 optimizer submit
表**；`map_write_queue_depth=null`/`unknown_no_evidence` 保持。

## 4. 来源身份

从 `ctl_s0/pair_live.jsonl` 及其 summary 直接复算：

| 项 | 值 |
|---|---:|
| pairs | 2733 |
| received RGB / odom / total | 2796 / 2795 / 5591 |
| decisions | 2733 |
| accepted | 417（train 372，test 45） |
| flushed | 968 |
| rejected | 1348 |
| pair_missing_runtime | 0 |
| runtime odom conflicts | 0 |
| evidence valid | true |
| token reuse | 34（odom 8，rgb 26） |
| odom | `normalized_payload` 2733/2733，`source_record_unique=false` |
| rgb | `unique` 2733/2733，`source_record_unique=true` |

`bag_index_sha256` 与冻结值 `233cb2b7…` 一致。报告明确写了 odom 仅 normalized
等价、**没有**写 raw unique；RGB raw exact unique 与 odom 非唯一是分开的。

## 5. 报告/分析文字问题（不改原始证据）

1. **`statistics_semantics` 上界文字错误。** 分析 JSON 的
   `statistics_semantics.full_window` 仍写 `ready <= scope time <= deadline`，但
   analyzer 实现是 `ready <= scope time < deadline`。实际最大 submit 为
   `129496891490782 < 129497162055209`，没有恰好等于 deadline 的样本；full n=483
   及所有分位数不受影响。报告 §3 已正确写 `[ready, deadline)`；这是文字瑕疵，
   不应改写冻结 source/原始 analysis，可在报告或后续说明中定点勘误。
2. **锁 last20events 的选择键未写明。** 报告的 18.192/62.813/69.150 行是
   request-last20；若按 submit-last20 应为 15.465/67.934/70.174。需在报告口径中明确，
   避免把 request 等待和 submit 样本混读。
3. **跨截止耗时未在报告中给出具体值。** 应补充 15,293,853 ns，并明确
   optimizer 截止后新 submit=0；跨截止的是 event 2149 的 completion（start 在截止前），
   不是新的优化提交。

这三项均为报告/文字口径问题；未发现需要重跑或改原始 attempt 的数值错误。

## 6. Hash、冻结包与本轮 patch

| 项 | SHA256 |
|---|---|
| 任务 patch | `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f` |
| `prepare.json` | `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44` |
| `manifest.json` | `df6f6d7f8d6243eeb18dd26d34ff7fb1d18f508742c9ce620d4e8252a902611e` |
| analysis JSON | `b75d0fb5ae988e26a5ee8efcae7bc41fb75bd838dedf1f9582f31bccda6c5c43` |
| attempt 86-file manifest | `f96208230be683d5c955bf653a61dec476decaad0eada31d81fe9723f03d92a5` |
| `execution/delivery.json` | `0ba09d1ff297de2c492ce25484033af182d6e1a1765310f894f1f81e6084ee5c` |
| run report | `5f2593aac8a0f3b25d11b5d1909a39ab481afc20f9ba8504a2555d05418f6de5` |
| `execution/round.patch` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（空） |

- attempt 86 个 regular file 全部在 `attempt_files.sha256`，无 missing/extra，逐项 hash
  通过；
- delivery 的 25 个文件条目全部与实际文件大小/hash 一致；
- 冻结 patch/prepare/manifest 未变；旧索引/参考未覆盖；
- 本轮 `round.patch` 为空，三个 source 文件 hash 与执行前 baseline 一致；
- tracked `git diff` 仍为 `6110b842aa3c746ad5919d942681f4b9eb600959621e79ae98ca3bd83a582859`，
  没有 tracked source 修改；新增 attempt/analysis/execution/report 是本轮预期输出。

## 7. 结论

观测账本可用于诊断：483/483 个 submit 闭环、锚点 0 ns 相同、无缺失/孤立/重复/负时长；
地图污染与质量失败单独成立，不能把账本完整误写成训练或质量成功。质量端点为
`false`。唯一的处理建议是报告/分析文字定点勘误（`<=`、锁 last20events 选择键、
跨截止 15.293853 ms 与 0 个截止后新 submit）；不改原始证据、不重跑、不设新 guard、
不自动补跑。
