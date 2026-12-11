# 2DGS—FAST-LIVO2 毕业计划

> SEED-OXF-R1 · **closed**（`G8 / G5 / G14 / G15 / G16`，Oxford Spires `keble_04` `360 s @ 1.0x` `--white_background --pose_refine_mode off` 零语义 `3 × 2 = 6` 臂：`0` 核心 SLAM 修改 [`7544 / 3059 / 278`]，`6/6` 训练 [`3,035.3 s`] 与加固评测 [`417.5 s`，含纯 CPU `360 s` TLS] 全部 `exit=0`、`0` 泄漏/`hard_stops=[]`、`100.00 W / 1455 MHz`、训练/评测 `torch_reserved 1,862–2,062 / 612–732 MiB <= 6,144 MiB`，Codex Round 4 **`PASS`**，2 失败尝试原样留档）。`3/3` 种子通过等规模 `terminal_N`（`586,758 <= 637,750`, `-8.0%`）、离窗零重放 **`54.94% → 8.95%`（`-45.99 ± 3.08 pp`, `6.1×`）**与静态可信度（`q_mean 0.8818`, `dyn_ratio 4.21%`, `CRED P95 15.07 ms <= 20 ms`）；但在无动态且关闭位姿精修的静态室外场景下，`BDG` 未超越 `B0` 于 $\Delta_{\mathrm{forget}}$（`1.6015` vs `1.5442 dB`）、`all128 PSNR`（`17.2883` vs `17.4667 dB`, `in23` `16.8546 / 16.9679 < 22.0 dB`）、`raw_virtual_all_psnr`（`20.3251` vs `21.0800 dB`）与 TLS 几何（`chamfer 0.5092` vs `0.4698 m`, `F1@0.10 0.3381` vs `0.4389`）。`G8 / G14 / G15 / G16` 维持 `open`、`G5` 维持 `closed_limited`。[预注册](../../../docs/graduation/seed_oxf_r1_prereg.md) · [落点](../../../docs/arch/seed_oxf_r1_landing.md) · [报告](../../../docs/graduation/seed_oxf_r1_report.md) · [复核](../../../docs/graduation/seed_oxf_r1_review.md) · [档案](../../../research/experiments/closed/SEED-OXF-R1/meta.md)

> BACKEND-ZERO-R1 · **closed**（`G8 / G10 / G14 / G15 / G16 / G17`，`M3DGR Dynamic02` `140 s @ 1.0x` 反平衡 `2 × 2 × 3 = 12` 组：`0` 核心 SLAM 修改，Stage 0 锁步 `front_replay` 导出 `2,992` 对精确 `0 ns` RGB/Odom 与 `5,984` 帧点云 [`149.525 s`, `ATE diff = 0.0057 <= 0.15 cm`, `MAD = 0.0 / 255`, `196` 未匹配帧隔离 `test`]，`12/12` 组训练与加固评测均 `exit=0`、`0` 泄漏/`0` 未解析/`0` OOM，Codex Round 4 `PASS WITH ERRATA`）。接入 `F_zero`（`R2_gs_relaxed`）后 `B0/BDG` 框外静态 `outside_box_psnr` 分别由 `18.3634 / 18.1638` 提至 **`18.5053 / 18.3757 dB`**（配对 `+0.142 / +0.212 dB`），`fixed_11` / `fixed_17` 视觉消除前景重影，`F_zero+BDG` 将 $\Delta_{\mathrm{forget}}$ 压降至 **`-0.1400 dB`**（`3/3` 种子离窗零重放 **`0.00%`** `0/52`）、更新率 **`+1.88 iter/s`**（`22.07 → 23.95`, `CRED P95 <= 14.43 ms`），但全图 `fixed40 PSNR` (`16.728–16.989 dB`) 仍低于 `DEC-014` `22.0 dB` 线 `−5.011 to −5.272 dB` 且 `F_zero+BDG` 较 `F_zero+B0` 画质微退（`PSNR -0.146 dB`）；`100%` 准入关键帧保持 `0.000 ms` 配对差与 `100%` LiDAR 深度绑定，校准 `+0.100 s` 交叉杆臂 `ATE` 降至 **`0.665 cm`**。`G8/G10/G14/G15/G16/G17` 维持 `open`。[报告](../../../docs/graduation/backend_zero_r1_report.md) · [复核](../../../docs/graduation/backend_zero_r1_review.md) · [档案](../../../research/experiments/closed/BACKEND-ZERO-R1/meta.md)

> FRONT-ZERO-R2 · **closed**（`G10` 对齐 `G15`，零语义双向闭环 Round 3：`0` 核心 SLAM 修改，隔离 `13/13` 臂 `exit=0`，Codex `PASS WITH ERRATA`）。修复全部 4 项勘误并通过编译 C++/Python/CUDA 单测（`Z0_parity 0.0187 cm`）；Stage 1 实证室外全球 LIO 长尾降权（`R2_lio_tail` / `R2_lio_tail_mprot` 虽降 `Dynamic03` 至 `17.3724 / 17.3052 cm`）在 `Oxford` 因 Z 轴漂移扩大退化 **`+7.42% / +6.89% > +3.0%`**、`R2_ncc25` 未在 `D03` 胜过 `R1_Z1` 而触发 `no CPU winner` 回退 `R2_z1_fix`（`ncc=0.5`）；Stage 2 `R2_gs_relaxed` 使 `Dynamic01/02` 交叉杆臂保持 **`0.6005 / 0.5976 cm`（`-60.86% / -55.20%`）**、`Oxford` **`3.5573 cm (-1.10% PASS)`** 且零误剔、`Dynamic03` `17.4387 cm`（`lio_c_alpha=0.66%`、`alpha_p50=p90=0.0`），全序列未去杆臂原始 ATE 仍未过 `-10%`，停止前端微调并转向 **Option B（`BACKEND-ZERO-R1`）**。[报告](../../../docs/graduation/front_zero_r2_report.md) · [复核](../../../docs/graduation/front_zero_r2_review.md) · [档案](../../../research/experiments/closed/FRONT-ZERO-R2/meta.md)

> FRONT-ZERO-R1 · **closed**（`G10` 对齐 `G15`，零语义双向闭环 Round 2：`0` 核心 SLAM 修改，隔离 `13/13` 臂 `exit=0`，Codex `PASS WITH ERRATA`）。零语义 `Z1`（原生分辨率+VIO Cauchy/NCC）与因果 2DGS 先验 `Z3_2dgs_prior` 将去杆臂室内真实 ATE 从 `1.534 / 1.334 cm` 压低至 **`0.596–0.598 / 0.599–0.600 cm`（`-61.1% / -55.1%`）**（`Vw=9.3–10.4` 保持视觉激活），静态护栏 `Oxford_keble_04` 降为 **`3.5789 cm`（`-0.50% <= +3.0%`）** 且零误剔（`peak VRAM 103.6–137.6 MiB`、`query P50=2.8–3.3 ms`、`0` 因果违例）；未区分遮挡的 `Z2` 在静态 `Oxford` 跳过 `1.52M` 点退化 `+17.36%`（负结果留档）；未去杆臂全序列原始 ATE（`D01 -3.38%`、`D02 -2.41%`、`D03 -0.55%~-1.94%`）未过 `-10%` 总门限。[报告](../../../docs/graduation/front_zero_r1_report.md) · [复核](../../../docs/graduation/front_zero_r1_review.md) · [档案](../../../research/experiments/closed/FRONT-ZERO-R1/meta.md)

> FRONT-BASE-R1 · **closed**（`G10`，零语义双向闭环 Round 1：纯 CPU 隔离回放 `18/18` 臂 `exit=0`，`0` 核心 SLAM 修改）。测清全序列基线并发现 M3DGR 室内真值约 `20 cm` 刚体杆臂偏置（`Dynamic01/02` 交叉杆臂下纯 `B_lio` 为 `0.556 / 0.563 cm`，原始 VIO `A_raw` 拉升至 `1.534 / 1.334 cm`、原生 `640×480` 未门控达 `2.606 / 2.427 cm`；室外 `Dynamic03` 原生 `640×480+th150` 最优 `17.329 cm` 且 LiDAR `>10 cm` 残差为室内 10×；静态 `Oxford_keble_04` `3.597/3.504/3.681 cm`）。[预注册](../../../docs/graduation/front_base_r1_prereg.md) · [报告](../../../docs/graduation/front_base_r1_report.md) · [复核](../../../docs/graduation/front_base_r1_review.md)

> FRONT-MOTION-R4 · **closed_limited**（`G10`，纯 CPU 离线前端观测门验证，0 核心 SLAM 修改，无新 ATE）。协同实施 `(U,A,Z,H)` 后：`192` 已知样本 100% 复现 `R3_new` 且运动检出 `102/138 → 119/138`（`35/53 → 46/53` 区）、救回 `D02 P25`；互斥盲标验证中 `D01-val4`（静态 `11/11`、运动 `17/30 → 30/30`、`+7` 区）与 `D02-val4`（静态 `2/3 → 3/3`、运动 `44/44`）全过，但室外 `D03-val4` 运动 `15/41 → 24/41`（`58.5% < 2/3`）且丢 `F26-R3`（远距径向位移被双目 `z²` 噪声底淹没）。阻断 `FRONT-DYN-R2`，建议转向 LiDAR 三维地图残差 / 原生分辨率紧耦合动态降权路线。[预注册](../../../docs/graduation/front_motion_r4_prereg.md) · [报告](../../../docs/graduation/front_motion_r4_report.md) · [复核](../../../docs/graduation/front_motion_r4_review.md)

FRONT-MOTION-R3 结案。背景参照改善（D03-diag `F14` 补回 9 运动点、D03-new 轴向 `6/41→16/41`），但 D03-new 联合门因 `F42 P46` 回退阻断少检 1 区域（`13/19` vs `14/19`）、D01-new 轴向 `0/29`（联合 `19/29 < 2/3`）、D02 `P25` 仍误剔。未晋级定位试跑。[报告](../../../docs/graduation/front_motion_r3_report.md) · [复核](../../../docs/graduation/front_motion_r3_review.md)

FRONT-MOTION-R2 结案。配对深度在 D03 补回 2 个运动点（同一区域），D02 新时段未增加运动区域，反而误剔 1 个站定者点。未晋级定位试跑。 [报告](../../../docs/graduation/front_motion_r2_report.md)

FRONT-MOTION-R1 已结案。D03 补偿位移救回 7/7 静态点、继续剔除 11/32 运动点，风险 1/12。联合门未过，未启动定位试跑。 [报告](../../../docs/graduation/front_motion_r1_report.md)

FRONT-MASK-R2 已结案。D01 截断运动行人 1/14 → 13/14，静态点救回 14/15；新增剔点中静态或未知 13/24 超标，旧池运动样本仅 1 个。不晋级定位试跑。 [报告](../../../docs/graduation/front_mask_r2_report.md)

FRONT-MASK-R1 D02 抽查完成。16 帧中运动行人漏 4/6；32 个剔除点中 12 静态、8 运动、12 不确定。 [报告](../../../docs/graduation/front_mask_r1_report.md)

> FRONT-DYN-R1 已结案。D02 1,497 个共同时间点，A / B / C150 / D 双剔除 ATE 为 14.1473 / 13.7367 / 13.8820 / 13.8841 cm。D 相对 A 改善 1.86%，低于 10%；静态未测，停止扩展。 [报告](../../../docs/graduation/front_dyn_r1_report.md)

> DIAG-CEILING-R1 · **closed (`PASS WITH ERRATA — PIVOT RULE MET`, `0` 核心 SLAM 改动)**。CPU 归因确认框内行人（`12.98%` 像素）贡献 `34.97%–36.82%` SSE、`BDG` 离窗弱于 `B0` `1.17 dB`、`FAST-LIVO2` `handleVIO` 未发布 `VIO` 位姿且 `outlier_threshold=1000`/`scale=0.5`、`dt=0.00 s` 为真实漂移最小点；Track A `d02_dg_ssim_s1`（`51` 帧、遇首步 `34 s` 停顿混淆）得 `16.315 dB`（`12.92 cm`）；Track B 离线续训 `d02_plateau_s1`（基于 `d02_b0_s1` 终端 `224,706` surfels，`82` 训练帧 `0` 泄漏，0 步误差 `4.77e-5 dB`）`3,898 → 10k → 15k` 仅得 `16.9351 → 17.4309 → 17.5336 dB`（框外 `10k→15k +0.0791 dB < 0.30`，总增 `+0.5986 dB <= 2.50`），触发 `pivot_rule_met = true`。[预注册](../../../docs/graduation/diag_ceiling_r1_prereg.md) · [报告](../../../docs/graduation/diag_ceiling_r1_report.md) · [复核](../../../docs/graduation/diag_ceiling_r1_review.md)

> SEED-D02-R1 · D02 三种子（`seed=1,2,3`）B0 对 BDG（等高斯上限、500 点、FAST-LIVO2 原始定位）已有限结案（PASS WITH ERRATA，GPU `1,155.793 s`）。点云抽样种子已由 `slam_args.seed` 绑定；BDG 将 `Δ_forget` 从 `1.332 ± 0.334 dB` 压至 `0.058 ± 0.083 dB`（配对 `−1.275 ± 0.360 dB`）、零重放率从 `8.38%` 降至 `0.72%`、有效更新率 `+6.71% ± 4.45%`，`fixed40 PSNR` `16.573 vs 16.853 dB`（配对 `−0.281 ± 0.155 dB`，距 `DEC-014` 22 dB 线差 `−5.427 / −5.147 dB`）。待批下一轮：`SEED-OXF-R1`。[预注册](../../../docs/graduation/seed_d02_r1_prereg.md) · [报告](../../../docs/graduation/seed_d02_r1_report.md) · [复核](../../../docs/graduation/seed_d02_r1_review.md)

> SLAM-POSE-R6 · D02 地图辅助旁路定位全部 78/78 帧安全回退（0/78 接受），68 共同帧 ATE RMSE 均 12.670 cm（未达 −5%），fixed40 平均 PSNR 16.642 vs 16.875 dB（−0.233 dB）。不晋级 `--map_loc_sidecar`（标为 `rejected`），保留 FAST-LIVO2 原始定位与 500 点默认配置。[报告](../../../docs/graduation/slam_pose_r6_report.md) · [复核](../../../docs/graduation/slam_pose_r6_review.md)

> CLOUD-BATCH-R1 · D02 1,000 点组少写入 20.8%，有效更新率仅 +2.98%，全图 +0.096 dB，未达到晋级条件。默认保留 500 点。 下一项建议测试地图辅助定位，待批准。[报告](../../../docs/graduation/cloud_batch_r1_report.md)

> SLAM-TIMING-R1 · D02 在线更新计时通过：3,368 / 3,300 次有效更新，计时组差 −2.02%，共享地图锁请求到取得平均 14.15 ms。 批量对照已实测。[报告](../../../docs/graduation/slam_timing_r1_report.md)

> VIEW-AUDIT-R1 · CPU 诊断完成。下一轮建议在 D02 区分在线更新的渲染、反传及主机等待，已由 SLAM-TIMING-R1 完成。[报告](../../../docs/graduation/view_audit_r1_report.md)

> [EDGE-MAP-R1] D02 单种子两项门槛通过，默认关闭，多种子复验搁置。[报告](../../../docs/graduation/edge_map_r1_report.md)

> [SLAM-POSE-R5] D02 已存地图评测完成。关闭精修平均 16.70 dB，优于两种开启配置。[报告](../../../docs/graduation/slam_pose_r5_report.md)

> [SLAM-POSE-R4] D02 单臂补测已结案。深度项使重复精修误差降低 1.32 cm，前端仍最佳。[结案档案](../../../research/experiments/closed/SLAM-POSE-R4/meta.md)

> [SLAM-POSE-R3] D02 两臂已完成，数值错误修复，定位误差增加，保持实验性位姿配置。[结案档案](../../../research/experiments/closed/SLAM-POSE-R3/meta.md)

> [SLAM-POSE-R2] 候选 A 有限结案。D02 重复调整未改善定位；Oxford 对照在 480 秒硬截止时退出，5 步收益待测。[结案档案](../../../research/experiments/closed/SLAM-POSE-R2/meta.md)

> 2026-11-30 UTC 交接复核：`SLAM-QUAL-R1` 已有单种子运行及 TLS 补算，独审接受配置偏离、几何退化和显存超限的负结果，已有限结案。[运行档案](../../../research/experiments/closed/SLAM-QUAL-R1/meta.md)

> 导航：流程规范 [research/protocol.md](../../../research/protocol.md)｜目标树 [goal_tree.md](../../../research/goal_tree.md)｜主张账本 [claim_ledger.md](../../../research/claims/claim_ledger.md)｜讨论基线 [thesis_innovation_and_targets_20261122.md](../../../dissertation/thesis_innovation_and_targets_20261122.md)｜实验索引 [INDEX.md](../../../research/experiments/INDEX.md)｜时间线 [timeline.md](../../../research/timeline.md)｜历史快照 [plan_history/](../../../research/archive/plan_history/)｜文档地图 [docs/README.md](../../../docs/README.md)。

**上一轮位姿基线**：2026-11-29 UTC 完成 **`SLAM-POSE-R1`（在线可微 SE(3) 位姿精修、轨迹桥接、`--cred_d2_raw_cadence` 与 Oxford `--white_background` 修复，[DEC-058](../../../research/decisions.md#dec-058-slam-pose-r1-结案与-occlusion01-正式作废)）**，经独立只读审查 `REV-SLAM-POSE-R1` 裁定 **`PASS`**（零阻塞勘误，附 `PR1-E1..PR1-E5`）：① **正式作废 `M3DGR Occlusion01`（纯青色镜头遮挡屏，补记 `DEC-057` 作废勘误）并排除 `Varying-illu01`**；② `code_metrics.py` 实证 `train_slam.py=7516`、**`training()=3060 <= 3072 (-12` 净缩)**、`flags=271 (+15` `[SLAM-POSE-R1, experimental]` 默认关闭)，`6/6` 臂 `0` 泄漏、`0` OOM、`hard_stops=[]`、`100.0 W / 1455.0 MHz`；③ **`D02`（4 臂）**：`--cred_d2_raw_cadence` 闭环 `S2-E3`（`q_mean` 4.11× `0.1259->0.5170`, `CRED P95 <= 13.66 ms`），`d02_fix_b0` 修复灰雾崩塌（`LPIPS 0.5599`, `outside_box 16.892 dB`, `22.0 iter/s`），`d02_fix_bdg_pose`（`24.2 iter/s`, `842 MiB`, `Δ_forget -23.3%`）肉眼可见消除前景行走人影鬼影（`ATE 0.1288–0.1300 m`, `pose acc 0%/1.28%`）；④ **`Oxford keble_04`（2 臂）**：`--white_background` 拉升官方 NVS-128 **`+4.49 dB`**（`17.4053`）/ `out105 +5.00 dB`、同域 `raw_virtual_rgb 20.39 / 20.47(in) dB`、`oxf_fix_bdg_pose` 消除遗忘（`+2.51 -> -0.20 dB`）并达 `PoseRefiner 247/248 (99.6%)`（`ATE mean -2.2% / med -6.1% / RPE trans -6.2 mm`, `RMSE 0.0366->0.0381 m`, `tls_360s: not_run`）；⑤ 盘点 `/home/zcyf/dataset_search` Phase D 原始包（`M2DGR` / `UrbanNav`，`not_measured`）。**`G4`/`G8`/`G10`/`G14`/`G15`/`G16`/`G17` 如实维持 `open`**；既往 `DEC-052..057` 裁定保持（`OCC01` 作废除外）。

<a id="项目背景研究交付与原数值对账"></a>

## 项目背景：研究交付、总体重新定位与原数值对账

以 FAST-LIVO2 图像/位姿/配准点云驱动在线 2DGS，在 RTX 3060 Laptop 6 GB 上研究**低显存与有限在线训练预算下，具有类别无关动态鲁棒性与长期地图保持能力的 2D Gaussian 建图系统**（主线：**观测可信度 `D` → 训练预算与抗遗忘调度 `B` → 静态可信度约束自适应增密 `G`**）。所有文件严格区分 **（A）已有实验结果 / （B）待验证假设与有条件数学性质 / （C）建议设立但尚未验证的研究目标**（详见 [claim_ledger.md](../../../research/claims/claim_ledger.md)）。

**研究交付完成条件**：可运行且可恢复的因果系统；核心研究点（`D/B/G` 及既有的异构解耦/法向冷启动基座）均有问题/方法/对照/有效测量/结论；已核 $\ge 3$ seed 主表（含 $2^3$ 全因子消融）和公平外部在线完整系统对照（或用户/导师明确批准替代）；可复现源码/配置/逐图事件/消融可视化/独审/完整论文对应主张，影响结论的独审阻断关闭。正负均可回答问题，缺证只记未测；几何/双地图/反馈未验证须收窄论文主张或确认范围，不能当已实现。离线 3DGS 不抵外部在线，封板/NA 不抵目标通过。

**原开题目标五项修订（2026-11-22 讨论确认原则，待冻结正式基准）**：
1. 拆分“30 FPS”为状态输出、采集帧率、后端优化迭代率（`iter/s`）、预览渲染 FPS 与地图首次可用延迟五口径；
2. `30 iter/s` 不等于 20–30 Hz 输入图像逐帧独立收敛；
3. 统一 `PSNR > 30 dB` 缺乏协议限定（场景/分辨率/留出集/曝光/时长敏感），不可跨论文直接横比；
4. `SSIM` 不是几何误差，几何使用深度 MAE/RMSE、点面误差、Chamfer、Accuracy/Completeness 或 F1；
5. 不改变前端观测或状态更新时，不能将后端建图修改声称为定位精度（`ATE < 5 cm`）提升。

**原数值逐项对账**：Planner 已核原件 `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`；用户说明开题 30 dB/0.9 来自 SLAM 训练帧（Replica）口径，与本项目留出帧不可直接比较；原件及此前解读保留于[本次前快照](../../../research/archive/plan_history/plan_history_oxf_hole_before_20261117.md)，不改历史数值或裁定。

| 原目标 | 状态/边界 |
|---|---|
| 全流程≥30FPS | 未测；D01 约 20 Hz 输入不能验证 30 张新输入全流程；重构后在 Track A 分列多速率延迟指标。 |
| PSNR>30dB/SSIM>0.9、优于外部 | 历史 TB1 全图 17.862 dB 不变；开题训练帧 30 dB/0.9 与留出帧不可直比；同协议外部相对命题待验证。 |
| ATE<.05m、优于FAST-LIVO2 | 旧 P2/R0 同点门 NA，诊断不等于同点精度；主流程无反馈即未测后端定位收益（`SVC-B1-R` 未完成且 0.066 m 已撤回），ATE 仅前端背景。 |

当前领先命题限在线因果 LiDAR-视觉 2DGS/6 GB，不借 Oxford 无运动标签外推动态 SOTA；动态旧正负结论保留。render-only FPS、约 20 Hz 输入服务（非全帧训练）及 `optimizer events/s` 分列，不互换。21+ dB 仅文献背景，离线单配置非质量上限。

用户确认 CCF-B/专利不影响毕业，不跟踪/调研/作验收。R1 暂停未执行，[原合同](../../../research/archive/plan_history/plan_history_audit18_preexecution_20261111.md)的 128 MiB/TTL/基线/标签未简化；[历史全文/更早索引](../../../research/archive/plan_history/plan_history_audit18_r0_close_20261112.md)保留。

## 当前质量主口径与四维三级重构目标

- **绝对留出主口径（2026-11-17 DEC-014 确认）**：同一轨迹留出帧的全图 PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=`fixed40`、Oxford=`in23`。每个数据集取 3 个 seed 的主口径 PSNR 均值，≥22 dB 通过。Oxford `out105` 单列泛化，不参与 22 dB 判定；`all128` 仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。单 seed 只报距 22 dB 线差值，不能判数据集通过。[完整六条原话](../../../research/decisions.md#dec-014-批准oxf-hole与六条主口径)。
- **四维三级候选论文目标（2026-11-22 讨论汇总，固定平台 RTX 3060 6 GB / 320×240 / ROS 1× ~20 Hz，待 Phase 3 正式基准前冻结，当前标记 `proposed / not_measured`）**：
  - **A. 在线效率**：吞吐中位 $\ge 20$（冲刺 $\ge 24$）`iter/s`、P10 $\ge 15$（冲刺 $\ge 20$）；整卡峰值显存 $\le 3$（冲刺 $\le 2.5$）GB；连续 $\ge 5$ min（冲刺 $\ge 10$ min）无积压；KF 完成率 $\ge 99\%$；收敛耗时降 $\ge 20\%$；另测入队/首更/检测延迟 P50/P90/P99 与丢弃率。
  - **B. 动态泛化**：已知行人 F1 $\ge 0.75$；未见类别 macro-F1 $\ge 0.60$（冲刺 $\ge 0.70$）、超最强类无关基线 $\ge +0.08$；静止行人误报降 $\ge 30\%$；检测耗时 P95 $\le 20\text{ ms}$/帧。
  - **C. 静态质量与抗遗忘**：同协议相对当前系统留出静态 PSNR **+1.0 dB**（冲刺 +1.5–2.0）、SSIM $\ge +0.015$、LPIPS $\ge -0.02$；离窗退化 $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}} \le 1.5\text{ dB}$（冲刺 $\le 1.0\text{ dB}$）；同高斯数几何误差降 $\ge 10\%$；鬼影降 $\ge 30\%$。**在线主结果严禁回放结束后追加训练。**
  - **D. 前端反馈（可选）**：仅实际改前端且对照 GT 轨迹时才报告动态 ATE/RPE 改善 $\ge 10\%$（静态恶化 $\le 3\%$）。
  详见 [metrics_protocol.md §7](../../../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)。

## 0. 纪律

**当前工作流覆盖（2026-11-22立即生效）**：2026-11-22用户批准，立即生效：Antigravity Neon（实际模型`gemini-4-neon-high`）独立托管intake、审核与轮次放行；仅在已授权范围内自动推进低风险步骤。Neon标记关键节点并提交用户检查，至少包括首次宿主GPU、科学合同/指标/对照变化、预算变化及重大架构变化；用户检查放行前不得触GPU或执行相应关键动作。角色分离继续：Coder不得自审，科学Reviewer须独立于实现；Architect landing/code-health门、预注册、独审原稿和失败账本/历史留档全部保留。工具故障修复不能代替科学签收，实际模型/会话/缺席如实记录。 [协议](../../../research/protocol.md#2a-current-approved-workflow-overlay--neon-stewardship) · [可写执行说明](../../../research/workflow.md)。以下旧角色名单仅在不冲突处沿用。

- Planner 决策/派发/验收，不写代码；Doc Editor Antigravity Gemini 3.8 Flash，机械录入，不改参数/裁定，不设计/编码/派代理；Reviewer 独立 Gemini，只审本轮，不改产物/门槛/下轮；Architect Codex GPT 6.1 Terra，维护 `docs/arch/` 接口、不改科学参数/冻结实现；Coder 实现/CPU/GPU/报告，顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- **本轮角色覆盖**：OXF-FULL-B1的Coder和独立Reviewer均用Antigravity `gemini-4-hydrogen-high`独立新会话；不可用请求决定，不自动走旧Coder替代顺位。
- **闭环**：计划→Coder→独审→一次返修/定点关闭→猜想主Planner+Sonnet+独立Gemini并行（互不预读，失败按真实身份记录替代或缺席，不恢复网页端）→取舍→Doc Editor 下一轮初稿→必要用户审批。有运行中代理不得以“已启动”收尾。
- **断流/失败**：先查原session/产物再续接，一次有限重试后如实替代/缺席。零优化失败记launch_failure，最多3次、第3次停，修后CPU复验重冻结；已有/无法确认零优化失败占attempt不重跑。历史第6/改批第7不重置旧FAIL；OXF-ENTRY/global8已结案，旧授权不重置新预算。EXT-G1 OOM例外仅历史。
- **存储**：本机仅留最新完整一轮，旧大产物保留`output/...`入口；执行[唯一存储规则](../../../research/protocol.md#storage-policy)，当前用[已确认外接归档映射](../../../research/handoff.md#archive-map)，不算hash、不清唯一副本。
- **失败总账**：逐轮保留全部启动/触CUDA/partial/failed，缺日志记unknown，不重跑补证；旧P3总账见历史全文。
- **交接**：读[本轮结果/限制](#oxf-entry)、[最终复核](../../../docs/graduation/oxf_entry_review_codex_close.md)及[原CPU包卡](../../../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)。本轮Code/独审/Architect均已交，无运行任务；原Gemini初审保留、点闭实际Codex，Doc实际Codex替代，角色与失败顺位见[closed dossier](../../../research/experiments/closed/OXF-ENTRY/meta.md)。两CPU卡已独审结案；OXF-HOLE已结案；B0预检停已结案，R1已受限结案、A暂缓；B1现按新FIX输入条件批准，CPU门未过不得GPU。

### 换数据集一次接入合同

补记本轮实测风险：声明raw/processed颜色链与相机域、native gauge/metre单位；域贡献不能直接当纯颜色原因。sourceUID是源身份，native occurrence是本次接收/释放发生；source连续性参考与training准入参考须分别声明更新条件，不能把last-admitted自动当连续性。

Architect先核用户launch/include/namespace、pkg解析与实际binary构建来源；Coder只修必要薄层。建立raw→frontend输出→backend最终订阅表，逐项记录topic/type/encoding/fields单位/frame/source/time；核鱼眼/针孔、分辨率/K缩放/像素中心、去畸变仅一次，pose为IMU/LiDAR/camera及T_ab方向、world点不再乘T_wl。source header、bag record、publication与monotonic分列；真实sourceUID/采色来源贯通，test不入训练/颜色/缓存/回放，核真实bridge消费。官方划分按manifest核实，名称/producer声明不替身份判定；in23/out105均heldout。存储域为bridge后320无损RGB/world云进A6原生replay、pose=T_cw，live warp一次、replay不再warp，不重录1440RGB。

先CPU验证真消息/实际加载参数/标定与旧调用兼容，再在**同一次正常140s派生前10–15源秒**用无GaussianModel/无CUDA的bridge-only核RGB/odom/cloud转换入队消费，合格不中断继续。文件/节点存在不算成功；变更只重验影响项，未变profile证据复用，不每轮重复诊断回放。新profile显式启用、缓存有界，保留M3DGR原入口/默认和允许条件，不新造通用平台。派生回放核实际执行分支，仍用原online provider/Latest/history、有界按可用时间释放、未来不可见；参数存在不算通过，未变接口证据复用。

## 1. 历史输入（仅D01参照）

D01前140s原bag/manifest/身份/K与封板状态见[原输入全文](../../../research/archive/plan_history/plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)；FAST-LIVO2仍提供RGB、当前帧非累计cloud_registered及odom。新Oxford不得沿D01 K/身份/缓存，原Oxford要求由[OXF-ENTRY](#oxf-entry)及架构接口承接。

## 2. TB-1：固定论文参照

选 **A6 Q_clean**，不用尚未证明去残影收益的 P1_clean 作基线。

| 项目 | 固定值 / 入口 |
|---|---|
| 质量/服务 | fixed40 框外 19.068452dB、全图 17.862165dB；28.034768 有效事件/s |
| 历史源码 | `output/stage_sota/gs_a6/source/repo` |
| 实际命令 | `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt` |
| 训练准入 | 最小间隔 1.4285714286s（0.7Hz），位姿门 0.10m/5°；test/拒绝不推进限频水位 |
| 窗口 / 回放 | window32；history replay 启用（capacity32、probability0.3）；new_frame_priority_n=1；recent_window12、recent_prob0.8；mixed_batch=False |
| 消费 / 几何 | Latest-K4，不等凑批，旧云显式 superseded；exact-vectorized 去重；GS-P1 非对称主点投影 |
| 尺度 / 拓扑 | S1 出生≤0.15m、step 后≤0.25m，截断轴 exp_avg 清零；densify interval280；reset/size4800、reset 值 0.10；其他日程沿实际命令 |
| SH | max_sh_degree=3、features_rest=(N,15,3)，沿 1000/2000/3000 升阶；active cap3 |
| loss / 源滤 | ROI 联合训练掩码保留；源滤 off；其他 loss/LR 沿实际命令，不新增项 |
| 输入 / 预算 | seed1；source140s / ready160s / hard170s，停止 margin0.5s |

TB-N1/N2 在实验副本纳入；训练环境 `gs_env`，publisher 用系统 Python3 + ROS Noetic。

## 3. D01评测参照（Oxford见[OXF-ENTRY](#oxf-entry)）

- fixed40/末段98：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；fixed40=40 RGB 留出，末段98=[105,140)s；配对 image_md5+source_time。
- RGB clamp [0,1]，逐图全元素 MSE→PSNR 后均值；SSIM 列 legacy/严格整窗背景。
- 有效率=唯一 `optimizer_completed` 数/首末单调跨度；raw iter/ready/导出/总 wall 另列。
- test/fixed40 不入训练/缓存/回放；评测 RGB 仅离线。单 seed 探索；主表≥3seed，均值±SD。

## 4–5. 封板与阶段状态

法向TB-N1/N2早期收敛已过并复用，法向几何因果未测（独立TLS受限测量见OXF-ENTRY）；OFF-Q2关闭，严禁OFF-Q3/reset/损失/曝光扫参。CROSS-C1结案、C2撤回，不恢复C2/C3/光照线；SVC/B2/B11、稀疏交集/LRRU/体素/低精度3D硬删关闭，MaskedAdam不采纳。DYN-V1负收益仅证据，H6未过30FPS；完整数值/裁定见[归档](../../../research/archive/plan_history/plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)。
R0受限结案，CROSS-D1记录归档不封板；旧第6/7均失败；[OXF-ENTRY](#oxf-entry)已受限结案，不开D01 OFF/ON/外部完整baseline/精修。旧R1暂停，不建gs_a9补丁。

## 6. P0–P3历史证据

P0 `passed（含勘误）`、P0-G `passed_with_gap`；P1实现偏离，原工程/科学未验收；P2为111冲突组、正式NA。P3 `completed_limited_repeatability`：三seed TB1改进包较B11全图+.701090±.021159dB，不能升级为单因素因果/全隔离通过。未核追溯记unknown，不重跑补证。
[完整数值、分区、事件率、失败与原报告/独审入口](../../../research/archive/plan_history/plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)保留全部历史结论；EXT-G1须区分30000名义/29999实际更新。

## 7. AUDIT-18 / R0：受限结案（2026-11-12 UTC）

[报告](../../../docs/graduation/audit18_report.md)、[返修](../../../docs/graduation/audit18_repair_response.md)、[Codex定点关闭](../../../docs/graduation/audit18_review_codex.md#定点关闭2026-11-12-06130614-utc)：文书/sim_time已关闭，不等于原合同全PASS；[完整合同/历史](../../../research/archive/plan_history/plan_history_audit18_r0_close_20261112.md)、[原结案摘要](../../../research/archive/plan_history/plan_history_cross_d1_before_audit19_20261112.md#修订前r0结案摘要原文)。

R0-T：单次CPU，2800总/2798窗内/2793匹配，重复/冲突/非单调0；同点ATE NA、异原点诊断RMSE .145756939m，不回填P2。
R0-F：120有效测量，266.4668 event/262.6051 host FPS，320×240/305129点/SH3；触CUDA2=有效1+测后失败1，另pre-CUDA2，原单会话协议**FAIL**。事后重建/前置时序未证、扩展流/负载unknown，1934MiB仅3样本下界，不顶全流程。
27.3来源UNRESOLVED，PC RTX3060未确认本Laptop，8GB不否定原实验；Gaussian-LIC NOT READY/6GB未知，关补全不绕构造。
[Planner整合与实际模型身份](../../../docs/graduation/audit18_planner_synthesis.md)保留Codex独审、Gemini猜想/Codex备选及Sonnet无稿，官方benchmark与同点厘米精度分开，不在评估轨迹拟标定。R0无待执行实验，R1暂停。

## 8–9. 旧Oxford入口失败（历史）

- 全球前7次均零odom/cloud/state；旧5次超≤3启动门、FE7为主机RAM OOM（非CUDA），FAIL/冻结缺证不追认，global8正常接入不抵科学通过。
- [原报告](../../../docs/graduation/cross_d1_report.md)/[独审](../../../docs/graduation/cross_d1_review_codex.md)/[返修](../../../docs/graduation/cross_d1_repair_response.md)与[6/7报告](../../../docs/graduation/cross_d1_r_report.md)/[Codex独审](../../../docs/graduation/cross_d1_r_review_codex.md)/[返修](../../../docs/graduation/cross_d1_r_repair_response.md)仅文书受限关闭；[完整历史/原合同/ledger入口及实际身份](../../../research/archive/plan_history/plan_history_oxford_entry_before_rollup_20261113.md)无损保留。
- [旧CLK-1](../../../research/archive/plan_history/plan_history_clk1_withdrawn_20261113.md)撤回不执行；当时未完成的NVS/TLS/FPS后由[OXF-ENTRY](#oxf-entry)交付受限测量，不重开旧诊断专题。

<a id="oxf-entry"></a>

## [OXF-ENTRY] Oxford输入与原科学实验 — closed_limited

**结果**：accept_with_limits；seed1/virtual320/raw→processed/137.698s partial，NVS all/in/out9.508/12.495/8.854dB、render-only177.638FPS、TLS F1@.10m=.358736，非目标质量PASS。
**限制**：completed4435（旧2139）、历史occurrence归属unknown；checkpoint后TypeError/exit124非正常退出，旧Planner误中断及三CUDA/保守353.170320234<430s例外保留，posegate风险未修/画质贡献未测。
**全文链**：[报告](../../../docs/graduation/oxford_user_entry_run_report.md#10-2026-11-17-o-2-execution-real-training-evaluation-and-tls-results) · [Gemini初审](../../../docs/graduation/oxf_entry_review_gemini.md) · [Codex点闭](../../../docs/graduation/oxf_entry_review_codex_close.md) · [完整原合同/anchor/DEC-008归档](../../../research/archive/plan_history/plan_history_oxf_entry_close_20261117.md#oxf-entry) · [closed dossier](../../../research/experiments/closed/OXF-ENTRY/meta.md) · [Architect waiver](../../../docs/arch/oxf_entry_landing.md)。

**后续CPU包已结案**：[报告](../../../docs/graduation/oxf_cpu_diagnostics_report.md)与[独审](../../../docs/graduation/oxf_cpu_diagnostics_review.md)。

## [OXF-GATE] CPU准入修复 — closed

固定真实trace：2582 available、2529 cutoff内，准入87→95、异常拒绝181→0。原版与patched default-off等价已核，固定2m/45°不扩门、无自动恢复；新flag experimental/default off，未测画质收益。 [完整合同快照](../../../research/archive/plan_history/plan_history_oxf_cpu_close_20261117.md)、[独审](../../../docs/graduation/oxf_cpu_diagnostics_review.md)。

## [OXF-DOMAIN] 固定预测诊断 — closed_limited

raw127/128，两对应门失败，域归因not_measured；联合支持17/128、近黑PNG逐帧SSE份额均值66.2%。[报告](../../../docs/graduation/oxf_cpu_diagnostics_report.md)。raw映射差异方向A暂缓；OXF-HOLE已结案，无GPU许可。

<a id="oxf-hole"></a>

## [OXF-HOLE] 近黑与不透明度CPU诊断 — closed

125/128近黑对应通过、三alpha IoU=1，a+b99.93%，coverage-dominated；仅冻结checkpoint近黑直接机制，不识别上游因果。[报告](../../../docs/graduation/oxf_hole_report.md) · [独审](../../../docs/graduation/oxf_hole_review.md) · [完整合同快照](../../../research/archive/plan_history/plan_history_oxf_hole_close_20261118.md)。

B0已受限结案；[R1预注册](../../../docs/graduation/oxf_full_b0_r1_prereg.md)已执行并受限结案，B1另批、A暂缓。

<a id="oxf-full-b0"></a>

## [OXF-FULL-B0] 全窗预检 — closed_limited

B0 closed_limited / preflight_stop。三路bag header、128留出UID与last-out之后112个360s窗内train候选已核；派生、legacy/GATE trace、隔离审计、探索支持表四项均not_measured，未启动ROS/FAST-LIVO2或写replay。 [报告](../../../docs/graduation/oxf_full_b0_report.md) · [独审](../../../docs/graduation/oxf_full_b0_review.md) · [原合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b0_close_20261118.md)。

[R1预注册](../../../docs/graduation/oxf_full_b0_r1_prereg.md)已执行并受限结案，以新参数完成一次派生并受限结案。B1不放行。

<a id="oxf-full-b0-r1"></a>

## [OXF-FULL-B0-R1] 全窗派生 — closed_limited

R1 closed_limited：唯一派生05:59:38→06:04:38 UTC、300s，MemAvailable<1GiB安全保护停止、exit1，非已证OOM。部分replay4658KF/2717cloud，跨度259.146994634s；派生及两臂终点failed。离线trace legacy146/GATE177、outlier782/0仅部分候选；元数据范围test/unknown违规0。完整训练/cache/物理图像来源隔离与跨run几何not_measured，54/105已撤回，B1禁止。 [报告](../../../docs/graduation/oxf_full_b0_r1_report.md) · [独审](../../../docs/graduation/oxf_full_b0_r1_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b0_r1_close_20261118.md)。

[OXF-RAM预注册](../../../docs/graduation/oxf_ram_prereg.md)已执行结案，无重派/GPU许可。

<a id="oxf-ram"></a>

## [OXF-RAM] RAM停止离线定位 — closed

OXF-RAM closed：完成现有证据定位，组件物理RAM归属unknown。Sparse Map Size4733条、3638→95172为逻辑桶计数，不能折算物理RAM；MetaCache4096有界且驱逐14784、pending末值0不证明进程驻留或页缓存有界。缺起点/分进程PSS与匿名驻留/系统缓存脏页时序，单1GiB门命中不证明组件泄漏。 [报告](../../../docs/graduation/oxf_ram_report.md) · [独审](../../../docs/graduation/oxf_ram_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_ram_close_20261118.md)。

[OXF-RAM-OBS待审卡](../../../docs/graduation/oxf_ram_planner_synthesis.md)已批准并冻结于[OXF-RAM-OBS预注册](../../../docs/graduation/oxf_ram_obs_prereg.md)。

<a id="oxf-ram-obs"></a>

## [OXF-RAM-OBS] 单次受控内存观测 — closed_limited

`349.014 s` 墙钟/`287.097 s` 源时命中 `MemAvailable < 1 GiB` 停机，证实 `fast_livo` 峰值 `Pss = 11,210.132 MiB`（97.0%）及线性匿名堆增长主因。[预注册](../../../docs/graduation/oxf_ram_obs_prereg.md) · [报告](../../../docs/graduation/oxf_ram_obs_report.md) · [独审](../../../docs/graduation/oxf_ram_obs_review.md) · [Architect](../../../docs/arch/oxf_ram_obs_checkpoint.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_ram_obs_close_20261118.md) · [重整前全文](../../../research/archive/plan_history/plan_history_before_thesis_reframe_20261123.md)。

<a id="oxf-ram-fix"></a>

## [OXF-RAM-FIX] FAST-LIVO2 前端内存有界修复与 361 s 全窗验证 — closed

2026-11-19 UTC：新增默认关闭的 `vio/feat_map_max_frame_age`（`oxford_spires.yaml` 设 `400` 帧）及泄漏修复，单次 361s 验证实现 `fast_livo` 峰值 `Pss` **`11,210.132 → 1,279.691 MiB`（-88.6%）**、晚段斜率 `-0.0218 MiB/s`、前 287s 轨迹 RMSE 7.42 mm；闭合 B0 全窗派生（6,725 KF + 3,743 clouds）及 128/128 留出 UID 零泄漏。[预注册](../../../docs/graduation/oxf_ram_fix_prereg.md) · [解决报告](../../../docs/graduation/oxf_ram_fix_report.md) · [独审](../../../docs/graduation/oxf_ram_fix_review.md) · [Architect](../../../docs/arch/oxf_ram_fix_checkpoint.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_ram_fix_close_20261119.md) · [重整前全文](../../../research/archive/plan_history/plan_history_before_thesis_reframe_20261123.md)。

<a id="oxf-full-b1"></a>

## [OXF-FULL-B1] FIX全窗单臂CPU预门 — closed_limited

OXF-FULL-B1 closed_limited / CPU_NO_GO，未启动训练，不是训练失败。1x/360源秒计划释放READY+416.807294s，原420s仅余3.192706s，缺可靠初始化/收尾余量；10.592s为CPU索引实测参考，非物理下界。正式420+180≤600s/2阶段不改，候选450+180未批且不保证完成。 隔离证据仅真实bridge全量加载10,468事件与官方128 UID零交集＋合成provider/cache反例，不是全链PASS。来源27/27精确像素匹配为分层抽样；14云中2个尾部偏差未归因，1帧publication stamp缺失未闭环；这些异常不直接证明泄漏，unknown不得升级PASS。 [报告](../../../docs/graduation/oxf_full_b1_report.md) · [独审](../../../docs/graduation/oxf_full_b1_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_close_20261119.md)。

[下一CPU来源/配置定点卡](../../../docs/graduation/oxf_full_b1_planner_synthesis.md)已由CPU-FIX完成；B1-R1现按新660s合同批准。

<a id="oxf-b1-cpu-fix"></a>

## [OXF-B1-CPU-FIX] FIX 全量来源核验、Provider 旁路闭合与 B1 预算拆解 — closed

2026-11-19 UTC：`OXF-B1-CPU-FIX` 完成全部纯 CPU 核验并结案（0 CUDA、零重录、主仓库/冻结 `A6`/`OXF-GATE`/FIX replay 零修改）。全量 `6,725/6,725` KF（`001789.npz` 先发图后发 sidecar 竞态）与 `3,743/3,743` 点云（`pc[340]`/`pc[1021]` 及 `1,385` 帧 Pre/Post-VIO 步进尾差）获 `bag0.bag` 100% 来源认证与零泄漏验证；[B1 工作副本](../../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 以 opt-in（默认 OFF、零新增 CLI flag）闭合 `CameraProvider` 与 `PointCloudProvider` 双路径直连旁路，[`verify_b1_cpu_fix.py`](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py) 全项通过；端到端 `434.06–442.71 s` 预算分解排除 `420 s` 并产出不含 `140/160/170` 残留的候选草稿配置。独立只读 Reviewer（`0c6f4c0c-695e-4be9-86fc-3ad23315178c`）裁定 `ACCEPT WITH ERRATA`，4 项勘误已闭环修毕；`B1-R1`现由用户明确批准480+180=660s，执行仍须Architect确认实际命令。[解决报告](../../../docs/graduation/oxf_b1_cpu_fix_report.md) · [独审](../../../docs/graduation/oxf_b1_cpu_fix_review.md) · [Architect checkpoint](../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md) · [DEC-029](../../../research/decisions.md#dec-029-oxf-b1-cpu-fix独审结案与b1-r1-gpu预算交接) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_b1_cpu_fix_close_20261119.md)。

<a id="oxf-full-b1-r1"></a>

## [OXF-FULL-B1-R1] CPU准备停止 — closed_limited

OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。 [Planner报告](../../../docs/graduation/oxf_full_b1_r1_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r1_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r1_close_20261119.md)。

[R2 CPU预注册](../../../docs/graduation/oxf_full_b1_r2_prereg.md)两交件已批准；原480+180/两阶段额度未消耗，时限/窗口不重批，CPU与独审完成前不接受宿主启动。

<a id="oxf-full-b1-r2"></a>

### 2026-11-20 宿主唯一尝试追加（不覆盖原CPU记录）

B1-R1唯一宿主尝试启动失败、未到READY：guard child_exit/exit0、315.487717s、group_reaped=true，但iteration0、0有效梯度、无checkpoint/R4 close，评测未启动。首RGB/云因bag run id mismatch被R3拒收，无点云bootstrap。训练run ID被混作FIX采集身份，不能放宽来源校验；相机构造实际.cuda路径已走，计1触CUDA阶段/315.487717s，唯一训练机会已使用，不能用剩余额度补跑。 [独立宿主报告](../../../docs/graduation/oxf_full_b1_r1_host_attempt_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r1_host_attempt_review.md)。

[R3已批准CPU卡](../../../docs/graduation/oxf_full_b1_r3_prereg.md)已登记并派发；≤20min分离训练身份与FIX源身份，以真实首图/云正反例核bootstrap/READY并核深度绑定语义。即便CPU通过，也不授权再次宿主训练；重跑须另批完整单次480+180与新鲜run。

## [OXF-FULL-B1-R2] CPU评测闭环 — closed (`ACCEPT WITH ERRATA`)

OXF-FULL-B1-R2 CPU 候选闭环通过（A807s/141 项、B867s/40 项 CPU mock，B 返修及 `verify_b1_r2_b_fixups.py` 36/36 exit 0；真实 CUDA 性能/末梯度留待运行期）。前序 MCP 独审失败（`f07d3i` EOF exit 1、`ovi06w` 空返回）后，已由独立只读 Hydrogen Reviewer（`research` 子代理 `95672aa0-aed0-4fbd-89e3-e64e48bad2fa`）对同一保留候选完成逐文件交叉审查并签收 **`ACCEPT WITH ERRATA`**（3 项非阻断勘误不要求重跑 CPU 检查）。0 CUDA、480+180/≤2 阶段额度未消耗；宿主训练前仍须完成 Architect launch-ready 最终签收、授权 `prepare_b1_r1.py` 物化运行目录及隔离私有 ROS master 启动/清理配置。[汇总](../../../docs/graduation/oxf_full_b1_r2_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r2_review.md) · [Architect](../../../docs/arch/oxf_full_b1_r2_checkpoint.md) · [DEC-034](../../../research/decisions.md#dec-034-oxf-full-b1-r2独立hydrogen审查签收与宿主启动前条件) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r2_close_20261119.md)。

<a id="oxf-full-b1-r3"></a>

## [OXF-FULL-B1-R3] CPU身份修复 — closed_limited

OXF-FULL-B1-R3 closed_limited / CPU_FIX_VERIFIED_REVIEW_MISSING。Coder1052s exit0、51/51 CPU替身检查；Architect工程限定ok，身份分离与bootstrap/READY接口已有CPU证据。正式独立审查缺失，不能记科学PASS。旧宿主入口尚未调用R3 builder/config/评测放行门，不是launch-ready；第二次运行未授权。 [报告](../../../docs/graduation/oxf_full_b1_r3_report.md) · [Architect](../../../docs/arch/oxf_full_b1_r3_checkpoint.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r3_close_20261120.md)。

[OXF-FULL-B1-R4已批准预注册](../../../docs/graduation/oxf_full_b1_r4_prereg.md)合并≤20min真实入口接线与条件性480+180宿主申请；必须先补同一R3修复独审及最终新入口独审，指定Hydrogen不可用须用户授权替代。R4已登记planned，前门未过不CUDA，不自动补跑。

<a id="oxf-full-b1-r4"></a>

2026-11-22追加：[独立补审](../../../docs/graduation/oxf_full_b1_r3_review.md)cmamn2签收CPU身份接口与门禁逻辑，历史缺稿保留；不代表宿主launch-ready或真实GPU通过。R4入口尚须治理文件必存在、run ID边界及最终独审。

## [OXF-FULL-B1-R4] 宿主入口候选 — closed_limited

OXF-FULL-B1-R4 closed_limited / CPU_NO_GO。Coder e2he7u在1120s CPU预算超时，无最终汇总/报告；实际入口候选已落盘。临时fixture日志记录150梯度roster、128图CPU LPIPS 34.426s，但无双几何、guard终态/最终汇总，不能称全套或端到端通过。评测门尚缺release_plan/guard必存在、guard正常终态/回收/watermark校验；Architect及最终独审NO-GO。 [Planner报告](../../../docs/graduation/oxf_full_b1_r4_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r4_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r4_close_20261122.md)。

[R5预注册](../../../docs/graduation/oxf_full_b1_r5_prereg.md)已执行并受限结案。补门、完整落盘CPU结果及Architect/独审签收后才可按既有条件授权用未消耗480+180额度，当前不启动宿主。

<a id="oxf-full-b1-r5"></a>

## [OXF-FULL-B1-R5] CPU入口定点收口 — closed_limited

OXF-FULL-B1-R5 closed_limited：Coder 8b9yra在850s限时停止，留真实shell 128/150与360 ROI部分日志，无最终汇总、完整终态及最终技术独审，不能判通过；无ROS/CUDA。Neon ieqh7d exit0交正式范围裁决，接受受限结案，不构成技术PASS。 [报告](../../../docs/graduation/oxf_full_b1_r5_report.md)。

<a id="oxf-full-b1-r6"></a>

## [OXF-FULL-B1-R6] 稀疏有效深度fixture单次收口 — closed

OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。 [报告](../../../docs/graduation/oxf_full_b1_r6_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r6_review.md) · [Architect](../../../docs/arch/oxf_full_b1_r6_checkpoint.md) · [原合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r6_close_20261122.md)。

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。R6结案时无后台、无ROS、0 CUDA；后续宿主状态见下文。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

### R4真实宿主追加收口（不覆盖CPU历史）

R4真实宿主 closed_limited / PARTIAL。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；单seed组合效果，不判数据集达标或单因素收益。双ROI几何not_measured (timeout)，原180s未过、不重裁、不补跑。 [宿主报告](../../../docs/graduation/oxf_full_b1_r4_host_result.md) · [独审](../../../docs/graduation/oxf_full_b1_r4_host_result_review.md) · [合同快照](../../../research/archive/plan_history/plan_history_oxf_full_b1_r4_host_close_20261122.md)。

Neon首次rur6lf 300s超时无稿；定点54qc6a exit0/91s，会话a9d40f3b-fe3e-4213-a1a6-dedf67546e41，基于提供的已核实物摘录正式接受受限NVS与PARTIAL裁定，未独立重查仓库/主机。训练/评测/私有master均已退出，无运行中代理或后端进程，不再动GPU。watchdog零泄漏限其监控范围。

额外20min CPU几何补评由Neon裁定为预算关键节点，必须等待用户批准。仅提待审草案，不登记新实验或执行；原run与180s失败裁定保持。 [待审卡](../../../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)。

<a id="oxf-full-b1-supp"></a>

## [OXF-FULL-B1-SUPP] CPU几何补充测量 — closed

2026-11-23 UTC。用户明确批准关键停点预算，授权执行纯离线CPU几何补充评测，闭合G5（支持G7）表面几何指标。

- **执行与资源**：纯CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34 秒，未超 ≤20 分钟预算（消耗 27.8%）；0 GPU、0 ROS、0 重新训练、0 重新渲染。
- **原判定保持**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 裁定永久保持，离线结果单列为补充测量。
- **双ROI几何基线**：
  - 360s 全窗口：F1@0.10m = **0.5699**，中位数精度 **0.0637 m**，完成度中位数 **0.1025 m**；
  - 140s 历史窗口：F1@0.10m = **0.5981**（较历史 0.3587 大幅跃升 +0.2394），中位数精度 **0.0631 m**，完成度中位数 **0.0912 m**。
- **超时物理瓶颈**：分段耗时证实反投影与体素降采样耗时 <13s，核心瓶颈为 cKDTree 双向查询净耗时 **320.80 秒**（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。
- **文书闭环**：[解决报告](../../../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [独立审查](../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect检查点](../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md) · [closed dossier](../../../research/experiments/closed/OXF-FULL-B1-SUPP/meta.md) · [DEC-046](../../../research/decisions.md#dec-046-用户批准b1既有产物离线cpu几何补充评测结案)。

---

<a id="thesis-reframe"></a>

## [THESIS-REFRAME] 论文核心创新点（D/B/G）、理论边界与三赛道受限基准 — proposed

**算法主线**（详见 [讨论汇总 §3–§4](../../../dissertation/thesis_innovation_and_targets_20261122.md) 与 [claim_ledger §B](../../../research/claims/claim_ledger.md#section-b--待验证方法假设理论命题与查新边界category-b-hypotheses--conditional-propositions)）：
> **先判断观测是否可靠（I / 模块 D）→ 决定有限训练时间用在哪里（II / 模块 B）→ 决定有限高斯面元用在哪里（III / 模块 G）→ 输出低动态污染、长期稳定的静态地图。**

1. **模块 D（创新点 I）— 多模态时空一致性的类别无关动态可信度估计**：以相邻帧位姿 + 2DGS/稀疏 LiDAR 深度计算静态光流预测 $\mathbf f_s$，构造自运动补偿残差 $\mathbf r=\mathbf f_o-\mathbf f_s$ 与二维马氏假设检验 $D^2\sim\chi^2(2)$（有条件控制误报率 $\alpha$），结合 LiDAR 跨帧一致性与三态概率维护及软静态后验权重 $\hat q(X)$；语义检测器仅作可选辅助先验，**核心类无关性能必须在无目标类别先验下独立验证**（目标 `G15`）。
2. **模块 B（创新点 II，主攻优先级 #1）— 可信度与遗忘感知的固定预算关键帧调度**：针对 32 帧滑窗每帧仅 ~7 次更新与 3.0–4.5 dB 离窗退化，构建“新关键帧 + 滑窗 + 小规模回放池”，以归一化优先级 $S_i=\frac{C_i(\alpha F_i+\beta E_i+\gamma N_i)}{T_i+\varepsilon}$ 分配固定预算，结合重要性采样方差最小化（$p_i^*\propto w_i\|\nabla L_i\|$）与可选一阶历史梯度保护（$g'$），禁止离线追加训练（目标 `G14`）。
3. **模块 G（创新点 III）— 静态可信度约束的自适应二维高斯增密**：依据切平面局部误差界 $e_{\mathrm{geom}}\le \kappa r^2/2$ 与最优密度 $n^*(x)\propto[W(x)\kappa(x)^2]^{1/3}$，结合 LiDAR 局部协方差/曲率自适应初始尺度与“静态置信度 + 跨视角可见性 + 可靠光度残差”门控 split/clone/merge（目标 `G16`）。
4. **可选扩展（非 I/II/III 前置）**：遮挡释放后背景恢复；动态体素反馈 FAST-LIVO2 前端（仅实际修改前端观测/历史地图并对照真值轨迹后才可报告 ATE/RPE）。
5. **受限基准（Track A / B / C）**：*Resource-Constrained Dynamic LIVO-GS Online Mapping Benchmark*（RTX 3060 6 GB / 320×240 / ~20 Hz / ROS 1× $\ge 5\text{ min}$ / 严禁回放后离线精修），详见 [metrics_protocol §7](../../../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)。

<a id="phase1-diag"></a>

## [PHASE1-DIAG] 第一阶段：低侵入诊断实验（DIAG-B / DIAG-G / DIAG-D）— closed / measured

> 用户批准纯 CPU 只读打包方案（[DEC-048](../../../research/decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案)）：**0 GPU、0 ROS master、`code_metrics.py` 确认全部核心 SLAM 源码 0 改动**；三卡均完成独立只读 `research` 子代理审稿与勘误闭环。

### DIAG-B（归属 `G14`）：固定预算采样与遗忘分层 — `closed / measured`
- **实测（0.902 s CPU）**：Oxford 248 帧中仅 32 留窗（最少仅 `1` 次更新），216 离窗帧中 **51.9%** 零后续回放、`out105` 遗忘斜率 **-2.663 dB / 100 s**（`r=-0.361`），回放池保留中位高 **+1.559 dB**（`all128`）/**+2.777 dB**（`out105`）；D01 `P3` 三种子均呈中段下探（`16.21–16.53 dB`）。
- **结论与闭环**：证实 `K=32, p=0.3` 固定回放池失效机制；[报告](../../../docs/graduation/diag_b_report.md) · [复核 `ACCEPT WITH ERRATA`](../../../docs/graduation/diag_b_review.md) · [检查点](../../../docs/arch/diag_b_checkpoint.md) · [dossier](../../../research/experiments/closed/DIAG-B/meta.md)。

### DIAG-G（归属 `G16`）：高斯尺度、解耦曲率–密度与增密损耗 — `closed / measured`
- **实测（15.645 s CPU）**：解耦固定半径 `R=0.60 m` 实测 Oxford 密度–曲率对数斜率仅 **0.304215**（目标 `2/3`），Q3 密度下跌、`27.53%` `e_geom>0.05m`、1.353M opacity prune 及 98.30% merge 拒收；D01 动态锥 `aniso>4` 翻倍（`11.35% vs 5.93%`）、密度减半，11,607 视场外面元滞留低透明度（`<0.1` 占 `87.62%`）。
- **结论与闭环**：确立局部误差–曲率密度缺口与未投影延展鬼影；[报告](../../../docs/graduation/diag_g_report.md) · [复核 `ACCEPT WITH ERRATA`](../../../docs/graduation/diag_g_review.md) · [检查点](../../../docs/arch/diag_g_checkpoint.md) · [dossier](../../../research/experiments/closed/DIAG-G/meta.md)。

### DIAG-D（归属 `G15`）：无语义自运动残差、$\chi^2$ 校准与 CPU 耗时 — `closed / measured`
- **实测（3.778 s 提取 + 144.25 s CPU）**：冻结 D02 `84` 帧揭露 `/aft_mapped_to_init` 双分支锯齿（`d2`: `16.79->4.77 mm`），去锯齿使稀疏静态中位流残差降至 `0.7280 px`；零语义 `Arm3` 达 AUROC **0.6917/0.7167**（稀疏）与 **0.6980/0.7344**（Voronoi 全图），`fast_preset` CPU **P95 = 19.20 ms**（`<=20 ms` 达标），并发现 `dt>=60ms` 跳帧拖尾及 `Arm2b` 光度互补（`rec@fpr5 = 19.86%`）。
- **结论与闭环**：验证纯 CPU 类无关前端机理并锁定 Phase 2 三项护栏；[报告](../../../docs/graduation/diag_d_report.md) · [复核 `ACCEPT WITH ERRATA`](../../../docs/graduation/diag_d_review.md) · [检查点](../../../docs/arch/diag_d_checkpoint.md) · [dossier](../../../research/experiments/closed/DIAG-D/meta.md)。

<a id="phase2-core"></a>

## [PHASE2-CORE] 第二阶段：主攻创新点研发（B → D → G → 可选扩展）— roadmap

1. **优先攻关模块 B（`SCHED`，归属 `G14`）**：
   - **`SCHED-B1`（`closed / measured (CPU)`，[DEC-049](../../../research/decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)）**：纯 CPU 独立模块 [utils/sched_budget.py](../../../utils/sched_budget.py)（0 CUDA/ROS、最长函数 `82 <= 150`、`code_metrics.py` 0 核心修改）、6/6 单测 [test_sched_b1.py](../../../scripts/tests/test_sched_b1.py)（IS 方差降 `-65.6%`: `0.06807->0.02342`）及 Oxford/D01 5 臂轨迹消融（[prereg](../../../docs/graduation/sched_b1_prereg.md) · [landing](../../../docs/arch/sched_b1_landing.md) · [report](../../../docs/graduation/sched_b1_report.md) · [checkpoint](../../../docs/arch/sched_b1_checkpoint.md) · [review](../../../docs/graduation/sched_b1_review.md) · [dossier](../../../research/experiments/closed/SCHED-B1/meta.md)）。`legacy_b5` 与生产 `RepresentativeReplayPool` 位级一致；`A4` 将 Oxford 拒绝入池 `112->1`、离窗零回放 `52.31%->2.31%`（`211/216` 覆盖）、D01 `22.00%->0.00%`（`50/50`）、滑窗末帧最少更新 `2->6`（`100% >=6`）、留出空间 `tail_gap` 中位降 `-41.7%`/`-73.0%`（`A5` `-57.6%`，在 `w_model` 投影 `2,996` / `976` 冲突步），调度步 CPU 开销 P95 `176.44 us`；`REV-SCHED-B1` 裁定 `ACCEPT WITH ERRATA` 且 4 项勘误闭环。
   - **`SCHED-B2`（`closed_limited / ACCEPT WITH ERRATA`，[DEC-052](../../../research/decisions.md#dec-052-sched-b2-stage-1-gpu-试点结案accept-with-errata与并行预研包汇总)）**：完成 [utils/sched_slam_adapter.py](../../../utils/sched_slam_adapter.py)、`train_slam.py` 5 个默认关闭 `[SCHED-B2, experimental]` 钩子（`7343` 行、`training()=3100`、`scene/__init__.py` 0 改动）、`scripts/sched_b2_test.py`（`5/5` PASS）与硬件限频仿真（[laptop_gpu_emulation.md](../../../docs/arch/laptop_gpu_emulation.md)，`100 W / 1455 MHz` + `6144 MiB`）；首试 `b0` 因宿主 SMR HDD SQLite 阻塞超时 `exit 124` 留档，切换 `/dev/shm` 后配对 Oxford `360 s`（`b0_r2` vs `b1_r2`）实现离窗零回放 `51.85% -> 3.24%`、窗尾 `min_updates 1 -> 6`、`0` 泄漏/`0` OOM、峰值 VRAM `4689 -> 4071 MiB`、中位 `16.30 iter/s`（`0.0%` 降幅），$\Delta_{\mathrm{forget}}$ 均值 `-1.170` vs `-1.546 dB`（中位 `-1.053` vs `-0.892 dB`），`in23` `-0.273 dB` / `out105` `+0.115 dB` / `all128` `+0.045 dB`（[报告](../../../docs/graduation/sched_b2_report.md) · [独审 `REV-SCHED-B2`](../../../docs/graduation/sched_b2_review.md) · [checkpoint](../../../docs/arch/sched_b2_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_sched_b2_close_20261126.md)）。
   - **`SCHED-B2-R2`（`closed_limited / ACCEPT WITH ERRATA`，[DEC-053](../../../research/decisions.md#dec-053-sched-b2-r2-单因素消融结案accept-with-errata与-g14-stage-1-机制验证)）**：在 [utils/sched_budget.py](../../../utils/sched_budget.py) 新增双子池空间锚点保留（`--sched_b2_anchor_slots [SCHED-B2-R2, experimental]`，`train_slam.py=7345 <= 7359`, `training()=3100`, `flags=242`, `scene/__init__.py=2201` 0 改动，`6/6` CPU 测试 PASS），闭环 E1/E3 勘误并完成 `B2a (no IS, anc=0)` vs `B2b (anc=24, rot=8, no IS)` 单因素消融：`B2a` 证伪 IS 致降假说（`in23 14.413`, `out105 -0.237 dB` vs `B1`）；`B2b` 恢复 `min_uid=13`（`E/M/L=10/5/17`）、`4800` 后早期回放 `178->267`、离窗零回放 **`1.85%`**、P90 遗忘 **`+2.445 dB`**、重度 `16.2%`、`in23 14.522 dB`（仍较 `B0 14.724 dB` 低 `-0.202 dB`），`G14` 保持 open（[预注册](../../../docs/graduation/sched_b2_r2_prereg.md) · [报告](../../../docs/graduation/sched_b2_r2_report.md) · [独审 `REV-SCHED-B2-R2`](../../../docs/graduation/sched_b2_r2_review.md) · [checkpoint](../../../docs/arch/sched_b2_r2_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2-R2/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_sched_b2_r2_close_20261126.md)）。
   - **`SCHED-B2-R3`（`closed_limited / ACCEPT WITH ERRATA`，[DEC-054](../../../research/decisions.md#dec-054-sched-b2-r3-22-矩阵补齐与-u_floor-消融结案accept-with-errata)）**：零核心 SLAM 代码改动（`train_slam.py=7345`, `training()=3100`, `flags=242`, `scene/__init__.py=2201`），补齐 `2×2` `(IS × AnchorSlots)` 矩阵并做 `u_floor` 消融：`B3a (IS=ON, anc=24, u=6)` 在全部 `three_tier` 组达到 Pareto 最优（`in23 14.566`, `out105 12.566` 胜 `B0 12.519` / `B2b +0.325 dB`, `all128 12.925` 胜 `B2b +0.274 dB`, `zrep 2.31%`, 峰值显存 `4263.0 MiB` 较 `B0 -426 MiB`），但 `in23` 仍较 `B0 14.724 dB` 低 `-0.158 dB`（确立纯调度单模块上限）；`B3b (IS=ON, anc=24, u=4)` 全 NVS 与遗忘指标退化（`in23 14.509`, `out105 12.371`, `all128 12.755`, P90 `+3.176 dB`），验证 `u_floor=6` 为优；`G14` 保持 `open`，待后续叠加 Module D（`CRED-D2`）与 Module G（`DENS-G2`）（[预注册](../../../docs/graduation/sched_b2_r3_prereg.md) · [报告](../../../docs/graduation/sched_b2_r3_report.md) · [独审 `REV-SCHED-B2-R3`](../../../docs/graduation/sched_b2_r3_review.md) · [checkpoint](../../../docs/arch/sched_b2_r3_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2-R3/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_sched_b2_r3_close_20261126.md)）。
2. **随后攻关模块 D（`CRED`，归属 `G15`）**：
   - **`CRED-D1`（`closed / measured (CPU)`，[DEC-050](../../../research/decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案)）**：纯 CPU 独立模块 [utils/cred_dynamic.py](../../../utils/cred_dynamic.py)（`0` `torch`/CUDA/ROS、AST 最长函数 `105 <= 150`、`code_metrics.py` `0` 核心修改）、6/6 单测 [scripts/cred_d1_test.py](../../../scripts/cred_d1_test.py)（$J_d$ 有限差分 `5.94e-5`、$\chi^2_{95}$ `fpr=0.0493`、§4.2 上界成立）及 D02 5 臂零语义冻结基准（[prereg](../../../docs/graduation/cred_d1_prereg.md) · [landing](../../../docs/arch/cred_d1_landing.md) · [report](../../../docs/graduation/cred_d1_report.md) · [checkpoint](../../../docs/arch/cred_d1_checkpoint.md) · [review](../../../docs/graduation/cred_d1_review.md) · [dossier](../../../research/experiments/closed/CRED-D1/meta.md)）。`C1` 锚定 `DIAG-D`（`0.6917 / 0.1251`）；`C2` 将静态 $\chi^2_{95}$ 误报降 **`-36.44%`**（`0.1251->0.0795`）并近翻倍 `Rec@FPR5`（`0.1068->0.2112`）；`C4` 达 `AUROC=0.7231 / Rec@FPR5=0.2771 (2.59x) / F1=0.3311`；`C5`（`OMP=1/OPENBLAS=1/cv2=1`）端到端 **CPU mean `14.01 ms / P95 15.44 ms`**（`<= 20 ms` PASS）；`REV-CRED-D1`（`0b046073-3858-44d3-8254-8ebb1d137a3b`）裁定 `ACCEPT WITH ERRATA` 且 3 项勘误闭环。
   - **`CRED-D2`（`closed_limited / ACCEPT WITH ERRATA`，[DEC-055](../../../research/decisions.md#dec-055-phase-2-dbg-多模块-gpu-试点cred-d2--dens-g2--bdg与-ch2-文献清理结案)）**：完成 `ros_bridge.py`（`1325`, `+6 <= +8`）、`scene/__init__.py`（`2210`, `+9 <= +12`，仅对 `not is_test_frame` 在 `_cameras_lock` 外执行）、`train_slam.py`（6 个默认关闭 `[CRED-D2, experimental]` 参数，`training()=3072 [-37]`）接线与纯 CPU 门禁（`scripts/cred_d2_test.py` `6/6` PASS，D02 `P95=18.66 ms <= 20 ms`）；在 Oxford `360 s` 跑通 `bd`/`bdg`（[report](../../../docs/graduation/cred_d2_report.md) · [review `REV-CRED-D2`](../../../docs/graduation/cred_d2_review.md) · [closed dossier](../../../research/experiments/closed/CRED-D2/meta.md)）。
   - **`CRED-D3`（`closed_limited / ACCEPT WITH ERRATA` | Freeze Gate F1 `PASS — FREEZE`，[DEC-056](../../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)）**：新增半分辨率 `fast_dis`（`dis_ultrafast@0.5`）、`soft_floor=0.25` 与 10 列逐关键帧 `cred_d2_log.csv`（`0` 新增 flag，`train_slam.py=7474 [-29]`，`7/7` CPU PASS D02 `P95=7.64–9.57 ms` / `AUROC_g=0.7906`）；完整闭环 `D-E1..D-E3`：`bd_r2` 实时 `P95=16.15 ms`、`bdg_r2` `17.41 ms <= 20 ms`（`0` 豁免），`bd_r2` 在全部留出划分超越 `B3a`（`in23 14.583`, `out105 12.593`, `all128 12.950`, `+7.01%` `iter/s`, `ledger_closed=True`, TLS `F1 0.4701`）；**`G15` 保持 `open`** 待 Stage 2 D01/D02 与 Track B 实测（[landing](../../../docs/arch/cred_d3_landing.md) · [prereg](../../../docs/graduation/cred_d3_prereg.md) · [report](../../../docs/graduation/cred_d3_report.md) · [review `REV-CRED-D3`](../../../docs/graduation/cred_d3_review.md) · [checkpoint](../../../docs/arch/cred_d3_checkpoint.md) · [closed dossier](../../../research/experiments/closed/CRED-D3/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_phase_a_close_20261126.md)）。
3. **再攻关模块 G（`DENS`，归属 `G16`）**：`DENS-G1` **closed / measured（纯 CPU，`DEC-051`）**（[report](../../../docs/graduation/dens_g1_report.md) · [dossier](../../../research/experiments/closed/DENS-G1/meta.md)）→ **`DENS-G2`** **closed_limited（`DEC-055`）**（[report](../../../docs/graduation/dens_g2_report.md) · [review `REV-DENS-G2`](../../../docs/graduation/dens_g2_review.md) · [closed dossier](../../../research/experiments/closed/DENS-G2/meta.md)）→ **`DENS-G3` + Task `A0`（`closed_limited / ACCEPT WITH ERRATA` | Freeze Gate F1 `CONDITIONAL PASS`，[DEC-056](../../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)）**：`A0` 补齐 `b0_r2_measured` TLS（`chamfer 0.5718 m / F1 0.5401`）；锁定 `(0.035, 0.50, 0.5)`（`+2` 旧默认 `[DENS-G3, experimental]` 参数，`train_slam.py=7474 / training()=3072 / flags=256`，`8/8` CPU PASS `P95<=7.82–7.99 ms`），`bg_r2` 全面帕累托支配 `bg`（`all128 +0.516 dB`，精确封顶 `593,098`，TLS `acc -10.41% / chamfer -8.25%` vs `B3a`），`bdg_r2` 恢复 `+0.623 dB` `all128`（`acc -15.02%`, `ledger_closed=True`, `P95=17.41 ms`）；附 `(C1)/(C2)` 条件冻结转入 Stage 2，**`G16` 与 `G17` 保持 `open`** 待 Stage 2 D01 鬼影实测（[landing](../../../docs/arch/dens_g3_landing.md) · [prereg](../../../docs/graduation/dens_g3_prereg.md) · [report](../../../docs/graduation/dens_g3_report.md) · [review `REV-DENS-G3`](../../../docs/graduation/dens_g3_review.md) · [checkpoint](../../../docs/arch/dens_g3_checkpoint.md) · [closed dossier](../../../research/experiments/closed/DENS-G3/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_phase_a_close_20261126.md)）。
4. **Phase B 实机验证（`STAGE2-M3DGR`，`closed / PASS`，[DEC-057](../../../research/decisions.md#dec-057-stage2-m3dgr-phase-b-实机验证与-phase-c0-track-b-规范结案)；⚠️ `OCC01` 已于 `DEC-058` 作废）与 Phase C0**：零核心 SLAM 改动（`7474/3072/256`，仅回填 `+33` 行 `utils/source_identity.py`）、冻结 `DEC-056` 参数下完成 `D02`（5 臂有效：`d02_bdg3` 全项胜出 `d02_b3a` `+0.434 dB`, `19.8 iter/s`, `674 MiB`；`d02_b0` 保留 `+0.338 dB`；`0` 泄漏、`CRED P95 <= 15.99 ms`、ATS 闭合 `D3-E2`）及 Phase C0 [track_b_capture_protocol.md](../../../docs/graduation/track_b_capture_protocol.md) 与 `Ch.2` 尾项同步；`Occlusion01` (`occ_*`) 因真值为纯青色镜头遮挡屏已于 `DEC-058` 正式作废（[closed dossier](../../../research/experiments/closed/STAGE2-M3DGR/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_stage2_m3dgr_close_20261128.md)）。
5. **位姿精修与双场景修复（`SLAM-POSE-R1`，`closed / PASS`，[DEC-058](../../../research/decisions.md#dec-058-slam-pose-r1-结案与-occlusion01-正式作废)）**：落地 `utils/{pose_refiner,traj_bridge,traj_eval,slam_health}.py` 与薄钩子（`train_slam.py=7516`, `training()=3060 <= 3072 [-12]`, `flags=271 [+15 default-OFF]`），在正常光照双场景（`D02` 4 臂 `140 s` + `Oxford keble_04` 2 臂 `360 s`，`seed=1`, `100.0 W / 1455.0 MHz` + `6144 MiB`, `0` 泄漏/`0` OOM）通过 `REV-SLAM-POSE-R1: PASS`（`PR1-E1..PR1-E5`）：`--cred_d2_raw_cadence` 闭环 `S2-E3`（`q_mean` 4.11× `0.1259->0.5170`, `d02_fix_bdg_pose` 消除行走人影鬼影）；Oxford `--white_background` 拉升官方 NVS-128 `+4.49/+5.00 dB`、`raw_virtual_rgb 20.39/20.47(in) dB`、消除遗忘（`+2.51->-0.20 dB`）并达 `PoseRefiner 99.6%` 接受率（`ATE mean -2.2% / med -6.1% / RPE trans -6.2 mm`, `tls_360s: not_run`）；盘点 `/home/zcyf/dataset_search` Phase D 原始包（`M2DGR` / `UrbanNav`，`not_measured`）（[prereg](../../../docs/graduation/slam_pose_fix_prereg.md) · [landing](../../../docs/arch/slam_pose_fix_landing.md) · [report](../../../docs/graduation/slam_pose_fix_report.md) · [review `REV-SLAM-POSE-R1`](../../../docs/graduation/slam_pose_fix_review.md) · [checkpoint](../../../docs/arch/slam_pose_fix_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SLAM-POSE-R1/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_slam_pose_r1_close_20261129.md)）。**`G4/G8/G10/G14/G15/G16/G17` 仍维持 `open`**，下一步候选为室外 `steps=4–5` + 室内 `--pose_refine_mode window` 连续 BA（`G10`）、Track B 采集（`G13`/`G15`）、Phase D `M2DGR`/`UrbanNav` 前端回放及 Stage 3 $2^3 \times 3$ 种子。
6. **可选扩展（E1/E2）**：遮挡释放背景恢复与动态体素反馈前端作为扩展单列，不阻塞 `B/D/G` 主线交付；实施前须遵从 `research/code_health.md` 与 `G12` 代码架构拆分门禁。

<a id="phase3-bench"></a>

## [PHASE3-BENCH] 第三阶段：受限基准冻结、2³ 全因子消融与外部对比 — roadmap

1. 锁定并冻结开发/测试序列（M3DGR 动态/遮挡/光照、Oxford-Spires、自采 4–6 段未知动态类别、静态高纹理及 TUM/Bonn 视觉对照）、GT 静态掩膜与固定超参；冻结后禁止依据测试结果反选序列。
2. 在同一冻结基准上复现当前统一基线，运行 **Track A / Track B / Track C** 指标。
3. 执行 **$2^3$ 模块级全因子消融（`ABL-DBG`：`Baseline, D, B, G, D+B, D+G, B+G, Full`）**（$\ge 3$ 随机种子，按独立序列报告均值与置信区间）。
4. 在同因果协议与 6 GB 预算下开展**外部强基线公平对比（`G9`：GS-LIVM、Gaussian-LIC、WildGS-SLAM 等）**，同步绘制质量–时间/预算曲线（离线结果仅作带标注上界；不可运行基线仅报告资源上限/失败原因，不将 PSNR 设为 0）。
5. 依据真实统计结果与 [claim_ledger §C](../../../research/claims/claim_ledger.md#section-c--建议研究目标与领先性表述边界category-c-proposed-targets--claim-templates) 严格裁定论文可支持的领先性结论。
