# SVC-D3 正式运行报告 — dynamic_order_live（单次真实回放）

- 任务：`D3_RUN_20261025`
- 日期：2026-10-25
- 角色：实验执行；不自审、不 commit/push/reset、不编辑 `plan.md`
- 输出根目录：`output/s6/tmr_preflight/dynamic_order_live_run`
- 本次 attempt：`output/s6/tmr_preflight/dynamic_order_live_run/attempts/attempt_20261025T072043Z`（**唯一真实 attempt**）
- 真实启动次数：**1 次**；剩余授权 2 次未使用
- 结论：**运行本身成功；动态有序通道没有产生任何有效的同 cell 确认非空发布。0.1 s 动态预算与原始 1 s/95% 服务门均失败。**

---

## 1. 运行身份、命令与基线

### 1.1 代码基线

| 项 | 值 |
| --- | --- |
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| 分支 | `code-advice-priority-implementation` |
| 运行前 dirty baseline | 381 个 `git status --porcelain` 条目（仓库原有修改，不是本轮引入） |
| 基线快照 | `output/s6/tmr_preflight/dynamic_order_live_run/baseline/` |
| 基线 tracked diff | `baseline/git_diff_tracked.patch`（14,029 行） |
| 基线 head/branch/status | `baseline/head.txt`、`baseline/branch.txt`、`baseline/git_status.txt` |
| D2 源码合同 | `output/s6/tmr_preflight/dynamic_order_live/revision3/source_contract.json` |
| D2 合同 SHA256 | `35cea87675526ee106e51f5684cdf31fa09a1efe16bc4eb26bacfd57e7063f6a` |
| D2 合同检查 | 自检 `d2_source_contract=true`；运行前树与 `revision3/source_contract.json` 逐项一致 |

本轮没有重造冻结包。新增的唯一代码入口是：

```text
scripts/tm_dynamic_order_live_run.py
```

它复用 `scripts/tm_service_runtime.py`、`scripts/tm_kf_e_runner.py`、`scripts/tm_n5_runner.py` 和既有 `service_runtime_r1` 设施，只增加：

```text
--dynamic_order_live
--dynamic_order_live_audit <attempt>/ctl_s0/dynamic_order_live/trace.jsonl
```

### 1.2 实际外层命令

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_dynamic_order_live_run.py run
```

- stdout：`output/s6/tmr_preflight/dynamic_order_live_run/execution_logs/run1.stdout.log`
- stderr：`output/s6/tmr_preflight/dynamic_order_live_run/execution_logs/run1.stderr.log`
- exit：`output/s6/tmr_preflight/dynamic_order_live_run/execution_logs/run1.exit`
- 真实退出码：**0**
- 起止：`2026-10-25T07:20:43Z` → `2026-10-25T07:23:16Z`（约 153 s）
- `train_rc=0`、`publisher_rc=0`、runner `ok=true`、`first_failure_stops=true`、`no_retry=true`、`not_started=[]`
- 握手：`phase=complete`、`published_total=11718 == expected_published_total=11718`、`released=true`、`failure=null`
- terminal：所有检查为 true；`n_supported=50`、`receipt_count=471`、`map_epoch=1021`

说明：在真实 ROS 启动之前，第一次自检因 `split['counts']` 是 dict 而被误当成整数比较，自检失败。该次没有启动 ROS/GPU/bag，不构成一次真实 launch，也未计入 3 次授权；修复类型检查后直接进入上面的唯一真实 attempt。

### 1.3 内层训练命令

完整 argv 在：

```text
output/s6/tmr_preflight/dynamic_order_live_run/attempts/attempt_20261025T072043Z/commands.json
```

要点：

```text
/home/zcyf/anaconda3/envs/gs_env/bin/python train_slam.py
  -s /home/zcyf/Project/2d-gaussian-splatting
  -m .../attempt_20261025T072043Z/ctl_s0/model
  --calib_yaml config/pinhole_m3dgr.yaml
  --seed 0
  --window_size 32
  --opacity_reset_value 0.1
  --tmr_time_alignment_mode recv
  --aux_depth_unknown_policy skip
  --tmr_submit_ledger
  --tmr_stop_gate
  --tmr_stop_margin_sec 0.500000000
  --service_runtime_probe_dir .../ctl_s0/service_runtime
  --dynamic_order_live
  --dynamic_order_live_audit .../ctl_s0/dynamic_order_live/trace.jsonl
```

publisher 为 `scripts/pf1_handshake.py`，`--rate 1.0`、`--target-progress 140.0`、`--hard-limit 150.0`。

### 1.4 固定配置核验

| 配置 | 实测值 | 证据 |
| --- | --- | --- |
| arm | `ctl_s0` | `commands.json` / `slam_cfg.json` |
| rate | `1x` | publisher `--rate 1.0` |
| N0 / window / reset | `provider_new_frame_priority_n=0`、`window_size=32`、`opacity_reset_value=0.1` | `slam_cfg.json` |
| AUX 未知策略 | `aux_depth_unknown_policy=skip` | `slam_cfg.json` |
| dynamic voxel | `min_hits=3`、`window=0.5 s`、`min_dt=0.01 s`、`min_span=0.05 s` | `slam_cfg.json` |
| publish / LiDAR | `dynamic_voxel_frontend_max_latency_sec=0.1`、`lidar_depth_max_dt=0.1` | `slam_cfg.json` |
| dynamic group age | `dynamic_voxel_max_age_sec=0.5` | `slam_cfg.json` |
| keyframe stale | `4.0 s` | `model/clock_preflight.json` |
| deadline offset | `ready + 139.869257 s` | `self_check.json`、`release_plan.json` |
| stop margin `g` | `0.5 s` | `slam_cfg.json`、argv |
| use_sim_time | `false`，在节点初始化前 pin | `ros_master.json` |
| service gate | 5 s 暖机、1 s、95% | `service_gate_95.protocol` |
| dynamic_order_live | `true` | `slam_cfg.json`；日志 `[SVC-D2] ordered dynamic channel ON` |

---

## 2. 指标 1：有效非空发布与分母

### 2.1 结论

**有效的、可由源事件验证的、同 cell 确认的非空发布 = 0。**

| 指标 | 分子 | 分母/说明 |
| --- | ---: | --- |
| 有效的同 cell 确认非空发布 | **0** | 没有任何 `commit_accepted`，也没有任何 publish 事件 |
| 有效非空发布组 | **0** | 无 evidence/group 可计 |
| 原始 recv ≤100 ms 的 publish call | **0** | 分母 **0**（`gate_attempts=0`） |
| 原始 recv ≤100 ms 的 publish return | **0** | 分母 **0**（无 local publish event） |
| 原始 recv ≤100 ms 的 render return | **0** | 分母 **6**（6/6 均超过 100 ms） |
| unknown-age 组 | **0** | 无 publish，不存在可判 unknown age 的组 |
| dedup 组 | **0** | 无 publish；trace 中没有 `duplicate_evidence` |
| confirmed-but-expired/unpublished | **0** | 没有任何同 cell 确认，故没有“已确认但过期未发布” |
| 已接纳但在 claim 前过期 | **122** | 不是 confirmed；是 admitted/pending 过期 |
| 已 render 完成但超过 recv deadline | **6** | 全部在 commit 前以 `render_deadline` 结束 |
| 全部 live publish 尝试 | **0** | `local_publish_timing.local_attempts=0` |
| same-cell confirmed | **0** | `commit_attempts=0`、`committed=0` |

因此：

- 不存在“confirmed-but-expired-unpublished”计数；计数为 **0**，不是漏报。原因是根本没有走到 confirmation。
- 不存在 unknown-age 组或 dedup 组；同样因为没有 publish/commit。
- 没有任何本地 publish return，更没有任何外部 ACK。**本地 return 不是外部 ACK**；本报告也没有把任何本地成功当成外部确认。

### 2.2 源证据

| 证据 | 路径 | 关键值 |
| --- | --- | --- |
| live trace | `.../ctl_s0/dynamic_order_live/trace.jsonl` | 552 行，`trace_complete=true`，422,881 bytes，SHA256 `3de335a988f13f98a3f16340717c347e613387ad108adeb3f0908d12e406fe6b` |
| trace terminal | `.../trace.jsonl.terminal.json` | `trace_rows=552`、`trace_stopped=false`、`trace_error=null` |
| R4 events | `.../ctl_s0/r4/events.sqlite3` | 17 MB，服务门与 occurrence 来源 |
| probe summary | `.../ctl_s0/service_runtime/summary.json` | `gate_attempts=0`、`gate_candidates=0`、`gate_published_cells=0`、`voxel_update_calls=0` |
| terminal manifest | `.../model/tmr_r3/terminal/manifest.json` | terminal 全部检查 true |

shutdown 计数器（`run1.stdout.log` 的 `[SVC-D2] ordered dynamic channel closed`）：

```json
{
  "accepted_cameras": 418,
  "admission_denied": 289,
  "offers": 129,
  "claims": 6,
  "new_renders": 6,
  "render_deadline_rejects": 6,
  "expired": 122,
  "commit_attempts": 0,
  "committed": 0,
  "commit_rejected": 0,
  "commit_errors": 0,
  "empty_candidates": 0,
  "reused_renders": 0,
  "lease_failed": 0
}
```

probe 的 observation chain 进一步确认：

```text
gate_attempts=0
gate_candidates=0
gate_candidates_with_record=0
gate_clear_attempts=0
gate_publish_nonempty=0
gate_published_cells=0
voxel_update_calls=0
voxel_update_accepted=0
```

这不是“全 clear”或“零 timeout 通过”：没有 clear，没有 timeout 通过，也没有任何 publish 调用。

---

## 3. 指标 2：accept → lock-wait → render → map → publish 分解

只有 **6** 个 observation 到达 render。下表是这 6 个的端到端拆分；`recv→accept` 为 R4 `accept_train` 事件减去 cloud `recv_mono_ns`，`accept→offer`、`offer→claim poll`、`poll→submit` 来自 live trace，render 来自 `render_submit_mono_ns`/`render_return_mono_ns`，`complete_mono_ns` 来自 `torch_cuda_synchronize` 完成点。

### 3.1 汇总结论

| 阶段 | 样本 | p50 (ms) | max (ms) | 说明 |
| --- | ---: | ---: | ---: | --- |
| cloud recv → train accept | 6 | **80.82** | **87.14** | 主要预算消耗；接近主循环节奏 |
| accept → offer | 6 | 4.00 | 4.46 | 很小 |
| offer → claim poll | 6 | 0.48 | 8.45 | 很小 |
| claim poll → render submit | 6 | 0.084 | 0.092 | 可忽略 |
| render submit → render return（含 lock wait + render + GPU sync） | 6 | **43.74** | **119.46** | `gpu_evidence=torch_cuda_synchronize` |
| render submit → GPU sync complete | 6 | 43.66 | 119.34 | complete 比 return 早约 0.07–0.12 ms |
| **cloud recv → render return** | 6 | **124.30** | **172.33** | **6/6 超过 100 ms** |
| map commit | 0 | — | — | **未到达**：`commit_attempts=0` |
| publish call/return | 0 | — | — | **未到达**：`local_attempts=0` |

deadline slack（recv + 100 ms − render return）：

```text
min  = -72.33 ms   （dynamic:1）
p50  = -24.30 ms
best =  -4.49 ms   （dynamic:35）
```

也就是最接近成功的一次仍晚了 **4.49 ms**。

### 3.2 逐 observation

| token | occurrence | recv→accept | accept→offer | offer→poll | poll→submit | render | recv→return | slack | candidates |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dynamic:1` | `...:rgb:52` | 50.59 | 2.00 | 0.25 | 0.041 | 119.46 | 172.33 | −72.33 | 70 |
| `dynamic:23` | `...:rgb:2803` | 87.14 | 3.66 | 8.45 | 0.048 | 9.01 | 108.30 | −8.30 | 12 |
| `dynamic:27` | `...:rgb:3212` | 67.82 | 4.46 | 0.37 | 0.081 | 67.57 | 140.30 | −40.30 | 106 |
| `dynamic:34` | `...:rgb:3988` | 83.21 | 4.23 | 0.56 | 0.092 | 20.06 | 108.14 | −8.14 | 161 |
| `dynamic:35` | `...:rgb:4172` | 82.66 | 4.21 | 6.44 | 0.088 | 11.10 | 104.49 | −4.49 | 0 |
| `dynamic:51` | `...:rgb:5499` | 78.98 | 3.79 | 0.40 | 0.092 | 67.42 | 150.69 | −50.69 | 321 |

关键读数：

- 6 个 observation 的 `recv→accept` 已经占掉 **50.6–87.1 ms**；即使 render 为 0，也只有很小的剩余预算。
- `dynamic:35` 是最接近的一次：pre-render 已用 93.31 ms，render 11.10 ms，总计 104.49 ms；仅晚 4.49 ms。它的 candidates 还是 **0**，所以即便赶上 deadline 也不会产生非空 commit。
- `dynamic:23` 的 render 只有 9.01 ms，仍因 pre-render 99.24 ms 总计 108.30 ms 而失败。
- `dynamic:34` 的 render 20.06 ms、pre-render 88.0 ms，总计 108.14 ms，晚 8.14 ms。

### 3.3 缺失阶段（明确标注）

- **render lock wait 没有独立时间戳**。controller 在 `render_submit_mono_ns` 之后进入 `with lock:`，因此 `render_span` 是“lock wait + render + GPU sync/return”的合并值。`claim→submit` 只有 0.08 ms，说明进入 lock 前几乎没有排队，但 lock 内等待与 GPU 执行无法在本 trace 中拆分。
- **GPU sync 没有独立时间戳**。`gpu_evidence` 为 `torch_cuda_synchronize`；`complete_mono_ns` 是 sync 完成点，但 `render_return` 只比它晚 0.07–0.12 ms，所以 GPU sync 基本就是 render span 的主体。
- **map commit 未到达**：0 个 commit，因而没有 map cost、没有 `commit_accepted`、没有 map-lock 等待时间。
- **publish 未到达**：0 个 local publish event，因而没有 call/return 年龄，也没有外部 ACK。

因此本轮不能回答“lock wait 占多少、GPU 占多少”的精确拆分；但可以确定：**在 122/129 的 admission 后路径上，问题甚至不在 render，而是在 claim 之前就已经超过 100 ms；在 6 个到达 render 的路径上，render span 又追加了 9–119 ms，全部越过 deadline。**

---

## 4. 指标 3：原始 R4 服务门（5 s 暖机 / 1 s / 95%）

来源：`analysis/service_runtime.json` 的 `service_gate_95`；协议为 `ready+5s <= receive < finish`、deadline 1 s（含）、通过阈值 95%。未使用 flow_integrity，未使用 probe 子集。

| 版本 | timely | mature | ratio | gate | 备注 |
| --- | ---: | ---: | ---: | --- | --- |
| 旧基线 | 6 | 337 | **1.7804%** | fail | `docs/stage6/tmr_preflight/tm_service_runtime_run_report.md` |
| 本次 | **3** | **348** | **0.8621%** | **fail** | 3/348 = 0.008620689655172414 |

本次补充状态：

```text
window_complete=false
window_sec=134.449547127
mature_uncompleted=222
excluded_last_second_by_receive=3
final_duration_right_censored=true
```

解释边界：

- 这不是完整窗口的 95% 通过；窗口右删失，222 个 mature-uncompleted 按协议计为未 timely，因此 `gate=false`。即使把右删失全部视为潜在成功，也不能据此宣布通过；本报告不做这种推断。
- 本次 3 个 timely 是原始 R4 训练 occurrence 的服务结果，**不是动态发布成功**。动态侧实际为 0 次 publish。
- 与旧 6/337 相比，新结果更低（约为旧比率的 48.4%），且两者都远低于 95%。

---

## 5. 最早断点

按“接纳 → 原子 matched-cloud 绑定 → 来源 unknown → candidate → 同 cell 确认”的顺序：

| 环节 | 数量 | 结果 |
| --- | ---: | --- |
| accepted cameras | 418 | 进入 admission 判定 |
| admission/source 拒绝 | **289** | 233 `source_unknown`（train，missing bag record provenance）+ 7 `invalid_pair_source`（train，同一缺失 provenance）+ 49 `split_not_train`（test，正确的 split 排除） |
| 进入 scheduler 的 offers | 129 | 只有 129/369 个 train-side camera 进入 |
| claim 前过期 | **122** | 年龄 109.3–1235.9 ms，median 231.5 ms；全部 >100 ms |
| 实际 claim/render | 6 | 6 个 render，6 个 `render_deadline` |
| 同 cell 确认 | **0** | 未到达 |
| map commit | **0** | 未到达 |
| publish | **0** | 未到达 |

### 5.1 第一层：来源/绑定硬断点

- **233 + 7 = 240 / 369 个 train-side camera（65.0%）** 在 admission 阶段被拒绝。
  - 233 为 `source_unknown`，classification 明确为 `missing bag record provenance`。
  - 7 为 `invalid_pair_source`，classification 同样是 `missing bag record provenance`。
- 另有 49 个 test frame 被 `split_not_train` 拒绝；这是预期行为，不是缺陷。
- 这是**来源/绑定问题**，不是 0.1 s 超时；它直接决定了大部分 observation 连 candidate 都不会产生。

### 5.2 第二层：admitted 后的 claim 延迟

- 129 个 offers 中，**122 个在 claim 前已超过 100 ms**（age 最小 109.3 ms，中位 231.5 ms，最大 1235.9 ms）。
- 只有 6 个被 claim 并 render；剩余 1 个在 shutdown 时仍未产出（129 − 122 − 6 = 1）。
- 这 122 个从未进入 render，也从未进入 same-cell confirmation，因此不是“已确认但过期未发布”。

### 5.3 第三层：render deadline

- 6 个 render 全部完成，但 `recv→return` 为 **104.49–172.33 ms**，全部超过 100 ms；最接近的 `dynamic:35` 晚 4.49 ms。
- 其中 `dynamic:35` 的 candidates=0；其余 5 个 candidates 为 12–321。由于 deadline 先触发，candidate 是否足够没有进入 commit/confirmation 判定。
- 6 个都在 map commit 前以 `render_deadline` 结束；**same-cell confirmation 从未发生**。

### 5.4 结论边界

- 不能说“render 是唯一瓶颈”：122/129 在 claim 前就过期；6/6 到达 render 的样本里 render 又追加了 9–119 ms。
- 不能说“candidate 不足”：5/6 有非空 candidates，但 deadline 先截断；只有 1/6 为 0。
- 不能说“clear 通过”或“零 timeout 通过”：`gate_attempts=0`，没有任何 publish/clear 调用。
- 不能说“本地 return 成功”：没有任何 local return；更没有任何外部 ACK。

### 5.5 结构性观察

- 本次 1,451 次 `optimizer_lock_acquired` 发生在 138.63 s 内，间隔 p50 约 **80.0 ms**、p95 约 **227.2 ms**（`analysis/d3_metrics.json` 的 `train_cadence`）。
- 6 个到达 render 的 `recv→accept` p50 为 **80.82 ms**，与主循环节奏同量级。也就是说，cloud 到达后等待下一次训练循环接纳，本身就可能吃掉几乎整个 0.1 s 预算。
- 这解释了为什么“把 render 优化到 0”也不够：122 个 observation 在 claim 前已经过期。要满足 95% 的 0.1 s 服务，必须把 recv→accept→claim 从“每轮训练轮询”改成事件驱动/优先级路径，或者重新定义预算起点；仅优化 GPU render 不足以解决。

---

## 6. 为什么没有第二次真实运行

- 本轮已使用 **1/3** 次真实 launch；未做参数扫描、未扩队列、未延长预算。
- 现有生产 trace 已经给出决定性的最早断点：0 commit、0 publish、0 非空；122/129 在 claim 前过期，6/6 render return 超 100 ms。
- 当前 trace 缺少 lock-wait 与 GPU sync 的独立拆分。补齐它们需要再跑一次真实回放，但**不会改变本轮结论**：
  - 122 个 observation 根本没到 render；
  - 6 个到了 render 的样本即使把 lock wait 归零，仍有多个（如 `dynamic:27`、`dynamic:1`、`dynamic:51`）因 render 本身超预算；
  - 0 commit 意味着 same-cell/map/publish 的下游拆分没有因果意义。
- 因此没有为了“多拿样本”而重跑；剩余 2 次授权保留给下一次有明确代码修复（provenance + 事件驱动 claim）后的验证。

---

## 7. 下一步技术方向（不在本轮实施）

1. **先修 provenance 硬断点**：233 个 `source_unknown` + 7 个 `invalid_pair_source` 都指向 `missing bag record provenance`。需要检查 cloud record 与 `bag_provenance.next()` 的对齐，确保 matched-cloud binding 的 `input_provenance` 非空，而不是把噪声当成 0.1 s 延迟。
2. **把 recv→accept→claim 变成事件驱动/优先级路径**：当前主循环间隔 p50 ~80 ms，p95 ~227 ms；122/129 在 claim 前过期。仅靠每轮 poll 无法达到 0.1 s 的 95%。
3. **单独量化 render budget**：render span p50 43.74 ms、max 119.46 ms；即使 pre-render 归零，仍有样本超 100 ms。下一次若做优化，应最小补 `lock_wait` 与 `gpu_sync` 两个 stamp，而不是扩大 trace。
4. **不要用 R4 1 s 服务门替代动态 0.1 s 结论**：本次 3/348 是原始训练 occurrence 的服务结果；动态发布为 0。两者必须分开报告。
5. **candidate 质量留到 deadline 修复后再判**：5/6 有非空 candidates，但在 deadline 前没有进入 same-cell confirmation；`dynamic:35` 的 0 候选也不能单独解释本轮全零。

---

## 8. 产物与可复现性

### 8.1 机器可读结果

| 文件 | 内容 |
| --- | --- |
| `output/s6/tmr_preflight/dynamic_order_live_run/analysis/run_manifest.json` | 运行身份、实际命令、基线/dirty delta、D2 合同、artifact 哈希 |
| `output/s6/tmr_preflight/dynamic_order_live_run/analysis/d3_summary.json` | 三项指标的高层汇总、配置、计数、最早断点、源证据哈希 |
| `output/s6/tmr_preflight/dynamic_order_live_run/analysis/d3_metrics.json` | trace 事件、admission 分解、pending 年龄、6 条 stage 行、服务门 |
| `output/s6/tmr_preflight/dynamic_order_live_run/analysis/service_runtime.json` | 原始 R4 服务门、probe、map writes、observation chain |
| `output/s6/tmr_preflight/dynamic_order_live_run/run_result.json` | `ok=true`、`train_rc=0`、`publisher_rc=0`、terminal/handshake |
| `output/s6/tmr_preflight/dynamic_order_live_run/self_check.json` | 运行前输入/合同/锚点自检 |

### 8.2 原始运行证据

| 文件 | SHA256 |
| --- | --- |
| `.../ctl_s0/dynamic_order_live/trace.jsonl` | `3de335a988f13f98a3f16340717c347e613387ad108adeb3f0908d12e406fe6b` |
| `.../ctl_s0/r4/events.sqlite3` | `3d4c3c93200787ead5dc10c5a3c460dfb4544e0865263bf611650de30a44df7b` |
| `.../ctl_s0/service_runtime/summary.json` | `5846ff39ffcac42114767f48c96160dd46f862e632c55f6e31fc51417a9828aa` |
| `.../ctl_s0/model/tmr_r3/terminal/manifest.json` | `8ef4c88266346b41a2e636a5b554da2875d1ad98a74c39bb6a433ff095b79a73` |
| `scripts/tm_dynamic_order_live_run.py` | `1508d6fcd2330304314c6999a0b9529a4647e581a06e6b4495f9a3e7db7b9d34` |

### 8.3 本轮独立 diff 与状态

- 运行前基线：`baseline/`（HEAD、branch、381 条 dirty status、tracked diff、关键源码副本、输入哈希）。
- 运行后源码/报告 diff：`analysis/d3_round_git_diff.patch`。
- 运行后完整 status：`analysis/git_status_after.txt`。
- 运行后关键源码哈希：`analysis/source_hashes_after.json`。
- 本轮没有 commit、没有 push、没有 reset；`plan.md` 未编辑。

本轮新增文件仅为：

```text
scripts/tm_dynamic_order_live_run.py
docs/stage6/tmr_preflight/tm_dynamic_order_live_run_report.md
```

`output/` 下的 attempt、trace、probe、analysis 均为运行产物，不作为源码提交。

---

## 9. 最终判定

| 项目 | 判定 |
| --- | --- |
| 真实运行 | **成功完成 1 次**（`train_rc=0`、`publisher_rc=0`、terminal/handshake ok） |
| 有效同 cell 确认非空发布 | **0** |
| 原始 recv ≤100 ms 的 publish call/return | **0/0**（无 publish 调用） |
| 原始 recv ≤100 ms 的 render return | **0/6** |
| confirmed-but-expired-unpublished | **0**（从未 confirmed） |
| 0.1 s 动态预算 | **失败**：122/129 在 claim 前过期；6/6 render return 104.49–172.33 ms |
| 原始 1 s/95% 服务门 | **失败**：3/348 = 0.8621%，低于旧 6/337 = 1.7804% |
| 最早断点 | **admission/source**：240/369 train-side 缺 provenance；其次是 claim 前 100 ms 过期；再次是 render deadline |
| 下一轮授权 | 剩余 **2** 次真实 launch；本轮未用尽，未为样本重跑 |
