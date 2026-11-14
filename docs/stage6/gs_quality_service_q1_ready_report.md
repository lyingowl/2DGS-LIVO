# GS-Q1-R2：CUDA 预检通过后的单次质量补齐（运行失败停机）

日期：2026-10-30。对象：`plan.md` §12.8.37。本报告只交付事实，**不宣布独立审查通过**；不改 `plan.md`、`review.md`、旧报告/审查或旧 attempt。新输出根为 `output/s6/gs_quality_service_q1_ready/`。

## 1. 预检（唯一一次）

在与训练相同的解释器与 ROS/CUDA 环境中执行一次最小 CUDA 张量创建与同步，随后才启动训练：

| 项 | 值 |
|---|---|
| 解释器 | `/home/zcyf/anaconda3/envs/gs_env/bin/python` |
| ROS | `source /opt/ros/noetic/setup.bash` |
| 操作 | `torch.zeros(1, device='cuda')` + `torch.cuda.synchronize()` |
| 返回码 | `0` |
| torch / CUDA | `2.7.1+cu118` / `11.8`，`is_available=True` |
| 设备 | `cuda:0`，同步成功 |
| 环境变量（allowlist） | `CUDA_HOME=/usr/local/cuda-11.8`；`ROS_DISTRO=noetic`；`CUDA_VISIBLE_DEVICES` 未设置 |
| 证据 | `output/s6/gs_quality_service_q1_ready/preflight/preflight.log` |

**预检通过。** 该结果不保证后续训练成功。

## 2. 真实训练是否发生、次数

| 项 | 值 |
|---|---|
| 在线运行次数 | **1 次**（`attempt_20261030T024149Z`），无重试、无补臂、无延时 |
| 运行入口 | `scripts/gs_q1_online_quality_complete.py run --package output/s6/gs_quality_service_q1_ready/package --execute` |
| 输入 | `target_progress=140 s` 原窗口，**预期发布 11190 条**；整 bag 为 11718 条 |
| 训练预算 | `D=ready+160.0 s`，`C=ready+159.5 s`（0.5 s 停止裕量） |
| 结果 | `run.exit=1`，`train_rc=1`，`publisher_rc=-15`，`status=train_failed` |
| 起止（UTC） | `2026-10-30T02:41:48Z` → `2026-10-30T02:41:54Z` |
| 固定配置 | seed0、1×、window32、reset cap 0.1、AUX unknown=skip、priority N=0；D5 与 GS/FAST-LIVO2 清理关闭 |

train 进程已启动并打印 `Output folder`，但在 `ready` 与任何优化步之前退出：

```text
File "/home/zcyf/Project/2d-gaussian-splatting/train_slam.py", line 3421, in training
  raise ValueError('R4 requires R3 wall_budget_sec=150; refusing incompatible budget')
ValueError: R4 requires R3 wall_budget_sec=150; refusing incompatible budget
```

CUDA 张量创建在紧邻的 `train_slam.py:3416` **已成功**；失败是预算接线不一致，不是本轮 CUDA 预检失败。

## 3. 失败定位与预算接线

- attempt 级 `ctl_s0/release_plan.json` 已保留：`target_progress_sec=140.0`、`deadline_offset_sec=160.0`、`deadline_definition="ready + deadline_offset_sec (explicit budget)"`、`hard_limit_sec=170.0`。说明 publisher 覆盖后 160 s 字段**没有丢失**，输入仍是 140 s/11190。
- 但 `ctl_s0/r3_manifest.json` 的 `wall_budget_sec=170.0`。`scripts/tm_n5_runner.py:146` 用 `base.HARD_LIMIT_SEC` 生成该字段；本轮 `scripts/gs_q1_online_quality_complete.py` 把 `base.HARD_LIMIT_SEC` 设为 170。`train_slam.py:3420-3421` 在 R4 flow 启用时要求该值恰为 150（旧 GS-Q1 的 hard limit 为 150，因此当时通过）。
- 这是本次单次运行的实际停点；没有 `ready`，因此 `D=ready+160 s` / `C=ready+159.5 s` **只完成了 attempt 级配置写入，未在运行中生效**。

## 4. 质量与服务指标（全部 N/A）

机器可读表：`output/s6/gs_quality_service_q1_ready/analysis/quality_service_table.csv`，每行均带 `status=missing` 与原因。

| 类别 | 指标 | 值 |
|---|---|---|
| 终点 | 有效终点 / 完成迭代 / 优化秒数 / Gaussian 数 / epoch | N/A |
| 质量 | 固定 40 有效图 | N/A（未生成任何图） |
| 质量 | PSNR mean / median / pooled / min / max | N/A |
| 质量 | SSIM mean / median / min / max | N/A |
| 质量 | 逐图指标 | N/A |
| 最差 5 | GT/渲染对照与初标 | 未生成 |
| 服务 | `W` 内验证有效完成数 / `W` 实际秒数 | N/A（无 `ready`、无窗口） |
| 服务 | 原 R4 成熟 train occurrence 首次有效更新 ≤1 s 数 / 成熟总数 | N/A（无分子、无分母） |
| 握手 | 11190 条窗口发布与水位校验 | N/A；`handshake_report.json` 缺失，`bag_provenance.jsonl` 0 行 |

这些 N/A 是**事实缺失**，不是 0 分，也不与旧 GS-Q1 的 14.5808 dB 或服务读数拼接比较。没有 checkpoint、`terminal_fixed40` 或 `measurements.csv`；`analysis/worst5_initial_labels.csv` 仅保留 N/A 占位，没有伪造排序或视觉初标。

**5 图类型/路径：** 未生成。没有同终点 GT/渲染图，因此没有“模糊/缺块/漂浮/动态残影”初标，路径为 N/A。

## 5. 冻结输入与关联

| 对象 | sha256 |
|---|---|
| `output/s6_iso/derived_w1.bag` | `e2934eac…a7f1` |
| `frozen_test40.json` | `38b4a1ae…5ab4`（40 项，identity list `be3dda86…4cb5`） |
| `identity_split.json` | `8b1e0ed6…896f` |
| `fixed40_eval_manifest.json` | `eb9b196a…d6e1` |
| `scripts/gs_q1_online_quality_complete.py` | `7a7d5519…5380` |
| `train_slam.py`（运行版本） | `a93543c3…39fe` |

完整清单见 `analysis/sources.sha256`。冻结输入哈希与 GS-Q1 一致，未换 bag、40 清单或 identity。由于没有模型和指标，“模型—指标—5 图—同一终点”的关联无法建立。

## 6. 判断与限制

**已确认。** 预检成功且只执行一次；随后唯一一次在线运行在 `ready` 前因 R3/R4 预算守卫不一致停止，未产生训练步、checkpoint、40 图或服务读数。失败后按规则停止，未重试、未改清单、未补臂、未处理其他 GPU 进程。

**未确认/无结论。** 160 s 同终点质量、SSIM、最差 5 图、动态残影、两项服务分母全部无结论；不能把本次失败解释为 CUDA 或算法问题，也不能评价增加 20 s 预算的收益。160 s/159.5 s 只有 attempt 级配置证据，未经运行验证。

**限制。**
1. R3 manifest 的 `wall_budget_sec` 与 R4 入口硬编码 150 s 守卫不兼容；本轮按单次失败规则未修复、未重跑。
2. 没有 `ready`，服务窗口不存在；不得用 selected/submit 或旧 GS-Q1 数据替代。
3. 失败 attempt 原样保留；旧 `gs_quality_service_q1_complete` 目录未被回写。

## 7. 产物

- 本报告：`docs/stage6/gs_quality_service_q1_ready_report.md`。
- 目录入口：`output/s6/gs_quality_service_q1_ready/README.md`。
- 预检：`preflight/preflight.log`、`preflight/input_window.json`。
- 运行：`logs/run.stdout.log`、`logs/run.stderr.log`、`logs/run.exit`；`package/attempts/attempt_20261030T024149Z/`。
- 分析：`analysis/failed_attempt.json`、`analysis/quality_service_table.csv`、`analysis/worst5_initial_labels.csv`、`analysis/diagnosis.txt`、`analysis/sources.sha256`。
- 基线：`baseline/`（开工副本与哈希）；任务增量：`task.patch`、`task.patch.sha256`。
- 论文证据：`docs/paper_evidence.md` §17 追加一条本轮失败事实，未覆盖旧数据。

```text
步骤/阶段：§12.8.37 GS-Q1-R2，单次 CUDA 预检 + 条件性单次质量补齐
代码修改：无生产代码修改；未改已审入口，仅新增本报告与论文证据一条
实验命令与输入：预检 1 次（gs_env + ROS noetic，cuda tensor + synchronize，rc=0）；在线运行 1 次（140 s/11190，D=ready+160 s，C=ready+159.5 s，seed0/1x/window32/reset0.1/AUX skip/D5 与清理关闭）
产物路径：output/s6/gs_quality_service_q1_ready/（预检、package/attempt、日志、analysis、baseline、task.patch）
实际结果（含失败样本）：train_rc=1、publisher_rc=-15；train_slam.py:3421 预算守卫停止；无 ready、无 checkpoint、无 40 图、无服务读数
验收门槛：失败（未取得同一合法终点的模型/指标/图）
边界条件与剩余风险：R3 wall_budget_sec=170 与 R4 硬编码 150 不兼容；160/159.5 s 未经运行验证；无重试
阶段性结论：预检通过，单次真实训练已启动但在 ready 前停止，质量与服务全部 N/A
建议下一步：等待用户/Planner 决定是否授权修复预算守卫后的新运行
论文证据更新：新增（仅失败事实与接线定位，无质量结论）
```

## 8. 同轮 CPU 返修（revision1，未实跑）

针对 §3 的 R3 wall 预算与 R4 守卫不一致，按复核最小方案做 CPU-only 修复：

- `scripts/tm_n5_runner.py`：无显式 offset 时保持旧 `base.HARD_LIMIT_SEC`（默认 150）且不写字段；有显式 `deadline_offset_sec` 时校验有限正数，manifest 写入该字段且 `wall_budget_sec` 取同一显式值。
- `utils/tmr_boundary.py`：新增 CPU 可调用 `expected_r3_wall_budget_sec(config)`（显式值优先、缺省 150、坏值拒绝），`bind_r4_ready` 使用该 helper。
- `train_slam.py`：R4 startup 守卫使用同一 helper，删除固定 150 的硬编码比较；错配仍拒绝。
- `scripts/test_tmr_r4.py`：保留旧 150 接受/140 拒绝，新增显式 160 接受、160/170 拒绝、假时钟 poll（ready+150 不冻结、ready+160 结束）与坏字段拒绝。

**真实 CPU prepare（隔离包）：** `output/s6/gs_quality_service_q1_ready/revision1/package/`

| 文件 | 字段 | 值 |
|---|---|---|
| `runs/ctl_s0/release_plan.json` | target / deadline_offset / hard_limit | 140.0 / 160.0 / 170.0 |
| `runs/ctl_s0/r3_manifest.json` | target / checkpoint_targets | 140.0 / `[140.0]` |
| `runs/ctl_s0/r3_manifest.json` | deadline_offset / **wall_budget** | 160.0 / **160.0** |
| `prepare.json` | input window | **11190**（整 bag 11718，窗外 528） |

旧路径（无显式字段）直接调用生产 `build_r3_manifest` 得到 `wall_budget_sec=150.0`，且无 `deadline_offset_sec`。**CPU 断言：** 3 项 unittest 全部通过（0 failure / 0 error）。StopGate `MARGIN_SEC=0.5` 未改，`C=ready+159.5 s` 语义保持。

**边界：** 本次没有 CUDA/GPU 探测、ROS、bag 回放、渲染或训练；修复未在线实跑，**质量与服务仍 N/A**。旧 failed attempt、预检 log、旧包均未回写。
