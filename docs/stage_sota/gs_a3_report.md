# GS-A3：S1 截断轴动量清零 + MF_fix 严格 ROI 掩膜/实时观测源过滤，C1→S1→S1+MF_fix 三臂报告

- 计划：`plan.md` §15（用户已批准）。本轮在同冻结 B11 配置上只跑 **3 条在线臂**：
  `C1 = B11/A2 控制`、`S1 = C1 + 尺度双限/截断轴 exp_avg 清零`、
  `MF = S1 + MF_fix(1) 严格 ROI 掩膜 + MF_fix(2) 实时观测源过滤`。
- 统一 **seed 1**、同一 140 s 源预算（ready 后 160 s deadline / 170 s hard）。
  三条被采纳臂各自从零初始化，未复用 checkpoint，未离线续训，未扫参，未加第四臂；
  但**实际有 4 个已优化 attempt**：首个 C1 attempt 已完成 11 步优化并落盘
  `terminal_000011.pth`，随后才从头重跑 C1，明确违反“已优化失败不重跑”合同。
  因此本轮**不能称“预算/协议全部符合”**，也不能把首 C1 说成 pre-start 失败。
- 源：`output/stage_sota/gs_a3/source/repo`（A2 冻结源拷贝 + 3 个默认 OFF 的 A3
  模块）；新功能默认 OFF，C1 的 `slam_cfg.json` 中 A3 开关全部为 false。
- 输入：复用 A2 全段 2800 帧 `semantic_detections.json`、A2 冻结 40/98 评测身份与
  person-mask/SSIM 算子；fixed40 manifest 在训练侧仅用于排除观测队列中的 test/
  fixed40 身份，评测侧复用 A2 冻结 manifest。
- **结论先行：三条被采纳臂都完成了 140 s 训练窗口，但主验收未通过，且运行协议有
  违规。** S1−C1 框外域 PSNR **+0.340 dB**（目标 >+1.0）、SSIM **+0.0151**
  （目标 >+0.03）；MF−S1 框外域 PSNR **+0.245 dB**（过 +0.2），SSIM **−0.0006**
  （目标 ≥+0.005），且末段 98 帧框外域 PSNR/SSIM 均下降，ghosting 未见一致减少。
  MF 的源过滤 **dt≤0.1 s 匹配率仅 74/2740 = 2.70%**（目标 >80%），实际拒点 **0**。
- 临时独审（agy Gemini 3.8 Flash）已完成数值算术复核：复算与本报告逐位一致；
  实现/时序裁定为 RESTRICTED，预算/协议裁定为 VIOLATION；视觉有改善也有伪影；
  **主验收未通过**。本轮不改数值、不重渲。
- 本版为独审后**报告勘误**：只改本文件文字，不改数值、源码、原始 CSV 或渲染；
  按 `docs/stage_sota/gs_a3_review.md` 修正协议/预算、MF W 窗口、SSIM 语义和归因边界。
- 未改 `plan.md`/`review.md`/A2 历史原始结果；未 commit/push；未派代理。

## 1. 运行与预算

| 臂 | 有效 attempt | 状态 | progress | 训练窗 | 训练帧/测试帧 | 终端 iter | 终点点数 | iter_ms 中位 | GPU 峰值 |
|---|---|---|---:|---:|---|---:|---:|---:|---:|
| C1（采纳） | `20261105T121506Z_c1_rerun` | ok（train_rc=0, pub_rc=0） | 139.899 s | 168.124 s | 82 / 235 | 3083 | 168,444 | 51.24 ms | 2470 MB |
| S1 | `20261105T121819Z_s1_rerun` | ok（train_rc=0, pub_rc=0） | 139.899 s | 166.911 s | 82 / 236 | 2955 | 265,426 | 56.23 ms | 2308 MB |
| MF | `20261105T122130Z_mf_rerun` | 训练完成，wrapper result 缺失、W 窗早退（见 §6/§7） | 139.899 s | 146.357 s | 82 / 236 | 2570 | 260,819 | 55.18 ms | 2111 MB |
| C1（首跑，未采纳） | `20261105T115947Z_c1` | 外部中断；已完成 11 步优化 | — | — | — | 11 | — | — | — |

- **实际有优化的 attempt 共 4 个**（首 C1 + C1 重跑 + S1 + MF），不是 3 个。首 C1
  在 11 iter 时已保存 `terminal_000011.pth`，之后从头重跑 C1；这是明确的协议违规，
  不能记作 pre-start 失败。三臂采纳结果不受该 checkpoint 复用影响，但“已优化不重跑”
  的合同已被破坏，预算也不能称全部合规。
- 三条采纳臂 test 帧更新数均为 **0**，train/test 的 image MD5 交集均为 **0**；每臂
  82 个 train 帧都至少获得一次有效更新。
- 训练窗按 `publisher.log` 首条日志到 `train.log` 最后一条日志计；**采纳三臂**的
  GPU 训练窗合计 **481.392 s**。C1/S1 的 wrapper `entry_wall_sec` 分别为
  177.376 / 176.713 s。该合计**不含**首 C1 的 11 步 abort 时间和重跑开销，因此不是
  本轮全部 GPU 墙钟。MF 的 146.357 s 较短来自启动/握手等待差异；三臂训练 progress
  都是 139.899 s，但 MF 的 W 统计窗口只有 136.143 s，**不能视作与 154.6 s 等同完成**。
- 三条采纳臂的 `loss_log.csv` 首次记录 iteration 均为 **10**（记录节拍；不声称是
  精确第一次 `optimizer.step()`）。B5 历史回放：C1 605 / S1 535 / MF 441 次 selected。
- 三条采纳臂的 bag progress 都停在 139.899 s，未触碰 160 s deadline；这只能说明
  采纳臂的训练进度，不抵消首 C1 已优化后重跑的协议违规。

## 2. 端点质量（冻结 40 帧 / 末段 98 帧，A2 同身份、同 mask/SSIM 算子）

> “框外”指 A2 冻结算子的背景代理域：SSIM 用 11×11 valid 卷积，只以
> `inner = background[5:-5, 5:-5]` 的中心点取值，即中心落在“人框 5 px 膨胀后”
> 的背景 mask 内；该膨胀核为 11×11。中心点避开了原始标注人框，但不保证整个
> 11×11 窗口都在冻结膨胀背景域内。该语义限制按独审保留，数值不重算、不重渲。

| 臂 | fixed40 框外 PSNR | fixed40 框外 SSIM | fixed40 全图 PSNR | fixed40 全图 SSIM | 末段98 框外 PSNR | 末段98 框外 SSIM |
|---|---:|---:|---:|---:|---:|---:|
| C1 | 17.8413 | 0.57845 | 17.2564 | 0.57996 | 17.5087 | 0.54802 |
| S1 | 18.1815 | 0.59356 | 17.4049 | 0.59512 | 18.0573 | 0.56673 |
| MF | 18.4269 | 0.59296 | 17.3433 | 0.59158 | 17.7967 | 0.54811 |

配对逐图差（40 帧 fixed40；末段 98 帧）：

| 比较 | 域 | ΔPSNR 均值 ± SE | 胜/负 | ΔSSIM 均值 ± SE | 胜/负 |
|---|---|---:|---:|---:|---:|
| S1−C1 | fixed40 框外 | **+0.3402 ± 0.1965** | 23/17 | **+0.01511 ± 0.00628** | 27/13 |
| S1−C1 | fixed40 全图 | +0.1485 ± 0.2318 | 19/21 | +0.01516 ± 0.00600 | 27/13 |
| MF−S1 | fixed40 框外 | **+0.2455 ± 0.1823** | 24/16 | **−0.00061 ± 0.00490** | 23/17 |
| MF−S1 | fixed40 全图 | −0.0616 ± 0.1865 | 22/18 | −0.00354 ± 0.00497 | 23/17 |
| S1−C1 | 末段98 框外 | +0.5486 ± 0.1338 | 65/33 | +0.01870 ± 0.00390 | 67/31 |
| MF−S1 | 末段98 框外 | **−0.2607 ± 0.0945** | 35/63 | **−0.01860 ± 0.00350** | 27/71 |
| MF−S1 | 末段98 全图 | **−0.8280 ± 0.1069** | 18/80 | **−0.02440 ± 0.00350** | 21/77 |

- **S1−C1 未达到 +1.0 dB / +0.03**。仅 +0.340 dB / +0.0151；方向一致但效应量约为
  目标的 1/3–1/2。A2 的历史参考（seed 0）为 C 17.2166/0.55603、
  S 18.4850/0.60516；A3 的 S1 含截断轴 `exp_avg` 清零，**不是 A2 S 的同配置**，
  因此不能把 A3/A2 差异当作纯跨 seed 复验，也不能把差距归因于 headroom 或 seed。
  本报告只陈述本 seed、本配置下的观测。
- **MF−S1 只过 PSNR 阈值，未过 SSIM 阈值**；末段 98 帧框外域和全图均下降。
  fixed40 均值的小幅 PSNR 增益并非一致改善：A2 冻结最差帧 08/09/23 的框外 PSNR
  分别从 S1 的 16.035/17.211/14.855 升到 MF 的 19.378/20.341/17.689，但
  21/22/26/28 从 18.896/18.018/15.134/16.279 降到 17.456/17.764/15.008/17.046。
  因而“减少 ghosting”不能作为整体结论；这里的 SE 只用于描述逐图差的离散度，
  不构成总体显著性推断。
- 人物域（由 full−bg 的 SSE/像素数复算）pooled PSNR：fixed40 C1 13.172、S1 12.797、
  MF 11.422；末段 98 C1 13.056、S1 12.529、MF 11.360。MF 的人物域重建更差，方向
  与“训练掩膜排除了人物区域”一致；但本轮没有隔离掩膜、时序、更新预算等中介，
  不能据此单独断言原因。
- **SSIM 算子的语义限制**：A2 冻结算子使用 11×11 valid 卷积，并以
  `inner = background[5:-5, 5:-5]` 只检查窗口中心落在“人框 5 px 膨胀（11×11
  kernel）后的背景 mask”内；中心点避开了原始标注人框，但**不保证整个 11×11
  窗口都位于冻结膨胀背景域内**。因此“框外域”应理解为冻结膨胀背景代理域，
  原合同语义受限，不能称完整严格通过。本轮不改变该算子、不重渲、不修改已有数值。

## 3. S1：尺度双限与截断轴动量清零

- 每个真实 `optimizer.step()` 后都在同一 `gaussians_lock` 内执行 0.25 m 硬裁剪；
  只对 **裁剪前物理尺度 >0.25 m 的轴** 清零 `exp_avg`，写回同一 `_scaling`；
  `exp_avg_sq`、`step`、其他轴、其他参数均不动。这里的判定量是“被截断前已经
  超过 0.25 m 的轴”，不是“裁剪后仍超过 0.25 m 的轴”。
- S1 账本：2,863 个真实 step，每个 step 都有命中；命中 **66,324 行 / 69,862 轴**
  （axis0 37,355、axis1 32,507）；其中 **69,779 个轴**的 `exp_avg` 非零并在裁剪后
  清零（99.88%）；全部 step 记录 `adam_nonzero_after=0`、
  `exp_avg_sq_unchanged=True`、`step_unchanged=True`。
- step 前最大物理尺度 0.375 m（中位 0.2515 m），step 后最大恒为 **0.250000 m**；
  2,863 条记录无一条 `max_after > 0.25`。终点 checkpoint 复算：S1 265,426 行
  `exp(scaling)` 最大 **0.25 m**，>0.25 m 的轴 **0**；C1 同口径最大 **21.125 m**，
  27,489 行 >0.25 m。这直接证明终点状态满足运行侧上限，并显示控制臂确实存在
  超大 surfel。
- 出生侧：S1 2,009 次 bootstrap/extend 记录，命中 75,378 行 / 150,756 轴，裁剪前
  最大 17.896 m（MF 为 21.752 m）；代码写回 `<=0.15 m`。账本只记录裁剪前分布，
  **没有单独保存出生后的快照**，因此本报告不把“出生后 ≤0.15 m”写成直接观测，
  只写成代码路径 + 命中计数；终点 0.25 m 上限是直接观测。
- 代价：S1 终点 265,426 点（C1 168,444，+57.6%）；iter_ms 中位 56.23 vs 51.24 ms。
  点量增加和尺度裁剪同时变化，不能把 +5 ms 单独归因于 clamp；本轮没有 isolate
  clamp 的微基准。

## 4. MF_fix(1)：严格 ROI 因果训练掩膜

实现：`M = dilate5(person boxes) ∩ [(rRGB > 0.10) OR geom_high]`；
`geom_high` 复用 A2 的 alpha≥0.8、有限正深度、LiDAR 有限且同源 `dt≤0.1 s`；
无框 → 全零；删除 `fallback_cc` 与框外几何并集；框外恒 0。RGB L1、masked SSIM、
normal/dist 正则和 LiDAR depth 损失均按 `static_pixel_mask` 排除并按有效支持归一。

实测（MF，2,570 条 train 掩膜记录）：

| 项 | 值 |
|---|---:|
| 触发帧（pixels>0） | 1,209 / 2,570 = **47.04%** |
| cache 状态 | hit_boxes 1,209；hit_empty 1,361；missing 0 |
| 触发帧面积均值 / 中位（触发步分母） | **19.37% / 17.26%** 全图 |
| 触发帧面积 p10 / p90 / max | 2.42% / 35.56% / 50.55% |
| 全部训练步面积均值（含 1,361 步 no_box=0） | 9.11% |
| 面积落在 2–8% 的触发帧 | **23.6%**；>8% 的占 **72.5%** |
| 框外 mask 像素总数 | **0** |
| 框内 mask 像素总数 | 17,985,611 |

- **面积口径必须分清**：19.37% 是**触发步**（1,209 步）的均值；全部 2,570 步的均值
  是 **9.11%**（含 1,361 步无框零掩膜）。2–8% 是计划中的机制预期，不是强制裁剪
  面积；实测触发步面积明显高于该预期（72.5% 的触发步 >8%），报告只陈述这一事实，
  不给“显著”或因果推断。
- 掩膜样本（`results/figures/mask_samples.jpg`）可见蓝色掩膜覆盖人物框内的墙面、
  地面和背景；框外为 0 的硬约束成立，但框内过宽。无框帧确实返回全零，未使用任何
  全图 fallback；`mask_outside_roi_total=0`。
- 训练质量后果见 §2：fixed40 框外 PSNR 小升、SSIM 持平/微降；末段 98 帧框外和全图
  下降，人物域 PSNR 更低。端点差值是掩膜、时序、更新预算等的总效果，不能把
  fixed40 均值增益单独宣传为掩膜稳定改善。

## 5. MF_fix(2)：实时观测队列与源点过滤

实现：观测队列在 `CameraProvider` 的 pose 有效性 + 冻结 split 解析之后、
train rate limit/window 采样之前写入；保留最近 2 s 源时间，只收非 test /
非 fixed40 的 **已到达** RGB 观测；队列按 source time 排序，并检查 `arrival_mono`
因果水位。过滤线程取最近已到达观测，要求 `|cloud_ts−obs_ts|≤0.1 s`，在当前地图/
实时位姿渲染深度，仅拒绝 ROI 内、渲染深度有效且 `alpha≥0.8`、`z≤z_render+tau_z`
的点；bootstrap、warmup（前 50 有效步）、无观测、无框、无深度均放行并记 unknown。

实测（MF）：

| 阶段 | clouds | points |
|---|---:|---:|
| `clouds_seen`（全分母） | **2,740** | 3,912,208 |
| bootstrap_no_map | 1 | 543 |
| warmup（<50 有效步） | 76 | 102,511 |
| dt≤0.1 s 匹配 | **74** | 95,328 |
| 其中无框 | **74** | 95,328 |
| 有框 | 0 | 0 |
| 有可用几何深度（`clouds_geom_valid`） | 0 | 0 |
| 实际进入 render 的 cloud | **0** | — |
| 实际拒点 | **0** | 0 |

- **dt≤0.1 s 匹配率 = 74 / 2,740 = 2.70%**，远低于 >80% 目标；即使以“非
  bootstrap/warmup”为分母也只有 74/2,663 = 2.78%。
- 队列本身工作：offered 1,129，stored 19，skipped_test 236，skipped_fixed40 0
  （fixed40 身份在冻结 split 中已按 test 跳过），evicted_age 874，malformed 0。
- **根因是点云消费积压导致的时钟失配，而不是仍在使用随机旧训练帧**：
  `cloud_ts` 与最近已到达观测的 `|dt|` 从约 0.5 s 增长到 **28.6 s**（独审复算
  28.59 s；cloud CSV 的 dt 最大 28.82 s；见 `results/figures/source_filter.png`）。
  队列硬编码 `max_age_sec=2.0 s`；当消费滞后 >2 s，匹配当前 cloud 时刻的相机帧
  早已被移出队列，`nearest()` 只能退化到最旧残留帧，dt 被迫等于滞后量并全部超门。
  74 个匹配云集中在第 78–187 个 cloud（bag progress 约 2.3–4.9 s），当时 22 帧
  相机画面确实无人物框，所以按规则放行；人物进入后管线已滞后 >2 s，源过滤断裂。
- **归因限制**：源过滤在整臂中实际拒点 0、render 0；MF 与 S1 的端点差异是掩膜、
  训练/更新预算（MF 的 W 窗 136.143 s vs S1 154.635 s）、时序等复合的总效果，
  **不能只归因于掩膜，也不能归因于源过滤**（后者没有执行）。点云消费滞后的具体
  构成（采样、体素化、锁等待各占多少）本轮没有隔离计时，不能把 28.6 s 归因到
  单一环节；只能确认消费速率低于 1× 回放的观测事实。
- 由于 `render_calls=0`，**没有生成 source-projection dump**；本轮无法用投影图
  证明源过滤的误删/保留位置。C1/S1 的源过滤为 OFF，本来也没有该图；MF 则是
  “应生成但因 0 次 render 而没有”，不是“零误删”的成绩。
- 本实现没有改 GS admission、0.7 Hz 准入、时间戳或 dt 门；cloud 队列/训练频率
  也未改。匹配失败是冻结回放/消费节拍下的真实结果。

## 6. 有效服务吞吐与代价

按 B1/B11 既有口径（`_service_gate_95` 窗口 + R4 `optimizer_completed` 的
`cuda_event_synchronize`/finite_loss/effective_gradient，按 `step_token` 去重）：

| 臂 | W（窗口内唯一有效完成） | 窗口 | W/s | 备注 |
|---|---:|---:|---:|---|
| C1 | 2,974 | 154.616 s | **19.235** | R4 light |
| S1 | 2,826 | 154.635 s | **18.275** | R4 light |
| MF | 2,448 | 136.143 s | **17.981** | R4 light；窗口较短 |

- 全部审计为 `audit_mode=light`，`parameter_change_verified=false`：完成数是真实
  GPU 完成，但**不是字节级参数变更验证**。
- **MF 的 W 窗口只有 136.143 s，短于 C1/S1 的 154.6 s**：其 R4/bag 发布在
  140.5 s 后通信中断，窗口提前结束约 18 s。因此 MF 只能按“有限窗口 + 缺失 wrapper
  exit”做有限接纳，**不能与 C1/S1 的 154.6 s 窗口视为等同完成**；本报告只按实际
  窗口报告 rate，不把窗口差异解释成吞吐提升/下降。
- 新 render 成本：源过滤 **0 次 render / 0 ms**（因为无 cloud 通过 dt/有框门）。
  掩膜 masked-SSIM 的额外 erosion/max-pool 未单独计时；MF iter_ms 中位 55.18 ms
  与 S1 56.23 ms 的差仅描述观测，不据此宣称成本下降或上升。
- GPU 峰值：C1 2,470 MB、S1 2,308 MB、MF 2,111 MB（6 GB 卡内）。
- 采纳三臂的 GPU 训练窗合计 **481.392 s**（C1 168.124 + S1 166.911 + MF 146.357）；
  该数**不含**首 C1 的 11 步优化与随后从头重跑的开销，不能当作本轮全部 GPU 墙钟。

## 7. 失败/中断与证据完整性

1. **协议违规（首 C1 已优化后重跑）**：`20261105T115947Z_c1` 不是 pre-start
   失败；它已完成 **11 步优化**并保存 `terminal_000011.pth`，随后因外部连接重置
   终止。之后 C1 从零重跑 `20261105T121506Z_c1_rerun`（status=ok）。这违反
   “已优化失败不重跑”合同：实际有优化的 attempt 是 **4 个**，不是 3 个；本轮不能
   宣称预算/协议全部符合。首跑 checkpoint 未被复用于任何采纳臂，但违规事实保留。
2. **MF 的 wrapper result 缺失 + W 窗早退**：`20261105T122130Z_mf_rerun` 的在线
   训练完成了 139.899 s progress，保存了 `terminal_002570.pth`，
   `handshake_report.json` 为 `phase=complete / failure=null /
   published_total=11190`，`train.log` 有 `Training complete.`；但外部连接重置在
   b6 wrapper 写 `run_result.json` 前杀死了 wrapper，exit code 未观测。MF 的 R4 W
   窗口只有 136.143 s（C1/S1 154.6 s），不能视作等同完成。该 run **没有重跑**
   （已优化、已消费产物）；`run_result.reconstructed.json` 仅从日志重建，明确标注
   `train_rc/publisher_rc=null`，并只做有限接纳。
3. `20261105T115947Z_mf` 与 `..._s1` 是 prepare-only 目录（未启动训练），不作为臂。
4. 本轮未生成 source-projection dump（原因见 §5），因此“已看图验证源过滤投影”
   这一项**不成立**；固定 8 帧的 GT/C1/S1/MF/diff/person-box 已实际查看，
   但 ghosting 没有一致减少（§2、§8）。
5. **独立审查**：agy Gemini 3.8 Flash 已完成 CPU 只读独审
   （`docs/stage_sota/gs_a3_review.md`）：数值算术复核 PASS；实现/时序
   RESTRICTED（出生侧无后验快照、S1 非 A2 同配置、SSIM 仅中心点语义）；预算/协议
   VIOLATION（首 C1 11 步优化后重跑、4 个优化 attempt、MF W 窗早退）；视觉有改善
   也有伪影；**主验收未通过**。本报告按该裁定勘误，不改数值/源码/CSV。

## 8. 固定图与目视检查

- `results/figures_fixed/`：并集 `{C1 worst5: 23,28,20,26,21} ∪ {A2 fixed worst5:
  09,08,23,22,21} ∪ {26,28}` = **{8,9,20,21,22,23,26,28}**，同身份渲染
  GT / C1 / S1 / MF / |GT−MF| / person-box；未在看到 A3 结果后重选。
- `results/figures_fixed/contact_sheet_fixed_a3.jpg` 为总表。
- 目视：S1 相对 C1 在部分帧减少了大尺度浮空片，但仍有明显背景涂抹；MF 在
  ord 08/09/23 更干净（与数值一致），在 ord 21/22/26/28 出现新的亮色 blob/ghost
  或更差的背景，和末段 98 帧的负差一致。**不能写“ghosting 已一致减少”。**
- `results/figures/mask_samples.jpg`：MF 训练掩膜样本，蓝色区域为被排除像素；
  可见框内静态墙面/地面被大面积纳入，支持 §4 的“面积过宽”判断。C1/S1 的掩膜为
  OFF，因此没有对应的训练掩膜样本；这不是漏采。

## 9. 验收判定

| 判据 | 目标 | 实测 | 判定 |
|---|---|---|---|
| S1−C1 fixed40 框外 PSNR | > +1.0 dB | **+0.340 dB** | **FAIL** |
| S1−C1 fixed40 框外 SSIM | > +0.03 | **+0.0151** | **FAIL** |
| MF−S1 fixed40 框外 PSNR | ≥ +0.2 dB | **+0.245 dB** | PASS |
| MF−S1 fixed40 框外 SSIM | ≥ +0.005 | **−0.0006** | **FAIL** |
| MF−S1 ghosting | 减少 | 不一致；末段 98 帧下降 | **FAIL** |
| dt≤0.1 s 匹配率（clouds_seen 分母） | >80% | **2.70%** | **FAIL** |
| 掩膜框外像素 | 恒 0 | 0 | PASS |
| 掩膜面积 | 2–8% 为机制预期（非强制裁剪） | 触发步均值 19.37%；全步均值 9.11%；72.5% 触发步 >8% | **低于预期** |
| 无框 → 全零、无全图 fallback | 必须 | 1,361 帧 hit_empty，无 fallback | PASS |
| step 后两轴 ≤0.25 m | 必须 | 2,863/2,863 step max_after=0.25；终点 0 轴 >0.25 | PASS |
| 仅“截断前 >0.25 m”的轴清 exp_avg；exp_avg_sq/step 不动 | 必须 | 69,779 轴清零；全部记录 exp_avg_sq/step unchanged | PASS |
| 出生两轴 ≤0.15 m | 必须 | 代码写回；账本仅记裁剪前（max 17.896 m），无出生后快照 | 实现成立，直接观测不足 |
| 框外 SSIM/背景域语义 | 原合同完整通过 | 11×11 valid + 膨胀 5 px 框外中心点；不保证整窗在冻结膨胀背景域 | **语义受限，不能称完整通过** |
| 三臂采纳结果独立、seed1、progress 139.899 s | 必须 | 82 train / 235–236 test，test update 0 | PASS（仅采纳臂） |
| 已优化不重跑 / 实际优化 attempt 数 | 必须 | 首 C1 11 步后从头重跑；实际 **4** 个优化 attempt | **VIOLATION** |
| MF 与 C1/S1 完成窗口等同 | 必须 | MF W 136.143 s vs 154.6 s；wrapper exit 缺失 | **不等同，有限接纳** |

**总判定：GS-A3 未通过主验收，且存在协议/预算违规。** S1 在本 seed/本配置下
方向为正但效应量不足；MF_fix(1) 的掩膜边界正确但面积高于机制预期、端点 SSIM 不达标；
MF_fix(2) 的队列接线正确，但在冻结回放的 cloud 消费漂移下几乎完全失效（2.70%
匹配、0 拒点、0 投影图）；首 C1 已优化后重跑违反“已优化不重跑”。本轮不把任何
失败臂升级为生产默认，也不宣称源过滤有效。该总判定与 agy 独审一致：数值算术
PASS，实现/时序 RESTRICTED，预算 VIOLATION，主验收 FAIL。

## 10. 产物与复现入口

- 报告：`docs/stage_sota/gs_a3_report.md`
- 根目录：`output/stage_sota/gs_a3/`（`README.md` 有索引）
- 源冻结：`prepare/source_manifest.json`、`prepare/inputs.json`
- 合约测试：`scripts/gs_a3_contract_tests.py` +
  `output/stage_sota/gs_a3/prepare/contract_tests.txt`（ALL PASS）
- 运行入口：`scripts/gs_a3_runner.py`（prepare/run，C1/S1/MF）
- 评测：复用 `scripts/gs_a2_eval.py`；分析 `scripts/gs_a3_analysis.py`；
  服务速率 `scripts/gs_a3_service_recompute.py`
- 关键结果：`results/endpoint_table.csv`、`results/analysis.json`、
  `results/acceptance.json`、`results/service_recompute.json`、
  `results/source_filter_clouds_summary.json`、`results/final_scale_check.json`、
  `results/figures/`、`results/figures_fixed/`
- 原始 attempt：`runs/{C1,S1,MF}/attempts/`；其中包含首 C1 的 11 步优化 attempt
  与随后重跑、MF 的 wrapper 缺失。首 C1 的违规和 MF 的 W 窗早退均已单独标注；
  未伪造 exit code；MF 已完成的训练未重跑；首 C1 的 11 步后从头重跑已按协议违规
  记录。

## 11. 局限

- 本轮只有 seed 1、单配置的三条采纳臂；报告只陈述本 seed、本配置的观测，不用
  seed/headroom 解释臂间差，也不把配对 SE 当作总体显著性检验。
- 出生侧 0.15 m 上限只有代码路径 + 裁剪前账本，没有出生后 checkpoint/快照；
  直接可观测的是“每个 step 后 ≤0.25 m”和终点 0 轴 >0.25 m。
- 框外 SSIM 的算子只保证 11×11 卷积中心点位于膨胀 5 px 框外背景，不能保证整个
  窗口都在冻结膨胀背景域；原合同语义受限，本轮未改算子/数值/渲染。
- MF 的源过滤在本平台回放节拍下没有获得可用支持，因此本轮不能评价“源过滤是否
  误删静态点”；0 拒点不等于无误删。消费滞后 28.6 s 的观测成立，但采样、体素化、
  锁等待各占多少没有隔离计时，不能做单环节归因。
- MF wrapper 的 exit code 不可恢复；状态按 handshake/train log/terminal checkpoint
  重建，并在 `run_result.reconstructed.json` 中显式标注。MF 的 W 窗口 136.143 s
  短于 C1/S1 的 154.6 s，只能有限接纳。
- 固定 40 帧只有部分含人物像素（40 帧中 16 帧 person 像素非零）；人物域指标只
  在这 16 帧上可算，不能外推到全部 40 帧。
