# SVC-D1 首轮审查返工（revision 1）

- 日期：2026-10-23
- 角色：Coder（仅定点修订 D1-F1 至 F6、F9 及 F7/F8 文档勘误）
- 输入：`plan.md` 末尾 SVC-D1、`tm_dynamic_order_design_report.md`、`tm_dynamic_order_design_review.md/json`、首版 `dynamic_order_design/` 证据
- 边界：未启动 ROS/GPU/bag/train/renderer，未重跑旧 SVC-F/STOP/fixed40，未改 `plan.md`、旧报告、旧 review、旧冻结包或原 dirty 基线，未 commit/push

## 0. 结论与完成边界

本轮只完成 **设计与 CPU 原型 revision 1**，不宣称 SVC-D1 完成、不宣称 live 接线完成、不宣称动态候选质量或 0.1 s 服务预算已改善。`live_implementation_ready` 仍为 **false**。首版 `dynamic_order_design/` 未覆盖，revision 1 证据在 `dynamic_order_design/revision1/`。

首轮 review 的 F1–F6、F9 定点缺口已修；F7 已在本文更正表述；F8 以本轮机器结果的 **38 项**为准。核心调度、1 active + 1 pending、4096 ID 缓存、512 行尾环、3 hits/0.5 s/0.01 s/0.05 s/0.1 s/4 s 与停止预算保持不变。

## 1. F1：入口放在 split 解析与真正 train 接纳之后

设计入口明确为：

```text
CameraProvider._resolve_frame_split(cam)
  → is_test_frame = (split == 'test')
  → CameraProvider._append_accepted_camera(cam, is_test_frame, ...)
  → 仅当 split == 'train' 且 accept_train 已发生
  → admit_train_frame(...) 真实数据驱动许可
  → scheduler.offer(...)
```

不是“camera↔cloud 配对之后”字面，也不是“已接受 Camera”笼统表述。`_append_accepted_camera` 同时接纳 test，因此必须再显式要求 `split == 'train'`、`accept_event == 'accept_train'`、`is_test_frame is False`、`history is False`、`accepted is True`。

`utils/dynamic_order.py::admit_train_frame` 现在默认拒绝：

| 输入 | 结果 |
|---|---|
| test / 非 train split | `split_not_train` |
| held-out split | `heldout_not_train` |
| history 视图 | `history_not_train` |
| 未经 accept_train | `not_accepted` |
| unknown provenance/classification | `source_unknown` |
| future classification | `source_future` |
| 非 admitted 分类 | `source_not_admitted` |
| run/hash 不匹配 | `source_run_mismatch` / `source_hash_mismatch` |
| 字段不完整/不一致 | `source_identity_invalid` / `source_identity_mismatch` |

### 实际字段映射（不猜字段）

已核对生产接点：

- `scene/__init__.py::_keyframe_to_camera` 初始化 `cam.lidar_input_provenance = None`。
- `CameraProvider._ingest_loop` 在真实 LiDAR 匹配后调用 `self._bridge.get_lidar_provenance(query_ts=..., max_dt=...)`。
- `ros_bridge.py::get_lidar_provenance` 返回 `best.get('input_provenance')`，即 `BagRecordProvenanceReader._as_provenance` 的 record-level dict。
- 该 dict 的实际字段为 `schema`、`scope='bag_record'`、`input_id`、`bag_run_id`、`bag_sha256`、`bag_record_index`、`bag_progress_sec`、`publication_time`、`components`、`reason`。
- 现有来源分类状态来自 `BoundaryLedger.classify('cloud', {'input_provenance': ...})['status']`，状态为 `admitted` / `unknown` / `future`。

revision 1 的 `source_permission_from_lidar_provenance` 只接受 `scope='bag_record'`、完整 run/hash/record/progress/publication 字段，并要求分类行 `status='admitted'` 且 `input_id`/`bag_record_index` 与 provenance 一致；生成冻结 `SourcePermission` 与 SHA-256 `digest`，绑进 offer/commit。

这里没有新增或承诺已有生产 adapter：D2 必须在唯一入口调用现有 `BoundaryLedger.classify` 并把结果传给 `admit_train_frame`。原型只证明“完整未知/未来/错误 run/hash 不因任意 `source_permitted=True` 而通过”。

## 2. F2：唯一 controlled commit 与 unknown 端到端不写

新增 `commit_admitted_observation` 是 revision 1 中唯一会调用 `DynamicVoxelMap.update` 的新 helper。它在同一 scheduler 临界区内检查：

1. `FrameAdmission` 已允许且 source permission 为 admitted；
2. active token 存在且等于传入 item；
3. permission digest、frame occurrence/uid、camera/pair source 与 admission 一致；
4. evidence 通过真实 `validate_evidence`，且 evidence id/source/receive/pair 与 item 一致；
5. 原始 cloud `recv_mono_ns` 仍在 0.1 s 内；
6. 通过现有 `StopGate.try_begin(..., allow_unbound=False)` 后，才调用真实 `DynamicVoxelMap.update`。

没有修改旧通用 map API，也没有复制 map 算法。CPU 反例使用真实 `DynamicVoxelMap`、真实 `build_evidence`、真实 `StopGate/run_guarded` 和新 helper，不 mock 被测 helper。

### 覆盖与限制

- 完整格式、unknown provenance 的 evidence 实际贯穿 `offer` → `claim` → `commit`：offer 返回 `source_not_permitted`，claim 为 `None`，commit 不写，map cells/latest 不变。
- 遮挡 unknown 输入（同一完整 evidence 形状）不会被伪作静态否证；不调用 map update，不刷新 `latest_observation_ts`，之后复动仍需三次新 hit 才能重新确认。
- **防护范围仅限新 ordered 入口**。D2 必须保证旧随机动态路径与新入口不会对同一 occurrence 重复写；不能宣称任意绕开该入口直接调用 `DynamicVoxelMap.update` 已受保护。
- D2 仍需在真实 CameraProvider/训练锁序中落实：唯一 offer 调用点、permission 分类、UID pin/lease/逐出合同、StopGate 与 CUDA completion 生命周期。

## 3. F3 / F9：cell 摘要与 hit 窗口

`DynamicOrderAudit._cell_rows` 先读取原始摘要数量，再截到 64：

- 显式 `cell_summary_total` 缺失时，`cell_summary_total` 取原始数量；原始数量 > 64 时 `cell_summaries_truncated=true`。
- 显式 total 小于原始数量时，记 `cell_summary_total_conflict=true`、`cell_summaries_incomplete=true`，`cell_summary_total` 以已知原始数量为下界，并计 `cell_summary_total_conflicts`。
- 显式 total 大于已提供行数时，视为已预截断，`cell_summaries_truncated=true`。
- 行内明确 `cell_summary_scope='candidate_touched_unique_keys'`，不是全部 confirmed cell；`cell_summary_capacity=64`、`cell_summary_source_count` 同时落盘。

`summarize_touched_cells` 增加显式 `window_reference_ts`（未传时取 map 当前 `latest_observation_ts`）。`hits_in_window` 只统计 `[reference - observation_window_sec, reference]` 内的 observation，不再用未 trim 的 `len(observation_ts)`；行内同时记录 `window_reference_ts`、`window_start_ts`。CPU 反例在 10.60 静默点对 10.00/10.03/10.06 的三个旧 hit 返回窗口内 0，而总 hit/首末 source/span 仍保留。

## 4. F4：审计 I/O 失败不穿透受控工作

`DynamicOrderAudit` 的 `write` 与 `flush` 均捕获 `OSError`：

- 置 `trace_error=1`、`trace_incomplete=1`，记录 `trace_stop_reason='io_error_write|flush'` 与截短的 `trace_error`；
- 关闭失败 stream，`record()` 不抛异常；
- 后续 `close()` 仍尝试写 terminal sidecar，sidecar 标 incomplete；写 sidecar 失败本身也只产生 incomplete，不覆盖历史。

CPU 反例分别注入真实 `OSError('disk full')` 与 flush 失败，均无异常穿透，`trace_rows=0`、incomplete/error 置位。

## 5. F5：排他创建、预算与持久终止标记

- trace 文件默认用 `xb` **排他创建**；已存在路径直接 `FileExistsError`，不追加、不覆盖历史。
- 因而是每次运行新文件的预算：JSONL `trace_rows`/`trace_bytes` 就是该文件真实新增行/字节，仍受 200,000 行 / 128 MiB 冻结上限约束。
- 另写 `<trace>.terminal.json` sidecar（最多 1 KiB，独立于 JSONL 的 200k/128MiB 计数器），记录 `trace_complete`、rows/bytes、max、停止原因与 IO error。只读消费者用 `read_trace_terminal`；**缺失或非法 marker 一律视为 incomplete**。
- 小预算等价边界已测：`max_rows=2` 写 2 行后停止；`max_bytes=10` 一行也写不下时 0 行、sidecar 标 `budget_bytes` incomplete；未写满 128 MiB。

## 6. F6：complete 原子化

`complete()` 在同一把锁内完成 token 校验、freshness 校验、active 清空与 counters 更新，不再先 `active_is_fresh()` 再二次加锁。并发 `complete` 只有一个成功；并发 `complete`/`cancel_active` 也只有一个赢家，`completed + cancelled` 不重复计数。1 active + 1 pending、4096 ID、512 tail、0.1 s 阈值未变。

## 7. F7：UID lookup 表述更正

现有 `scene/__init__.py::get_cameras_by_uids()` **已经存在**，能按 `frame_uid` 返回 train/test 快照；history 模式返回 `CameraHistoryView`。缺少的不是查询 API，而是：

- 原子 pin/lease（从解析到 render 完成期间防止窗口淘汰）；
- consume/eviction 通知；
- scheduler 专用 `resolve_for_consumption()`、锁序与逐出语义；
- 对 test/history 结果的 split 门约束。

因此 D2 应写“增加原子 pin/lease 与逐出合同”，不应再写“UID 解析 API 不存在”。

## 8. CPU 结果与可重放证据

命令：

```bash
python scripts/test_dynamic_order_design.py
```

revision 1 机器结果：**38/38 PASS，0 failed**（`output/s6/tmr_preflight/dynamic_order_design/revision1/cpu_results.json`；stdout 另存 `cpu_output.txt`，不纳入自身 hash 清单）。旧报告的“16 项”是过期文字；本轮以 38 为准。

检查覆盖：

- train/test/held-out/history/unaccepted/unknown/future/run-hash 许可门；
- 冻结 permission digest 与 unknown 完整 evidence 的 offer/claim/commit 不写；
- 遮挡 unknown 不写负证据、复动重新三 hit 确认；
- 1 active + 1 pending、pending 替换保留原 receive 年龄、100 ms pending/active 过期；
- 同 header 不同消息、近期 ID 改 stamp 重放、4096 逐出、512 tail；
- StopGate 后 controlled commit 不写；
- 65/64 cell 边界、pre-truncated 与 total 冲突、窗口外旧 hit；
- trace 行/字节预算、排他创建、terminal sidecar、缺 marker、write/flush OSError；
- concurrent complete 与 complete/cancel；
- 既有 publish gate 与真实 `DynamicVoxelMap`/`build_evidence`/`StopGate` 路径。

未覆盖（仍属 D2）：真实 ROS 接线、GPU raster/queue、CUDA completion、训练选帧改变、真实 CameraProvider 锁序、0.1 s 可达性、动态候选质量、unknown provenance 根因。

## 9. 交付与基线

- 本报告：`docs/stage6/tmr_preflight/tm_dynamic_order_design_revision1_report.md`
- 修订源码：`utils/dynamic_order.py`
- 修订 CPU 检查：`scripts/test_dynamic_order_design.py`
- revision 1 证据目录：`output/s6/tmr_preflight/dynamic_order_design/revision1/`
  - `original_snapshot/`：修订前两源码文件与旧报告/review 快照
  - `source_snapshot_after/`：修订后源码快照
  - `pre_edit_manifest.json`：修订前文件与首版 patch 的程序生成 SHA-256/字节数
  - `revision1_task.patch`：相对修订前两文件的最小修复 patch
  - `patch_replay.txt`：首版完整 patch 与 revision 1 最小 patch 的重放结果
  - `cpu_results.json` / `cpu_output.txt`：38/38 机器结果与原始 stdout
  - `hash_manifest.json`：交付文件、源码快照、patch 与基线 patch 的程序生成 SHA-256/字节数（不含 stdout 和 manifest 自身）
  - `delivery.md`：简短交接

原 `dynamic_order_design/`、`dynamic_order_task.patch`、`dirty_tracked_diff_preflight.patch`、`dirty_status_preflight.txt` 未被覆盖；本轮只新增 revision1 目录与新报告。没有 commit/push。

## 10. 明确不宣称

- 不宣称 SVC-D1 完成、live 接线完成、GPU/0.1 s 预算可达、动态候选质量改善。
- 不宣称任意绕过新入口直接调用 `DynamicVoxelMap.update` 已被保护；D2 必须防止旧随机路径重复写。
- 不宣称 unknown provenance 根因；不重开 SVC-F/STOP/fixed40，不改 N0 训练选择。
- 不把 38 项 CPU 检查当作生产路径全覆盖；`live_implementation_ready=false` 保持不变。
