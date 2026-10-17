# SVC-1 真实优化完成与输入服务量对账

日期：2026-10-23。范围：只读 `plan.md` §12.8.28 与唯一 attempt `attempt_20261022T143722Z` 及其已冻结 R4 事件/DB、integrity、bridge/frame lifecycle 计数和必要生产接点。未运行 ROS/GPU/回放/新实验，未改源码、配置、plan、review、原 attempt 或既有交付。本报告只解释既有计数，不改变任何失败/不足裁定。

## 1. 目标

1. 逐项闭合 `438` 次真实同步完成、`434` 条 R4 `optimizer_completed`、服务窗 `419` 条完成之间的关系，定位 iterations `1000/1100/1300/1400` 缺失完成 stage 的实际分支及可证根因。
2. 给出 cloud `received 5574 / enqueued 6466 / dequeued 4996 / outcome 1451` 各自分母、阶段和末端在途量，禁止跨阶段相减冒充丢包。
3. 保持 bridge `queue-full 1801` 与 transport-drop `953/2656` 两个口径分离，说明后者是 RGB-keyframe `flush` 队列而非网络/传输丢包。
4. 解释 accepted `359 train + 59 test`、timely 分母 `338`/分子 `7`、warm-up `15`、末秒右删失，以及服务窗 `complete=false`。
5. 输出可复算的机器计数与最小必要修复设计；本轮不实施修复。

## 2. 输入

基线先于分析捕获于 `output/s6/tmr_preflight/service_diagnosis/`：HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`、branch `refs/heads/code-advice-priority-implementation`、dirty `323` 项、tracked diff `931680` bytes。证据文件与源码 SHA256 见 `evidence_hashes.json`，机器计数见 `svc1_svc2_counts.json`，复算脚本为 `svc1_reconcile.py`、`svc1_reconcile_v2.py`、`svc1_cloud_cohort.py`、`svc_counts.py`。

主证据（只读）：

- `ctl_s0/r4/events.jsonl`：44,167 events；`ctl_s0/r4/events.sqlite3` 同源同数，无 DB-only 记录。
- `ctl_s0/r4/integrity_service.json`：窗口端点、timely/transport/optimizer 汇总。
- `ctl_s0/release_plan.json`、`ctl_s0/r3_manifest.json`、`ctl_s0/model/slam_cfg.json`、`ctl_s0/slam_cfg.json`。
- 生产接点：`utils/tmr_flow.py:192-204`、`utils/submit_ledger.py:99-124`、`ros_bridge.py:660-668`、`scene/__init__.py:1138-1150`。

## 3. 复算方法

1. **optimizer 单链连接**：按 `step_token` + `iteration` 把 request → submitted → lock acquired → `optimizer_step_verified` → `optimizer_completed`/`skip` → `optimizer_sync_completed` 串成 occurrence；再按 `completion_monotonic_ns` 与 `[start_ns,end_ns)` 判定是否在服务窗。每个 token 只允许一个终态，禁止把 submitted、verified、completed、synced 混作同一分母。
2. **缺口定位**：对 438 个 verified 逐个查找后继事件；对无 `optimizer_completed` 者，读取同一 occurrence 的 `changed`、`before_digest/after_digest`、skip reason 与 skip event id，并核对 sync 是否在窗内。
3. **cloud 漏斗**：以 occurrence id 为键，分别统计 bridge 入口 `received`、`enqueued`、`drop_full`、无效消息拒绝、scene 侧 `dequeued`、`cloud_outcome` 及末端队列快照；每一步只与自己的上游阶段比较，不把 `enqueued_all_topics` 当 cloud 分母。
4. **pair cohort**：transport-drop 只取服务窗内 RGB-keyed `synced` occurrence 为分母，以 `flush(Provider_keep_latest)` 为分子；cloud `drop_full` 不进入该 cohort。
5. **timely**：只取窗内 accepted train；扣除距 `end_ns` 不足 1 s 的末秒右删失，得到成熟分母；成熟样本中只把 `≤1 s` 且有完成证据者计为 timely。
6. **窗口**：warm-up 固定 `[ready, ready+5s)`，服务窗 `[start,end)`；`complete` 由 `end_ns` 是否到达 target D 判定，不由样本是否“看起来够多”推断。

## 4. 结论证据

### 4.1 438 / 434 / 419 逐项闭合

| 量 | 值 | 语义 |
|---|---:|---|
| submitted / verified / sync completed | 438 / 438 / 438 | 438 个 optimizer 操作均有 CUDA sync 完成证据；用于 gate/terminal |
| R4 `optimizer_completed` | 434 | 仅表示“有参数变化且进入有效 RGB 更新”的完成 |
| 服务窗 `completed_steps` | 419 | `434 − 15` 个 `[ready,ready+5s)` warm-up |
| 服务窗 `optimizer_sync_completed` | 423 | 供第二重校验：`423 − 4 = 419` |

恒等式：`419 = 434 − 15 = 423 − 4`。`434` 不是 `438` 的漏记，`419` 也不是第三种完成；三者分别是 sync、有效更新、窗内有效更新。

`1437 = 438 submitted + 999 cancelled_aux_skip`；`lock_acquired` 同为 1437。skip 原因合计 `999 unknown_or_future_auxiliary_depth + 4 no_parameter_change`。因此 4 项缺口不是孤立丢事件，而是同一分支的 4 次正常终止。

### 4.2 4 项缺失完成 stage 的实际分支（已证）

| step_seq | iteration | skip event id | verified `changed` | before/after digest | sync 在窗内 |
|---:|---:|---:|---|---|---|
| 253 | 1000 | 28215 | false | 相同 | 是 |
| 302 | 1100 | 32001 | false | 相同 | 是 |
| 374 | 1300 | 38780 | false | 相同 | 是 |
| 414 | 1400 | 42589 | false | 相同 | 是 |

接点：`utils/tmr_flow.py:192-194` 在 `optimizer_step_verified(changed=false)` 之后直接

```python
if not step_result.changed:
    return emit(self, 'skip', camera, reason='no_parameter_change', ...)
```

不再发 `optimizer_completed`；而 `utils/submit_ledger.py:99-124` 的 `completion()` 独立发 `optimizer_sync_completed`。两条写路径互不依赖，所以“sync 已完成、completed 缺失”是设计上的两个语义，不是竞态或丢写。

**根因（proven）**：4 项均走 `no_parameter_change` 终态；`_select_frontend_voxels`、voxel 锁、map writer、NumPy overflow 均与该缺口无关。

**限定**：`changed=false` 只表示该步 before/after 参数 digest 相同，不证明所有参数在整个训练中绝对未变，也不证明其他 iteration 无更新；不能把 4 次 no-op 外推为“优化器未工作”。

### 4.3 cloud 与 mixed-topic 计数

cloud 入口是三个互斥分区，入口总量守恒：

```
received 5574 = enqueued 3710 + drop_full 1801 + invalid 63
```

`invalid` 为 bridge 侧空/无效消息拒绝，发生在 `ros_bridge.py:660-668` 的入队判断之前。`drop_full` 是 `pointcloud_queue.full()` 分支，队列上限 500；它不是 transport 丢包。

全 topic 缓存计数：

```
enqueued 6466 = cloud 3710 + rgb 2756
dequeued 4996 = cloud 3211 + rgb 1785
```

因此 `5574 / 6466 / 4996` 不是同一分母。`6466` 是双 topic 入队总量，`4996` 是双 topic 出队总量；两者相减没有“丢 1470 条”的含义。

cloud 消费侧：

| 量 | 值 |
|---|---:|
| cloud dequeued | 3211 |
| cloud outcome | 1451 |
| outcome 细分 | bootstrap 1 + pending_aggregate 1159 + tiny 116 + loss_gate 172 + stop_gate_draining 3 |
| dequeued without outcome at end | 1760 |
| still queued at end | 499 |
| in-flight | 2259 = 1760 + 499 |

`2259` 是在 `measurement_stop` 时刻尚未到达终态的 cloud；其中 499 仍在队列、1760 已出队但未写 outcome。末端快照不是丢包，也不能倒推为失败；它是右删失在途量。`cloud_sampled=1332` 是采样/并入统计，不是事件终态，不能与 1451 相加或相减。

### 4.4 953 / 2656 的来源与分母

- 分母 `2656`：服务窗内、RGB-keyed 且 `rgb_received` 的 `synced` occurrence。
- 分子 `953`：同一窗内 reason 为 `flush`（`Provider_keep_latest`）的丢弃；`flush` 总数 968，窗外 15。
- 该 cohort 内 RGB `drop_full=0`；`synced 5512 = rgb 2756 + odom 2756`，odom 不进入分母。

所以 `953/2656` 是“RGB 键帧在 keep-latest 策略下被新帧替换”的比率，不是网络传输丢包，也不是桥接队列满。`1801`（cloud `drop_full`）与 `953/2656` 的实体、阶段、分母均不同，禁止合并、互相替代或相减对账。`1801` 的合法表述只是“桥接 cloud 队列满导致 1801 条未入队”。

### 4.5 accepted、timely、warm-up、右删失

| 量 | 值 | 说明 |
|---|---:|---|
| accepted train | 359 | 全窗 |
| 其中服务窗内 | 341 | 18 条在 start 前 |
| accepted test | 59 | 其中 57 在窗内 |
| timely 分母 | 338 | `341 − 3` 末秒右删失 |
| 成熟完成 | 117 | 有完成证据 |
| 成熟右删失未完成 | 221 | 截止时仍未完成 |
| timely 分子 | 7 | `≤1 s` 且有完成证据 |
| 阈值 | 95% / 1 s | 沿用，不调参 |

`338 = 117 + 221`。分子 7 只来自成熟完成样本；`221` 不是“超时失败”的同义词，而是在服务窗结束时仍未完成的右删失。另有 3 条距 `end_ns` 不足 1 s，不能要求其在窗内完成，故排除分母。timely 裁定仍为 fail，不能因分母重算而改判。

服务窗端点：ready `136545502999794 ns`，start `136550502999794 ns`（ready+5 s），end `136684920974294 ns`，target D `136685372256529 ns`；实测窗长 `134.4179745 s`，比目标短 `451.282235 ms`，`complete=false`。`complete=false` 是右删失，不是通过，也不是新增失败；95% 服务不能据此升级。

## 5. 最小修复设计（本轮不实施）

修复目标不是“把 434 改成 438”，而是让下游能在不伪造有效更新的前提下闭合账本。

**J1：补一个显式 no-op 终态，不改 `optimizer_completed` 语义。**
在 `utils/tmr_flow.py:192-194` 的 skip 分支之后（同一 occurrence 内）增加一个轻量派生字段或事件，例如 `optimizer_verified_noop`，携带 `step_token`、`iteration`、`before_digest=after_digest`、`skip_event_id`、`completion_evidence=cuda_event_synchronize`。聚合侧以 `438 = 434 completed + 4 verified_noop` 闭合，`419 = 423 sync_in_window − 4 verified_noop`。禁止对 `changed=false` 直接补发 `optimizer_completed`；那会把 4 次 no-op 计成有效更新。

**J2：把 cloud 账本改为“同一 occurrence 的终态机”。**
在 `ros_bridge.py:660-668` 与 `scene/__init__.py:1138-1150` 之间保留 occurrence id 和 stage 标签；末端输出四行互斥量：`received = enqueued + drop_full + invalid`、`dequeued = outcome + dequeued_no_outcome`、`in_flight = queued + dequeued_no_outcome`、`outcome = Σreason`。对 `measurement_stop` 之后到达的 outcome 记 `censored_at_stop`，不得回填为 loss。

**J3：cohort 自带标签与分母。**
`integrity_service.json` 的 transport 项显式写 `cohort=rgb_keyframe_synced`、`denominator=2656`、`numerator_reason=flush`，并与 `bridge_cloud_drop_full=1801` 分列；报告中禁止出现“总丢包”单值。

**生产 CPU 反例清单（设计验证用，不在本轮执行）**：

1. 构造 `step_result.changed=false`、digest 相同：现路径应产生 `skip(no_parameter_change)` 且无 `optimizer_completed`，但仍有 `optimizer_sync_completed`；验证 J1 只加 no-op 终态，不增 completed。
2. 对同一 token 重复调用 `completion()`：`pending.pop` 后第二次返回 `None`，不得重复计数；验证账本按 token 去重。
3. 构造 `received=10, enqueued=6, drop_full=3, invalid=1`：验证 `6+3+1=10`；若代码用 `enqueued_all_topics` 作分母，反例必须失败（可捕获 `6−10` 的负值）。
4. 构造 cloud 在 `end_ns` 前 dequeued、outcome 在 `end_ns` 后写入：验证计为 `dequeued_no_outcome` 而非 loss，并标 `censored_at_stop`。
5. 构造 RGB `synced` 与 cloud `drop_full` 同时发生：验证 `953/2656` 分子不含 cloud，`1801` 不被并入。
6. 构造距 `end_ns` 0.5 s 的 accepted train：验证其进入右删失集合，不进入 338 分母。

## 6. 验证标准

1. `438 = 434 + 4`、`419 = 434 − 15 = 423 − 4`，4 项 step_seq/iteration/skip id 与上表逐项一致。
2. `5574 = 3710 + 1801 + 63`；`6466 = 3710 + 2756`；`4996 = 3211 + 1785`；`1451 = 1+1159+116+172+3`；`2259 = 499 + 1760`。
3. `953/2656` 的 cohort、分子 reason、分母 key 可独立复算；`1801` 不出现在该分母中。
4. `338 = 341 − 3`、`338 = 117 + 221`、timely `7/338`；`complete=false`、shortfall `451.282235 ms`。
5. 所有既有裁定不变：timely fail、transport `953/2656`、bridge `1801`、服务窗不足、AUX 无收益、g=0.5 s 非吞吐上界。
6. 报告/JSON hash 与本轮清单一致；`source_zero_diff.patch` 为空且 tracked diff 相对基线无增量。

## 7. 失败边界

- **warm-up 边界**：`[ready, ready+5 s)` 的 15 条必须整组排除；边界事件若恰好落在 5 s，应按半开区间判定并在复算表中保留原始 ns。不得用“前 15 条”代替按时间排除。
- **末秒右删失**：3 条距 `end_ns` 不足 1 s，只能右删失；221 条成熟未完成也不能全部称为超时失败，其中包含在 `end_ns` 前尚未获得完成证据者。
- **`complete=false`**：窗口比目标短 451.282 ms；不得把 `end_ns` 当作 target D，也不得用补样本方式凑满。
- **事件源**：jsonl 与 sqlite 当前同为 44,167 条；若未来不一致，以带完整性校验的主源为准并显式标 unknown，不得合并两边计数。
- **重复 token / 重放**：同一 token 的重复 completion 必须去重；当前未发现重复，但设计需防回归。
- **日志缺失**：若某 occurrence 缺 request 或 lock 记录，只能标 `incomplete_evidence`，不得用差值补写。
- **CSV**：本报告不使用 `loss_log.csv` 的任何错位列；SVC-2 已单列其布局限制。
- **范围**：本对账不评价动态检测质量、不评价 AUX 收益、不把 0.5 s 停止裕量当作实时性收益。

## 8. 参数初值或保留值

本轮全部保留，不调参：

| 参数 | 保留值 | 作用 |
|---|---:|---|
| timely deadline | `1.0 s` | accepted train 的及时门 |
| timely threshold | `0.95` | 服务验收阈值 |
| warm-up | `5.0 s` | 从 ready 起排除 |
| bridge cloud queue max | `500` | `drop_full` 的容量边界 |
| `queue-full` 口径 | `1801` | 桥接层独立计数 |
| transport cohort | `953/2656` | RGB-keyed `synced` + `flush` |
| 优化器完成口径 | `434` | 有效 RGB 更新，不改成 438 |
| 服务窗完成口径 | `419` | `434 − 15`，不改成 423 |

本轮不实施 J1–J3；待独立 Reviewer 核对新增结论后，再决定是否进入最小修复与验证单。原 KF-STOP/errata 结论、attempt、review、plan 均不改。
