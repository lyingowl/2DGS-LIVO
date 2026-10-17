# SVC-D1 revision 1 独立复核

- 日期：2026-10-23
- 角色：独立 Reviewer（只读复核，不修改源码、plan 或旧交付）
- 复核对象：`tm_dynamic_order_design_revision1_report.md`、`utils/dynamic_order.py`、`scripts/test_dynamic_order_design.py`、`output/s6/tmr_preflight/dynamic_order_design/revision1/` 的 hash/patch/CPU 结果
- 边界：未启动 ROS/GPU/bag/train/renderer；未重跑旧 SVC-F/STOP/fixed40；未查询旧 unknown occurrence；未接 live；仅 CPU 复核、patch 重放和独立反例

## 0. 裁定

| 门 | 结果 | 说明 |
| --- | --- | --- |
| `design_ready` | **true** | F1 的 split/接纳门与 F2 的数据驱动来源许可已进入设计；F7 的 UID 表述已更正。D2 仍必须把入口放在真实 `_resolve_frame_split`/`accept_train` 之后，不能把本 helper 当作生产 adapter。 |
| `prototype_ready` | **false** | 核心 scheduler、F1/F2、F4、F6 和 F9 小预算回归通过；但 F5 仍有两个可复现的 sidecar 合同缺口，F3 的预截断 `cell_summaries_incomplete` 字段语义也与返工合同不一致。 |
| `live_implementation_ready` | **false** | 未接 live loop；GPU 新渲染成本、0.1 s 可达性、真实 CameraProvider 锁序/UID lease/CUDA completion 均未验证。 |
| `overall` | `prototype_revision_required` | 不是否定 D1 方向，也不是要求重开旧阶段；只需修 F5 的两个 sidecar 边界并澄清 F3 的预截断字段。 |

核心 38/38 CPU 检查仍可复现，且本轮独立反例确认 F1/F2/F4/F6/F9 的主路径成立；不能把 38/38 当作 F5 全部边界已关闭。

## 1. 输入与只读声明

读取：

- `plan.md` 末尾 SVC-D1 返工合同及 revision 1 交付进度
- `tm_dynamic_order_design_review.md/json`（首轮 F1–F9）
- `tm_dynamic_order_design_revision1_report.md`
- `dynamic_order_design/revision1/{hash_manifest.json,pre_edit_manifest.json,cpu_results.json,cpu_output.txt,revision1_task.patch,patch_replay.txt,delivery.md,source_snapshot_after/,original_snapshot/}`
- 首版 `dynamic_order_design/{dynamic_order_task.patch,dirty_tracked_diff_preflight.patch,dirty_status_preflight.txt}`
- 生产接点：`train_slam.py` 的 `DynamicVoxelMap`/候选 helper、`scene/__init__.py` 的 split/accept/UID 路径、`utils/evidence_clock.py`、`utils/stop_gate.py`、`utils/tmr_boundary.py`、`utils/tmr_handshake.py`、`ros_bridge.py`

未做：ROS/GPU/bag/真实 render、训练、调参、旧阶段重审、旧 unknown occurrence 查询；未修改 `plan.md`、旧报告、旧 review、旧冻结包、源码或原 dirty 基线；未 commit/push。

## 2. 交付完整性与可重放

| 项 | 结果 |
| --- | --- |
| revision 1 `hash_manifest.json` 19 个文件 sha256/字节数 | 19/19 与当前树一致 |
| `pre_edit_manifest.json` 8 个文件 | 旧报告/review/baseline 未变；两源码的 `original_snapshot` 与 pre-edit hash 一致 |
| 首版 `dynamic_order_task.patch` 在空目录重放 | 得到首版两文件 `89185f6d...`、`20dacee4...`，与 pre-edit snapshot 一致 |
| `revision1_task.patch` 在首版目录重放 | 得到当前两文件 `b6bc2224...`、`78591852...`，与当前树一致 |
| CPU 复跑 | `python scripts/test_dynamic_order_design.py`：38 passed / 0 failed；checks 与 limits 和 `cpu_results.json` 完全一致（仅计时字段不同） |
| 旧交付 | 首版 `dynamic_order_design/`、旧报告/review、dirty baseline 均未覆盖；revision1 只新增目录和报告 |

`patch_replay.txt`、`hash_verification.txt` 见证据目录。

## 3. F1：split/held-out/history/未接纳门

**结论：通过设计复核（D2 仍需真实接线）。**

- `admit_train_frame` 明确要求 `accepted=True`、`accept_event='accept_train'`、`split='train'`、`is_test_frame=False`、`history=False`；`test`/`heldout`/`history`/`unaccepted` 分别拒绝。
- 实际生产确有这样的接纳事件：`scene/__init__.py:434` 在 `_append_accepted_camera` 中发出 `accept_train`/`accept_test`；`_resolve_frame_split` 在 `scene/__init__.py:417`，split 判定在 `:781`，接纳在 `:808`。返工报告要求的“split 之后 + 真实接纳之后”与现有接点一致。
- 独立反例使用真实 `BoundaryLedger`：`utils/tmr_boundary.py:203-252` 的 `_classify_bag_record` 返回 `status='admitted'`、`input_id`、`bag_record_index`、`provenance_scope='bag_record'`；`source_permission_from_lidar_provenance` 要求该行与 provenance 的 `input_id`/`bag_record_index` 身份一致，并可另由 expected run/hash 约束，才生成冻结 `SourcePermission`。unknown/run mismatch 分别返回 `source_unknown`/`source_run_mismatch`。
- `utils/tmr_handshake.py:697-710` 的 `_as_provenance` 实际字段（`scope='bag_record'`、`input_id`、`bag_run_id`、`bag_sha256`、`bag_record_index`、`bag_progress_sec`、`publication_time`、`components`）与 helper 读取的字段一致，不是猜字段。

**D2 条件（不改变本轮 design_ready）：** helper 仍接收调用方给的 `split`/`accepted`/`is_test_frame`/`history` 布尔；D2 必须在真实 `CameraProvider` 接纳 adapter 中从 provider 状态派生这些值，不能由任意调用方传常量。`get_cameras_by_uids()` 已存在（`scene/__init__.py:393-402`），仍可能返回 test/history，D2 必须加 split 门和原子 pin/lease，不能直接用它绕过接纳。

## 4. F2：唯一受控提交与 unknown 不写

**结论：通过。**

- `utils/dynamic_order.py:561-665` 的 `commit_admitted_observation` 是本模块唯一调用真实 `voxel_map.update` 的新 helper（全文仅 `:637` 一处）；没有修改旧通用 `DynamicVoxelMap.update` API，也没有复制 map 算法。
- 同一 scheduler 临界区内依次检查：admission 允许且 permission admitted、active token、permission digest/frame occurrence/uid/camera source/pair source 与 admission 一致、真实 `validate_evidence`、evidence id/source/receive/pair 与 item 一致、原始 `recv_mono_ns` 仍在 0.1 s 内；然后才经真实 `run_guarded(..., allow_unbound=False)` 和真实 map 提交。
- 独立反例：
  - 完整格式、unknown provenance 的 evidence 经 `offer` → `claim` → `commit`：offer 返回 `source_not_permitted`，claim 为 `None`，commit 不调用 map，cells/latest 不变。
  - 有合法 active item 时，换 permission/frame 的 admission 返回 `admission_not_permitted`；换 evidence id/source 返回 `invalid_identity`；original receive age 超 0.1 s 返回 `active_expired`；三者均不写 map。
  - C 后 StopGate 返回 `stop_gate`，受保护 map 的 `latest_observation_ts` 不变。
- 报告已明确边界：只保护新 ordered 入口；D2 必须防止旧随机动态路径对同一 occurrence 重复写；任意直接调用旧 map API 不被本原型声明为受保护。本轮不把该边界当未声明的旧漏洞。

## 5. F3/F9：65/64、total 冲突、预截断、candidate-touched、hit window

**结论：主路径通过；一个字段语义残余（非数据安全阻断）。**

- 65 行、不传 total：`cell_summaries` 截到 64，`cell_summary_total=65`，`cell_summaries_truncated=true`，scope 为 `candidate_touched_unique_keys`；64 行不传 total 则为完整。
- 显式 total 小于原始行数：`cell_summary_total_conflict=true`、`cell_summaries_incomplete=true`、`cell_summaries_truncated=true`，总数为已知原始行数下界。
- 显式 total 大于已提供行数（预截断）：`cell_summary_total=20`、`source_count=10`、`cell_summaries_truncated=true`；但 `cell_summaries_incomplete=false`。若返工合同字面要求“预截断标 incomplete”，该字段仍未置位；因为 `truncated` 已显式为 true，不构成“完整假象”，本 review 将其列为字段语义残余，而不是数据安全阻断。
- `summarize_touched_cells` 只返回 candidate-touched keys，不扫描全 map；额外 cell 不会混入。`hits_in_window` 按显式 `window_reference_ts`（缺省为 map 的 `latest_observation_ts`）计算，10.60 时 10.00/10.03/10.06 的旧 hit 返回 0，而 `hits_total`/first/last/span 仍保留；行内 scope 为 `candidate_touched_unique_keys`。
- F9 的 200k 行/128 MiB 常量与 `min()` 上限存在；按用户指示未写满 128 MiB，只用小预算等价分支。小预算的行/字节停止、sidecar incomplete 均通过。

## 6. F4：审计 I/O 不穿透

**结论：通过。**

- `record()` 的 write/flush 均捕获真实 `OSError`；置 `trace_error=1`、`trace_incomplete=1`，关闭 stream，`record()` 不抛出；`close()` 仍写 terminal sidecar，标 incomplete。
- 独立注入 `OSError('disk full')` 和 flush 失败：两种情况下调用方均未收到异常，`trace_rows=0`、`trace_error=1`、terminal `complete=false`。

**边界说明：** `record()` 在 `json.dumps(..., allow_nan=False)` 阶段遇到 NaN 会抛 `ValueError`；`evaluate_publish_gate` 在 `no_confirmed_cells` 等分支返回 NaN 的 `publish_age_sec`/`source_age_sec`。这不是 F4 的 I/O 异常，但 D2 接线时必须把非有限年龄映射为 `null` 或在 `record` 内捕获，否则观察路径可能中断受控工作。该点不在本轮 F4 判定内，列为 D2 必做加固。

## 7. F5：排他创建、预算、终止标记

**结论：不通过（两个具体阻断 + 一个语义残余）。**

已通过：

- `xb` 排他创建；已有 JSONL 不覆盖、不改历史。
- 缺失 sidecar、非法 JSON、错误 schema 均 `complete=false`。
- 行/字节预算不超限；`max_rows=1` 写 1 行后停止，`max_bytes=line_bytes` 写 1 行且文件大小等于预算，不越界。
- sidecar 独立于 JSONL 预算：JSONL `max_rows=0/max_bytes=0` 时仍写 sidecar，且标 incomplete。
- 小预算等价边界（`max_rows=2`、`max_bytes=10`）走到停止分支，未写满 128 MiB。

### B1（阻断）：语义非法的 sidecar 被判为 complete

- 位置：`utils/dynamic_order.py:730-751`，关键行 `:746` `view['complete'] = bool(payload.get('trace_complete'))`。
- 反例：sidecar 内容
  ```json
  {"schema":"tmr-dynamic-order-trace-terminal-v1","trace_complete":"false"}
  ```
  `read_trace_terminal()` 返回 `complete=True`、`reason=None`。
- 合同要求“sidecar 缺失/非法不算完整”。字符串 `"false"` 不是合法 boolean，却被 `bool()` 当作真值。修复应要求 `payload.get('trace_complete') is True`，并对其余类型/矛盾字段（如 `trace_complete=true` 同时 `trace_error` 非空）返回 incomplete。

### B2（阻断）：声明的 1 KiB sidecar 预算未执行

- 位置：`utils/dynamic_order.py:950-990`；payload 含完整 `trace_path` 和 `terminal_path`，`:972-977` 只截断 `trace_error`，没有对最终 `data` 再做 `<= 1024` 检查。
- 反例：合法路径长度 832 字符（4 层 200 字符目录）时，`trace_terminal_marker_bytes=1986`，实际 sidecar 1986 B，而 `marker_budget_bytes=1024`；`TRACE_TERMINAL_MAX_BYTES=1024` 的声明不成立。
- 修复：sidecar 省略/截短两个路径字段，或在最终 `len(data) > 1024` 时写一个紧凑 fallback 并保证 `marker_budget_bytes` 与真实字节一致；若保留路径，必须把“1 KiB 仅适用于一定路径长度”写成明确边界，不能继续声称硬上限。因此 revision 1 报告 §5 的“最多 1 KiB”不能按字面引用，需随修复更正。

### B3（残余，非数据安全阻断）：预截断的 `incomplete` 字段

- 位置：`utils/dynamic_order.py:846-856` 计算 `truncated`，`:883` 只把 `cell_summaries_incomplete` 设为 `total_conflict`。
- 反例：10 行 + `cell_summary_total=20` → `cell_summaries_truncated=True`、`cell_summaries_incomplete=False`、`cell_summary_total_conflict=False`。
- 若合同把“预截断”也要求为 `incomplete`，应把 `cell_summaries_incomplete` 改为 `total_conflict or declared_total > source_cell_count or source_cell_truncated`；若保留当前语义，应在报告/字段合同中明确 `incomplete` 只表示 total 矛盾，截断由 `truncated` 表示。当前不会产生“完整假象”，因此不作为独立数据安全阻断。

## 8. F6：complete/cancel 原子性

**结论：通过。**

- `complete()` 在同一 `RLock` 临界区内校验 token、freshness、清 active 和计数（`utils/dynamic_order.py:513-532`）；`cancel_active` 同样在锁内（`:534-542`）。
- 独立压力：200 次双 `complete`，每次恰一个 `completed=True`；200 次 `complete` vs `cancel_active`，每次恰一个赢家；`completed + cancelled` 不重复。未观察到双完成或双取消。

## 9. 生产接点、live 与 D2

- 全树没有 `dynamic_order` 在 `train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、renderer、render/view 的引用；live loop 未接线。
- 报告明确 GPU 新渲染成本、0.1 s 可达性、真实 CameraProvider 锁序、CUDA completion 未知；`live_implementation_ready=false` 正确。
- 来源许可适配尚未接生产，符合 D1 原型边界；本轮不要求修改旧通用 map API。
- D2 仍必须实现：真正的 CameraProvider 接纳 adapter（split/accept 后唯一 offer 点）、train-only UID 原子 lease/逐出、GPU 完成与锁序、防止旧随机动态路径对同一 occurrence 重复写；保持 1 active + 1 pending、4096 ID、512 tail、3 hits/0.5 s/0.01 s/0.05 s/0.1 s/4 s 与停止预算；`live_implementation_ready` 在此之前保持 false，GPU 成本仍 unknown。

## 10. 明确不宣称

- 不宣称 SVC-D1 完成、prototype 已全部关闭、live 接线完成、GPU/0.1 s 预算可达或动态候选质量改善。
- 不宣称任意绕过新入口直接调用 `DynamicVoxelMap.update` 已被保护；不把可手工伪造的 Python 内部对象当作未声明安全边界。
- 不宣称 unknown provenance 根因；本轮未查询旧 occurrence，也未重开 SVC-F/STOP/fixed40。
- 不把 38/38 当作生产路径全覆盖；B1/B2 是本轮独立反例，B3 是字段语义残余。
- 不修改源码、plan、旧报告/旧 review/旧冻结包；本轮只新增 review 与证据。

## 11. 证据

`output/s6/tmr_preflight/dynamic_order_design_revision1_review/`

- `independent_checks.py`：只读复核脚本（CPU；临时文件；不启动 ROS/GPU/bag）
- `independent_checks.json`：全部独立检查结果
- `cpu_rerun.json`：38 项独立复跑原始 JSON
- `hash_verification.txt`：19 个交付文件、8 个 pre-edit 文件及快照的 sha256
- `patch_replay.txt`：首版 patch + revision1 patch 的两文件重放
- `blocker_repro.txt`：B1/B2/B3 的最小复现输出
- `reviewer_checks.txt`：命令、结果与边界摘要
- `review_evidence_manifest.json`：上述证据文件的 hash 清单
