# SVC-1 / SVC-2 勘误定点复核（最终关闭）

日期：2026-10-23。角色：独立 Reviewer。范围仅 `tm_service_diagnosis_review.md` §5、`tm_service_diagnosis_errata.md`、`revision1/corrections.json`、`revision1/delivery.md`、`revision1/hashes.sha256` 与旧 `service_diagnosis/hashes.sha256`。前轮事实已由独立 Review 复算，本轮**未**重读源/attempt、**未**补调查、**未**运行 ROS/GPU/回放/CPU 实验或测试、**未**修改任何既有文件、**未** commit/push。只新增本 review 的 md/json。

## 1. 裁定

| 项 | 裁定 | 依据 |
|---|---|---|
| `errata_closed` | **true** | 六项勘误逐条落在前 Review §5 的最小更正范围内，无遗漏、无越界、无新增门 |
| `svc1_closed` | **true** | 1760/499 终态、221 timely 口径、digest 范围与 no-op 聚合均已按前 Review 改正 |
| `svc2_closed` | **true** | CSV 映射、warning 非单调、113 clear 非 ack、J1 撤回并改为同进程 per-evidence，均已改正 |
| `fix_design_ready` | **true** | J1 替代设计可直接实施：同域相减、per-evidence 关联、有界状态、缺元数据 fail-closed、固定参数、CPU 正反例齐备 |
| `report_with_errata_usable` | **true** | 原报告 + 勘误合读后可作为修复输入；旧报告/旧 JSON/旧交付未被覆盖 |

附加（非诊断结论，仅归档卫生）：新 hash 清单 **5/6** 通过，`tm_service_diagnosis_review.md` 一行已过期（见 §3）。该行不影响六项诊断与设计裁定，但归档前应重出该一行。

**未实施不等于诊断未完成。** 本轮只裁定“诊断与设计可关闭”，不把源码未改、实验未跑算作 `svc1/svc2/design` 未闭合；实施期未决点见 §5。

## 2. 六项逐条核对（前 Review §5 ↔ 勘误）

| # | 前 Review §5 要求 | 勘误落点 | 核对 |
|---:|---|---|---|
| 1 | 1760 = R3 `unknown` provenance、`offer=false` 非 future 静默返回、无 R4 终态；仅 499 queued；`2259` 拆账；补一个既有 `cloud_outcome(unknown_provenance)`，不新事件族 | E1 §3.1：同左；`in_flight_known=499`、`dequeued_no_terminal=1760`、`2259` 仅账本和；`1451=1+1159+116+172+3` 与 `admitted=1448` 按 occurrence 连接、不得直接等同 | 一致 |
| 2 | 末秒排除按 `rgb_received`；221 为 1 s 确定失败（`receive→end ≥1.071366774 s`）；右删失仅指最终完成时间；`7/338`、fail 不变 | E2 §3.2：同左；含 `rgb:11049` accept 0.866 s / receive 1.071 s 样例 | 一致 |
| 3 | `first_unreliable_index=23`/`depth_dynamic_mask_ratio`；0–22 可靠；23–30 为 8 aux；31–90 = header 23–82；`confirmed_dynamic_voxels=row[35]`（50 行 0）；latency=row[36]；旧文件不改 | E3 §4.1：同左；补 `dynamic_candidate_points=row[34]`；`confirmed=0` 仅 map 状态、不证明无运动 | 一致 |
| 4 | 删“单调增长”；33 次相邻下降、15 次源后退；113 warning/clear 仅日志级同路径配对，非 ack | E4 §4.2：同左；另记 1 次相等；`source_hz` 为 trailing 窗口事件率、饥饿仅 `suspected` | 一致 |
| 5 | 撤回 wall-offset、`0.434 s` 配对实耗、frame-0 `recv_age` 外推；改同进程 monotonic per-evidence；固定 `.1/.5/3/.5/.01/.05/.1/4.0/false`；旧相机不续命；`latest_source` 自身须新鲜 | E5 §5.1–5.2：撤回项、年龄定义、接点、接受/拒绝、有界清理、缺元数据策略、固定表、CPU 正反例全部落地 | 一致 |
| 6 | digest 仅六个模型张量；删 `optimizer_verified_noop`；用现有 `skip/verified/sync` 聚合 `438=434+4`；`434` 不变 | E6 §3.3：同左；`419=434−15=423−4`；禁止补发 `optimizer_completed` | 一致 |

补充核对：

- **六张量 digest**：`_xyz`、`_features_dc`、`_features_rest`、`_opacity`、`_scaling`、`_rotation`；明确排除 Adam moments、scheduler、cached grad 及其他非模型状态，且为单步前后比较。无不当前外推。
- **no-op 聚合**：未新增事件类型；`optimizer_completed=434` 保持；4 项 step_seq/iteration/skip id 与旧交付一致。
- **参数不空**：J1 固定表九项均有值（publish 0.1 s、source 0.5 s、hits 3、window 0.5、dt 0.01、span 0.05、lidar depth dt 0.1、LiDAR stale 4.0 s、`use_sim_time=false`），无占位、无“待定”、无新增阈值。
- **撤回彻底**：`offset_src_to_rt`、`source_now = now_ros − offset`、固定 offset、`wall−source` 比较均在撤回/禁止清单；`0.434 s` 明确降级为首条 warning 粗反推；`recv_age=0.178757 s` 明确限为 frame 0 在 ready 的帧接收年龄。
- **未扩大 unknown**：1760 provenance 内部原因、末窗 0 Hz 原因、场景是否有运动、确认饥饿仍 `unknown`/`suspected`，未新判根因。

## 3. Hash 与完整性核验

新清单 `revision1/hashes.sha256`（6 项）：

| 对象 | 结果 |
|---|---|
| `tm_kf_service_reconciliation.md` | 通过（`9097154e…`） |
| `tm_dynamic_voxel_clock_diagnosis.md` | 通过（`4feffc77…`） |
| `tm_service_diagnosis_review.md` | **不匹配**：清单 `f3e9c395…`，当前文件 `cc34db8d…` |
| `tm_service_diagnosis_errata.md` | 通过（`0f6d1e4e…`） |
| `revision1/corrections.json` | 通过（`bea2403e…`） |
| `revision1/source_zero_diff.patch` | 通过，且 0 bytes |

旧清单 `service_diagnosis/hashes.sha256`（9 项）：**9/9 通过**。旧交付 `delivery.md` = `6644ba45…`、旧 `hashes.sha256` = `b55a7d4c…`、`svc1_svc2_counts.json` = `0e76e40e…`、`svc2_derived_corrections.json` = `dcad5d2b…`，与 `corrections.json.preserved_artifacts` 逐项一致；旧文件未被覆盖。

对 `review.md` 失配的定性（只陈述可观测事实，不作动机推断）：

- 新清单写入时间 10:50:05，`review.md` mtime 10:50:15，`review.json` mtime 10:50:40。清单早于 `review.md` 最后一次写入 10 秒，属**跨轮并发收尾导致的过期绑定**，不是勘误内容改动。
- `corrections.json`、`errata.md` 的正文与**当前** `review.md` §5 六项逐条一致（§2 已核），因此结论与设计不受该行影响。
- 但“该清单冻结了原 review”这一归档声明当前不成立：不能据 `f3e9c395…` 复核现文件。归档前需重出这一行（或另附说明），不需要改 `review.md`、不需要新证据、不改变任何裁定。

源码/原报告：

- `revision1/source_zero_diff.patch` 与旧 `source_zero_diff.patch` 均 0 bytes。
- 原两报告 hash 在新旧两份清单中一致且通过，未被本轮勘误改写。
- 勘误正文与 `corrections.json` 明确声明未改 `plan.md`/`review.md`/源码、未 commit；本轮抽查与该声明不矛盾（除上述清单过期行）。

## 4. 替代设计可实施性

### 4.1 合同可执行

- 接收点一次性绑定 `evidence_id/source_ts/recv_mono_ns`；相机复用/候选复制不重新 stamp；cell 只保留最后 accepted evidence；发布门取 `publish_mono_ns`。链路（接收 → 候选 → cell → 发布）闭合，且 `latest_observation_ts` 的层级歧义已被点明（map 最新 accepted source，不是当前 frame 延迟）。
- 只允许 `publish_age = publish_mono_ns − evidence_recv_mono_ns` 与 `source_age = latest_source_ts − cell.last_source_ts`；两者各自同域。`source_ts−recv_mono`、`source_ts−wall`、`wall−source_ts`、跨进程/未知域相减均列为禁止。
- `latest_source_ts` 必须来自同一 LiDAR 流且自身 recv age ≤0.1 s，堵住“无新源→旧 cell 永远新鲜”的冻结通道。旧相机复用、同 evidence 重放不刷新。
- future/乱序/回退明确拒绝，不置零、不 clamp、不回退旧 cell；stop 后无写入/无发布并清理 pending。

### 4.2 有界性与拒绝

- 每 cell 常量大小（3 个 provenance 字段）；去重索引仅覆盖当前观测窗口（0.5 s），随窗口/cell 过期/剪除删除；不保留整轮历史、不做无界 provenance 图。**有界要求满足。**
- 跨进程/未知 clock domain、缺 `recv_mono`/`evidence_id`、非有限、负年龄 → `clock_unbound`/`unknown`，不回退 offset。**拒绝要求满足。** 可实施层面的判别依据是“接收点是否在本进程 stamp 过”，无需额外时钟探测。

### 4.3 默认路径与 fail-closed 边界

- 不新增开关/阈值；默认 live 路径仍以原 source header 作为 non-empty valid cloud 的 provenance。
- 行为变化仅两类且都已写明：①**仅缺元数据路径**（legacy/replay/offline/跨进程输入）由“可能按 wall−source 侥幸放行”变为 clear + 明确 reason，不伪造新鲜、不回退 offset；②有完整 evidence 的 live 路径改按真实 `publish_age/source_age` 判定（即修复本身）。第二类中“源停更 >0.1 s 即整组 clear”是反冻结的有意设计，不是隐式副作用。
- replay/offline 与 live 分离，且明确不得作为生产验收；无法关联时整组 clear，不做部分发布；空表仍 `no_confirmed_cells` 与时钟 clear 分列。**边界清楚，无需新增门。**

### 4.4 CPU 正例证据质量

- 正例 2 为**合格非空证据**：`publish_age=0.05 s`、`source_age=0.1 s`、`latest_source` recv age `0.05 s`、3 hits → 发布 non-empty valid 且 header 原样。正例 1（header 任意平移）同样要求发布 non-empty valid。不是“只证明不崩”的空跑正例。
- 反例覆盖 `.12` publish、`.6` source、缺元数据、旧相机、多源/聚合、future/乱序/回退、stop、无新源冻结，与前 Review §4.6.6 对齐。
- 实现自由保留：reason 字符串、evidence_id 形式、存储布局、测试 harness 均未过度规定；本轮不追加字段/阈值/新事件族。

## 5. 实施时真正未决点（不影响本轮闭合）

1. **接点行号以现源码为准**：`4395-4417`、`639-651`、`1427-1500`、`4875-4880`、`1571-1580`、`4888-4897` 是引用坐标，落地时需按当前文件定位唯一接收/发布点。
2. **reason 的承载方式**：自定义 cloud 消息是否有字段可带 reason；若无，只能日志/账本承载。属接口选择，不改变判定。
3. **`evidence_id` 生成与去重索引生命周期**：计数器/UUID、聚合去重键、随 0.5 s 窗口与 cell 剪除的删除时机需与现有窗口结构对齐。
4. **cell 结构与 `latest_source` 元数据**：新增 `last_source_ts/last_evidence_recv_mono_ns/last_evidence_id`；同时 `latest_observation_ts` 旁需保存其 `recv_mono`，否则“latest source 自身 ≤0.1 s”无法计算。存储布局属实现自由。
5. **组发布粒度**：以何为单位成组（单条 cloud / 单次 update），组内无 evidence 的 cell 是排除还是整组 clear，需选定并写清；建议按“参与本次发布的集合”取最坏值，与本设计一致。
6. **future/out_of_order 基准**：相对“该流最后 accepted source”还是“该 cell 最后 evidence”，需固定一种，避免同一消息在不同层得到不同标签。
7. **1760 终态的 reason 枚举**：选用哪个既有 `cloud_outcome` reason，如何保证每条 occurrence 恰好一个终态，以及 `1451` 与 `admitted=1448` 的 occurrence join 查询落点；重试仍禁止。
8. **no-op 机器可读字段（可选）**：若加布尔字段，需同步聚合侧；若不加，现有 skip 已足够。不得新增事件类型。
9. **replay/offline 注入缝**：CPU 测试需能注入 `recv_mono`，但该缝不得进入生产默认路径，且不得成为 wall fallback。
10. **归档卫生**：新清单中 `tm_service_diagnosis_review.md` 一行需重出（当前 `f3e9c395…` vs 实际 `cc34db8d…`）；这是文档绑定修复，不是诊断补证。

以上均为“实现选择/落点确认”，不构成新的诊断门，也不改变 `fail`/`unknown`/`suspected` 的既有裁定。

## 6. 停止

本轮只完成六项定点核对与替代设计可实施性审查。未改源码/配置/原报告/原 review/旧交付/旧 JSON/`plan.md`，未运行实验，未 commit/push。完成后即停止。
