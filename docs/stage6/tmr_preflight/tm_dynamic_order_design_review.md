# SVC-D1 独立复核报告

- 日期：2026-10-23
- 角色：独立 Reviewer（只读复核，不修改源码、plan 或旧交付）
- 复核对象：`tm_dynamic_order_design_report.md`、`utils/dynamic_order.py`、`scripts/test_dynamic_order_design.py`、`dynamic_order_design/` 的 hash/patch/CPU 结果
- 复核边界：未启动 ROS/GPU/bag/train/renderer，未重跑旧 SVC-F/STOP/fixed40，未做新实验；仅 CPU 复核、patch 重放和 R4 ledger 只读查询

## 0. 裁定

| 门 | 结果 | 说明 |
| --- | --- | --- |
| `design_ready` | **false** | 方向正确，但缺少明确的 train/test/held-out split 接纳门。报告把入口描述为“配对之后/已接受 Camera”，却没有定义“已接受”是否含 split；按“配对之后”字面会在 `_resolve_frame_split()` 之前，按“已接受”也会包含 `accept_test`。存在 held-out 帧经动态 map 影响训练的通路。 |
| `prototype_ready` | **false** | 核心 scheduler 在 19/19 CPU 检查中通过；但 audit helper 有可复现的 64-cell 静默截断、文件写异常外溢、per-run 文件上限/缺截断标记、`complete()` 并发竞态；“遮挡 unknown 不写”未被所交测试实际覆盖。 |
| `live_implementation_ready` | **false** | 未接 live loop；GPU 新渲染成本与 0.1 s 可达性未知；split/source/UID 生命周期和 audit 加固均未落地。 |
| `overall` | `revision_required` | 不是对 SVC-D1 方向的否定；是需要一轮定点修订后才能接受设计/原型，再进入 D2。 |

核心 scheduler 的 1 active + 1 pending、严格 source 水位、pending 替换保留原 receive 年龄、4096 ID 守卫、512 尾环、StopGate CPU 路径等主路径是成立的；本轮不把“19/19 通过”改写成“SVC-D1 完成”。

## 1. 输入、范围与只读声明

读取：

- `AGENTS.md`
- `plan.md` 末尾 SVC-D1 及“SVC-D1 交付进度（待独立复核）”
- `docs/stage6/tmr_preflight/tm_dynamic_order_design_report.md`
- `output/s6/tmr_preflight/dynamic_order_design/{task_hash_manifest.json,cpu_results.json,dynamic_order_task.patch,preflight_manifest.json,dirty_status_preflight.txt,source_snapshot/}`
- 交付源码 `utils/dynamic_order.py`、`scripts/test_dynamic_order_design.py`
- 必要生产接点：`train_slam.py` 的 `DynamicVoxelMap`/候选 helper、`scene/__init__.py` 的 CameraProvider/UID/split 路径、`utils/evidence_clock.py`、`utils/stop_gate.py`、`ros_bridge.py` 的 provenance lookup
- SVC-R 唯一 attempt 的 R4 ledger（只读 sqlite）

未做：ROS/GPU/bag/真实 render、训练、调参、旧阶段重审、修改 `plan.md`/旧报告/旧冻结包/源码。未 commit/push。

## 2. 交付完整性与可重放

| 项 | 结果 |
| --- | --- |
| `task_hash_manifest.json` 8 个文件 sha256/字节数 | 8/8 与当前树一致 |
| `preflight_manifest.json` 12 个源码快照 | 12/12 与当前树一致 |
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a`，与 preflight 一致 |
| `dynamic_order_task.patch` 内容 | 只新增 `utils/dynamic_order.py` 与 `scripts/test_dynamic_order_design.py`，无其他文件 |
| patch 重放 | 在空临时目录 `patch -p1` 后两文件字节级一致（`89185f6d...`、`20dacee4...`） |
| CPU 复跑 | `python scripts/test_dynamic_order_design.py`：19 passed / 0 failed |
| 机器检查一致性 | 复跑的 19 个布尔结果与 `limits` 和 `cpu_results.json` 完全一致 |
| 计时差异 | 仅 wall-clock 审计计时不同（如 `record_cost_ns_total` 120318 vs 124725 ns）；不影响布尔结果 |
| 当前 status 差异 | 比 preflight 的 352 行多 3 行：两个新代码文件 + 新报告；两个 submodule 状态从 ` m` 变 ` M`，不是本轮源码改动 |

`task_hash_manifest.json` 的 `patch_replay_verified=true`、`freeze_stdout_included=false` 与本轮独立重放一致；hash 文件本身不自哈希，符合报告说明。

**文字勘误（不影响机器结果）**：报告正文写“19/19 PASS”，工程交接段写“16 项真实 helper CPU 检查通过”。机器结果和本轮独立复跑都是 **19/19**；“16”是过期文字。本 review 以 19 为准，按用户要求不修改旧报告，采用“勘误合读”。

## 3. 合同核验

### 3.1 状态机、替换与过期

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 1 active + 1 pending 有界 | PASS | `PENDING_CAPACITY=1`；claim 后 pending 可替换，active 不被覆盖 |
| pending 替换计数、保留原 receive 年龄 | PASS | 替换 2 次后 promoted 的 `recv_mono_ns` 仍为原值；`pending_replaced=1` |
| pending > 0.1 s 拒绝 | PASS | 100 ms + 1 ns 时 claim 返回 None，`expired=1` |
| active > 0.1 s 拒绝、不提交 | PASS | `active_is_fresh` 返回 `active_expired`；`complete` 不返回 completed |
| 每个进入 pending 的事件最多 claim 一次 | PASS | 完成后再 claim 为 None；`completed=3` |
| 旧 A 不续命 | PASS | A/B/C 后再 offer A：`source_not_advanced`；同 cell 仅 3 个唯一 hit |

### 3.2 来源许可与 unknown

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `source_permitted` 默认 false | PASS | 未传参数时 `offer` 返回 `source_not_permitted`，pending 保持空 |
| 显式 false 拒绝 | PASS | 高 source/高 receive 的 false 事件不推进任何水位 |
| 结构性无效 evidence | PASS | `DynamicVoxelMap.update(..., evidence=None)` / 缺 pair 返回 False，`latest_observation_ts` 与 cells 不变 |
| unknown provenance 到 map 的端到端不写 | **PARTIAL / 未证明** | scheduler 的 bool 是唯一屏障；`build_evidence` 产生的完整 evidence 不含 provenance 字段，map 会接受（见 F2） |

这里要区分两件事：生产 map 对“结构性无效 evidence”确实 fail-closed；但对“结构完整、来源 unknown”的 evidence，map 本身无法识别。`scripts/test_dynamic_order_design.py` 的 `unknown_source_permission_fails_closed` 只测了 scheduler 的 bool，没有把 unknown 事件送进 map。

### 3.3 stream / clock / pair / header-query 身份

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| clock domain 必须一致 | PASS | 跨域 offer 返回 `invalid_evidence` |
| expected stream 必须一致 | PASS | 构造为 `cloud-topic`；不同 stream 被 `validate_evidence` 拒绝 |
| pair 必须在 0.1 s 内且与 evidence 的 `pair_source_ts` 相等 | PASS | 缺 pair、pair 不匹配均拒绝 |
| offset 下 header 与 query 分离 | PASS | `camera_source_ts=70.0`、`pair_source_ts=70.01`、cloud source=70.02 同时保留 |
| camera source 严格递增 | PASS | `camera_not_advanced` 路径存在；测试覆盖 camera_ts |
| header/query 与真实 Camera 的绑定 | **调用方合同** | scheduler 不持有 Camera，无法验证 `pair_source_ts == cam.lidar_query_ts`；D2 必须在 offer 前检查 |

报告表格要求“`pair_source_ts` 精确等于 Camera 的实际 `lidar_query_ts`”，但 helper 只比较调用方传入的标量。这个合同目前是文字约束，不是可执行检查；D2 接线时必须把它落在唯一的 offer 调用点。

### 3.4 水位、旧证据、同 header

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 无效输入不污染水位 | PASS | false-permission / 跨域事件前后 `last_source_ts`、`last_recv_mono_ns`、`last_camera_source_ts` 不变；随后合法 80.1 可接受 |
| 旧证据不能重放续命 | PASS | A/B/A/C 中 A 的 source 10.00 在 C 后返回 `source_not_advanced` |
| 同 header 不同 message 不混合 | PASS | 两个 source=20.0、不同 evidence_id 的 message，第二个被 `source_not_advanced`；`accepted=1` |
| 同一 evidence_id 改时间戳重放 | PASS | 近期 ID 仍在 4096 缓存中时返回 `duplicate_evidence` |
| 4096 逐出后的原样重放 | PASS | 4097 个 ID 后 cache=4096、evictions=1；原始 oldest 重放被 `source_not_advanced` 拒绝 |

### 3.5 有界审计与文件

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 512 尾环 | PASS | 513 次 record，tail=512，candidate_calls=513 |
| 200,000 行 / 128 MiB 常量与 `min()` 上限 | PASS（按构造） | `TRACE_MAX_ROWS=200000`、`TRACE_MAX_BYTES=134217728`；只在小预算（max_rows=2）实际走到停止分支，未在 20 万/128 MiB 实跑 |
| 预算到达后停止明细并置 `trace_incomplete` | PASS（snapshot） | 3 行写 2 行，`trace_rows=2`、`trace_incomplete=1` |
| JSONL 自身携带截断标记 | **FAIL** | 落盘行里没有 `trace_incomplete` 字段；只有 `snapshot()` 有。文件-only 消费者无法判断截断 |
| 64-cell 摘要显式 total | PASS | 65 行 + total=65：rows=64、total=65、truncated=true |
| 64-cell 摘要省略 total | **FAIL** | 65 行不传 total：rows=64、total=64、truncated=false（见 F3） |
| 预填文件后的 128 MiB 语义 | **FAIL（表述/边界）** | 预填 1000 B、max_bytes=5000 时实际文件 5648 B，counter 只计新增 4648 B；是 per-instance 新字节预算，不是文件总大小 |
| 写入异常 | **FAIL** | `OSError("disk full")` 直接外溢；tail 已加 1 行、`trace_rows=0`、`trace_incomplete=0`（见 F4） |
| 并发 audit 写 | PASS（基本） | 4 线程 × 200 行，800 行均可解析，无异常 |
| `complete()` 并发 | **FAIL（边缘）** | 两个并发 complete 都返回 completed=true，`completed=2`（见 F6） |

### 3.6 生产阈值、3 hits、暂静、StopGate

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 3 hits / 0.5 s 窗与 age / 0.01 s dt / 0.05 s span | PASS | 测试构造 10.00/10.03/10.06，同 cell hits=3、confirmed=1 |
| 0.1 s publish/pair、4 s camera stale | PASS | `PUBLISH_MAX_AGE_NS=100000000`；CameraProvider `max_keyframe_age_sec=4.0` |
| 暂静后旧 hit 失效、复动重新累积 | PASS（时间边界） | 10.60 不再 confirmed；10.70/10.73/10.76 后 hits=6 |
| 遮挡 unknown 不写负证据 | **测试名不副实** | `confirmed(10.60)==0` 只是“没有调用 update 的静默区间”，没有注入 unknown/occluded 事件（见 F2） |
| StopGate C 后不执行受保护写 | PASS（CPU） | `run_guarded(..., allow_unbound=False)` 拒绝；callback 未执行；map 状态未变 |
| StopGate 与 scheduler/map 的 live 锁序 | 未接入 | 报告表格已标“未接入”；D2 必须验证 |

### 3.7 生产接点、live 与 GPU

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| live loop 未接线 | PASS（与报告一致） | `train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、renderer、render/view 均无 `dynamic_order` 引用 |
| 新帧 GPU render 成本未知 | PASS（已承认） | 报告明确“GPU 成本及 0.1 s 影响未知”；没有把复用伪称免费 |
| 0.1 s 可达性未知 | PASS（已承认） | 报告明确未知；SVC-R 95% 服务门 1.7804% 失败，不能声称 spare capacity |
| train/test/held-out split 接纳 | **FAIL（缺失）** | 报告没有 split/held-out 术语；入口描述为“配对之后/已接受”，但配对发生在 split 前，`_append_accepted_camera` 又同时接纳 test（见 F1） |
| UID 解析 API | **需更正表述** | `get_cameras_by_uids()` 已存在（只读快照；可含 test/history）；缺的是原子 pin/lease/消费通知/逐出保护（见 F7） |

### 3.8 来源 unknown 的两个 occurrence

| occurrence | 首次 received | source header | 点数 | 终态 |
| --- | --- | --- | --- | --- |
| cloud:7 | event 12 | 1732437229.8635304 | 8,492 | event 24 `unknown_provenance` |
| cloud:8 | event 17 | 1732437229.8635304 | 1,657 | event 26 `unknown_provenance` |

两条首个 `cloud_received` 的 `source_publication_time`、`bag_progress_sec`、`provenance_scope` 均为 null。因此只能定位到“最早持久记录的 bridge receive/provenance lookup 输出已经是 unknown”；`BagRecordProvenanceReader.next(topic, header_ts)` 返回 null 的细分原因（sidecar 尚不可见、header 不唯一/重复、run/hash 不匹配或其他）没有 occurrence 级记录，**不能判根因**。报告这一点表述准确，没有按总计数猜根因，也没有重排/重放。

## 4. 关键发现

### F1（design blocker）缺少 train/held-out split 接纳门

**位置**：

- 报告“生产接点/推荐接线”将入口放在 `CameraProvider._ingest_loop` 完成 camera↔cloud 配对之后
- `scene/__init__.py:658-700`：LiDAR 绑定发生在 split 判定之前
- `scene/__init__.py:780-793`：`_resolve_frame_split(cam)` 才确定 `is_test_frame`
- `scene/__init__.py:808`：`_append_accepted_camera` 才完成接纳
- `scene/__init__.py:393-402`：`get_cameras_by_uids()` 同时查 `_train_cameras` 与 `_test_cameras`；history 模式还可返回历史视图

**问题**：报告没有出现 split/held-out 接纳条件。报告一处写“完成真实 camera↔cloud 配对之后”，另一处写“已接受 Camera”；但 `_ingest_loop_impl` 的 LiDAR 绑定发生在 split 判定之前，而 `_append_accepted_camera` 的“已接受”同时包含 `accept_test`。因此按“配对之后”字面接线，held-out/test 帧可在 split 判定前进入 scheduler；即使按“已接受”接线，也没有排除 test 帧。`get_cameras_by_uids()` 还可能解析到 test/history Camera。动态 map 的写入会进入训练侧可见状态，held-out 帧因此可能通过 map 影响训练。这不是仅影响评估指标，而是数据隔离问题。

**修复**：入口必须放在 `_resolve_frame_split()` 与 `_append_accepted_camera()` 之后，并显式要求 `split == 'train'` 且 `is_test_frame is False`；拒绝 `accept_test`/history/test UID，记 `split_not_train` 计数；不要用 `get_cameras_by_uids()` 解析 held-out 帧；增加 CPU 反例（test frame offer 被拒且 map 不变）。

### F2（prototype/live blocker）“unknown 不写 map”只到 scheduler API，未到 map

**位置**：

- `utils/dynamic_order.py:139-149`：只检查调用方传入的 `source_permitted is True`
- `utils/evidence_clock.py:37-51`：evidence 字段没有 provenance/permission
- `train_slam.py:1479-1485`：map 只校验 evidence 结构，不校验来源许可
- `scripts/test_dynamic_order_design.py:101-110`：只测 scheduler 的 false bool
- `scripts/test_dynamic_order_design.py:261-272`：所谓 occlusion unknown 只是静默区间断言

**反例**：用 `build_evidence()` 构造一个来源 unknown、但字段完整的 evidence，直接调用生产 `DynamicVoxelMap.update()`：返回 True、创建 1 个 cell、`latest_observation_ts=100.0`。map 无法区分 unknown 与 allowed；唯一屏障是 scheduler 的 bool。若 D2 接线时把 `source_permitted` 误设为 True，或绕过 scheduler 直接调用 map，unknown 会写图。

**修复**：在唯一 offer/写图入口从 `cam.lidar_input_provenance`/cloud provenance 计算不可变 permission token，并让 map 写只接受带该 token 的受控工作单元；增加“完整 evidence + unknown provenance → 不 offer/不写、计数、cell 不变”的端到端 CPU 测试。仅靠 `source_permitted=False` 默认值不够。

### F3（prototype blocker）64-cell 摘要省略 total 时静默截断

**位置**：`utils/dynamic_order.py:346-358`（`_cell_rows` 先截到 64）、`:369-396`（`total_cell_count` 默认取截断后的长度）。

**反例**：传 65 行、不传 `cell_summary_total` → `cell_summaries` 64 行、`cell_summary_total=64`、`cell_summaries_truncated=false`。这正是“用截断摘要证明全部 cell”的禁止路径。传 `cell_summary_total=65` 时才得到 `truncated=true`。

**修复**：在截断前记录原始 `len(cell_summaries)`，无显式 total 时以原始长度作为 total；若原始长度 > 64 必须置 truncated；或强制要求 total 并拒绝缺失。增加 65 行/64 行边界测试，并在行里加 `cell_summary_scope`（例如 `touched_candidate_unique_keys`），避免把 `cell_summary_total` 当成 confirmed cell 总数。

### F4（prototype/live major）audit 文件异常外溢、状态半更新

**位置**：`utils/dynamic_order.py:407-444`。

**反例**：`_stream.write()` 抛 `OSError("disk full")` 时异常直接抛出；`tail` 已有 1 行、`trace_rows=0`、`trace_incomplete=0`，调用方仍可能继续训练/服务。默认关闭时不影响；一旦 D2 接入 live，磁盘满/权限错误可能中断工作单元。

**修复**：捕获 `OSError`，置 `trace_incomplete=1`、关闭 stream、累计 `trace_error`，不让审计异常穿透训练/服务主路径；或明确 fail-closed 并把错误纳入 gate，但必须与工作单元状态一致。

### F5（prototype/live major）持久文件预填时超出上限，且 JSONL 无截断标记

**位置**：`utils/dynamic_order.py:330-344`（`open('ab')`，counters 从 0 开始）、`:422-438`（只计新增字节）。

**反例**：预填 1000 B、`max_bytes=5000`、30 条记录后实际文件 5648 B，`trace_bytes=4648`，`trace_stopped=true`。计划写的是“本次预算”，per-instance 语义可以解释；但报告写“持久 JSONL 上限 128 MiB”，复用路径时会超出。另：停止后落盘行没有 `trace_incomplete` 标记，只有 `snapshot()` 有。

**修复**：明确 per-run 语义并默认用新文件（`wb`）或启动时读取已有大小/行数；在文件末尾写终止标记或 sidecar manifest，保证文件-only 消费者能判断截断；报告措辞改为“每次运行新增明细上限”。

### F6（prototype minor）`complete()` 的 check-act 竞态

**位置**：`utils/dynamic_order.py:243-269`。`active_is_fresh()` 取锁后释放，`complete()` 再取锁清 active；两次加锁之间没有再次核对 token。

**反例**：两个线程同时 complete 同一 token，barrier 后都通过 fresh 检查，最终都返回 completed=true，`completed=2`。单 worker 正常路径不会触发，但 StopGate/cancel/超时重入的 D2 接线可能放大。

**修复**：在同一个锁临界区内完成“校验 token+freshness”和“清 active/计数”，或使用 active epoch；增加 cancel/complete 并发测试。

### F7（信息更正）UID lookup 已存在，缺的是原子 pin/lease

`scene/__init__.py:393-402` 已有 `get_cameras_by_uids()`，可按 `frame_uid` 返回 snapshot；history 模式返回 `CameraHistoryView`，非 history 模式同时查 train+test。没有的是：

- 原子 pin/lease（解析后到 render 完成期间防止窗口淘汰）
- 消费通知/逐出回调
- scheduler 专用的 `resolve_for_consumption()` 与锁序

因此 D2 工作应表述为“增加原子 pin/lease 与逐出合同”，而不是“UID 解析 API 不存在”。同时，lookup 可能返回 test/history 帧，这与 F1 叠加，必须用 split 门约束。

### F8（文字勘误）16 vs 19

报告正文 19/19、机器结果 19/19；工程交接“16 项”是过期文字。机器结果和独立复跑以 19 为准。旧报告不修改，本 review 采用勘误合读。

### F9（覆盖限制）200k/128MiB 未在极限实跑

19 项只在小预算 `max_rows=2` 和 512 尾环上走到停止分支；20 万行/128 MiB 是常量与 `min()` 上限，按构造成立，但没有在极限值实跑。另有 `hits_in_window` 只是 `len(observation_ts)`，若在两次 update 之间调用摘要，可能把尚未 trim 的旧 hit 标成“窗口内”；生产调用点应保证先 update/confirm 再摘要，或显式传窗口基准。该点是语义加固，不是本轮主阻断。

## 5. 设计评价与 D2 工作

### 5.1 已成立的部分

- 把“新证据至多消费一次”与 N0 随机历史训练取样分开，方向正确。
- 1 active + 1 pending、pending 替换丢弃、保留原 receive 年龄，符合“不新增固定采样频率、不无界缓冲”。
- 严格 source/receive/pair/camera 水位在 offer 时推进，且只对接受事件推进；旧证据不能重放续命。
- 同 header 不同 message 不混合，4096 ID 缓存有界，512 尾环有界。
- 明确承认候选依赖 GPU render、复用只在同一新 occurrence、未命中需额外 render 或改训练选择；没有把 GPU 成本说成免费。
- 明确承认 live 未接线、GPU 成本/0.1 s 未知、SVC-R 服务门失败。
- unknown 两个 occurrence 只定位到 lookup 输出，没有猜根因。

### 5.2 D2 必须先做的修订

1. **Split/held-out 门**：入口放在 split 判定与接纳之后；只允许 `split='train'`；拒绝 test/history；加计数和 CPU 反例。
2. **来源许可落地**：从 provenance 计算 permission，绑定到唯一 offer；map 写只接受受控 token；补“完整 evidence + unknown → 不写”的端到端测试。
3. **UID 生命周期**：增加原子 pin/lease、逐出通知、锁序；明确“解析后到 render 完成” Camera 被淘汰时拒绝而非缓存图像；不要用 `get_cameras_by_uids()` 的 test/history 结果绕过 split。
4. **Audit 加固**：64-cell 原始 total、scope 字段、文件终止标记、I/O 异常抑制、per-run 语义；补 65-cell、预填文件、写异常、200k/128MiB 小预算等价测试。
5. **并发**：`complete()` 单临界区；补 concurrent complete/cancel。
6. **GPU/0.1 s 预算**：另立 D2 预注册，测 raster、queue、锁等待、candidate、voxel、publish 延迟；保持 3 hits/0.5 s/0.01 s/0.05 s/0.1 s/4 s 与停止预算不变；不擅自改 N0 训练策略。
7. **unknown 细因**：若要跨回调保留 source↔receive，只用 metadata-only、每 channel 4096 项、随生命周期释放；逐出必须标 unknown/incomplete 且 fail-closed；不按到达序号猜 bag record。当前证据不足以证明该缓存能恢复关联，D1 不应实现。

### 5.3 建议的验收顺序

1. 设计修订（F1 + F2 的入口/许可合同 + F7 的 UID 表述）→ 独立复核 `design_ready`。
2. 原型修订（F3/F4/F5/F6 + 65-cell/unknown/I/O/并发测试）→ 独立复核 `prototype_ready`。
3. D2 live 接线与 GPU 预算 pilot → 才讨论 `live_implementation_ready`；在此之前保持 false。

## 6. 证据目录

`output/s6/tmr_preflight/dynamic_order_design_review/`

- `independent_checks.py`：只读复核脚本（CPU；临时文件；不启动 ROS/GPU/bag）
- `independent_checks.json`：机器可读的全部检查结果
- `cpu_rerun.json`：19 项独立复跑的原始 JSON
- `hash_verification.txt`：交付文件与源码快照的 sha256
- `patch_replay.txt`：空目录 patch 重放及两文件 hash
- `unknown_occurrence_query.txt`：cloud:7/cloud:8 的 ledger 行
- `reviewer_checks.txt`：关键命令、结果和边界说明
- `review_evidence_manifest.json`：上述证据文件的 hash 清单

## 7. 明确不宣称

- 不宣称 SVC-D1 完成、live 接线完成、动态候选质量改善或 0.1 s 预算可达。
- 不宣称 GPU 新渲染成本可忽略；未测 raster/queue/lock/candidate/voxel/publish 延迟。
- 不宣称 unknown provenance 的根因；只复述 occurrence 级可观察输出。
- 不重开 SVC-F/STOP/fixed40，不评价旧阶段的其他结论。
- 不把 19/19 当作覆盖全部生产路径的证明；本 review 的 F2/F3/F4/F5/F6 是定点反例。
- 不修改源码、plan、旧报告、旧冻结包或旧交付；本轮只新增 review/证据文件。
