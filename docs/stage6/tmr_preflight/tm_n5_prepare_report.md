# N5 Provider 优先级实现、terminal 终点与服务采纳接线修订报告（M3-P）

状态：**首版独立审查阻断的最小返工与最终 review 仅剩的 P1-C2 terminal 停止门均已收口，仅重跑无设备 CPU 检查；未启动 GPU、ROS、publisher 或训练，四跑仍未执行。** 本报告是 `tm_n5_prepare_report.md` 的修订版，不覆盖 `tm_n5_prepare_independent_review.md`，也不修改 `plan.md`、`review.md`、`research/archive/legacy/review_history.md` 或旧 raw 证据。首版报告、预注册、patch、命令与 CPU 日志保留在 `output/s6/tmr_preflight/n5_prepare/revision_before/`；本轮修改前的两份源码 dirty 基线也保存在同一目录。terminal 停止门修改前的基线另存于 `output/s6/tmr_preflight/n5_prepare/terminal_stop_before/`，收口见 §11。

## 1. 首版失败事实与本次结论

首版不是“只差措辞”，而是有三项真实阻断，本次不把它们追认成已知风险或设计取舍：

1. **候选定义偏差（P1-A）**：首版 `provider_priority_candidate` 对 `uid in stack_uids` 直接跳过。真实 Provider 窗口内有效完成数小于 N 的 in-stack 欠账帧因此完全失去 N5 资格；报告和预注册还把“in-stack 不参与”写成设计。这与 plan/task 的“当前 Provider 窗口所有有效完成 < N 的欠账帧都应具备优先资格”不一致。首版该行为是候选定义偏差，不是可接受的实现细节。
2. **分析器误采纳（P1-B）**：首版 `analyze` 只读 terminal CSV 的 PSNR 和 attempts，不读 terminal manifest、R3 事件或 R4 ledger。独立反例中两臂 terminal 均 `overrun_contaminated=true`、`receipt_status=missing`、`map_mutation_after_deadline=true`，首版仍返回 `quality_adopt=true`。这会把跨截止、缺 receipt 的终点当成可采纳。
3. **发布器尾部截断（P1-C）**：PF1 release plan 的最后一条 remaining 在 `ready+146.3853 s`，共同优化截止是 `ready+139.869257 s`，尾部约 **6.516043 s**。首版 `run()` 直接复用 `base.supervise`，train 退出即停 publisher；N5 又关闭了 `final_reeval`/prequential/全窗 eval，post-loop 很可能短于该尾部，四臂可能因缺 `handshake_report.json` 被判 `handshake_invalid`。这不是训练质量失败，但会让运行不可用。
4. 首版 `run()` 首臂失败后没有 `break`；`--new-attempt` 的运行目录与 `analyze` 固定读 `runs/` 不一致；缺 terminal 文件时分析器直接抛异常而不是给出不可采纳结论。

本轮只修上述真实机制/采纳/接线问题，范围限定 N5 候选定义、test-only terminal 合法性、服务采纳和必要 CPU 接线；不重做 R0-R4，不改 PF1 发布总量 11718，不改共同优化窗，不在运行中改 N。

## 2. 候选定义：严格接纳顺序的单遍欠账候选

`BudgetAllocator.provider_priority_candidate` 现在对真实 Provider 当前 train deque 做**严格接纳顺序的单遍扫描**：

- 当前窗口内所有有效完成数 `< N` 的 live train 帧都具备资格，**不再按是否在 `viewpoint_stack` 分层，也不做 in-stack 硬排除**。
- 新到帧立即具备资格，但在同一轮内不会越过更早接纳的欠账帧；本轮已尝试过的帧由 `_provider_attempted` 跳过。
- 每帧每轮最多尝试一次；本轮没有可尝试候选时清空轮转并回退 legacy 采样，不进入 `while` 强制补满 N。
- 选中的 occurrence 若已在 `viewpoint_stack`，`_take_stack_camera` 从缓存栈弹出同一 occurrence，priority 和 legacy 不会各训练一次；该去重现在在生产路径中真实可达。
- test 帧和已逐出帧仍由 Provider 的 train deque 与 test list 分离、`deque.maxlen` 淘汰保证不进入候选；`skip`/`no_parameter_change`/非有限输入不记有效完成，只有 R4 `optimizer_completed` 才 credit。

`N=0` 路径不变：不调用 Provider priority API，不分配 completion 字典，不消费额外 RNG。本轮 N=0 CPU 测试改用冻结配置的 `recent_sampling_window=12`、`sample_recent_prob=0.8` 分支，和 legacy recent-bias 采样逐选择、逐 RNG 状态比较；同时保留源码检查说明 N=0 不新增 RNG 调用。首版“64 selections byte-for-byte”只在旧纯随机分支成立，本轮已改为冻结 ctl 分支上的断言，不再把未覆盖分支写成已通过。

机制计数在训练循环退出时打一行 `[N5] provider_priority_stats {...}`（`n`、`attempted`、`quota`、`completed`）。这是精确的 quota 计数；rotation/fallback 频率仍只能由采样 `budget_tag` 估计，报告不会把它写成精确事件平台。

## 3. test-only terminal 终点：独立核验，不套旧 D/strict

terminal-only 是合法的新终点协议，但“合法”不等于“PSNR 达标即可采纳”。`analyze` 现在同时读取：

- `<run>/model/tmr_r3/terminal/measurements.csv` 与 `measurement_attempts.jsonl`；
- `<run>/model/tmr_r3/terminal/manifest.json`；
- `<run>/model/tmr_r3/events.jsonl`；
- `<run>/r4/events.sqlite3`（R4 ledger）。

`terminal_ok` 逐项要求：

1. terminal manifest 存在且可解析；`deadline_known=true`、`deadline_reached=true`；
2. `overrun_contaminated=false`、`out_of_bounds_completions=[]`、`map_mutation_after_deadline=false`；
3. `receipt_status=complete`、`receipt_count>0`、`receipt_invalid=[]`；
4. `terminal_measurements_nonempty=true`、`n_supported>0`；manifest 的 `target_progress_sec`、`admitted_progress_max`、`consumed_progress_max` 必须一致，且 `target_label` 表明这是实际 consumed watermark，不是目标 140；
5. R3 事件中存在 `phase=terminal` 的 `snapshot_completed`，且不存在 `phase=terminal` 的 `snapshot_missing`；
6. terminal CSV 中所有 `split=test` 行共享同一 `snapshot_digest`，等于 manifest 的 `snapshot_digest`；`map_epoch` 等于 manifest 的 `map_epoch`；每行 `capture_monotonic_ns >= manifest.common_deadline_monotonic_ns`；不静默取子集；
7. 每个被评分或 attempted 的 test `frame_uid` 在 R4 ledger 中都有 `accept_test` 且 `monotonic_ns < deadline`；找不到或晚于 deadline 即 false；
8. R4 ledger 中存在且可读，且没有任何 `optimizer_completed` 的 `monotonic_ns >= deadline`。

旧 `D_terminal`/`strict_same_budget_quality_adopt` 在 terminal-only 下结构上必然为 null/false（`frozen_train_md5s=[]`，`_train_records` 为空），所以**不把该字段当作 N5 终点，也不因 D 为 null 就跳过 receipt/跨截止/digest/接受时间检查**。finite 的证据边界限定为“被评分图像 PSNR finite”加“R4 有效完成计数满足”；R3 receipt 不带全步 finite 标志，报告不会声称所有优化步 finite。

## 4. 服务采纳：两项 95% 是门，首次更新/预览是报告项

服务窗统一冻结为每个 arm 的 `W=[ready+5s, deadline)`，两臂定义一致；deadline 取 R4 `deadline_bound.common_deadline_ns`，与共同优化截止一致。

- **采纳门 1**：`accept_train` 数，N5 ≥ 同 seed ctl 的 95%；
- **采纳门 2**：窗内 `optimizer_completed` 速率，N5 ≥ 同 seed ctl 的 95%；
- 两臂 ledger 缺失、不可读、缺 `ready`/`deadline_bound`/`run_end`、窗口提前结束、出现跨截止完成、或 accept/completion 为 0，均 `service_ok=false`；缺失/不可判不得最终 `adopt=true`。
- **报告项**：首次有效更新 95%/1s 给出 `measured` 的分子/分母或 `insufficient`；预览 2Hz 从 R4 close-time `integrity_service.json` 读取 `p10_hz`/`max_gap_sec`，给 `measured` 或 `unmeasured/insufficient`。生产预览仍是每 50 iteration 一次，报告不会写成已通过固定 2 Hz。这两项不新增为本轮采纳门。

`analyze` 输出拆成 `quality_pass`、`protocol_pass`、`service_pass`，最终 `quality_adopt = quality_pass AND protocol_pass AND service_pass`；任何一项 false 都给出原因。只报服务或只报质量次数都不构成采纳。`analysis.md/json` 同时列出两臂 terminal checks、accept_train/completion rate、窗口是否完整、首次更新/预览状态和缺失清单。

## 5. 运行控制与 attempt 目录

- N5 runner 使用本任务专用的 `_supervise_with_grace`，`publisher_grace_sec=10` 只在本 runner 生效：train rc==0 时先给 publisher 最多 10 s 完成收尾；publisher 在 grace 内 rc==0 为 ok；仍存活则停止并记 `publisher_incomplete`；train rc!=0 立即停 publisher，不给 grace；publisher rc!=0 记 `publisher_failed`。这不延长 139.869257 s 优化窗，也不改 PF1 的 11718 发布总量语义。
- 首臂失败立即 `break`，`run_result.json` 记 `not_started` 为后续臂；不会静默启动下一臂，也不会自动换 `--new-attempt`。train/publisher 非零、`handshake_invalid`、`publisher_incomplete` 之外，train rc=0 且 handshake ok 但 terminal 缺失/非法时也复用 `_arm_side` 判为 `terminal_invalid` 并停止，见 §11。
- `--new-attempt` 的结果写入 `attempts/attempt_<nonce>/`，`run_result.json` 记录 `attempt_root`；`analyze` 接受 `--runs-root`，否则从 `run_result.json` 的 `latest_attempt_root`/`attempt_root` 解析。若同时存在 `runs/` 与 `attempts/attempt_*` 且没有显式记录/参数，分析器拒绝而不是静默选一个；不会回读旧 attempt。
- 缺 terminal measurements/attempts/manifest/events/ledger 时，`_arm_side` 返回错误和空结果，`analyze` 仍写出 `analysis.json/md` 并给 `terminal_ok=false` / `service_ok=false` / 原因，不再崩溃。
- `mask_id` 收紧为 `full`；新增 `frame_uid` 与 `image_md5` 的一对多/多对一歧义检查；重复 MD5 不静默取子集。

## 6. 本轮 CPU 复验（无设备）

所有命令均 `CUDA_VISIBLE_DEVICES=""`，使用 `gs_env` 解释器；N5 测试开头断言 `torch.cuda.is_available() is False`。Camera 构造仍调用 `Tensor.cuda()`，测试沿用 test-local identity shim，不初始化 CUDA。下表是 revision 轮的已通过项；本次 P1-C2 只重跑 `test_tm_n5_run_control.py` 与必要的 `test_tm_n5_analysis.py`，未重做 N0/R4/R1，见 §11。

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 编译 | `python -m py_compile train_slam.py scene/__init__.py scripts/tm_n5_runner.py scripts/test_tm_n5_*` | rc=0 |
| N5 调度/credit | `python scripts/test_tm_n5_provider_priority.py` | rc=0，**7/7** |
| terminal 分析器 | `python scripts/test_tm_n5_analysis.py` | rc=0，**8/8** |
| 发布器 grace/首臂停止/terminal 停止门 | `python scripts/test_tm_n5_run_control.py` | rc=0，**7/7** |
| budget-runner 复用 | `python scripts/test_tm_budget_runner.py` | 28 tests OK |
| R4 ledger 复用 | `python scripts/test_tmr_r4.py --out .../r4_reuse` | 19 tests OK |
| R1 focused 复用 | `python scripts/test_tmr_r1.py --focused-only` | 通过 |
| prepare | `python scripts/tm_n5_runner.py prepare ...` | rc=0 |
| dry-run | `python scripts/tm_n5_runner.py dry-run ...` | rc=0，`ok=true` |

新增失效反例覆盖：

- **in-stack 欠账帧**：12 帧全在 `viewpoint_stack`、0 完成时，按 uid 0..11 顺序被选中并各从栈中移除一次；新到 uid 12 只在本轮更早欠账 11 之后才被选中；全部 attempted 后回退并清轮转，下一轮重新从 uid 0 开始。
- **污染/无 receipt**：两臂 terminal manifest 写入 `overrun_contaminated=true`、`receipt_status=missing`、`map_mutation_after_deadline=true`、旧 `strict_same_budget_quality_adopt=false`，分析器返回 `terminal_ok=false`、`quality_adopt=false`；另分别验证错误 digest、早于 deadline 的 capture、deadline 后才 `accept_test` 均 false。
- **服务缺测/不达标**：N5 `accept_train=90` 对 ctl 100、completion=90 对 100、ledger 缺失三种情况均 `service_ok=false` 且最终 false；缺失 terminal 文件只给 false+reason，不崩溃。
- **合法正例**：两臂合法 terminal manifest/events/R4 ledger、相同 digest/epoch、deadline 前 `accept_test`、10 张共同 test、N5 每图 +0.3 dB、服务计数相同 → `quality_adopt=true`。
- **attempt 根目录**：`run_result.json` 指向新 attempt 时，即使旧 `runs/` 是合法正例，分析仍读新 attempt 的缺失 terminal 并返回 false；无 run_result 且 `runs/` 与 `attempts/` 并存时拒绝。
- **发布器/首臂**：train 成功、publisher 在 2 s 内 rc=0 → ok；publisher 超过 10 s → `publisher_incomplete` 且被停止；train 失败 → 立即停 publisher、无 grace；publisher rc!=0 → train 停止；首臂 `train_failed` 后只启动 2 个进程，后续三臂记入 `not_started`。
- **terminal 停止门**：fake publisher/train 均 rc=0、handshake ok、run 目录完全没有 terminal 文件 → 只启动 2 个进程，`ctl_s0.status=terminal_invalid`、`terminal_reasons` 含 `missing_terminal_manifest`，后续三臂记入 `not_started`；用 analyzer 同 schema 的合法 terminal/R4 fixture 构造四臂 → 8 个 fake 进程全部继续且各臂 `ok`，合法终点没有被误判为 `terminal_invalid`。
- **credit 合同**：测试提取区域现在包含生产 `_r4_completion_event = r4_flow.gpu_completed(...)` 赋值行；fake 返回事件驱动真实 credit 块；另断言 `utils.tmr_flow.emit` 返回含 `stage`，且 `gpu_completed` 只在 `changed` 后、`finite_loss and effective_gradient` 时发出唯一的 `optimizer_completed`。

日志/rc 在 `output/s6/tmr_preflight/n5_prepare/evidence/revision/`；本次 terminal 停止门在 `output/s6/tmr_preflight/n5_prepare/evidence/terminal_stop/`。

## 7. 重新生成的准备包与四跑命令

`prepare` 和 `dry-run` 已重新生成，实际命令、预注册和本报告一致：

- 四个 arm 顺序仍为 `ctl_s0`、`n5_s0`、`ctl_s1`、`n5_s1`；每 seed 只差 `--provider_new_frame_priority_n`（0/5）及声明的路径/运行标签。
- 共同 deadline 仍为 `ready+139.869257 s`，hard limit 150 s，rate 1.0；`recv`、identity split、窗口 32、reset 0.1、depth/dynamic/loss 开关不变。
- terminal R3 manifest 仍为 `terminal_snapshot=true`、`targets_sec=[140.0]`、空 frozen/cal21/hist60/holdout 列表；140 只是调度标签，不用于质量分母。
- publisher 命令和 `published_total=11718` 未改；新 grace 只在 N5 runner 的进程监督层，不改发布内容或优化窗。
- `dry_run.json` 记录 `publisher_grace_sec=10`、首臂失败停止、服务窗 `[ready+5s, deadline)`、95% 门槛和 `quality_pass AND protocol_pass AND service_pass` 的采纳组成。

四跑入口仍是：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  run --package output/s6/tmr_preflight/n5_prepare --execute
```

本轮不调用它。分析入口新增可选 `--runs-root`：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  analyze --package output/s6/tmr_preflight/n5_prepare
```

## 8. 产物、patch 与基线

- 首版保留：`output/s6/tmr_preflight/n5_prepare/revision_before/`（首版报告、预注册、`increment.patch`、`patch_check.json`、`delivery_manifest.json`、`commands.json`、`dry_run.json`、`prepare.json`、首版 N5/分析 CPU 日志，以及本轮修改前的 `scene__init__.py`/`train_slam.py`/runner/tests dirty 基线 + `SHA256SUMS.txt`）。
- terminal 停止门修改前保留：`output/s6/tmr_preflight/n5_prepare/terminal_stop_before/`（当时的源码/测试/报告/预注册/revision 摘要、package 元数据与两个旧 patch 的快照 + `SHA256SUMS.txt`）。
- 简短修订摘要：`docs/stage6/tmr_preflight/revision_fix_report.md`；本次 terminal 停止门单独报告：`docs/stage6/tmr_preflight/terminal_stop_fix_report.md`。
- 本次增量 patch：`terminal_stop_increment.patch`（相对 `terminal_stop_before/`，只含 terminal 停止门及对应文档）。
- 上一 revision 基线到最终当前文件：`revision_increment.patch`（相对 `revision_before/`，已重生成并包含本次 terminal 门；本轮前的 revision1 patch 快照保留在 `terminal_stop_before/`）。
- 最终相对原 dirty 基线的总 patch：`increment.patch`（相对 `before/`；新文件从 `/dev/null` 创建）。
- `patch_check.json`：总 patch 对 `before/` 干净应用并逐文件字节一致；`revision_patch_check.json`：`revision_before/` 到最终当前文件的 patch 干净应用并逐文件字节一致；`terminal_stop_patch_check.json`：本次增量 patch 对 `terminal_stop_before/` 干净应用并逐文件字节一致。
- `delivery_manifest.json`：最终源码/脚本/文档/证据/patch 的 SHA256 和基线说明。
- 独立 review 文件 `tm_n5_prepare_independent_review.md` 与 `tm_n5_prepare_final_review.md` 保持原样，不覆盖、不改写。

## 9. 限定结论与仍未证明的事项

- 可以声明：**N5 的候选定义已按 plan/task 修正，terminal-only 分析已 fail-closed 接入 receipt/跨截止/digest/epoch/实际 test 接受时间与 R4 服务门；发布器尾部有 N5 专用有界 grace；首臂失败停止（含 terminal 缺失/非法）；attempt 根目录与缺 terminal 已收口；相关 CPU 反例通过。**
- 不能声明：N5 质量有效、四跑可执行、动态发布闭环、旧 M2V/SCALE-V/G/D 失败已回填、预览已固定 2 Hz、所有优化步 finite。
- 容量风险仍在：若接受持续快于优化，窗口内欠账集合会增长，单遍轮转每轮只给每帧一次机会，in-stack 欠账帧也不保证补到 5；实际逐帧完成分布要在四跑后用 R4 `accept_train`/`optimizer_completed` join 报告，不能因“都具备资格”就宣称每帧都补到 5。若持续挤占旧帧，按 plan 下一版 N=3，不在运行中改 N。
- terminal 分母仍是运行期实际接受的固定 split test 身份；不同臂 test 集合可能不同，只配对共同集合，one-arm-only/missing 必须报告。publisher 若早于 deadline 触发空 140 checkpoint，terminal 缺失按不可采纳处理，不回填。
- 发布器尾部 6.516043 s 是 post-window 收尾成本，不计入优化窗，也不声称不影响质量；DYN-P 第二时钟门仍未修。
- DEPTH-D 只做既有修复的共用基线，不重审整套；本轮无 GPU/ROS，CPU 证据只证明接线/失败关闭，不证明地图质量、吞吐、标定或几何正确性。

## 10. 审核入口

请 Planner 与用户重点复核：单遍接纳顺序与 in-stack 资格；N=0 冻结 recent-bias 的 parity 范围；credit 赋值行/返回合同；terminal manifest/events/R4 的 fail-closed 组合；服务窗和两项 95% 门；发布器 grace 与首臂 `not_started`（含 terminal 停止门）；attempt 根目录解析。四跑仍需用户明确批准，本轮不启动四跑，等待审核。

## 11. 追加收口：terminal 缺失/非法也停止首臂（P1-C2）

最终 review 的唯一残余 P1-C2 已按 §5.3 最小修复：`run()` 在 supervisor 与 handshake 之后、写 `results[run_id]` 之前，复用 `_arm_side` 读取该臂真实 terminal manifest/events/CSV/attempts/R4；仅当 `arm['terminal']['ok']` 为真才继续。否则 `outcome['status']='terminal_invalid'`、记录 `terminal_reasons` 并走既有首臂 `break`，后续臂写入 `not_started`。`--new-attempt` 时使用该次 `attempt_root`，否则从实际启动的 arm 路径解析 runs 根目录；没有静默重试或等待。

CPU 负例：fake publisher/train 均 rc=0、handshake ok、run 目录无 terminal 文件 → 只启动 2 个进程，`ctl_s0.status=terminal_invalid`，`not_started=['n5_s0','ctl_s1','n5_s1']`。同 schema 正例：用 `test_tm_n5_analysis` 的合法 terminal/R4 fixture 构造四臂 → 8 个 fake 进程全部继续且各臂 `ok`。`test_tm_n5_run_control.py` 7/7、`test_tm_n5_analysis.py` 8/8 通过；未重跑 N0/R4/R1，未启动 GPU/ROS/publisher/训练，四跑未执行。详见 `terminal_stop_fix_report.md`。
