# GS-S4 独立审查（Haiku 5.5 Reviewer，2026-10-31，只读 CPU）

对象：`plan.md` §12.8.44、[GS-S4 报告](gs_service_s4_report.md)、`output/s6/gs_service_s4/`（主运行、四次探针 attempt、`task.patch`）。
边界：未启动训练、渲染、ROS 回放、CUDA/GPU 预检；未改 Coder 源码、报告、plan、paper_evidence 或旧 attempt。仅新增本文件、`review.md` 本轮摘要及 CPU 复算证据 [recompute.json](gs_service_s4_review_evidence/recompute.json)。S3 功能未重审。

## 0. 裁定

| 项 | 裁定 |
|---|---|
| 目标一：主运行 RGB 持续同步/出队/准入至源 135 s+ | **通过**（独立复算，见 §2） |
| 目标二：主运行 W 内有效完成 >10 iter/s（S3 W 定义） | **通过**：2270 / 154.627 s = **14.68 iter/s**（见 §2） |
| 及时率 recv→首次有效完成 ≤1 s（既有成熟接纳分母） | **374 / 376 = 99.47%**，与报告一致，满足既有 95% 门槛 |
| 主运行 run_end / 账本 / 关键计数 / 时间完整性 | **完整**：handshake 11190/11190，terminal `ok`，run_end 闭合 |
| 主运行配置（exact=True、无 `--loop_dedup`、lockfree=False、R4 开启、预算与种子等） | **符合**（argv 与 `slam_cfg.json` 一致，见 §3） |
| 主运行版本可追溯性 | **部分**：`train_slam.py` 主运行字节缺证（仅有 hash，无副本）；其余 5 个文件“与主运行字节相同”仅为 mtime 推断，未经 hash 记录 |
| 两个新增累计计时 | **可用但口径需注明**：持锁计时用墙钟 `time.time()`，非 host monotonic；NVML 计时为 monotonic，计数口径需注明（§4） |
| 探针（60 s，R4 关闭 + lockfree=True） | **流程不合规，结果不可用**：共 4 次 attempt，第 3、4 次超出授权；无可用速度信号（§5） |
| 探针与主运行的关系 | 超额探针（141916Z）不作速度对照、不用于有无收益结论；R4 关闭与 lockfree 同时变化，不能归因（§5） |
| PSNR | 仅附既有输出：40 图 mean 14.5924 dB，部分进度诊断，不作画质结论 |
| 整体交付 | **需修正**（记录与口径的最小项，见 §6）；不阻断主运行结论 |

按 §12.8.45 预定分支，**主运行条件已满足第一行**（>10 且持续准入通过）。由 Planner 激活 GS-Q3 质量基线；探针结果不参与路由。

## 0.1 非阻断勘误修正状态（2026-10-31，Haiku 定点核对，仅文档）

主运行结论（§2 目标一/二、374/376、配置一致）不变，S4 准入通过不变。逐项对照 [gs_service_s4_report.md](gs_service_s4_report.md) 当前文本：

| §6 项 | 修正状态 |
|---|---|
| 1 计时口径 | **报告侧已关闭**：报告 §1.3 与开头勘误写明 `time.time()` 墙钟、只统计 extend、不含等锁与 bootstrap。源码 `scene/__init__.py` 未改（不在本轮范围），登记为后续可选项 |
| 2 NVML 计数口径 | **报告侧已关闭**：报告 §1.3 写明 155 次含抛异常但已耗时的调用。`utils/tmr_flow.py` docstring 与实现不符仍在源码中，未改，登记 |
| 3 版本记录 | **报告侧已关闭**：报告 §3 与勘误第 5 条已改为 mtime 推断、主运行 `train_slam.py` 字节快照缺证。字节级复现限制仍存在 |
| 4 包级记录 | **已关闭**：报告 §3 注明 `prepare.json`/`commands.json` 的旧 `pair_live_bag_index` 与缺 stop gate 以 attempt 实际 argv/cfg 为准 |
| 5 探针路径 | **未修源码（按指令）**：`train_slam.py` 裸属性访问与 getattr 回退的风险未验证，本轮不改源码、不实跑。仅登记为隔离限制：超额探针不作为验收、速度或分支依据，代码若保留需后续统一 |
| 6 报告措辞 | **已关闭**：gap 口径、`accept_train` 1.904 s 空隙已在报告 §1.1 列出；882 vs 956 性能比较已在本文件 §0、§5.3 撤销 |
| 7 selfcheck 留痕 | **未关闭（未来运行项）**：当前报告与 selfcheck 未留存 `no_loop_dedup`/`no_lockfree_dedup` 检查项；不影响 S4 结论，仅用于后续运行 |

## 1. 复核前的数据来源

- 主运行 attempt：`output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/`，R4 账本 `ctl_s0/r4/events.jsonl`（58884 行）。
- 主运行日志：`main/logs/run.out`；selfcheck：`main/selfcheck/selfcheck.json`；配置：`ctl_s0/slam_cfg.json`。
- 探针：`probe/package/attempts/*`，四次 `run_result.json`、`train.log`、`publisher.log`。
- 差分：`output/s6/gs_service_s4/task.patch`（sha256 `d9d747b0…c214e7b87`，与 `task.diff` 逐字节相同）。

## 2. 主运行：两个目标的独立复算

### 2.1 目标一：准入连续性

- ready 单调时刻 `59295610767635`，`t0 = ready+5 s`，`t1 = min(deadline, run_end, measurement_stop) = 59455237611748`，W = 154.626844 s，shortfall 0.373 s（与报告一致）。
- 以 `rgb_received` 的源进度 `bag_progress_sec` 为键，经 `occurrence_id` 映射 `synced/dequeued(rgb)/accept_train`，按 5 s 桶统计 `[0,135)`：27 桶，四个阶段**均无空桶**。
- 最大源进度间隔（[0,135) 内）：rgb_received 0.101 s，synced 0.141 s，dequeued 0.141 s，accept_train 1.904 s。
- 注意：accept_train（训练准入）存在一次 **1.904 s** 空隙，位于 W 内；它不破坏 5 s 桶连续性，但不能写成“准入每秒都有”。报告中的 “max gap” 数值（rgb 0.281 s 等）是**全程 host-monotonic 相邻事件间隔**，未限定 W，报告应注明口径。

### 2.2 目标二：有效完成吞吐

- 有效完成定义：`optimizer_completed` + `cuda_event_synchronize` + `finite_loss` + `effective_gradient`，unique `step_token`：总计 2340，**其中 ready→t0 为 70（warm-up），W 内 2270**，2270/154.627 = **14.6805 iter/s**，与报告和 `service.json` 一致。
- 总有效步数 2340；终点 Gaussian 68476（checkpoint manifest 一致）。
- 此数值为组合实测，未做单变量消融；本审查不据此归因。

### 2.3 首更及时率

- mature 376（accept_train 落入 W 且 rgb 接收 < t1−1 s），timely 374，ratio 99.47%；中位延迟 0.125 s，最大 2.953 s，late 2。与报告一致。

### 2.4 run 完整性

- publisher rc 0，train rc 0，handshake `complete` 11190/11190 released，R4 `run_end` 存在，终点评测 `ok`（`run_result.json` 的 terminal checks 均为 true；`n_supported=77`，`receipt_count=2358`）。
- R4 `integrity_service.json` 为 `partial`（11190 unknown），沿用 S2/S3 已登记问题，报告已披露，不影响本 service 指标的逐 stage 时间口径。

## 3. 主运行：配置与启动断言

| 项 | 证据 | 结论 |
|---|---|---|
| 主运行 exact=True | `slam_cfg.json`：`use_exact_vectorized_dedup: true`，`use_vectorized_dedup: false` | 符合 |
| 无 `--loop_dedup` | 包级与 attempt 级 argv、`run.out` selfcheck `train_argv` 均无该标志 | 符合 |
| lockfree=False | `slam_cfg.json`：`lockfree_dedup: false`；argv 无 `--lockfree_dedup` | 符合 |
| R4 开启 / 守卫 | argv 含 `--tmr_r4_dir`，`train_slam.py:3467` R4 与 lockfree 互斥守卫仍在 | 符合 |
| 预算 | `release_plan`/`r3`：target 140、deadline_offset 160、hard 170、rate 1.0；`stop_margin` 0.5（`tmr_stop_margin_sec`） | 符合 |
| seed/window/reset/AUX/priority | seed 0，window 32，opacity_reset 0.1，aux skip，provider_new_frame_priority_n 1 | 符合 |
| legacy 发布 / D5 / 清理关闭 | `publish_dynamic_voxels: false`，`prune_dynamic_gaussians: false`，`dynamic_voxel_dir` 空 | 符合（见下注） |
| 启动断言 | `scripts/gs_q1_online_quality_complete.py:311–327` 含 `no_loop_dedup`、`no_lockfree_dedup`、`slam_cfg.exact` 等 `_check_true`；失败即抛 `SelfCheckError` | 代码存在；selfcheck.json **未留存**这些检查项（`_check_true` 返回值未写入记录），通过由成功退出推断 |

注：主运行 cfg 中 `dynamic_mask_from_depth/residual` 为 true，与 S3 相同（仅 `tmr_stop_gate`、`tmr_submit_ledger`、`use_exact_vectorized_dedup` 与 S3 不同），属 T-M 基线配置；“清理关闭”指 `prune/publish` 动态清理，不指 dynamic mask。

**记录不一致（需修正）**：`main/package/prepare.json` 与 `main/package/commands.json` 中的 `pair_live_bag_index` 为 `tmr_preflight/pair_live_prepare/bag_index.json`，且未列 `--tmr_submit_ledger/--tmr_stop_gate`；而实际 argv、`slam_cfg.json` 与 `PAIR-LIVE` 日志均为 `kf_submit_pilot/inputs/bag_index_normalized.json` 且含 stop gate。实际运行以 attempt 级 argv 为准，包级 prepare 记录需注明为旧版。

## 4. 版本可追溯性与两个新增计时

### 4.1 版本

- `task.patch` 重放：将 `baseline/orig` 的开工快照副本打 `task.patch`，7 个改动文件的 sha256 与当前树**逐一一致**（`train_slam.py 7f680c37…`，`scene/__init__.py 594d42f3…`，`utils/tmr_flow.py 56b99fb2…`，`scripts/tm_budget_runner.py afe71b9c…`，`scripts/test_tm_budget_runner.py 7bbf5068…`，`scripts/gs_q1_online_quality_complete.py 158a8c24…`，`ros_bridge.py 7727c188…`，新增 `scripts/gs_s4_probe.py a433cd4c…`）。
- 主运行 `train_slam.py` 的 hash `4c4b2a73…` 仅见于 `prepare.json`（07:10:04），与开工快照 `ff47034b…` 不同，说明主运行前已有未归档的 train_slam 改动；**主运行字节副本不存在**（全盘检索仅找到 `ff47…` 与 `7f68…` 两个版本）。因此：
  - 主运行所用 `train_slam.py` 无法字节级重建；`task.patch` 中的 train_slam 差分混合了主运行前、主运行期和探针期改动，不能称为“主运行所测完整源码”。
  - `scene/__init__.py`、`utils/tmr_flow.py`、`scripts/tm_budget_runner.py`、`scripts/test_tm_budget_runner.py`、`scripts/gs_q1_online_quality_complete.py` 与主运行“字节相同”的结论仅基于 mtime 早于 07:10:09 且此后未写入，**未经 hash 记录**，证据等级为中等。
- `ros_bridge.py`：主运行未记 hash；当前版本为 07:18 写入的 R4-off receive-tap 接线（探针期），主运行 R4 开启时该分支不生效，但字节同一性不能确认。
- 主运行期间的 `[S4_TIMING]` 出口（`train_slam.py` 约 6094 行）与主运行日志 `run.out:2086` 一致，可证实。

### 4.2 持锁计时（`PointCloudProvider` 扩展）

- 位置：`scene/__init__.py` 1486–1563（locked 路径）与 1584–1712（lockfree 路径）。`_t_hold0/_t_hold1` 在 `with self._lock` 之后取值，**等锁不计入**，正确。
- 累加：`finally` 中仅当 `_did_extend=True`（已通过 map-write 闸门并进入 extend）时累加；闸门拒绝、closed、bootstrap 分支不计入；异常路径经 `finally` 仍累加，符合“已发生的持锁”口径。已读的两个临界区内未见 `continue`。
- **时钟问题**：使用 `time.time()`（墙钟，CLOCK_REALTIME），**不是 host monotonic**。在 NTP 调整期间会偏离真实持锁时长。主运行 30446 ms 应标注为“墙钟近似”，不得称 monotonic。修正需 Planner 决定（改为 `time.perf_counter_ns()` 或注明）。
- 口径：bootstrap 的持锁不计入（仅 extend）；这是设计，报告应明确。
- 重叠统计不能当作独占因果：本计数仅证明“扩展持锁总量”，不证明其为瓶颈。

### 4.3 NVML 查询计时

- 位置：`utils/tmr_flow.py` 28–60（`_nvml_whole_card_sample`）与 117–121、315–317（`resource()` 累加）。计时起点 `perf_counter_ns` 在 `nvmlDeviceGetMemoryInfo` 之前（monotonic，合格）；init、handle 解析与 `nvidia-smi` 回退均不计入（回退返回 0）。
- 计数口径：`nvml_query_n` 在 `query_ns` 非零时自增，**异常分支也返回已耗时间**，因此失败查询也被计入；docstring 称“transient failure returns (None,None,0)”与实现不符。主运行中 155 次与 `resources` 事件 155 一致，但应注明“含失败查询”。
- 计时仅在 1 Hz `resource()` 内发生，`nvml_query_ns` 为 21.197 ms / 155 次，均值 0.137 ms。

## 5. 探针：流程不合规，结果不可用

### 5.1 四次 attempt（原始记录均保留，本审查独立核实）

| attempt | 授权 | 状态 | 核实结果 |
|---|---|---|---|
| 141414Z | 初次 | publisher_failed（ready 超时 30 s） | 训练端停在“等待首个相机帧”后正常结束（`Training complete`），未见 CUDA/磁盘错误；**根因未识别**（ROS 相机帧链路） |
| 141716Z | 唯一授权重跑 | publisher_failed（同上） | 同上，同一模式 |
| 141850Z | **超额** | train_failed | `AttributeError: 'R3Probe' object has no attribute 'ready_monotonic_ns'`，属探针补丁代码缺陷，非基础设施 |
| 141916Z | **超额** | ok | 4796/4796 发布，终点 checkpoint `terminal_000882`；**不得用于验收、速度上限或分支** |

- 流程判定：初次 + 唯一重跑共两次已用完基础设施额度，后两次超出授权，流程**不合规**。
- 前两次超时的根因未识别，不能推定为“基础设施”；按授权规则它们仍属于已记录的基础设施类失败，但证据不足以归因，应明确写为“未识别”。
- 141850Z 的 AttributeError 是**代码缺陷**，不是基础设施，修复后直接重跑（141916Z）不构成合规重跑。

### 5.2 第 4 次 attempt 的配置与代码

- argv/cfg 与主运行的差异仅为：`lockfree_dedup=True`，去掉 `--tmr_r4_dir`，增加 `--tmr_stop_gate_r3_only`、`--tmr_provider_priority_without_r4`；release_plan 为 target 60、deadline_offset 60、hard 70；first_remaining 0.130743 s 与主运行相同（同源前 60 s 成立）。
- R4 关闭正确；`[N5]` 日志明确“no completion credit ... N=1 lifetime cap”，属探针语义。
- **R3-only ready 语义**：`train_slam.py:4331` 的 getattr 回退在 R4 关闭时取 `time.monotonic_ns()`，`bind_common_deadline` 将其作为 ready；日志显示截止绑定与 ready marker 写入仅差约 1 ms，即 R3-only 的 ready 为**训练端绑定时刻**，不是 R4 ready 事件。该语义与主运行不同，报告应注明。
- **代码残留风险**：`train_slam.py:4361` 仍为裸属性访问 `r3_probe.ready_monotonic_ns`，若 ready 未绑定则仍会 AttributeError；getattr 回退也会把“未绑定”静默变成“当前时刻”。本次 ok 运行未触发，但该路径未经审查，不可外推。

### 5.3 探针速度与计时：不能作为证据

- 探针 `[S4_TIMING]`：持锁 6390.668 ms / 1023 次，NVML 为 None。**口径与主运行不同**：lockfree 路径仅统计 phase-3 提交段持锁，不含 phase-1 锁内快照，故不能与主运行 30446 ms 比较。
- 速度：`[FPS]` 最终窗口 14.80 iter/s（74/882）；tqdm 瞬时 14.76–15.44。
- **【2026-10-31 修正】** 原文此处的“同前缀对照 882 vs 956 iter、探针并未显示加速”性能比较与推断已删除。超额探针不参与任何速度比较或有无收益结论；本审查不据此判定锁外路径有效或无效。
- 探针不得作为正式验收或论文结果，也不能替代主运行的有效率。

### 5.4 PSNR

- `main/fixed40_rgb_watermark_subset/summary.json`：`diagnostic_only=true`，终点为部分进度 139.9188 s，**不是 fixed-40 正式终点**。n=40，mean 14.5924，median 13.8720，pooled 14.0723，min 10.7965，max 21.5592；SSIM mean 0.5429。与 `per_image.csv` 行数（40）一致。仅附输出，不做画质解释。

## 6. 需修正的最小项（交 Planner 决定 CPU 返修范围）

1. **计时口径**：`scene/__init__.py` 持锁计时改用单调时钟，或在报告/日志中注明为墙钟；报告需写明“只统计 extend，不含 bootstrap”。
2. **NVML 计数口径**：`nvml_query_n` 含异常查询，需修正 docstring 或报告注明；`tmr_flow.py` 中“transient failure returns (None,None,0)”需与实现一致。
3. **版本记录**：报告中“主运行字节相同”应改为“mtime 推断，未经 hash 证实”；`train_slam.py` 主运行版本标注为“缺证”，不称整个最终源码经主运行实测。
4. **包级记录**：`prepare.json`/`commands.json` 的旧 `pair_live_bag_index` 与 stop gate 参数需注明“非实际启动 argv”，以 attempt 级 argv 为准。
5. **探针路径**（不用于验收，但代码若保留需修）：`train_slam.py:4361` 的裸属性访问与 4331 的 getattr 回退应统一；R3-only ready 的语义需在报告中注明。
6. **报告措辞**：gap 数值注明为全程 host-monotonic 相邻间隔；`accept_train` 的 1.904 s 空隙需显式列出；~~探针同前缀对照（882 vs 956）应写入报告~~（2026-10-31 撤销：超额探针性能比较不写入，仅保留次数/失败状态/来源记录和“不采纳”）。
7. **selfcheck 留痕**：启动断言通过未留痕，建议在后续运行的 selfcheck 中写入 `no_loop_dedup`、`no_lockfree_dedup` 等检查项（此项不影响本次结论）。

## 7. 结论与路由

- 主运行 141012Z 的两个目标**独立核实通过**，可作为 §12.8.45 第一行（GS-Q3 质量基线）的依据。
- 探针四次 attempt 中仅有“记录完整”的价值；第 3、4 次超额，第 4 次 ok 结果不得用于验收、上限或分支；探针结论为“未形成可用速度信号”。
- R4 关闭与 lockfree 同时变化，**不能说明瓶颈是否在锁**，两者的 ≤10 或 >10 均不能证明瓶颈位置。
- 本审查未触发或阻止任何已授权分支；下一任务由 Planner 依据本文件激活。
