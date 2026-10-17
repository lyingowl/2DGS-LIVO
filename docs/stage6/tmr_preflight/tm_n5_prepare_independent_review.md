# N5 准备、候选定义与 terminal/采纳接线独立复核（M3-P）

复核日期：2026-10-21  
复核对象：`scene/__init__.py`、`train_slam.py` 的 N5 增量，`scripts/tm_n5_runner.py`、`scripts/test_tm_n5_*`，`tm_n5_prepare_report.md`、`tm_n5_prereg.md` 及 `output/s6/tmr_preflight/n5_prepare/`。  
复核方式：只读代码/产物 + 必要的无设备 CPU 复验；**未启动 GPU、ROS、publisher 或训练**；未修改实现、`plan.md`、`review.md`、旧产物。本文件是本次唯一新增的仓库文件。

## 0. 结论

**不通过（需最小返工后再审）。当前不得启动四跑，也不得把本包称为“N5 质量准备完成”。**

CPU/接线层面有不少可接受的部分：patch 对 dirty 基线可应用且字节一致；四条命令、共同 deadline、identity/bag、空 first/exit 清单、N=0 分支、completion-only 计数、test/evicted 隔离、启动失败关闭等均有真实接线或可复核证据。但有三项必须先修：

| 级别 | 问题 | 影响 |
|---|---|---|
| **P1-A** | N5 候选**硬排除**已在 `viewpoint_stack` 中的欠完成帧（`train_slam.py:244-248`）；报告 §5 与预注册 §7 还把它写成设计 | 与 plan/task 的“当前 Provider 窗口所有有效完成 < N 的欠账帧都应具备优先资格”不一致；每次 stack refill 后整窗帧立即失去 N5 资格。这是候选定义偏差，不是可追认的实现细节 |
| **P1-B** | `analyze` 的 `quality_adopt` 只看 terminal CSV 的 PSNR/共同样本，**完全不读** terminal receipt、跨截止、快照 digest/map_epoch、实际接受 test 身份和两项服务门槛 | 独立构造的 CPU 反例中，两臂 terminal manifest 均为 `overrun_contaminated=true`、`receipt_status=missing`、`map_mutation_after_deadline=true`、`strict_same_budget_quality_adopt=false`，`quality_adopt` 仍返回 `True`。按当前实现，跨截止/缺 receipt 的终点也可能被采纳 |
| **P1-C** | 发布器在 train 退出时被 `supervise` 立即停止；N5 配置又关闭了 `final_reeval`/prequential/全窗 eval | 发布器要从 ready 起发布到 `last_remaining_progress_sec=146.516043`，而共同优化截止是 `ready+139.869257`，尾部 **6.516043 s** 没有东西保证发布器能写完 `handshake_report.json`。N5 的 post-loop 很可能短于该尾部 → 四臂都可能被判 `handshake_invalid`，与训练质量无关 |

另有两项“必须一起改”的协议接线：`run()` 未执行预注册的“首臂失败即停止”（`tm_n5_runner.py:410-424`），以及 `analyze` 不认 `--new-attempt` 的 attempts 根目录、缺 terminal 文件会直接抛异常而不是给出不可采纳结论。

限定可接受的范围：**在完成 P1-A/B/C 与下列最小修法、重跑本文列出的 CPU 检查后**，可接受“CPU 接线与方案准备”的限定结论；仍不能声称 N5 质量效果、动态发布闭环或旧失败被回填。

---

## 1. Planner 两问的明确裁定

### 1.1 报告“只优先不在 `viewpoint_stack` 中的实时帧”是不是候选定义偏差？

**是，且不能按报告/预注册追认。**

证据：

- 实现：`BudgetAllocator.provider_priority_candidate` 先构造 `stack_uids`，然后对 `uid in stack_uids` 直接 `continue`（`train_slam.py:244-248`）。
- 报告 §5 明说 “In-stack frames keep the old path. N5 only prioritizes live frames outside the cached stack.”；预注册 §7 也写 “N5 only sees frames outside the cached stack.”
- 独立 CPU 探针（真实 `CameraProvider` + 真实 `BudgetAllocator`）：32 帧全部在 stack、每帧有效完成数均为 0 时，`provider_priority_candidate` 返回 `None`；只有新接受的 out-of-stack 帧（探针中的 uid 32/40）才被选中。也就是说，stack 里有 0 完成的欠账帧时，N5 完全不补。
- `_take_stack_camera`（`train_slam.py:296-308`）专门处理“provider 选中的帧已在 stack”的去重；但在当前硬排除下，生产路径中不存在“候选在 stack”的情况（单训练线程、refill 在 selection 之前），该去重实际不可达。这反证了当前排除不是去重所需，而是把一条已设计好的路径关掉了。
- 测试 `test_in_stack_only_falls_back` 还把“全在 stack 就回退”固化为期望，等于把偏差写进了回归测试。

plan §12.8.24.25 的原文是“只在真实 Provider 选帧路径增加欠预算新帧优先，按实际有效完成计数补足”，task 进一步明确“当前 Provider 窗口所有有效完成 < 5 的欠账帧都应具备优先资格，不能因为恰好进了 stack 就不补配额”。硬排除既不是 plan 的文字，也不是 task 的定义。报告把它写成“deliberate”只能说明实现者知情，不能使定义合法。

**最小修法（推荐：两遍候选，保留“新帧先”且让 in-stack 欠账帧可被服务）**

```python
# train_slam.py, provider_priority_candidate
stack_uids = {self._uid(cam) for cam in stack}
# 第一遍：不在 stack 的欠账帧（保持现有新帧优先语义）
# 第二遍：在 stack 的欠账帧（同一 acceptance order、同一 _provider_attempted 轮转）
for in_stack in (False, True):
    for cam in snapshot:
        uid = self._uid(cam)
        if (uid in stack_uids) != in_stack:
            continue
        if self._provider_count(cam)[0] >= self.provider_priority_n:
            continue
        if uid in self._provider_attempted:
            continue
        self._provider_attempted.add(uid)
        return cam
# 两遍都无候选才清轮转并回退
self._provider_attempted.clear()
return None
```

要点：

1. 不在两遍之间清 `_provider_attempted`；只有两遍都无候选时才清空并回退。
2. 第二遍选中 in-stack 帧时，现有 `_take_stack_camera` 会从 stack 弹出同一 occurrence，避免同一 occurrence 被 priority 和 legacy 各训练一次；该函数从“不可达”变为真正生效。
3. 同步改 docstring、报告 §5、预注册 §7：不得再写“in-stack 不参与”；应写清“新到帧先，随后补 in-stack 欠账；两者都受一次/轮转约束”。
4. 改测试：`test_in_stack_only_falls_back` 改为“in-stack 欠账帧被选中并从 stack 移除一次；五完成后转到下一个；全部 attempted 后回退”，并新增“新到帧与 in-stack 欠账帧同时存在时新到帧先、随后 in-stack 被服务”的用例。保留原有的 blocked-frame 轮转/回退用例。
5. 机制报告必须给出逐帧有效完成分布，并如实登记容量风险：M2V 同 seed 的 accept_train 约 304，有效完成约 1300（不同臂/窗略有差异），5×接受数可能大于完成容量；不能因为“都具备资格”就宣称每帧都补到 5。若实际显示 in-stack 长期补不到，按 plan 的“下一版 N=3”另注册，不在运行中改 N。

如果 Planner 想要“所有欠账帧严格按 acceptance order，不区分 stack”，那是最小的一行删除（去掉 `if uid in stack_uids: continue`）；但它会改变“新帧先”的语义，属于策略选择，必须由 plan 明确，不能由 Coder 在报告里默认。**本次裁定：先按两遍修法补齐 in-stack 资格，不能照抄报告把排除追认成方案。**

### 1.2 分析器只读 measurements/attempts、PSNR 达标就 adopt，是否足够？

**不足够，且当前实现会产生错误的 `quality_adopt=true`。**

证据（代码）：

- `_arm_side` 只读 `tmr_r3/terminal/measurements.csv` 与 `tmr_r3/measurement_attempts.jsonl`（`tm_n5_runner.py:441-481, 550-555`）。
- `analyze` 的 `protocol_ok` 只要求两臂 attempts 非空、无 non-test 行（`:568-570`）；`quality_adopt=(both and direction_consistent)`（`:600-618`），没有任何 terminal manifest、R4 ledger、服务门槛或快照一致性检查。
- `analysis.json` 的 `note` 写“service guards are reported separately from the R4 ledger”（`:619-620`），但代码并没有读 R4 ledger，也没有输出服务门槛；这是产物里的不实陈述。
- 分析测试的 `case_adopt` 不写 terminal manifest、不写 R4 ledger，却断言 `quality_adopt is True`（`test_tm_n5_analysis.py:54-85`），等于把缺口固化。

证据（独立 CPU 反例，本次在 `/tmp` 构造，未写仓库）：两臂各 10 个共同 test 身份、N5 每图 +0.5 dB；两臂 `tmr_r3/terminal/manifest.json` 写入 `deadline_reached=true`、`overrun_contaminated=true`、`receipt_status='missing'`、`map_mutation_after_deadline=true`、`strict_same_budget_quality_adopt=false`；`analyze` 仍返回 `quality_adopt = True`、`seed0 protocol_ok = True`。这直接违反“跨截止/缺 receipt 不可采纳”和“缺服务项按不可采纳”。

**terminal-only 终点本身的裁定（重要）**

- terminal-only 是**合法的新终点协议**。旧 R3 的 `strict_same_budget_quality_adopt` 绑定 `D_terminal`（train exit→terminal），而本协议 `frozen_train_md5s=[]`，`_train_records` 为空，`D_terminal` 必然为 null，所以 `strict_same_budget_quality_adopt=false` 是**构造使然**，不能据此判新 test 终点非法。报告 §4 对 140 label/缺测的解释成立；但报告没有说明旧 D/strict 口径在 terminal-only 下必然 false，这一点必须写进预注册，避免后评测把 `terminal_quality_status` 误读成失败或误读成通过。
- 但这不等于可以绕过 R3 已有的 receipt/跨截止/快照/有限性证据。必须在 N5 分析器里定义**新的 terminal test endpoint 可用性判据**，并真实读 terminal manifest 与 R4 ledger；不能因为 D 为 null 就把整个 terminal 校验跳过。
- 旧 `terminal_quality_status='no adopted terminal measurement; strict adoption false'` 只能登记为“旧 D 口径不适用”，不能作为 N5 的采纳结论，也不能被 N5 分析器当作“已通过”。

**最小修法（分析器）**

1. `_arm_side` 增加读取 `<run>/model/tmr_r3/terminal/manifest.json` 和 `<run>/model/tmr_r3/events.jsonl`；`terminal_ok` 至少要求：
   - manifest 存在且可解析；
   - `deadline_known is True`、`deadline_reached is True`；
   - `overrun_contaminated is False`；
   - `receipt_status == 'complete'` 且 `receipt_count > 0`；
   - `map_mutation_after_deadline is False`；
   - `terminal_measurements_nonempty is True`；
   - `n_supported > 0`；
   - 存在 phase=terminal 的 `snapshot_completed`，且不存在 phase=terminal 的 `snapshot_missing`。
2. **同一冻结地图**：terminal CSV 中所有 `split=test` 行必须共享 `snapshot_digest`，且等于 manifest 的 `snapshot_digest`；`map_epoch` 必须等于 manifest 的 `map_epoch`；`capture_monotonic_ns >= manifest.common_deadline_monotonic_ns`。任何一行来自另一批/另一 map epoch → `terminal_ok=false`，不得静默取子集。
3. **跨截止**：manifest 的 `out_of_bounds_completions` 必须为空；R4 ledger 中不得有 `optimizer_completed` 的 `monotonic_ns >= common_deadline_ns`；有则 `terminal_ok=false`（不能只依赖 PSNR）。
4. **实际接受且 deadline 前进入分母**：对每个被评分/attempted 的 test `frame_uid`，在 R4 ledger 中找到 `accept_test` 且其 `monotonic_ns < deadline`；找不到或晚于 deadline → `terminal_ok=false`（无法证明是实际接受的 pre-deadline test）。这一步同时防止“deadline 后新相机进分母”。
5. **finite**：所有被评分行的 PSNR 必须 finite（现有 `_psnr` 已做）；同时报告 R4 `optimizer_completed`/`skip` 计数。注意 R3 receipt 本身不带 finite 标志，不能声称“所有优化步 finite”；只能声称“被评分图像 PSNR finite + R4 有效完成计数满足”。
6. **服务门槛**（R4 ledger，`<run>/r4/events.sqlite3`）：
   - `accept_train` 数：N5 ≥ ctl 的 95%；
   - 窗内 `optimizer_completed` 速率：N5 ≥ ctl 的 95%；
   - 两臂必须用同一 W，并在 prereg 里冻结定义。建议沿用 §12.8.24.24 的 `[ready+5s, ready+139.869257s)`；若改用 `ready→deadline`，必须写明并两臂一致。W 与计数都要输出；
   - ledger/事件缺失、无法计算、或出现跨截止完成 → `service_ok=false`，不得按“缺项通过”。
   - 旧建议线“首次有效更新 95%/1s”和“预览 p10≥2Hz/最大间隔≤2s”按 prereg 是**报告项**，不是质量采纳项；但必须在 `analysis.json` 给出 measured/unmeasured/insufficient 及数值，不能既不测也不标注。预览当前是每 50 iteration 一次（`train_slam.py:4593`），不是固定 2 Hz，报告不得写成已通过 2 Hz。
7. `quality_adopt` 改为：
   ```text
   quality_adopt = (两 seed 的 protocol_ok
                    and has_min_common
                    and median_gain >= 0.2
                    and direction_consistent
                    and ctl.terminal_ok and n5.terminal_ok
                    and ctl.service_ok and n5.service_ok)
   ```
   并在 `quality_adopt_reasons` 里逐项列出 false 的原因。任何 terminal/service 缺失都必须是 false，而不是被 PSNR 覆盖。
8. **不要**使用 `terminal.manifest.strict_same_budget_quality_adopt` 或 `D_terminal` 作为 N5 终点；在报告里明确写“D/train 三元不适用于 terminal-only”。但也不要因为 D 为 null 就跳过第 1-4 项。
9. 分析测试更新：
   - 正向用例：两臂都写合法 terminal manifest（同一 digest、map_epoch、deadline、receipt complete、无 overrun）+ R4 sqlite（足够 accept_train/completed）+ 10 个共同 test → `quality_adopt=true`；
   - 负向用例：overrun_contaminated、receipt_status 非 complete、digest/map_epoch 不一致、capture 早于 deadline、R4 accept_test 晚于 deadline、non-test terminal 行、attempts 缺失、accept_train <95%、completion rate <95%、n_common<8、median<0.2、direction 不一致 → 分别断言 false 且 reason 存在；
   - 保留 synthetic 标识，不能把测试数据写成实测。
10. `_psnr` 的 `mask_id` 允许 `None/''` 与报告宣称的“整图 mask_id=full”不一致；R3 实际总写 `full`，应收紧为 `full`（或显式写明为何允许缺失）。这是小的合同收紧。

### 1.3 终点评测是否用了“捕获的同一冻结地图”，是否保存了实际 test 相机/身份？

生产侧基本具备，分析侧未验证：

- `R3Probe.accept_camera` 在空 frozen 列表下只为 `split=test` 的帧保存 `_seen`（`utils/tmr_boundary.py:1069-1088`），并 `history.add` 实际相机；`archived_cameras` 从 R3 自己的 history 取回实际图像。
- `_terminal_supported` 只用 `_seen` 中 `status=admitted` 且 `progress <= watermark` 的身份（`:685-702`）；`capture_terminal` 在 `map_lock` 内、deadline 后、训练停止后执行一次（`:704-866`），`batch` 在同一个 snapshot slot 下渲染并写 `snapshot_digest`/`map_epoch`/`capture_monotonic_ns`/`frame_uid`/`image_md5`。
- `CameraProvider._measurement_closed` 在 deadline 后拒绝新相机（`scene/__init__.py:469-477, 551-557, 646-652`），因此“deadline 后新相机进分母”在生产侧有门。
- `note_lifecycle` 在 `train_md5s=[]` 时立即返回（`utils/tmr_boundary.py:1041-1045`），所以窗内 first/exit 探针确实不会触发。
- `HIST60` 的 train 行不会冒作 test：空 `hist60_md5s` + `accept_camera` 只存 test；即使出现 train 行，CSV 的 `split` 来自冻结身份/`_seen`，N5 分析器的 non-test 门会拒绝。

但这些都还停留在生产侧；**当前 `analyze` 没有验证 digest/map_epoch/接受时间**，所以“没有偷偷用继续训练后的 map”目前只是生产代码的性质，不是后评测产物的可核查结论。修法见 1.2 第 2-4 项。

---

## 2. 其余必须修/应修的接线问题

### P1-C：发布器尾部与 `supervise`

`base.supervise` 在 train 退出时立即 `_stop(publisher)`（`scripts/tm_budget_runner.py:506-530`）。N5 `run()` 直接复用它（`tm_n5_runner.py:413-414`）。

数值：

- release plan：`first_remaining_progress_sec=0.130743`，`last_remaining_progress_sec=146.516043`；rate 1.0 → 最后一条 remaining 的应发布时刻是 `ready + 146.3853 s`。
- 共同优化截止：`ready + 139.869257 s`。
- 差：`146.3853 - 139.869257 = 6.516043 s`。

SCALE-V 之所以 `publisher_rc=0`，是因为它的 post-loop 有 `final_reeval`/全窗 eval：R4 `run_end` 在 `ready+147.18 s`，晚于发布器最后一条 146.385 s。N5 配置显式关闭 `final_reeval`、`prequential_eval`、`eval_frames_csv`、`eval_full_window`（`tm_n5_runner.py` 的 `arm_configs`），post-loop 只剩 terminal（SCALE-V 13 张约 1.396 s；N5 约 40-55 张 test 帧，按 0.1 s/张估计约 4-6 s）+ close。**包内没有证据表明 N5 的 post-loop 能稳定晚于 146.385 s**；若短于该尾部，发布器被 SIGTERM 后不会写 report（`pf1_handshake.py:139-146` 在 `run_until_complete` 之后才写；`finally` 只关 stream/provenance，不写 report），`handshake_report_status` 会判 `handshake_invalid`。这不是训练质量失败，但会让四臂全部不可用。

**最小修法**（不改 PF1 冻结协议）：

1. 在 N5 `run()` 或 `supervise` 增加 `publisher_grace_sec`（建议 10 s）：train rc==0 时，先等 publisher 自己退出到 grace 上限；publisher 在 grace 内 rc==0 → ok；仍存活 → 停止并记 `publisher_incomplete`（失败）；train rc!=0 → 立即停止 publisher，不给 grace。
2. CPU 测试（fake `Popen`/`poll`）：train 先退、publisher 在 grace 内退 → ok；publisher 超 grace → 非 ok；train 失败 → 立即停止且非 ok；publisher rc!=0 → 非 ok。
3. 报告把“发布器尾部/收尾时间”单列为 post-window 成本，不并入优化窗，也不声称它不影响质量。
4. 或者让发布器在共同 target 停止并调整 release 校验；但这会改共享 PF1 的 `published_total=11718` 语义，不建议作为本次最小修法。

### P1-C2：首臂失败必须停止

预注册 §6 写“The first arm failure ... stops the sequence; later arms are not started silently”。`run()` 的 `for run_id in run_ids` 没有 `break`；`handshake_invalid`/`train_failed` 后仍会启动下一臂（`tm_n5_runner.py:410-424`）。

最小修法：`outcome['status'] != 'ok'` 时 `break`，在 `run_result.json` 记 `not_started=remaining`；不要静默补跑，不要自动换 `--new-attempt`。

### P2：`--new-attempt` 与 `analyze` 的根目录

`run --new-attempt` 把新配置/运行写到 `package/attempts/attempt_<nonce>/runs/<arm>`（`tm_n5_runner.py:391-400`），但 `analyze` 固定读 `package/runs/<arm>`（`:558-563`）。一旦首轮失败后用 `--new-attempt` 重跑，`analyze` 要么读旧目录（如果存在），要么直接失败。

最小修法：`run_result.json` 记 `attempt_root`；`analyze` 接受 `--runs-root`（或从 `attempt_root` 读），若同时存在 `runs/` 与 attempt 且未显式指定，必须拒绝而不是静默选一个。

### P2：缺 terminal 文件时 `analyze` 崩溃

`_terminal_rows` 在 `measurements.csv` 缺失时 `raise ValueError`（`:446-447`），`analyze` 不捕获。预注册要求“不可采纳/不可判”，不是“分析器崩溃”。最小修法：`_arm_side` 返回 `{measured:{}, rejected:{}, errors:[...]}`，`analyze` 写 `quality_adopt=false` + `terminal_ok=false` + reason，仍生成 `analysis.json/md`；只有程序性错误（无法写文件）才非零退出。

### P2：N=0 的“byte-for-byte”声明范围过宽

测试 `test_n0_preserves_legacy`（`test_tm_n5_provider_priority.py:136-170`）只覆盖 `recent_sampling_window=0`、`sample_recent_prob=0`、`mixed_batch=False` 的纯随机 pop。实际 N5 配置是 `mixed_batch=False`，但 `recent_sampling_window=12`、`sample_recent_prob=0.8`（见 `runs/ctl_s0/slam_cfg.json`）。代码检查显示 N=0 时没有新增 RNG 调用，结论仍成立；但报告“64 selections identical ... byte-for-byte”应改为“在被测分支上一致，且源码检查表明 N=0 不消费额外 RNG”，或把测试参数改成冻结配置的 recent-bias 分支。不要把未覆盖的分支写成已断言。

### P2：credit guard 测试未包含生产赋值行/真实返回合同

测试用 `credit(ns, allocator, cam, {'stage': ...})` 直接喂合成 dict（同文件 `:120-126`），并只抽取注释后的三行 `if` 块；生产里真正把 `r4_flow.gpu_completed(...)` 的返回值赋给 `_r4_completion_event` 的那一行不在抽取区域（`train_slam.py:4254-4264`）。如果未来有人删掉赋值，测试不会失败。最小修法：把赋值行一起纳入提取区域，或加一条对 `utils.tmr_flow.emit`/`gpu_completed` 返回合同（返回行含 `stage`，`optimizer_completed` 只在 finite+effective+changed 时出现）的 CPU 断言；`skip`/`no_parameter_change` 仍用合成事件覆盖。

### P2：机制计数与实际“逐帧完成分布”

`provider_priority_stats()` 在 `train_slam.py` 中没有任何调用点；`_budget_tag` 只在 `iteration % loss_log_interval == 0` 的 loss 行里出现（`:4462`），是采样值。预注册 §4 要求报告“N5 frames reaching 5 completions, rotation/fallback counts, deficit distribution”。逐帧完成分布可以从 R4 `accept_train`（occurrence）与 `optimizer_completed`（participant occurrence）join 得到；rotation/fallback 没有精确计数器，只能从采样的 `budget_tag` 估计。最小修法：在 run 结束前打一行 `provider_priority_stats()`（并加 fallback/attempts 计数），或在报告里明确“rotation/fallback 只能由采样 CSV 估计，不是精确计数”。不要把“报告”写成已精确实现。

### P3：`note_effective_completion` 对 history 帧

若将来 `history_replay_every>0`，post-step 分支会对 history 选中的相机也执行 `note_effective_completion`，给非 live 帧建弱计数并可能进入 `provider_priority_stats`。本次 N5 两臂 replay=0，不影响；建议加“仅 live UID 才 credit”的守卫，或在 docstring 明确该路径不用于 N5。

### P3：`prepare` 的 bag hash

`load_bag_facts` 从 PF1 manifest 读 hash，不重新计算 1.5 GB bag；预注册 §2 已写“carried forward, not re-hashed”，publisher 命令带 `--bag-sha256`。这是透明的，不是 P1；报告中不要再写“prepare re-hashes the bag”。

---

## 3. 已复核并接受的部分（限定）

以下证据支持“CPU/接线准备大体成立”，但**不等于质量成立**：

1. **patch 对 dirty 基线可应用且字节一致**：独立在 `/tmp/opencode/n5_apply` 用 `before/scene__init__.py`、`before/train_slam.py` 执行 `patch -p1 --dry-run` 和实际 apply，得到
   - `scene/__init__.py` `58231f0f727261dea9b7fd08ff1d3a2f91eb2d3050251781cfff6587262724e9`
   - `train_slam.py` `81049f86baa2562bb46ff7790b0076d64d7f3731e61ca252e421c863cda515b2`
   与工作树一致；patch 只含 2 个源文件 + 3 个新脚本 + 2 个文档，没有 HEAD 整树历史改动。
2. **四条命令/共同配置**：`commands.json` 有 `ctl_s0,n5_s0,ctl_s1,n5_s1` 的 publisher/train 命令；顺序为每 seed ctl→N5；`seed=0/1`、N=0/5、`--tmr_time_alignment_mode recv`、`--tmr_r3_manifest`、`--tmr_r4_dir`、identity 路径存在；窗口 32、reset 0.1、loss/depth/dynamic 共享；deadline offset 139.869257；hard limit 150；same-seed 差异集为声明的路径/调度字段。独立在 `/tmp` 复跑 `dry-run`，rc=0，`dry_run.json` 与 package 中一致。
3. **N=0**：真实 `BudgetAllocator` + 真实 `CameraProvider` 测试 6/6，rc=0；无 Provider 调用、无 completion 字典、选中序列/RNG 状态/residual stack 与测试内 legacy 采样一致（范围限制见 P2）。
4. **completion-only 计数**：生产 `gpu_completed` 的 `emit` 返回含 `stage` 的行（`utils/tmr_flow.py:34-37, 125-159`）；`skip`（含 `no_parameter_change`、nonfinite、no effective gradient、missing/stale receipt）不会进入 credit；credit 只在 `stage='optimizer_completed'` 的 post-step 分支（`train_slam.py:4254-4264`）。测试覆盖 skip/no_parameter_change 不计数，5 次完成耗尽 quota。
5. **候选隔离/轮转/弱引用**：Provider 的 train deque 与 test list 分离（`scene/__init__.py:317-368, 418-452`）；测试/已逐出帧不进入候选；`_provider_attempted` 只存 UID，`_provider_completions` 是 WeakKeyDictionary；evict + gc 后无残留 occurrence；启动缺 `--tmr_r4_dir` 失败关闭；两个 knob 互斥。
6. **terminal-only R3 生产侧**：empty frozen lists + `terminal_snapshot=true` + `targets_sec=[140]`；`note_lifecycle` 在空 `train_md5s` 下立即返回；terminal 在 deadline 后、map_lock 内、训练停止后捕获；`accept_camera` 只保存 test；`_terminal_supported` 用 actual watermark；admission 在 deadline 关闭；terminal 成本有独立 `snapshot_completed`。但分析侧未验证，见 P1-B。
7. **未执行/未越界**：package 无 `run_result.json`、无 `events.sqlite3`、无 `ready.json`；四次命令未执行；没有 GPU/ROS/publisher/training 启动；旧 `plan.md`/`review.md`/raw evidence 未改。
8. **DEPTH-D F1 抽查**：`scripts/test_dynamic_depth_binding.py` 在 `CUDA_VISIBLE_DEVICES=""` 下独立复跑 rc=0（source-clock/time-gate+projection/AND-fuse 三组）；报告保留旧 `cpu_test_new.log` 为 GPU tensor-only 微检查，另列 `cpu_test_new_nodevice.log` rc=0 与 F1 前 `..._before_f1_nodevice.log` rc=1，未把旧记录追认为 CPU。符合“只抽查、不重审 DEPTH-D 全体”的要求。
9. **动态发布/旧失败**：报告与预注册都登记 DYN-P 第二时钟门未修、动态发布不闭环；没有把旧 ≥20 三元/≥90%/≤5% 失败回填为新协议通过；`analyze` 也没有使用旧阈值。

---

## 4. 可接受的限定结论与启动前条件

### 4.1 现在可以说什么

- 可以接受：**N5 的 CPU 接线主体（selection/credit/启动守卫/隔离/弱引用）与 patch/命令/dry-run 材料大体成立**；`terminal-only` 作为新终点在协议上是合法的，不需要 train 三元 D。
- 不能接受/不能声称：N5 候选定义已完全符合 plan/task；terminal/采纳接线已完成；四跑可执行；N5 质量有效；动态发布闭环；旧失败已回填。

### 4.2 启动四跑前必须关闭

1. **P1-A**：移除 in-stack 硬排除（推荐两遍候选）；改 docstring/报告/预注册；改测试并新增 in-stack 用例；报告逐帧完成分布与容量风险。
2. **P1-B**：分析器读 terminal manifest + events + R4 ledger；加 `terminal_ok`（receipt/overrun/digest/map_epoch/capture/accept-before-deadline）与 `service_ok`（accept_train≥95%、completion rate≥95%、缺项=false）；`quality_adopt` 必须同时满足；更新 `analysis.md/json` 与测试；不要用 D/strict 旧终点。
3. **P1-C**：train 成功退出后给 publisher 有界 grace 并检查 report；否则 `publisher_incomplete`；加 CPU fake-process 测试；报告 post-window 收尾成本。
4. **P1-C2**：首臂失败 `break`，记录 `not_started`；不静默继续。
5. **P2**：`--new-attempt` 的 analyze 根目录；缺 terminal 文件 fail-closed 而不崩溃；`mask_id` 收紧；frame_uid pair/ambiguous md5 检查；N=0 声明范围；credit 测试覆盖赋值行；机制计数可核查；服务窗定义写入预注册。
6. 重跑本文第 5 节的 CPU 检查（不重做 R0-R4），重新生成 patch/dry-run 与 delivery manifest；四跑仍需用户明确批准。

### 4.3 预注册需要补的文字（不追认现报告）

- 候选定义：当前 Provider 窗口**所有**有效完成 < N 的 live train 帧都具备优先资格；in-stack 帧不再被硬排除；给出顺序（建议新到帧先、in-stack 后）与一次/轮转规则。
- terminal test endpoint：明确列出 `deadline_reached/overrun_contaminated/receipt_status/terminal_measurements_nonempty/snapshot_digest/map_epoch/capture>=deadline/accept_test<deadline`；明确“D/strict_same_budget_quality_adopt 不适用”；明确 finite 的证据边界（图像 PSNR + R4 有效完成，不声称所有 step finite）。
- 服务窗：候选接受数分母、有效完成速率的 W（建议 `[ready+5s, deadline)`）、缺失即不可采纳；首次更新 95%/1s 和预览 2Hz 是报告项，不是质量门槛，必须给 measured/unmeasured。
- 运行控制：发布器尾部 grace；首臂失败停止；`--new-attempt` 的 analysis 入口。

---

## 5. 本次独立复验命令与结果

均无 GPU/ROS；自定义探针只在 `/tmp`，未写仓库。

| 检查 | 命令/方式 | 结果 |
|---|---|---|
| N5 调度 CPU 测试 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_tm_n5_provider_priority.py` | rc=0，6/6 |
| 分析器 CPU 测试 | 同上 `scripts/test_tm_n5_analysis.py` | rc=0，3/3 |
| dry-run 复跑 | `cp -a n5_prepare /tmp/opencode/n5_pkg` 后 `tm_n5_runner.py dry-run --package /tmp/opencode/n5_pkg` | rc=0，`dry_run.json` 与 package 一致 |
| patch 对 dirty 基线 | `before/` 两份文件 + `patch -p1`（先 `--dry-run`） | 干净应用，两个源文件 SHA256 与工作树一致 |
| F1 深度 CPU | `CUDA_VISIBLE_DEVICES="" ... scripts/test_dynamic_depth_binding.py` | rc=0，三组通过 |
| in-stack 偏差探针 | 真实 Provider 32 帧全在 stack、0 完成，调用 `provider_priority_candidate` | 返回 `None`；新 out-of-stack 帧 40 才被选中 |
| 采纳反例 | `/tmp` 合成两臂 terminal CSV/attempts + overrun terminal manifest，调用 `tm_n5_runner.analyze` | `quality_adopt=True`（应 false） |
| 发布器尾部算术 | `146.516043-0.130743 = 146.3853`；`-139.869257 = 6.516043 s` | 发布器在 train 退出时仍有约 6.516 s 未发 |

本次没有重做 R0-R4 全套，没有重审 DEPTH-D 全体；没有启动 `run --execute`。

---

## 6. 一句话复核意见

N5 的选择/计数主体和 terminal-only 的生产侧捕获是可继续的基础，但“in-stack 欠账帧被硬排除”是候选定义偏差，“分析器只看 PSNR”会把跨截止/缺 receipt 的终点采纳，“train 退出即杀 publisher”很可能让四臂 handshake 失败；三项都以最小改动可修，修完并重跑 CPU 检查后，可给“CPU/方案准备限定接受”，仍不能给 N5 质量结论。
