# KF 统一截止与 DRAINING 方案审计

日期：2026-10-22  
状态：**只读实现审计与设计；未修改 production 源码/plan/review，未启动 GPU/ROS，未重跑已有 attempt。**  
目的：给下一阶段统一 OPEN / DRAINING / CLOSED 截止方案一个可执行的最小实现边界、测试清单和一次 `ctl_s0` 验收命令。本文不是实验结果，不产生任何质量、吞吐或 guard 结论。

## 1. 结论先行

1. 当前实现只有**共同截止 D**，没有“停止接纳 C”。优化、相机/点云 Provider、map writer 都把 `D` 当作唯一停止点；因此存在“提交在 D 前、完成跨 D”和“点云写入在 D 前开始、完成跨 D”的窗口。
2. 当前现有 CUDA 同步对**正常完成的写操作**基本能证明 host-visible completion；但 `map_mutation` 在 body 抛异常时仍会在 `finally` 中记一次普通 completion，且没有 `success/failed` 字段；`oneupSHdegree`、dynamic voxel cleanup 没有 map mutation 登记。这些是必须补的审计缺口。
3. 最小可执行方案：新增一个纯 CPU 的共享 **StopGate**，状态唯一为 `OPEN / DRAINING / CLOSED`；`D` 沿用现有 R3/R4 common deadline，`C = D - 0.5 s` 为本次实验候选；C 拒绝**新**顶层渲染状态操作，已接纳操作允许完成，D 仍 fail-closed 并冻结既有 R3 terminal。**不移动 D、不延长预算、不把 C 当质量阈值或 guard band。**
4. 先只把 StopGate 用在一个 `ctl_s0` 显式协议上；默认关闭。旧 KF-OBS/KF-E 证据不追溯改判。
5. Publisher handshake 缺失不是 ATS/ready 失败，而是 train 非零退出时 supervisor 立即终止 publisher，publisher 只在完成全部 release 后才写 `handshake_report.json`。正常 train 成功路径已有 `<=10 s` grace 的现成最小接线；本次 bag 的 release tail 为 `6.516043 s`，无需改 D。

## 2. 最近两次失败给出的约束

| attempt | 实际失败 | 与本次设计的关系 |
|---|---|---|
| `kf_e_execution_prepare/attempts/attempt_20261022T082053Z` | 优化 completion 在 D 后 `0.012584 s`，terminal overrun；fixed-40 被拒绝；map 最后写入在 D 前完成 | 只守 D 不能消除“已接纳 CUDA 工作跨 D”；需要 C 在 D 前停止新接纳，并把跨 D completion 继续标为污染 |
| `kf_submit_pilot/attempts/attempt_20261022T123734Z` | map event 2149 在 D 后 `15.293853 ms` 完成；optimizer 截止后新 submit=0；train rc=1 后 publisher 被 SIGTERM，`handshake_report.json` 缺失 | 点云/地图写入是独立的跨 D 路径；失败 train 的 publisher 缺失是 supervisor 的预期快速停止，不应把它修成“延长预算” |

两例共同说明：

- **新提交**可以在 D 前被拦住（KF-OBS 的 optimizer 已做到）；真正漏掉的是**已在 C 前开始、D 后才完成**的操作。
- 只把 map mutation 的 D 检查改成 C 仍不够：优化 step、SH degree、voxel cleanup 有各自的生命周期，必须统一登记。
- 不能在 train 失败时用 10 s publisher grace 掩盖失败；正常成功路径才需要尾部等待。

## 3. 当前实现的只读审计

### 3.1 共同 D、Provider 停止与锁

| 位置 | 现状 | 结论 |
|---|---|---|
| `utils/tmr_boundary.py:449-481` | `R3Probe.bind_common_deadline` 用 `ready + (target - first_remaining)/rate` 绑定 `common_deadline_ns` | D 已是共同锚点；C 应从此派生，不另造时钟 |
| `utils/tmr_flow.py:135-168` | `FlowLedger.bind_common_deadline` 与 `expired()` 同样用 D | R4 与 R3 一致 |
| `train_slam.py:3722-3732` | 循环顶部检查 `r3_probe.poll_checkpoint()`、`stop_requested()`、R4 `expired()` | 只有 D；没有 C 的循环级停止 |
| `train_slam.py:3883-3891` | `SubmitLedger.request` 在 `with gaussians_lock` 之前，`acquired` 在锁内 | 已有真实 request→acquire 时间；缺口是 acquire 后、step 前没有 C 复检 |
| `train_slam.py:4415-4424` | backward 前和 optimizer 前有 R3/R4 D guard | D 前一步仍可进入 body；C 缺失 |
| `train_slam.py:4552-4556` | `submit_after_lock` 只检查 `ledger.deadline_ns`（D） | 需要增加 C；否则 C 后仍可能提交 |
| `scene/__init__.py:474-482` | CameraProvider `_measurement_closed` 只检查 R3/R4 D | 需要 C；但相机窗口不直接改渲染状态，仍需在训练操作处复检 |
| `scene/__init__.py:1116-1124` | PointCloudProvider 同样只检查 D | 需要 C；并在共享 `gaussians_lock` 内再次复检 |
| `scene/__init__.py:1144-1154` | 云处理在 `probe.map_lock` 内二次检查 D，再 `offer`/处理 | 结构可复用；C 必须放在这里，而非只在队列入口 |
| `utils/tmr_boundary.py:565-572` | `map_write_allowed()` 只比较 D | 训练 map writer 的提交门只到 D |

当前“共享锁”实际是 `gaussians_lock`（R3/R4 下为 `RLock`），训练整个 render→backward→densify→optimizer 持锁；PointCloudProvider 的 bootstrap/extend 也持有同一把锁。`R3Probe.capture_terminal` 也使用同一 `map_lock`。因此**现有锁结构足以作为 C 复检和 terminal 串行化点**，不需要新锁层。

### 3.2 现有同步是否足以证明完成

| 操作 | 现有完成证据 | 强度/缺口 |
|---|---|---|
| optimizer step | `gaussians.optimizer_step` 内 CPU 前后摘要；R4 `gpu_completed` 在当前 stream 记录 `torch.cuda.Event` 并 `event.synchronize()`；随后 `torch.cuda.synchronize()`，再 `submit_ledger.completion(evidence='torch_cuda_synchronize')` | 对正常路径是 host-visible completion；不是精确 kernel 结束时间；失败路径可能没有 completion，仍应按 missing/failed 计，不得 proxy |
| map mutation (`map_mutation`) | context `finally` 中 `torch.cuda.synchronize()`，然后 `end_map_mutation`；在 `gaussians_lock` 内 | 正常路径有 whole-device sync，能证明**提交的 CUDA 工作已 host-visible 完成**；但 body 抛异常时 `finally` 仍写普通 `map_mutation`，没有 `success`/`failed`，会把失败写成完成 |
| pointcloud bootstrap/extend | `_map_write` 包装 `map_mutation`，normal/lockfree 两条路径都在共享锁内；`extend_xyz`/`create_from_pcd` 完成后 context 结束 | 正常路径可证明；lockfree 的 Phase 2 dedup 在锁外，Phase 3 才提交；C 复检必须在 Phase 3 的实际 `extend_xyz` 前 |
| densify/prune | `map_mutation('densify_and_prune')` 包住整个 `densify_and_prune` 及 merge；然后 sync | 正常路径可证明；merge 是嵌套调用，由外层上下文覆盖 |
| opacity reset | `map_mutation('opacity_reset')` 包住 `reset_opacity`（含 optimizer state 替换） | 正常路径可证明 |
| dynamic prune | `map_mutation('dynamic_prune')` 包住 `decay_opacity`/`prune_points` | 正常路径可证明 |
| SH degree | `oneupSHdegree()` 是 `_map_writer`，只拿 `gaussians_lock`；**没有** `map_mutation`/completion | 缺口：它能改 `active_sh_degree`，却不在 map mutation 记录里；当前在训练主锁之前调用 |
| dynamic voxel update / stale cleanup | `_update_dynamic_voxel_map` 在 `dynamic_voxel_lock` 内、训练主锁内；**没有** map mutation/completion | 缺口：它改 voxel 支撑状态，可能影响后续 dynamic prune；CPU-only，不能声称 CUDA sync |
| terminal snapshot | `RenderSnapshotSlot.capture` 在 `map_lock` 内 pre/post `torch.cuda.synchronize`，再复制 CPU 状态 | 现有 terminal 的完成/一致性证据较强；应继续作为唯一 terminal，不另建快照 |

**结论：**

- 对正常路径，当前代码已能证明“在锁内提交的写操作在 host 可见后完成”；但这不是精确 CUDA kernel 时间，也不是对异常/未登记路径的证明。
- 不能把 `optimizer_step` 的 CPU 摘要、`selected→completion`、step 间隔或 map writer 的 mtime 当作缺失 completion 的 proxy。
- `map_mutation` 的 `finally` completion 必须加 `success` 语义；失败时应只记失败并 fail closed，不得把部分 mutating 状态伪装为完成。
- `oneupSHdegree` 与 voxel cleanup 必须进入同一注册表，或明确列为**不改变 Gaussian 渲染状态**并从 C gate 排除；本设计选择纳入，原因是它们可能改变后续渲染/prune 输入，且用户要求覆盖。

### 3.3 当前所有 map writer / 渲染状态写入清单

| 操作 | 真实入口 | 当前登记 | C/D 保护 |
|---|---|---|---|
| initial bootstrap | `PointCloudProvider._map_write('pointcloud_bootstrap')`，normal `scene/__init__.py:1227`；lockfree `:1310`；`create_from_pcd` + `training_setup` | `map_mutation` | 仅在 D 前；bootstrap 发生在 ready 前，C 尚未绑定 |
| pointcloud extend（普通） | `_map_write('pointcloud_extend')` `:1274`，实际 `_extend`→`extend_xyz` | `map_mutation` + `_map_writer` | 仅 D；缺少 C |
| pointcloud extend（lockfree） | Phase 3 `_map_write('pointcloud_extend')` `:1408`，`extend_xyz` | `map_mutation` + `_map_writer` | 仅 D；Phase 2 dedup 在锁外，不改变渲染状态 |
| densify + merge | `train_slam.py:4462` `map_mutation('densify_and_prune')`，内部 `_run_scheduled_gaussian_merge` / `merge_close_points*` | 外层 `map_mutation` | 仅 D；需要 C |
| opacity reset | `train_slam.py:4494` `map_mutation('opacity_reset')` | `map_mutation` | 仅 D；需要 C |
| dynamic prune | `train_slam.py:4614` `map_mutation('dynamic_prune')`；`decay_opacity`/`prune_points` | `map_mutation` | 仅 D；需要 C |
| optimizer step | `train_slam.py:4552` 后 `gaussians.optimizer_step`；`scene/gaussian_model.py:174` | `SubmitLedger` + R4 `gpu_completed` | 仅 D；需要 acquire 后 C 复检 |
| SH degree | `train_slam.py:3784` `oneupSHdegree`；`scene/gaussian_model.py:331` | `_map_writer` 仅锁 | **未登记、无完成、无 C** |
| dynamic voxel update/cleanup | `train_slam.py:4253` `_update_dynamic_voxel_map`；`DynamicVoxelMap.update` 内 stale deletion | 无 map mutation | **未登记、无完成、无 C** |
| `max_radii2D` / densification stats | `train_slam.py:4448`、`gaussians.add_densification_stats` | 无 map mutation | 统计量，不直接改变当前渲染；本设计不作为 C 写操作 |
| load/restore/load_ply | 启动恢复路径，ready 前 | `_map_writer` | 不在训练窗；不纳入 C/D |
| preview / fixed-40 | render 读操作，`RenderSnapshotSlot`/renderer | 无写 | 只读，不纳入 C 写操作；fixed-40 仍只读 terminal |

必须注意：`max_radii2D`、`xyz_gradient_accum`、`denom` 是 densify/prune 的统计状态，不是当前 Gaussian 渲染张量；但仍应在 terminal 的既有 snapshot 语义下不改变。若团队要求“所有内部训练状态”都登记，应把统计写入也放入父 `densify` 上下文，而不是另造 C 语义。

### 3.4 未被覆盖的路径与风险

1. **SH degree 在训练主锁之前**：`update_learning_rate`/`oneupSHdegree` 位于 `with gaussians_lock` 之前；`_map_writer` 只短暂拿锁，C 无法阻止它。它改变 active SH degree，可能改变后续渲染。
2. **voxel cleanup 无 completion**：`DynamicVoxelMap.update` 会删 stale cells，但没有 `map_mutation`/CUDA sync；它不影响当前 frame 的 Gaussian 张量，但会影响后续 dynamic prune 的输入。应纳入 C 的 `voxel_update` 顶层操作，或明确记录为“不影响渲染状态的非门控 support mutation”；本设计选择纳入。
3. **异常路径**：`map_mutation` 的 `finally` 在 body 异常时仍调用 `end_map_mutation`；当前没有 `failed` 标记。`submit_ledger` 在异常退出时可能留下 pending；`drain` 只在正常循环结束调用。必须增加失败完成记录，并在 terminal/missing 中保留，不推断完成。
4. **DRAINING 期间的进程等待/空窗**：`train_slam.py:3748-3768` 无相机时每 20ms `sleep` 后回到循环顶部；顶部需要 C/D 检查，否则可能在 C 后继续等待。当前只检查 D。
5. **Provider 的 pre-lock/post-lock 双检查**已经存在，但只到 D；C 必须放在相同的 post-lock 位置，避免“队列入口通过、锁后写入”的竞态。
6. **lockfree dedup 的 Phase 2** 在锁外，不能在 Phase 2 前就认为已提交写；C 复检必须在 Phase 3 的 `extend_xyz` 前，且重做 epoch 检查。
7. **publisher tail** 不是渲染状态写入；见 §3.5，不能用 D 或 terminal 等待来吸收它。

### 3.5 Publisher handshake 为什么缺失

代码链：

1. `scripts/pf1_handshake.py:123-143`：publisher 只在 `handshake.run_until_complete(...)` 返回后构造 `handshake.report()`，再 `_write_report(args.out_dir, report)`；**没有增量报告或中途 flush**。
2. `scripts/tm_kf_e_runner.py:576-583` 使用 `n5._supervise_with_grace`；`scripts/tm_n5_runner.py:423-427` 在 `train.returncode != 0` 时立即 `base._stop(publisher)`，返回 `train_failed`。
3. KF-OBS 的实际 train 在 terminal fixed-40 前以 `TerminalEvalError` 退出，`train_rc=1`；supervisor 立即 SIGTERM publisher，故 `publisher_rc=-15`，publisher 尚未完成 release，`handshake_report.json` 不存在。**缺失是 train 失败后的快速停止结果，不是 ready marker 丢失。**

正常成功路径：

- `_supervise_with_grace` 在 `train_rc == 0` 且 publisher 尚未退出时，从 train 退出时刻起最多等待 `PUBLISHER_GRACE_SEC = 10.0 s`；超时才 `publisher_incomplete`。
- 本 bag 的 `release_plan`：`last_remaining_progress_sec=146.5160427093506`，`target=140.0`，tail = **6.516043 s**，小于 10 s。因此正常 train 成功后等待 publisher 最多 10 s 足够收尾，且**不延长 D**（publisher tail 是发布尾，不是优化预算）。
- 失败 train 不应套用该 grace 来掩盖失败；保留立即停止、记录 handshake missing，是当前协议的正确失败路径。若未来希望失败 attempt 也保留 publisher 证据，应作为单独的取证策略，不在本截止方案中扩大。

## 4. 最小统一截止方案

### 4.1 状态与 C

单一 StopGate，使用 host monotonic：

| 状态 | 时间区间 | 新接纳 | 已接纳操作 | terminal |
|---|---|---|---|---|
| `OPEN` | `ready <= now < C` | 允许 | 允许 | 不冻结 |
| `DRAINING` | `C <= now < D` | 拒绝（所有新顶层写操作） | 允许完成；记录 active | 不冻结 |
| `CLOSED` | `now >= D` | 拒绝 | 只允许已接纳操作完成；跨 D 标污染 | 冻结唯一的既有 R3 terminal |

- `D`：沿用现有 R3/R4 `common_deadline_ns`，不重算、不移动。名义偏移为
  `139.869257 s`；KF-OBS 实际 `deadline-ready=139869256735 ns`，本方案使用实际绑定
  D，而不是用名义值重算。
- `C = D - 0.5 s`（本次实验候选初值）。
- 迁移只按时间单调前进；不允许 `DRAINING→OPEN` 或 `CLOSED→*`。
- 边界使用 `now >= C` 进入 DRAINING，`now >= D` 进入 CLOSED；C/D 都以整数 ns 存储。
- 若 `C <= ready` 或 `C >= D`，或 gate 被启用但 D 未绑定，**启动即拒绝**，不做 clamp、不做自动改小 ratio。
- C 是“停止接纳”的协议参数，不是质量阈值/95% 服务线/guard band；`guard_band` 继续为 `null`。

候选初值计算（仅观测，不是相加性证明）：

```text
max request→lock wait     183.733030 ms
max map write             172.851126 ms
max submit→sync completion 100.306288 ms
sum                       456.890444 ms
ceil to                   0.500 s
C = D - 0.500 s
```

这三个最大值来自一次真实 `ctl_s0` 的不同样本和不同阶段，**不可相加为真实关键路径**；0.5 s 只是保守的经验初值，不保证任何未来写入在 D 前完成。若实际仍跨 D，terminal 必须 fail closed，不能扩展 D 或重试。

### 4.2 操作注册契约

StopGate 只管理**顶层渲染状态写操作**；嵌套调用继承父 token，不重复增加 active 计数。

```text
try_begin(kind, token, parent=None)  # 在共享 gaussians_lock 内调用
  state = state_at(now)
  if state != OPEN: reject(kind, token, reason='stop_gate_%s' % state); return False
  active[token] = {kind, parent, start_ns, state}
  return True

complete(token, success, evidence)
  # only after the real body and its established sync
  # success=False must be recorded as failed, never as completed
```

要求：

- 每一个顶层写操作在**实际 body 前**调用 `try_begin`；调用点必须在 `gaussians_lock` 内。若锁等待跨过 C，此处会看到 DRAINING/CLOSED 并拒绝。
- 操作完成时调用 `complete`；`evidence` 必须来自已有证据：
  - optimizer：`submit_ledger.completion` 的 `torch_cuda_synchronize`，以及 R4 `gpu_completed`；
  - map：`map_mutation` context 的结束（已含 `torch.cuda.synchronize`）；
  - SH degree / voxel update：`host_no_cuda`，明确不声称 CUDA 同步；
  - 失败：`success=false`、`evidence='exception'`，计入 `active_op_failed`，terminal 失败关闭。
- 活动计数 `active` 只统计已 `try_begin` 且未 `complete` 的 token；terminal 在 D 后通过 `gaussians_lock` 串行化，等到当前写完成后再捕获；等待不会改变 D。
- `DRAINING` 期间，Provider 拒绝新相机/点云进入训练；已在锁内的写入允许完成。`CLOSED` 期间，terminal 冻结后不允许新 token。
- 任何“拒绝”记录必须带 `kind`、`state`、`now`、`C`、`D`、`token`；不得把拒绝写成 submit/completion，也不得用 `selected`/step interval 补造。

### 4.3 接点清单（实现时最小改动）

| 文件/位置 | 改动 | 说明 |
|---|---|---|
| 新 `utils/stop_gate.py` | `StopGate` 状态机、active registry、`events.jsonl`/summary | 纯 CPU；不 import ROS/CUDA；可注入 clock |
| `utils/tmr_boundary.py:565-572` | `map_write_allowed` 改为 C 判断，或由 StopGate 包装 | D 仍由 `begin/end_map_mutation` 负责污染；C 只拒绝新开始 |
| `utils/tmr_boundary.py:574-668` | map mutation context 增加 `success`/gate token；异常不写 completed | 保留现有 map event 字段，新增失败字段 |
| `train_slam.py:3784` | 将 `oneupSHdegree` 放入共享 `gaussians_lock`（或在其 `_map_writer` 锁内）后 `try_begin('sh_degree')`，C 后跳过 | 这是当前最明显的未登记渲染状态写入；必须先持锁再判定，不能只做无锁判断 |
| `train_slam.py:4253` | voxel update 前 `try_begin('voxel_update')`，完成后 host complete | 在 `gaussians_lock`/`dynamic_voxel_lock` 内；C 后不更新 stale cells |
| `train_slam.py:3883-3891` | optimizer request 后、`acquired` 后、step 前检查 StopGate | 锁等待跨 C 时 reject，不能进入 backward/step；submit ledger 保留真实时序 |
| `train_slam.py:4462/4494/4614` | 外层 map mutation 前使用 StopGate token | 合并、prune、reset 仍由既有外层 context 覆盖 |
| `train_slam.py:4552` | `submit_after_lock` 增加 C/D 双检查 | C 后、D 后都拒绝；已提交的 in-flight 仍以 completion 判断污染 |
| `scene/__init__.py:474/1116` | `_measurement_closed` 增加 C 返回（如 `stop_gate_draining`） | 停止新相机/点云；保留 D 原有原因 |
| `scene/__init__.py:1227/1274/1310/1408` | `_map_write` 内、共享锁内 StopGate `try_begin` | 覆盖 bootstrap/extend 的 normal/lockfree；bootstrap 在 ready 前不受 C |
| `train_slam.py:3722-3732` | 循环顶部检查 `gate.state()!=OPEN`，DRAINING/CLOSED 时退出训练循环 | 不在 C 后开新迭代；已在执行的写可完成 |
| `train_slam.py:5118-5150` | 正常结束路径确保 gate summary 落盘；不改变 terminal 文件 schema | D 后 CLOSED，terminal 只捕获一次 |
| `arguments/__init__.py` 或 `train_slam.py` argparse | `--tmr_stop_gate`（默认 False）+ `--tmr_stop_margin_sec`（显式 0.5） | 默认关闭；启用时缺 margin、无 R3/R4、无 D 均启动拒绝；不改 N0/window32/reset.1/AUXskip/recv |

**不建议**把 C 实现成：
- 全局 `time.sleep(0.5)`、固定停进程、watchdog kill；
- 直接把 `D` 提前、把 hard limit 缩短或把 budget 改成 139.369257；
- 只改 `R3Probe.stop_requested` 而不在共享锁内复检；
- 只改 map writer 而不改 optimizer/SH/voxel；
- 用旧 `selected` 或 step interval 充当 submit/completion。

### 4.4 冻结 terminal 与质量规则

- 继续使用现有 `R3Probe.capture_terminal` / `terminal/manifest.json` 作为唯一 terminal；**不新建第二个 terminal snapshot**。
- D 进入 CLOSED 后，设置既有 `R3Probe.frozen`（或等价 write barrier），使 `GaussianModel._r3_write_allowed` 拒绝新写入；terminal 在共享锁内等待当前操作完成并捕获。
- terminal 的 `overrun_contaminated`、`fixed40`、`strict_same_budget_quality_adopt` 语义不变；C 只减少新接纳，不改变 D 之后完成的污染判定。
- StopGate 的汇总建议写 `model/stop_gate.json`（或 `r4/stop_gate.jsonl`），不要改变既有 R3/R4 事件 schema 的含义；门控事件引用原 `submit_token`/map `event_seq`，不替代原证据。
- 如果 D 时仍有 active 操作，terminal 捕获会等锁；该等待发生在 D 后，不计入/不延长优化预算。若等待/关闭超时，terminal missing 而不是改 D 或重试。

## 5. 测试设计（全部 CPU，无 ROS/GPU）

建议新增 `scripts/test_tmr_stop_gate.py`，用 fake clock、fake lock、fake model、fake ledger；不调用 CUDA/ROS。

| 编号 | 场景 | 断言 |
|---|---|---|
| S1 | `OPEN→DRAINING→CLOSED` 边界（C-1ns/C/C+1ns/D-1/D/D+1） | 状态单调；C 进入 DRAINING；D 进入 CLOSED；不回溯 |
| S2 | C 前 request，锁等待跨 C | 锁后 `try_begin` 拒绝；optimizer body 未调用；无 missing submit 伪记录 |
| S3 | 已接纳 op 在 C 后、D 前完成 | 允许；记录完成；`started_after_C=0`；不污染 |
| S4 | 已接纳 op 在 D 后完成 | `completion_after_D`/`contaminated`；terminal `overrun`；不重试 |
| S5 | map body 抛异常 | 记录 `success=false`，不写普通 completed；active 归零；terminal fail closed |
| S6 | `map_write` 在 C 后开始 | densify/reset/prune/pointcloud extend 均不执行；各自拒绝事件存在 |
| S7 | bootstrap/extend normal + lockfree | Phase 3 实际提交前复检；C 后无 `extend_xyz`；dedup 读不写成完成 |
| S8 | `oneupSHdegree` / voxel update 在 C 后 | 不调用或记录拒绝；不改变 active SH / voxel cells；host-only evidence |
| S9 | 默认关闭 | 无 `--tmr_stop_gate` 时无 gate 文件/事件；D-only 行为与现状一致；无新增 argv 参数 |
| S10 | 生产接点（fake GaussianModel/PointCloudProvider/CameraProvider） | 每个真实入口只调用一次 `try_begin`；C 后不写；D 后 terminal 不 recapture |
| S11 | lock 争用/阻塞 | 一个线程持锁跨 C，另一个等待；不死锁、不 sleep 扩展；释放后拒绝 |
| S12 | publisher grace | train rc=0 + publisher 9.9s 完成→等；10.0s 边界→按规则；>10s→`publisher_incomplete`；train rc≠0→立即停止，handshake missing 不当成功 |
| S13 | D 不移动 | gate 的 `D` 与原 R3/R4 common deadline 完全相等；`C=D-500000000 ns`；terminal deadline 不变 |

测试应检查事件顺序、`active` 计数和 terminal `quality` 字段，不应通过延长 sleep 让测试通过。

## 6. 一次 `ctl_s0` 真实验收命令设计

实现后建议新增/使用单臂冻结入口（`tm_kf_stop_gate.py` 是建议名，当前尚不存在；名称和 package 路径由 plan 冻结）：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python

$PY scripts/tm_kf_stop_gate.py prepare
$PY scripts/tm_kf_stop_gate.py dry-run

# exactly one real arm; explicit execute
$PY scripts/tm_kf_stop_gate.py run --execute

# read-only after the attempt; output outside attempt
$PY scripts/tm_kf_stop_gate.py analyze \
  --attempt "$ATTEMPT" \
  --out output/s6/tmr_preflight/kf_stop_gate/analysis/stop_gate.json
```

入口冻结要求：

- 只允许 `ctl_s0`，无四臂回退；`run` 必须 `--execute`；首失败保留 attempt、不自动重试、不补后臂。
- package 的 train argv 必须实际包含：
  - `--tmr_stop_gate`
  - `--tmr_stop_margin_sec 0.5`
  - `--tmr_submit_ledger`
  - 现有 `--tmr_r3_manifest` / `--tmr_r4_dir` / `--tmr_release_plan`
  - 原 N0/window32/reset0.1/AUXskip/recv/4s/0.1s 不变。
- `prepare`/`dry-run` 校验 `C=D-500000000 ns`、D 名义 `139.869257 s`、单臂、输入/index/来源 hash；preflight 失败即停止，不创建 attempt。
- `run` 阶段只执行一次 `ctl_s0`；无论 terminal/quality 是否失败，保留 attempt，不重采参考。
- `analyze` 只读 R4/R3/stop_gate，不修改 attempt；`quality_endpoint` 与 `observation_valid` 分开。

建议的验收输出（只设计，不预填结果）：

- `gate`: `enabled=true`, `state_at_C=DRAINING`, `state_at_D=CLOSED`, `D`, `C`, `margin`.
- `new_starts_after_C=0`（optimizer/map/SH/voxel 分别计数）；
- `active_at_C/active_at_D`、`completed_after_D`、`failed_ops`、`missing_completion`；
- `optimizer_submits_after_C=0`、`map_starts_after_C=0`；
- `terminal` 的唯一性/冻结状态；`overrun_contaminated` 的独立结论；
- publisher `train_rc==0` 时在 <=10 s 内得到有效 handshake（本 bag tail 6.516043 s）；`train_rc!=0` 时缺失只作失败说明；
- 不输出 guard band，不与旧 95% 服务门比较，不声明质量/吞吐收益。

## 7. 最小方案与替代方案

**推荐方案：共享 StopGate + 操作级 C 复检 + 现有 D/terminal。**

原因：

- 复用现有的 `gaussians_lock`、R3 terminal、submit ledger、map mutation，不改变算法/损失/窗口/reset/AUX/时钟；
- C 在锁内复检，处理 Provider pre-lock 竞态和 lockfree dedup 的 Phase 3；
- 能明确区分“未开始的新写”与“已开始的 in-flight completion”；
- 失败/缺失显式记录，不造 proxy；
- 默认关闭，只有本次 `ctl_s0` 显式开启。

不推荐：

1. **只把 D 提前**：会改变实际预算和 quality 端点，不能回答“D 不变时能否排空”。
2. **C 时强制 kill 训练/清空 GPU**：不可证明完成，且会破坏 terminal/ledger；不是最小方案。
3. **只改 map mutation gate**：漏 optimizer/SH/voxel；KF-E 的优化越界仍会发生。
4. **按 `selected`/step interval 补 completion**：不满足既有 submit/completion 合同。
5. **用 publisher 10 s grace 吸收失败**：会掩盖失败且与 D 无关；只在 train 成功的正常收尾使用。

## 8. 边界与未决点

- C 的 0.5 s 是**本次实验候选**；只有一个真实 run 的 max 观测，没有统计保证，不是永久默认值。
- 在 flight 的 CUDA 工作不可抢占；若它在 D 后完成，terminal 仍必须标 `overrun_contaminated`。C 只能减少新接纳，不能保证零跨 D。
- `oneupSHdegree` 和 voxel cleanup 是否应严格算“渲染状态写入”需要在 plan 中确认；本审计建议纳入，至少必须显式记录“不纳入”的理由。
- Map queue depth 仍无证据，保持 `null/unknown`；StopGate 的 active token 数不是地图队列深度。
- 当前失败 attempt 的 publisher 缺失、KF-E 的 fixed-40 digest 问题都不由本方案修复；本方案只提供 C/D 的统一执行边界。
- 真实验收前仍需 CPU 测试通过和独立实现复核；本文件不修改任何 source、plan、review 或旧证据。
