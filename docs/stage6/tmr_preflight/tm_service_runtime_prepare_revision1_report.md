# SVC-R1 revision1 准备报告：B1/B2 定点修复与新冻结

日期：2026-10-23  
角色：Coder / opencode  
任务：SVC-R1 准备审查 B1/B2 修复；M1–M8 报告/分析口径修正  
新包目录：`output/s6/tmr_preflight/service_runtime_r1/`  
旧冻结包：`output/s6/tmr_preflight/service_runtime/`（只读保留，未改写）  
审查输入：`docs/stage6/tmr_preflight/tm_service_runtime_prepare_review.md/json`

## 1. 结论与边界

**revision1 准备完成，未执行真实 run。** 本修订只做源码定点修复、CPU 测试、prepare/dry-run、负例与新冻结；没有启动 ROS master、roscore、bag、CUDA/GPU、训练子进程或任何正式 run，也没有 commit/push。

| 项 | 值 |
| --- | --- |
| 旧冻结包 | 原样保留；未写入、未重算、未复用其 anchor |
| 新包 | `output/s6/tmr_preflight/service_runtime_r1/` |
| 唯一臂 | 仍为 `ctl_s0`，1×，150 s 硬上限 |
| 检测/接纳/发布阈值 | 未改；仍为 3 hits / 0.5 s 窗口 / 0.01 s min dt / 0.05 s min span / 0.1 s 发布预算 / 0.5 s 源预算 |
| 截止/裕量 | `D = ready + 139.869257 s`，`g = 0.500 s` |
| R3/R4、submit ledger、StopGate、5 s warm-up/1 s/95% | 保留；口径见 §6 |
| 本包是否放行真实 run | **否**；须由独立 Reviewer 复核本修订与新 anchor 后另行裁定 |

本报告不宣称 0.1 s 预算可达、95% 服务通过、动态检测质量或非空发布覆盖；这些仍只能由后续真实运行及其独立复核回答。

## 2. 新包、首版快照与 patch

首版 6 文件在修改前已快照，未覆盖：

| 项 | SHA256 |
| --- | --- |
| `first_version_snapshot.sha256`（6 文件清单） | `d4d006af430a24e7c17e737d6e168f298e937094e23bd51f627462b6b6f06170` |
| `task_increment.patch`（原 dirty baseline → revision1，完整 patch） | `066d91f9de54b2dc496c87c2099ef59c42c77f7e75c5e172b6eebc4aa6a8ca71` |
| `fix_increment.patch`（首版 → revision1，仅修复增量） | `685b6e2c5476fccff8ab0739dad74d46ae4774cae2131c1e98aa147730b19305` |
| `replay_check.txt` | `5c8381c479318e9e1ac0954492929d5eea39bb0c58c632ad48763f61e498c48b` |

首版 6 文件与 revision1 的对应关系：

| 文件 | 首版 SHA256 | revision1 SHA256 |
| --- | --- | --- |
| `train_slam.py` | `d80dfb62f7dd86e24a57b224c294aa6defff323eb68fde3e45a444c9f23e6e58` | `2ba925f1b366027171d45510a42c184889b634a1bdce3e673d7912c687c94f08` |
| `ros_bridge.py` | `410af0ad4cf7c72cb43625bba490f4ce288d5387578528286732d627c05d8d56` | 同左（本修订未改） |
| `scene/__init__.py` | `2d0b7a5634d38b6f5e7cdf49725eef59cb7fce7ada47fd5b33e9f4021a42506b` | 同左（本修订未改） |
| `utils/service_runtime_probe.py` | `f3b92deaeef608574f9ad43e13510c0c5149bae87bd9445c58823da767c13845` | `c280683744d87c0905b26002754defda7f1c62f6809dc1e45afe8f12f688a79f` |
| `scripts/tm_service_runtime.py` | `4e8458e9b19d4aa8e4f0d614070a27f98d68205364ffc4012dcdef98d5161c8c` | `02e05c0e6b8efc1c02914400024a095a67db95524f8870262d3a0982992a42df` |
| `scripts/test_service_runtime_probe.py` | `7dcb35ee79f90810a93c0eb0671e19f40c1a9a78fc53b4d597411689332257e8` | `27113cbb8a28df02677684084ceddd1949c09a78dea8c18c48fdeee360a35eb6` |

重放验证：

- `baseline/files + task_increment.patch` 用 `git apply` 重放，6/6 文件逐字节一致；
- `first_version_snapshot + fix_increment.patch` 用 `git apply -p0` 重放，4/4 改动文件逐字节一致；
- 记录见 `replay_check.txt`。

`task_increment.patch` 是相对**原 dirty baseline** 的完整 6 文件增量，不是只含本修订；`fix_increment.patch` 只含 B1/B2/M1–M8 修复，便于独立复核。

## 3. B1 修复：非有限 voxel state 严格 JSON 安全

### 3.1 生产路径

`train_slam.py` 的真实 helper `_service_probe_voxel_state` 现在把
`latest_observation_ts`、`latest_source_ts`、`voxel_update_hz`、
`voxel_source_hz` 的非有限值（`-inf`/`+inf`/`NaN`）转为 `None`，即 JSON
`null`，不伪造 0、当前时间或“新鲜”时间。helper 可在无 ROS 的 AST/CPU
环境中独立执行（只依赖内置名和传入的 `voxel_map`）。

`utils/service_runtime_probe.py` 在序列化层再做一次有界防御：
`_json_safe()` 递归把任何非有限 float 变成 `None`；`snapshot()` 增加固定
字段 `voxel_state_unknown`，列出为 `null` 的未知字段。`write()` 仍用
`json.dumps(..., allow_nan=False)`，因此真实无绑定/无候选初态不会再抛
`ValueError`，且摘要明确标为 unknown。

### 3.2 CPU 证据

`scripts/test_service_runtime_probe.py` 新增：

- 直接 import 真实 `train_slam._service_probe_voxel_state`，用与生产一致的
  `DynamicVoxelMap` 初值 `-inf` 调用；
- 经真实 `ServiceRuntimeProbe.write()` 写盘，验证 `null` 与
  `voxel_state_unknown`；
- 覆盖后续 `+inf`、`-inf`、`NaN` 与恢复有限值；
- 额外把非有限值直接注入 sink，验证序列化层防御。

旧 Reviewer 的复现脚本 `output/s6/tmr_preflight/service_runtime_review/svc_review_probe_inf.py`
现在输出 `write ok`，日志见 `execution/b1_repro_after_fix.log`。

## 4. B2 修复：gate 采样、本地 publish call/return 与开销

### 4.1 时间语义

- `publish_age_sec` 明确为 **gate 入口采样年龄**，采样点
  `gate_sample_mono_ns = publish_mono_ns`；它不是本地 publish 完成年龄。
- 事件新增 `gate_sample_mono_ns`、`publish_call_mono_ns`、
  `publish_return_mono_ns`、`gate_to_publish_call_ns`、
  `gate_to_publish_return_ns`、`observe_start_mono_ns`、`observe_end_mono_ns`、
  `observe_ns`。
- `publish_age_at_call_sec` = `publish_age_sec + gate→call 间隔`，是 0.1 s
  预算的逐事件可核查年龄；`publish_age_at_call_over_budget` 为布尔可见标记。
  若 call 前年龄跨 0.1 s，事件与运行后分析都会显示，并按失败报告；不改变
  原 gate 阈值，也不因为 gate 通过就宣称实际预算通过。
- `publish_outcome` 区分 `attempted` / `returned` / `exception`；
  `publish_exception` 记录异常文本；`local_publish_attempt=true`，
  `external_ack=false`。本地 `publish()` 返回不是订阅端收到或外部 ACK。

生产代码把 `observe_publish` 移到本地 `dynamic_voxel_pub.publish()` 之后，
并用 `try/except/finally` 记录调用前/后时刻与异常；因此观测本身不再位于
gate 采样与本地 publish 之间，不会推迟本地发送。gate 计算仍在原位置，
阈值、候选分母、清除原因与发布内容未改。

### 4.2 开销口径

`overhead` 现在包含：

- counter/observe 方法体：`calls/ns/us_per_call`；
- 周期 `write()`：`write.calls/ns/ns_max/us_mean/bytes_max`；
- `_service_probe_voxel_state()`（含 `rate_stats()`）：`state_build.calls/ns/ns_max/us_mean`。

统计本身是固定键、有界计数器；`write()` 在 I/O 完成后第二次获取同一个
`RLock` 更新统计，不持有其他锁，未改变锁序。摘要反映的是**该次写盘之前已完成**
的写盘统计（当前这次写盘在 payload 写完后才计时），这一点写入 `overhead.scope`。

CPU 单机实测（`execution/svc_r1_overhead_probe.log`；只作量级参考，不是普遍上界）：

| 项 | 观测 |
| --- | --- |
| `observe_publish` | 2000 次，mean 7.03 µs，median 6.94 µs，max 36.86 µs |
| `_service_probe_voxel_state`（含 `rate_stats`） | 2000 次，mean 3.45 µs，median 3.42 µs，max 10.27 µs |
| `write()`，512 条事件环 | 10 次，mean 9.52 ms，max 10.33 ms，最大 473,885 bytes |
| 写入频率 | 每 5 s 一次；约 0.19% 的 5 s 周期 |

`write()` 的 payload 比首版更大（事件增加时间戳/结果字段），因此字节数与
耗时高于旧包的 148 KB/3.8–4.0 ms 量级；这是本修订的可核查成本，不是隐藏项。
不把该单机测量当作普适最坏值；也不把 `observe_publish` 的方法体耗时当作
ROS publish 或外部接收延迟。

## 5. M1–M8 报告/分析字段修正

| 编号 | 修正 |
| --- | --- |
| M1 | `analyze.dynamic_coverage.status` 改为 `local_nonempty_attempt_observed_not_external_ack` / `unverified_no_effective_local_nonempty_attempt`；显式 `external_ack=false`。非空只表示本地尝试/成功返回，不是外部 ACK。 |
| M2 | `analyze` 为每个年龄给出 `median_sec` 与 `median_status`。只有事件环覆盖全部 `gate_attempts` 且有限值数量足够时才计算 median；否则写 `unavailable_tail_sample: ring holds N of M attempts`，不拿 512 条尾样本冒充全量。 |
| M3 | 本报告与 `dry_run.json` 只声称归一化索引由整体 SHA 固定、schema/`odom-full-v2`/bag hash/lookup 非空检查通过；不再声称 2930 条逐项核对。 |
| M4 | `execution/compile_check.txt` 非空，逐文件列出 6 个文件、SHA256 与 `OK`；不再以 0 字节日志作为编译证据。 |
| M5 | `dynamic_coverage.candidate_denominator.note` 明确 `candidate_frames` 统计每个训练选择，包含无动态 mask/depth、`observe_candidate(0)` 的迭代；不是“有动态候选的帧”。 |
| M6 | `dynamic_coverage.evidence_scope` 明确只是阶段存在性布尔集合，不是 recv→binding→train→cell→gate 的逐 occurrence 因果链；occurrence 级仍用 R3/R4 ledger。 |
| M7 | 本报告不声称负例在 freeze 之后运行；负例在 freeze 后单独执行并标注为 post-freeze 证据，或明确为 pre-freeze guard。见 §7。 |
| M8 | `analyze` 新增 `service_gate_95`，只从 R4 occurrence 复算冻结的 5 s warm-up/1 s/95%，不使用 `flow_integrity` 全窗值或 probe 成功子集；口径见 §6。 |

## 6. 冻结的 95% 服务门分析口径（只冻结，不实跑）

正式运行后的报告必须按下列口径复算，代码位于
`scripts/tm_service_runtime.py::_service_gate_95`：

1. `start = ready.monotonic_ns + 5 s`（5 s warm-up）。
2. `finish = min(deadline_bound.common_deadline_ns, run_end, measurement_stop)`；
   `deadline_bound` 由 release plan 绑定，`D = ready + 139.869257 s`。
3. 只纳入 `accept_train` 落在 `[start, finish)` 的 occurrence。
4. 末秒排除按 **receive**：`rgb_received.monotonic_ns > finish - 1 s` 的
   occurrence 计为 `excluded_last_second_by_receive`，不进入 mature 分母；
   不按 `accept_train` 时间排除。
5. mature 中，完成证据必须是 `optimizer_completed` 且
   `completion_evidence='cuda_event_synchronize'`、`finite_loss=true`、
   `effective_gradient=true`、完成时刻 `<= finish`。
6. `receive→complete <= 1 s` 为 timely；成熟但未完成的 occurrence 记为
   `mature_uncompleted_right_censored`，按已知下界（`finish - receive`）判为
   **timely failure** 并进入分母；其最终耗时标为右删失，不用下界冒充最终耗时。
7. `ratio = timely / mature`；`ratio >= 0.95` 才为 `gate=true`。
   `unknown_receive`、无 mature、缺少 ready/run_end/deadline_bound 时不得判通过。

`service_accounting` 仍可调用 `flow_integrity` 分列 unknown/queued/completed
等服务类别，但**不得**用它的全窗 `train_timely` 代替上述门；也不得用
probe 的 gate-passed 或非空本地发布子集代替 R4 occurrence 分母。

## 7. CPU 验证与冻结输入

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| revision1 probe/source checks | **64/64 PASS**（首版 44 + B1/B2/M1–M8 新增 20） | `execution/test_service_runtime_probe.log` |
| SVC-F 生产 helper 回归 | **81/81 PASS** | `execution/test_tm_service_fix.log` |
| KF-STOP production call-site | **22/22 PASS**（原 22 条未减） | `execution/test_tm_kf_stop_callsites.log` |
| py_compile 6 文件 | PASS，日志非空 | `execution/compile_check.txt` |
| `prepare` | PASS | `prepare.json`、`execution/prepare_stdout.json` |
| `dry-run` | 32/32 checks true | `dry_run.json`、`execution/dry_run_stdout.json` |
| 完整 patch 重放 | 6/6 byte-identical | `replay_check.txt` |
| 修复 patch 重放 | 4/4 改动文件 byte-identical | `replay_check.txt` |
| B1 旧复现脚本 | `write ok` | `execution/b1_repro_after_fix.log` |
| 开销 | 见 §4.2 | `execution/svc_r1_overhead_probe.log` |

冻结输入（与首版相同，未换 bag/split/固定 40）：

| 输入 | SHA256 |
| --- | --- |
| 原 bag `derived_w1.bag` | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| 固定 40 manifest | `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4` |
| identity split | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| normalized bag index | `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241` |
| terminal eval manifest | `eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1` |
| pose alternatives | `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |

固定 40 身份表内部 hash 仍为
`be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`。
`prepare`/`dry-run` 继续核验路径、SHA、40/40 参考相机、schema、`odom-full-v2`、
bag hash 与 lookup 非空；2930 条索引是**整体 SHA 固定 + 记录值**，不是逐条
语义核对。

启动前负例：`run` 缺 `--execute`、缺外部 `--freeze-anchor-sha`、以及
freeze 后错误 anchor 均在任何 master/launcher/attempt 之前拒绝。负例日志在
freeze 后追加到 `execution/postfreeze_negative_*.log`，明确标注为 post-freeze
证据；它们不进入冻结 manifest 的 `evidence.sha256`。

## 8. 冻结文件与唯一运行命令

| 项 | SHA256 |
| --- | --- |
| `prepare.json` | `358a3d81673a8cf66eabe69b409640f1d92116a3a8996d4c326384eabb7ad6d0` |
| `commands.json` | `b68d53e296791b321527ee098c9ea3de09825f918bfc8126b7876cf1a685058b` |
| `dry_run.json` | `be4f85cb4edfc190e233fbacd3dc112ca89e7a9a1a2168e33399b751e933694f` |
| train argv（`ctl_s0`，规范 JSON） | `5bc85e7b29e74d76224f802fe60ca717153cdf8afcadb84c86c55cfbd0b0d457` |
| `source_snapshot.sha256` | `69435643ee2b5729b80130884d8b415e6acb293c6def2ddee753d762c5e3d5cf` |
| `task_increment.patch` | `066d91f9de54b2dc496c87c2099ef59c42c77f7e75c5e172b6eebc4aa6a8ca71` |
| `fix_increment.patch` | `685b6e2c5476fccff8ab0739dad74d46ae4774cae2131c1e98aa147730b19305` |
| `first_version_snapshot.sha256` | `d4d006af430a24e7c17e737d6e168f298e937094e23bd51f627462b6b6f06170` |

`manifest.json`、`source.sha256`、`input.sha256`、`generated.sha256`、
`consumed_source.sha256`、`evidence.sha256`、`freeze_anchor.json` 与
`freeze_anchor.sha256` 在 `freeze` 时生成；最终 anchor SHA 以
`freeze_anchor.sha256` 为准。anchor 不能写进本报告正文而不改变本报告 hash，
因此本报告不嵌入 anchor 值；freeze 后的最终 hash 清单另见
`revision1_final_hashes.md`（post-freeze，非 manifest 成员）。

唯一真实运行命令（**须独立 Reviewer 复核本修订与新 anchor 后才执行**）：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_service_runtime.py run \
  --package output/s6/tmr_preflight/service_runtime_r1 \
  --execute --freeze-anchor-sha <freeze_anchor.json 的 SHA256>
```

运行前 `_preflight_run` 会核验 18 个源码 SHA、6 个输入 SHA、固定 40、归一化
索引、临界 argv、slam_cfg、release plan、manifest/docs 与外部 anchor；任一
不符在 master 前拒绝。只创建一个新 attempt；首失败保留并停止，不重试、不调参、
不启用四臂。

运行后分析命令：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_service_runtime.py analyze \
  --attempt output/s6/tmr_preflight/service_runtime_r1/attempts/<attempt_id> \
  --out output/s6/tmr_preflight/service_runtime_r1/analysis/service_runtime.json
```

## 9. 未验证与已知边界

- 未启动 ROS/bag/CUDA/GPU/训练；`use_sim_time=false` 仍只有代码路径与 dry-run
  核对，未做真实生效验证。
- 未证明 0.1 s 预算可达；`publish_age_at_call_sec` 只让 call 前年龄可核查。
- 未证明 95% 服务通过；`service_gate_95` 只在运行后有 R4 occurrence 时才计算。
- 未证明动态检测质量或非空发布覆盖；本 bag 无人物运动对象。
- 512 条事件环只是尾样本；超过容量时年龄 median 明确不可得，不能从环外推。
- 未证明新增观测不改变训练时序；只测得本机 `observe_publish`、`write` 与
  `rate_stats` 量级，且观测已移到本地 publish 之后。
- 本轮不承担 AUX 质量收益、SOTA 方向或旧 SVC-F/STOP/fixed40 的重开。

旧包、旧 attempt、旧 review、固定 40、原 bag、split 与 `plan.md` 均未改写；
未 commit/push。
