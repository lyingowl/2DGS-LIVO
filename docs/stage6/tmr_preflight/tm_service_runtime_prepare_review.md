# SVC-R1 准备包独立复核

日期：2026-10-23  
角色：独立 Reviewer（未参与实现）  
审查对象：SVC-R1 冻结交付包 `output/s6/tmr_preflight/service_runtime/` 及本次 6 文件增量  
授权依据：`AGENTS.md`、`plan.md` 的 SVC-R1/R2 条与 2026-10-23 执行授权  
复核证据：`output/s6/tmr_preflight/service_runtime_review/`（新目录，未写入冻结包）

## 1. 结论

| 项 | 值 |
| --- | --- |
| 包完整性/冻结（anchor、patch、输入、manifest） | **PASS** |
| 真实运行启动条件（单臂、g、D、R3/R4、simtime、stale、LiDAR、argv） | **PASS**（dry-run/preflight 层面） |
| 6 文件增量本身可执行、观测合同完整 | **FAIL** |
| `prepare_ready` | **false** |
| `execute_ready` | **false** |
| 是否放行 SVC-R2 真实运行 | **否，阻断** |

阻断不在旧 SVC-F/STOP/fixed40 已通过部分，而在**本任务新增观测代码**：启用 probe 后，训练循环第一次 5 s 周期写盘会在一类合法生产状态（voxel map 尚未接受任何带证据更新）下抛出异常并终止训练。该状态恰是本次要诊断的“LiDAR 绑定失败/无证据”场景。另有观测时间语义/开销口径未达到本次复核要求。二者修复并重新 prepare/dry-run/freeze 后才可再次申请执行。

本轮未编辑任何源码、`plan.md` 或旧证据；未启动 ROS、roscore、bag、CUDA/GPU 或正式 run；冻结包内文件未改动。

## 2. 独立核验（不复述报告）

### 2.1 anchor 与 patch

| 核验 | 结果 | 证据 |
| --- | --- | --- |
| `freeze_anchor.json` SHA256 = `eeee35cc9202977eff435c97ba3e025c13c65b4e7be9ada3c772ef10029e79f4` | 一致 | `anchor_patch_sha.log` |
| `task_increment.patch` SHA256 = `f9345ee24765b15901253da0dcfa5b083117f690d850cd18b1ecb2b69230de70` | 一致 | `anchor_patch_sha.log` |
| 从 `baseline/files/` 独立 `git apply` 重放 | 6/6 文件字节一致 | `replay_check.log` |
| manifest 及其 docs/source/inputs/generated/consumed/evidence 共 79 条 hash | 79/79 一致 | `hash_consistency.log` |
| anchor 内 `prepare/manifest/task_patch/frozen40` 四个 hash | 全部一致 | `hash_consistency.log` |

patch 只涉及 6 个声明文件；未发现对旧包、旧 attempt、固定 40、原 bag、split 的写入。

### 2.2 source/input/argv 冻结

- `scripts/tm_service_runtime.py` 的 `_preflight_run` 对 18 个命名源码逐个与 `prepare.json.source_sha256` 比对；对 bag、fixed40、terminal manifest、pose alternatives、identity split、normalized index 逐个比对 SHA；对 `generated_files`（含 `commands.json`、`slam_cfg.json`、R3 manifest、release plan）再次比对 SHA。见 `scripts/tm_service_runtime.py:327-384`。
- **实际运行 argv 的再生成一致性**已独立验证：按 `tm_kf_e_runner.run()` 的真实顺序，在 `_service_patches` 下重新生成 attempt 的 cfg/argv，归一化 attempt 路径后与冻结 `commands.json` 的 `train.ctl_s0` **逐元素完全相同**；`slam_cfg` 仅有 9 个 attempt 路径键不同，设置项无差异。证据 `argv_regen_check.log`。这说明 `run` 不是盲目复用旧 `SOURCE_CHECKS`，也不会在运行时悄悄换一套参数。
- 新 runner 未引用旧包的 `SOURCE_CHECKS`；source hash 来源是本包 `prepare.json`。`run` 只新建 `attempts/attempt_<UTC nonce>`，首失败 `break`，无重试，且不删除旧 attempt（`scripts/tm_kf_e_runner.py:548-550, 603-605, 614`）。

### 2.3 真实启动条件

| 合同 | 核验 | 结果 |
| --- | --- | --- |
| 单臂 `ctl_s0` / 1× / 150 s 硬上限 | frozen commands 与 dry-run | 一致 |
| N0 / window32 / reset0.1 / AUX skip | `_check_threshold_contract` 解析真实 argv | 一致 |
| `t_recv` + `use_sim_time=false` | 任务本地 master 在任何 node 前 `setParam` 并回读；`ros_master.json` 固定 `use_sim_time=False` | 代码路径存在（`tm_kf_e_runner.py:411-424, 462, 564-569`）；真实 pin 未在 prepare 中执行，符合“准备不启动” |
| keyframe stale 4 s | `CameraProvider.__init__` 默认 4.0，生产构造点无 `max_keyframe_age_sec` 覆盖 | 一致（`scene/__init__.py:266`；`train_slam.py:3450-3468`） |
| LiDAR 0.1 s | `--lidar_depth_max_dt` 默认 0.1，未在 argv 覆盖 | 一致（`train_slam.py:5802`） |
| 3 hits / 0.5 s / 0.01 s / 0.05 s | threshold contract 全部匹配 | 一致 |
| `g=0.5`、`D=ready+139.869257`、目标 140 | `--tmr_stop_margin_sec 0.500000000`；release plan `(140-0.130743)/1.0` | 一致 |
| R3/R4/submit ledger | `--tmr_r3_manifest/--tmr_r4_dir/--tmr_submit_ledger/--tmr_stop_gate` 均在 argv；slam_cfg 一致 | 一致 |
| 5 s warm-up / 1 s / 95% | 既有 `tmr_flow` 口径（mature accepted-train，含未完成）；本增量未改门 | 未重开；warm-up 需运行后另算（见 M8） |

### 2.4 真实 run 的 CPU 预检（不启动）

直接调用 `_preflight_run` 并传入外部 anchor `eeee35cc…e79f4`（CPU、只读）：

- 18 个源码、6 个输入、5 个生成文件、fixed40、anchor 三项、argv 九类关键 flag、margin 全部通过；
- 返回 `source_count=18`、`generated_count=5`、`anchor.external_sha_verified=true`；
- 未创建 `attempts/`，未启动 master/launcher。

证据：`run_preflight_direct.log`。

### 2.5 负例与“无 execute 不启动”

独立重跑：

- `run` 无 `--execute`：exit 1，在读取包前拒绝；
- `run --execute` 无外部 anchor：exit 1；
- `run --execute --freeze-anchor-sha 000…`：exit 1，`freeze anchor differs from external SHA`；
- 三次均未创建 `attempts/`，未启动 master/launcher/GPU。

证据：`negative_run_without_execute.log`、`negative_run_without_anchor.log`、`negative_run_wrong_anchor.log`。

### 2.6 CPU 检查

- 新增 44 项：**44/44 PASS**（独立重跑，`tests_44.log`）。
- 6 文件 `compile()` 全部通过（`compile_check.log`；原包 `execution/compile_check.txt` 为 0 字节，只说明“无输出”，不能单独证明编译对象，故本复核重新编译）。
- 生产 helper `evaluate_publish_gate`、`flow_integrity` 被真实调用；测试没有 mock 被测生产 helper。

### 2.7 观测实现中已确认正确的部分

- 默认关闭：所有 `bump/observe_*/due/write/close` 在未 enable 时立即返回；默认路径无 summary 写入。
- 固定键空间：未知计数/原因折叠到 `other`；`maxlen=512` 环有界；`RLock` 保护；写入用 `os.replace` 原子替换。
- 分母：`gate_candidates` 是 gate 前全部 confirmed cells；`gate_qualified_candidates` 与 `gate_published_cells` 是子集；清除行保留全年龄；reason 固定 7 键。
- 生产 callsite 真实存在且顺序正确：`ros_bridge.py:583/602/627/698/704`、`scene/__init__.py:653/698/700/702`、`train_slam.py:659/4100/4102/4484/5012`。
- R3/R4 的 `unknown_rejected/queued/completed/...` 仍由 `flow_integrity` 分列，未并入 probe。
- 95% 服务口径仍来自 `utils/tmr_flow.flow_integrity` 的 `train_timely`（mature accepted-train；含未完成，`unknown_receive` 则 check=None），不是 probe 的 gate-passed/非空子集；本增量未改该口径。注意 `pilot.analyze` 本身不计算 `train_timely`，“沿用 pilot.analyze”的报告措辞不准确；且新 `analyze` 未实现 5 s warm-up 截断（需运行后按 R4 行另算）。

## 3. 阻断

### B1（致命，可复现）：probe 首次周期写盘在 `-inf` 的 voxel 状态上抛 `ValueError`

位置：

- `utils/service_runtime_probe.py:263-264`：`json.dumps(payload, ..., allow_nan=False)`；
- `utils/service_runtime_probe.py:84`：`reset()` 把 `_last_write_mono` 置 0.0，因此 enable 后第一次 `due(5.0)` 立即为真；
- `train_slam.py:5314-5315`：训练循环末尾直接 `svc_runtime.write(voxel_state=_service_probe_voxel_state(dynamic_voxel_map))`，无 try/except；
- `train_slam.py:5321` 与 `5516`：循环结束/关闭时还会再写一次；
- `train_slam.py:1596-1612`：helper 原样传入 `float(voxel_map.latest_observation_ts)` 与 `float(voxel_map.latest_source_ts)`；
- `train_slam.py:1370,1377`：真实 `DynamicVoxelMap` 的初值就是 `float('-inf')`；只有带完整证据的 `update()` 成功后才推进（`train_slam.py:1470-1479, 1503-1519`）。

因此只要第一次 probe 写盘前还没有“带证据且被接受”的 voxel 更新——例如 LiDAR 绑定失败、无 evidence、候选为空或首帧尚无动态候选——`latest_observation_ts/latest_source_ts` 仍为 `-inf`，`json.dumps(..., allow_nan=False)` 抛出：

```text
ValueError: Out of range float values are not JSON compliant: -inf
```

该异常沿 `write()` 传播到训练主循环，正式 run 会在早期（或 shutdown）终止。它不是“证据不足”，而是新增观测把原本可继续的 run 打死；也恰好会掩盖本任务要诊断的“无绑定/无新鲜证据”场景。

复现（CPU，真实 `ServiceRuntimeProbe.write` + 从 `train_slam.py` AST 提取的真实 `_service_probe_voxel_state`，使用与生产一致的 `-inf` 初值）：

```text
python output/s6/tmr_preflight/service_runtime_review/svc_review_probe_inf.py
state: {... 'latest_observation_ts': -inf, 'latest_source_ts': -inf ...}
immediately due(5.0) after enable: True
WRITE FAILED: ValueError Out of range float values are not JSON compliant: -inf
finite-state write ok
```

完整输出：`probe_inf_repro.log`。

为何 44/44 未发现：`scripts/test_service_runtime_probe.py:232` 的 voxel_state 只用有限值（`cells=3, total_updates=9, voxel_update_hz=1.5`），没有覆盖 map 初值 `-inf`/`NaN`。新增检查覆盖了计数/年龄/reason，但漏了这个真实初态。

最低修复要求：

1. 在 `_service_probe_voxel_state` 或 probe 序列化层把非有限值转为 `None`（或在写入前过滤），不得让观测因合法初态异常终止训练；
2. 增加针对 `-inf`、`+inf`、`NaN`（voxel state 与年龄）的 CPU 测试，且调用真实 `write()`；
3. 重跑 44 项与生产 helper 回归；重新 `prepare/dry-run/freeze`，生成新 anchor，再交独立复核。

### B2（阻断“0.1 s 预算可核查”）：gate 决策与真实 publish 之间的新增记录开销没有时间语义/可核查间隔

位置：

- `train_slam.py:4974` 先取 `publish_mono_ns`；
- `train_slam.py:4975-4982` gate 用该时间计算 `publish_age_sec`；
- `train_slam.py:5012-5016` 新增 `observe_publish(...)`；
- `train_slam.py:5018-5019` 才真正 `dynamic_voxel_pub.publish(...)`；
- `utils/service_runtime_probe.py:197-214` 事件环没有 `gate_mono_ns`/`publish_call_ns`/observe 前后时间戳；只有年龄数值；
- `utils/service_runtime_probe.py:116-216` 只统计计数/observe 方法体耗时；`write()`（253-266）与 `_service_probe_voxel_state()` 里的 `rate_stats()` 不在 `overhead` 内。

实测（`overhead_probe.log`；单次 CPU 负载，只作量级参考，不构成普遍上界）：

- `observe_publish` 均值约 **5.9 µs/call**（测量的是方法体；它位于 gate 取样与 publish 调用之间）；
- `write()` 在 512 条环时约 **3.8–4.0 ms/次**、约 148 KB，每 5 s 一次，且 `overhead.calls/ns` 在写入前后**不变**——新增的周期写盘与 `rate_stats` 成本未被计入；
- 因此实际发布完成年龄 = `publish_age_sec` + gate 计算 + `observe_publish` + `publish()`，而 summary/report 没有说明这一点，也没有逐事件间隔可核。

这不要求重开旧 gate 语义；问题在**本任务新增观测**：它把记录动作插在 gate 取样与 publish 之间，却只给出方法体均值，无法回答“这个事件被观测推迟了多少、0.1 s 预算是否被观测本身扭曲”。当前报告 §5.1/§7.3 仍把 `publish_age_sec` 称作“发布年龄”，未标注它是 gate 入口采样。

最低修复要求（二选一，并在报告写明）：

1. 在事件中记录 `gate_sample_mono_ns`、`observe_start_ns`、`observe_end_ns`、`publish_call_ns`（或等价的 pre/post 间隔），使每个事件的“记录开销/真实发布完成年龄”可核；并把 `write()`、`rate_stats()` 纳入开销口径（或明确列为未计并给出实测均值/最坏值）；
2. 若不改事件字段，必须明确写出：`publish_age_sec` 是 gate 前的单调采样年龄，不含 gate 计算、probe 记录与 `publish()`；给出 `observe_publish` 的实测均值与 `write` 的实测周期成本，并声明 0.1 s 预算判据使用的是哪一个时间点。不得把它表述为“真实发布完成年龄”，也不得把本地 non-empty 尝试当作外部接收 ACK。

## 4. 非阻断问题（修复 B1/B2 时一并处理或明确写入报告）

| 编号 | 问题 | 说明 |
| --- | --- | --- |
| M1 | `analyze` 的 `dynamic_coverage.status='verified_nonempty'` 仅表示本地记录了非空发布尝试 | `scripts/tm_service_runtime.py:705-706`；非外部 ACK/订阅端收到。报告应显式声明，避免与“服务已确认”混淆。 |
| M2 | 报告 §7.3 要求年龄 `min/median/max`，但 probe 只聚合 count/sum/min/max/mean，`analyze` 不算 median | 1×/140–150 s 约 140–150 次尝试，512 环足以事后算 median；应在 `analyze` 里计算，或声明 median 只能从环离线计算。 |
| M3 | 报告称 prepare/dry-run“逐项核验 2930 条归一化索引” | `tm_kf_e_submit_pilot._check_index` 实际只校验 schema、`odom-full-v2`、bag hash、lookup 非空；2930 是记录值+整体 SHA 固定，不是逐条核对。措辞应收紧。 |
| M4 | 原包 `execution/compile_check.txt` 为 0 字节 | 不能证明编译了哪 6 个文件；本复核已重编译通过（`compile_check.log`）。 |
| M5 | `candidate_frames` 统计的是每个训练选择（含无动态 mask/无深度、`observe_candidate(0)`） | 不是“有动态候选的帧”；报告应写明该分母含义，否则会高估候选覆盖。 |
| M6 | `dynamic_coverage` 只是各阶段计数是否 >0 的布尔集合 | 不是 recv→binding→train→cell→gate 的逐 occurrence 关联；不得据此宣称因果链。occurrence 级仍应使用既有 R3/R4 flow ledger。 |
| M7 | 错误 anchor 负例日志早于最终 freeze 时间（14:09 vs 14:11） | 该负例本身仍有效（全零 anchor 必拒），但报告“freeze 后复核”的表述无法由时间戳证明。 |
| M8 | 报告称 95% 服务门“沿用 pilot.analyze”，但 `pilot.analyze` 不计算 `train_timely`；新 `analyze` 通过 `flow_integrity` 给出全窗 mature accepted-train 口径，未实现 5 s warm-up | 运行后报告必须按预先冻结的 5 s warm-up/1 s/95% 从 R4 occurrence 另算；不得用 probe 的 gate-passed 或非空发布子集替代。 |

已确认**不**构成问题：默认关闭无行为改变；4 s stale 默认未被覆盖；`use_sim_time` 在任务本地 master 上先 pin 再起 node；D/g 计算正确；`run` 在 master/attempt 前拒绝无 execute/无 anchor/错 anchor；运行时 argv 与冻结 argv 一致（除 attempt 路径）；首失败停止、无自动重试、不覆盖旧 attempt；probe 不改变 gate 阈值/队列/固定 40。

## 5. 放行裁定

- 冻结包完整性：**可接受**；anchor、patch、输入、manifest 自洽，6 文件增量可重放。
- SVC-R1 准备：**未通过**。B1 是新增生产代码的可复现启动/早期崩溃路径；B2 使 0.1 s 预算的可核查语义不完整。
- SVC-R2 实跑：**禁止启动**。不得以“44/44 通过”或“空输出/成功子集”替代修复与本复核。
- 修复后必须：新源码 → 重跑 44 项 + 定点负例 → 重新 `prepare`/`dry-run`/`freeze`（新 anchor）→ 独立 Reviewer 重新复核。新一轮不得复用本包 anchor，也不得修改本包或旧 attempt。

## 6. 证据索引

目录：`output/s6/tmr_preflight/service_runtime_review/`（`evidence.sha256` 覆盖下列文件）

| 文件 | 内容 |
| --- | --- |
| `anchor_patch_sha.log` | 用户给定 anchor/patch SHA 的独立核对 |
| `replay_check.log` | baseline + patch 的 6/6 字节重放 |
| `hash_consistency.log` | 79 条 manifest/列表 hash 全一致 |
| `argv_regen_check.log` | 运行期再生成 argv 与冻结 argv 一致；cfg 仅路径差异 |
| `tests_44.log` | 44/44 PASS |
| `probe_inf_repro.log` / `svc_review_probe_inf.py` | B1 复现（真实 write + 真实 helper） |
| `overhead_probe.log` / `svc_review_overhead.py` | B2 开销实测（observe 5.9 µs、write 3.8–4.0 ms/148 KB，write 不计入 overhead） |
| `run_preflight_direct.log` | 正确 anchor 下 CPU 预检全通过（18 source/6 input/5 generated），未启动 |
| `negative_run_without_execute.log` 等 | 三个启动前负例；均未创建 `attempts/` |
| `compile_check.log` | 6 文件独立编译 |
| `env.txt` | 时间、HEAD、Python |

本复核新写的文件只在 `output/s6/tmr_preflight/service_runtime_review/` 与 `docs/stage6/tmr_preflight/tm_service_runtime_prepare_review.{md,json}`，未进入冻结包 manifest。
