# GS-Q1 独立复核（2026-10-29，Haiku 5.5 Reviewer）

**定点关闭更新（2026-10-29）：有限交付可采信，两项修正关闭；完整质量验收未完成。**

- 退出码：`scripts/gs_q1_online_quality.py` 的 `run` 模式已改为 `ok=true→0`、`ok=false→1`，`prepare` 不变。CPU mock 测试 `scripts/test_gs_q1_online_quality_exit.py` 通过（rc=0），证据见 `output/s6/gs_quality_service_q1/revision1/`。
- 握手文字：报告已写明 11,190/11,718 偏离冻结合同、缺 528 条、`published_total_matches=false`、原因未诊断、不用于同终点比较。
- 历史事实保留：`online_run/logs/run.exit=0` 为修复前事实，未回写；`run_result.json` 与 `analysis/failed_attempt.json` 仍为 `ok=false`、`train_rc=1`。
- 未完成项：同终点 SSIM 与渲染缺失；最差5 终点标签为 unknown；131.1 s 诊断子集（36 张）仅作非终点参考；视觉初标需用户确认；无同40 离线可比结果。
- 本次关闭没有新增运行，也不把局部复算通过视为完整质量通过。

以下为原审查记录，保留不改。

对象：`docs/stage6/gs_quality_service_q1_report.md`、`output/s6/gs_quality_service_q1/`、任务 `task.patch`。只读复算，未启动 ROS/GPU/bag 或训练，未补跑，未改 `plan.md`、算法、参数、raw、标签或 Coder 报告。证据：`docs/stage6/gs_quality_service_q1_review_evidence/`。

## 1. 结论

| 项 | 裁定 |
|---|---|
| 复用/新跑的选择与记录 | **通过（部分复用，理由成立）** |
| 服务主表两项（分子、分母、W） | **通过**，独立复算一致 |
| 固定40 PSNR（主终点、交叉核对） | **通过**，逐图与汇总独立复算一致 |
| SSIM | **N/A 正确**：旧终点无 checkpoint/渲染，不可复算 |
| 最差5 排序 | **通过**（按 PSNR 升序） |
| 最差5 视觉初标 | **仅为诊断子集的非终点初标**，终点标签为 unknown；初标需用户确认 |
| 失败新跑的停止与报告 | **如实**，未补跑、未延预算、未换清单 |
| 任务 patch 边界 | **通过**，无开工前脏改动混入 |
| GS-Q1 质量验收 | **未完成**。同终点 SSIM 与视觉证据缺失，不能宣称质量通过 |

## 2. 复用与新跑

- **旧终点已有可用的标量读数**：`service_runtime_r1` 的 fixed40 40/40 valid、snapshot digest `1e710f78…`，与 `measurements.csv` 中的 digest 一致；R4 事件与服务计数也同 run、同终点。`kf_stop_gate` 同理（digest `3ae934f7…`）。这两组 PSNR 与服务数据可以直接复用。
- **缺项明确**：两个旧 attempt 目录下 `.pth` 与 `.png` 数量均为 0，因此 SSIM 与同终点渲染确实无法从快照复算。
- **新跑的授权依据**：Coder 记录的缺项是“SSIM/图像”，依据是计划中“仅在缺同终点产物时一次在线基线”。缺项是真实存在的，因此这次新跑在范围上有依据。但严格说，旧标量读数本身仍可用，新跑只用于补 SSIM/图像，这一点报告已注明。
- **新跑的配置**：`slam_cfg.json` 与旧服务运行的 268 个键除路径外完全一致。`opacity_reset_value=0.1`、`aux_depth_unknown_policy=skip`、`lambda_normal=0.05` 相同；D5 与动态清理项未启用。
- **新跑没有交付同终点产物**：固定40 在 `run_terminal_fixed40` 处被拒绝（`fixed-40 RGB watermark 138.137329 > arm 131.109601`）。`train_rc=1`，未重试，attempt 保留。

## 3. 服务主表（独立复算）

用原始 R4 `events.sqlite3` 独立计数（`docs/stage6/gs_quality_service_q1_review_evidence/independent_r4_recount.py`），与 Coder 分析器的结果一致：

| 运行 | W 起止（ns） | W 秒 | 指标1：有效完成/W 秒 | 指标2：首次有效更新≤1 s | 成熟未完成 |
|---|---|---:|---:|---:|---:|
| 主表 `service_runtime_r1` | t0=197311814811848，t1=197446266026365 | 134.451214517 | 465/134.451 = 3.4585 | 6/337 = 1.7804% | 215 |
| 交叉 `kf_stop_gate` | t0=136550502999794，t1=136684920974294 | 134.417975 | 419/134.418 = 3.1171 | 7/338 = 2.0710% | 221 |

核对点：
- t0 = `ready + 5 s`，t1 = `min(common deadline, run_end, measurement_stop)`，取 `measurement_stop`。两次运行都短于 deadline（0.418 s、0.451 s），因此 W 不完整，报告已注明。
- 指标1 分子为 `optimizer_completed` 中满足 `cuda_event_synchronize`、`finite_loss`、`effective_gradient` 且 step_token 去重后落在 W 内的数量，warm-up 的 15 次已排除。
- 指标2 分母为 `accept_train∈W` 且 receive ∈ `[t0, t1−1 s]` 的成熟 train occurrence。主表 339 − 2 = 337，交叉 341 − 3 = 338。成熟未完成仍在分母。
- `selected`、`optimizer_submit` 与 `sync` 计数未替代有效完成，符合要求。
- 原 95%/1 s 门为 fail，报告未新增门槛，正确。

## 4. 固定40 质量（独立复算）

主终点（`service_runtime_r1`，139.2037 s），由 `measurements.csv` 逐行复算：
- 40 行全部 valid，`metric_schema=rgb_sse_v1`，`n_elements=230400`，PSNR 与 `mse_rgb` 一致（`−10·log10(mse)`，峰值 1.0）。
- mean 14.5808，median 14.3576，pooled（由总 SSE 计算）14.4109，min 12.4109，max 17.7317。全部与报告一致。
- 最差5 按 PSNR 升序：ordinal 32、04、17、29、14，PSNR 12.4109、12.6708、12.8421、12.8904、13.3545，与报告一致。

交叉核对（`kf_stop_gate`，138.6000 s）：mean 14.1923，median 14.4886，pooled 13.9809，min 11.0010，max 16.1501，最差5 为 31、32、30、5、18。与报告一致。

## 5. 诊断子集（131.1 s，非终点）

- `diagnostic_failed_131s` 的 36 张是 fixed40 中 `rgb_progress ≤ 131.1096 s` 的图。我用旧终点的逐图水位复核，集合完全相同。缺的 36–39 水位为 132.5–138.1 s。
- 诊断子集的指标：PSNR mean 14.4281，median 14.2860，pooled 14.2476；SSIM mean 0.5500，median 0.5705。与报告一致。
- 这些数值来自不同的 map（38,931 Gaussians，131.1 s）且是 36 张子集，**不能与 14.58 dB 的 40 张终点比较**，也不能作为质量验收依据。
- 诊断子集的 PSNR 已包含全部 5 张主终点最差图，因此这 5 张的诊断值可用于看图，但不是终点值。

初标：
- 视觉核对：`worst5_32_68347d73_diag131s_compare_NOT_ENDPOINT.png` 显示全画面明显模糊、结构被平滑，初标“模糊;缺块”有依据。
- 终点标签为 unknown，正确。诊断图的初标只能作为 131.1 s 快照的现象，不能转为终点标签。
- 报告中“未观察到可分离的漂浮或动态残影”的判断成立，因为整体模糊使这两类无法区分。

## 6. 失败新跑的报告与一个缺陷

如实之处：
- 失败原因、`train_rc=1`、固定40 拒绝、未重试、保留 attempt、checkpoint 路径都在报告与 `analysis/failed_attempt.json` 中如实记录。
- 训练端日志确认：`[KF-E] fixed-40 terminal evaluation failed: ... (no frame deletion allowed)`。KF-STOP gate 在 deadline 前正常 CLOSED，D−ready = 139.869257 s，与预算一致。

需要记录的问题：
1. **退出码不一致**：`logs/run.exit = 0`，但 `run_result.json` 中 `ok=false`、`train_rc=1`。原因是 `scripts/gs_q1_online_quality.py` 的 `main()` 无论结果如何都返回 0。这不改变数据，但会让人误以为运行成功。
   - 最小修法：`run` 模式下 `result.get('ok')` 为假时返回 1，`prepare` 模式不变。不需要重跑。
2. **握手计数未解释**：`handshake_report.json` 显示 `published_total=11190`，期望 11718，缺 528 条，`published_total_matches=false`。这意味着新 attempt 的 bag 输入与冻结合同不完全一致，可能是 consumed 只到 131.1 s 的原因之一。报告只写了计数，没有说明这是偏离合同的记录，也没有标注它会削弱该 attempt 作为同终点证据的可比性。
   - 最小修法：在报告 §3.3 补一句“握手缺 528 条，未诊断，不用于比较”。不需要追加运行。

## 7. 任务 patch 边界

- `task.patch` SHA256 `85f98e5f…` 与 `task.patch.sha256` 一致。
- `train_slam.py` 在 `baseline/tracked_diff_baseline.patch` 中不存在，说明开工前是干净的，因此它的 21 行改动全部来自本任务。新增代码默认关闭（`--tmr_terminal_checkpoint_dir` 为空），不改训练、loss、窗口或停止规则。
- `docs/paper_evidence.md` 在 patch 中只有末尾新增的 §17，不含开工前的 §13–§16。`plan.md`、`review.md` 不在 patch 中。
- 新增脚本 `scripts/gs_q1_*.py` 在默认路径下只读或仅渲染已有 checkpoint，未启动训练。

## 8. 离线参照

在 tmr_preflight 与 output 的 json/md/csv 中，固定40 清单哈希（`be3dda86…`、`eb9b196a…`）只出现在 fixed40 清单与终点 manifest 中。没有找到同40 的原始 `train.py` 结果。因此“无”成立，不能作为质量上限。

## 9. 最多一个后续方向

在线训练机会不足（指标2 中 215 个成熟未完成，指标1 为 3.46 iter/s）与低 PSNR、诊断图的模糊/缺块现象一致，支持优先检查关键帧准入与每步开销（KF-P 方向）。但有两点限制：没有同40 离线可比结果，且新 attempt 的握手缺 528 条，它不能作为该方向的证据。在下一轮前，建议先确认该握手缺失是否影响在线训练机会，不把它直接归因于 KF-P。

## 10. 残留边界

- 服务两窗均不完整（短 0.418/0.451 s）。
- 旧终点无 SSIM 与同终点渲染；最差5 终点初标全部 unknown。
- 新跑失败，未重试，未得到同终点产物。
- 诊断子集为 131.1 s 的非终点结果，不能冒充固定40 主评或完整同终点基线。
- 初标需用户确认。
- 结论仅适用于 Dynamic01 该在线配置。
