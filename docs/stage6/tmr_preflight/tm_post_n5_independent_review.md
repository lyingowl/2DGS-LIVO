# Post-N5 独立复核（Reviewer）

日期：2026-10-22  
复核对象：`plan.md` §12.8.25、`output/s6/tmr_preflight/post_n5/delivery.md`、`increment.patch`、`baseline/files`、`tm_run_end_report.md`、`tm_kf_diagnosis_report.md`、`tm_dyn_clock_protocol.md`、`tm_dyn_method_proposal.md`、`tm_kf_candidate_prereg.md`。  
约束：未修改源码、`plan.md`、旧 review 或旧 evidence；未使用 GPU；只做本批允许的 CPU 定点反例和当前 N5 事件复算；不复审已通过的历史任务。

## 0. 裁定摘要

**本批不能整体通过。** RUN-END-A 的正常收尾路径、RUN-END-B 的 Provider 写点、KF-D 的数值结论、KF-E 的 hash/冻结规则、DYN-C 的核心协议可以通过；但以下五项必须先修：

| 编号 | 阻断项 | 阻断范围 | 当前证据 |
|---|---|---|---|
| **B1** | RUN-END-B 训练循环：拒绝 token 仍执行 body；`map_write_allowed()` 到 `begin_map_mutation()` 之间存在 TOCTOU | 阻断 RUN-END-B 验收；阻断任何使用该修复的 GPU 运行 | `review/run_end_b_rejected_token_body.json`：body 执行、`_map_mutations=0`、terminal `map_mutation_after_deadline=false` |
| **B2** | KF-E 当前不可执行：候选 flag 未实现、无评测 render 命令、terminal 无持久化地图快照、40 张中 N5 仅归档 7/9 | 阻断 KF-E GPU 运行授权 | `review/kf_e_asset_check.json` |
| **B3** | KF-E “unknown 去深度继续 RGB”未列出并隔离全部深度消费者，也没有 CPU 反例 | 阻断 KF-E 候选实现/CPU 验收 | `tm_kf_candidate_prereg.md` §1.3；`train_slam.py` 3793/3828/3901/3940/4047 |
| **B4** | KF-D 重复 header 修法写入了“重打时间戳”和“顺序一对一匹配”，违反“不改数据/不猜序列” | 阻断该来源身份修法后续任务派发 | `tm_kf_diagnosis_report.md` §3.3 |
| **B5** | DYN-M 缺少 plan 要求的“静止判据/滞回参数需调研”和“暂静入图后复动历史伪影风险单列” | 阻断 DYN-M 文档验收 | `tm_dyn_method_proposal.md`；`plan.md` 4158 |

**已通过**：增量 patch 对 dirty 基线字节一致；RUN-END-A 正常路径 CPU 6/6；RUN-END-B Provider 四个写点拒绝 token 后不执行写；KF-D 分母/主分类/服务窗/逐次配对；KF-E 清单/hash/split/bag 复算；DYN-C 核心字段与三门限分离。

**明确不做的裁定**：不宣称 SIGSEGV 根因；不重跑 N5；不把 KF-E 当作“条件已满足”；不因 KF-D 聚合次数推断 N5 调度普遍无效；不把 DYN-M 的 `N/A：无样本` 记作通过。

---

## 1. 复核方法与证据

- 把 `baseline/files/` 复制到 `/tmp/opencode` 临时目录，`patch -p1 < increment.patch`，再把 13 个文件与 `sha256_task_files.txt` 对比。结果 13/13 一致，`PATCH_APPLIES_DELIVERY_HASH_IDENTICAL=1`。证据：`review/patch_apply_check.log`。复核开始时也与当时工作树一致；随后工作树被并发修改，见 §2 注。
- 复核开始时（并发编辑前）运行 `CUDA_VISIBLE_DEVICES="" python scripts/test_run_end.py`：6/6 pass；运行 `scripts/test_tmr_v2.py --out /tmp/opencode/...`：21/22，唯一 error 是既有 `.cuda()` 在无 GPU 环境下失败，与本批无关。
- 复核开始时重新运行 `scripts/tm_kf_d_diagnose.py` 和 `scripts/tm_kf_e_freeze.py`，输出与交付的 `analysis/kf_d.json`、`kf_e/frozen_test40.json` 均字节一致（两脚本读取固定输入，不受后续源码编辑影响）。
- 写了两个本批 CPU 检查：`review/run_end_a_owner_check.py`（交付源码所有权）和 `review/run_end_b_rejected_token_body.py`（拒绝 token body）；仅读交付 artifact/当前树，不写源码。
- 对当前 N5 正式 attempt 做只读复算：逐 occurrence 配对、inputs 状态、provenance sidecar、publisher 索引、terminal 归档相机。
- 所有交付文件 SHA256 与 `sha256_task_files.txt` 一致；`baseline/worktree.patch`、`baseline/sha256_dirty.txt` 的 hash 也与 delivery 一致。

证据索引：`output/s6/tmr_preflight/post_n5/review/README.md`。

---

## 2. 增量 patch 与基线

**通过。**

| 检查 | 结果 |
|---|---|
| `baseline/files` + `increment.patch` → 13 个交付文件 | 13/13 与 `sha256_task_files.txt` 一致 |
| patch SHA256 | `8e58dd4b6865f306d4ddd7a94bc087d8e74124bfe46127c37d71b4a3b888cd94`，与 delivery 一致 |
| baseline `worktree.patch` / `sha256_dirty.txt` | `de18db54…` / `5365a9dc…`，与 delivery 一致 |
| dirty/untracked 路径数 | 478，与 delivery 一致 |
| 交付文件 hash | `sha256_task_files.txt` 全部通过 |
| KF-D / KF-E 脚本复跑 | 输出字节一致（对交付脚本） |
| 仅本批改动 | patch 不包含工作树原有 dirty 修改；临时基线应用后逐字节一致 |

**注（复核期间的工作树变化）**：复核开始时（约 11:15），`baseline/files + increment.patch` 也与当时的当前工作树 13/13 一致。11:18–11:19 期间 `scene/__init__.py` 和 `train_slam.py` 被并发修改（当前 hash 已不等于 delivery 的 `8dfc4e…` / `8c53f2…`）。本复核的源码裁定以 `baseline/files + increment.patch`（交付 artifact）为准；上面的 patch 检查直接对比 `sha256_task_files.txt`，不依赖当前工作树。

未发现 patch 混入旧证据或把 `output/` 大数据复制进基线。`baseline/files` 只含 5 个源码文件，新增脚本/文档作为 patch 新文件验证，合理。

---

## 3. RUN-END-A：关闭次序与迟到回调

### 3.1 已通过的部分

- `ros_bridge.py` 的 callback admission gate：`_enter_callback` / `_leave_callback` / `_run_callback`；gate 关闭后 `_flow_receive` / `sync_callback` / `pc_callback` 直接返回，只累计 `late_callbacks`，不触碰 flow/reader/queue。
- `stop_accepting()` 先置 `_accepting_callbacks=False`、再 `unregister()`，然后用 `Condition` 等 `_callbacks_active==0`；等待时不持有 flow/reader 锁。超时抛 `ShutdownIncomplete`。
- `FlowLedger.close()` 顺序执行时幂等；close 后 `event()` 只记录 rejected，不写 sqlite；`events.jsonl` 不含 late event。CPU 测试覆盖。
- `CameraProvider.stop_ingest` / `PointCloudProvider.stop_ingest` 用 set stop event + join；线程仍存活时抛 `ShutdownIncomplete`，调用方不关闭 ledger。
- 正常主循环结束路径确实按“先 `bridge.stop_accepting` → 两个 Provider `stop_ingest` → `measurement_stop` → terminal capture → 资源 close”执行；`_shutdown_incomplete` 时记录事件并 `raise RuntimeError`，进程非零退出，不关闭 R3/R4 ledger。runner 以 `train_rc != 0` 停止后臂，超时是可靠失败。
- 嵌套回调计数正确：`_run_callback` 可重入，`_callbacks_active` 逐层加减；`stop_accepting` 不持有回调所需的 `_flow_lock`，未发现死锁。

### 3.2 已复核但不成立：启动早退路径的共享 R3 所有权

我最初怀疑 `train_slam.py:3049/3061` 的启动超时早退会让 `camera_provider.shutdown()` 先关闭共享 R3 probe、而 cloud 线程尚未 `stop_ingest`。逐行核对交付源码后，这个怀疑不成立：

- `CameraProvider._probe` 是 `frame_identity_probe`，不是 R3 probe；R3 probe 存在 `self._r3_probe`（`scene/__init__.py:303/305`）。
- 交付版 `CameraProvider.shutdown()` 关闭的是 `self._probe`（frame identity）和 `self._history`，没有 `self._r3_probe.close()`。
- 两个早退路径的顺序都是 `camera_provider.shutdown(); point_provider.shutdown()`，然后才 `r3_probe.close(); frame_lifecycle.close()`（`train_slam.py:3049/3053`、`3061/3065`）。因此 R3 probe 在两个 Provider 都 `stop_ingest` 之后才关闭。

证据：`review/run_end_a_owner_check.py` / `.json`（从 `baseline/files + increment.patch` 读取交付源码，不依赖当前工作树的后续编辑）。结论：**早退路径没有共享 R3 closed-writer 缺陷，B2 不成立。** 唯一残留是这些早退路径没有调用 `bridge.stop_accepting()`，late callbacks 仍可写 `r4_flow`/队列直到进程退出；由于 `r4_flow` 未关闭，这不是已证实的 closed-DB 缺陷，列为非阻断 N1。

### 3.3 非阻断建议

- **N1**：两处启动超时早退（`train_slam.py:3049/3061`）没有调用 `bridge.stop_accepting()`；late callbacks 仍可写 `r4_flow`/队列直到进程退出。因为 `r4_flow` 未关闭，这不是已证实的 closed-DB 缺陷；但为与正常收尾一致，建议早退也先 `stop_accepting` 再停 Provider。
- **N2**：`_shutdown_incomplete` 路径当前在第一个 Provider `stop_ingest` 失败后就跳出 `for`，第二个 Provider 不会尝试停止。建议两个都尝试并聚合错误，便于诊断。
- **N3**：`FlowLedger.close()` 的顺序幂等通过，但两个线程同时 close 时，后到者可能在 `_close_result` 尚未赋值时拿到 `None`（用延迟 `assess` 的 CPU 构造可复现）。建议加 `_close_lock` 或写明“只允许单线程 close”；当前训练路径单线程，非阻断。
- **N4**：正常路径实际顺序是 `camera_provider.shutdown()`（关 frame-identity/history）→ `point_provider.shutdown()` → `r4_flow.close()` → `r3_probe.close()` → `frame_lifecycle.close()`。报告第 6 步把 R3 close 与 R4 close 并列表述，建议按实际顺序写清；`FlowLedger.close()` 的 `_writers_active` 检查在 RLock 下几乎不可达，建议注释真实语义。

---

## 4. RUN-END-B：截止地图写入契约

### 4.1 已通过的部分

`PointCloudProvider` 的四个写点都在进入实际写前检查 token：

- `scene/__init__.py:1170` locked bootstrap；
- `scene/__init__.py:1217` locked extend；
- `scene/__init__.py:1253` lockfree bootstrap；
- `scene/__init__.py:1351` lockfree extend。

拒绝时 `emit(cloud_outcome, reason='map_write_rejected_after_deadline')` 并直接返回；CPU `case_provider_rejects_post_deadline_write` 在绕过前置 `_measurement_closed()` 后仍能证明 bootstrap/extend 未发生。Provider 路径的 token 检查是在 `map_lock` 内、与 terminal capture 同一把锁，截止前已提交的写仍会在 `end_map_mutation` 标 `crossed_deadline/map_mutation_after_deadline`，不假通过。

### 4.2 阻断 B1：训练循环的拒绝 token 仍执行 body

以下按交付 artifact（`baseline/files + increment.patch`）的 `train_slam.py` 描述；复核期间工作树有并发编辑，见 §2 注。三个主写点是这个形状：

```python
if (r3_probe is None or r3_probe.map_write_allowed()):
    ...
    with r3_probe.map_mutation('densify_and_prune') as token:  # 但未使用 token
        gaussians.densify_and_prune(...)
```

对应位置：

- `train_slam.py:4160/4169` densify；
- `train_slam.py:4193/4195` opacity reset；
- `train_slam.py:4290/4302` dynamic prune。

`map_write_allowed()` 和 `begin_map_mutation()` 是两次独立的时间检查。若截止时间落在两者之间：

1. 外层 gate 返回 `True`；
2. `begin_map_mutation()` 看到 `submit_ns >= deadline`，返回 `allowed=False` 的 token；
3. `map_mutation()` 仍然 `yield token`，body 照常执行；
4. `finally` 只对 `allowed=True` 调 `end_map_mutation()`，所以这次实际地图写既不进 `_map_mutations`，也不置 `_map_mutation_after_deadline`。

CPU 反例 `review/run_end_b_rejected_token_body.py` 用真实 `R3Probe` 确定性复现（先让外层 gate 看到截止前，再把 deadline 调到过去，再进入 `map_mutation`）：

```json
{
  "outer_map_write_allowed": true,
  "token_allowed": false,
  "body_executed": true,
  "map_mutation_records": 0,
  "map_write_rejection_records": 1,
  "terminal_map_mutation_after_deadline": false
}
```

这与 RUN-END-B 的目标“禁止截止后新提交、跨截止不假通过、可审计地拒绝污染”直接冲突：写入发生了，但 terminal 仍可声称没有跨截止 mutation。现有 `case_map_write_contract` 只测了 `with map_mutation(...) as token` 的 token 值，没有测“拒绝 token 后调用方是否跳过 body”，所以 6/6 通过并不能覆盖这个缺陷。

**最小修法（B1）**

在三个训练循环写点绑定 token 并显式跳过 body，例如：

```python
with _mutation_scope as _token:
    if _token is not None and not _token.get('allowed', True):
        emit(... reason='map_write_rejected_after_deadline')
        _skip_mutation = True
    else:
        <原 body>
```

或者把 body 移进一个 `if`/helper，确保 `allowed=False` 时 `densify_and_prune` / `reset_opacity` / dynamic prune 都不执行。不要在 `finally` 里才判断；必须在写之前判断。

同时建议把 `map_mutation` 的契约写清楚：**调用方必须检查 token.allowed；Provider 已遵守，训练循环尚未遵守。** 更稳妥的做法是让 `map_mutation` 在拒绝时抛 `MapWriteRejected`，或让 context manager 直接不 yield 可写 token；但最小改动是三个写点加 token 检查。

CPU 验收新增：

- 外层 gate 通过、`begin` 时已过截止 → body 必须不执行；
- 若 body 执行，`end_map_mutation` 必须记录 crossing/contamination，不能静默；
- terminal 的 `map_mutation_after_deadline` 必须与真实写一致；
- 保留现有“截止前提交、跨截止完成仍污染”的测试。

### 4.3 非阻断建议

- **N5**：locked extend 在 token 检查前已经把 `_pending_pcd_list` 清空、`_pending_total=0`；拒绝时直接返回会丢掉该批 pending。截止后丢点可以接受，但建议保留 pending 或至少 emit 一个 `pending_discarded_after_deadline` 审计字段。
- **N6**：`map_write_allowed()` 只检查 `common_deadline_ns`，不检查 `hard_limit_ns` / `frozen`。当前 plan 只要求共同截止，非阻断；但注释应明确“hard limit 由外层 loop 负责”。
- **N7**：`map_mutation` 的 `finally` 在 `allowed=False` 时不会 `torch.cuda.synchronize()`；若未来有人在拒绝 token 上误执行 CUDA 写，会缺少同步。B1 修好后此问题自然消失。

---

## 5. KF-D：零完成诊断

### 5.1 已通过

复跑 `scripts/tm_kf_d_diagnose.py`，`analysis/kf_d.json` 字节一致；独立复算结果与报告一致：

| 臂 | lifecycle train | accept_train | 零完成 | A | B | C | U | 服务窗 accept |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ctl_s0 | 371 | 371 | 254 | 5 | 248 | 1 | 0 | 354 |
| n5_s0 | 378 | 378 | 259 | 5 | 254 | 0 | 0 | 361 |

- 每臂 `A+B+C+U == 零完成`；脚本内有守恒断言。
- A 类 5 帧/臂，`entry_iter` 都在尾段，`exit_state=in_window_at_end`，`n_selections=0`，支持“机会不足”而不是“确定调度遗漏”。
- C 类仅 ctl_s0 uid 423，`n_selections=1`、仍在窗、selected 后无 skip/completion；“未终结”判断正确。
- B 类 skip 原因全部为 `unknown_or_future_auxiliary_depth`（1612 / 1479）。
- inputs 中 cloud 只有 `admitted` / `unknown`，unknown 全部 `missing bag record provenance`；没有 `future` / `pending` / `discarded`。

### 5.2 逐次 selected→skip 配对（独立复算）

报告和脚本的 B 条件只看“每个 occurrence 的 selected 次数 == skip 次数”。这不够，因为计数相等不能排除“selected, selected, skip, skip”这种顺序错配。我用当前 N5 事件重新按 occurrence 顺序配对，要求每个 `selected` 在同 occurrence 内被下一个 `skip` 或 `optimizer_completed` 关闭，且没有 orphan skip：

| 臂 | count-only B | 逐次配对通过 | 配错 | orphan skip | A 类 lifecycle `n_selections>0` |
|---|---:|---:|---:|---:|---:|
| ctl_s0 | 248 | **248** | 0 | 0 | 0 |
| n5_s0 | 254 | **254** | 0 | 0 | 0 |

因此，**当前 attempt 的 B 结论成立**：248/248、254/254 都有逐次配对，不是仅次数相等。证据：`review/kf_d_pairing_recompute.json`。

但交付脚本本身仍只做计数相等；建议把上述配对逻辑写进 `scripts/tm_kf_d_diagnose.py`，否则未来数据出现顺序错配时会误判 B。这是非阻断的脚本硬化项（见 N8）。

### 5.3 当前事件支持的因果强度

可以把结论分成两层：

**直接支持（逐 occurrence）**

- 每个 B 帧的 occurrence 都有 `selected → skip`，skip reason 是 `unknown_or_future_auxiliary_depth`；
- 当前 attempt 的 cloud inputs 没有 `future` / `pending` / `discarded`，只有 `unknown`；
- 因此在这些 B occurrence 上，辅助深度门控看到的是 `unknown`，不是 `future`。

**机制级支持（不是逐记录证明）**

- 所有 cloud unknown 的 reason 是 `missing bag record provenance`；
- sidecar 中 `/cloud_registered` 有 5859 条记录、4113 个唯一 header、1432 个重复组、3178 条在重复组内；
- `BagRecordProvenanceReader._next_by_header()` 遇到同 header 多条未消费记录时 fail-closed 返回 `None`，代码合同与“duplicate header → provenance None”一致。

**当前数据不能直接证明**

- 具体是哪一个 cloud record 给该帧提供了 `lidar_input_provenance`；
- 该帧的 `None` 是“重复 header”还是“记录尚未可见（gap）”；
- `BagRecordProvenanceReader` 的 `duplicate_header_count` / `gap_count` / `header_missing_count` 没有落盘；`handshake_report.json` 的 `bag_provenance_summary` 只有 `run_id/bag_sha256/file`，没有 reader summary。

所以报告的措辞“主因是执行条件，不是覆盖选帧”是**机制级强支持**，不是逐帧因果证明。报告已经写了“逐帧 provenance 未直接记录”，这个边界应保留。最小补记接点：在 skip 事件中记录 `lidar_input_provenance` 的 status/reason，并在 run end 落盘 `BagRecordProvenanceReader.summary()`；不要为此新建平台或重跑 N5。

### 5.4 阻断 B4：重复 header 修法措辞违反“不改数据/不猜序列”

`tm_kf_diagnosis_report.md` §3.3 的“可执行修法（待冻结）”写了：

> 发布侧为每条记录写入唯一 `bag_record_index` / 消息 token，并让接收侧从消息或 sidecar 顺序一对一匹配；或在发布前对重复 header 的记录做显式去重/重打时间戳。

这里有两个问题：

1. **“重打时间戳”改数据**：直接修改 bag payload 的 header stamp，违反“不能改数据”。
2. **“sidecar 顺序一对一匹配”是猜序列**：按发布/接收顺序匹配在 ROS 丢消息、队列丢弃、重放倍速时会错位；这正是当前 reader 拒绝“first match / 顺序偏移”的原因。

`bag_record_index` 已经在 sidecar 里（`utils/tmr_handshake.py` 的 `BagRecordProvenanceWriter`），问题不是没有唯一索引，而是接收消息无法在不改数据的情况下携带它。当前报告把“顺序匹配”写成可执行修法，会让后续实现者做 fail-open 的顺序猜测。

**最小修法（B4）**

将 §3.3 改成：

- 保留 fail-closed；重复 header 继续保持 `unknown`，不按第一个匹配、不按顺序偏移。
- 若要做来源身份修复，只能在**不修改 bag 数据/时间戳**的前提下增加可观测的唯一 token，并在接收侧做“token 不匹配即 unknown”的 fail-closed 关联；这需要单独的发布/订阅契约设计。
- 在该契约冻结前，明确写“来源身份修法仍需设计”，不要列出“重打时间戳”或“顺序一对一匹配”作为可执行选项。
- 补记 reader summary 和逐帧 provenance reason（见 5.3），先把“重复 header vs gap”分开，再决定是否需要 token。

### 5.5 非阻断建议

- **N8**：`scripts/tm_kf_d_diagnose.py` 的 B 条件改为逐次配对；A 类增加 `lifecycle n_selections==0` 一致性检查，否则 lifecycle 有选择记录但事件缺失时应进 U。当前数据两类都通过，但脚本本身不够严格。
- **N9**：`skip_reasons` 统计的是“所有零完成帧中被选择 occurrence 的 skip”，不只是 B 类；输出字段名或报告表头应写清作用域。
- **N10**：报告说 “`bag_provenance.jsonl`（两臂内容相同）”。实际两个文件 SHA256 不同（`410329…` vs `87777a…`）、大小不同；除 `run_id` 外 11718 条记录逐条相同。建议改成“除 run_id 外记录一致”，避免“文件相同”的误读。

---

## 6. KF-E：稳定评测身份与候选预注册

### 6.1 已通过

- `frozen_test40.json` 的 `identity_list_sha256`、`manifest_sha256` 都能从文件内容重算并通过；`source_split_sha256` 与当前 `identity_split.json` 一致。
- 冻结规则可复跑，输出与交付文件字节一致：domain 368、frozen 40、10 层每层 4 张、40 个唯一 `image_md5`。
- 40 张全部在 split 中，全部 `split=test`、`eligible=true`、`ambiguous=false`、`0 <= bag_progress_sec < 140`；最大源进度 `138.137329 s < 139.828231 s`（seed0 两臂水位）。
- `output/s6_iso/derived_w1.bag` 存在，SHA256 `e2934eac…` 与 split/frozen 声明一致。
- N5 publisher 的 `handshake_report.json` 显示 40 个 `record_index` 全部在 `published_indices` 中（两臂各 40/40）。

### 6.2 阻断 B2：当前 KF-E 不可执行，资产不齐备

**候选未实现。** `--aux_depth_unknown_policy` 在 `train_slam.py`、`arguments/__init__.py`、`scene/__init__.py` 中都不存在；预注册自己也写了“未实现前命令不可执行”。因此入口条件 2 未满足。

**评测命令缺失。** `tm_kf_candidate_prereg.md` 只有训练命令模板，没有可执行的 render/评测命令；`review/kf_e_asset_check.json` 检查 `prereg_has_python_render_eval_command=false`。模板里还有 `...` / `<ATTEMPT>` 占位符，不能直接执行。

**terminal 快照不是可离线渲染的地图资产。** 当前 N5 `model/tmr_r3/terminal/` 只有 `manifest.json`、`measurements.csv`、`train_event_summary.csv`；没有 Gaussians PLY/checkpoint/图像/位姿资产。ctl_s0 的 `manifest.n_supported=58` 且 `support_domain_semantics` 是“实际归档的 admitted cameras”，不是固定 40 张。渲染只能发生在进程内，且当前 `capture_terminal` 只渲染 `archived_cameras()` 的子集。

**40 张并非都能在 terminal 渲染。**

| 臂 | terminal 归档相机 | 固定 40 中已归档 | 固定 40 中缺失 |
|---|---:|---:|---:|
| ctl_s0 | 58 | 7 | 33 |
| n5_s0 | 51 | 9 | 31 |

40 张全部已由 publisher 发出，但只有 7/9 张被 CameraProvider 接受并归档；其余在 pose filter、队列丢弃或 keyframe 选择中被丢弃。水位检查（`max 138.137 < 139.828`）只证明“源进度在前缀内”，不能证明“该帧会被观测/归档/可渲染”。这与 plan 要求的“逐图记录源身份、时间、外参和当次地图实际水位”以及“缺图/位姿则主端点不可用”之间还缺一个**资产预检**。

**最小修法（B2）**

1. 实现 `--aux_depth_unknown_policy drop_depth_continue_rgb`（默认关闭），并通过 B3 的 CPU 反例。
2. 为固定 40 张冻结评测资产：从 bag/identity split 解码出 RGB，并从同一源时刻的 odom 记录取得外参/位姿与内参；把每张的 `image_md5/payload_md5/record_index/header_time/pose/intrinsics` 和 hash 写入冻结文件。或者明确改为“进程内 terminal 捕获时渲染固定 40 张”，但那需要把 40 个相机作为 terminal 输入，并证明它们不回流训练。
3. 在任何 GPU 臂启动前做 CPU 预检：40/40 图像可解码、payload_md5 匹配、位姿有限、内参有效；任一缺失/不匹配立即停止，不启动第一条臂。
4. 增加实际可执行的评测命令和输出 schema；去掉 `...`/`<ATTEMPT>` 占位符，冻结绝对路径、attempt 目录、handshake 文件、输出目录。
5. 运行后逐臂检查 40/40 是否可渲染；任一臂缺失则**立即停止后臂**，不要跑完四臂再判定。

当前只能说“预注册草案的 hash/规则是真的”，不能说“KF-E 条件满足、可以开 GPU”。

### 6.3 阻断 B3：去深度继续 RGB 未隔离全部深度消费者

预注册 §1.3 只写了：

```text
cam.lidar_depth = None
cam.lidar_input_provenance = None
record aux_depth_dropped='unknown_provenance'
continue RGB training without depth
```

但训练循环里 `lidar_depth` 不是单一消费点：

- `train_slam.py:3793` 先把 `viewpoint_cam.lidar_depth` 读入局部变量 `lidar_depth`；之后所有判断用的是局部变量；
- `train_slam.py:3828` 在 `--depth_source multiframe_integrated` 时用 `_mf_depth` 覆盖 `lidar_depth`，与 `cam.lidar_depth` 无关；
- `train_slam.py:3901` `dynamic_mask_from_depth` 使用局部 `lidar_depth`；
- `train_slam.py:3940` `dynamic_candidate_points` 使用局部 `lidar_depth` 和 `lidar_depth_dt`；
- `train_slam.py:4047` `lidar_depth_loss` 使用局部 `lidar_depth`；
- `dynamic_voxel_map.update` 虽然只在 `dynamic_candidate_points` 非空时调用，但 `observation_ts` 仍来自 `lidar_cloud_ts`，需要明确“unknown 帧不产生动态证据”；
- `prequential_eval` / `training_report` 若未来读取深度，也要列入消费者表。

如果实现只在 `cam` 上清深度、但在局部变量已读之后才清，或 `_mf_depth` 分支仍覆盖，就会继续使用深度。预注册没有列出消费者表，也没有 CPU 反例证明“unknown 帧的所有深度派生输出为零/不更新”。

另外，`continue RGB training without depth` 里的 `continue` 在 Python 里会跳过该帧，不是“继续用 RGB 训练”；实现者可能误读成 `continue` 语句。应改成“proceed to RGB training”。

**最小修法（B3）**

- 在门控处、任何 `lidar_depth` 局部读取之前清深度；同时清 `lidar_input_provenance`、`lidar_depth_dt`（或置 `inf`）、`lidar_cloud_ts` 的深度语义；
- 明确处理 `_mf_depth`：unknown 时不得用 multiframe 分支重新引入深度；
- 列出消费者表：`dynamic_mask_from_depth`、`dynamic_candidate_points`、`_dynamic_mask_to_world_points`、`lidar_depth_loss`、`dynamic_voxel_map.update`、任何未来 prequential/report 读取；
- 记录 `aux_depth_dropped='unknown_provenance'` 到事件/CSV；
- CPU 反例：构造一个 `lidar_input_provenance` 为 unknown 的相机，断言 depth loss 为 0、depth dynamic mask 为 0、dynamic candidate 为空、voxel map 不更新、RGB loss 正常执行；future 仍 skip；覆盖/窗口/reset/N 不变。

### 6.4 非阻断建议

- **N11**：预注册应把门控从 `use_lidar_depth_loss` 条件中解耦，或明确“固定配置下 `use_lidar_depth_loss=True`”；否则关闭 depth loss 时 unknown 门控根本不会触发。
- **N12**：§4.1/§8 的“首臂失败停止”只覆盖 `train` 失败；应扩展为“任一预检/资产/hash/水位/terminal/receipt 失败，立即停止且不启动后臂”。这才符合“首个任何失败停止”。
- **N13**：`seed0` 水位用 N5 旧 terminal 检查可以，但 KF-E 是新配置；运行前仍应对新 attempt 做 40/40 资产预检，不能把旧 attempt 的 7/9 归档当作“新配置也会一样”。

---

## 7. DYN

### 7.1 DYN-C：通过，附一个非阻断缺口

`tm_dyn_clock_protocol.md` 满足 plan 的核心要求：

- 字段表分开源域、主机单调、播放 epoch、外部排队未知；
- 0.1 s 明确为“接收→发布处理延迟上限”，只用主机单调；
- 0.5 s 源域证据 TTL 与 0.5 s 单调无新观测看门狗分开记录；
- 回放倒退/`replay_direction=backward` 开新 epoch、清 pending/confirmed、不夹断负年龄；
- 空清云带 epoch/reason/source watermark，重复 clear 幂等；
- LiDAR 绑定 `dt<=0.1s` 独立；
- `queue_delay_sec=unknown`，不填 0；
- CPU 验收表覆盖历史时间正常回放、暂停、倍速、乱序/倒退、处理超时、空云撤销、接收前排队。

**非阻断缺口（N14）**：协议没有定义“新观测”在源 stamp 相等时是否算新。重复 header/重复 stamp 不应刷新 `watchdog_age`，也不应延长 TTL；建议明确“同 epoch 内只有 `source_stamp` 严格前进才算新观测，相等视为重复/非前进，单独计数”。另外建议把 0.1/0.5 的边界写成 `>=`/`>` 的确定语义，避免实现分歧。

### 7.2 DYN-M：阻断 B5（两个 plan 要求项缺失）

**已满足**：路线 A/B 比较、首版选 B 作 3D 确认、A 仅 2D 候选/诊断；跨格关联用 track 的 3 个不同源时刻；0.1 m/1 s/3 源时刻/`max(0.1m,0.02z)` 作为设计起点；低纹理/剧烈运动/遮挡/曝光/静止人体/暂静复动/非人物 `N/A：无样本` 分列；2D P/R、3D P/R、新增成本目标；无独立 3D 标签则不可判；暂静对象按当前状态保留；历史删点属阶段 8。

**缺失 1：静止判据/滞回参数未单列“需要调研”。** plan 4158 明确要求“具体静止判据与滞回参数需要调研后给出初值，再冻结验收”。DYN-M 的状态序列写了“有可靠当前静止证据后撤销旧动态”，但没有定义什么叫“可靠当前静止证据”，也没有把静止判据/滞回参数列为 needs-research。当前文档无法验收“运动→静止→复动”的静止误报和撤销延迟。

**缺失 2：暂静入图后复动的历史伪影风险未单列。** plan 4158 明确要求“暂静对象进入地图后复动可能留下历史伪影，该风险须单列”。DYN-M 只写了“历史记录只用于关联/诊断，不直接授权当前过滤或历史删点”，没有把“已入图的暂静点复动后成为 ghost”的风险、报告指标和阶段边界单列。

**最小修法（B5）**

- 增加一节“暂静保留与复动伪影风险”：
  - 暂静对象当前保留在地图，不因人物类别/可移动属性/历史运动删除；
  - 复动后旧点可能成为 historic ghost；阶段 6 不删除历史点，阶段 8 另行授权；
  - 验收单列 ghost/静态误报、旧标记撤销延迟、复动确认延迟；不得用“未检测到运动”当静止证据。
- 增加“静止判据与滞回：需要调研”：
  - 明确“可靠当前静止证据”的候选定义（连续源时刻、深度/可见性一致、unknown 处理、最小持续时间）；
  - 明确滞回参数未冻结前不得把 `static` 当验收通过；
  - 在标注模板/状态序列中保留 `unknown` 与 `occluded`，不得把遮挡期填 `static`。
- 更新验收表，加入“复动 ghost 率”或等价指标。

---

## 8. 必修阻断与最小修法汇总

| ID | 文件 | 最小修法 | 验收 |
|---|---|---|---|
| **B1** | `train_slam.py` 4169/4195/4302 | 三个训练循环写点绑定 token；`allowed=False` 时跳过 body；拒绝时 emit 明确原因 | 新 CPU 反例：外层 gate 通过、begin 已过截止 → body 不执行；若执行则必须 contamination；现有跨截止测试保留 |
| **B2** | `tm_kf_candidate_prereg.md`、候选实现、评测脚本 | 实现 flag；冻结 40 张 image+pose+intrinsics 资产或进程内 terminal 渲染；启动前 40/40 预检；补可执行命令；首失败停止 | 40/40 资产 hash/位姿/内参可复算；命令无占位符；任一缺失在第一条臂前停止；GPU 授权另审 |
| **B3** | `tm_kf_candidate_prereg.md` §1.3、`train_slam.py` 门控 | 列出全部深度消费者；在局部读取前清深度/provenance/dt；处理 `_mf_depth`；记录 drop；CPU 反例 | unknown 帧 depth loss/mask/candidate/voxel 均为零/不更新；future 仍 skip；RGB 正常 |
| **B4** | `tm_kf_diagnosis_report.md` §3.3 | 删除“重打时间戳”和“顺序一对一匹配”作为可执行修法；改为 fail-closed + 不改数据的唯一 token 契约，未冻结则写“需要设计” | 修法不修改 bag payload/时间戳；不按顺序猜身份；保留 unknown |
| **B5** | `tm_dyn_method_proposal.md` | 增加静止判据/滞回 needs-research；单列暂静复动 ghost 风险与验收指标 | 两条 plan 要求均有独立小节；状态序列/验收表可审核 |

---

## 9. 非阻断建议

1. **N1**（RUN-END-A）：`_shutdown_incomplete` 路径两个 Provider 都尝试 stop，聚合错误。
2. **N2**（RUN-END-A）：`FlowLedger.close()` 并发第二次调用可能返回 `None`；加 close lock 或写明单线程。
3. **N3**（RUN-END-A）：正常路径 R3 probe close 在 `r4_flow.close()` 之前；集中关闭顺序并在报告按实际写。
4. **N4**（RUN-END-A）：`_writers_active` 检查在 RLock 下几乎不可达；注释真实语义。
5. **N5**（RUN-END-B）：locked extend 拒绝时已清 pending；保留 pending 或 emit discarded 审计。
6. **N6**（RUN-END-B）：`map_write_allowed()` 不检查 hard limit/frozen；注释边界。
7. **N8**（KF-D）：脚本 B 条件改为逐次配对；A 类加 lifecycle `n_selections==0` 一致性。
8. **N9**（KF-D）：`skip_reasons` 作用域标注为“零完成帧中被选择 occurrence 的 skip”。
9. **N10**（KF-D）：`bag_provenance.jsonl` 两臂“除 run_id 外一致”，不是文件 hash 相同。
10. **N11**（KF-E）：unknown 门控与 `use_lidar_depth_loss` 解耦或明确固定配置。
11. **N12**（KF-E）：首失败停止扩展到预检/资产/hash/水位/terminal/receipt。
12. **N13**（KF-E）：新 attempt 也要 40/40 资产预检，不能复用 N5 的 7/9 归档。
13. **N14**（DYN-C）：定义相等 source stamp 不是新观测；固定 0.1/0.5 边界比较语义。
14. **N15**（交付表述）：`tm_run_end_report.md` 第 6 步与实际 close 顺序不完全一致；`delivery.md` 的 “5 s join 未在真实 GPU 收尾测时” 已写明，保留。

---

## 10. 结论与授权边界

- **RUN-END-A**：正常主循环路径的 CPU 协议通过；启动早退路径经复核不存在共享 R3 closed-writer 缺陷（B2 撤回），只保留“早退未 stop_accepting”的非阻断建议。RUN-END-A 可视为通过，但仍只证明 Python 协议，不证明 SIGSEGV 根因。
- **RUN-END-B**：Provider 写点通过；训练循环的拒绝 token body 和 TOCTOU 是实际契约漏洞，**B1 修好前不能用于下一次实跑或 KF-E 入口条件 1**。
- **KF-D**：数值结论和逐次配对成立；因果强度到“机制级”，不是逐帧 provenance 证明。来源身份修法措辞必须先按 B4 改正，不能按“重打时间戳/顺序匹配”派发。
- **KF-E**：hash/冻结规则真实，但候选未实现、评测命令缺失、terminal 资产不齐、40 张仅 7/9 归档；**当前不满足用户“条件满足后实验”的条件，不启动 GPU**。先做 B2/B3，再做 40/40 预检；GPU 放行另行审核。
- **DYN-C**：设计通过；N14 可在实现前补一句定义，不阻断。
- **DYN-M**：设计主体通过，但缺 plan 要求的静止判据/滞回和暂静复动 ghost 风险单列；B5 补齐后再验收。
- **旧 N5 裁定、阶段 6/H6 状态不变**；本复核没有重跑 N5、没有使用 GPU、没有修改源码/plan/旧 evidence。

**最终裁定：本批交付“有条件不通过”。** RUN-END-A（早退）、RUN-END-B（训练循环）、KF-E（可运行性/资产/深度隔离）、KF-D（来源修法措辞）、DYN-M（两项文档缺口）修完后，方可再次提交本批复核；patch 完整性、KF-D 数值结论、KF-E hash、DYN-C 协议可作为已通过基础保留。
