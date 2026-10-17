# SVC-R1 revision1 准备包独立复核

日期：2026-10-23  
角色：独立 Reviewer（未参与实现）  
复核对象：SVC-R1 B1/B2/M1–M8 修正版冻结包 `output/s6/tmr_preflight/service_runtime_r1/`  
授权依据：`AGENTS.md`、`plan.md` 末节 SVC-R1 返工与 SVC-R2 执行授权  
复核证据：`output/s6/tmr_preflight/service_runtime_r1_review/`（新目录，未写入任何冻结包）

## 1. 结论

| 项 | 结果 |
| --- | --- |
| B1：真实初始 `DynamicVoxelMap` → 真实 helper → 真实 `write()` | **PASS** |
| B2：真实生产 publish 调用前后、gate-entry/call 年龄、local return/exception | **PASS** |
| M1–M8 措辞/字段/95% 复算 | **PASS** |
| 64 项 revision1 probe/source 检查 | **64/64 PASS** |
| SVC-F 生产 helper 回归 | **81/81 PASS** |
| KF-STOP 生产 call-site 回归 | **22/22 PASS** |
| 门/检测阈值、锁序、R3/R4/停止接线 | **未变** |
| 新 anchor / 完整 patch / fix patch / preflight / 负例 | **PASS** |
| 旧冻结包未被改写 | **PASS** |
| 新包 `evidence.sha256` 自洽 | **FAIL（唯一阻断）** |
| `code_contracts_ready` | **true** |
| `startup_conditions_ready` | **true** |
| `package_integrity_ready` | **false** |
| `prepare_ready` | **false** |
| `execute_ready` | **false** |
| 当前包放行真实 run | **否** |

本轮只有一项阻断：新包 `evidence.sha256` 中 `execution/freeze_stdout.json` 的证据哈希记录的是“空文件”哈希，而该文件随后被 `freeze` 命令自身的 stdout 改写。代码合同、B1/B2、64/81/22 回归、启动接线、实际 argv 与新 anchor 预检均已通过；不得因该打包顺序问题重开或否定这些已通过项。

修复方式仅为重新 `freeze`：stdout 写到包外（或先移除/移出该包内 stdout 工件），再生成 `evidence.sha256`/`manifest.json`/新 anchor。重签发后只需核对新清单与新 anchor 哈希，不再要求新的 CPU 或代码审阅。

本轮未编辑源码、`plan.md`、旧 report/旧 review 或任一冻结包；未启动 ROS、roscore、bag、CUDA/GPU、训练子进程或正式 run。

## 2. 新冻结、patch 与旧包不变性

### 2.1 新包

| 项 | SHA256 / 结果 |
| --- | --- |
| `freeze_anchor.json`（用户给定新 anchor） | `a03fd6a60fc8bfb8f9d6e2d3caa4da64e417541394762f88c63f999ca4879800` |
| `task_increment.patch`（完整 patch） | `066d91f9de54b2dc496c87c2099ef59c42c77f7e75c5e172b6eebc4aa6a8ca71` |
| `fix_increment.patch`（B1/B2/M1–M8） | `685b6e2c5476fccff8ab0739dad74d46ae4774cae2131c1e98aa147730b19305` |
| `prepare.json` | `358a3d81673a8cf66eabe69b409640f1d92116a3a8996d4c326384eabb7ad6d0` |
| `manifest.json` | `4069ace36b36acb0dd0d1746985665a57659fe7b06249b77679eae2e51a62e73` |
| anchor 内 `prepare/manifest/task_patch/frozen40` | 全部与实物一致 |
| `baseline/files + task_increment.patch` 独立重放 | **6/6 字节一致** |
| `first_version_snapshot + fix_increment.patch` 独立重放 | **4/4 字节一致** |
| 工作树 6 个交付源码 vs `source_snapshot` | **6/6 一致** |

新包 92 条内部 hash 条目中，除下述 `freeze_stdout.json` 一条外全部一致。

### 2.2 旧包未被改写

| 项 | 结果 |
| --- | --- |
| 旧 anchor | `eeee35cc9202977eff435c97ba3e025c13c65b4e7be9ada3c772ef10029e79f4`（未变） |
| 旧 `task_increment.patch` | `f9345ee24765b15901253da0dcfa5b083117f690d850cd18b1ecb2b69230de70`（未变） |
| 旧 `prepare.json` | `2018a53f64887e8d1777ecbb355e6a72b462ed350aa5dfdcfb020ae299f5a8ef`（未变） |
| 旧 `manifest.json` | `d293fb299dbe0e26e2d429cbb9c41d7d102407dc388ef07c9308121d33edeb73`（未变） |
| 旧 manifest 引用的 12 类文件 | 全部一致 |
| 旧 `evidence.sha256` / `source_snapshot.sha256` | 20/20、18/18 一致 |
| 旧包文件 mtime | 无任何文件晚于旧 freeze（14:11:33） |

**关于旧包 `source.sha256` 的第二个 FAIL：** 旧 `source.sha256` 是首版冻结时对当时工作树源码的引用，不是旧包内的 `source_snapshot`。revision1 合法修改了 `train_slam.py`、`utils/service_runtime_probe.py`、`scripts/tm_service_runtime.py`、`scripts/test_service_runtime_probe.py`，因此这 4 条旧 `source.sha256` 与当前工作树不同。旧包自身的 `source_snapshot` 仍与其 18/18 清单一致，旧 manifest/evidence/mtime 也全部通过。该差异是已注明的历史源码预期变化，**不是旧包文件被改写的证据**。

## 3. B1：真实初始 voxel 状态与严格 JSON

独立脚本 `b1_real_map_probe.py` 使用生产 `train_slam.DynamicVoxelMap` 构造真实初始状态，调用生产 `_service_probe_voxel_state` 与真实 `ServiceRuntimeProbe.write()`：

| 检查 | 结果 |
| --- | --- |
| 真实初始 `latest_observation_ts/latest_source_ts = -inf` | PASS |
| enable 后首次 `due(5.0)` 为真（首轮即会写盘） | PASS |
| `-inf` 写入为 JSON `null`，不抛 `ValueError` | PASS |
| 真实对象上的 `+inf`、`-inf`、`NaN` 均为 `null` | PASS |
| `voxel_state_unknown` 明确列出未知字段 | PASS |
| 不伪造 `0`、当前时间或“新鲜”时间 | PASS |
| 恢复有限值 `123.5/100.0` 后原样写回，不再列为 unknown | PASS |
| 观测不修改 map 的 cells/update/drop 计数 | PASS |
| probe 关闭时 `write()` 为 no-op | PASS |
| 旧 Reviewer 复现脚本 | `state: ... None`, `write ok` |

证据：`b1_real_map_probe.log`、`b1_old_repro_after_fix.log`。该验证覆盖真实初始状态、真实 helper 与真实写盘路径，不是仅用有限值假 `Map`。

## 4. B2：生产 publish 时序、含义与开销

### 4.1 生产调用点（AST + 源码）

| 检查 | 结果 |
| --- | --- |
| 生产中只有 1 个 `dynamic_voxel_pub.publish(...)` 与 1 个 `svc_runtime.observe_publish(...)` | PASS |
| `observe_publish` 在本地 publish 调用之后 | PASS（publish 行 5047，observe 行 5053） |
| observe 位于 publish 的 `try/except/finally` 的 `finally`，异常也记录 | PASS |
| `gate_sample_mono_ns = publish_mono_ns`，采样在 gate 计算之前 | PASS |
| `publish_call_mono_ns` 在 publish 前、`publish_return_mono_ns` 在 finally 内采集 | PASS |
| `publish_exception` 记录本地异常文本后原样 `raise` | PASS |
| `max_publish_age_sec` 仍取冻结的 `dynamic_voxel_frontend_max_latency_sec`（默认 0.1） | PASS |
| 观测在本地 publish 之后执行，不再推迟本地发送 | PASS |

### 4.2 年龄与本地结果

| 检查 | 结果 |
| --- | --- |
| `publish_age_sec` 是 gate 入口年龄，不随 observe/call 改写 | PASS |
| `publish_age_at_call_sec = gate_age + gate→call 实测间隔` | PASS |
| gate→call、gate→return 为逐事件可核查纳秒字段 | PASS |
| call 前年龄跨 0.1 s 时 `publish_age_at_call_over_budget=true` | PASS |
| 该标记只暴露 call-age 违规，不改变 gate reason/阈值，也不宣称发布达标 | PASS |
| 本地 `returned` 与 `exception` 分开；两者 `external_ack=false` | PASS |
| observe 自身在本地 return 之后开始 | PASS |

证据：`b2_publish_semantics.log`。报告 §4.1/§9 明确 call-age 只让预算可核查，未证明 0.1 s 可达。

### 4.3 开销

`overhead` 已包含 counter/observe 方法体、周期 `write()`（calls/ns/ns_max/us_mean/bytes_max）与 `_service_probe_voxel_state()`（含 `rate_stats()`）的 `state_build`。统计是固定键、有界计数器；`write()` 在 I/O 完成后第二次获取同一个 `RLock`，不持有其他锁。摘要明确注明本次 write 的统计在 payload 写完后才入账，因此摘要反映此前已完成的写盘（最后一次 write 成本滞后一拍），不要求递归自计时。

本机独立测量（只作量级参考，不是普遍上界）：

| 项 | 观测 |
| --- | --- |
| `observe_publish` | 2000 次，mean 6.97 µs，median 6.84 µs，max 55.96 µs |
| `_service_probe_voxel_state`（含 `rate_stats`） | 2000 次，mean 3.40 µs，median 3.37 µs，max 20.03 µs |
| `write()`，512 条事件环 | 10 次，mean 12.27 ms，max 33.67 ms，最大 473,888 bytes |

与 Coder 的 9.52 ms/10.33 ms 同量级；差异来自单机负载，不作为普遍最坏值。证据：`b2_overhead_probe.log`。

## 5. 阈值、锁序与启动差异

首版启动条件已通过，本轮只核差异：

| 检查 | 结果 |
| --- | --- |
| fix patch 只触及 4 个修正文件 | PASS |
| `ros_bridge.py`、`scene/__init__.py`、`utils/evidence_clock.py`、`utils/tmr_flow.py` 未改 | PASS |
| 3 hits / 0.5 s 窗口 / 0.01 s min dt / 0.05 s min span / 0.1 s 发布 / 0.5 s 源年龄 | 全部未变 |
| `N0/window32/reset0.1/AUXskip`、4 s stale、0.1 s LiDAR、`g=0.5`、`D=ready+139.869257` | 全部未变 |
| `commands.json`（归一化 attempt 路径后）、release plan、R3 manifest | 与首版一致 |
| `slam_cfg.json`（归一化路径后） | 与首版一致 |
| 实时 gate 未接入 `SERVICE_THRESHOLD`/`_service_gate_95` | PASS |
| probe 只有一个 `RLock`，write 在 I/O 后重入同一锁 | PASS |

新 anchor 下独立调用 `_preflight_run`（CPU、只读）：

- 18 个源码、6 个输入、5 个生成文件、fixed40、anchor 三项、argv 九类关键 flag、margin 全部通过；
- `source_count=18`、`generated_count=5`、`external_sha_verified=true`；
- 未创建 `attempts/`，未启动 master/launcher。

负例：无 `--execute`、无外部 anchor、错误 anchor 三次均在 master/launcher/attempt 之前拒绝，未创建 `attempts/`。证据：`preflight_and_negative.log`、`startup_delta_check.log`。

## 6. M1–M8

| 编号 | 复核结果 |
| --- | --- |
| M1 | `analyze.dynamic_coverage.status` 为 `local_nonempty_attempt_observed_not_external_ack` 或 `unverified_no_effective_local_nonempty_attempt`，显式 `external_ack=false`；本地非空不再写成 `verified_nonempty`。PASS |
| M2 | 仅当事件环覆盖全部 `gate_attempts` 且有限值足够时计算 median；否则写 `unavailable_tail_sample: ring holds N of M attempts`。PASS |
| M3 | 报告与 `dry_run.json` 只声称归一化索引由整体 SHA 固定、schema/`odom-full-v2`/bag hash/lookup 非空检查通过；**不再**声称 2930 条逐项核对。PASS |
| M4 | `execution/compile_check.txt` 非空（624 bytes），逐文件列 6 个文件、SHA256 与 `OK`；独立编译 6/6。PASS |
| M5 | `candidate_denominator.note` 明确 `candidate_frames` 统计每个训练选择，包含无动态 mask/depth 的 `observe_candidate(0)`，不是“有动态候选的帧”。PASS |
| M6 | `evidence_scope` 明确只是阶段存在性布尔集合，不是 recv→binding→train→cell→gate 的逐 occurrence 因果链；occurrence 级仍用 R3/R4。PASS |
| M7 | 三个负例日志时间 14:41:51–14:41:53，晚于 freeze 14:41:42，明确标为 post-freeze，且不在 `evidence.sha256` 的 31 条内。PASS |
| M8 | `analyze` 新增 `service_gate_95`，只从 R4 occurrence 复算，`uses_flow_integrity=false`、`uses_probe_subset=false`。PASS |

证据：`m1_m8_analyze_check.log`、`tests_64.log`、`compile_check.log`。

## 7. 95% 服务门复算

冻结常量：5 s warm-up、1 s deadline、0.95 阈值。实现与直接反例均通过：

| 检查 | 结果 |
| --- | --- |
| `start = ready + 5 s`；`finish = min(deadline, run_end, measurement_stop)` | PASS |
| 只纳入 `accept_train ∈ [start, finish)` 的 occurrence | PASS |
| 末秒排除按 **receive**：`receive > finish - 1 s` 排除，不按 accept | PASS |
| 有效完成必须 `optimizer_completed` + `completion_evidence='cuda_event_synchronize'` + `finite_loss=true` + `effective_gradient=true` + 完成时刻 `<= finish` | PASS |
| 明确无有效参数变化的 optimizer（生产 `changed=false` 发 `skip no_parameter_change`）不计有效完成 | PASS |
| `effective_gradient=false`、`finite_loss=false`、非 sync 证据均不计完成 | PASS |
| 成熟未完成：`final_duration_sec=None` 右删失，`known_lower_bound_sec=finish-receive` | PASS |
| 末秒排除后所有成熟未完成的已知下界必 ≥1 s，故 `timely=false` 是确定的及时失败；边界 receive=finish-1 s 下界恰为 1.0 s | PASS |
| 延迟按 receive→complete，不按 accept→complete | PASS |
| 成熟未完成留在分母，不用成功子集替代（1/2 判 fail，不是 1/1） | PASS |
| 20/21 通过、20/22 失败（阈值 95%） | PASS |
| `unknown_receive`、无 mature、缺 ready/run_end/deadline 均不判通过 | PASS |
| 只读既有 R4 occurrence，不新增事件、不引用 `flow_integrity` 全窗值或 probe 放行子集 | PASS |

证据：`service_gate_counterexamples.log`。该复算不会把“明确无有效参数变化”的 optimizer 计为有效完成；它依赖既有 verified/skip/sync 证据，未新增事件族。

## 8. 唯一阻断：新包 evidence 清单自引用

**ID：EVIDENCE-SELFREF-1（阻断冻结包完整性，不阻断代码/启动合同）**

| 项 | 值 |
| --- | --- |
| 文件 | `output/s6/tmr_preflight/service_runtime_r1/execution/freeze_stdout.json` |
| `evidence.sha256` 记录 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`（空文件） |
| 实际哈希 | `ecb47b854c20c15db321471bd6abedf643ba36495a6d9f56d8597a5f0f0c7e76` |
| 实际大小 | 8,778 bytes |
| `evidence.sha256` mtime | 14:41:42.514 |
| `freeze_stdout.json` mtime | 14:41:42.518（晚于 evidence 清单） |
| 其余 evidence 条目 | 30/31 一致 |

根因：`freeze` 的 stdout 被重定向到包内 `execution/freeze_stdout.json`。`freeze()` 在进程内调用 `_collect_hashes()` 生成 `evidence.sha256` 时，该重定向文件尚未被 shell 刷新，仍是 0 字节；进程退出后 stdout 才写入 8,778 字节，导致清单记录与实际文件不一致。这是确定性的冻结顺序/自引用问题，不是源码、输入或 anchor 被篡改。

影响：

- 新包 `evidence.sha256` 不再完整覆盖实际证据文件，交付中“31 文件证据清单”的自洽性不成立，故 `package_integrity_ready=false`。
- `manifest.json`、`prepare.json`、`task_increment.patch`、`fix_increment.patch` 与 anchor 本身均匹配；`_preflight_run` 只校验 report/delivery/docs 与源码/输入/生成文件，不读取 `evidence.sha256` 的逐条内容，因此本轮新 anchor 预检仍通过。该问题不会放宽执行条件，但包不能以当前证据清单放行。
- 旧包、旧 attempt、固定 40、原 bag、split 均未被改写。

最低修复要求：

1. 重新 `freeze`，把 stdout 写到**包外**；或将现有包内 stdout 工件移除/移出，确保冻结过程中不再改写任何被 `_collect_hashes()` 收录的文件；
2. 重新生成 `evidence.sha256`、`manifest.json` 与新 `freeze_anchor.json`；
3. 重签发后仅核对新 anchor、manifest、evidence 清单与实际文件哈希；不要求新的 CPU/代码审阅，也不得复用当前 anchor。

复现命令（只读，已执行）：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
sha256sum output/s6/tmr_preflight/service_runtime_r1/execution/freeze_stdout.json
grep 'freeze_stdout.json' output/s6/tmr_preflight/service_runtime_r1/evidence.sha256
stat -c '%y %n' output/s6/tmr_preflight/service_runtime_r1/evidence.sha256 \
  output/s6/tmr_preflight/service_runtime_r1/execution/freeze_stdout.json
```

## 9. 放行裁定

| 项 | 裁定 |
| --- | --- |
| 代码合同（B1/B2/M1–M8） | **通过** |
| 启动接线/实际 argv/阈值/锁序 | **通过** |
| 旧包不变性 | **通过** |
| 新包冻结证据自洽 | **未通过** |
| `prepare_ready` | **false**（仅因冻结清单自引用；代码准备已通过） |
| `execute_ready` | **false** |
| 当前包执行 SVC-R2 | **禁止** |

当前不得从 `service_runtime_r1/` 启动正式 run。待 Coder 重新 freeze（stdout 包外）并给出新 anchor 后，只需复核新清单与新 anchor 哈希；通过即可把 `execute_ready` 置真，不再重开 B1/B2、64/81/22 或启动接线审查。

## 10. 证据索引

目录：`output/s6/tmr_preflight/service_runtime_r1_review/`（`evidence.sha256` 覆盖 23 个文件）

| 文件 | 内容 |
| --- | --- |
| `hash_consistency.log` / `verify_hashes.py` | 新包 92 条、旧包 75 条 hash；新 anchor/patch；旧包不变性；唯一 evidence 差异 |
| `replay_check.log` / `replay_check.sh` | 完整 patch 6/6、fix patch 4/4 字节重放 |
| `b1_real_map_probe.log` / `.py` | 真实 `DynamicVoxelMap` → helper → write，`-inf/+inf/NaN` 为 null |
| `b1_old_repro_after_fix.log` | 旧 B1 复现脚本现输出 `write ok` |
| `b2_publish_semantics.log` / `.py` | 生产调用点 AST、gate-entry/call 年龄、return/exception、非外部 ACK |
| `b2_overhead_probe.log` | 真实 observe/state_build/write 开销量级 |
| `service_gate_counterexamples.log` / `b2_service_gate_counterexamples.py` | 95% 门直接反例（无参数变化、右删失、receive 口径、分母、阈值） |
| `m1_m8_analyze_check.log` / `.py` | M1/M2/M5/M6/M8 的 analyze 字段与直接反例 |
| `preflight_and_negative.log` / `.py` | 新 anchor CPU 预检（18/6/5）与三个启动前负例 |
| `startup_delta_check.log` / `.py` | 首版→revision1 启动差异、阈值/锁序不变 |
| `tests_64.log` | revision1 64/64 PASS |
| `tests_service_fix_81.log` | SVC-F 生产 helper 81/81 PASS |
| `tests_stop_callsites_22.log` | KF-STOP call-site 22/22 PASS |
| `compile_check.log` | 6 文件独立编译 6/6 |
| `env.txt` | 时间、HEAD、Python、平台、两个 anchor |

本复核新写的文件只在 `output/s6/tmr_preflight/service_runtime_r1_review/` 与 `docs/stage6/tmr_preflight/tm_service_runtime_prepare_revision1_review.{md,json}`，未进入冻结包 manifest，未改写源码、`plan.md`、旧 report/旧 review 或旧冻结包。
