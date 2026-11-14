# GS-B2：在线选帧预算验证 + D2-A′ 全 loss 敏感性

**范围。** 本报告执行 plan.md §12.8.51。B2 在 B1 配置（interval `1.4285714286`、window 32、R4 on、lockfree off、exact on、priority_n 1、原 loss/densify/merge/reset、legacy 发布、D5 清理 off）上**只改选帧**：保留“新帧一次优先尝试”，之后在窗口内选有效更新最少且 `<20` 的帧，平局取源时间较新者；全部 ≥20 时回原栈；连续 3 次无有效更新退出补预算池。B2 做一次 140 s 输入在线运行、一次终点冻结评测（fixed-40 + last-98，单列 tail-43）。同轮 D2-A′ 在 S4 同 checkpoint/Adam/固定拓扑/同 3000 项序列上只增加 S4 完整 loss 的几何项。未改 plan/review/paper_evidence，未 commit/push，未执行下一分支。

所有产物在 `output/s6/gs_budget_b2/`；基线见 `baseline/`，真实状态见 `STATUS.md`。

**返修记录。** 本报告为 Haiku 只读审查（`docs/stage6/gs_budget_b2_review.md`）后的同轮集中返修版。只更正文档与派生标签、补 A′ 时间字段与执行版字节、补首更分子/分母、并把 phantom 计数缺陷做成独立的 CPU 返修版；原始 R4、CSV/PNG map、checkpoint、深度数值与 attempt 未改。初版报告/README/STATUS/patch/provenance/SHA 与受影响派生标签归档在 `archive/original_20261102_review1/`。

## 1 实现与自检

### 1.1 B2 选帧接点

- 新增纯模块 `scene/train_budget_priority.py`：`choose_underbudget()` 与 `UnderbudgetSelector`。计数只读既有 R4 有效完成事件（`stage=optimizer_completed`、`completion_evidence=cuda_event_synchronize`、`finite_loss`、`effective_gradient`）；`selected`/attempt 不计为有效数。
- 排序键 `(completions, -source_ts, -acceptance_index)`；缺失/非有限源时间按最旧处理，不伪造时间。
- 连续 3 次被选中却无有效完成 → 退出补预算池并记 `[B2][underbudget_exit]`；之后有效完成会重新入池。
- `train_slam.py` 在**原 provider 一次优先之后、原栈采样之前**接入：`provider_priority` → `underbudget` → 原 `priority`/`mixed_batch`/recent/随机栈。densify、merge、opacity reset、发布路径未动。
- 新增默认 off 开关 `--train_underbudget_selection`，目标 `--train_underbudget_target_updates=20`，退出阈值 `--train_underbudget_max_stalled_attempts=3`。B1 行为在开关 off 时不变。
- CPU 定点检查 26/26 通过（`analysis/cpu_check.json`）：最少优先、平局新源时间、全满回栈、stalled=3 退出、有效完成复位、缺失时间排序、开关默认 off 等。

### 1.2 运行入口与真实参数

`scripts/gs_b2_runner.py` 由 S4 attempt 级 argv 重写路径：只加限频 flag（沿用 B1 值）与 B2 三个 flag，并检查 R4 on/lockfree off/exact on/no loop dedup/no D3 开关/window 32/priority 1/aux skip/reset 0.1/size prune 3000/seed 0/stop margin 0.5/terminal dir。

入口自检合并执行 CUDA 与预算（`attempts/attempt_20261102T053422Z/environment.json`）：

| 项 | 值 |
|---|---|
| CUDA | available=true，RTX 3060 Laptop，CUDA 11.8 |
| target/deadline/hard/margin | 140.0 / 160.0 / 170.0 / 0.5 s |
| rate | `1.4285714286` |
| underbudget | selection=true，target=20，max_stalled=3 |
| selector self-check | picks `[2,2,2,1]`，exit_events=1，饱和返回 None |
| bag sha256 | `e2934eac…a7f1` |

运行源码哈希（启动前写盘，`runtime_source_sha.json`）：`train_slam.py 68fccdb5…6936`、`scene/train_budget_priority.py 8e83ff5f…57df`、`scene/__init__.py bb3bb8b7…e43d`、`scene/train_rate_limit.py ef389e4f…9213`。

### 1.3 启动重试与记账偏差（如实登记）

- **启动重试 1 次**：第一次启动在入口自检处因自检断言写错（误以为无完成帧会被换掉）中止，publisher/train 进程均未启动；修正自检后重跑。未改实验参数、未消耗在线 attempt。
- **记账偏差（phantom attempt）**：`underbudget_candidate()` 在每轮选帧链之前都会被调用一次；当“新帧一次优先”赢得本轮时，补预算选择器仍会记一次 attempt（但没有 R4 `selected`），并且这次幽灵调用还增加 `_stalled`。因此模块 `selected=1,652` 比 R4 中 `budget_tag=underbudget` 的 1,570 多 **82**（每个 admitted 帧恰好 1 次）。`exit_events=0` 只说明本轮没有帧真的被踢出，不能说明接点无缺陷。**本轮所有读数从 R4 独立统计，不依赖该计数**；缺陷不影响已保存数值，但若复用接点必须先修。
- **CPU 返修（未在 GPU 实跑）**：运行版字节原样归档为 `runtime/train_slam.running.py`（sha `68fccdb5…6936`）与 `runtime/train_budget_priority.running.py`（sha `8e83ff5f…57df`）；仅把 `_underbudget_cam` 的调用条件加上 `_provider_cam is None`，materialize 为 `runtime/train_slam.cpu_fixed.py` + `runtime/phantom_fix.diff`，排序/阈值/loss/点数参数未改。`scripts/gs_b2_cpu_fix_check.py` 直接执行返修源里的真实 guard 表达式：provider 赢时 0 次调用、provider 为 None 时 1 次；真实 helper 连续 3 次无效才退出、默认 off 不调用；原 helper 26 项检查仍 26/26。结果 `analysis/phantom_fix_check.json`。**返修版未用于任何本轮读数，也未在 GPU/在线重跑。**

## 2 B2 在线结果

### 2.1 运行闭合与服务窗口

- 唯一在线运行：`attempts/attempt_20261102T053422Z/`，`run_result.json` status=ok，publisher rc=0、train rc=0，handshake **11,190 / 11,190**，无在线重试。
- 服务窗口 154.64 s；有效完成 2,214（unique step_token in window）/154.64 s = **14.317 iter/s**。
- `optimizer_completed` 2,293 / `selected` 2,312；accept_train 82、accept_test 236；policy_reject 中 low_motion 1,641、rate_limit 811（全部 `too_soon`）。
- 接纳源时间间隔 min **1.428695 s**，0 次低于 1.428571 s。
- 选帧标签：`underbudget` 1,570、`provider_priority` 82、legacy（空标签）660，合计 2,312。

### 2.2 每帧有效更新（分母=82 admitted train）

| 运行 | min | p10 | median | mean | max | ≥20 |
|---|---|---|---|---|---|---|
| S4 | 3 | 4 | 5.5 | 5.94 | 14 | 0/394 |
| B1 | 5 | 9.1 | 23 | 25.28 | 106 | 53/82 |
| **B2** | **22** | **23** | **26** | **27.96** | **57** | **82/82** |

B2 的每帧 attempt 数（模块账本）min 20 / median 20 / mean 20.15 / max 21；补预算阶段 target=20，82 个 admitted 帧全部越过后退出补预算池（`exit_events=0` 表示没有因连续 3 次失败而退出，而不是没有达到目标）。S4 的 394 帧、B1 的 82 帧是同一在线协议下的历史对照，不是重跑。

### 2.3 资源

| 运行 | terminal iter | 最终 GS | 最大 GS | PyTorch peak allocated | peak reserved | 整卡 1 Hz 采样峰值 |
|---|---|---|---|---|---|---|
| S4 | 2,359 | 68,476 | 68,476 | — | — | — |
| B1 | 2,088 | 144,202 | 159,687 | 565.1 MB | 1,591.7 MB | 3,171.4 MB |
| **B2** | **2,312** | **135,091** | **135,091** | **500.7 MB** | **1,214.0 MB** | **2,984.4 MB** |

B2 的 map 扩展计数与 B1 不同（`cloud_sampled` 2,567 vs 2,338；`drop_full` 2,533 vs 2,725）。这是选帧时序改变队列状态的结果，也是后续质量比较的混杂，不是独立机制。

## 3 监测（5 s 桶，三运行同法）

数据：`analysis/buckets_{S4,B1,B2}.csv`、`analysis/service_curves.png`。桶对齐服务窗口，桶内有效 iter/s = unique 有效完成 / 桶实际时长；N(t) 取桶内 `resources.n_gaussians` 均值/末值。

### 3.1 N(t)、iter/s 与散点

| 运行 | N 首桶→末桶 | iter/s 均值 | min | median | max | 前半/后半 iter/s | Pearson(N, iter/s) |
|---|---|---|---|---|---|---|---|
| S4 | 18,702 → 68,407 | 14.68 | 11.6 | 14.8 | 19.6 | 15.80 / 13.63 | −0.659 |
| B1 | 18,885 → 144,068 | 12.90 | 7.6 | 13.6 | 17.6 | 15.68 / 10.30 | −0.963 |
| **B2** | **19,094 → 135,046** | **14.30** | **8.83** | **13.6** | **22.0** | **17.19 / 11.60** | **−0.914** |

B2 的服务吞吐接近 S4（14.32 vs 14.68 iter/s），明显高于 B1（12.91）；后半段（10–15 s 桶）也高于 B1（11.60 vs 10.30）。散点显示三者均随点数增长而下降，但**不能由相关性唯一归因**：点数、densify 时钟、窗口组成、可见性、测试帧发布与队列停摆同时变化。

### 3.2 fps-vs-point

`analysis/fps_vs_points.png`、`analysis/analysis.json:fps_vs_points`。取各 run `model/fps_log.csv` 的 5 s 窗口 `fps` 与该行 `points`。`points` 的实际写入是 `int(gaussians.get_xyz.shape[0])`（`train_slam.py` 的 tracker tick），即**当前高斯数**，不是 provider 点计数，也不是 §3.1 的桶均值；三次运行末行分别为 135,091 / 144,202 / 68,476，与终点 GS 数一致。图轴已按此更正并仅从既有原始表重画（未做任何前向）。

| 运行 | 窗口数 | fps 均值 | fps 范围 | Gaussian 数均值 | Pearson(fps, Gaussians) |
|---|---|---|---|---|---|
| S4 | 32 | 14.78 | 11.8–19.8 | 40,056 | −0.604 |
| B1 | 32 | 13.08 | 7.8–17.8 | 71,663 | −0.962 |
| B2 | 32 | 14.46 | 9.2–22.4 | 60,147 | −0.892 |

### 3.3 混杂

点数增长是 densify/merge 的输出；map 扩展与采样计数在 B2/B1 不同；窗口可见性与测试帧发布节奏不同；桶内可能含队列空闲。监测只作描述性对照，不据此做因果归因，也不作为质量判定。

### 3.4 首更 ≤1 s（W 门禁与全程分开）

CPU 复算（`analysis/first_update_1s.json`，复用 `tm_service_runtime._service_gate_95` 与 R4；无新测量）。**两套分母不能互相比较**：

| 运行 | W 门禁（receive→有效完成≤1 s，W 内成熟 train） | 全程 accepted train（accept→首次有效完成≤1 s） | 全程 p50 / max |
|---|---|---|---|
| S4 | 374 / 376（0.9947，pass） | 392 / 394（0.9949） | 0.105 s / 2.934 s |
| B1 | **77 / 79（0.9747，pass）** | **80 / 82（0.9756）** | 0.106 s / 2.485 s |
| **B2** | **79 / 79（1.0000，pass）** | **82 / 82（1.0000）** | **0.105 s / 0.229 s** |

B2 的 82/82 是**全程**数，不能直接与 B1 的 W 口径 77/79 相比；同 W 口径下 B2 为 79/79、B1 为 77/79。原 S4/B1 的接收/拒绝分母未混入。

## 4 真实准入年龄与冻结身份

### 4.1 定义与分布

真实准入年龄 = `measurement_stop.monotonic_ns − accept_train.monotonic_ns`（停止前实际可训练时长）。分带 `[0,10]`、`(10,30]`、`>30` 秒。

| 运行 | n | min | p10 | median | mean | max | [0,10] | (10,30] | >30 |
|---|---|---|---|---|---|---|---|---|---|
| S4 | 394 | 19.80 | 33.70 | 90.60 | 89.69 | 159.03 | 0 | 27（mean 24.33） | 367（94.49） |
| B1 | 82 | 20.87 | 35.04 | 92.14 | 91.28 | 159.00 | 0 | 5（24.38） | 77（95.63） |
| **B2** | **82** | **20.91** | **35.08** | **92.19** | **91.33** | **159.05** | **0** | **5（24.42）** | **77（95.67）** |

三次运行都没有落在 `[0,10]` 的 admitted train 帧（最后接纳发生在停止前 >20 s）；因此“退化是否集中于真实 ≤10 s 层”在本轮**没有样本**可检验，不能用它解释尾段变化。B2 与 B1 的年龄分布几乎相同（同限频、同源段）。

### 4.2 冻结 98 / tail-43 / fixed-40 的身份分类（md5 + 源时间）

分类（返修后）：`train`=本轮 admitted train；`test`=仅 accepted test；`not_admitted_known`=本轮出现但未接纳，且**保留已知原因**（rate_limit / low_motion）；`unknown`=身份未出现（`identity_not_seen`）或 md5 匹配但源时间不一致。原始记录在 `analysis/analysis.json:runs.*.classify`；初版把已知拒绝并入 `unknown`、把未出现记为 `absent`，已归档并更正（`archive/original_20261102_review1/`）。

| 运行 | last-98 | tail-43 | fixed-40 |
|---|---|---|---|
| S4 | train 98 | train 43 | test 12 / not_admitted 28 |
| B1 | train 3 / not_admitted 89（rate_limit 43、low_motion 46）/ unknown 6 | train 1 / not_admitted 38（20/18）/ unknown 4 | test 25 / not_admitted 15 |
| **B2** | **train 3 / not_admitted 93（rate_limit 43、low_motion 50）/ unknown 2** | **train 1 / not_admitted 40（20/20）/ unknown 2** | **test 25 / not_admitted 14 / unknown 1** |

冻结 98 帧在 B1/B2 都只有 **同样 3 帧**真正成为 admitted train；B2 的 93 个未准入身份有 **88 个与 B1 的未准入集合重叠**。因此“新准入帧拖累”不成立；但这些未训练身份**不是**已证明的退化原因——同一批身份在 B1 的该类为 **+0.97 dB**、在 B2 为 **−0.15 dB**，说明地图状态、队列时序与稠密化时钟等协议差异仍在起作用，本轮没有把它们分离。

### 4.3 按准入类别/年龄带的质量（B2 终点）

| 组 | n | 新 PSNR | Q4 PSNR | ΔPSNR vs Q4 | ΔPSNR vs B1 |
|---|---|---|---|---|---|
| last-98 train | 3 | 18.516 | 14.149 | **+4.367** | +1.547 |
| last-98 not_admitted（已知原因） | 93 | 15.019 | 15.164 | −0.145 | −1.113（B1 同组 +0.972） |
| last-98 unknown（身份缺失） | 2 | 18.057 | 19.515 | −1.458 | −0.243 |
| tail-43 train | 1 | 21.344 | 16.216 | **+5.128** | +3.431 |
| tail-43 not_admitted | 40 | 15.401 | 17.554 | −2.153 | — |
| tail-43 unknown | 2 | 18.057 | 19.515 | −1.458 | — |
| fixed-40 test | 25 | 15.022 | 14.430 | +0.592 | — |
| fixed-40 not_admitted | 14 | 14.956 | 14.543 | +0.413 | — |
| fixed-40 unknown | 1 | 19.803 | 19.344 | +0.459 | — |

3 个 admitted last-98 帧的年龄分别为 44.43 s、42.91 s、20.91 s（对应源进度 115.3 / 116.8 / 138.8 s），全部在 `(10,30]` 或 `>30` 带；唯一 tail-43 admitted 帧（年龄 20.91 s）**+5.13 dB**。tail-43 的 −1.95 dB 落在 40 个未准入身份（−2.15）与 2 个身份缺失（−1.46）上，但这只是**与该分层高度相关**；同一批未准入身份在 B1 为 +0.97 dB，因果未分离。因此 tail-43 不能当作 B2 退化的唯一证据，也不能反过来替整体退化开脱；`(10,30]` 带只有 1 个 admitted last-98 帧，无法支持“终点评测固有滞后”作为主要解释。

## 5 终点冻结评测（一次）

### 5.1 检查点与主表

- checkpoint `terminal_002312.pth` sha256 `52844c81f21ab25f1c64917bd4cf743c8485bbb82a4e4d50324f8a80abac2078`，iter 2,312，135,091 GS。
- 渲染 138 张一次 + worst-5 面板重渲染 5 张 = **143 次前向**；summary 的渲染段耗时 1.5 s（不含检查点加载）。
- 冻结 manifest 复用 B1：fixed-40 40 张、last-98 98 张（tail-43 = `source_progress_sec∈[125,140)`）。

| 集合 | B2 PSNR | Q4 PSNR | Δ vs Q4 | better/worse | Δ vs B1 | B1 PSNR |
|---|---|---|---|---|---|---|
| fixed-40 | **15.1186** | 14.5924 | **+0.5262** | 23/17 | **−1.3871** | 16.506 |
| last-98 | **15.1884** | 15.2221 | **−0.0337** | 53/45 | **−1.0109** | 16.199 |
| tail-43 | **15.6623** | 17.6136 | **−1.9513** | 7/36 | **−0.7321** | 16.394 |

SSIM 相对 Q4：fixed-40 −0.0296、last-98 −0.0445、tail-43 −0.0987（均下降）。B1 对 Q4 的历史值为 fixed-40 +1.913、last-98 +0.977、tail-43 −1.219；B2 保留了 fixed-40 高于 Q4、last-98 与 Q4 持平，但**低于 B1**，且 tail-43 比 B1 更差（−0.73）。

分箱（vs Q4，同一冻结 98 集合的逐图 CSV）：105–115 s +1.872（B1 **+3.912**），115–125 s +1.214（B1 **+1.942**），125–140 s −1.951（B1 −1.219）。初版报告的 B1 列 +2.348/+1.682 有误，已按 B1 自身 `per_image.csv` 复算更正。

### 5.2 按本轮决定（已知拒绝单列，不叫 unknown）

| 决定 | n | 新 PSNR | Δ vs Q4 | Δ vs B1 |
|---|---|---|---|---|
| accepted（train） | 3 | 18.516 | +4.367 | +1.547 |
| low_motion（未准入，已知原因） | 50 | 15.230 | +0.302 | −1.125 |
| rate_limit（未准入，已知原因） | 43 | 14.775 | −0.665 | −1.093 |
| not_seen（身份缺失） | 2 | 18.057 | −1.458 | −0.243 |

与 §4.3 一致：被本轮真正接纳的帧明显改善；冻结集合的聚合被大量未训练身份拉低。

### 5.3 图像

只保留原 worst-5 fixed-40 范围：`endpoint_eval/worst5/worst5_*_gt_start_end.png`（GT | Q4/S4 起始 | B2 终点），共 5 张。

### 5.4 入口缺陷与重复前向

首版评测脚本的 `paired_vs_b1` 聚合误用了 Q4 的 delta 列；逐图列 `delta_psnr_vs_b1`/`delta_ssim_vs_b1` 一直正确。修复后用 `--resummarize` 从既有 `per_image.csv` 重建 summary，**没有重复前向**；记录在 `summary.json:resummarize`（prior summary sha `1107cdb2…c255`，per-image sha `09936db8…f1fb`，rows=138）。训练/渲染代码不受影响。

## 6 D2-A′：S4 完整 loss 的离线敏感性

### 6.1 深度资产：精确绑定但数值是重建

- S4 `model/frame_identity_probe.jsonl` 逐帧记录 `lidar_cloud_ts`/`lidar_depth_dt`；`pair_live.jsonl odom_asset.w2c` 与 Q4 manifest w2c **逐元素一致**（max diff 0）。394 train 帧全部绑定、394 个唯一 cloud、dt 最大 0.0302 s ≤ cfg `lidar_depth_max_dt=0.1`。
- bag 中 **266/394** 个所需 header stamp 对应多条内容不同的 `/cloud_registered`（同 stamp、相邻写入，点数与坐标不同）。生产 cache 的 `min(cache,key=|ts-query|)` 平局取**先入队**者，故 canonical = bag 顺序第一条；`a_prime/depth/clouds/index.json` 保留全部候选（`__cN` 文件）。
- 用生产 `project_lidar_to_depth`（AST 逐字提取，320×240 K、w2c、float32、`int()` 截断、z-buffer amin）重建每帧深度：394 帧、**0 帧零有效**，valid pixels min 9 / median 945 / mean 889 / max 2,076。
- 与 S4 `loss_log.csv` 可比的 **175 条 `lidar_valid_pixels` 175/175 完全一致**，cloud ts 0 不匹配（`loss_log_validation.json`，loss_log sha `4721bb66…0173`）。这证明重建的**有效像素支持与 cloud 身份**与在线记录一致。
- **限制（报告首段与结果表可见）**：S4 未保存逐像素深度张量，本轮数值是**精确绑定重建**，不是原张量；175/175 只证明有效像素数与 cloud 身份一致，**不声称原 pixel 张量逐像素已验等价**。用户已接受该重建敏感性口径。未使用旧 r3q0 NPZ 按 uid 拼接。

### 6.2 loss 与配置

- 同 S4 checkpoint `terminal_002359.pth`（sha `0bf04911…c5521`）、固定 68,476 拓扑、active SH=2、同 Adam restore、同六组固定 LR、同旧 3000 项采样序列（sha `ace3324b…d3827e`，运行前校验）。
- RGB 与 D2-A 完全一致：`0.8*L1 + 0.2*(1−SSIM)`；全图、无 dynamic mask。
- 只增 S4 LiDAR 深度项：生产 `_compute_lidar_depth_loss` 逐字提取，Huber δ=0.2，`alpha≥0.5`，`static_mask=None`；全局迭代 2359+step，`iteration<3000` 权重 **0.1**（640 步），否则 **0.05**（2,360 步）。
- `lambda_normal`：cfg 0.05 但 7000 才激活，本轮最高全局 5,359 → **0**；`lambda_dist=0.0`。未提前激活 normal。

### 6.3 结果（3000 步一次完成）

- 3000/3000 步、真实高斯更新 3,000、非有限 0、`depth_skipped_steps=0`；nGS 恒 68,476。
- 时间（`a_prime/analysis/timing.json`）：**训练步耗时合计 67.69 s**（逐步 `step_sec` 求和）；**98.54 s 是 final checkpoint mtime − started_unix 的下界估计**，覆盖训练与评测，不含之后的 summary 重建；**attempt 级起止跨度 260.83 s**（started_unix → finished_unix）包含收尾重建，不能当作训练墙钟。`eval_sec` 未持久化（收尾崩溃），不能补测。
- 每步深度有效像素均值 882.4 / median 942 / min 9 / max 2,076；原始有效像素与该步 loss 有效像素相同（alpha 掩码未再删点）。Huber 值 mean 0.335 / median 0.179 / p90 0.494 / max 215.16（个别帧离群）。
- 深度项对总 loss 的贡献：λ=0.1 段均值 0.0312，λ=0.05 段均值 0.0171；平均占总 loss 8.15%。
- 显存：`peak_gpu_bytes` 与 `eval_sec` 因收尾 bug **未持久化**；逐步 `cuda_allocated`/`cuda_reserved` 最大值 184.5 MB / 896.0 MB 是**当前内存采样**，不是 `torch.cuda.max_memory_allocated` 的真实峰值。

里程碑（local step）：

| step | total | RGB | λ | huber | 有效像素 | nGS | alloc MB |
|---|---|---|---|---|---|---|---|
| 1 | 0.3265 | 0.3049 | 0.10 | 0.2159 | 268 | 68,476 | 69.3 |
| 500 | 0.1849 | 0.1423 | 0.10 | 0.4264 | 1,418 | 68,476 | 150.5 |
| 1000 | 0.1186 | 0.1179 | 0.05 | 0.0146 | 65 | 68,476 | 175.7 |
| 1500 | 0.1827 | 0.1678 | 0.05 | 0.2998 | 1,737 | 68,476 | 181.5 |
| 2000 | 0.1689 | 0.1650 | 0.05 | 0.0779 | 675 | 68,476 | 183.9 |
| 2500 | 0.1010 | 0.0954 | 0.05 | 0.1117 | 351 | 68,476 | 184.5 |
| 3000 | 0.1817 | 0.1694 | 0.05 | 0.2456 | 1,455 | 68,476 | 184.5 |

评测（每 500 步：394 train + 40 eval）：step 0 与 Q4、D2-A **逐图完全一致**（max |ΔPSNR|=0，mismatch 0）；随后 eval PSNR 14.5924 → 17.5198 → 17.9683 → 18.2082 → 18.5764 → 18.4428 → **18.6361**，train 14.3996 → … → **18.0555**。

### 6.4 A vs A′

| step | eval A | eval A′ | Δeval | train A | train A′ | Δtrain |
|---|---|---|---|---|---|---|
| 0 | 14.5924 | 14.5924 | 0 | 14.3996 | 14.3996 | 0 |
| 500 | 17.5490 | 17.5198 | −0.0291 | 17.0666 | 17.1146 | +0.0480 |
| 1000 | 17.9332 | 17.9683 | +0.0351 | 17.5692 | 17.6008 | +0.0316 |
| 1500 | 18.1205 | 18.2082 | +0.0877 | 17.7603 | 17.8206 | +0.0603 |
| 2000 | 18.4822 | 18.5764 | +0.0942 | 17.9833 | 18.0042 | +0.0209 |
| 2500 | 18.4183 | 18.4428 | +0.0245 | 18.0534 | 18.0111 | −0.0423 |
| 3000 | 18.5236 | **18.6361** | **+0.1125** | 18.0931 | 18.0555 | −0.0376 |

A′ 终点评测 **18.64 dB**，仍接近 A 的 18.52 dB，几何项没有明显伤害拟合；因此“离线 3000 步、固定 68,476 拓扑”不是本轮在线 15.1–15.2 dB 的上界或解释。它只说明：在离线序列与完整 loss 下，补上 LiDAR 深度项后仍可达到 ~18.6 dB；这与在线预算/选帧/动态地图是不同协议。A 未重跑，A′ 为唯一新增臂。

### 6.5 收尾缺陷与重建

训练与 7 次评测全部完成后，收尾汇总在 `out_dir / ('eval_%s_step0000.csv' % ARM)` 处因 `Path % str` 优先级崩溃（训练与 final checkpoint 已保存）。修复该行并新增 `--rebuild-summary`：从既有 `train_log_A_prime.csv`、7 个 eval CSV、`final_A_prime.pth` 重建 summary 与 per-camera；**未重跑任何训练步、未重复任何前向**。`summary_A_prime.json:rebuilt` 记录原因与来源；`initial_digest_matches_d2_a=true`（初始张量摘要与 D2-A 一致），`final_gaussians=68476`（拓扑冻结）。

**执行版脚本字节已补证**：从 `coder` 会话导出 `/tmp/gs_b2_live_export.json` 中唯一一次 `write` 还原，得到 `a_prime/runtime/gs_b2_a_prime.executed.py`，sha256 **`18e92c5b…1a94b`**，与启动前 `runtime_source_sha.json` 记录一致；来源 message `msg_19ac2c895001LbuicvckJZu5Ih`、tool call `call_00_z3m3rzyqttg78z4u4zht0w44`、导出 sha `d85b89f7…c6b5`，逐项写入 `a_prime/runtime/gs_b2_a_prime.executed.provenance.json`。导出会话在该次 write 后无该路径的其它 write/edit，且运行在会话结束之后启动，因此该文件就是训练时执行的字节；修复后当前文件 `48fa4ad9…4d61` 的差异仅在收尾聚合/重建路径。

## 7 解释与限制

1. **B2 机制有效**：每帧至少 22 次有效更新、82/82 ≥20、attempt 中位 20，更新分布明显比 B1 均衡；服务吞吐 14.32 iter/s，高于 B1（12.91），接近 S4（14.68）。
2. **质量没有随预算单调改善**：fixed-40 比 Q4 +0.53 但比 B1 −1.39；last-98 与 Q4 持平但比 B1 −1.01；tail-43 比 Q4 −1.95、比 B1 −0.73。不能把 B1 的收益归因于“更少更新”或把 B2 的下降归因于“更多更新”；B1/B2 的 map 扩展计数、GS 数、队列状态与窗口组成都不同，且 B2 还改变了每帧训练分布。
3. **tail-43 不是唯一成败门**：冻结 98 帧只有 3 帧真正 admitted train（3 帧 +4.37 dB；唯一 tail admitted 帧 +5.13 dB），其余 93 帧未准入（已知原因，−0.15）。这与“新准入帧拖累”不成立一致；但同一批未准入身份在 B1 为 +0.97 dB，说明未训练身份只是**与降幅高度相关**，地图/协议差异未分离，不能当作已证明的退化原因。整体 fixed-40/last-98 对 B1 的下降本身就足以否决候选。
4. **年龄分层**：本轮无 `[0,10]` admitted train 帧，无法检验“终点评测固有滞后”是否集中在最近 10 s；现有证据不支持把它当作主因。
5. **phantom 记账偏差**（§1.3）只影响补预算选择器的 attempt/stall 计数（82 次），`exit_events=0`，未改变任何实际选择或有效更新统计；运行版已原样归档，CPU 返修版把调用限定在 provider 优先返回 None 之后并已用 CPU guard/helper 检查证明不再喂 phantom，但返修版**未在 GPU 实跑**。
6. **深度重建**不是原张量；175/175 有效像素一致 + cloud 身份一致是强证据，但不等于逐像素张量等价。A′ 的结论应表述为“重建深度敏感性”，不是“原 S4 深度像素级复现”。
7. 未测 ATE、前端 p95、GT 对齐覆盖率；单次在线运行 + 单次离线臂，不做统计显著性或多配置调参。

## 8 D1 现行登记

同包存在质量回退（时间协议未完全对齐）：14.5349 对 17.1405/17.2534。原因沿更新次数与 loss 构成登记；不另立 D1 排查，不重复旧否定措辞，不杜撰时间协议影响上界。

## 9 证据与哈希

- B2 在线：`attempts/attempt_20261102T053422Z/{run_result.json,environment.json,runtime_source_sha.json,prepare.json,actual_commands.txt,startup_retry.txt,b2_s0/r4/events.jsonl,b2_s0/pair_live.jsonl,b2_s0/model/,b2_s0/terminal_checkpoint/terminal_002312.pth}`。
- B2 评测：`attempts/.../endpoint_eval/{per_image.csv,summary.json,worst5/}`；checkpoint sha `52844c81…2078`；per-image sha `09936db8…f1fb`。
- 监测：`analysis/{analysis.json,buckets_S4.csv,buckets_B1.csv,buckets_B2.csv,per_frame_*.csv,service_curves.png,fps_vs_points.png,cpu_check.json,first_update_1s.json,phantom_fix_check.json,cpu_check_fix_round.json}`。
- 深度：`a_prime/depth/{bindings.jsonl,binding_summary.json,clouds/index.json,clouds/,depth_maps.npz,per_frame.jsonl,summary.json,loss_log_validation.json}`；bag sha `e2934eac…a7f1`。
- A′：`a_prime/{prepare/,run/,runtime/}`；run 内 7 个 `eval_A_prime_step*.csv`、`train_log_A_prime.csv`、`final_A_prime.pth`、`summary_A_prime.json`、`run_summary.json`、`runtime_source_sha.json`；对比 `a_prime/analysis/comparison.json`、`a_prime/analysis/timing.json`；执行版字节 `a_prime/runtime/gs_b2_a_prime.executed.py` + provenance。
- 运行版/CPU 返修版：`runtime/{train_slam.running.py,train_budget_priority.running.py,train_slam.cpu_fixed.py,phantom_fix.diff}`；运行版 sha `68fccdb5…6936` / `8e83ff5f…57df`，CPU 返修版 sha 见 `analysis/phantom_fix_check.json`。
- 归档：`archive/original_20261102_review1/`（初版报告/README/STATUS/task.diff+patch/provenance/SHA、初版 `analysis.json`、初版 `fps_vs_points.png`）。
- 包级 `SHA256SUMS.txt`、`provenance.json`、`README.md`、`task.diff`、`task.patch`（patch 仅本轮差分，不嵌入本报告）。

## 10 结论与停止

B2 的选帧预算按设计生效并显著均衡了每帧更新，吞吐回到 S4 水平。但计划设定的保留判据是“fixed-40 与末段 98 相对 **B1** 不明显退化”，实测为 **fixed-40 −1.39 dB、last-98 −1.01 dB**，不属于“不明显退化”；tail-43 相对 B1 −0.73 dB 且相对 Q4 −1.95 dB。因此 **B2 不保留为候选、不推广，也不追加在线运行**。相对同轮 Q4 的 fixed-40 +0.53 dB、last-98 −0.03 dB 只说明它没有把 Q4 整体压垮，不能抵消相对 B1 的下降。

冻结身份分类显示 last-98/tail-43 的降幅与“本轮未准入的固定身份”高度相关，但这些身份在 B1 上同组为 +0.97 dB，地图状态/队列时序/稠密化时钟的差异未分离，不能宣称因果已证明；也不能用 tail-43 当挡箭牌，因为整体两集合对 B1 的退化已足以否决。D2-A′ 在完整 loss 下达到 18.64 dB（A 18.52），说明补上几何项本身不会破坏拟合，在线差距不能用“缺几何 loss”解释，也**不能**证明在线差距仅由步数造成（全量帧、无窗口淘汰、无动态地图、深度为重建值）。18.6 dB 不是正式质量通过线。

本轮到此停止：不执行任何下一分支，等待 Claude Code Haiku 独立审查。
