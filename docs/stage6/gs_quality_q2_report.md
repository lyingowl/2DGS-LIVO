# GS-Q2：修后固定 40 图质量基线（单次运行，终点有效性失败停止）

日期：2026-10-30。对象：`plan.md` §12.8.41。本报告只交付事实，**不宣布审查通过、不宣布质量通过**；不改 `plan.md`、`review.md`、旧报告/审查或旧 attempt。新输出根为 `output/s6/gs_quality_q2/`。

本版按 `docs/stage6/gs_quality_q2_review.md` §5 做最小返修：只修报告与只读账本表达/派生字段，不改训练、自检入口、冻结规则，也不启动 CPU 以外的运行；结果数字与失败裁定不变。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 入口前置自检 | **通过**（19 项预算/manifest 检查；所选设备 0 上真实 `torch.zeros(1)`+`synchronize` 成功，rc=0） |
| 在线训练 | **1 次**（`attempt_20261030T092307Z`），无重试、无补臂 |
| 输入发布 | 140 s 窗口 **11190/11190**，握手 `phase=complete`、`released=true` |
| 训练预算 | `D=ready+160.000000 s`，`C=ready+159.500000 s`，hard 170 s |
| 终点 checkpoint | **存在**：iteration 567，**41873** Gaussians |
| 总有效完成更新 | **566**（ready→common deadline，唯一 `step_token`） |
| 终点 gate 标量 | **92.724785 s**（raw `consumed_progress_max == admitted_progress_max`，cloud 驱动的跨 topic admission；RGB 接纳 **82.307303 s**、训练 **81.904899 s**；fixed-40 参考最晚 138.137329 s） |
| 原固定 40 同终点质量 | **缺失/无效**：终点 fixed-40 被冻结 watermark 规则拒绝，0/40，无正式 PSNR/SSIM |
| 服务两项 | 正式口径 **不可用**（缺 `run_end`）；按同窗同成熟规则观测：**3.593 有效完成/s（556/154.746 s）**、**首次更新≤1 s 为 4/168（2.381%，以 W 内 accepted 成熟训练帧为条件）** |
| AUX 身份 unknown 整步 skip | **0** 次；713 次为 `low_motion` 帧策略拒绝，不是 AUX |

失败发生在终点评测的**有效性判定**，不是训练启动或 CUDA：训练在 stop gate 下跑到 D 并保存了同终点 checkpoint（R4 `measurement_stop` 比 D 早 0.254 s，属关闭收尾路径），但冻结 gate 的 `consumed_progress_max` 只到 92.725 s；它是 cloud 驱动的跨 topic admission 标量，不是 RGB 消费（RGB 接纳 82.307 s、训练 81.905 s）。冻结规则不允许拿该地图冒充 138.137 s 参考帧的固定 40 终点。按运行单停止，未重跑、未换预算/输入/清单、未删除帧。

## 2. 开工基线与入口自检

- 开工 dirty 快照：`baseline/git_status_at_start.txt`、`baseline/tracked_diff_at_start.patch`、`baseline/sha256_at_start.txt`、`baseline/head.txt`；本任务只改/新增 §7 所列文件，未 `git add/commit/reset/checkout`，未动 submodule，未安装环境。
- 入口 `scripts/gs_q1_online_quality_complete.py` 在 `run` 启动训练前新增两步门禁：
  1. 用与真实 attempt 相同的 writer 重建 `release_plan.json`、`r3_manifest.json` 和 train/publisher argv，并调用真实 `pf1_handshake.write_run_plan`（含 `--deadline-offset-sec`）核对：输入 140 s、`deadline_offset=160`、R3 `wall_budget=160`、hard 170、stop margin 0.5、`D` 期望值、固定 40 都在窗口内、11190 与整 bag 11718 对账。
  2. 用 train argv 同一解释器/环境，在短子进程中对所选设备（`CUDA_VISIBLE_DEVICES` 未设置 → device 0）真实分配 1 个 float 张量并 `synchronize`；子进程退出，不把 CUDA 上下文留在训练进程。
- 失败路径：任一字段不符或 CUDA 失败 → 打印 stage/field/actual/expected/原始异常，写 `selfcheck/selfcheck.json`，非零退出且**不启动** publisher/train。
- CPU 针对性测试：`scripts/test_gs_q2_selfcheck.py`，12 项全部通过（`selfcheck/cpu_tests.log`，exit 0）。覆盖 real prepare 文档通过、deadline 偏移/R3 wall/publisher 丢 offset/stop margin/固定 40 越界逐项拦截、CUDA 失败非零且不训练、预算失败非零且不训练、通过后才进入训练入口、`main` 退出码。
- 本次真实自检读数（`selfcheck/selfcheck.json`）：torch 2.7.1+cu118 / CUDA 11.8，device 0 = RTX 3060 Laptop，`tensor_sum=1.0`，rc=0；训练解释器 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，与 train argv[0] 一致。

## 3. 单次运行事实

| 项 | 值 |
|---|---|
| 命令 | `scripts/gs_q1_online_quality_complete.py run --package output/s6/gs_quality_q2/package --selfcheck-out output/s6/gs_quality_q2/selfcheck --execute`（ROS noetic 已 source） |
| attempt | `output/s6/gs_quality_q2/package/attempts/attempt_20261030T092307Z/` |
| 起止（UTC） | `2026-10-30T09:23:04Z` → `2026-10-30T09:25:54Z` |
| 退出 | `run.exit=1`，`train_rc=1`，`publisher_rc=0`，`status=train_failed` |
| ready | `09:23:11.208`（`ready.json`，wall 1793352191.208727） |
| common deadline | ready+160.000000 s（`deadline_bound.common_deadline_ns=25014200559596`） |
| measurement_stop | ready+159.745608 s（比 D 早 0.254392 s） |
| 输入 | `output/s6_iso/derived_w1.bag` sha256 `e2934eac…a7f1`，11190 条；窗外 528 条 |
| 配置 | N0/seed0/1×/window32/reset cap 0.1/AUX unknown=skip；D5 与清理关闭；`tmr_time_alignment_mode=recv`；继承的 `--publish_dynamic_voxels` 为 ON（`dynamic_voxel_publish_interval=1`，旧 N0 legacy 路径，继承自 S6/TM 入口，不是 D5/清理，成本未量化） |
| 终点 checkpoint | `ctl_s0/terminal_checkpoint/terminal_000567.pth`（29 MiB）；`measurement_stop=ready+159.745608 s`，D=`ready+160.000000 s`；实际保存文件 mtime/日志 = D+0.94 s（按 C=D−0.5 s 计为 C+1.44 s） |
| 终点快照 | iteration 567，41873 Gaussians，map_epoch 1369，snapshot_digest `269785…61cb`，`stop_gate_valid=true`，`overrun_contaminated=false` |

配置补充：`--publish_dynamic_voxels` 继承自旧 S6/TM 入口（`scripts/tm_budget_runner.py`/`scripts/s6_run_online.py` 的同名开关），`slam_cfg` 中 `publish_dynamic_voxels=true`、`dynamic_voxel_publish_interval=1`，在训练循环中每迭代检查发布；它不是 D5 或清理开关，本次未度量其对迭代速率的成本。

发布、接纳与训练是不同层：publisher 在 ready+140.3 s 完成 11190 条；终点 `consumed_progress_max=92.724785 s` 是 ledger 的跨 topic admission 标量（由 cloud admitted 92.724785 s 决定），且与 `admitted_progress_max` 是**同一变量**，不是独立证据。RGB 最后接收 135.006 s；RGB `rgb:admitted`（dequeued）82.307 s，发生在 `low_motion` 过滤之前（713 帧在接纳后才被拒绝）；RGB 实际训练 `accept_train`/`optimizer_completed` 最大 81.905 s。cloud 的 offer 发生在 extend 之前；因此 admission ≠ consumption，92.725 s 不能写作“训练臂实际消费”或“RGB 消费”。

`sync_observation_lost` 总 3107 条（RGB 1498）是 receive-tap 缓存逐出/对象 ID 复用导致的未关联记录（ATS 结果不可直接观测），**不是真实丢帧或队列积压的证据**；82 s 之后 RGB 的同步结果与去向未知。`ingest_alive=False` 的语义同样未解释。

实际 attempt 的 `release_plan.json` 与 `r3_manifest.json` 也与自检一致：target 140、`deadline_offset` 160、R3 `wall_budget` 160、hard 170、`terminal_snapshot=true`；`analysis/ledger.json` 的 `documents.matches_selfcheck_budget=true` 记录了该对照。

## 4. 失败定位（终点有效性）

`logs/run.stdout.log` / `run.stderr.log`：

```text
[KF-E] fixed-40 terminal evaluation failed: fixed-40 RGB watermark 138.137329 > arm 92.724785 (no frame deletion allowed)
utils.terminal_eval.TerminalEvalError: fixed-40 RGB watermark 138.137329 > arm 92.724785 (no frame deletion allowed)
```

- 触发点：`train_slam.py:5925` → `utils/terminal_eval.py:305`（`check_arm_watermark`）。
- 冻结规则比较的是跨 topic 混合的 ledger gate 标量 ≥ fixed-40 最晚参考帧 138.137329 s；本次该标量为 92.724785 s（cloud 驱动；RGB 仅接纳 82.307 s、训练 81.905 s），且运行单禁止删帧、换清单或替换身份。该拒绝结论不依赖混合语义：RGB-only 口径下差距更大。冻结规则是否按 topic 分开比较由 Planner 决定，本轮回修不改冻结规则。
- 因此 `terminal_fixed40/` 未生成，0/40，无正式逐图/平均 PSNR、SSIM、pooled PSNR，也无“最差 5 图”正式排序。
- 该失败发生在 checkpoint 保存**之后**、训练预算**结束之后**；不是训练中断，也不是 CUDA/预算守卫失败。未重试。
- 训练进程异常退出导致 `FlowLedger.close()` 未执行：R4 账本无 `run_end`、无 `events.jsonl`/`integrity_service.json`。因此正式 `tm_service_runtime._service_gate_95` 返回 `unavailable / missing_or_duplicate_ready_or_run_end`（`scripts/gs_q1_analyze_service.py` exit 1）；下面服务读数按同一 W/成熟规则、以 `measurement_stop` 为可用终点计算，**明确标为 observed，不冒充正式门禁**。

## 5. 读数

### 5.1 训练量与地图

| 指标 | 值 | 口径 |
|---|---|---|
| 总有效完成更新（ready→D） | **566** | `optimizer_completed` 且 `cuda_event_synchronize`+finite loss+effective gradient，唯一 `step_token`；不用 loop iteration/selection/W 内计数替代；最后一次完成在 ready+159.436 s，早于 D，故 ready→checkpoint 仍是 566 |
| 其他计数（仅对照） | loop iteration 567；selection 567；W 内有效完成 556 | 566 与 567 的 1 步差是 stop gate 在 D 前取消的最后一次 submit |
| 终点 Gaussian 点数 | **41873** | 评测 checkpoint `model_args[1].shape[0]`，与 terminal manifest `n_gaussians` 一致 |
| 终点 Gate 标量 | **92.724785 s** | raw `terminal.consumed_progress_max == admitted_progress_max`；cloud 驱动的跨 topic admission，不是 RGB 消费 |
| RGB 接纳水位 | **82.307303 s** | `rgb:admitted`（dequeued），在 `low_motion` 过滤之前；713 帧在接纳后被拒绝 |
| RGB 训练水位 | **81.904899 s** | `accept_train` / `optimizer_completed` 最大值 |
| Cloud 接纳水位 | **92.724785 s** | ledger `cloud:admitted`，在 extend 之前 |
| 终点 | D 之后的同一 checkpoint | capture D+0.44 s、保存 D+0.94 s（C=D−0.5 s → C+1.44 s）；`measurement_stop=ready+159.745608 s`；iteration 567 |
| checkpoint SHA256 | `sources.sha256` 中 `terminal_000567.pth` 项 | — |

`consumed_progress_max` 与 `admitted_progress_max` 在 terminal manifest 中由同一变量写入，二者相等是构造结果，不是两次独立测量；admission 只表示进入准入/接纳，**不等于被训练消费**。

时间锚点：`measurement_stop=ready+159.745608 s`；D=`ready+160.000000 s`；checkpoint 实际保存（文件 mtime/保存日志）= **D+0.94 s**，等价于 **C+1.44 s**（C=D−0.5 s）。三者不是同一个时刻。

### 5.2 原固定 40（正式缺失）

| 指标 | 值 |
|---|---|
| 有效固定 40 图 | **0/40**（终点被 watermark 规则拒绝） |
| PSNR mean / median / pooled / min / max | N/A |
| SSIM mean / median / min / max | N/A |
| 最差 5 图 | 未生成正式排序 |

**诊断子集（不是终点，不得与 14.5808 dB 比较）**：用既有 `scripts/gs_q1_render_quality.py --allow-partial` 从同一 checkpoint 渲染 25/40 图。脚本按 raw gate 标量 92.724785 s 过滤，但实际渲染帧的 `rgb_progress_sec` 最大 87.33 s，已明确不是原 40 图：PSNR mean 14.3935、median 14.2576、pooled 13.9077、min 10.8059、max 19.5789；SSIM mean 0.5554。输出在 `fixed40_partial_diagnostic/`，`summary.json` 自带 `endpoint=NOT the fixed-40 endpoint; partial diagnostic only`。另：R3 自身在终点渲染的 45 个 test-split 视图（非固定 40）PSNR mean 14.8343，仅作旁证，不是质量交付。

离线全 40 命令（`commands/render_full40_offline.cmd`）从同一 checkpoint 启动后也在 `check_arm_watermark` 非零退出（`logs/render_full40_offline.exit=1`），未写出任何图，`fixed40_endpoint_refused/` 为空；这说明“同 checkpoint + 原 40 清单”的正式路径被同一条冻结规则拒绝，而不是只被在线环节拒绝。

旧 14.5808 dB 只作历史参照；本次是修后首次运行，且终点无效，**不作修主点因果归因**，也不能用它判断质量升降。

### 5.3 服务两项（同窗、成熟分母）

`W = [ready+5 s, measurement_stop)`，实际 `W=154.745608 s`（`window_complete=false`，距 D 0.254392 s；`run_end` 缺失）。全程 ready→D 为 160.000000 s / 566 步；下列只报 W 内数，二者不混用。

| 指标 | 实际 W | 分子 | 分母 | 值 |
|---|---|---|---|---|
| 有效完成 iter/s | 154.745608 s | 556（W 内唯一有效完成；另有 10 步在 ready→ready+5 s 热身，0 步在 W 后） | 154.745608 s | **3.593 /s** |
| 首次有效更新 ≤1 s | 154.745608 s | 4（timely） | 168（mature，未完成也保留） | **2.381%** |

成熟分母内：late 164、uncompleted 0、末秒 receive 截尾 0、unknown receive 0。该比率以 W 内 **accepted 且成熟** 的训练帧为条件，不是接收口径：W 内共接收 RGB **2527** 条，去向为 `sync_observation_lost` 1453、`low_motion` 拒绝 687、`flush` 178、`accept_test` 41、`accept_train` 168；2527 不是本比率的分母。`sync_observation_lost` 是观测缓存逐出/对象 ID 复用的未关联记录，不能读作真实丢帧或积压。

延迟分解（W 内 accepted，n=168）：recv→accept p50 **0.145 s**（p90 0.448，max 0.943）；accept→首次选中 p50 **7.456 s**（p90 12.926，max 19.079）；accept→首次完成 p50 7.636 s（max 19.159）；recv→首次完成 p50 7.764 s（p90 13.409，max 19.221）。这些是事实分布，不预测可回收时间；未把 CPU/GPU/嵌套耗时相加。

现有代码在视图栈为空时才从 provider 重新快照（`window_size=32`），新接纳帧要等当前栈耗尽后才可能被选中；accept→first_selected 的 7.456 s 与该机制**强相关**，但本次没有记录栈刷新事件，**不是已证明的因果机制**。AUX 不在 accept→first-selected 路径上。

### 5.4 AUX 与未完成帧线索

- **AUX 身份 unknown 整步 skip：0 次**。`stage=skip` 总数为 0，`aux_depth_dropped=0`；`accept_train=175`、`selected=567` 全部没有被 AUX 门拒绝。
- `policy_reject=713`，原因全部为 `low_motion`（帧策略，不是 AUX 身份 unknown；W 内 687）。
- `optimizer_submit_cancelled=1`，原因 `stop_gate_draining`（D 前最后一次提交）。
- 成熟未完成帧：**0/168**；但 **164/168 在 W 内完成晚于 1 s**。GS-S1 旧 945/1413 skip 与 205/215 未完成只作历史，本轮没有复现同类 AUX 跳过；可观测的主要现象是 accepted 帧的完成延迟（主要是 accept→首次选中等待），不是 AUX 整步跳过。`sync_observation_lost` 不是 AUX skip，也不能据此推断 82 s 后是真实积压。未实施新策略。

### 5.5 同视图训练 PSNR 轨迹

`loss_log.csv` 的既有 10-iteration 采样中，有 11 个重复视图、23 行（`analysis/trajectory.csv`）。横轴为 **loop iteration**（`loss_log.iteration`），不是有效更新数；终点为 loop 567 / 有效更新 566，逐行没有有效更新映射，故不换算、不补采样。示例：view 3 `iter10→30: 14.896→15.590`；view 210 `400→470: 15.068→16.402`；view 199 `420→480→560: 15.791→16.120→16.216`。无可比记录不补造。

## 6. 缺失与边界

- 缺：正式固定 40（0/40）、逐图/平均 PSNR、SSIM、pooled PSNR、正式最差 5 图、正式服务门禁（`run_end` 缺失）、`terminal_fixed40/manifest.json`。
- 这些是**事实缺失**，不是 0 分；不得用 25 图诊断子集、45 个 test-split 视图或旧 14.5808 dB 代替。
- 82 s 之后 RGB 的同步结果/去向未知（`sync_observation_lost` 未关联，不能当作真实丢帧或积压）；`ingest_alive=False` 语义未解释。
- 冻结 `check_arm_watermark` 使用跨 topic 混合标量的语义缺陷未修改，交 Planner 决定；`publish_dynamic_voxels` legacy 发布路径的每迭代成本未度量；视图栈刷新机制仅强相关推断，未记录栈刷新事件。
- 本轮没有第二次训练 attempt；没有修 CUDA、没有 AUX 策略优化、没有离线续训、没有换 bag/seed/图清单/预算。
- 单次运行无法区分“修后几何”与“本次 RGB 接纳/训练水位不足”的影响；不宣布质量通过，也不作算法因果结论。

## 7. 产物

- 本报告：`docs/stage6/gs_quality_q2_report.md`。
- 目录：`output/s6/gs_quality_q2/`（`README.md` 为入口）。
- 自检：`selfcheck/selfcheck.json`、`selfcheck/cpu_tests.log`、`selfcheck/cpu_tests.exit`、`commands/test_selfcheck.cmd`。
- 运行：`commands/prepare.cmd`、`commands/run.cmd`、`logs/run.stdout.log`、`logs/run.stderr.log`、`logs/run.exit`、`logs/run.start.utc`、`logs/run.end.utc`。
- 质量命令：`commands/render_full40_offline.cmd`（正式全 40，被同一 watermark 规则拒绝，exit 1，零图）、`commands/render_partial.cmd`（诊断 25 图）；日志 `logs/render_full40_offline.*`、`logs/render_partial.*`。
- 唯一 attempt：`package/attempts/attempt_20261030T092307Z/`（commands、release plan、R3 manifest、handshake、ready、R4 ledger、stop gate、terminal snapshot、checkpoint）。
- 质量：`fixed40_partial_diagnostic/`（诊断，非终点）；`analysis/quality_service_table.csv`。
- 分析与账本：`analysis/ledger.json`（含 `gate_scalar`、`per_topic`、`rgb_window_disposition`、`latency_decomposition`、`sync_observation_lost`、`config`）、`analysis/attempt_summary.json`、`analysis/trajectory.csv`、`analysis/diagnosis.txt`、`analysis/sources.sha256`、`analysis/run_environment.txt`。
- 源码/脚本：入口自检改动 + `scripts/test_gs_q2_selfcheck.py` + `scripts/gs_q2_ledger.py`；增量见 `task.patch` 与 `task.patch.sha256`（相对开工 dirty 快照，排除旧改动）。
- 未更新 `docs/paper_evidence.md`；等待 Planner/Haiku 审查。

```text
步骤/阶段：§12.8.41 GS-Q2，修后固定40图质量基线（单次在线训练 + 同终点评测）
代码修改：scripts/gs_q1_online_quality_complete.py（入口内预算/CUDA 前置自检）、scripts/test_gs_q2_selfcheck.py（CPU fake/配置测试 12 项）、scripts/gs_q2_ledger.py（只读有效步数/服务/AUX/轨迹账本）、本报告
实验命令与输入：prepare 1 次（CPU）；run --execute 1 次（自检通过后才启动训练）；输入 140 s/11190，D=ready+160 s，C=ready+159.5 s，hard 170 s；N0/seed0/1x/window32/reset0.1/AUX skip；checkpoint 后离线全 40 命令 1 次（exit 1，零图）与 --allow-partial 诊断渲染 1 次
产物路径：output/s6/gs_quality_q2/（selfcheck、commands、logs、package/attempt、fixed40_partial_diagnostic、analysis、task.patch）
实际结果（含失败样本）：run.exit=1，train_rc=1，publisher_rc=0；handshake 11190/11190；terminal checkpoint iteration=567、41873 Gaussians；raw gate 标量 92.724785 s（cloud 驱动，RGB 接纳 82.307303 s、训练 81.904899 s）；fixed-40 watermark 138.137329 s 拒绝 → 0/40，无正式 PSNR/SSIM；总有效更新 566；W 观测 3.593 完成/s（556/154.746 s），≤1 s 2.381%（4/168，accepted 成熟条件）；AUX skip 0
验收门槛：失败（缺有效同终点固定40 checkpoint 评测；质量与服务正式口径不完整）
边界条件与剩余风险：RGB 接纳/训练水位不足固定40最晚帧；raw gate 标量为跨 topic 混合 admission；run_end 缺失使正式服务门禁不可用；25 图诊断子集与 45 个 test-split 视图不得替代终点；82 s 后 RGB 同步去向未知；publish_dynamic_voxels legacy 成本未量化；无重试、无预算/输入变更
阶段性结论：入口自检和单次 160 s 训练均真实执行并产出了同终点 checkpoint，但冻结终点有效性规则拒绝了固定40评测；本轮不构成正式质量基线
建议下一步：等待 Haiku 审查；若继续，应先由用户/Planner 决定是否针对本轮 RGB 接纳/训练水位与完成延迟做配对实验，不沿用本轮无效终点
论文证据更新：无
```
