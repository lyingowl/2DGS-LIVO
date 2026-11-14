# GS-B1：单独限制 train 准入率验证更新预算

**范围。** 本报告执行 plan.md §12.8.50。只新增一个可选 train 准入间隔接点（默认 0），使用 S4 R4-on、lockfree off、exact on 的生产配置做一次在线运行；运行结束后用同一 checkpoint 离线评测 fixed-40 与 Q4 清单 `source_progress_sec∈[105,140)` 的冻结末段 train 集合。未执行拓扑/曝光分支，未改生产配置中的 LiDAR/normal/densify/merge 日程，未加 freeze_topology/禁 depth/改 SH/学习率。未写 plan/review/paper_evidence，未 commit/push。

## 1. 实现与 CPU 检查

### 1.1 单接点

- 新增 `--train_accept_min_interval_sec`，默认 **0.0**，保持原行为。
- 新增纯函数 `scene/train_rate_limit.py:train_accept_rate_decision(source_ts,last_accept_source_ts,min_interval_sec)`。
- `CameraProvider` 在帧已通过原 identity split、pose/outlier/low-motion 规则、且 `is_test_frame == False` 后调用门控；门控读取 RGB 源时间 **`kf['header_ts']`**，不回退 host time。
- 只有真正 `_append_accepted_camera` 返回后才推进 `_last_train_accept_source_ts`；test、原规则拒绝、无效/逆序源时间均不推进限频水位。
- 拒绝走既有 `policy_reject` 出口，`reason='rate_limit'`，R4 payload 只加 `rate_limit_cause`（`too_soon`/`invalid_source_time`/`source_time_regression`）；未新增账本 schema/事件类型。实现还有 `invalid_last_accept` 分支，正常状态不可达，本轮未触发，报告的原因枚举不把它当作运行原因。`pair_live` decision 记录 md5、`source_ts`、`last_accept_source_ts`、`min_interval_sec`，`frame_identity_probe` 记录 `rate_limit` drop。
- 实际配置通过 `vars(slam_args)` 写入 `model/slam_cfg.json`。

### 1.2 CPU 检查

`analysis/cpu_check.json` 覆盖并通过：

- 默认 0：缺失/逆序源时间也保持旧接受行为；
- 间隔恰边界接受、边界内拒绝；
- test 不消耗、原 policy reject 不消耗；
- 源时间 `None/NaN/0/负` → `invalid_source_time`，逆序 → `source_time_regression`，均不回退 host time；
- 决策函数不接受 uid/md5，身份不由限频改变；
- 静态检查：门控在 `_append_accepted_camera` 前、水位更新在 append 后、只对 `not is_test_frame` 生效；
- fixed-40 manifest sha256 `eb9b196a…d8d6e1`、Q4 manifest sha256 `73894d61…f223b9` 未变。

`analysis/eval_freeze.stdout.log`：冻结 fixed-40 **40** 张、Q4 last-train **98** 张（先冻结，后运行；不按本轮 accept 换图）。

## 2. 在线运行

- 唯一在线 attempt：`output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/`，run id `b1_s0`。publisher/train rc=0，handshake `complete` **11,190/11,190**，release 11,190；首次运行成功，**没有在线重试**。
- 实际 argv 以 S4 attempt-level `commands.json` 为源，仅重写路径、加 `--train_accept_min_interval_sec 1.4285714286` 和启动用 `--ready-timeout 120`/`--subscriber-timeout 60`；R4 on（`--tmr_r4_dir`），lockfree off（无 `--lockfree_dedup`），exact on，vectorized off；无 D3 的 `--tmr_stop_gate_r3_only`/`--tmr_provider_priority_without_r4`。实际命令见 `attempts/.../actual_commands.txt`。
- 预算：140 s 输入、ready+160 s、hard 170 s、margin 0.5 s。ready 由 publisher 正常释放；W 用 S4 同一窗口/effective 定义。
- 实际配置：seed0、window32、priority_n1、AUX skip、reset cap 0.1、size prune 3000、merge_every 5、LiDAR early/late 0.1/0.05、normal 0.05、dist 0、publish_dynamic_voxels false、D5/动态清理 off、P1 `config/pinhole_m3dgr.yaml`（renderer fx≈303.899）。`min_interval` 实际值 **1.4285714286**。
- GPU：terminal iteration **2,088**，**144,202 GS**（运行中最大 159,687）；terminal checkpoint sha256 `0db1e7d0…c699b7f`。R4 `resources` 155 次：PyTorch CUDA peak allocated max **565.1 MB**、reserved max **1,591.7 MB**、RSS max **1,976.6 MB**；whole-card 1 Hz sampled peak max **3,171.4 MB**（采样下界，不是真实设备峰值）。

## 3. 限频是否生效

### 3.1 接纳/拒绝

| 项 | GS-B1 | S4 基线 |
|---|---:|---:|
| rgb_received | 2,797 | 2,797 |
| accept_train | **82** | 394 |
| accept_test | **236** | 77 |
| policy_reject | 2,422 | 2,302 |
| — low_motion | 1,611 | 2,302 |
| — rate_limit | **811** | 0 |
| skip（no_parameter_change） | 15 | 18 |
| optimizer_completed | 2,073 | 2,340 |

- rate_limit 811 次全部为 `too_soon`；本轮没有 `invalid_source_time` 或 `source_time_regression`（CPU 检查覆盖这两类）。
- 接纳 train 源时间覆盖 **0.704–138.831 s**；rate_limit 拒绝覆盖 **0.925–139.708 s**。
- 相邻接纳 train 的源时间间隔：min **1.428695 s**、p10 1.4798、median 1.6022、mean 1.7053、max 2.8919 s；**0 次低于 1.4285714286 s**。
- rate gating 证据示例（`analysis/rate_limit_evidence.json`）：source_ts 1,732,437,230.668、last_accept 1,732,437,230.447、cause `too_soon`；身份由 `camera_image_md5` + source_ts 记录，不用 run-local uid 关联。
- 236 个 accepted test 全部在冻结 test 域；相对 S4 丢失 14 个旧 test 身份（B1 全为 low_motion），新增 173 个（170 个在 S4 为 low_motion，3 个 not seen）；split 未改，fixed-40 无 eval 图进入训练。test 236 vs 77 是 motion-anchor 中介/实际接纳集合变化，不是 split 改变或计数 bug。

### 3.2 每帧尝试/有效更新（R4 receipt 关联）

以 82 个实际 `accept_train` occurrence 为分母，按 `occurrence_id` 关联 `selected` 和唯一有效 `optimizer_completed`：

| 分布 | GS-B1 尝试 | GS-B1 有效更新 | S4 尝试 | S4 有效更新 |
|---|---:|---:|---:|---:|
| n | 82 | 82 | 394 | 394 |
| min | 6 | **5** | 3 | 3 |
| p10 | 9.1 | **9.1** | 4 | 4 |
| median | **23** | **23** | 6 | 5.5 |
| mean | **25.46** | **25.28** | 5.99 | 5.94 |
| max | 106 | 106 | 14 | 14 |
| ≥20 | 54/82（65.85%） | **53/82（64.63%）** | 0/394 | 0/394 |

所以 0.7 帧/s 的初值把每帧有效更新中位从 5.5 推到 23、均值从 5.94 推到 25.28；但只有 **64.6%** 的接纳 frame 达到 ≥20，**不是所有帧都 ≥20**。

105–140 s 的 **19** 个接纳 train 单独看：mean **10.58**、median **10**、min 5、max 16、**0/19 ≥20**；末两帧为 5–6。总体 mean 25.28 不能代表末段，也不能宣称每帧都到 20。

## 4. 服务窗口与吞吐

严格复用 S4 `_service_gate_95` 与 effective 定义（unique `step_token`、`completion_evidence=cuda_event_synchronize`、`finite_loss=true`、`effective_gradient=true`）：

| 项 | GS-B1 | S4 基线 |
|---|---:|---:|
| W | **154.6027 s** | 154.6268 s |
| W 内有效完成 | **1,996** | 2,270 |
| 有效 iter/s | **12.9105** | 14.6805 |
| 总有效完成 | 2,073 | 2,340 |
| 接收→首更≤1 s | **77/79 = 97.47%** | 374/376 = 99.47% |
| 成熟分母 | 79 | 376 |
| 末秒按 receive 排除 | 0 | 0 |
| mature-uncompleted | 0 | 0 |
| unknown receive | 0 | 0 |

- GS-B1 的 `accept_train` 总 82、W 内 79（3 帧在 W 前）；first-update 分母 79，不把 W 外的 3 帧混入。
- 所有接收/拒绝分母已分开列在 §3.1；没有通过减少分母把服务比例做大。
- GS 有效吞吐下降：有效 receipt 口径 **12.91 vs 14.68**（Δ−1.77 / −12.1%）；地图 **144,202 vs 68,476 GS**；本轮实际接纳集合变化（test 236 vs 77）。这是单接点配置对照的观测总效果，每帧更新、地图规模、test/low-motion 接纳是中介，不是另外改动的参数；不能把质量收益单独归因于每帧更新预算这一条机制。未测 ATE、前端 p95、与 GT 对齐的地图覆盖，不能据此判断前端或地图覆盖。

## 5. 终点质量

同一 checkpoint 离线渲染；Q4 像素/指标公式、P1 内参、冻结身份。逐图见 `endpoint_eval/per_image.csv`，列包含 `q4_uid`、`image_md5`、`source_time`、`source_progress_sec`、`run_decision`、`run_reason`、`run_frame_uid`、`run_accepted`；身份 join 只用 md5+source_time，run-local uid 不作跨 run 关联。

### 5.1 fixed-40

| 指标 | GS-B1 | Q4/S4 基线 | 配对差 |
|---|---:|---:|---:|
| PSNR mean | **16.506** | 14.592 | **+1.913** |
| PSNR median | **16.590** | 13.872 | **+1.991** |
| PSNR p10 | 13.852 | 12.481 | −0.821 |
| PSNR min / max | 12.669 / 20.149 | 10.797 / 21.559 | min −3.172 / max +6.560 |
| SSIM mean | 0.5659 | 0.5429 | **+0.0230** |
| 改善/下降 | — | — | **29 / 11** |

GS-B1/Q4 两列分别是各自逐图分布的统计量；第三列是逐图配对 Δ 的同名统计量（mean/median/p10/min/max），不是左右两列同名分位数相减。

### 5.2 冻结末段 train（Q4 [105,140)，98 帧）

| 指标 | GS-B1 | Q4/S4 基线 | 配对差 |
|---|---:|---:|---:|
| PSNR mean | **16.199** | 15.222 | **+0.977** |
| PSNR median | **15.940** | 13.908 | **+1.197** |
| PSNR p10 | 13.663 | 12.630 | −2.646 |
| PSNR min / max | 11.990 / 22.220 | 10.689 / 22.782 | min −6.063 / max +8.347 |
| SSIM mean | 0.5467 | 0.5402 | +0.0065 |
| 改善/下降 | — | — | **67 / 31** |

GS-B1/Q4 两列分别是各自逐图分布的统计量；第三列是逐图配对 Δ 的同名统计量（mean/median/p10/min/max），不是左右两列同名分位数相减。

按源进度分层：

| 段 | n | GS-B1 mean | Q4 mean | Δmean | 改善/下降 |
|---|---:|---:|---:|---:|---:|
| 105–115 s | 21 | 17.217 | 13.305* | **+3.912** | 21 / 0 |
| 115–125 s | 34 | 15.324 | 13.382* | **+1.942** | 31 / 3 |
| 125–140 s | 43 | 16.394 | 17.613* | **−1.219** | 15 / 28 |

\*为对应 Q4 逐图均值；三段 Q4 均值由同一冻结 manifest 的逐图基线汇总。125–140 s 的 −1.219 dB 与末端更新截断、该段多为未接纳帧混杂，不能读成“每帧更新多导致质量下降”。

按本轮决定分层（冻结旧 train 98 帧）：

| 本轮决定 | n | GS-B1 mean | Q4 mean | Δmean | 改善/下降 |
|---|---:|---:|---:|---:|---:|
| accepted train（3/98，不含 test） | **3** | 16.969 | 14.149 | +2.820 | 3 / 0 |
| rate_limit | 43 | 15.868 | 15.440 | +0.428 | 27 / 16 |
| low_motion | 46 | 16.403 | 14.922 | +1.481 | 34 / 12 |
| not_seen | 6 | 16.629 | 16.498 | +0.131 | 3 / 3 |

`summary.json` 的 `decision_counts.accepted` 同义为 **accepted train（3/98，不含 test）**；全量 accepted test 236 不进入这个旧 train 分层。

**覆盖/分层警告。** 冻结旧 train 98 帧中只有 **3** 帧被本轮接受为 train（accepted train，3/98，不含 test）；43 帧被 rate_limit、46 帧 low_motion、6 帧未在 pair_live decision 中出现。GS-B1 在 105–140 s 实际接受 **19** 帧，其中 **16 帧不在 Q4 旧 train 集合**（rate-limited train reject 不推进 `_prev_cam_center`，后续 low_motion/test 接纳与 S4 不同）。因此：
- 冻结集合的 accepted train 层只有 3 帧，不能把 fixed-40/last-train 的质量改善归因于“这些旧 train 被接受”；
- test 接纳从 S4 的 77 增至 236，部分来自同一 pose-chain 变化；
- 这是单接点配置对照的观测总效果中的覆盖中介（motion-anchor），不是另一项参数改动；不能把质量收益单独归因于每帧更新预算这一条机制，也不说“没有单变量配置对照”。

## 6. 资源、失败与缺证

- 资源：terminal 144,202 GS（运行中最大 159,687）；PyTorch peak allocated 565.1 MB、reserved 1,591.7 MB；whole-card 1 Hz sampled peak 3,171.4 MB；RSS 1,976.6 MB。
- 在线：首次运行成功，无在线重试，无 OOM/非有限 loss。2073 个 `optimizer_completed` 全部通过 S4 effective 条件；15 个 skip 全部 `no_parameter_change`；loss_log 208 行全部有限。
- 终点离线评测：第一次调用因脚本 `_camera_from_entry` 需要 `uid` 而 frozen entry 只用 `q4_uid`，在 fixed-40 渲染后、train 渲染前报 `KeyError: 'uid'`；失败已完成 fixed-40 的 **40 次前向**，失败日志保留在 `attempts/.../endpoint_eval_failed_codebug_20261102T031732Z/`。修正入口后重跑成功，重渲染 **40+98=138 张**；这是评测入口修复/重复前向，不是在线重试，也不是“整个 GPU 只跑一次”。未重训、未按画质补跑，未新增 attempt 守卫。
- 限频实现本身通过：811 次拒绝全部 `too_soon`，0 次间隔违规；无效/逆序分支由 CPU 检查覆盖，本轮未触发。
- 主要缺证/权衡：GS 有效 iter/s 下降、地图点数增加、实际接纳集合变化；未测 ATE、前端 p95、与 GT 对齐的地图覆盖；test 接纳和 old-train accepted 分层受 pose-chain 中介影响；125–140 s 段质量下降；冻结 last-train 的 accepted train 层只有 3 帧；0.7 只给平均预算，不保证每帧 20。没有为补这些差异加跑在线对照或调低 rate。

## 7. 判读

- **限频实现生效**：默认 0 兼容；本轮 1/0.7 s 下 811 次 rate_limit、0 间隔违规，接纳 train 中位有效更新 23、均值 25.28，≥20 比例 64.6%（S4 为 0/394）。
- **质量方向有支持但不均匀**：fixed-40 +1.913 dB（29/40 改善），last-train 整体 +0.977 dB（67/98），但 125–140 s 段 −1.219 dB（28/43 下降）；不能称全面改善，也不设硬 dB 通过线。
- **GS 吞吐下降、地图点数增加、实际接纳集合变化**：有效 iter/s 12.91 vs 14.68，地图 144,202 vs 68,476 GS，test 接纳 236 vs 77。未测 ATE、前端 p95、与 GT 对齐的地图覆盖，不能据此判断前端或地图覆盖。
- **单接点配置的中介效应**：rate-limited train reject 不推进 pose 前置状态，改变后续 low_motion/test 接纳、地图规模与每帧更新；这些是同一干预的中介，不是另外改动的参数。不能把 fixed-40 增益单独归因于“每帧更新预算”这一条机制；也不说没有单变量配置对照。
- 实现通过，整体质量改善但尾段和速度代价存在；本配置不直接推广，不继续下调 rate，不追加在线运行，停止等待独立审查。

## 8. 交付物

- 输出：`output/s6/gs_budget_b1/`；在线 attempt `attempts/attempt_20261102T031158Z/`；终点 `endpoint_eval/`；分析 `analysis/`；冻结身份 `inputs/frozen_eval_manifest.json`；基线源码/哈希 `baseline/`；运行时源码哈希 `runtime_source_sha.json`。
- R4 原始记录：`attempts/.../b1_s0/r4/events.jsonl`、`events.sqlite3`；日志 `publisher.log`、`train.log`、`run.stdout.log`、`run.stderr.log`。
- 质量：`endpoint_eval/per_image.csv`、`summary.json`、`worst5/`（仅 Q4 原最差 5 的 GT/S4 start/GS-B1 end）。
- 服务/限频：`analysis/service.json`、`service_s4_baseline.json`、`service_accepted_train.csv`、`service_rate_rejects.csv`、`rate_limit_evidence.json`、`coverage_quality.json`、`run_summary.json`。
- 差分/哈希：`task.diff`=`task.patch`、`provenance.json`、`SHA256SUMS.txt`。
