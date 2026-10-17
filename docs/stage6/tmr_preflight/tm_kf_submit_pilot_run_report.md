# KF-OBS-R 单臂真实运行报告

日期：2026-10-22  
执行：用户明确授权后，按冻结的 KF-OBS-P 单臂执行单运行一次；未重新 prepare、未改代码/阈值/调度、未加 guard、未重采参考、未重试。

勘误版：依据 `tm_kf_submit_pilot_run_review.md` 的定点问题，仅修订本报告与
`execution/delivery.json` 的报告 hash/清单；未改原始 analysis、源码、attempt、冻结
manifest、review 文件或 plan。旧报告原样保留为
`execution/run_report_v1.md`（SHA256 `5f2593aac8a0f3b25d11b5d1909a39ab481afc20f9ba8504a2555d05418f6de5`），
可审计；本版勘误不重跑实验、不重测套件、不扩大为算法性能/guard 结论。

## 1. 执行命令与结果

实际命令（在仓库根目录）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_submit_pilot.py run --execute
```

- 唯一 attempt：`output/s6/tmr_preflight/kf_submit_pilot/attempts/attempt_20261022T123734Z`
- attempt id 对应 UTC：`2026-10-22T12:37:34Z`（本地 `20:37:34 +08:00`）
- 运行窗口约 `20:37:34` 至 `20:40:02 +08:00`（约 148 s）；之后只做只读 analyze。
- shell 进程退出码：`0`
- 结构化结果：`ok=false`，`ctl_s0.status=train_failed`，`train_rc=1`，`first_failure_stops=true`，`no_retry=true`
- 失败原因：`utils.terminal_eval.TerminalEvalError: terminal map is overrun contaminated`
- `handshake.ok=false`，`reason=missing handshake_report.json`；publisher `rc=-15`，polls `2937`。这是 runner 记录的实际包装结果，未修复、未重试。

`run` 的 shell 返回码为 0 不等于运行成功：runner 返回了结构化失败结果，训练子进程实际返回 1。本报告按实际 `ok=false`/`train_rc=1` 判定本次执行失败。

冻结入口、输入与 hash 未在执行中改变：

| 项 | SHA256 |
|---|---|
| 任务 patch | `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f` |
| `prepare.json` | `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44` |
| `manifest.json` | `df6f6d7f8d6243eeb18dd26d34ff7fb1d18f508742c9ce620d4e8252a902611e` |
| 新索引 | `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241` |

## 2. 锚点、时钟与预算

分析器读取实际 R4/R3/terminal 字段：

| 字段 | 值 |
|---|---:|
| R4 ready | `129357292798474` ns |
| R3 manifest ready | `129357292798474` ns |
| R4 deadline | `129497162055209` ns |
| R3 deadline | `129497162055209` ns |
| terminal deadline | `129497162055209` ns |
| `deadline-ready` | `139869256735` ns |
| 名义 `139.869257 s` | `139869257000` ns |
| `budget_offset_ns` | `-265` ns |
| anchor valid | `true` |

R3/R4 ready 与 R3/R4/terminal deadline 均为 0 ns 精确相等；仅预算 `deadline-ready` 对名义值保留已审的 1 ms rounding 语义，offset 为 -265 ns。该 offset 是 release-plan 浮点/取整，不改变执行截止。

`ready/ready.json` 的握手 marker（`monotonic_ns=129357327593438`）比 R4 ready 晚 `34,794,964` ns；它是独立握手日志，不是本轮共同锚点。共同锚点使用 R4/R3 的 ready 与 R4/R3/terminal 的 deadline，未用日志写入时刻反推。

terminal 实际 `target_progress_sec=139.7075481414795`，`receipt_status=complete`，`overrun_contaminated=true`，`map_mutation_after_deadline=true`。这是实际落盘值，不据此改写预算或阈值。

## 3. Optimizer submit/同步时序

分析文件：`output/s6/tmr_preflight/kf_submit_pilot/analysis/submit_observation.json`  
窗口：`[ready, deadline)`；归属按真实 `submit_monotonic_ns`；末 20 次按 submit 升序、token 字典序 tie-break；分位数为 `numpy.percentile(method='linear')`。

**文字勘误（不改原始 analysis）：** 冻结 analysis JSON 的
`statistics_semantics.full_window` 仍写成 `ready <= scope time <= deadline`，这是
文字错误；analyzer 实际实现为 `ready <= scope time < deadline`。本 run 最大 submit 为
`129496891490782`，小于 deadline `129497162055209`，**没有恰好等于 deadline 的样本**，
所以 full n=483 与上述分位数不受影响。原始 analysis JSON 保持
`b75d0fb5ae988e26a5ee8efcae7bc41fb75bd838dedf1f9582f31bccda6c5c43` 不改。

### 3.1 样本与完整性

| 项 | 数量 |
|---|---:|
| request | 1600 |
| lock acquired | 1600 |
| step submitted | 483 |
| sync completed | 483 |
| paired（有效 submit→completion） | 483 |
| cancelled | 1117 |
| rejected（`optimizer_submit_rejected`） | 0 |
| missing submit | 0 |
| missing completion | 0 |
| pending requests（未闭环） | 0 |
| optimizer drained 事件 | 1，`pending=0` |
| orphan / duplicate / negative / invalid | 0 |
| 重复 token 冲突 | 0 |

`cancelled=1117` 的 payload reason 全部为 `aux_skip`；这是本任务 AUX skip 配置下的正常取消，不按 `missing_submit` 计。R4 中没有 `optimizer_submit_rejected` 事件，因此 analyzer 的 `rejected=0`；另有 1348 条 `policy_reject`，其原因是 frame policy 的 `low_motion=1346`、`r3_common_deadline=1`、`measurement_budget_end=1`，**没有**把它们当作 optimizer submit rejection 或 proxy。另有 `sync_observation_lost=63`（receive object id reuse / ATS cache eviction），属于 frame/ATS 观测损失，不用于替代 submit/completion。

### 3.2 submit → sync completion

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms | missing | contaminated |
|---|---:|---:|---:|---:|---:|---:|---:|
| full window `[ready,deadline)` | 483 | 25.176774 | 41.656096 | 59.199387 | 100.306288 | 0 | 0 |
| last 20 s | 81 | 31.114343 | 42.667585 | 51.689838 | 52.557820 | 0 | 0 |
| last 20 events | 20 | 30.330875 | 42.667925 | 42.673087 | 42.674377 | 0 | 0 |

末 20 次 token 顺序（submit 升序）：

`iter:1565, iter:1566, iter:1567, iter:1568, iter:1572, iter:1574, iter:1575, iter:1577, iter:1578, iter:1579, iter:1580, iter:1582, iter:1586, iter:1587, iter:1590, iter:1591, iter:1592, iter:1596, iter:1598, iter:1600`

### 3.3 request → lock acquired（request-selected）

下表保留原结果。全窗 1600 和 last20s 146 是按 **request** 选出的锁请求样本；
`last20events` 的 20 条也是**按 request 时间选出的请求**，不是按真实 submit 选出的
20 个提交。483 次真实 submit 之外有 1117 次在拿到锁后以 `aux_skip` 取消，因此
request-selected 与 submit-selected 的样本和分位数不同。

| 范围（request-selected） | n | p50 ms | p95 ms | p99 ms | max ms | missing |
|---|---:|---:|---:|---:|---:|---:|
| full window | 1600 | 13.630089 | 69.042461 | 81.848840 | 183.733030 | 0 |
| last 20 s | 146 | 17.642130 | 75.863246 | 93.008684 | 95.187414 | 0 |
| last 20 events（按 request） | 20 | 18.192058 | 62.813355 | 69.149854 | 70.733979 | 0 |

为闭合预注册的“末 20 次 optimizer 按真实 submit”，下表按 **真实 submit token**
重新选取其 request→acquire；末 20 次使用 §3.2 已列出的 `iter:1565…iter:1600`
20 个 submit token，全部有对应 request/acquire。该复算与 Reviewer 独立值一致：

| 范围（submit-selected） | n | p50 ms | p95 ms | p99 ms | max ms | missing |
|---|---:|---:|---:|---:|---:|---:|
| full `[ready,deadline)` submit | 483 | 13.961946 | 71.882064 | 79.476142 | 104.560551 | 0 |
| last 20 s submit | 81 | 15.544883 | 76.049809 | 80.481644 | 84.266709 | 0 |
| last 20 submit events | 20 | 15.465338 | 67.933674 | 70.173918 | 70.733979 | 0 |

## 4. Map 写入（独立表）

`map_write_queue_depth=null`，`unknown_no_evidence`；没有把 optimizer pending 当作地图队列深度。map 按 `submit_ns`（缺则已有 `start_ns`）→ completion 单列。

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms | missing | contaminated |
|---|---:|---:|---:|---:|---:|---:|---:|
| full window | 548 | 40.947723 | 57.031675 | 63.469502 | 172.851126 | 0 | 1 |
| last 20 s | 88 | 46.812709 | 59.824812 | 64.947460 | 67.828188 | 0 | 1 |
| last 20 events | 20 | 45.957036 | 55.108975 | 62.635400 | 64.517006 | 0 | 1 |

共 549 条 map mutation 记录；full window 有 1 条跨截止污染，last20s/last20events 各 1 条污染。kinds 为 `pointcloud_extend` 与 `densify_and_prune`，未混入 optimizer submit 表。

唯一跨截止事件是 R3 `event_seq=2149`，kind `pointcloud_extend`：

- start/submit `129497122846797`，早于 deadline `129497162055209`；
- completion `129497177349062`，比 deadline 晚 **15,293,853 ns = 15.293853 ms**；
- `submitted_after_deadline=false`，`crossed_deadline=true`，
  `map_mutation_after_deadline=true`。

这是截止前已经开始的 map 写入在截止后完成，不是新的 optimizer 提交。独立检查
optimizer 的 483 个真实 submit：最大 submit 为 `129496891490782`，早于 deadline
`270,564,427 ns`；`submit_ns >= deadline` 的数量为 **0**，因此 **optimizer 截止后
新 submit=0**。terminal manifest 的 deadline 检测时刻 `129497303136051` 是检测/终止
流程，不是新 submit。该事实不扩展为算法性能、吞吐或 guard 结论。

## 5. 来源身份

来自 `ctl_s0/pair_live.jsonl` 及其 summary（实际运行落盘）：

| 项 | 值 |
|---|---:|
| pairs | 2733 |
| received RGB / odom / total | 2796 / 2795 / 5591 |
| decisions | 2733 |
| accepted | 417（train 372，test 45） |
| flushed | 968（`Provider_keep_latest`） |
| rejected | 1348 |
| pair_missing_runtime | 0 |
| runtime odom conflicts | 0 |
| evidence valid | true |
| token reuse | 34（odom 8，rgb 26） |
| odom source equivalence | `normalized_payload` 2733/2733；`source_record_unique=false` |
| rgb source status | `raw_exact` 2733/2733；unique |
| time mode | `recv` 2733/2733 |

`bag_index_sha256=233cb2b7…3241`，`bag_sha256=e2934eac…a7f1`，与冻结输入一致。所有 odom 通过 `normalized_full_odom_v2` 的 header.seq 归一化等价类匹配，不声称 raw exact 唯一；RGB 为 raw exact unique。token reuse 是按有界缓存/接收 ID 的已知语义记录，不保存原图或设备 tensor。

## 6. 观测有效性与质量端点（分别结论）

- **观测有效性：`true`。** analyzer anchor valid；483 个真实 submit 全部有同步 completion；无 missing submit/completion、无 orphan、无重复/负时长；锁与地图账本均写盘。该结论只说明提交/同步时序观测完整，不等于训练成功或质量合法。
- **质量端点合法性：`false`。** `quality_endpoint.reasons=[terminal_overrun_contaminated, missing_fixed40_manifest]`。terminal 有 `map_mutation_after_deadline=true`，且本次 attempt 未生成 `terminal_fixed40/manifest.json`；训练在 fixed-40 评估前以 `TerminalEvalError` 退出。无合法 fixed-40 质量结果，不主张任何质量/服务/guard 结论。
- 失败 attempt 完整保留；没有重跑、补后臂、重采参考或改阈值。账本即使端点失败仍只读分析，未用 proxy 补造缺失 submit/completion。

## 7. 基线、输入与执行轮 patch

执行前记录的真实 dirty 基线（不改动其他用户的工作）：

| 项 | 值 |
|---|---|
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| `git status --porcelain=v1 -z` SHA256 | `7b65ac81b44ebca552e5b26747bc7c7731e9b02834849d554be2256f47e0fd9f` |
| tracked `git diff` SHA256 | `6110b842aa3c746ad5919d942681f4b9eb600959621e79ae98ca3bd83a582859` |

执行前后 tracked `git diff` hash 相同；本轮没有源码修改。预先存在的 dirty worktree 包含其他用户改动，**未纳入**本轮交付 patch。执行轮 patch 为空：

- `output/s6/tmr_preflight/kf_submit_pilot/execution/round.patch`
- SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（空文件）

冻结输入 hash：

| 输入 | SHA256 |
|---|---|
| bag `output/s6_iso/derived_w1.bag` | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| identity split | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| fixed-40 eval manifest | `eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1` |
| fixed-40 alternatives | `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |

基线详情见 `output/s6/tmr_preflight/kf_submit_pilot/execution/baseline.json`。未 git commit/push，未改 `plan.md` 或任何 review 文件/JSON。

## 8. 交付文件

| 文件 | 说明 |
|---|---|
| `analysis/submit_observation.json` | 只读 analyze 的唯一显式输出 |
| `execution/run_stdout.log` | 实际 `run --execute` 完整 stdout/stderr |
| `execution/analyze_stdout.json` | analyze stdout |
| `execution/analyze_stderr.txt` | analyze stderr（空） |
| `execution/baseline.json` | 执行前 dirty/input/source 基线 |
| `execution/round.patch` | 本轮空源码 patch |
| `execution/attempt_files.sha256` | attempt 全部 regular file 的 SHA256 清单 |
| `execution/run_report_v1.md` | 勘误前报告原样保留，SHA256 `5f2593aa…6de5` |
| `execution/run_report_errata.json` | 本次勘误的独立复算与 hash 记录 |
| `execution/delivery.json` | 交付文件与 hash 汇总（不含自身 hash，避免自引用） |

尝试 attempt 的 `run_result.json`、`run_result_ctl_s0.json`、`commands.json`、`slam_cfg.json`、`release_plan.json`、`r3_manifest.json`、R4 SQLite、R3 manifest/events、terminal manifest、pair-live summary 均在 attempt 内保留，未改写。

本报告与交付完成后停止，交独立 Reviewer 复核；不再执行 GPU/ROS、不重试、不进入下一停止提交方案。
