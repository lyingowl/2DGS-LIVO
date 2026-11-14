# GS-Q2 独立审查：修后固定40图质量基线（2026-10-30）

**报告语义修订：已关闭（2026-10-30，同轮定点返修核对）。** 核对范围仅限下列文档与派生字段，使用现有 CPU 证据，未重跑扫描或新审计：

- 水位语义：报告与 `analysis/ledger.json` 的 `gate_scalar` 已写明 92.724785 s 为 cloud 驱动的跨 topic admission 标量，`consumed==admitted` 为同一变量构造结果；RGB 接纳 82.307303 s、训练 81.904899 s，已与源 ledger 复核一致。
- accepted 分母：4/168 已注明以 W 内 accepted 成熟训练帧为条件；2527 为接收 RGB 总体（accept_test 41 / accept_train 168 / flush 178 / policy_reject 687 / sync_observation_lost 1453），不是分母。
- legacy 发布配置：`--publish_dynamic_voxels` 与 `dynamic_voxel_publish_interval=1` 已列入配置行，注明继承自旧 S6/TM 入口、非 D5/清理、成本未量化。
- 时间与延迟分解：recv→accept、accept→首次选中、accept→首次完成、recv→首次完成的 n、p50/p90/max 与本审查 `recount.json` 一致；选中等待与视图栈机制标注为强相关、非已证明因果。

**仍保留，不构成本项关闭：** 正式固定40质量未完成（0/40）；正式服务门禁不可用（`run_end` 缺失，`formal.status=unavailable`）；冻结 `check_arm_watermark` 的跨 topic 混合语义缺陷（交 Planner 决定）；82 s 之后 RGB sync 观测缺失（未知）。本关闭不批准新运行、采样策略或冻结规则修改。

审查对象：`plan.md` §12.8.41，报告 `docs/stage6/gs_quality_q2_report.md`，唯一训练 attempt `output/s6/gs_quality_q2/package/attempts/attempt_20261030T092307Z/`。本审查只做 CPU 只读复算、读取 checkpoint 与已存图像指标，未启动 GPU/CUDA 预检、训练、回放、渲染或新实验，未改生产代码、Coder 报告、plan 或 paper_evidence。

## 1. 裁定

| 层面 | 裁定 |
|---|---|
| 入口自检 | **通过**。预算/manifest 与真实 CUDA 小分配+同步均真实执行，失败路径设计正确；CUDA 检查不是设备资源预留。 |
| 训练运行 | **可采信**。仅一个真实训练 attempt，无重试、无续训、无 AUX 策略改动；`train_rc=1` 由终点评测在 checkpoint 保存之后抛错导致，属训练进程自身的失败事实。 |
| 终点质量（原固定40） | **未完成**。0/40，无正式逐图/平均 PSNR、SSIM、pooled、最差5图。 |
| 服务两项 | **observed，不是正式门禁**。`run_end` 缺失，正式 `_service_gate_95` 为 unavailable；按同窗同成熟规则复算数字一致（566 / 556 / 3.593 iter/s / 4/168 = 2.381%）。 |
| 报告叙述 | **需修正**。把 cloud 驱动的 92.725 s 写成“训练臂实际消费/RGB 消费”不准确，RGB 实际接纳与训练最大只到约 82 s；分母与 AUX 结论也需补充限定。 |

总体：**需修正（文档叙述）且 GS-Q2 质量基线未完成**。失败可拆为三类：自检正确拦截了前置问题（本次自检通过，未触发）；训练进程在终点后因冻结水位规则非零退出（训练自身结束后的失败）；终点质量缺失（由上一条导致）。

## 2. 逐项审查

### 2.1 入口自检（审查点1）

- `selfcheck/selfcheck.json` 的预算检查（报告称 19 项，本审查抽查通过），真实 `release_plan.json` / publisher / R3 字段均为 140 / 160 / 170 / rate 1，R3 `wall_budget=160`，stop margin 以 `--tmr_stop_margin_sec 0.500000000` 对照（`scripts/gs_q1_online_quality_complete.py` 268 行）。
- CUDA：`_cuda_selfcheck` 在子进程中用训练解释器分配 `torch.zeros((1,), device='cuda:0')` 并 `synchronize`（345–380 行）。自检 rc=0，设备 RTX 3060 Laptop，解释器与 train argv[0] 一致。
- 失败路径：字段不符或 CUDA 失败时写 `selfcheck.json`、打印 stage/field/actual/expected/原始异常、非零退出且不启动 publisher/train。
- CPU 测试 `scripts/test_gs_q2_selfcheck.py` 12 项，`selfcheck/cpu_tests.exit=0`。测试数量足以覆盖本次新增分支；不要求新平台。
- 边界：CUDA 就绪检查只证明启动瞬间可分配，不保证全程无故障。

### 2.2 训练运行（审查点2）

- `package/attempts/` 下仅有 `attempt_20261030T092307Z`，`run_result.json` 中 `no_retry=true`、`first_failure_stops=true`，`status=train_failed`，`train_rc=1`，`publisher_rc=0`。
- 配置（`ctl_s0/slam_cfg.json` 与 `commands.json`）：`seed=0`，`window_size=32`，`opacity_reset_value=0.1`，`aux_depth_unknown_policy=skip`，`tmr_time_alignment_mode=recv`，`mixed_batch=false`，`use_masked_adam=false`，D5 独立检测相关开关（`dynamic_order_live` / `dynamic_cleanup_external`）未出现在命令中，清理关闭成立。
- **报告遗漏的配置事实**：命令中开启了 `--publish_dynamic_voxels`，`dynamic_voxel_publish_interval` 取默认 1。它不是 D5 或清理开关，而是继承自旧 S6/TM 入口（`scripts/tm_budget_runner.py:268`、`scripts/s6_run_online.py:575`）的 legacy 路径，在 `train_slam.py` 约 5443 行每次迭代检查发布。其对迭代速率的影响本次未度量，报告应列出该配置。
- 训练失败点：`train_slam.py:5925` → `utils/terminal_eval.py:456/305`，在 checkpoint 保存后、终点评测时抛出 `TerminalEvalError`。`logs/run.stderr.log` 1254 行起可见完整 traceback。
- 清理：`ps` 检查无残留 `train_slam` / `gs_q1_online` 进程。

### 2.3 终点质量与冻结规则（审查点3）

- 冻结 fixed-40 清单：`output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`，sha256 `eb9b196a…d6e1`（与 `fixed40_partial_diagnostic/summary.json` 一致），`rgb_watermark_sec = odom_watermark_sec = 138.137328609`。
- 失败判定正确：`check_arm_watermark` 要求 RGB 参考最晚 138.137 s ≤ 臂水位。无论采用哪种水位口径，本次臂的 RGB 接纳最大值仅 82.307 s，**拒绝结论稳固**。
- 终点 checkpoint：`terminal_checkpoint/terminal_000567.pth`，CPU 只读加载得 `iteration=567`，`model_args[1].shape=(41873,3)`，与 terminal manifest `n_gaussians=41873` 一致。
- 诊断 25 图（`fixed40_partial_diagnostic/`，`endpoint` 字段标注“NOT the fixed-40 endpoint”）：我用 `per_image.csv` 独立复算 PSNR 均值 14.393509、中位 14.257602、min 10.805878、max 19.578863、pooled 13.907695，与 `summary.json` 一致。这 25 图的 `rgb_progress_sec` 最大 87.33 s，并非原40图，也不是终点，不得与 14.5808 dB 比较。
- 旧 14.5808 dB 仅为历史参照，本次不做因果归因。

### 2.4 有效更新数与 Gaussian 点数（审查点4）

- 独立复算（`docs/stage6/gs_quality_q2_review_evidence/recount.py` → `recount.json`）：`optimizer_completed` 原始事件 566 条，全部满足 `cuda_event_synchronize` + `finite_loss` + `effective_gradient`，`step_token` 唯一。ready→D 总有效完成 **566**。
- 循环 iteration 567（终点 checkpoint `iteration=567`），`selected` 567，差 1 为 stop gate 在 D 前取消的最后一次提交（`optimizer_submit_cancelled=1`，`stop_gate_draining`）。
- W 内有效完成 **556**（另 10 步在 ready→ready+5 s 热身，W 后 0 步）。
- Gaussian 点数 **41873**（CPU checkpoint 张量形状复核）。

### 2.5 服务两项与未完成账本（审查点5）

窗口：`W=[ready+5 s, measurement_stop)`，ready=24854200559596，stop=25013946168010，`W=154.745608 s`，`window_complete=false`（距 D 0.254 s）。

| 项 | 复算值 | 与报告 |
|---|---|---|
| 有效完成 iter/s | 556 / 154.745608 = **3.593** | 一致 |
| accept_train 总数 / W 内 | 175 / 168 | 一致 |
| 成熟分母（W 内 accepted、receive 不在末秒、有 receive） | 168 | 一致 |
| 首次有效更新 ≤1 s | 4 | 一致 |
| 晚于 1 s 完成 | 164 | 一致（报告已修正为 late164） |
| 成熟未完成 | 0 | 一致 |
| AUX skip | 0（日志无 aux 行，ledger `stage_skip_total=0`） | 一致 |

- 历史 945/1413 skip 与 205/215 未完成为旧阶段数字，本次不复现，不冒充。
- 175 个 accepted 唯一 occurrence 全部至少有一次有效完成；“4/168”不表示仅 4 帧受训。
- **分母定义需注明**：比率只在 accepted（`accept_train`）帧上计算。W 内共 2527 个 RGB 接收，其中 1453 为 `sync_observation_lost`，687 为 `low_motion` 拒绝，178 为 `flush`，41 为 accept_test，168 为 accept_train。因此“接收至首有效更新≤1 s”的正式语义是**以接纳为条件**，报告标题与摘要应写明，不能读成接收口径的成功率。
- 延迟拆分（accepted、W 内，n=168）：recv→accept 中位 0.145 s（最大 0.943 s）；**accept→首次选中**中位 7.456 s（最大 19.079 s）；**accept→首次完成**中位 7.636 s（最大 19.159 s）；recv→首次完成中位 7.764 s。
- 事实分布，不做可回收时间预测，也不把 skip 循环 wall 当可回收时间。

### 2.6 产物、命令与哈希（审查点6）

- `task.patch` sha256 `60dff109…49eb`（返修后最终版，与 `task.patch.sha256` 一致；早先 `e0f251…` 已作废）；diff 仅含 `scripts/gs_q1_online_quality_complete.py`、`scripts/test_gs_q2_selfcheck.py`、`scripts/gs_q2_ledger.py`、`docs/stage6/gs_quality_q2_report.md` 四个文件，不混入 P1 或更旧改动。
- `run.exit=1`，`run.start.utc=2026-10-30T09:23:04Z`，`run.end.utc=2026-10-30T09:25:54Z`；`run_result.json` `ok=false`。
- 离线全40渲染命令 `logs/render_full40_offline.exit=1`，`fixed40_endpoint_refused/` 为空，证实同一冻结规则在离线路径同样拒绝。

## 3. 水位语义复核（重点）

报告 §3/§5.1 将 `consumed_progress_max = 92.724785 s` 叙述为“训练臂实际消费”。逐层核对后：

**(a) 字段关系不独立。** `utils/tmr_boundary.py` 1023–1024 行 `admitted_progress_max=watermark` 与 `consumed_progress_max=watermark` 为同一变量，二者相等由构造决定，不是独立证据。

**(b) 水位来源是 ledger 的 `progress_max`。** 它只在 `admit()` 判定为 `admitted` 时更新（`tmr_boundary.py` 284–285 行），而 RGB 与 cloud 都调用该方法：

- RGB：`offer_camera` → `_offer_locked` → `ledger.admit`，发生在 `scene/__init__.py` 862–863 行，**早于**位姿低运动过滤（883–905 行）和身份检查（921–931 行）。即 RGB 的 admitted 包含之后被 `low_motion` 拒绝的帧。
- Cloud：`probe.offer('cloud', pc_data)` 发生在 dequeue 之后、bootstrap/extend 之前（`scene/__init__.py` 1396 行）。

**(c) 按源身份复算的各阶段水位（RGB，bag_progress_sec；来自 `r4/events.sqlite3` 与 `model/tmr_r3/inputs.sqlite3`）：**

| 水位 | 数值（s） | 说明 |
|---|---|---|
| RGB 最后接收 `rgb_received` | 135.006 | 2613 个接收；1498 个 `sync_observation_lost` |
| RGB 最后同步 `synced` | 82.307 | 1115 个同步；与 enqueued 1115 闭合 |
| RGB 最后因 low_motion 拒绝 | 82.307 | 713 个 policy_reject，全部 low_motion |
| RGB 最后 dequeued = ledger RGB admitted | 82.307 | 933 = accept_train 175 + accept_test 45 + policy_reject 713 |
| RGB 最后 accept_train | 81.905 | 175 个唯一 occurrence |
| RGB 最后 optimizer_completed | 81.905 | 与 accept_train 集合一致 |
| Cloud admitted 最大值（ledger） | **92.724785** | 1305 个 cloud admitted；**终点水位由它决定** |
| Odom 最后接收 | 139.929 | 仅接收，ledger 不计入 |

因此：

1. **92.725 s 是 cloud 的 admitted 最大值，不是 RGB 消费水位。** RGB 最后被接纳/训练的水位是约 82 s。报告中“训练臂消费到 92.725 s”“发布与消费”的叙述须改为：训练 RGB 最大到 81.905 s，RGB 最大接纳到 82.307 s，cloud 接纳到 92.725 s，终点标量为三者混合的 ledger 值。
2. **`check_arm_watermark` 把 RGB/odom 参考与跨 topic 的混合标量比较。** 本次因 cloud（92.7）高于 RGB（82.3）而使臂水位虚高约 10.4 s。这不改变本次拒绝结论（RGB-only 口径下失败更明显），但属于冻结规则实现的语义缺陷：若某次 cloud 水位高于参考而 RGB 不足，规则会误放行。这是冻结规则问题，本审查不修改，交 Planner 决定是否按 topic 分开比较。
3. **“admission ≠ consumption”**：RGB admitted 包括 713 个之后被低运动拒绝的帧，因此即使是 RGB 水位也不能读作“被训练/消费”，只能读作“已进入准入判定”。

**(d) 积压还是观测缺失？** RGB 在约 82 s 之后的 2613 个接收中，绝大多数停在 `sync_observation_lost`，RGB 内原因为 `receive_object_id_reused_after_ATS_release`（1151 条）或 `receive_tap_cache_eviction; ATS outcome not directly observable`（347 条），RGB 合计 1498（三 topic 合计 3107）。这些帧的同步结果 R4 无法观测，**不能证明是队列积压、真实同步失败，还是 receive tap 缓存逐出**。本次证据不足以把 82 s 之后的缺口归因到某一服务段；应标为未知，而不是把 admission 水位当作“实际未消费”，也不得据此推断 AUX。`ingest_alive=False`（终点时）的含义同样未解释。

## 4. 服务接点定位（有证据的部分）

- 按接收→接纳→首次完成拆分，中位耗时集中在 **accept→首次选中（7.456 s）**，而 recv→accept 仅 0.145 s。选中→完成约 0.2 s。因此本次 accepted 帧的时延主因是**训练选帧阶段的等待**，不是接收、同步、队列或 AUX。
- 与代码对照：`train_slam.py` 4421–4422 行在视图栈为空时才从 `camera_provider.get_train_cameras()` 重新快照（窗口上限 `window_size=32`，`scene/__init__.py` 359–361 行）；4517 行随机 pop。新接纳帧须等待当前栈耗尽、下一次快照后才能被选中。R4 统计显示 accept→首次选中之间中位约 27 次其他选中（最大 60）。该量级与“栈耗尽 + 随机选择”的机制相符，但**本次未直接记录栈刷新事件，属强相关推断而非已证明的机制**。
- 最小建议（仅建议，不执行）：Planner 可先用现有 R4 `selected` 与源代码做只读分解，确认栈刷新周期；若要改选帧策略，它会改变训练采样，**不是纯服务优化**，需要单独的配对质量实验，不能只凭 iter/s 或时延判定收益。
- 不建议把 AUX 作为下一主因：本次 AUX skip 为 0，AUX 不在 accept→首次选中的路径上。
- 另一个未度量的候选：`--publish_dynamic_voxels` 的 legacy 每迭代发布路径（见 2.2），其对 3.593 iter/s 的影响需要单独对照，本次不能归因。

## 5. 必要修正（最小范围，本审查不执行）

1. **报告 `docs/stage6/gs_quality_q2_report.md`**：
   - §3/§4/§5.1/§7 的“训练臂消费到 92.725 s”改为 §3 第 (c) 表的分阶段水位，注明 92.725 为 cloud 驱动的 ledger 混合标量，RGB 最大训练 81.905 s、接纳 82.307 s。
   - 注明 `consumed_progress_max` 与 `admitted_progress_max` 为同一变量。
   - 服务两项注明“以 accepted 帧为条件”，列出 W 内 2527 个 RGB 接收的去向分布。
   - 配置表补列 `--publish_dynamic_voxels`（legacy，间隔 1，未度量）。
   - 报告 §5.5 轨迹横轴已标 loop iteration，本审查核对 `trajectory.csv` 23 行、11 视图，无需改。
2. **冻结规则**（Planner 决定，不属于本轮修补）：`check_arm_watermark` 应按 topic 比较（RGB 对 RGB admitted，odom 对 odom admitted），或在规则中显式声明跨 topic 混合语义。本次拒绝结论不因此改变。
3. **R4 观测**（只读审计项）：1498 个 RGB `sync_observation_lost` 的 receive tap 缓存逐出与 ID 复用原因需要确认，它直接决定服务分母与 82 s 之后的未知段。

## 6. 未知与边界

- 正式固定40质量：缺失（0/40）。不得用 25 图诊断、45 个 test-split 视图或旧 14.5808 dB 代替。
- 正式服务门禁：缺失（`run_end` 未写出，`FlowLedger.close()` 未执行）。
- 82 s 之后 RGB 的同步结果与去向：未知（R4 观测缺失）。
- 选帧等待的精确机制（栈刷新周期）：未直接记录，仅为强相关推断。
- 迭代速率的各开销占比（含 legacy 动态体素发布）：未度量。
- 本审查未重跑任何 GPU/渲染/训练，未重算 SSIM（diagnostic summary 已有值，本次未复算），未做 worst5 正式排序。

## 7. 复现与产物

- 复算脚本与输出：`docs/stage6/gs_quality_q2_review_evidence/recount.py`、`docs/stage6/gs_quality_q2_review_evidence/recount.json`（CPU，只读；输入为 `ctl_s0/r4/events.sqlite3`、`ctl_s0/model/tmr_r3/inputs.sqlite3`、`terminal/manifest.json`、`terminal_checkpoint/terminal_000567.pth`、`fixed40_partial_diagnostic/per_image.csv`）。
- 关键复算值：`total_valid_completed=566`，`w_valid_completed=556`，`w_iter_per_sec=3.593`，`accept_train_in_window=168`，`timely=4`，`late=164`，`uncompleted=0`，`checkpoint.n_gaussians=41873`，`diag_25 pooled=13.907695`。
- task.patch sha256：`60dff109af37a1d03603601ccd2f026ebf3da48da7a02d00a8e78fb90a549eeb`（返修后最终版）。
- 运行 exit：`logs/run.exit=1`（train_rc=1，publisher_rc=0）。
