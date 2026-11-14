# GS-Q1 在线 2DGS 质量与训练服务（复用优先）

日期：2026-10-29。对象：N0、window=32、reset cap=0.1、AUX unknown=skip 的 Dynamic01 在线 2DGS 配置；D5 与 GS/FAST-LIVO2 动态清理保持关闭。本报告只做结果交付，不宣布独立审查通过，不修改 `plan.md`/`review.md`/旧审查。

## 1. 复用判定与来源

先核对两条已有 N0 `ctl_s0` 产物，二者都同时具备固定 40 终点评分和原 R4 事件账本：

| 旧运行 | 终点 consumed | 固定40 | 地图 | 用途 |
|---|---:|---|---|---|
| `service_runtime_r1/attempts/attempt_20261023T073003Z` | 139.203652859 s | 40/40 valid | 32,940 Gaussians, epoch 989 | **主表**（SVC-R2 正式服务运行） |
| `kf_stop_gate/attempts/attempt_20261022T143722Z` | 138.600041866 s | 40/40 valid | 31,706 Gaussians, epoch 1055 | 同配置交叉核对 |

两次运行的共有配置逐项一致：seed0、window32、`opacity_reset_value=0.1`、`aux_depth_unknown_policy=skip`、`provider_new_frame_priority_n=0`、`lambda_normal=0.05`、`lambda_dist=0`、`use_lidar_depth_loss=true`、residual/depth dynamic mask 和 voxel publish 保持基线；`tmr_stop_gate=true`、margin 0.5 s。`service_runtime` 仅多一个服务观测 probe，不是训练算法差异。两者都没有 D5 检测器或动态清理。

固定 40 清单沿用 `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`（sha256 `eb9b196a…d6e1`），frozen identity 清单为 `output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json`（sha256 `38b4a1ae…5ab4`，identity list sha256 `be3dda86…4cb5`）。未重做协议、未改分母。主终点原始文件哈希：fixed40 measurements `f308fcd7…3b93`、terminal manifest `5dcadc24…b709`、R4 events `8f9eff3d…db1f`；完整清单见 `output/s6/gs_quality_service_q1/baseline/sources.sha256`。

**关键缺口。** 两个旧运行只持久化了 `rgb_sse_v1` 的 PSNR/SSE 行，没有保存终点 Gaussian checkpoint 或渲染 PNG。因此旧终点的 SSIM 与 GT/渲染对照不可得，不能从 PSNR 猜视觉类型。为补齐 SSIM/图像，按授权只启动了一次同配置在线运行；它失败了，按首失败规则保留 attempt 并停止，未重试、未补跑、未降分辨率、未改窗口。

## 2. 服务主表（只两项）

`W=[t0,t1]` 统一使用原 R4 服务窗：`t0=ready+5 s`，`t1=min(common deadline, run_end, measurement_stop)`。成熟 train occurrence 沿用原 R4 资格：`accept_train∈W` 且 RGB receive 落在 `[t0,t1−1 s]`；成熟但未完成者保留在分母。有效完成定义为唯一 `optimizer_completed` 事件且 `completion_evidence=cuda_event_synchronize`、`finite_loss=true`、`effective_gradient=true`；没有用 selected、submit 或 sync 调用次数替代。

| 指标 | 主表：`service_runtime_r1` | 交叉核对：`kf_stop_gate` |
|---|---:|---:|
| W `t0` (monotonic ns) | 197311814811848 | 136550502999794 |
| W `t1` (monotonic ns) | 197446266026365 | 136684920974294 |
| W 秒数 | 134.451214517 | 134.417974500 |
| 窗口完整 | 否；finish 早于 deadline 0.418042218 s | 否；finish 早于 deadline 0.451282235 s |
| **1. W 内有效完成 / W 秒** | **465 / 134.451214517 = 3.458503530 iter/s** | **419 / 134.417974500 = 3.117142641 iter/s** |
| 有效完成总数 / warm-up 排除 | 480 / 15 | 434 / 15 |
| **2. 首次有效更新 ≤1 s** | **6 / 337 = 1.780415%** | **7 / 338 = 2.071006%** |
| 成熟 train occurrence | 337 | 338 |
| W 内 `accept_train` | 339 | 341 |
| 末秒按 receive 排除 | 2 | 3 |
| 成熟未完成（仍在分母） | 215 | 221 |
| receive 未知 | 0 | 0 |

原 95%/1 s 服务门在两次运行均为 **fail**；这里只复算并报告，不新增门槛。`selected=1475/1437`、submit/sync 计数与有效完成不同口径，未合并。表外耗时分位、丢弃、显存、preview 等仅作可选，未另建平台。

## 3. 固定 40 质量

### 3.1 主终点（`service_runtime_r1`，139.2037 s）

主终点 40/40 valid，snapshot digest `1e710f78b6e60307c55c1ea815d05397bb32c16972b088c2574529d35454e7a9`。逐图 PSNR 见 `output/s6/gs_quality_service_q1/quality_per_image_endpoint_primary.md` 与 `analysis/old_service_runtime_per_image.csv`。

| 统计 | PSNR (dB) | SSIM |
|---|---:|---:|
| mean | 14.5808 | N/A |
| median | 14.3576 | N/A |
| pooled SSE | 14.4109 | N/A |
| min / max | 12.4109 / 17.7317 | N/A |

SSIM 为 **N/A**：旧终点没有 checkpoint/渲染，无法复算；没有用 PSNR 或自动像素阈值代替视觉结论。

按 PSNR 升序的最差 5 张：

| rank | ordinal | md5(8) | PSNR | SSIM | 终点初标 |
|---:|---:|---|---:|---|---|
| 1 | 32 | `68347d73` | 12.4109 | N/A | unknown |
| 2 | 04 | `82ad9954` | 12.6708 | N/A | unknown |
| 3 | 17 | `87f8deab` | 12.8421 | N/A | unknown |
| 4 | 29 | `84dfb239` | 12.8904 | N/A | unknown |
| 5 | 14 | `7717ac8f` | 13.3545 | N/A | unknown |

终点初标全部为 `unknown`，原因是没有同终点渲染；这不是“无法判断图像类型”的替代，而是该终点视觉证据客观缺失。GT-only 图在 `renders/primary_worst5/`。

### 3.2 同配置交叉核对（`kf_stop_gate`，138.6000 s）

40/40 valid，snapshot digest `3ae934f74a151dac5c65fcbce0f7c492ced4ba4dbd82d701186dd6a8210de63d`；PSNR mean 14.1923、median 14.4886、pooled 13.9809、min 11.0010、max 16.1501；SSIM 同样 N/A。其最差 5 张为 31、32、30、5、18，GT 与诊断图在 `renders/crosscheck_kfstop_worst5/`。

### 3.3 失败的新跑（不是终点，不作主表）

唯一一次新跑为 `output/s6/gs_quality_service_q1/online_run/package/attempts/attempt_20261029T140705Z`。`train_rc=1`；固定 40 拒绝运行，因为参考 RGB 水位 138.137 s 大于该臂实际 consumed 131.110 s。冻结握手发布 11,190/11,718，**缺 528 条，`published_total_matches=false`，原因未诊断；该失败 attempt 不用于同终点比较**。按规则保留 attempt，未重试。原 `logs/run.exit=0` 是修复前的事实，保留不回写；退出码修复见本节末段。

该 attempt 在终点前保存了 `terminal_000456.pth`（iteration 456，38,931 Gaussians，131.110 s）。仅作诊断，对水位以下的 36/40 相机渲染：PSNR mean 14.4281、median 14.2860、pooled 14.2476；SSIM mean 0.5500、median 0.5705。该 36 帧**不是**固定 40 终点，不能用于主表或终点初标。

实际看图后，这 5 张主终点最差帧在 131.1 s 诊断快照中的 GT/渲染对照均表现为全画面严重平滑、电视/箱体/椅子/墙面板等结构不可辨；可初标 `模糊;缺块`，但这是 131.1 s 快照的现象，不是 139.2 s 终点。未观察到可分离的漂浮或动态残影，且因整体过度平滑不能可靠区分，故不标这两类。逐张位置/现象见 `output/s6/gs_quality_service_q1/initial_labels.md`。

**退出码修复（2026-10-29 返修）**：`scripts/gs_q1_online_quality.py` 的 `run` 模式原先无论 `run_result` 如何都返回 0；现改为 `ok=true` 返回 0、`ok=false` 返回 1，`prepare` 保持 0。只改此入口，不重构 wrapper。最小 CPU mock 验证（不调用真实 `run --execute`）见 `output/s6/gs_quality_service_q1/revision1/cpu_exit_check.txt`；原失败 attempt 的 `logs/run.exit=0` 是修复前事实，保留不回写，也未用新退出码改写旧日志。

## 4. 离线参照

未找到现有原始 `train.py` 在同一冻结 40 身份上的评分。现有离线/replay 结果使用不同 test 集合和预算，例如 `output/S3_D01_train` 为 18 个 test view、1,000 iter、window 150；`output/midterm_qual/w150_*` 为 7 个 test view、7,000 iter。输入、预算和相机集合不可比，未引用为质量上限，也未新增离线训练。离线对照记为 **无同 40 图可比结果**。

## 5. 判断与下一项

**已确认。** 两条旧 N0 运行的固定 40 与 R4 服务计数能关联到各自同一 terminal；两项服务分母明确；主终点 40 图 PSNR 可逐图复核。在线质量很低（主终点 mean 14.58 dB），且原 1 s 首更新服务门仅 6/337。

**未确认/不可得。** 旧终点 SSIM、同终点 GT/渲染对照缺失；唯一新跑在固定 40 前失败，未重试。因此不能给旧终点做可信视觉类型判断，也不能把 131.1 s 诊断图当作终点图。没有同 40 离线结果，不能据此判定“表示上限”或“在线预算上限”。

**候选优化假设（最多一个，待下一轮验证）。** 优先验证**在线训练机会不足**：在 337 个成熟 train occurrence 中只有 6 个在 1 s 内完成首次有效更新、215 个成熟未完成，同时有效完成仅 3.46 iter/s；这与低 PSNR 及诊断渲染的严重模糊/缺块方向一致。下一项应优先检查关键帧准入/保底训练机会与每步开销（KF-P 方向），而不是动态清理或图像后处理。该假设同时依据服务与质量两类读数，不由单个 PSNR 归因；在取得同 40 的离线可比结果前，不把它写成已证实的唯一原因。

## 6. 产物与边界

- 报告：本文件。
- 服务：`output/s6/gs_quality_service_q1/service_metrics.md`、`analysis/old_service_runtime_service.json`、`analysis/old_kfstop_service.json`。
- 质量：`quality_summary.md`、`quality_per_image_endpoint_primary.md`、`analysis/old_service_runtime_per_image.csv`、`analysis/old_kfstop_per_image.csv`。
- 初标与图：`initial_labels.md`、`initial_labels.csv`、`renders/primary_worst5/`、`renders/crosscheck_kfstop_worst5/`。
- 失败 attempt：`output/s6/gs_quality_service_q1/online_run/package/attempts/attempt_20261029T140705Z/`；诊断 36 帧：`diagnostic_failed_131s/`。
- 本轮实现仅为 `train_slam.py` 新增默认关闭的终点 checkpoint 落盘、两个只读/渲染脚本；未改训练算法、loss、窗口、停止规则或旧包，未 stage/commit/reset/checkout。任务增量 patch 为 `output/s6/gs_quality_service_q1/task.patch`，完整 sha256 见同目录 `task.patch.sha256`；patch 不含本轮开工前已有的脏树修改。

边界：服务窗均不完整（分别短 0.418/0.451 s）；旧终点无 SSIM/渲染；新跑失败且未重试；无同 40 离线对照；结论只适用于 Dynamic01 该在线配置，不外推到其他场景或离线全量训练上限。交 Haiku 5.5 结果审查；Coder 不自行宣布通过。

## 勘误（2026-10-30，同轮 GS-Q1-R 审查）

GS-Q1-R 审查复核了旧握手的窗口口径：`window_expected_published_total=11190`、`published_total=11190`、`window_stopped=true` 表示 **140 s 窗口内完整**；其余 528 条（index 11190–11717，进度 140.009371–146.516043 s）在 140 s 窗口之外，属于整 bag 的 11718 条。旧 GS-Q1 复核把 11190 与整 bag 11718 比较，误把“窗外 528 条”写成“输入不完整/缺 528 条”；该归因错误。`published_total_matches=false` 仍是当时工具以整 bag 为期望的历史事实，但它是**期望口径错误**，不是发布漏失。

本勘误不改变旧 GS-Q1 的结论：固定 40 参考水位 138.137 s > 实际 consumed 131.110 s，同终点质量证据仍未取得，质量仍未通过；也不重算旧服务/PSNR 或改旧日志。GS-Q1-R 的 160 s 运行在 `ready` 前因 CUDA 失败，同样没有质量读数。

