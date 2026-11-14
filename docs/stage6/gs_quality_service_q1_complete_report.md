# GS-Q1-R：160 s 同终点完整质量证据（单次运行失败停止）

日期：2026-10-30。对象：`plan.md` §12.8.36 运行单。输入为 Dynamic01 原前缀，N0、seed 0、1×、window 32、reset cap 0.1、AUX unknown=skip，D5 与 GS/FAST-LIVO2 清理关闭。本报告只交付事实，**不宣布审查通过**，不改 `plan.md`、`review.md`、旧报告/审查或旧 attempt。

## 1. 运行单执行事实

| 项 | 值 |
|---|---|
| 输出根 | `output/s6/gs_quality_service_q1_complete/`（新目录） |
| 实际在线运行 | **1 次**（`attempt_20261030T014400Z`），无重试 |
| 输入窗口（返修后定义） | 保持 GS-Q1 的 `target_progress=140 s`，按发布选择规则为 **11190** 条；整 bag 为 11718 条，另 528 条在 140 s 外 |
| 训练预算（返修后定义） | 独立于输入：`D = ready + 160.000 s`，`g = 0.500 s`，`C = ready + 159.500 s` |
| 失败 attempt 的实际参数 | publisher `--target-progress 160.0`（因此当时选择全 bag 11718）；release plan 丢失显式 offset，`D = ready + 159.869256735 s`，`C = ready + 159.369256735 s`（见 §4） |
| 硬上限 | `ready + 170.0 s` |
| 输入 | `output/s6_iso/derived_w1.bag`，sha256 `e2934eac…a7f1`，11718 条记录 |
| 固定 40 | 40 相机，`frozen_test40.json` sha256 `38b4a1ae…5ab4`，identity list `be3dda86…4cb5`，max progress 138.137329 s |
| identity split | `identity_split.json` sha256 `8b1e0ed6…896f` |
| 结果 | `run.exit=1`，`train_rc=1`，`publisher_rc=-15`，`status=train_failed` |

**范围说明。** 失败 attempt 把 publisher target 从 140 改到 160，等于把 140 s 之外、进度 140.009371–146.516043 s 的 index 11190–11717 共 528 条也纳入发布；这不是“原输入不变”。返修按用户口径改回：输入仍为 140 s 窗口 **11190** 条，训练预算单独设为 `ready+160 s`，二者不再绑定。11190 + 528 = 11718，可逐索引对账。

prepare 与 CPU 自检通过：失败 attempt 的 prepared package 曾记录 `target_progress_sec=160.0`、`deadline_offset_sec=160.0`、`hard_limit_sec=170.0`；`selfcheck/deadline_bind_check.txt` 记录 legacy `139869257000 ns`、显式 `D=160000000000 ns`、显式 `C=159500000000 ns`、flow `D=160000000000 ns`。这些只证明 CPU 侧的契约可表达，**不证明在线运行执行了该契约**；本次没有 `ready`，所有 D/C 数值都只是配置推导，未经运行验证。

## 2. 单次运行记录

- attempt：`online_run/package/attempts/attempt_20261030T014400Z/`（2026-10-30T01:44:00Z 起，01:44:06Z 写入失败结果）。
- 实际 argv：`attempts/.../commands.json`。train 端包含 `--tmr_r4_dir`、`--tmr_handshake_dir`、`--tmr_submit_ledger`、`--tmr_stop_gate`、`--tmr_stop_margin_sec 0.500000000`、`--tmr_terminal_eval_manifest`、`--tmr_terminal_checkpoint_dir`；publisher 端 `--target-progress 160.0 --hard-limit 170.0`。完整清单以该文件为准，不在报告中复述全部路径。
- 退出：`online_run/logs/run.exit` = `1`；`run_result.json` 记录 `ok=false`、`first_failure_stops=true`、`no_retry=true`、`optimization_sec_per_arm=160.0`、`publisher_grace_sec=10.0`、`polls=80`。
- 握手：失败 attempt 的 runner 用整 bag **11718** 作为期望（旧口径）；实际 `missing handshake_report.json`。按 140 s 窗口的正确期望是 **11190**。train 先退出，publisher 在宽限后被终止（`-15`），因此没有发布计数、没有水位校验、没有 ledger、没有 stop-gate 事件（`stop_gate.jsonl` 为 0 行）。
- 产物：无 `terminal_checkpoint`，无 `terminal_fixed40`，无 40 图 PSNR/SSIM，无最差 5 图。对 `output/s6/gs_quality_service_q1_complete` 搜索 `*.pth`、`point_cloud`、`handshake_report`、`terminal_fixed40` 均无结果。

## 3. 失败定位

`online_run/logs/run.stdout.log`：

```text
File "/home/zcyf/Project/2d-gaussian-splatting/train_slam.py", line 6685, in <module>
  training(
File "/home/zcyf/Project/2d-gaussian-splatting/train_slam.py", line 3416, in training
  r3_background = torch.tensor([1., 1., 1.] if dataset.white_background else [0., 0., 0.], device='cuda')
RuntimeError: CUDA error: CUDA-capable device(s) is/are busy or unavailable
```

失败发生在 `Output folder` 打印之后、任何优化步之前，即 `ready` 握手之前。事后环境探针（`analysis/run_environment.txt`，非重试）显示：

- `nvidia-smi`：RTX 3060 Laptop，6144 MiB 中已用 2659 MiB，空闲 3254 MiB；
- 外部进程 pid 317318 使用 1674 MiB，`/home/zcyf/anaconda3/envs/gs_env/bin/python`，**不是本任务启动**；
- `torch.cuda.is_available() == False`，`device_count == 1`，`CUDA unknown error`。

这与“设备被占用/驱动或上下文不可用”一致，但本报告不把根因归给外部进程，也不归给本轮代码改动：失败点是脚本中第一个 `device='cuda'` 张量，且事后探针同样不可用。

## 4. 预算契约缺陷（独立于 CUDA 失败）

prepare 生成的 `runs/ctl_s0/release_plan.json` 正确带有：

```json
"deadline_offset_sec": 160.0,
"deadline_definition": "ready + deadline_offset_sec (explicit 160 s budget)"
```

但 `pf1_handshake.py` 在 attempt 内重新生成了 `attempts/.../ctl_s0/release_plan.json`，字段变为：

```json
"deadline_definition": "ready + (target_progress_sec - first_remaining_progress_sec)/rate",
"first_remaining_progress_sec": 0.13074326515197754,
"target_progress_sec": 160.0
```

且不含 `deadline_offset_sec`。按该 plan，训练端会退回旧公式：

- `D_attempt = ready + (160 − 0.13074326515197754) = ready + 159.869256735 s`
- `C_attempt = D_attempt − 0.500 = ready + 159.369256735 s`
- 相对批准的 160 s / 159.5 s，`D` 与 `C` **各早 0.130743265 s（130743265 ns）**。前版报告写的“停点早 0.631 s”是错的：0.631 把 0.5 s 停止裕量重复加了一次。

因此本 attempt **即使训练正常启动，也没有执行批准运行单的 160 s / 159.5 s 预算**。原因在 publisher 侧生成 plan 的路径没有传入显式 offset，而 train 侧新增的读取逻辑只有在字段存在时才生效。以上均为 **配置推导**：本次没有 `ready`，没有实际绑定或停点，不能称为已运行验证。

返修（revision1，仅 CPU）已把显式 offset 接入 publisher 的真实参数解析与 `write_release_plan`，并把输入 target 改回 140；CPU 检查在 attempt 级别的真实重写路径上验证 offset 仍为 160，`R3Probe`/`FlowLedger` 绑定 `D=ready+160.000000 s`，`StopGate` 绑定 `C=ready+159.500000 s`。这仍只是 CPU 推导，**没有**产生任何在线读数。

## 5. 质量与服务表（全部 N/A）

完整机器可读表见 `output/s6/gs_quality_service_q1_complete/analysis/quality_service_table.csv`；每行都带 `status=missing` 与原因。摘要：

| 类别 | 指标 | 值 |
|---|---|---|
| 终点 | 有效终点 / 完成迭代 / 优化秒数 / Gaussian 数 / epoch | 0 / N/A / N/A / N/A / N/A |
| 质量 | 固定 40 有效图 | 0/40 |
| 质量 | PSNR mean / median / pooled / min / max | N/A |
| 质量 | SSIM mean / median / min / max | N/A |
| 质量 | 最差 5 图 | 未生成 |
| 服务 | `W` 内有效完成 / 秒 | N/A |
| 服务 | 首次有效更新 ≤1 s | N/A |
| 服务 | 成熟 train occurrence / 分母 | N/A |
| 握手 | 11190 条窗口发布与水位校验 | 未执行（失败 attempt 的旧工具按整 bag 11718 期望） |

这些 N/A 是**事实缺失**，不是 0 分，也不能与旧 GS-Q1 的 14.5808 dB 或服务读数比较或合并。`analysis/worst5_initial_labels.csv` 仅保留一条 N/A 占位，没有伪造排序或初标。

失败 attempt 的 prepare 元数据遗留 `run_control.total_optimization_sec=640.0`、`comparison.seeds_required=[0,1]`（多 arm 默认值，实际只跑 `ctl_s0`）。该字段已保留为失败事实；revision1 的新 prepare 改为单 arm：`total_optimization_sec=160.0`、`seeds_required=[0]`、`targets_sec=[140.0]`，见 `revision1/package/prepare.json`。

## 6. 冻结输入与关联

| 对象 | sha256 |
|---|---|
| `output/s6_iso/derived_w1.bag` | `e2934eac…a7f1` |
| `fixed40_eval_manifest.json` | `eb9b196a…d6e1` |
| `frozen_test40.json` | `38b4a1ae…5ab4` |
| `identity_split.json` | `8b1e0ed6…896f` |
| `train_slam.py`（运行版本） | `a93543c3…39fe`（返修未改） |
| `scripts/gs_q1_online_quality_complete.py`（返修后） | 见 `revision1/fix.patch` 与 `task.patch` |

完整清单与 attempt 证据哈希见 `analysis/sources.sha256`。冻结输入的哈希与 GS-Q1 一致，说明本轮没有换 bag、换 40 清单或换 identity。**但“模型—指标—5 图—同一终点”的关联无法建立**：没有模型，也没有指标和图。

输入窗口按 140 s 选择规则为 11190 条（prefix 0–7 + remaining 中进度 ≤140 s 的记录）；整 bag 为 11718 条，index 11190–11717 的 528 条进度为 140.009371–146.516043 s，在窗外。返修后预期握手数因此是 11190，而非整 bag 11718。窗口推导见 `revision1/cpu_contract_check.txt`；旧 GS-Q1 的 11190/11190 完整窗口也与此一致。

## 7. 判断与剩余风险

**已确认。** 唯一一次运行在 CUDA 初始化阶段失败；没有 `ready`、检查点或任何质量/服务读数。失败后按要求停止，未重试或补跑。

**未确认/无结论。** 160 s 同终点质量、SSIM、最差 5 图、动态残影等全部无结论；不能评价增加 20 s 预算是否改善地图水位；不能把本轮失败解释为配置或算法问题。D/C 的 160/159.5 s 只经过 CPU 配置推导，未经在线运行验证。

**已定位并返修（仅 CPU）。** publisher 覆盖 release plan 导致显式 160 s offset 丢失；修复前 `D`/`C` 各早 **0.130743265 s**（前版 0.631 s 的说法已更正）。revision1 已把 offset 接入真实 publisher 参数与 writer，并在 attempt 级重写路径上验证 `D=160.000000 s`、`C=159.500000 s`；输入保持 140 s/11190。该修复不等于质量补齐，也没有解除 CUDA 阻塞。

**风险。**
1. CUDA 设备可用性：失败前已用 2659 MiB，外部进程 1674 MiB；下次执行前需确认设备可创建上下文，且不把该外部进程当作本任务产物。
2. 失败 attempt 的 prepare 元数据仍保留 640 s / seeds [0,1] 作为历史事实；revision1 已改为单 arm 160 s / seed0，但旧文件未回写，阅读时需区分。
3. 本轮未产生 checkpoint，无法复核固定 40 的相机—位姿—渲染链路是否在 160 s 终点仍成立。

## 8. 产物与边界

- 本报告：`docs/stage6/gs_quality_service_q1_complete_report.md`。
- 目录入口：`output/s6/gs_quality_service_q1_complete/README.md`。
- 结构化失败：`analysis/failed_attempt.json`；质量/服务表：`analysis/quality_service_table.csv`；最差 5 占位：`analysis/worst5_initial_labels.csv`；来源哈希：`analysis/sources.sha256`。
- 实际 argv/日志/退出：`online_run/package/attempts/attempt_20261030T014400Z/commands.json`、`online_run/logs/run.stdout.log`、`online_run/logs/run.exit`。
- 冻结关联：`online_run/package/prepare.json`（含 40 相机与整 bag 11718 条记录）、上述哈希表；返修窗口证据见 `revision1/package/prepare.json` 与 `revision1/cpu_contract_check.txt`。
- 任务增量：`output/s6/gs_quality_service_q1_complete/task.patch` 与 `task.patch.sha256`，含返修后的 `utils/tmr_handshake.py`、`scripts/pf1_handshake.py`、`scripts/tm_budget_runner.py`、`scripts/tm_kf_e_runner.py`、`scripts/tm_n5_runner.py`、`scripts/gs_q1_online_quality_complete.py`、本报告与 revision1 证据；首次交付 patch 另存 `revision1/first_task.patch`。不含开工前脏树。
- 边界：无检查点、无 40 图、无最差 5 图、无握手/水位、无 160 s 实际执行；结论只覆盖“本次单次运行失败”及返修后的 CPU 配置推导，不外推到质量或算法上限。交 Haiku 5.5 审查；Coder 不自行判定通过。

```text
步骤/阶段：§12.8.36 GS-Q1-R，单次 160 s 在线端点补齐 + 同轮 CPU 返修
代码修改：train_slam.py / utils/tmr_boundary.py / utils/tmr_flow.py 可选 deadline_offset_sec；utils/tmr_handshake.py writer 可选 offset 与共享选择规则；pf1_handshake.py 真实 CLI/解析/writer；budget/kf_e/n5 runner 窗口期望与单 arm 元数据；complete 入口解耦 140 输入与 160 预算
实验命令与输入：首次 run --execute 一次（失败）；返修仅 CPU：prepare 写入 revision1/package，运行 revision1/cpu_contract_check.py；输入 140 s/11190，固定 40、seed0、1x、window32、reset 0.1、AUX skip 不变
产物路径：output/s6/gs_quality_service_q1_complete/（online_run、revision1、analysis、task.patch）
实际结果（含失败样本）：run.exit=1，train_rc=1，publisher_rc=-15；CUDA busy/unavailable 于 train_slam.py:3416；无 ready、无检查点、无 40 图、无最差 5 图；CPU 返修 24 项检查通过
验收门槛：失败（未取得同一合法终点的模型/指标/图）
边界条件与剩余风险：CUDA 仍为运行阻塞；D/C 仅为配置推导；旧 attempt 的 160 输入/无 offset 事实保留不回写
阶段性结论：本次补齐未完成，无质量结论；无重试，未运行验证
建议下一步：无新实验建议；等待用户与 Planner 决定是否授权运行
论文证据更新：无（未取得可用于论文的同终点质量证据）
```
