# RUN-END-A/B 收尾缺陷定位与最小修复报告

日期：2026-10-22  
范围：plan.md §12.8.25.1 的 RUN-END-A（关闭次序与迟到回调）和 RUN-END-B（截止地图写入契约）。  
本批不读取其他阶段原始数据，不修改 `plan.md` / `review.md` / 旧 evidence，不启动 GPU，不重跑 N5。  
证据基线：`output/s6/tmr_preflight/post_n5/baseline/`。HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，分支 `code-advice-priority-implementation`，dirty/untracked（非 output）478 个路径；基线 patch SHA256 `de18db54d5542f41ea7298c29a5d7d21fd9abbfbfcfd8dd2e67a7e041617bb94`。

## 1. 已证实的失败事实（仅当次 attempt）

正式 attempt：`output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z`。

- `ctl_s1` 训练进程 `train_rc=-11`，publisher `-15`；`n5_s1` 未启动。
- `ctl_s1` terminal 的 `pointcloud_extend`：
  - submit/start = deadline − 25.221381 ms；
  - completion = deadline + 32.915560 ms；
  - 写入耗时 58.136941 ms；
  - `map_epoch 1351 → 1352`；
  - `map_mutation_after_deadline=true`，`overrun_contaminated=true`。
- 该跨截止写入发生在 terminal/R4 close 之前，属于已提交工作在完成时越界。按预注册保持污染，不回滚时间戳、不延长 139.869257 s、不重标终点。
- 457 行 closed-DB traceback 出现在 `ros_bridge.py` 的 `_flow_receive` / `sync_callback` / `pc_callback`，即 `r4_flow.close()` 之后仍到达的 ROS 回调。SIGSEGV 发生在更晚的解释器/native teardown；没有 native stack，**根因未确认**。本报告只证明 Python 生命周期缺陷，不声称 SIGSEGV 已修复。

## 2. 资源所有者与回调依赖（修复前）

| 资源 | 所有者 | 谁会写 | 关闭点 | 已观察缺陷 |
|---|---|---|---|---|
| ROS 订阅（image/odom/cloud） | `SLAMDataBridge` | ROS spinner 线程 | 无显式关闭 | loop 结束后仍可进入 `_flow_receive` / `sync_callback` / `pc_callback` |
| `FlowLedger` sqlite | `train_slam.py` 的 `r4_flow` | bridge 回调、Provider ingest、训练循环 | `r4_flow.close()` | close 后无 gate；迟到 `event()` 直接访问 sqlite |
| `BoundaryLedger` sqlite | `R3Probe` | Camera/Point Provider、训练循环 | `R3Probe.close()` | Provider 线程未确认停止前可能已被关闭 |
| `keyframe_queue` | `SLAMDataBridge` → `CameraProvider` | bridge 回调 | 无 | 关闭后回调仍可入队 |
| `pointcloud_queue` / `_pc_cache` | `SLAMDataBridge` → `PointCloudProvider` | bridge 回调 / ingest | 无 | 关闭后回调仍可写缓存 |
| 训练地图（`gaussians`） | 训练线程 + PointCloudProvider | `densify/prune/reset/extend` | 无独立 close | Provider 可在 terminal 之后提交写入 |

## 3. RUN-END-A 实现（最小接线）

### 3.1 `utils/tmr_flow.py`

- 新增 `FlowLedger.closed`、`rejected_events`、`rejected_summary()`。
- `event()` 在 closed 后不触碰 sqlite：记录 `{stage, occurrence_id, monotonic_ns, reason='ledger_closed'}` 并返回带 `dropped=true/event_id=null` 的回收对象。
- `new_occurrence()` 在 closed 后返回 `None` 并计数。
- `close()`：
  - 幂等；第二次返回同一 assessment 缓存，不重写 evidence 文件；
  - 在锁内写入 `whole_card_sampling_summary` / `run_end`、快照 rows，然后置 closed；
  - closed 之后任何 `event()` 只计数不写库；`integrity_service.json` 增加 `late_events` 摘要。
- 新增 `ShutdownIncomplete` 共享异常。

### 3.2 `ros_bridge.py`

- 新增 callback admission gate：
  - `_enter_callback(kind)` / `_leave_callback()` / `_run_callback()`；
  - `_flow_receive`、`sync_callback`、`pc_callback` 均改为 gated wrapper；
  - gate 关闭后到达的回调直接返回，并按 kind 累计 `late_callbacks`，不访问 flow、reader、queue。
- 新增 `stop_accepting(timeout=5.0)`：
  - 先置 `_accepting_callbacks=False`，再 `unregister()` `img_sub` / `odom_sub` / `pc_sub`；
  - 用 `Condition` 等待 `_callbacks_active==0`；
  - 超时抛 `ShutdownIncomplete('bridge_callback_drain_timeout ...')`；
  - 重复调用幂等；等待时不持有 flow/reader 锁。
- 新增 `callback_stats()`：`active`、`accepting`、`late`、`late_total`、`stop_timeout_sec`。

### 3.3 `scene/__init__.py`

- `CameraProvider.stop_ingest(timeout=5.0)` 与 `PointCloudProvider.stop_ingest(timeout=5.0)`：
  - set stop event + join；
  - 线程仍存活时抛 `ShutdownIncomplete`，禁止后续关闭 ledger/reader；
  - `shutdown()` 复用 `stop_ingest`，不再使用无错误暴露的 2 s join。
- `CameraProvider.shutdown()` 关闭 `self._probe`（`frame_identity_probe`）与 history，**不关闭** `self._r3_probe`。R3 probe 由 `train_slam.py` 在两个 Provider 消费者都停止后统一 `r3_probe.close()`。
- `train_slam.py` loop 结束后实际顺序：
  1. `bridge.stop_accepting(5.0)`；
  2. 两个 Provider `stop_ingest(5.0)`；
  3. `measurement_stop`；
  4. terminal capture；
  5. 原有 post-loop 评测/统计；
  6. `camera_provider.shutdown()` → `point_provider.shutdown()` → `r4_flow.close()` → `R3Probe.close()` → lifecycle close。
- 两处启动超时早退保持 `camera_provider.shutdown(); point_provider.shutdown()`，然后才 `r3_probe._event(...)` / `r3_probe.close()`。Reviewer 最终报告已确认：`_probe` 是 frame-identity，不是共享 R3，因此该早退路径不存在共享 R3 closed-writer 缺陷；早退未调用 `bridge.stop_accepting()` 仅列为非阻断 N1，本 revision 不修。
- 任一步 `ShutdownIncomplete`：
  - 记 `shutdown_incomplete` 事件与 `terminal_missing(reason='shutdown_incomplete')`；
  - 立即以非零退出，**不关闭** R3/R4 ledger、不进入 terminal 成功路径。停止后臂由 runner 现有规则处理。

## 4. RUN-END-B 实现（截止地图写入契约）

### 4.1 状态图

```
提交请求
  ├─ now >= deadline → map_write_rejected(submitted_after_common_deadline)
  │                     不进入 mutation ledger，不执行写
  └─ now <  deadline → 允许提交
                         ↓
                      实际写（可能跨截止）
                         ↓
                      end_map_mutation
                         ├─ completion <  deadline：in_window=true, crossed=false
                         └─ completion >= deadline：in_window=false,
                                                    crossed=true,
                                                    map_mutation_after_deadline=true,
                                                    overrun=true，禁止假通过
                         ↓
                      terminal capture（只读一次，缓存 digest/epoch）
```

### 4.2 `utils/tmr_boundary.py`

- 新增 `R3Probe.map_write_allowed()`，供训练循环在进入 densify/reset/dynamic_prune 前判断。
- `begin_map_mutation()`：
  - 记录 `submit_monotonic_ns`、`submitted_after_deadline`、`allowed`；
  - 截止后首次请求写入 `map_mutation_rejected`，进入 `_map_write_rejections`，不进入 `_map_mutations`；
  - 截止前已提交的 token 保持 `allowed=true`，允许完成时被标污染。
- `end_map_mutation()`：
  - 只处理 `allowed=true` 的 token；
  - 记录 `submit/crossed/in_window/map_epoch_before/after`；
  - `crossed_deadline` 仅在 submit < deadline 且 complete >= deadline 时为 true；
  - 保持 `map_mutation_after_deadline` 与 `overrun_contaminated` 的旧语义。
- `map_mutation()` 对 rejected token 不再调用 end，避免把“未发生的写”记成 mutation。
- `capture_terminal()` manifest 增加：
  - `map_write_rejections` / `map_write_rejection_count`；
  - `snapshot_epoch`（与 `map_epoch` 同值，显式命名）。
- terminal capture 保持幂等：第二次返回同一 `_terminal` 缓存，不再写第二份 manifest/CSV。

### 4.3 Provider 写点

`PointCloudProvider._map_write(kind)` 的四个写点（locked bootstrap/extend、lockfree bootstrap/extend）在进入实际写前检查 token：

- `allowed=false` → emit `cloud_outcome(reason='map_write_rejected_after_deadline')`，直接返回；
- 已有 `_measurement_closed()` 预检查保持不变，形成双重复核。

训练循环三个主写点（densify_and_prune / opacity_reset / dynamic_prune）在外层条件加入 `r3_probe.map_write_allowed()`，并在 `with _mutation_scope as _mutation_token:` 内再次检查 token：`allowed=false` 时跳过 body；截止后不提交新 mutation。

## 5. CPU 定点反例与结果

命令（无 GPU；`CUDA_VISIBLE_DEVICES=""`）：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_run_end.py
```

结果：7/7 pass。

| 反例 | 覆盖 | 结果 |
|---|---|---|
| `case_ledger_close_is_terminal` | close 幂等、close 后 event 不写库、late 计数、events.jsonl 不含 late 事件 | pass |
| `case_inflight_callback_blocks_shutdown_and_late_callback_is_rejected` | 持有一个回调时 `stop_accepting` 阻塞；释放后完成；close 后迟到回调仍被 gate，不触碰 closed DB | pass |
| `case_shutdown_timeout_and_idempotent_retry` | worker 不退出 → `ShutdownIncomplete`；释放后重复 stop 幂等 | pass |
| `case_provider_join_timeout_and_normal_stop` | Provider 线程不退出 → `ShutdownIncomplete`；正常退出可 join | pass |
| `case_map_write_contract` | 截止前完成、跨截止完成、截止后请求、重复 capture、单 terminal event、单 snapshot epoch | pass |
| `case_provider_rejects_post_deadline_write` | 绕过前置 deadline guard，直接命中 write token：不 bootstrap/extend | pass |
| `case_rejected_token_does_not_execute_body` | Reviewer run_end_b：rejected token 不执行 body；AST 检查三处训练 mutation 的写体都在 guard 的 else 分支；terminal 记录 rejection | pass |

手工复核：

- `scripts/test_tmr_v2.py --out /tmp/opencode/tmr_v2_result.json`：21/22 通过；唯一 error 是既有的 `test_production_conversion_hash_matches_camera_identity` 在本机 `CUDA_VISIBLE_DEVICES=""` 下调用 `.cuda()` 失败，与本批改动无关。跨截止 mutation 旧测试仍通过。
- `utils/tmr_flow.py`、`utils/tmr_boundary.py`、`ros_bridge.py`、`scene/__init__.py`、`train_slam.py` 均通过 `py_compile`。

## 6. 限制与未确认项

- 无 native stack：SIGSEGV 根因仍为“未确认”。CPU 通过只证明关闭协议和写入契约，不证明 native teardown 安全。
- 5 s join 为 Planner 初值；本批没有真实 GPU 收尾耗时分布，不能据此调整。
- 跨截止写入仍可能发生（已提交工作不可抢占）；本批只保证“截止后不再新提交、跨截止不假通过、可审计拒绝”。
- `ctl_s1` 的污染结论不变；本批没有回滚、没有补跑、没有延长预算。
- `R3Probe.close()` 由 `train_slam.py` 在两个 Provider 消费者停止后统一调用；本批没有新增真实 GPU 终态验证。启动早退路径的共享 R3 所有权由 Reviewer 最终报告确认无缺陷（B2 撤回）。

## 7. Revision1 受限返工（2026-10-22）

按 Reviewer 最终报告 `tm_post_n5_independent_review.md` 收口：只修 B1（训练循环 rejected token body），保留 RUN-END-A 正常路径；早退共享 R3 缺陷已由 Reviewer 撤回（B2），不作为本 revision 的修复项。未重做 KF-D 计数、未实现 AUX 候选/40 资产、未启动 GPU。

### 7.1 RUN-END-A 复核结论

- Reviewer 最终报告确认：`CameraProvider._probe` 是 `frame_identity_probe`，不是共享 R3；`shutdown()` 关闭它不触碰 R3。
- 两处启动早退仍为 `camera_provider.shutdown(); point_provider.shutdown()`，随后才 `r3_probe.close()`；不存在共享 R3 closed-writer 缺陷。
- 早退未调用 `bridge.stop_accepting()` 仅列为非阻断 N1；本 revision 不做非阻断加固。

### 7.2 RUN-END-B rejected token body（B1）

- 反例：外层 `map_write_allowed()` 通过后 deadline 变化，`begin_map_mutation()` 返回 rejected token，但三处训练写点仍执行 body；`_map_mutations=0`，terminal 未标污染。
- 修复：三处训练写点（`densify_and_prune` / `opacity_reset` / `dynamic_prune`）全部改为：

```python
with _mutation_scope as _mutation_token:
    if _mutation_token is not None and not _mutation_token.get('allowed', True):
        # rejected request: no body, already recorded in map_write_rejections
        ...
    else:
        <map write>
```

- 语义：截止后首次请求不执行写；`map_write_rejection_count` 可审计；因为未发生写，不把 rejected 请求伪标成 `map_mutation_after_deadline`。截止前已提交、完成时越界的写仍标污染（旧契约不变）。
- 回归：`case_rejected_token_does_not_execute_body`：body 未执行、`_map_mutations=0`、rejection=1、terminal `map_write_rejection_count=1`；AST 检查三处生产写点均绑定 token、写体位于 guard 的 else 分支，且无裸 `with _mutation_scope:`。

### 7.3 精确测试

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_run_end.py
```

结果：7/7 pass。首版 patch/report/review 证据保留在 `output/s6/tmr_preflight/post_n5/revision1/`。
