# SVC-R2 正式运行报告 — service runtime（单次）

- 任务：SVC-R2（SVC-R1 冻结包的唯一一次真实运行）
- 日期：2026-10-23
- 角色：实验执行（不自审、不再做实验、不 commit/push）
- 冻结包：`output/s6/tmr_preflight/service_runtime_r1`
- 授权锚：`c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080`
- 授权依据：`output/s6/tmr_preflight/service_runtime_r1_reissue_review/review.json`
  （`execute_ready=true`、`run_allowed=true`、hash checks 91/0 fails、observed anchor == authority anchor）
- attempt：`output/s6/tmr_preflight/service_runtime_r1/attempts/attempt_20261023T073003Z`（**唯一**，无重试）
- 持久包外结果目录：`output/s6/tmr_preflight/service_runtime_result/`

## 1. 执行的命令与真实退出状态

外层命令（cwd `/home/zcyf/Project/2d-gaussian-splatting`）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_service_runtime.py run \
  --package output/s6/tmr_preflight/service_runtime_r1 \
  --execute --freeze-anchor-sha c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080
```

- stdout / stderr / exit 与起止时间原件副本保存在
  `output/s6/tmr_preflight/service_runtime_result/execution_logs/`；原始路径和 SHA256 记录见
  结果目录中的 `actual_argv.json`、`hashes.json`，持久副本校验见 `execution_logs/checks.sha256`。
- 真实退出码 = **0**（shell 超时 900 s，未触发）
- 起止：2026-10-23T07:30:02Z → 2026-10-23T07:32:39Z（约 157 s）
- `train_rc=0`、`publisher_rc=0`、runner `ok=true`；`first_failure_stops=true`、`no_retry=true`、`not_started=[]`
- stderr 仅 WARN/RuntimeWarning（856 个 `WARN`、86 个 `Warning` 词元，无 `Traceback`/`Error`）；其中
  `[dynamic_voxels] reason=no_confirmed_cells publish_age=nans source_age=nans; publishing empty clear cloud.`
  直接说明 clear 分支的年龄字段在进程内就是 NaN。
- 免费执行代理在报告生成后因 free-limit 退出；这是代理额度状态，不是正式运行的退出状态，正式运行仍为上述 `rc=0`。

内层 argv（训练、publisher）全文见 `.../attempts/attempt_20261023T073003Z/commands.json`
（sha256 `5d2a4e42ff6b1d26c45644b94db8c1e2bd0c45c27dd431a73fedd5f8107f228f`，
记于 `output/s6/tmr_preflight/service_runtime_result/actual_argv.json`），要点：
单臂 `ctl_s0`；`--tmr_time_alignment_mode recv`、`--aux_depth_unknown_policy skip`、
`--tmr_submit_ledger --tmr_stop_gate --tmr_stop_margin_sec 0.5`、
`--service_runtime_probe_dir .../ctl_s0/service_runtime`、`--tmr_terminal_eval_*` 指向冻结 fixed-40。

publisher 握手：`handshake.ok=true`，`phase=complete`，`published_total=11718` ==
`expected_published_total=11718`，`released=true`，`failure=null`。这是**数据发布侧**握手，
不是动态服务订阅方 ACK。

## 2. 服务门结果（冻结 5 s 暖机 / 1 s / 95%，仅用 R4 occurrence）

来源：`analyze` 重算的 `service_gate_95`（`uses_flow_integrity=false`、`uses_probe_subset=false`）。

| 项 | 值 |
| --- | --- |
| 窗口 | `[ready+5s, finish)`，`ready=197306814811848`，`deadline=197446684068583` |
| 目标时长 | 139.869257 s |
| `finish` | `197446266026365`，即截止前 **0.418 s**（`measurement_stop`）；`window_complete=false`，实际窗 134.451 s |
| 窗内 `accepted_train` | 339（R4 全量 accept_train 353，暖机前 14 个被排除） |
| 成熟 | 337（末秒按 receive 排除 2；`unknown_receive=0`） |
| 及时 | **6** |
| 比值 | **0.017804（6/337 = 1.7804%）** |
| gate | **false / fail** |
| 成熟未完成 | 215（最终耗时右删失；已知下界 min 1.177 s、median 84.401 s，按及时失败计） |
| 已完成 | 122（其中 116 > 1 s；min 0.398 s / median 2.845 s / max 10.341 s） |

判定：**95% 服务门失败**，且不是"全窗旧 aggregate"或"gate 放行子集"得到的结论；
未完成项没有用结尾时间填充，最终耗时保持右删失。`finish` 早于 deadline 0.418 s 是 stop gate
0.5 s margin 的真实行为，已如实记录，未把缺失的 0.418 s 当作通过或补测。

## 3. 停止 gate（所有 kind）

来源：`ctl_s0/model/stop_gate/stop_gate.jsonl`（2943 行）+ `stop_gate.json`。

| kind | started | completed | rejected | completed 耗时 p50 / max |
| --- | --- | --- | --- | --- |
| `pointcloud_bootstrap` | 1 | 1 | 0 | 179.31 / 179.31 ms |
| `pointcloud_extend` | 497 | 497 | 0 | 40.35 / 182.53 ms |
| `voxel_update` | 483 | 483 | 1 | 0.07 / 2.40 ms |
| `optimizer_step` | 483 | 483 | 1 | 29.43 / 101.17 ms |
| `sh_degree` | 1 | 1 | 0 | 0.18 / 0.18 ms |
| `densify_and_prune` | 3 | 3 | 0 | 17.55 / 38.28 ms |
| 合计（工作项） | 1468 | 1468 | 2 | — |

- `completion_after_c=true`：**0**；`completion_after_d=true`：**0**；`error`：**0**；`success=false`：**0**。
- 唯一拒绝原因：`stop_gate_draining`（1×`voxel_update`、1×`optimizer_step`）。
- 状态机：`DRAINING` 进入于 deadline−493 ms；drain 等待 **407.88 ms**；
  `drain_wait_complete` 事件位于 deadline **+0.49 ms**，`CLOSED` 位于 deadline **+2.19 ms**
  （属于状态/收尾记账，不是 C 类工作完成；工作项的完成全部在截止前）。
- 最后一个完成的工作项：`pointcloud_extend`，位于 deadline−**595.11 ms**。

## 4. R3 / R4 阶段计数与 clear 原因

R4 共 45499 行。按 topic 的消息级计数：

| topic | 关键阶段 |
| --- | --- |
| cloud | received 5572、enqueued 3329、drop_full 2180、dequeued 2832、cloud_outcome 2832 |
| rgb | received 2786、synced 2771、enqueued 2771、dequeued 1872 |
| odom | received 2786、synced 2771 |

训练/选择链（R4）：`selected=1475`、`optimizer_submit_request=1475`、
`optimizer_step_submitted=483`、`optimizer_step_verified=483`、
`optimizer_sync_completed=483`、`optimizer_completed=480`、`optimizer_submit_cancelled=992`、
`flush=899`；`accept_train=353`、`accept_test=60`。

`flow_integrity`（既有 R3/R4 flow，**不合并** unknown/queued/completed）：

| 类别 | 合计 | 拆分 |
| --- | --- | --- |
| `unknown_rejected` | 1538 | 全部 cloud，`reason=unknown_provenance`、`source_association_status=unknown` |
| `queued` | 497 | cloud |
| `completed` | 1381 | cloud 968 + rgb 413 |
| `queue_full_rejected` | 2180 | cloud |
| `other_rejected` | 2684 | cloud 326 + rgb 2358 |
| `in_flight` | 2771 | odom |
| `invalid_rejected` | 0 | — |

`flow_integrity.status=partial`、`conservation_residual=0`、`errors=[]`；
`source_to_receive_status=unknown`，即 **source 发布→receive 这一段本来就没有观测**，
所以 1538 次 `unknown_provenance` 是"来源关联未知"，不能改写成"确认丢弃"。
`flow_integrity.completed=1381` 是 occurrence 记账类别（cloud 968 + rgb 413），不等同于全部已写入地图；其中 cloud 的 967 个 `pending_aggregate` 仍是聚合待完成结果。probe 的 `cloud_invalid=63` 是独立输入计数；它与 flow 分类中的 `invalid_rejected=0` 口径不同，不能合并或互相替代。

拒绝/clear 原因分布：

- cloud_outcome：`unknown_provenance` 1538、`pending_aggregate` 967、`loss_gate` 218、
  `tiny` 104、`stop_gate_draining` 4、`bootstrap` 1。
- policy_reject：`low_motion` 1456、`stop_gate_draining` 3。
- train skip：`unknown_or_future_auxiliary_depth` 991（`auxiliary_status=unknown`）、
  `no_parameter_change` 3。
- R3（1979 行）：`pointcloud_extend` 497、`densify_and_prune` 3、`pointcloud_bootstrap` 1；
  `map_write_rejection_count=0`、`map_mutation_after_deadline=false`、`map_epoch=989`、
  `n_gaussians=32940`。
- map write（500 行）：full window p50 40.12 ms / p95 55.70 ms / max 182.32 ms；
  last20events p50 45.45 ms；last20s p50 44.86 ms。

## 5. 动态有效覆盖、pre-gate 年龄、call 年龄与 call-over-budget

probe counters（`ctl_s0/service_runtime/summary.json`）：

- `cloud_recv=5572`、`cloud_enqueued=3329`、`cloud_drop_full=2180`、`cloud_invalid=63`
- `lidar_bind_attempt=1870`、`lidar_bind_ok=1870`、`error=0`、`no_match=0`
- `train_view_selected=1475`、`train_view_with_evidence=1475`
- `candidate_frames=484`（其中空 55，非空 429）、`candidate_points=58232`
- `voxel_update_calls=484`、`voxel_update_candidate_calls=429`、`voxel_update_accepted=68`
- `gate_attempts=483`、`gate_candidates=0`、`gate_qualified=0`、
  `gate_published_cells=0`、`gate_publish_nonempty=0`、`gate_clear_attempts=483`
- clear 原因：`no_confirmed_cells=483`（其余 6 类均为 0）
- 429 次非空候选调用记录为 68 accepted、360 out-of-order 拒绝和 1 次 `stop_gate_draining` 拒绝。
  最后这 1 次由 `stop_gate.jsonl` 的 `voxel_update` rejected 事件独立核实，不是用差值补算。

本地发布事件（483 条，容量 512，未截断）：

- `gate_decision=clear` 483；`local_publish_attempt=true` 483；`publish_outcome=returned` 483；
  `exception=0`；`published_cells=0` / `confirmed_cells=0` 全部为 0；`external_ack=false`。
- gate→call 延迟：median 0.302 ms、p95 3.557 ms、max 7.398 ms；
  gate→return：p95 3.566 ms、max 7.404 ms；observe：median 0.026 ms、max 0.062 ms。
  这些是**调用延迟**，不是年龄。
- `publish_age_sec` / `reference_age_sec` / `source_age_sec`：count=0，
  `unavailable_no_finite_values`（进程内打印 `publish_age=nans source_age=nans`）。
- `publish_age_at_call_over_budget`：483/483 为 **null**（不是 false）；
  因此"0 次 call 超预算"是**无观测**，不能当作满足 0.1 s 预算的证据。

**动态有效发布结论：未验证（unverified）**。`coverage.status=`
`unverified_no_effective_local_nonempty_attempt`；这是"没有确认候选、没有非空本地发布尝试，且年龄不可观测"的
**无证据**状态，**不是**发布超时。不得据此宣称动态质量通过或 AUX 获益。

**主瓶颈：unknown**。事实层面：一次确认候选都没产生（`gate_candidates=0`），同时存在
991 次 `unknown_or_future_auxiliary_depth` 跳过与 1538 次点云 provenance unknown 拒绝；
但现有计数只有 stage 持久化布尔与汇总，缺 occurrence 级的
receive→binding→train→cell→gate 连接，因此不归因为"辅助深度缺失导致零候选"之类的单因结论。
out-of-order 拒绝表明 source 时间推进与训练取用顺序存在冲突；但汇总计数不能证明逐 cell 的三次确认饥饿，
也不能证明它是零候选的唯一原因。逐 cell 证据不足，结论仍为 **unknown**。

## 6. 观测开销（含最后一次 write 的滞后边界）

| 项 | 次数 | 总量 | 均值 | 最大 |
| --- | --- | --- | --- | --- |
| counter/observe 方法体 | 19285 | 72.49 ms | 3.76 µs/call | — |
| voxel-state build（含 `rate_stats`） | 28 | 0.83 ms | 29.65 µs | 44.13 µs |
| periodic `write()` | 28 | 194.92 ms | 6.961 ms | **22.858 ms**（最大 458182 B） |

合计 ≈ **268.2 ms**，占 139.869 s 预算的 **0.192%**。

诚实边界：`write()` 的耗时是在载荷写出**之后**测量的，所以汇总只包含"在此之前已完成"的
write；**最后一次 write 自身成本可能未被计入**，且不含正在进行的 write、ROS publish 与任何
外部 receive/ACK。该滞后边界不影响上面的服务门结论（服务门只用 R4 occurrence）。

## 7. fixed-40 同快照合法性与 CSV 列合同

fixed-40（`ctl_s0/terminal_fixed40/manifest.json`）：

- `n=40`、`expected=40`、`status=valid`；denominator 固定 40，明确"never reduced for missing/score"。
- `terminal_epoch=989` == `map_epoch=989`；`terminal_digest == snapshot_digest ==`
  `1e710f78b6e60307c55c1ea815d05397bb32c16972b088c2574529d35454e7a9`；
  `map_content_digest=12a7c305…b7333`；`n_gaussians=32940`。
- 评估 `eval_started=197448952864` > `deadline=197446684068583`，耗时 0.350 s，
  `timing_semantics` 明确"post-deadline evaluation time; excluded from the 139.869257 s budget"。
- `alternatives` 仅 2 条姿态敏感性记录（4136、8224），语义"pose sensitivity only; never substitutes
  the main 40 or main pose"，未替换主 40。
- runner 侧 9 项 `terminal_fixed40.checks` 全 true（`n_40`、`identity_ok`、`terminal_digest_match`、
  `terminal_epoch_match`、`arm_watermark_ok` 等）。

CSV 列合同（逐列比对，非抽样）：

- `model/frame_lifecycle.csv` 表头 == `['run_id'] + FRAME_LIFECYCLE_FIELDS`（14 列，完全一致）；
  413 行，`run_id` 全为 `ctl_s0`，`split` train 353 / test 60，`frame_uid` 无空值。
- `model/frame_lifecycle_events.csv` 表头 == `EVENT_FIELDS`（22 列，完全一致）。

## 8. 包完整性、源码增量与 git

- 冻结锚：`freeze_anchor.json` 重新哈希 = `c2aa56ae…f100080`，与 `freeze_anchor.sha256` 一致。
- 本次授权依据同时引用冻结增量 `output/s6/tmr_preflight/service_runtime_r1/task_increment.patch`
  （SHA256 `066d91f9de54b2dc496c87c2099ef59c42c77f7e75c5e172b6eebc4aa6a8ca71`）及锚
  `c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080`。
- 冻结清单重算（只读）：`source` 18/18、`input` 6/6、`generated` 5/5、`consumed_source` 6/6、
  `docs` 2/2、`evidence` 36/36 全部命中；6 个 `.sha256` 文件自身哈希也全部命中。
  结果文件：`output/s6/tmr_preflight/service_runtime_result/package_integrity_after_run.json`。
- 实验源码增量：**0**。`source.sha256` 18/18 命中，且 18 个源文件 mtime 全部早于本次运行开始时间。
- 本次实验源码 git diff 增量为 **0**；冻结 `source.sha256` 18/18 命中且 mtime 均早于运行开始，
  授权增量仅引用上述冻结 `task_increment.patch`。仓库在任务开始前已有 dirty tree（82 files / +7044 / −3989），
  这是既有工作区基线而非本任务 diff；基线记录见
  `output/s6/tmr_preflight/service_runtime_result/git_diff_reference.txt`，不据此声称或计算本任务改动。
- 披露：现有 `analyze` 的 `pilot.analyze(attempt, out=None)` 分支写了包内
  `analysis/submit_observation.json`（24918 B）。`analysis/` 是冻结协议显式排除目录，
  锚与上述 73 条清单项均未受影响；本次要求的分析输出实际写在包外
  `output/s6/tmr_preflight/service_runtime_result/service_runtime.json`。

## 9. 结论（三分法）

**已解决（管道/结构）**：单次正式运行可执行且可取证——本地 ROS master、publisher 握手、
训练 139.869 s、R3/R4 落盘、probe、stop gate（0 C 后 / 0 D 后完成、0 错误）、
fixed-40 同快照终端评估全部一致；真实退出码 0。

**失败（服务门）**：冻结 95% 门 `fail`，6/337（1.7804%）；成熟未完成项按下界判及时失败、
最终耗时右删失；测量窗在截止前 0.418 s 停止也已如实计入。

**证据不足**：动态有效发布未验证——0 个确认候选、0 个非空发布、0 个 published cell，
pre-gate/call 年龄全为 null。这是"无证据"，不是"真超时"；主瓶颈归因仍为 **unknown**，
需要 occurrence 级连接与确认候选证据才能进一步判断。

本报告**不**宣称：动态质量通过、95% 服务通过、外部 ACK、AUX 获益、逐 occurrence 因果链成立。

## 10. 证据引用（SHA256）

| 文件 | SHA256（前 16） |
| --- | --- |
| 冻结锚 `freeze_anchor.json` | `c2aa56ae0908e8e0…` |
| `run_result.json` | `2a159d4327c93109…` |
| `ctl_s0/service_runtime/summary.json` | `7b84249b19c7be87…` |
| `ctl_s0/r4/events.sqlite3` | `16601ab37074bb0a…` |
| 包外 `service_runtime_result/service_runtime.json` | `5cd18999438d3971…` |
| `svc_runtime_formal_run.stdout.log` | 见 `service_runtime_result/execution_logs/checks.sha256` |
| `svc_runtime_formal_run.stderr.log` | 见 `service_runtime_result/execution_logs/checks.sha256` |

完整 64 位哈希与文件大小见 `output/s6/tmr_preflight/service_runtime_result/hashes.json`；交付副本哈希见
`output/s6/tmr_preflight/service_runtime_result/delivery.sha256`。
