# SVC-1/2 独立诊断复核

日期：2026-10-23。角色：独立 Reviewer。范围仅本轮 `plan.md` §12.8.28、两份 SVC 诊断、`service_diagnosis/delivery.md` 与 hash，以及唯一 attempt `attempt_20261022T143722Z`。未重审已通过的 KF-STOP/fixed40，未读旧阶段作新裁定，未运行 ROS/GPU/回放，未改源码/配置/plan/报告/原始证据。仅新增本 review 的 md/json，未 git 提交。

## 1. 结论摘要

主要计数可独立复算，时钟混域事实成立；但报告有若干必须更正的事实/设计问题，当前不能直接作为“可交 Coder 修复”的冻结方案。

| 项 | 裁定 | 说明 |
|---|---|---|
| `diagnosis_usable` | **true_with_mandatory_errata** | 核心证据和主要计数可用；需先按 §5 修正，不需新实验 |
| `svc1_closed` | **false** | 438/434/419、5574/6466/4996、953/2656 已闭合；1760 的终态解释错误，timely 221 措辞需更正，J1 存在冗余事件 |
| `svc2_closed` | **false** | 混域已证；但 warning 非单调、CSV 映射过度保守、0.434 s 非配对实耗、J1 偏移方案违反 Planner 合同 |
| `fix_design_ready` | **false** | SVC-2 J1 不可执行；SVC-1 J1/J2 需收缩为现有事件/单终态，不应新增冗余事件 |

## 2. 证据完整性复核

- `sha256sum -c output/s6/tmr_preflight/service_diagnosis/hashes.sha256`：9/9 成功。
- 两份报告 hash 与 `delivery.md` 一致：`9097154e…`、`4feffc77…`；旧 `svc1_svc2_counts.json` 仍为 `0e76e40e…`，未被覆盖。
- HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，branch `code-advice-priority-implementation`；复核开始前 dirty `325`（基线 323 + 两份新增报告）；新增本 review 两文件后为 `327`。
- `evidence_hashes.json` 中 `utils/tmr_flow.py`、`utils/submit_ledger.py`、`train_slam.py`、`ros_bridge.py` 当前 SHA256 与登记一致。
- `plan.md` 的登记 hash 与当前文件不同（当前 `83372210…` vs 登记 `77e83456…`），与 `baseline_delta.json` 所述 Planner 在基线后追加 §12.8.28 的外部编辑一致；不计为 Coder 源码改动。
- `ctl_s0/r4/events.jsonl` 44,167 行；`events.sqlite3` 44,167 行；event_id 集合完全相同，无 DB-only 记录。
- `source_zero_diff.patch` 0 bytes；本轮 review 只新增 `docs/stage6/tmr_preflight/tm_service_diagnosis_review.md/json`。

## 3. 独立复算

窗口：ready `136545502999794 ns`，start `136550502999794 ns`，end `136684920974294 ns`，target `136685372256529 ns`。

### 3.1 optimizer

| 量 | 复算 | 说明 |
|---|---:|---|
| `optimizer_submit_request` / `optimizer_lock_acquired` | 1437 / 1437 | 与报告一致 |
| `optimizer_step_submitted` / `verified` / `sync_completed` | 438 / 438 / 438 | 与报告一致 |
| `optimizer_completed` | 434 | 与报告一致 |
| `skip` | 1003 | 999 `unknown_or_future_auxiliary_depth` + 4 `no_parameter_change` |
| `optimizer_submit_cancelled` | 999 | `1437 = 438 + 999` |
| warm-up `[ready,ready+5s)` completed | 15 | 与报告一致 |
| 服务窗 completed | 419 | `434 − 15 = 419` |
| 服务窗 sync | 423 | `423 − 4 = 419` |

4 项缺口逐项复算：

| step_seq | iteration | verified id | skip id | changed | before==after | sync 在窗内 |
|---:|---:|---:|---:|---|---|---|
| 253 | 1000 | 28214 | 28215 | false | true | true |
| 302 | 1100 | 32000 | 32001 | false | true | true |
| 374 | 1300 | 38779 | 38780 | false | true | true |
| 414 | 1400 | 42586 | 42589 | false | true | true |

四条 `no_parameter_change` 均为真实分支：`utils/tmr_flow.py:192-194` 在 verified 后直接 `emit('skip', reason='no_parameter_change')`；`utils/submit_ledger.py:99-124` 的 `completion()` 独立写 `optimizer_sync_completed`。因此“sync 完成、completed 缺失”不是丢写或竞态。

### 3.2 cloud 与 transport

| 量 | 复算 |
|---|---:|
| cloud received | 5574 |
| cloud enqueued | 3710 |
| cloud drop_full | 1801 |
| cloud bridge_invalid | 63 |
| 入口恒等式 | 5574 = 3710 + 1801 + 63 |
| enqueued all topics | 6466 = cloud 3710 + rgb 2756 |
| dequeued all topics | 4996 = cloud 3211 + rgb 1785 |
| cloud outcome | 1451 = bootstrap 1 + pending_aggregate 1159 + tiny 116 + loss_gate 172 + stop_gate_draining 3 |
| cloud dequeued without outcome | 1760 |
| cloud still queued at end | 499 |
| `2259` | 1760 + 499（仅为账本和，见 §4.2） |
| synced | 5512 = rgb 2756 + odom 2756 |
| transport | 953 / 2656；flush 总数 968，窗内 953 |

`953/2656` 的 cohort 可独立复算：窗内 RGB-keyed `synced` 且存在 `rgb_received` 的 occurrence 为 2656，其中 `flush(Provider_keep_latest)` 为 953；`1801` 是 bridge cloud 队列满，二者实体、阶段、分母均不同。`1801` 不能表述为网络/ATS 丢包。

### 3.3 accepted / timely

| 量 | 复算 |
|---|---:|
| accepted train / 窗内 | 359 / 341 |
| accepted test / 窗内 | 59 / 57 |
| 末秒排除 | 3 |
| timely 分母 | 338 = 341 − 3 |
| mature completed | 117 |
| mature uncompleted | 221 |
| timely 分子 | 7 |
| 服务窗 complete | false |
| shortfall | 451.282235 ms |

`338 = 117 + 221` 与 `7/338` 可复算；失败裁定不变。

### 3.4 动态 warning / FPS

| 量 | 复算 |
|---|---:|
| warning / empty clear | 113 / 113 |
| warning latency min / max | 60242617.026 / 60242629.303 s |
| 相邻 warning 下降次数 | 33（非单调） |
| `voxel_update_hz` max | 2.2 |
| `voxel_source_hz` max | 1.0 |
| 末窗 | update 0.00 / source 0.00 |
| 末窗 expired / cells | 9203 / 225 |

## 4. 特别检查与事实勘误

### 4.1 四项 no_parameter_change 与 digest 覆盖范围（成立，但 J1 冗余）

- 4 项确为 `verified.changed=false`、`before_digest==after_digest`、`skip(no_parameter_change)`、`sync_completed` 仍存在。
- digest 的实际覆盖范围是 `scene/gaussian_model.py:186-192` 的六个模型张量：`_xyz`、`_features_dc`、`_features_rest`、`_opacity`、`_scaling`、`_rotation`。它不含 Adam moments、scheduler、cached grad 或其他非模型状态，且是**单步前后**比较。正确表述只能是“该步六个模型张量字节未变”，不能外推为“全部参数/优化器状态未变”，也不能外推为“整个训练未变”。报告 §4.2 的限定基本正确，建议补上这六个张量的确切范围。
- **J1 不必要**：现有 `optimizer_step_verified(changed=false)`、`skip(no_parameter_change)`、`optimizer_sync_completed` 已构成同一 occurrence 的终态；`438 = 434 + 4` 已可由现有事件聚合。再发 `optimizer_verified_noop` 是第四份冗余事件，属于事件膨胀。最小修正：不改 `optimizer_completed` 语义，只在聚合侧把 `skip(no_parameter_change)` 当 no-op 终态；若必须机器可读，给现有 skip/verified 加一个布尔字段即可，不新增事件类型。禁止给 `changed=false` 补发 `optimizer_completed`。

### 4.2 cloud 1760 无 outcome（报告解释错误）

报告把 1760 称为“已出队未写 outcome、右删失在途量”，并给出 `2259 = 1760 + 499` 的 `in_flight`。独立复核不支持这个解释：

- 1760 条全部满足：`cloud_received` 的 `bag_progress_sec=null` 且 `source_publication_time=null`；同时有 `enqueued`、`dequeued`、无 `cloud_outcome`。
- `ctl_s0/model/tmr_r3/inputs.sqlite3` 的 `inputs` 表：`topic='cloud'` 为 `admitted=1448`、`unknown=1760`。这 1760 正是 R3 输入账本的 `unknown`，不是 pending/future 重试。
- 源码路径：`scene/__init__.py:1164-1167` 在 `probe.offer('cloud', pc_data)` 返回 False 且 `classify` 不是 `future` 时直接 `return`；`utils/tmr_boundary.py:442-450` 对 `unknown` 走 `admit` 失败并返回 False。该分支在 `dequeued` 之后、`_process_cloud_unchecked` 之前退出，因此没有 `cloud_outcome`。`_r3_pending_cloud` 只对 `future` 设置，`unknown` 不会重试。
- 因此 1760 是 **Provider 边界上因 provenance 缺失/无法关联而被 R3 拒绝、且无 R4 终态** 的输入；不是“仍在途”，也不是“等待聚合重试”。它们没有进入 bootstrap/extend 路径，不能按 `in_flight` 计入未完成服务量。
- 真正仍在队列的只有 499；`2259` 只是“499 queued + 1760 dequeued-no-terminal”的账本和，不能命名为 `in_flight`。1760 的精确标签应为 `dequeued_no_terminal_unknown_provenance`（或 `r3_rejected_unknown`），并在服务分母中与 `queued_at_stop` 分列。其“为何 provenance 为 null”（reader gap / duplicate header / header missing）仍可标 unknown，但不影响“未被 admitted”的终态判断。
- 3 条 `stop_gate_draining` outcome 与 1448 admitted 之间存在 stop 路径差异；不要用 `cloud_outcome=1451` 直接等同 R3 admitted=1448，必须按 occurrence 连接。
- 最小修复：在上述 `offer` False 的非 future 分支补一个现有 `cloud_outcome`（`reason=unknown_provenance` 或 `r3_unknown`），或至少在 R4 账本记录一次性 `r4_terminal=r3_unknown`；不要新造一套事件族。J2 的 `dequeued = outcome + dequeued_no_outcome` 可作为恒等式，但 `in_flight = queued + dequeued_no_outcome` 必须改为 `in_flight_known = queued` + `dequeued_no_terminal` 单列。

### 4.3 timely 221 未完成（不得以右删失稀释）

- integrity 的 3 条末秒排除是按 **`rgb_received` 距 end < 1 s** 判定，不是按 `accept_train`。报告只写“距 end 不足 1 s”，容易误读为 accept 时间；应明确是 receive 时间。
- 221 条 mature uncompleted 的 `receive→end` 最小值为 **1.071366774 s**（全部 ≥1 s）；其中 117 条完成样本里有 110 条 `receive→complete > 1 s`。因此这 221 条在 1 s timely 期限上已经确定失败，不是“可能仍及时”的右删失。右删失只适用于“最终完成时间/完成原因”不可见，不适用于 timely 二值判定。
- 报告“221 不是超时失败的同义词”应改为：“221 条是已超过 1 s receive deadline 且无完成证据的确定 timely 失败；其最终完成时间右删失。”`7/338` 和 fail 裁定不变。
- 样例：`rgb:11049` 的 accept 距 end 仅 0.866 s，但 receive 距 end 1.071 s，故被正确保留在 338 分母；这正说明不能用 accept 时间描述末秒排除。

### 4.4 CSV 83/91 字段错位（不能笼统说“22 后全错”）

`ctl_s0/model/loss_log.csv`：50 个数据行，表头 83 列，数据行 91 列。真实 layout 可由 `train_slam.py` 的 `loss_row` 插入顺序与哨兵值交叉验证：

| row 索引 | 内容 | 可靠性 |
|---|---|---|
| 0–22 | header 0–22，含 `lidar_valid_ratio`（22） | 按 header 可靠 |
| 23–30 | 8 个 aux 字段：`aux_depth_policy`、`aux_depth_unknown_drop`、`aux_depth_unknown_drop_reason`、`aux_depth_unknown_drop_total`、`aux_depth_future_skip_total`、`aux_depth_other_skip_total`、`aux_rgb_invalid_total`、`aux_effective_update_total` | 值有效，但 header 无此 8 列 |
| 31–90 | header 23–82（整体后移 8） | 按 `row_index = header_index + 8` 可靠 |

因此：

- `first_unreliable_index` 应为 **23**，`first_unreliable_column` 应为 `depth_dynamic_mask_ratio`；`22/lidar_valid_ratio` 是最后一条可靠列。`svc2_derived_corrections.json` 的 `first_unreliable_index=22` 需更正（不要改旧文件，另加勘正）。
- `confirmed_dynamic_voxels`（header 27）在 row **35**，50 行均为 `0`；`source_to_publish_latency_sec`（header 28）在 row **36**，范围 `60242617.07585859–60242628.421798944 s`；`dynamic_candidate_points`（header 26）在 row 34。报告“confirmed_dynamic_voxels 不能读出/只能 unknown”过度保守：raw 26/27 确实错，但按修正映射 row 35 可读，且观测为 0。
- 这**不**证明场景无运动：`confirmed_dynamic_voxels=0` 只是 50 个日志行的 map 状态观测；空 clear 仍可能由时钟门/候选不足/遮挡/低纹理导致。报告“场景是否有运动 unknown”的结论保留，但事实应改为“CSV 可恢复该列，观测为 0；仍不足以证明无运动”。
- `lidar_cloud_ts`（header 19）在 0–22 可靠，报告用它统计 source span/back/equal 是合法的。`source_to_publish_latency_sec` 的 row 36 独立复算也支持混域量级。

### 4.5 warning 单调性、逐条 clear、source_hz

- **混域事实成立**：113 条 warning 的 latency 与 `ros_now − header` 同量级；CSV row 36 也给出 `60242617.08–60242628.42`，与 `header_age=60242616.7708` 一致。
- **“单调增长”不成立**：113 条 latency 中有 33 次相邻下降；source time 在 49 个相邻转换中有 15 次后退、1 次相等。应改为“量级一致、总体随运行时间增大但非单调，局部回退与源时间后退一致”。这不是混域结论的反例，而是同一源时间抖动的表现。
- **“逐条 clear”**：日志中 113 条 warning 行均含 `publishing empty clear cloud`，源码 `train_slam.py:4894-4897` 在同一分支先 warning 后 publish；可支持“每条 warning 对应一次同路径 clear 发布”。但这是日志级配对，不是订阅端 ack；不要写成“113 个 clear 均被外部消费”。
- `voxel_source_hz` 是 `DynamicVoxelMap.source_rate_hz` 的全局 trailing-window 事件率（`train_slam.py:1396-1401`），只统计被接受的 `observation_ts` 全局推进；`voxel_update_hz` 是 `update()` 调用率。0 Hz 只说明 trailing 5 s 无更新/无全局源推进，不能证明逐 cell 饥饿，也不能证明无动态证据。6 Hz 撤回正确，确认饥饿只能保留 `suspected`。

### 4.6 SVC-2 J1 偏移方案（不可执行）

- 报告 J1 用 `offset_src_to_rt = recv_wall − header_source`、`source_now = now_ros − offset` 再调用 `_select_frontend_voxels(..., 0.1)`。这仍是 wall/source 的全局偏移，不是 Planner §12.8.28 SVC-F2 要求的“同一进程 monotonic 接收/完成/发布时间，且与实际产生该体素证据的观测关联”。它违反合同，不能作为可执行修法。
- 报告中 `recv_age=0.178757 s` 是 `clock_preflight` 里 frame_uid=0 在 ready 时的接收年龄，不是某个动态结果的 publish 延迟；`0.434 s` 是用 frame_0 offset 对首条 warning 做的粗反推（`60242617.026 − 60242616.5920624 = 0.4339376`），不是配对实耗。且报告的 §4.6 自己给出 offset 在 `60242616.779–60242617.852` 间漂移约 1.07 s，固定 offset 假设不成立。
- 源码还有一个被报告简化掉的接点：`_voxel_update_step` 返回 `voxel_map.latest_observation_ts`（`train_slam.py:639-651`），候选为空时不会更新；因此 `voxel_now_ts` 不总是当前 frame 的 `observation_ts`，而是 map 的最新 accepted source。发布门用的 `source_ts` 本来就是 map 级时钟，不是单帧观测。把它当作“某 frame 的 publish 延迟”会混淆层级。
- **最小纠正要求（不新增实验）**：
  1. 在 LiDAR/cloud 接收点记录同一进程 `recv_mono_ns`、`source_ts` 和稳定 evidence id，并随 candidates 传播到 voxel cell 的 last evidence（或等价 per-cell provenance）。
  2. 发布时对每个/每组实际产生证据的 cell 计算 `publish_age = publish_mono_ns − evidence_recv_mono_ns`；`source_age = latest_source_ts − cell.last_source_ts`。只允许同域相减。
  3. `publish_age > 0.1 s` 或 `source_age > 0.5 s` 拒绝；缺失/非有限/无法关联 → clear 且 `reason=clock_unbound`/`unknown`；future/乱序/回退 → 明确拒绝，不置零、不 clamp、不用当前 wall 替换旧 header。
  4. 不使用全局 offset；若必须估计 source “now”，只取同一 LiDAR 流的 `latest_source_ts`，并要求其自身 `recv_mono_ns` 在 0.1 s 内，否则 `clock_unbound`。删除“同一运行段/偏差有界”这类无初值占位。
  5. 初值/保留值固定为：`dynamic_voxel_frontend_max_latency_sec=0.1`（改释为 receive→publish 年龄上限）、`dynamic_voxel_max_age_sec=0.5`、`dynamic_voxel_min_hits=3`、`observation_window_sec=0.5`、`min_observation_dt=0.01`、`min_observation_span_sec=0.05`、`lidar_depth_max_dt=0.1`、LiDAR stale `4.0 s`、`use_sim_time=false`；不新增阈值。
  6. CPU 反例至少覆盖：源 header 任意平移但 recv/publish 不变 → publish age 不变；publish age 0.12 s → clear；source age 0.6 s → clear；缺 `recv_mono` → `clock_unbound`；旧相机复用不续命；future/乱序/回退；暂停/复动；stop 后回调无写入。
- 报告“时钟修正不承诺通过”可以保留，但应改为“当前唯一直接观测是 frame_0 at ready 的 recv_age=0.178757 s > 0.1 s，故不能保证通过；0.434 s 只是估算，不是配对实耗”。

### 4.7 source/header 不是几何真值

报告总体遵守这一点：空 clear 只证明发布门清空，不证明场景无运动；`cells=225` 只说明表中仍有 cell；`confirmed_dynamic_voxels=0` 即使按修正 CSV 可读，也只是 map 状态观测，不是几何真值。低纹理、遮挡、剧烈运动、候选不足仍需分别报告；本轮不标静态、不引入历史动态标签。此结论保留。

## 5. 必须的最小更正（按优先级）

1. **SVC-1 1760**：把“右删失在途/2259 in-flight”改为“1760 条 R3 `unknown` provenance 输入，在 `scene/__init__.py:1164-1167` 静默返回、无 R4 终态；499 才是 queued”。J2 的 `in_flight` 拆成 `queued_at_stop=499` 与 `dequeued_no_terminal=1760`；在该分支补一个现有 `cloud_outcome(reason=unknown_provenance)` 或等价一次性终态。不要新造事件族。
2. **SVC-1 timely**：明确末秒排除按 `rgb_received`；221 条是已过 1 s deadline 的确定 timely 失败，右删失只描述最终完成时间；保留 7/338 fail。
3. **SVC-2 CSV**：`first_unreliable_index=23`/`depth_dynamic_mask_ratio`；0–22 可靠，23–30 为 8 个 aux，31–90 为 header 23–82；`confirmed_dynamic_voxels=row[35]`（50 行均为 0），`source_to_publish_latency_sec=row[36]`。不要改旧 CSV/旧 JSON，另加勘正说明。
4. **SVC-2 warning**：删去“单调增长”，改为“同量级、总体增大但非单调，33 次下降/15 次源后退”；113 warning 与 113 clear 只作日志级同路径配对。
5. **SVC-2 J1**：撤回 wall-offset 方案，按 §4.6 的 monotonic per-evidence 合同重写；删除“偏差有界”占位；初值用 §4.6 的固定表。
6. **SVC-1 J1**：删除 `optimizer_verified_noop` 新事件，改用现有 `skip(no_parameter_change)` 终态或给现有事件加布尔字段；保持 `optimizer_completed=434` 不变。

## 6. 不需要的新证据

上述更正均可由现有 attempt + 源码接点 + CPU 反例完成，不需要新的 ROS/GPU/回放/参数扫描。1760 的 reader 内部原因（gap/duplicate/header missing）若日志未记录，可保持 unknown，不阻塞“unknown provenance → 无终态”的修复；未来若要归因，只需在该分支补最小字段，不必扩大本轮证据门。

## 7. 复核命令摘要

```bash
sha256sum -c output/s6/tmr_preflight/service_diagnosis/hashes.sha256
python3 - <<'PY'  # 只读 events.jsonl / inputs.sqlite3 / loss_log.csv / log
...
PY
git rev-parse HEAD
git status --porcelain | wc -l
```

复核只读；未修改任何既有文件，未 commit/push。
