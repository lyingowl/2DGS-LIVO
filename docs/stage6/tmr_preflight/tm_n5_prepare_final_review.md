# N5 修订版最终定点复核（三项阻断、terminal/服务合同与残余接线）

复核日期：2026-10-22  
复核对象：`scene/__init__.py`、`train_slam.py` 的 N5 增量，`scripts/tm_n5_runner.py`、`scripts/test_tm_n5_*`，`tm_n5_prepare_report.md`、`tm_n5_prereg.md`，以及 `output/s6/tmr_preflight/n5_prepare/` 的 revision 包。  
复核方式：只读代码/产物 + 无设备 CPU 复验；**未启动 GPU、ROS、publisher 或训练；未调用 `run --execute`；未修改实现、`plan.md`、`review.md` 或旧 raw。** 本文件是本次唯一新增的仓库文件。

## 0. 结论

**三项主阻断 P1-A/P1-B/P1-C 已按本轮 revision 关闭；但首臂失败合同仍缺一条 terminal 分支，属残余 P1。当前不批准启动四跑。**

| 项目 | 裁定 | 依据 |
|---|---|---|
| P1-A in-stack 欠账帧被硬排除 | **关闭** | 单遍严格接纳顺序，不再按 stack 分层；in-stack 可被选中并去重；N=0 不消费 Provider/RNG |
| P1-B 分析器只看 PSNR、可误采纳污染终点 | **关闭** | `analyze` 真实读 manifest/events/R4 sqlite，terminal/service 缺项 fail-closed；真实生产 schema 正例/污染负例均按预期 |
| P1-C train 退出即杀 publisher | **关闭** | N5 专用 `publisher_grace_sec=10`；仅 train rc=0 后给 grace；超时/失败非 ok；不延长优化窗 |
| P1-C2 首臂失败停止 | **部分关闭（残余 P1）** | `train/publisher` 非零与 handshake 无效会 `break`；但 **terminal 缺失/非法不会停止后续臂**，与预注册 §6 不一致 |
| P2 `--new-attempt` 根目录、缺 terminal 分析崩溃、`mask_id`、机制计数 | **关闭** | CPU 用例与代码路径均成立 |

因此可以声明的限定结论是：**N5 的候选定义、test-only terminal 合法性、服务采纳和 publisher grace 的 CPU/接线/字段合同已成立**。仍不能声明 N5 质量有效、四跑可执行、动态发布闭环或旧失败已回填。

---

## 1. 复核范围与证据边界

- 本轮只复核 N5 revision 新增的必要接点：候选、terminal 分析、服务门、发布器 grace、首臂停止、attempt 根目录、credit/N=0、patch/argv。
- 未重做 R0-R4 全套，未重审 DEPTH-D/SCALE-V 结论。SCALE-V 的 terminal/R4 产物只作为**生产字段合同参照**，不做旧实验重算或重新裁定。
- 所有 CPU 命令均 `CUDA_VISIBLE_DEVICES=""`，使用 `gs_env`。
- 独立真 schema 探针只在 `/tmp` 读取/复制，不写仓库；仓库内只新增本 review 文件。

---

## 2. P1-A：候选定义已改为严格接纳顺序单遍轮转

### 2.1 实现事实

- `BudgetAllocator.provider_priority_candidate` 直接遍历 `camera_provider.get_train_priority_cameras()`，**没有** `stack_uids` 排除，也没有 in/out-stack 两遍分层（`train_slam.py:231-262`）。
- `get_train_priority_cameras()` 返回 Provider 当前 train deque 的瞬时快照，test list 与 train deque 分离，逐出帧不在其中（`scene/__init__.py:357-368`）。
- 轮转集合 `_provider_attempted` 以 UID 记录，每帧每轮最多一次；本轮到无可尝试候选才清空并回退 legacy（`train_slam.py:247-260`）。
- 选中的 occurrence 若已在 `viewpoint_stack`，`_take_stack_camera` 从缓存栈弹出同一 occurrence（`train_slam.py:297-308, 3552`），priority 与 legacy 不会各训练一次。
- N=0 时 `provider_priority_candidate` 立即返回，`_provider_completions is None`，不调用 Provider API（`train_slam.py:243-245`）。

### 2.2 CPU 证据

`scripts/test_tm_n5_provider_priority.py` 独立复跑 **7/7，rc=0**，其中：

- `test_in_stack_deficit_and_new_arrival_order`：12 帧全在 stack、0 完成时按 uid 0..11 依次选中并各从栈移除一次；新到 uid 12 在本轮更早欠账 uid 11 之后才被选中；全部 attempted 后回退并清轮转，下一轮从 uid 0 重新开始。
- `test_n0_preserves_legacy`：使用冻结 ctl 分支 `recent_sampling_window=12`、`sample_recent_prob=0.8`，64 次选择与 legacy 选择/RNG 状态逐项一致；并断言 N=0 不调用 `get_train_priority_cameras`。
- `test_live_candidate_and_bounded_rotation`：test/evicted 不进入候选；skip 不 credit；5 次 `optimizer_completed` 才耗尽 quota。

**裁定：P1-A 关闭。** 实现与 Planner 明确选择的“所有在窗欠账帧严格接纳顺序单遍轮转、不按 in/out stack 分层；删除硬排除、去重仍生效；N=0 不变”一致。

---

## 3. P1-B：terminal 终点与采纳合同

### 3.1 分析器实际读取的生产文件

`analyze` / `_arm_side` 现在读取：

- `<run>/model/tmr_r3/terminal/measurements.csv`
- `<run>/model/tmr_r3/measurement_attempts.jsonl`
- `<run>/model/tmr_r3/terminal/manifest.json`
- `<run>/model/tmr_r3/events.jsonl`
- `<run>/r4/events.sqlite3`

对应代码：`_terminal_rows`（`tm_n5_runner.py:573-666`）、`_service_side`（`:733-844`）、`_terminal_status`（`:846-955`）、`_arm_side`（`:957-993`）、`analyze`（`:1021-1170`）。

`terminal_ok` 逐项检查：

1. manifest 可解析；`deadline_known=true`、`deadline_reached=true`；
2. `overrun_contaminated=false`、`out_of_bounds_completions=[]`、`map_mutation_after_deadline=false`；
3. `receipt_status=complete`、`receipt_count>0`、`receipt_invalid=[]`；
4. `terminal_measurements_nonempty=true`、`n_supported>0`；`target_progress_sec`/`admitted_progress_max`/`consumed_progress_max` 一致，`target_label` 为实际 consumed watermark；
5. R3 events 有 `phase=terminal` 的 `snapshot_completed`，无 `snapshot_missing`；
6. 所有 `split=test` 行共享同一 `snapshot_digest` 且等于 manifest；`map_epoch` 等于 manifest；`capture_monotonic_ns >= common_deadline_monotonic_ns`；
7. 每个被评分/attempted 的 `frame_uid` 在 R4 有 `accept_test` 且 `monotonic_ns < deadline`；
8. R4 可读，且无 `optimizer_completed` 在 deadline 或之后。

最终采纳为：

```text
quality_adopt = quality_pass AND protocol_pass AND service_pass
```

`quality_pass` 仍要求两个 seed 的共同 test 数、median≥0.2 dB、方向一致；`protocol_pass` 包含 terminal 合法性与 test-only/身份完整性；`service_pass` 包含两项 95% 服务门。任何缺项都给出原因且为 false。

### 3.2 真实生产 schema 对照（只核对字段，不重算 SCALE-V）

抽查 `output/s6/tmr_preflight/scaling_validation/runs/on_s0/` 的真实 terminal/R4 产物：

| 合同点 | 真实字段 | 真实样例 |
|---|---|---|
| terminal manifest schema | `schema` | `tmr-terminal-v1` |
| 截止 | `common_deadline_monotonic_ns` | `44308648329006` |
| 截止状态 | `deadline_known` / `deadline_reached` | `true` / `true` |
| 跨截止 | `overrun_contaminated` / `out_of_bounds_completions` | `false` / `[]` |
| receipt | `receipt_status` / `receipt_count` / `receipt_invalid` | `complete` / `1163` / `[]` |
| 地图变更 | `map_mutation_after_deadline` | `false` |
| terminal 非空 | `terminal_measurements_nonempty` / `n_supported` | `true` / `66` |
| 快照 | `snapshot_digest` / `map_epoch` | `15b732ac…b12a` / `1795` |
| 实际水位 | `target_progress_sec` / `admitted_progress_max` / `consumed_progress_max` | 三者均 `119.92278528213501` |
| 水位标签 | `target_label` | `actual_consumed_watermark_not_target_140` |
| CSV 行 | `phase` / `domain` / `split` / `frame_uid` / `image_md5` | `terminal` / `terminal` / `test` / 0.. / 36 位 md5 |
| CSV 快照/时间 | `snapshot_digest` / `map_epoch` / `capture_monotonic_ns` | 与 manifest 同 digest/epoch；`44310352037431` > deadline |
| CSV 指标 | `mask_id` / `valid` / `metric_schema` / `metric_version` / `n_elements` / `psnr` | `full` / `True` / `2` / `rgb_sse_v1` / `230400` / finite |
| R3 事件 | `phase=terminal`、`event=snapshot_completed` | `total_ms=1395.732124` |
| R4 表 | `events(event_id INTEGER PRIMARY KEY, stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)` | 与 `_read_r4_rows` 的 `SELECT payload` 一致 |
| R4 stage | `ready` / `deadline_bound` / `accept_test` / `accept_train` / `optimizer_completed` / `run_end` | 均有真实事件 |
| R4 截止 | `deadline_bound.common_deadline_ns` | `44308648329006` |
| R4 test 接受 | `accept_test.frame_uid` + `monotonic_ns` | 50 条，均早于 deadline |

独立 CPU 探针直接调用 `_terminal_rows`/`_service_side`/`_terminal_status` 读取上述真实产物，结果为：

- `terminal_ok=True`，18 项 terminal checks 全 True；
- `service_ok=True`，W 内 `accept_train=293`、`optimizer_completed=1107`、`completion_rate_hz≈8.208`、`window_complete=True`、无跨截止完成；
- terminal 50 行、attempted 50 行、`accept_test` 50 条，`needed <= accepted`；
- 将 manifest 的旧字段改为 `strict_same_budget_quality_adopt=false`、`quality_adopt=false`、`n_D_terminal_non_null=0`、`n_G_non_null=0`、`terminal_quality_status='no adopted terminal measurement; strict adoption false'` 后，**terminal_ok 仍为 True**——旧 train D/strict 不适用于 terminal-only，没有因其 false 误拒正常新端点；
- 在真实 schema 上分别污染 `overrun_contaminated=True`、`receipt_status='missing'/receipt_count=0`、错误 `snapshot_digest`、`capture_monotonic_ns` 提前到 deadline 前，`terminal_ok` 均为 False，reason 分别为 `not_overrun`、`receipt_complete`、`snapshot_digest_matches`、`capture_after_deadline`。

**receipt 与 R4 完成数不要求盲目相等**：该真实 run 的 `receipt_count=1163`，R4 全窗 `optimizer_completed=1157`（W 内 1107），两者因 skip/`no_parameter_change` 本来就可以不同；分析器没有把 `receipt_count` 与 `optimizer_completed` 做等值门，terminal/service 仍可通过。这与“只核对 receipt 存在且完整，不要求两者相等”的要求一致。

### 3.3 服务门与报告项

- `W=[ready+5s, deadline)`，deadline 取 R4 `deadline_bound.common_deadline_ns`，两臂同定义（`tm_n5_runner.py:733-844`）。
- 采纳门只有两项：`accept_train` 数与窗内 `optimizer_completed` 速率，均要求 N5 ≥ 同 seed ctl 的 95%。
- ledger 缺失/不可读、缺 `ready`/`deadline_bound`/`run_end`、窗口提前结束、跨截止完成、accept/completion 为 0 均 `service_ok=false`。
- 首次有效更新 95%/1s 与预览 2 Hz 是**报告项**，不是采纳门。真实 schema 探针中 preview 为 `measured, p10_hz=0.0, max_gap_sec=7.6389`（fail 状态），first update 为 `measured, 13/293`；二者都只报告，`service_ok` 仍为 True。这与“报告项不是新增采纳门”一致。

### 3.4 CPU fixture 的字段合同

`scripts/test_tm_n5_analysis.py` 的 fixture 使用与生产同名的字段（`phase/domain/split/frame_uid/image_md5/snapshot_digest/map_epoch/capture_monotonic_ns/mask_id/valid/metric_schema/metric_version/n_elements/psnr`），R4 使用真实表结构 `events(event_id, stage, occurrence_id, monotonic_ns, payload)`；不是另造一套字段。独立复跑 **8/8，rc=0**，覆盖：

- 合法正例（两 seed 共同 test、N5 +0.3/+0.25 dB、terminal/R4 合法、服务相同）→ `quality_adopt=True`；
- 污染/缺 receipt、错 digest、capture 早于 deadline、deadline 后 `accept_test` → terminal_ok false；
- `accept_train` 90 对 100、completion 90 对 100、ledger 缺失 → service false；
- 缺 terminal/attempts → 不崩溃，false+reason；
- 非 test 行、`mask_id` 非 `full`、`metric_schema/version` 错、重复/歧义身份 → protocol false；
- attempt 根目录指向新 attempt 时不回读旧 `runs/`。

**裁定：P1-B 关闭。** terminal-only 终点、receipt/跨截止/digest/epoch/capture/accept-before-deadline 和服务两门均已真实接入；旧 D/strict 没有被误用为 N5 终点。

---

## 4. P1-C：publisher grace 与首臂停止

### 4.1 publisher grace

`_supervise_with_grace`（`tm_n5_runner.py:398-457`）：

- train rc==0：publisher 最多获得 `PUBLISHER_GRACE_SEC=10` 秒自行收尾；grace 内 rc=0 → `ok`；仍存活 → `_stop(publisher)` 并返回 `publisher_incomplete`（非 ok）。
- train rc!=0：立即 `_stop(publisher)`，返回 `train_failed`，不给 grace。
- publisher rc!=0：停止 train，返回 `publisher_failed`。
- grace 只发生在 train 已退出之后，**不延长 139.869257 s 优化窗**，不改 PF1 的 11718 发布总量。

尾部算术仍为 `146.3853 - 139.869257 = 6.516043 s`；10 s grace 覆盖该已知尾部，但超时仍按失败处理，不声称所有机器/负载下 publisher 必然完成。

`scripts/test_tm_n5_run_control.py` 独立复跑 **5/5，rc=0**：grace 内成功、超时 `publisher_incomplete`、train 失败立即停、publisher 非零停 train、首臂失败 `not_started`。

### 4.2 首臂停止的已实现部分

`run()` 在 `outcome['status'] != 'ok'` 时 `break`，并把后续臂写入 `not_started`（`tm_n5_runner.py:511-513`）。这覆盖：

- publisher/train 子进程非零；
- `publisher_incomplete`/`publisher_failed`；
- `handshake_invalid`；
- OOM 等导致的 train 非零。

**裁定：P1-C 关闭；P1-C2 只关闭了进程/handshake 分支，见下节残余。**

---

## 5. 残余 P1-C2：terminal 缺失/非法不会停止首臂序列

### 5.1 合同与实现差异

预注册 §6 明确写：

> 首臂失败（train/publisher 非零、handshake 无效、**terminal 缺失**、OOM、协议违规）立即停止序列；后续臂记入 `not_started`。

但 `run()` 在 supervisor 与 handshake 之后只做：

```python
if outcome['status'] == 'ok' and not handshake['ok']:
    outcome['status'] = 'handshake_invalid'
...
if outcome['status'] != 'ok':
    not_started = list(run_ids[position + 1:])
    break
```

（`tm_n5_runner.py:504-513`）

`handshake_report_status` 只校验 publisher 的 `phase/released/published_total`，不读 terminal manifest/measurements/attempts/events/R4（真实 `handshake_report.json` 的键也没有 terminal 字段）。因此 **terminal 缺失或非法时，只要 train rc=0 且 handshake ok，该臂仍记为 `ok`，后续三臂继续启动。**

### 5.2 独立 CPU 反例

用 fake `launch` 让 publisher/train 都 rc=0、handshake mock 为 ok，run 目录中**完全没有 terminal 文件**：

```text
arms {'ctl_s0': 'ok', 'n5_s0': 'ok', 'ctl_s1': 'ok', 'n5_s1': 'ok'}
not_started []
launched 8
terminal manifest exists? False
```

即：四臂全部启动并被记为成功，`not_started` 为空。这与预注册的“terminal 缺失立即停止”直接冲突，且会把一个没有终点的首臂混入后续序列。

### 5.3 最小可操作修法

在 handshake 判定之后、写 `results[run_id]` 之前，复用现有 `_arm_side` 做一次 terminal 合法性门：

```python
if outcome['status'] == 'ok':
    arm_root = Path(attempt_root) if attempt_root is not None else package / 'runs'
    arm = _arm_side(run_id, arm_root)
    outcome['terminal'] = arm['terminal']
    if not arm['terminal']['ok']:
        outcome['status'] = 'terminal_invalid'
        outcome['terminal_reasons'] = arm['terminal']['reasons']
```

要点：

1. `_arm_side` 已包含 manifest/events/CSV/attempts/R4 与服务窗的 terminal 检查；train 进程此时已退出，R4 ledger 已关闭，读取时机成立。
2. 若担心 R4/trace 尚未落盘，必须 fail-closed（记为 `terminal_invalid` 并停止），不得继续下一臂；不要用“等一会再看”的静默重试改变序列语义。
3. 在 `scripts/test_tm_n5_run_control.py` 增加一个用例：fake publisher/train 均 rc=0、handshake ok、无 terminal 文件 → 只启动 2 个进程，`ctl_s0.status='terminal_invalid'`，`not_started=['n5_s0','ctl_s1','n5_s1']`。
4. 建议再加一个正例：用 `test_tm_n5_analysis` 同 schema 的 terminal/R4 fixture 构造合法首臂，确认 `run` 会继续到第二臂，避免“永远 terminal_invalid”的过度收紧。
5. 报告 §5（运行控制）需补一句“terminal 缺失/非法也走首臂停止”，与预注册 §6 对齐。

**裁定：这是本轮唯一残余阻断。修法很小，但在修复并补 CPU 用例前，不应把首臂失败合同称为已完成，也不应启动四跑。**

---

## 6. 其余定点检查

| 检查 | 结果 |
|---|---|
| `--new-attempt` 根目录 | `run_result.json` 写 `attempt_root`/`latest_attempt_root`；`analyze --runs-root` 优先显式，其次 attempt 指针；`runs/` 与 `attempts/` 并存且无指针时拒绝。CPU 用例通过 |
| 缺 terminal 分析不崩溃 | `_terminal_rows` 返回 errors，`analyze` 写 `quality_adopt=false` + reason，不抛异常。CPU 用例通过 |
| `mask_id` 必须 `full` | `_psnr` 拒绝非 `full`；真实 CSV 为 `full`。CPU 用例通过 |
| `frame_uid`/`image_md5` 歧义 | 一对多/多对一均拒绝；重复 MD5 不静默取子集。CPU 用例通过 |
| 机制 summary | 训练循环退出打印 `[N5] provider_priority_stats`（`train_slam.py:4750-4752`）；rotation/fallback 仍只由采样 `budget_tag` 估计，报告未把它写成精确事件平台 |
| credit 赋值合同 | 测试提取区域包含生产 `_r4_completion_event = r4_flow.gpu_completed(...)` 赋值行（`train_slam.py:4262-4269`）；仅 `stage='optimizer_completed'` 调用 `note_effective_completion`；`skip/no_parameter_change` 不 credit。CPU 用例通过 |
| N=0 实际 recent-bias 覆盖 | 测试使用 `recent_sampling_window=12`、`sample_recent_prob=0.8`，不是旧纯随机分支；选择/RNG 逐项一致。CPU 用例通过 |
| 实际 argv/文档 | `commands.json` 四臂 N=0/5、seed 0/1、`recv`、deadline 139.869257、`final_reeval=false`、`prequential_eval=false`、`test_iterations=[999999999]`；与报告/预注册一致。`dry-run` 在 `/tmp` 复跑 rc=0，`dry_run.json` 与包内一致 |
| 未起四跑 | `n5_prepare/runs/*` 只有 `r3_manifest.json`/`release_plan.json`/`slam_cfg.json`；无 `run_result.json`、`events.sqlite3`、`ready.json`；未调用 `run --execute` |

非阻断 P2（不作为本轮新前置，也不改变裁定）：`_terminal_status` 目前分别使用 manifest 的 `common_deadline_monotonic_ns` 和 R4 的 `deadline_bound.common_deadline_ns`，但未断言两者相等。当前生产两处同源且真实数据一致；若以后要更严格，可加一行 `checks['deadline_matches_r4']`。本轮不把它当作必须项。

---

## 7. patch、dirty 基线与产物一致性

独立在 `/tmp/opencode/` 复验，未写仓库：

- `revision_increment.patch` 对 `revision_before/` 的 dirty 基线 `patch -p1 --dry-run` 干净应用；应用后 `train_slam.py`、`tm_n5_runner.py`、两个 N5 测试、`test_tm_n5_run_control.py`、报告/预注册/revision 摘要的 SHA256 与当前工作树逐字节一致：
  - `train_slam.py` `343129d5…f8c0db`
  - `tm_n5_runner.py` `615b0358…1f63`
  - `test_tm_n5_provider_priority.py` `3e0d266f…5021`
  - `test_tm_n5_analysis.py` `a0e52dd1…3af5`
  - `test_tm_n5_run_control.py` `4840f20f…135b`
- `increment.patch` 对原 `before/scene__init__.py`、`before/train_slam.py` 干净应用；应用后 `scene/__init__.py` `58231f0f…24e9`、`train_slam.py` `343129d5…f8c0db`，与工作树一致；新增脚本/文档逐字节一致。
- `patch_check.json` / `revision_patch_check.json` 的哈希与上述独立结果一致；`delivery_manifest.json` 列出了 revision 证据。
- 未发现 revision patch 含 HEAD 整树历史改动，也未发现对旧 raw/旧 review 的改写。

---

## 8. 可以/不可以声明的结论

### 8.1 可以声明

- P1-A/P1-B/P1-C 的 revision 修复在代码、CPU 用例、真实生产字段合同和 patch 复现层面成立。
- terminal-only 是合法的新终点协议；旧 `D_terminal`/`strict_same_budget_quality_adopt` 不适用，且不会因其为 false 误拒正常新端点。
- 服务采纳由 `quality_pass AND protocol_pass AND service_pass` 组成，两项 95% 是门，首次更新/预览是带状态的报告项。
- publisher 尾部有 N5 专用 10 s 有界 grace，不延长优化窗；`--new-attempt`/缺 terminal 分析/`mask_id`/机制计数/credit/N=0 的接线已收口。
- 四跑未执行；所有证据均为 CPU/只读。

### 8.2 仍不能声明

- 不能声明 N5 质量有效、算法收益已通过或四跑可执行。
- 不能声明首臂失败合同完整：terminal 缺失/非法仍不会停止后续臂（残余 P1-C2）。
- 不能声明动态发布闭环、旧 M2V/SCALE-V/G/D 失败已回填、预览已固定 2 Hz、所有优化步 finite。
- 不能把 SCALE-V 的字段抽查写成对旧实验结论的重审或追认。

### 8.3 修复后的限定接受条件

完成 §5.3 的 terminal 门与 CPU 用例后，可给：

> **实现/CPU/预注册准备的限定接受**：三项主阻断关闭，terminal 与服务合同成立，patch/argv 可复现；仍不含质量结论，四跑需用户明确批准。

---

## 9. 本次独立复验命令与结果

| 检查 | 方式 | 结果 |
|---|---|---|
| N5 调度/credit | `CUDA_VISIBLE_DEVICES="" python scripts/test_tm_n5_provider_priority.py` | rc=0，7/7 |
| terminal 分析器 | `CUDA_VISIBLE_DEVICES="" python scripts/test_tm_n5_analysis.py` | rc=0，8/8 |
| 发布器 grace/首臂停止 | `CUDA_VISIBLE_DEVICES="" python scripts/test_tm_n5_run_control.py` | rc=0，5/5 |
| 真实 schema 正例 | 读取 SCALE-V `on_s0` 的 manifest/CSV/attempts/events/R4，调用 `_terminal_status`/`_service_side` | `terminal_ok=True`；18 项 checks 全 True；service 293/1107 |
| 旧 D/strict=false 正例 | 同上，manifest 置旧 D/strict=false、D/G null | `terminal_ok=True` |
| 真实 schema 污染负例 | overrun / missing receipt / bad digest / early capture | 均 `terminal_ok=False`，reason 正确 |
| receipt vs completion | 真实 `receipt_count=1163`、R4 全窗 completion=1157、W 内 1107 | 不要求相等；仍 terminal/service true |
| revision patch | `revision_before/` + `revision_increment.patch` | 干净应用，逐文件 SHA256 一致 |
| 总 patch | `before/` + `increment.patch` | 干净应用，逐文件 SHA256 一致 |
| dry-run | `/tmp` 包副本 | rc=0，`dry_run.json` 与包内一致 |
| 首臂 terminal 缺失反例 | fake rc=0 + handshake ok + 无 terminal | 四臂全 `ok`、8 个进程启动、`not_started=[]`（残余 P1 证据） |

以上均未使用 GPU/ROS/publisher/训练进程；未执行四跑。

---

## 10. 一句话复核意见

**N5 修订版的三项主阻断（in-stack 硬排除、PSNR-only 误采纳、train 退出即杀 publisher）已在真实字段合同和 CPU 反例层面关闭；但首臂失败合同漏了 terminal 缺失/非法分支，独立反例显示四臂会继续启动。补上 `_arm_side` terminal 门并加一条 CPU 用例后，可给“实现/CPU/预注册准备”的限定接受；当前仍不批准四跑，也不给任何质量结论。**
