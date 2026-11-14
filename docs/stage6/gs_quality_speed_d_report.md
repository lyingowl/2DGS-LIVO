# GS-Q6-D：D1 口径对齐、D2 三臂 RGB 续训、D3 生产速度对照

**范围。** 本报告执行 plan.md §12.8.49 的三项独立作业：D1 验收 40 帧同包前向、D2 固定 checkpoint 的 A/B/C 离线 RGB 续训、D3 同 S4 生产预算的 R4-off 在线吞吐。未修改 `plan.md`/`review.md`/`research/archive/legacy/review_history.md`/`docs/paper_evidence.md`，未执行结果后的在线优化分支，未 git commit/push。生产源码未修改；本轮只新增 3 个 task-local 脚本。旧正式质量状态与“主因未定”不变。

**输入。** 冻结 checkpoint `output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth`，sha256 `0bf04911…c5521`，iteration 2359，68,476 GS，active SH=2。D1 用原验收 40 帧包 `docs/stage6/s6_r3q1_acceptance_pack/` 与同 bag replay 位姿；D2 用 Q4 的 394 train + 40 eval 相机/GT；D3 用 S4 同 bag、同 normalized bag index、同 argv 形状。D2 的相机清单 sha256 为 `73894d61…f223b9`，fixed-40 manifest 为 `eb9b196a…d8d6e1`。

## 1. D1：同包验收 40 帧的终点前向

### 1.1 身份、位姿与旧时间协议

- 验收包 40 张 PNG 与 `output/s6/r3q0_ctl001/replay/keyframes/*.npz` 逐像素相同（40/40 `np.array_equal`）；相机 w2c/内参来自同 bag replay。S4 与 r3q0 同 bag，12 张完全同图帧的 w2c 最大差 <3e-7；另 28 帧没有独立 S4 pose 对照，只能核对同 bag 约定。
- 旧值来自 `output/s6/r3q1c_human_s{0,1}/prequential_eval.csv` 的 40 行 masked 记录；旧 run 的 `image_md5`、`ts` 与 replay 逐帧相同，mask 源为包目录下 `mdetector3:` 生成的 masks（旧 CSV `mask_source` 路径），**不是人工手绘 mask**。新旧 40 行的 `image_md5`/`ts` 差异为 0，逐 uid 的 static/dynamic/unknown/total 像素数差异也为 0。
- **旧协议是 prequential 流式首评，不是终点渲染**：旧 s0 首评 iteration 138–3855，s1 128–3842；旧 run 为 5000 iter、reset@3000、120k–248k 点的 r3q1c 在线 run；40 帧首评跨 iteration 138–3855，其中 **10/40 首评在 reset 后**。本轮是 S4 terminal iter 2359、68,476 点、reset 前的固定终点渲染。因此同包、同身份、同公式，但混有**不同训练 run、预算/点量、reset 前后和流式首评 vs 终点**，不能只称口径差。
- 与 S4 train 的重叠：12/40 完全同图同时间（15, 39, 47, 63, 71, 87, 95, 111, 159, 167, 183, 191）；20/40 同 uid 但不同帧（23, 119, 207, 215, 231, 255, 263, 287, 303, 311, 327, 335, 351, 359, 383, 399, 407, 423, 431, 447）；8/40 不在 S4 train（135, 143, 239, 279, 375, 455, 471, 479）。**D1 不是严格 heldout**，不称独立验收。

### 1.2 公式

逐图用 `utils.prequential_eval.evaluate_render_metrics`：渲染与 GT 先 clamp 到 [0,1]；`SSE` 在 float64 累加，`PSNR=-10*log10(max(SSE/n_elements,1e-12))`；`n_elements=3×有效像素`。full=全部像素，static=mask 0，dynamic=mask 1，unknown=mask 2 不计入 static；汇总同时给逐帧 mean/median/p10/min/max 与 pooled SSE/n_elements PSNR。旧 CSV 没有逐域 SSE，旧汇总只复算逐帧 PSNR 统计。

### 1.3 结果

新终点 40 帧（有效 40；dynamic 仅 18 帧有像素）：

| 域 | mean | median | p10 | min | max | pooled |
|---|---:|---:|---:|---:|---:|---:|
| full | 14.509 | 14.081 | 11.853 | 10.952 | 20.937 | 13.986 |
| static | 14.839 | **14.535** | 12.474 | 10.952 | 20.937 | 14.333 |
| dynamic | 12.499 | 12.283 | 9.531 | 8.645 | 17.011 | 11.903 |

旧 r3q1c（prequential，逐帧 PSNR 中位）：

| run | static | dynamic | full |
|---|---:|---:|---:|
| s0 | **17.140** | 12.007 | **16.267** |
| s1 | **17.253** | 12.145 | **16.192** |

配对差（新 − 旧，逐图）：

| 域 | s0 mean / median | s0 改善/下降 | s1 mean / median | s1 改善/下降 |
|---|---:|---:|---:|---:|
| full | −1.924 / −1.727 | 7 / 33 | −1.874 / −2.041 | 10 / 30 |
| static | **−2.656 / −2.434** | 6 / 34 | **−2.542 / −3.052** | 9 / 31 |
| dynamic | +0.472 / +0.519 | 10 / 8 | +0.565 / +0.190 | 10 / 8 |

像素数与旧完全一致：static 2,731,183、dynamic 340,817、unknown 0、total 3,072,000（dynamic 11.094%）。旧 static 均值 17.495/17.382、full 16.433/16.383、dynamic 12.026/11.934。

**判读。** 同一验收包、同一公式下，新终点中位比旧中位：static 约低 **2.6–2.7 dB**（14.535 vs 17.140/17.253），full 约低 **2.1–2.2 dB**（14.081 vs 16.267/16.192）。逐图配对（新−旧）的 mean/median：static s0 **−2.656/−2.434**、s1 **−2.542/−3.052**；full s0 **−1.924/−1.727**、s1 **−1.874/−2.041**；dynamic s0 **+0.472/+0.519**、s1 **+0.565/+0.190**。static 下降 **s0 34/40、s1 31/40**；最大下降 **s0 −8.28 dB（uid 383）**、最大上升 **s0 +4.33 dB（uid 455）**；s1 为 −8.02/+4.03。配对分布不一致，不是简单全局亮度/口径平移。旧 run 的 reset/点量/预算与流式协议混杂，因此只能登记：**同包终点前向明显低于旧流式首评，且协议不可完全对齐**；不能归因于纯口径，也不能归因于欠拟合/预算，不能称质量回退。该结果与欠拟合/预算方向**不矛盾**，但受上述混杂限制，不能作欠拟合或预算证据。

模型张量摘要前后不变（`model_unchanged=true`），checkpoint 未被写回；D1 用时 2.6 s。D1 入口没有单独打印 CUDA 探针或 wall-limit 预算检查：它以首次 `map_location="cuda"` 加载和 40/40 前向成功作为实际 CUDA 自检，预算由固定 40 帧清单约束；未为自检再跑一次前向。

## 2. D2：固定 checkpoint 的 A/B/C 三臂 RGB 续训

### 2.1 共同协议

- 每臂独立 `torch.load` 同一 checkpoint 并 `GaussianModel.restore`，恢复 Gaussian 与 Adam 状态；active SH=2；**固定 LR**：xyz 0.0005569591207353325、DC 0.0025、rest 0.000125、opacity 0.05、scaling 0.005、rotation 0.001；Adam betas=(0.9,0.999)、eps=1e-15；**opacity reset 关闭**；seed=0。
- 预生成 3,000 个 0..393 有放回均匀索引，三臂共用；三臂开始时重设 seed，保证 densify 随机流同起点。序列 hash `ace3324b…d3827e`。
- 损失统一 `0.8*L1 + 0.2*(1-SSIM)`，全图、不 clamp；无 LiDAR/normal/dist；指标统一 clamp 到 [0,1]。标准 Adam 路径：不可见点梯度置零；不新增在线源码。
- 在 local 0/500/1000/1500/2000/2500/3000 评测全部 394 train + 40 eval。step 0 三臂均逐图复现 Q4：PSNR/SSE/SSIM **最大绝对差 0.0**，mismatch 0。eval 的 `uid=ordinal`（与 Q4 一致），不是原始 uid；train/eval 图像 md5 交集 **0**，未用 eval GT 校准或泄漏。
- 原 checkpoint Adam step=**2340**；终点 A **5340**、B/C **5310**，实际增量 **3000/2970/2970**；终点 iteration 5359、active SH=2。
- B/C 拓扑日程：global 2359+step；`densify_from_iter=500`、`until=15000`、每 100 步；`densify_grad_threshold=0.0002`、`opacity_cull=0.05`、`percent_dense=0.01`、`extent=1.0`；global >3000 时 `size_threshold=20`。`extent=1.0` 是 S4 在线 densify 日志（1.0–1.1642）与实现的 1.0 下限；启动摘要见各 `summary_*.json`。
- 现有 `add_densification_stats` 已按 `denom` 归一化（`grads=xyz_gradient_accum/denom`），本轮未重复归一化。
- C：每个 train 相机独立 3×3 矩阵 + 3 维偏置，初始化 I/0；首个源时间 train 相机固定 I/0 为锚；Adam LR=0.001；正则 `0.001*(mean((M-I)^2)+mean(b^2))`。eval 不创建/拟合曝光，不读 eval GT；40 个 eval 相机按源时间在相邻 train 间线性插值，区间外取最近，关联 ID/权重见 `eval_exposure_association.csv`；raw/corrected 并列。

### 2.2 结果

| 臂 | 方法 | step0 eval | step3000 eval | step3000 train | final GS | Adam 更新 | 拓扑事件 | 墙钟 | PyTorch max_memory_allocated |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 固定拓扑 | 14.592 | **18.524** | **18.093** | 68,476 | 3,000/3,000 | 0 | 90.9 s | 218 MB |
| B | A + densify/prune | 14.592 | **14.976** | 15.148 | **760,881** | 2,970/3,000 | 30 | 83.0 s | 1,333 MB |
| C | B + 曝光 | 14.592 | raw **14.859** / corr **14.939** | raw 15.134 / corr 15.192 | **733,892** | 2,970/3,000 | 30 | 87.9 s | 1,295 MB |

表内显存为 PyTorch 进程内 `max_memory_allocated`，不是设备级峰值；不能与 D3 的外部 1 Hz 设备采样直接比较。

曲线（eval mean，dB）：

| step | A | B | C raw | C corrected |
|---:|---:|---:|---:|---:|
| 0 | 14.592 | 14.592 | 14.592 | 14.592 |
| 500 | 17.549 | 16.527 | 16.260 | 16.271 |
| 1000 | 17.933 | 15.640 | 15.803 | 15.833 |
| 1500 | 18.121 | 15.521 | 15.603 | 15.650 |
| 2000 | 18.482 | 15.251 | 15.303 | 15.361 |
| 2500 | 18.418 | 15.009 | 14.896 | 14.969 |
| 3000 | **18.524** | 14.976 | 14.859 | 14.939 |

逐图 step3000 − step0（eval / train）：

| 臂 | eval mean Δ | eval 改善/下降 | train mean Δ | train 改善/下降 |
|---|---:|---:|---:|---:|
| A | **+3.931** | 37 / 3 | +3.694 | 369 / 25 |
| B | +0.383 | 22 / 18 | +0.748 | 267 / 127 |
| C | +0.266 | 24 / 16 | +0.734 | 272 / 122 |

B/C 拓扑总量（30 次事件，global 2400–5300）：B clone 511,671、split 590,812、split 父点移除 295,406、opacity prune 73,776、world prune 41,067、screen 0、union prune 114,672；C clone 494,396、split 570,920、split 父点移除 285,460、opacity prune 73,762、world prune 40,823、screen 0、union prune 114,440。opacity/world 掩膜有重叠，不能相加；逐事件 `n_before+clone+split−parents−union=n_after` 闭合（B 68,476+511,671+590,812−295,406−114,672=760,881；C 68,476+494,396+570,920−285,460−114,440=733,892）。点数从 68,476 持续膨胀到 76 万/73 万，远高于 S4 在线同阶段约 6.8 万；B/C 在 500 步后持续下降，C 的曝光补偿只把 eval 提高约 +0.08 dB。

C 曝光范数（train 相机集合）：step500 mean ||M−I||=0.0031、mean ||b||=0.0018；step3000 mean ||M−I||=0.0131、max 0.0360、mean ||b||=0.0079、max 0.0214。C 实际曝光更新 **2,996** 次（锚点 uid 1 被采样 4 次时没有曝光更新）。补偿幅度小，且 corrected 仍比 B 低约 0.04 dB（同一 eval 集合），未见可见结构上的额外改善。

每臂均 3000/3000 步 loss/grad 有限；`finite_grad`/`grad_present` 只证明梯度张量存在且有限，不等于每个参数真实变化；参数值只有每 500 步 digest，不能称逐步核实。A 为 **3,000 次 Adam 更新**；B/C 为 **2,970 次**：densify 在 `optimizer.step` 前替换了六组参数张量，使该步全部梯度丢失、Adam 不前进。S4 在线同一路径也留下 18 次 densify + 1 次 terminal 的空步（Adam 2340 vs iteration 2359），所以 B/C 的 2,970 是路径一致结果，不是 D2 重置优化器。C 的 raw/corrected 指标、曝光关联、每相机尝试/更新次数、训练/评测分时、拓扑事件与最终 checkpoint 均在 attempt 目录。

### 2.3 判读与限制

- **A 明确改善**：固定 68,476 拓扑追加 3,000 次 RGB 优化，eval mean 从 14.592 升至 18.524（+3.93，37/40 改善），train 18.093；step0 逐图精确复现 Q4。这是离线 RGB-only、全量 394 帧、每帧 7.614 次尝试的结果；18/16 dB 是用户诊断参照，不是正式质量通过线。支持“固定拓扑追加 RGB 拟合有效”，预算/准入可列首要候选；不单独证明原在线预算为主因，也不称训练上限。
- **B 未显示额外收益**：同 3,000 次采样尝试（A 3,000 次 Adam 更新 / B/C 2,970 次）下 B 反而比 A 低 3.55 dB（eval），并过致密化到 76 万点；只否定本次具体 densify/prune 配置，不排除所有拓扑方法。B 的 prune 同时存在，不能把结果强称纯容量因果。
- **C 未显示额外收益**：corrected eval 14.939，仍低于 B 的 14.976、远低于 A；曝光范数很小，只否定本次具体 3×3+3 线性光度配置，不排除所有光度方法，不能支持其为主要候选。
- **重要混淆**：S4 在线实际还有 scheduled merge（merge_log 在 1000/1500/2000）与 opacity reset@3000；D2 按 §12.8.49 的 B 定义只启用 densify/prune，reset 关闭，未启用 merge。因此 B/C 的过致密化不能完全归因于“拓扑适应本身”，也可能来自缺失 merge/reset、extent 固定 1.0 与全量 394 帧采样；不能称完整在线拓扑复刻或纯容量因果。该限制不改变 A 的固定拓扑读数，但限制 B/C 的机制解释。
- D2 是 RGB-only、全量 394 有放回、非在线滑窗/深度/normal 的原配置；不能把 A 的改善单独归因为原在线预算不足，也不能把它当作在线训练上限。

## 3. D3：R4-off + lockfree 生产配置吞吐（exact 在 S4 已开）

### 3.1 启动与配置

- 唯一 attempt `d3/attempt_20261102T024107Z`，publisher/train rc=0，handshake `complete` 11,190/11,190，release 11,190；未重跑。
- 同 S4 argv 形状与 normalized bag index；R4 关闭（无 `--tmr_r4_dir`），`--lockfree_dedup` 开，`use_exact_vectorized_dedup=True`、`use_vectorized_dedup=False`；**exact 在 S4 已开**，与 S4 相比变化的去重项是 lockfree。`--provider_new_frame_priority_n 1`、`--tmr_provider_priority_without_r4`、`--tmr_submit_ledger`、`--tmr_stop_gate`、`--tmr_stop_gate_r3_only`、margin 0.5；window 32、reset 0.1、size prune 3000。实际参数见原 attempt 的 `analysis/summary.json.actual_parameters` 与 `slam_cfg.json`；包级 `analysis/d3_summary.json` 是修正后的派生标签副本。
- 明确保留的插桩：R3 逐事件、stop gate、lifecycle CSV、pair_live、submit ledger；这是“生产参数配置的带 R3/生命周期/pair_live 测量运行”，不是无插桩生产上限。
- train.log 实际出现 `provider priority requested without R4`：N=1 lifetime attempt cap、之后 legacy selector；统计 attempted 32/completed 0。旧 R4-off 接线未被 S4 主运行验证，D3 是首次主运行验证该分支；S4 为 R4-on，不能把 D3 当纯 R4 单变量。
- 预算：140 s 输入、ready+160 s、hard 170 s、margin 0.5 s。publisher 额外显式 `--ready-timeout 120`、`--subscriber-timeout 60`（旧 probe 的 ready timeout 是启动问题，不是训练预算）。CPU 预检通过 R4-off/priority/stopgate 与 `R3Probe.ready_monotonic_ns` 绑定检查（`cpu_check.json`），未依赖失败后重试。
- 未恢复 R4/ATS 逐事件 tap；保留生产 R3 出口与既有 post-step CUDA synchronize。没有新增每步 GPU 同步。GPU 显存由训练循环外的 1 Hz pynvml 采样。

### 3.2 吞吐

W = ready+5 s → min(common deadline, train\_exit) = **155.0 s**（no R4 measurement_stop；S4 为 **154.627 s**）。R3 `optimizer_completed` 总 2,063，W 内 2,012，唯一 step 2,012；completion evidence 为既有 `torch_cuda_synchronize`。

| 指标 | 读数 |
|---|---:|
| S4 有效 receipt（既有裁定） | **14.6805** |
| D3 R3 唯一 step 代理 | **12.981** |
| D3 R3 completion 代理 | 12.981 |
| D3 循环吞吐（fps_log 首末 `n_iters_total` / wall） | **13.013** |
| 代理 vs S4 有效 receipt | **−1.700 / 0.884（−11.6%）** |
| **独立 loop-vs-loop：S4** | **14.7966** |
| **独立 loop-vs-loop：D3** | **13.0131** |
| **loop-vs-loop Δ / ratio** | **−1.7836 / 0.8795（−12.05%）** |
| 最后 5 s 滚动窗口 fps | 20.8（仅事件记录，不作同窗口结论） |

**缺证。** R4 off 没有 S4 的 effective-gradient 完成 receipt、逐步 finite-loss 标志与 step_token；本轮只证明唯一 step、GPU 完成、loss_log 206 行全部有限，不能证明每步有效梯度。因此 12.981 是 R3 代理，不称与 S4 同口径“有效 iter/s”；13.013 也不是 S4 的 14.6805。exact 在 S4 已开，不构成变化；变化的去重项是 lockfree。只有 R4-off 与 lockfree（以及 priority fallback）改变，只识别生产配置组合，不拆分单因子。

**独立 loop-vs-loop（Reviewer 复算，可直接引用）。** 两臂都用 fps 首行末（ready+5 s）到末行（terminal/run end）的 `n_iters_total` 差：D3 首行 iteration 52 / n=51 / wall 1793587291.112，末行 2063 / n=2063 / wall 1793587445.726，dn **2012**、dt **154.614 s**、**13.0131 iter/s**；S4 首行 71 / n=70 / wall 1793455821.480，末行 2359 / n=2358 / wall 1793455976.110，dn **2288**、dt **154.630 s**、**14.7966 iter/s**；差 **−1.7836 iter/s**、ratio **0.8795**、**−12.05%**。边界取法：首行是 ready 后第一个 5 s 桶，末行 terminal/run end；未做跨 run epoch 映射，只用各 run 内部首末差。近似：5 s 桶、S4 早 0.373 s 结束、S4 loop 含 18 个无 receipt 的 iteration 而 D3 `skipped=0`、不同 boot/不同 R4 配置。该数支持“慢的方向和量级”，不构成严格同口径回退证明；只称生产配置组合差，不拆 R4/lockfree/priority。

### 3.3 同窗口阶段定位

各 run 自身 W 内 loss_log（每 10 步）的**未配对算术均值**对比；D3 **201 行** vs S4 **228 行**，iteration 窗 **52–2063** 与 **71–2358** 不同：

| 阶段 | D3 mean (s) | S4 mean (s) | Δ (s) |
|---|---:|---:|---:|
| iter_total | 0.0776 | 0.0666 | **+0.0110** |
| render_loss | 0.0450 | 0.0331 | **+0.0119** |
| backward | 0.00404 | 0.00406 | −0.00002 |
| densify_merge | 0.00185 | 0.00175 | +0.00010 |
| optimizer_step | 0.02669 | 0.02769 | −0.00101 |
| data_wait | 0.0 | 0.0 | 0.0 |
| dynamic_prune | ~2.2e-6 | ~2.4e-6 | ~0 |

最大增量在 `render_loss_sec`（+11.9 ms/iter），`optimizer_step_sec` 反而略低；net `iter_total` +11.0 ms。该分解只能说明各 run 自身 W 内 render/loss 段是最大观测差，不能从现有日志拆分 raster/CPU prep/争用等子原因，也不把 R4-off 或 lockfree 单独归因。

### 3.4 源水位、显存与终点

- 水位必须分列：pair_live `received_rgb` **2,797**、`received_odom` **2,798**、pairs 2,789、accepted **471**（394 train + 77 test）、rejected **2,245**、flushed **73**；identity probe frame **471**、drop **2,245**；lifecycle entry **394 train**、exit **362**、holdout **77**、selected/optimized 各 **2,063 次更新事件**、in_window_at_end **32**；frame_lifecycle 共 **471 帧（394 train + 77 test）**、total updates **2,063**。最大源进度 received/selected/optimized 均为 **139.918805 s**，dropped **139.898663 s**。**471 是接纳侧 identity/decision 计数，不是 RGB received**；最大水位可相同，但分母不能混。
- 最终 iteration 2,063，terminal checkpoint `terminal_002063.pth`；fps_log 最后点数 63,065。stop gate 终点 `valid=true`、`active_at_cutoff=0`、`completion_after_d=0`、`completion_after_c=1`、`rejected=2`。
- GPU 采样 173 次：device-wide memory used max **3,107.193 MB**、mean **2,089.763 MB**；utilization max 53%、mean 30.9%。这是 1 Hz **设备级外部采样**，不是进程峰值，不能与 D2 的 PyTorch `max_memory_allocated` 直接比较。
- `[S4_TIMING]`：extend lock hold 15,949.257 ms / 2,768 次；NVML `None`（R4 off，符合预期）。该累计含墙钟近似，不与 S4 的 30,446 ms 直接比较。

**判读。** 生产配置（R4 off + lockfree；exact 在 S4 已开）本轮未恢复到 S4 的 14.68，更未证明进入历史 17–21 Hz；同窗口最大增量在 render/loss 段。方向在代理（−1.70/11.6%）与独立 loop-vs-loop（−1.784/12.05%）两种算法下一致，但这是两次运行、不同 boot、R4-on vs R4-off+lockfree+priority fallback 的组合差；没有每步有效梯度 receipt，不能称“生产速度回退 11.6%”已证明，也不能拆单因子。最后 5 s 的 20.8 只是滚动窗口，不用于通过线或同窗口结论。

## 4. 失败、缺证与未执行项

- D2 第一次作业的 C 臂在 arm 启动即因脚本 `torch` 作用域缺陷失败（0 step），A/B 已完成；修复后仅续跑 C，A/B 未重跑。这是本轮唯一一次实现/启动故障续跑；没有因结果差、OOM 或 NaN 重跑，也没有改 D2 参数。
- D1 旧值不是终点协议；D1 不称严格 heldout。旧 CSV 无逐域 SSE，旧汇总只复算逐帧 PSNR。
- D2 B/C 未启用 S4 在线实际存在的 merge 与 opacity reset；这是按 plan 的臂定义执行，但限制机制解释。D2 未做 A 终点启动 B/C；每臂均从原 checkpoint 恢复。
- D3 没有 R4 有效梯度/逐步 finite-loss/step_token；12.981 是代理。变化的去重项是 lockfree（exact 在 S4 已开）；R4-off 与 lockfree/priority fallback 不拆分。D3 保留 R3 逐事件、stop gate、lifecycle、pair_live、submit ledger 插桩，是带测量运行而非无插桩生产上限；旧 R4-off 接线未由 S4 主运行验证，D3 是首次主运行验证。没有重开 R4/ATS 逐事件 tap，也没有为同口径再跑 R4-on 臂。
- 未执行结果后的在线优化分支；未改生产源码；未写 plan/review/paper_evidence。

## 5. 下一单点候选（仅建议，待独立审查与 Planner 派发）

D2 的 A 臂清楚支持“追加 RGB 优化/预算”方向：固定拓扑 3,000 次更新把 eval 从 14.592 提升到 18.524，37/40 改善，且 step0 精确复现 Q4。B/C 不支持本轮具体拓扑适应或曝光方案作为首选，但不排除所有拓扑/光度方向。D1 的旧 run/协议混杂不能作为正/反证据；D3 不是该候选的干净服务基线（R4-off priority fallback、带 R3/lifecycle/pair_live 插桩、无 R4-on 同预算臂）。因此若审查同意，**下一单点候选是预算候选**，具体化为：在既有 window 32/首更策略下，把 train 帧准入限制到 ≤0.7 train 帧/s，与 S4 比较固定 40 及冻结末段 train 集合的 PSNR、实际每帧更新分布和服务成本；0.7≈14.68/20 只是平均预算估算，不保证每帧 ≥20。拓扑候选（先查可见次数归一化，再二择一）和光度候选暂不并行派出。该候选未执行，等待本轮独立审查后再由 Planner 具体化。

## 6. 交付物

- 输出：`output/s6/gs_quality_speed_d/`；D1 `d1/attempt_20261102T023249Z/`；D2 `d2/attempt_20261102T023330Z/` + `d2/attempt_20261102T023649Z_c_retry/`；D3 `d3/attempt_20261102T024107Z/`；汇总 `analysis/`。
- 代码：`scripts/gs_q6d_d1_acceptance.py`、`scripts/gs_q6d_d2_offline_arms.py`、`scripts/gs_q6d_d3_speed.py`（均为新增 task-local，未改生产源码）。
- 差分/哈希：`task.diff`/`task.patch`、`provenance.json`、`SHA256SUMS.txt`；返修前版本归档在 `legacy_v1_20261102/`。
- 包级 `analysis/d3_summary.json` 是修正派生标签副本（`accepted_identity_frames` + `pair_live.received_rgb` + `correction`）；原 attempt 的 `analysis/summary.json` 保留旧标签未改。本次返修未新增 GPU/CUDA 查询、训练、渲染、ROS/bag 或 attempt。
- D2 C 的 raw/corrected、曝光关联、每相机次数、拓扑事件、最终 checkpoint 在各臂目录；图像仅原最差 5 + 既有邻 train 的 step0/step3000 小图。
