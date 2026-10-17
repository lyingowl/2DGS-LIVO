# SVC-1 / SVC-2 诊断最小勘误

日期：2026-10-23。角色：Coder。输入仅为 `docs/stage6/tmr_preflight/tm_service_diagnosis_review.md` §4/5、本轮两份诊断报告与 `output/s6/tmr_preflight/service_diagnosis/` 旧交付。本文按 Reviewer 已独立复算的事实做文字勘误与设计收缩；不重新调查、不运行脚本、不读源码、不做实验、不改变任何原报告/旧 JSON/旧交付/原证据/`plan.md`/`review.md`/源码，不 commit/push。

## 1. 阅读规则与状态

1. 本文必须与以下文件**合读**，并逐条替代其中被点名的错误结论：
   - `docs/stage6/tmr_preflight/tm_kf_service_reconciliation.md`（SVC-1）
   - `docs/stage6/tmr_preflight/tm_dynamic_voxel_clock_diagnosis.md`（SVC-2）
   - `output/s6/tmr_preflight/service_diagnosis/delivery.md`（旧交付）
   - `output/s6/tmr_preflight/service_diagnosis/svc1_svc2_counts.json` 与 `svc2_derived_corrections.json`（只读保留，不覆盖）
2. 冲突时的优先级：本文勘误 > 旧交付中的对应表述 > 两份原报告中的对应表述；原报告与旧 JSON 作为历史证据保留。
3. Reviewer 的 `diagnosis_usable=true_with_mandatory_errata` 仅在按本文合读后成立。**diagnosis 是否闭合、`svc1_closed`/`svc2_closed`/`fix_design_ready` 是否可改判，必须由独立 Reviewer 在合读本文后裁定；本文不自行宣告闭合。**
4. 本文的 monotonic per-evidence 方案只是设计，未实施；不产生正向动态检测、实时性、吞吐或 AUX 收益，也不改变既有 fail/不足裁定。

## 2. 六项勘误总表

| # | 主题 | 原错误结论 | 勘误后结论 |
|---:|---|---|---|
| 1 | SVC-1 cloud 1760 / 499 / 2259 | 1760 是右删失在途；2259 是 in-flight | 1760 是 R3 `unknown` provenance 输入，在 Provider `offer=false` 且非 `future` 分支静默退出、无 R4 终态；只有 499 仍 queued；2259 只是账本和 |
| 2 | SVC-1 timely 221 | 221 是在结束时尚未完成的右删失，不等于超时失败 | 221 全部 `receive→end >= 1.071366774 s`，是 1 s timely 的**确定失败**；右删失只描述最终完成时间；末秒排除按 `receive` 非 `accept`；`7/338` 不变 |
| 3 | SVC-2 CSV 83/91 | 22 之后字段全不可用，`confirmed_dynamic_voxels` 只能 unknown | 0–22 可靠；23–30 是 8 个 aux 字段；31–90 对应 header 23–82；`first_unreliable_index=23`；`confirmed_dynamic_voxels=row[35]`（50 行均 0）；latency 在 row 36；旧错 JSON/CSV 保留 |
| 4 | SVC-2 warning/clear | latency 单调增长；113 个 clear 可视为外部消费/ack | 113 条 latency 有 33 次相邻下降，非单调；113 clear 只是日志级同路径调用配对，不是外部 ack |
| 5 | SVC-2 J1 时钟修法 | 用全局 wall−source offset 换算 `source_now`；0.434 s 是配对实耗；frame 0 `recv_age=0.178757` 可外推发布延迟 | 撤回全局 wall offset 与 0.434 s 配对实耗说法；`recv_age=0.178757 s` 仅是该帧在 ready 时的**帧接收年龄**。改为同进程 monotonic per-evidence 合同（§5） |
| 6 | SVC-1 digest / no-op 事件 | digest 可表述为“全部参数/优化器状态未变”；新增 `optimizer_verified_noop` 事件闭合 | digest 仅覆盖六个模型张量 `_xyz/_features_dc/_features_rest/_opacity/_scaling/_rotation`，不含 Adam 等；删除新增 no-op 事件，直接用现有 `skip/verified/sync` 聚合闭合 `438=434+4` |

## 3. SVC-1 勘误

### 3.1 1760、499 与 2259（替代 SVC-1 §4.3、旧交付 §2 J2）

**更正后事实：**

- 1760 条全部满足：`cloud_received` 的 `bag_progress_sec=null`、`source_publication_time=null`，同时有 `enqueued`、`dequeued`、无 `cloud_outcome`。
- 它们就是 `ctl_s0/model/tmr_r3/inputs.sqlite3` 中 `topic='cloud'` 的 `unknown=1760`（同表 `admitted=1448`），是 R3 输入账本中**未被 admitted** 的输入，不是 pending/future 重试，也不是物理在途。
- 源码路径：`scene/__init__.py:1164-1167` 在 `probe.offer('cloud', pc_data)` 返回 False 且 `classify` 不是 `future` 时直接 `return`；`utils/tmr_boundary.py:442-450` 对 `unknown` 走 admit 失败并返回 False。该退出发生在 `dequeued` 之后、`_process_cloud_unchecked` 之前，因此没有 `cloud_outcome`；`_r3_pending_cloud` 只对 `future` 设置，`unknown` 不会重试。
- 真正仍在队列的只有 **499**。`2259 = 1760 + 499` 仅是“已出队无终态 + 仍 queued”的账本和，不能命名为 `in_flight`。
- 1760 的精确标签：`dequeued_no_terminal_unknown_provenance`（或 `r3_rejected_unknown`）；服务分母中必须与 `queued_at_stop=499` 分列。
- 3 条 `stop_gate_draining` outcome 与 R3 `admitted=1448` 之间存在 stop 路径差异；不得用 `cloud_outcome=1451` 直接等同 `admitted=1448`，必须按 occurrence 连接。

**替代结论：**

- 撤回“1760 是右删失在途量”“2259 是 in-flight”的表述。
- 账本改为：`in_flight_known = queued_at_stop = 499`；`dequeued_no_terminal = 1760` 单列。`dequeued = outcome + dequeued_no_terminal` 仍可作恒等式，但 `in_flight = queued + dequeued_no_terminal` 只能叫账本和，不能叫在途量。
- 后续最小修复**只补一个现有终态**：在上述 `offer=False` 的非 `future` 分支写一个现有 `cloud_outcome(reason=unknown_provenance)`（或等价的现有 `r4_terminal=r3_unknown` 一次性终态）；不新增事件族，不重试 `unknown`。
- 1760 的 provenance 为何为 null（reader gap / duplicate header / header missing）保持 `unknown`；本轮不扩大调查，也不影响“unknown provenance → 无终态”的判断。
- 既有入口/出队恒等式不变：`5574 = 3710 + 1801 + 63`、`6466 = 3710 + 2756`、`4996 = 3211 + 1785`、`1451 = 1+1159+116+172+3`。

### 3.2 timely 221（替代 SVC-1 §4.5、旧交付 §2）

**更正后事实：**

- 末秒排除的 3 条按 **`rgb_received` 距 `end` < 1 s** 判定，不是按 `accept_train`。
- 221 条 mature uncompleted 的 `receive→end` 最小值为 **1.071366774 s**，全部 ≥1 s；因此这 221 条在 1 s timely 期限上已经**确定失败**，不是“可能仍及时”的右删失主体。117 条完成样本中另有 110 条 `receive→complete > 1 s`。
- 右删失只适用于“最终完成时间/完成原因不可见”，不适用于 timely 的二值判定。
- 样例 `rgb:11049`：accept 距 end 仅 0.866 s，但 receive 距 end 1.071 s，故被正确保留在 338 分母；这正说明不能用 accept 时间描述末秒排除。

**替代结论：**

- 将“221 不是超时失败的同义词/右删失未完成”改为：“221 条是已超过 1 s receive deadline 且无完成证据的**确定 timely 失败**；其最终完成时间右删失。”
- `338 = 341 − 3`、`338 = 117 + 221`、`7/338`、`complete=false`、shortfall `451.282235 ms` 全部不变，fail 裁定不变。

### 3.3 digest 覆盖范围与 no-op 终态（替代 SVC-1 §4.2 限定、§5 J1）

**更正后事实：**

- digest 的实际覆盖范围是 `scene/gaussian_model.py:184-193` 的六个模型张量：`_xyz`、`_features_dc`、`_features_rest`、`_opacity`、`_scaling`、`_rotation`。不含 Adam moments、scheduler、cached grad 或其他非模型状态；比较的是**单步前后**。
- 正确表述只能是“该步六个模型张量字节未变”；不能外推为“全部参数/优化器状态未变”，也不能外推为“整个训练未变”。
- 4 项 no-op 的事实不变：step_seq `253/302/374/414`、iteration `1000/1100/1300/1400`、skip event `28215/32001/38780/42589`；均为 `optimizer_step_verified(changed=false)`、before/after digest 相同、`skip(no_parameter_change)`、`optimizer_sync_completed` 仍在。

**替代结论：**

- **删除**新增 `optimizer_verified_noop` 事件的 J1。现有 `optimizer_step_verified(changed=false)`、`skip(no_parameter_change)`、`optimizer_sync_completed` 已构成同一 occurrence 的终态；聚合侧直接按现有事件闭合 `438 = 434 + 4`，并保留 `419 = 434 − 15 = 423 − 4`。
- 若必须机器可读，只给现有 `verified` 或 `skip` 事件加一个布尔字段，不新增事件类型。
- 保持 `optimizer_completed=434`；禁止给 `changed=false` 补发 `optimizer_completed`，也不得把 4 次 no-op 计成有效更新。

## 4. SVC-2 事实勘误

### 4.1 CSV 83/91 字段映射（替代 SVC-2 §4.4、旧 `svc2_derived_corrections.json` 的 22）

`ctl_s0/model/loss_log.csv` 为 50 个数据行、表头 83 列、数据行 91 列。按 `train_slam.py` 的 `loss_row` 插入顺序与哨兵值交叉验证，真实 layout 如下：

| row 索引 | 内容 | 可靠性 |
|---|---|---|
| 0–22 | header 0–22，含 `lidar_valid_ratio`（22） | 按 header 可靠；22 是最后一条可靠列 |
| 23–30 | 8 个 aux 字段：`aux_depth_policy`、`aux_depth_unknown_drop`、`aux_depth_unknown_drop_reason`、`aux_depth_unknown_drop_total`、`aux_depth_future_skip_total`、`aux_depth_other_skip_total`、`aux_rgb_invalid_total`、`aux_effective_update_total` | 值有效，但 header 无此 8 列 |
| 31–90 | header 23–82（整体后移 8） | 按 `row_index = header_index + 8` 可靠 |

**替代结论：**

- `first_unreliable_index` 更正为 **23**，`first_unreliable_column` 为 `depth_dynamic_mask_ratio`；不要再说“22 之后全错”或“列 22 是第一条错列”。旧 `svc2_derived_corrections.json` 的 `first_unreliable_index=22` 作废，但旧文件原样保留。
- `confirmed_dynamic_voxels`（header 27）在 **row 35**，50 个数据行均为 `0`；`source_to_publish_latency_sec`（header 28）在 **row 36**，范围 `60242617.07585859–60242628.421798944 s`；`dynamic_candidate_points`（header 26）在 row 34。
- 撤回“confirmed_dynamic_voxels 不能读出、只能 unknown”的过度保守说法；但 `confirmed_dynamic_voxels=0` 只是 50 个日志行的 **map 状态观测**，不能证明场景无运动，也不能证明无动态证据。场景是否有运动仍为 `unknown`；空 clear 仍可能由时钟门、候选不足、遮挡、低纹理等造成。
- `lidar_cloud_ts`（header 19）在 0–22 可靠区间，报告用它统计 source span/back/equal 是合法的；`source_to_publish_latency_sec=row[36]` 也独立支持混域量级。
- 旧 CSV 与旧 JSON 均不修改、不覆盖；本条作为追加勘正，审查时与原文件合读。

### 4.2 warning 单调性、clear 配对与 source_hz（替代 SVC-2 §4.2、§4.3、旧交付 §2）

**更正后事实：**

- 混域事实成立：113 条 warning 的 latency 与 `ros_now − header` 同量级；CSV row 36 也给出 `60242617.08–60242628.42 s`，与 `header_age=60242616.7708 s` 一致。
- **“单调增长”不成立**：113 条 latency 中有 **33 次相邻下降**；source time 在 49 个相邻转换中有 **15 次后退、1 次相等**。应表述为“量级一致、总体随运行时间增大但非单调，局部回退与源时间后退一致”；这不是混域结论的反例，而是同一源时间抖动的表现。
- **113 条 clear 不是外部 ack**：日志中 113 条 warning 行均含 `publishing empty clear cloud`，源码 `train_slam.py:4894-4897` 在同一分支先 warning 后 publish；可支持“每条 warning 对应一次同路径 clear 发布”。但这是**日志级配对**，不是订阅端 ack，不能写成“113 个 clear 均被外部消费/确认”。
- `voxel_source_hz` 是 `DynamicVoxelMap.source_rate_hz` 的全局 trailing-window 事件率（`train_slam.py:1396-1401`），只统计被接受的 `observation_ts` 全局推进；`voxel_update_hz` 是 `update()` 调用率。末窗 0 Hz 只说明 trailing 5 s 无更新/无全局源推进，不能证明逐 cell 饥饿，也不能证明无动态证据；6 Hz 撤回正确，确认饥饿只能保留 `suspected`。

**替代结论：**

- 删除“latency 单调增长”“113 clear 是 113 个外部 clear”的表述。
- 保留“clock_safe=False 强制发布 empty clear”的因果链；空 clear 只证明发布门清空，不证明场景无运动、不证明体素表为空。

## 5. SVC-2 J1：撤回 wall offset，改为 monotonic per-evidence 合同

### 5.1 撤回项

1. **撤回** `offset_src_to_rt = recv_wall − header_source`、`source_now = now_ros − offset`、再调用 `_select_frontend_voxels(..., 0.1)` 的全局 wall/source 偏移方案。它仍是全局 offset，不是 Planner §12.8.28 SVC-F2 要求的“同一进程 monotonic 接收/完成/发布时间，且与实际产生该体素证据的观测关联”，违反合同，不可执行。
2. **撤回** `0.434 s` 是“配对实耗”的说法。该值是 `60242617.026 − 60242616.5920624 = 0.4339376` 的首条 warning 粗反推，不是配对实耗；报告自身也显示 offset 在 `60242616.779–60242617.852` 间漂移约 `1.07 s`，固定 offset 假设不成立。
3. **限定** `recv_age=0.178757 s`：它只是 `clock_preflight` 中 `frame_uid=0` 在 ready 时的帧接收年龄（wall 域），不是某个动态结果的 publish 延迟，不能外推为发布实耗，也不能作为“修正后仍失败”的配对证据。
4. **保留** “时钟修正不承诺通过”：当前唯一直接观测是 frame 0 在 ready 的 `recv_age=0.178757 s > 0.1 s`，故不能保证通过；0.434 s 只是估算，不是配对实耗。

### 5.2 可执行替代设计：同一进程 monotonic per-evidence

**目标合同：** 发布门只做同域相减，并把“产生该体素证据的观测”与发布时刻绑定；不再用任何 wall/source 全局偏移，不置零、不 clamp、不用当前 wall 替换旧 header。

#### A. 时钟与年龄定义

- `source_ts`：沿用现有 `lidar_cloud_ts`（回退 `header_ts`）的 source header，**旧 source 时钟不改**。
- `recv_mono_ns`：同一进程在**唯一接收/绑定点**读取的 `time.monotonic_ns()`。
- `publish_mono_ns`：同一进程在发布门读取的 `time.monotonic_ns()`。
- `evidence_id`：每条 LiDAR/cloud 消息一个稳定 id（同一消息在相机复用、候选复制、聚合中保持不变）。
- `latest_source_ts`：同一 LiDAR 流当前被接受的**最新 source 时间**，不是当前 frame 的 `observation_ts`，也不是发布时刻；其自身必须携带接收时的 `recv_mono_ns`。
- 每个 cell 保存 `last_source_ts`、`last_evidence_recv_mono_ns`、`last_evidence_id`。
- 只允许：
  - `publish_age = publish_mono_ns − evidence_recv_mono_ns`（同一进程 monotonic，单位 ns）
  - `source_age = latest_source_ts − cell.last_source_ts`（同一 source 域）
- 禁止：`source_ts − recv_mono`、`source_ts − wall`、`wall − source_ts` 的任何直接比较；跨进程/跨主机/未知 clock domain 的年龄一律不可用。

#### B. 具体传递接点

1. **接收/绑定点**：在 `train_slam.py:4395-4417` 将 `observation_ts` 取为 `viewpoint_cam.lidar_cloud_ts` 的同一回调中，一次性生成 `evidence_id`，并记录 `source_ts=lidar_cloud_ts`、`recv_mono_ns=time.monotonic_ns()`。**不得**在每台相机复用、每次候选生成时重新 stamp `recv_mono`；相机复用只能引用原 evidence。
2. **候选传递**：`train_slam.py:639-651` 的 `_voxel_update_step` 把 evidence 元组（`evidence_id/source_ts/recv_mono_ns`）随候选一起传入 `DynamicVoxelMap.update`，聚合/去重后仍保留 provenance。`latest_observation_ts` 仍只表示 map 的最新 accepted source，不能当作“当前 frame 的 publish 延迟”。
3. **cell 保存**：`train_slam.py:1427-1500` 的确认/过期路径在每个 cell 上保存**最后一条被接受的** evidence（`last_source_ts/last_evidence_recv_mono_ns/last_evidence_id`）。只有 source 前进且被接受的新 evidence 才刷新；同一 evidence 的重复发布、旧相机复用、旧 source 重放**不刷新**。
4. **发布门**：`train_slam.py:4875-4880` 取 `publish_mono_ns`（不再取 wall）；`1571-1580` 对发布集合中的每个 cell 计算 `publish_age` 与 `source_age`。若按组发布，取组内所有 cell 的最坏值（最大 `publish_age`、最大 `source_age`）；任一组员不满足即整组 clear。
5. **发布/clear**：`train_slam.py:4888-4897` 保留现有分支；有效 non-empty cloud 继续携带原 source header 作为 provenance；clear 仍用当前 ROS time 发布，但必须带明确 reason（见 D）。不新增事件族。

#### C. 接受/拒绝规则

**接受（全部满足才可发布 non-empty valid cloud）：**

- evidence/provenance 完整：`evidence_id`、`source_ts`、`recv_mono_ns` 均存在且有限；
- 同一进程 monotonic 域，且能关联到实际生成该 cell 的 evidence；
- `publish_age <= 0.1 s`（固定值，不新增阈值）；
- `source_age <= 0.5 s`（固定值，不新增阈值）；
- `latest_source_ts` 来自同一 LiDAR 流，且其自身 `recv_mono_ns` 到 `publish_mono_ns` 的年龄 `<= 0.1 s`；否则即使 cell 的旧 source 仍“看起来新”，也判 `clock_unbound`，**不得让无新 source 的 cell 靠冻结存活**；
- 现有 `min_hits=3`、`observation_window_sec=0.5`、`min_observation_dt=0.01`、`min_observation_span_sec=0.05` 仍满足。

**拒绝（任一条即 clear，并带明确 reason）：**

- 缺失 `recv_mono_ns`/`evidence_id`/`source_ts`，或非有限、负年龄、跨进程/未知 clock domain、无法关联到 evidence：`clock_unbound`（若确属未知原因，标 `unknown`，不得静默放行）；
- `publish_age > 0.1 s`：`publish_late`；
- `source_age > 0.5 s`：`stale`；
- `latest_source_ts` 自身接收年龄 `> 0.1 s`：`clock_unbound`（不是 cell 的 `source_age`，用于防止无新 source 冻结）；
- source 超前/乱序/回退：分别 `future`/`out_of_order`，不得置零、clamp 或回退到旧 cell；
- 空表但时钟与 provenance 均安全：`no_confirmed_cells`；
- 旧相机复用/重复 evidence：不续命；按上述年龄判定，不得刷新历史。

#### D. 状态有界、去重与清理

- 每个 cell 仅保留常数大小的最后 evidence（`last_source_ts/last_evidence_recv_mono_ns/last_evidence_id`）；命中窗口、hits 等沿用现有结构。
- evidence 去重索引只覆盖当前观测窗口内的 `evidence_id`，随 `max_age_sec=0.5`/`observation_window_sec=0.5` 或 cell 过期/剪除而删除；不得保留整轮历史，不得用历史标签续命。
- cell 过期/剪除时同步删除其 evidence 引用；`measurement_stop` 后回调不再写入、不再发布，pending evidence 与临时状态一并清理。
- 聚合只保留每个 cell 的最后 accepted evidence；不做跨 cell 的无界 provenance 图。

#### E. 默认路径兼容性与无法关联策略

- 不新增配置开关或阈值；默认 live 路径仍使用原 source header 作为有效 cloud 的 provenance。
- 若调用点没有 `recv_mono`/`evidence_id`（legacy、replay、offline、跨进程输入等）：**不得**回退到 `wall − source` 或全局 offset；直接 clear 并标 `clock_unbound`/`unknown`。这样行为上仍保持“不能证明新鲜就不发布”的兼容语义，但不再伪装新鲜。
- replay/offline 分支与 live 分支保持分离；replay 行为不能作为本设计的生产验收证据。
- 无法关联时整组 clear，不做部分发布；空表仍走 `no_confirmed_cells`，与时钟 clear 分列。
- `use_sim_time=false`、source header 语义、4 s LiDAR stale 均不改。

#### F. 固定保留值（不新增阈值）

| 参数 | 保留值 | 本设计中的含义 |
|---|---:|---|
| publish age 上限 | `0.1 s` | `publish_mono − evidence_recv_mono` 上限 |
| source age 上限 | `0.5 s` | `latest_source − cell.last_source` 上限 |
| `min_hits` | `3` | 不变 |
| `observation_window_sec` | `0.5` | 不变 |
| `min_observation_dt` | `0.01` | 不变 |
| `min_observation_span_sec` | `0.05` | 不变 |
| `lidar_depth_max_dt` | `0.1 s` | 不变 |
| LiDAR stale | `4.0 s` | 不变 |
| `use_sim_time` | `false` | 不变 |

#### G. CPU 正反例（设计验证用，本轮不执行）

**正例：**

1. **header 任意平移**：`source_ts` 在 source 域任意前后平移，`recv_mono`/`publish_mono` 不变 → `publish_age` 不变；只要 `source_age <= 0.5`、hits 达标，仍发布 non-empty valid cloud，并保留原 header。证明不再用 `wall − header`。
2. **新鲜非空 valid**：`publish_age=0.05 s`、`source_age=0.1 s`、`latest_source` 自身 recv age `0.05 s`、3 hits → 发布非空 valid，header 原样。
3. **暂静后复动**：静默期 cells 按 `source_age=0.5 s` 过期，不靠旧 source 冻结；复动后必须重新累计 3 hits（窗口 0.5/span 0.05/dt 0.01）才发布，不使用历史标签。
4. **同流多 evidence 聚合**：各 cell 都绑定自己的 evidence；组内最大 `publish_age<=0.1` 且所有 `source_age<=0.5` → 发布；旧 evidence 不刷新。

**反例：**

1. `publish_age=0.12 s` → clear，reason=`publish_late`；不得 clamp 到 0.1 或置零。
2. `source_age=0.6 s` → clear，reason=`stale`。
3. 缺失 `recv_mono`/`evidence_id`，或非有限/负年龄/跨进程未知 clock domain → clear，reason=`clock_unbound`/`unknown`；不得回退 offset。
4. **旧相机复用**：同 evidence 再次进入，不刷新 `last_evidence_*`；若无新 source 且 `latest_source` recv age >0.1 → `clock_unbound`；若 cell source 已 >0.5 → `stale`。
5. **聚合/多源**：不同 LiDAR 流或无法证明同 clock domain 的 evidence 不得拼成一个 cell 发布；整组 `clock_unbound`，不挑选某一流做全局参考。
6. **future/乱序/回退**：分别 `future`/`out_of_order` clear；不回退旧 cell，不置零、不 clamp。
7. **stop**：`measurement_stop` 后回调无写入、无发布；pending evidence 清理，不得在停止后补发。
8. **无新 source 冻结**：`latest_source` 自身 recv age >0.1 → 即使旧 cell 的 `source_age` 仍小，也 `clock_unbound`；防止“没有新源→永远新鲜”。

## 6. 勘误后仍成立与仍未知

### 6.1 仍成立（不因勘误改判）

- `438/434/419`、`419 = 434 − 15 = 423 − 4`、4 项 no-op 的 step_seq/iteration/skip id。
- `5574 = 3710 + 1801 + 63`、`6466 = 3710 + 2756`、`4996 = 3211 + 1785`、`1451 = 1+1159+116+172+3`。
- transport `953/2656` 的 cohort 与 `1801` bridge `drop_full` 分离；`1801` 不是网络/ATS 丢包。
- `338 = 341 − 3`、`338 = 117 + 221`、`7/338`、`complete=false`、shortfall `451.282235 ms`；timely fail 不变。
- 时钟混域事实、113 warning、末窗 0 Hz 的“无更新/无源推进”可观测含义；6 Hz 撤回。
- 场景是否有运动、末窗 0 Hz 具体原因、1760 内部 provenance 原因、确认饥饿：仍 `unknown`/`suspected`，不新判根因。

### 6.2 明确未做/不承诺

- 未实施任何源码修复；monotonic per-evidence 方案仅为设计。未运行 ROS/GPU/回放/CPU 新实验，未做参数扫描、四臂比较、阈值调整。
- 不承诺正向动态检测、实时性、吞吐、AUX 收益；不改变 `g=0.5 s` 非吞吐上界、AUX 无收益等既有裁定。
- 不修改原两报告、旧 `svc1_svc2_counts.json`、旧 `svc2_derived_corrections.json`、旧 `delivery.md`、旧 `hashes.sha256`、原证据、`plan.md`、`review.md`、源码；不 commit/push。

## 7. 闭合状态

- 本文只完成六项文字/设计勘误，**不自行宣告 diagnosis 闭合**。`svc1_closed`、`svc2_closed`、`fix_design_ready` 是否可由 false 改判，需独立 Reviewer 合读本文后裁定。
- 本文不重新判断根因；1760 的 provenance 内部原因按 Review 保持 `unknown`，不扩查。
- 交付 hash 绑定见 `output/s6/tmr_preflight/service_diagnosis/revision1/delivery.md` 与 `hashes.sha256`；旧 hash 清单与旧 JSON 原样保护。
