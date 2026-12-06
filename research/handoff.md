# Handoff Note

SEED-OXF-R1 结案（`closed`，`Oxford keble_04` `360 s @ 1.0x` `--white_background --pose_refine_mode off` 零语义 `3 × 2 = 6` 臂，`0` 核心 SLAM 改动 [`train_slam.py=7544`, `training()=3059`, `flags=278`]，Codex Round 4 **`PASS`**）。`6/6` 臂训练（`3,035.276 s`）与加固评测（`417.465 s`，含纯 CPU `360 s` TLS；端到端 `3,452.741 s <= 4,500 s`）均 `exit=0`，`0` 泄漏/`hard_stops=[]`、`100.00 W / 1455 MHz`、训练/评测 `torch_reserved 1,862–2,062 / 612–732 MiB <= 6,144 MiB`（`attempts_failed/` 完整保留 `2` 次冷启动失败）。`3/3` 种子通过等规模 `terminal_N`（`586,758 <= 637,750`, `-8.0%`）、离窗零重放 `54.94% -> 8.95%`（配对 `-45.99 ± 3.08 pp`, `6.1×`）与静态可信度（`q_mean=0.8818`, `dyn_ratio=4.21%`, `P95=15.07 ms <= 20 ms`）；在纯静态且关闭位姿精修下，`BDG` 未超越 `B0` 于 $\Delta_{\mathrm{forget}}$（`1.6015` vs `1.5442 dB`）、`all128 PSNR`（`17.2883` vs `17.4667 dB`, `in23 16.8546 / 16.9679 < 22.0 dB`）、`raw_virtual_all_psnr`（`20.3251` vs `21.0800 dB`）与 TLS 几何（`chamfer 0.5092` vs `0.4698 m`, `F1@0.10 0.3381` vs `0.4389`）。**`In flight: none`**，残留 ROS/前端/2DGS 进程 `0`；GPU 0 若需恢复桌面 170 W 默认限制，可执行 `sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`。[报告](../docs/graduation/seed_oxf_r1_report.md) · [复核](../docs/graduation/seed_oxf_r1_review.md) · [档案](experiments/closed/SEED-OXF-R1/meta.md)

BACKEND-ZERO-R1 结案（`closed`，`12/12` 反平衡臂与加固评测均 `exit=0`，`0` 核心 SLAM 改动，Codex Round 4 `PASS WITH ERRATA`）。Stage 0 改用确定性锁步 `front_replay` 生成 `F_zero`（`R2_gs_relaxed`）派生包（`2,992` 对 `0 ns` RGB/Odom、`5,984` 点云、`149.525 s`、`ATE diff = 0.0057 <= 0.15 cm`、`MAD = 0.0/255`、`196` 未匹配帧隔离至 `test`）；在 `M3DGR Dynamic02`（`140 s @ 1.0x`、`320×240`、`500` 点、桌面 `170 W / 2100 MHz` + `6,144 MiB` 上限）上，`F_zero` 提升 `B0/BDG` 框外 `outside_box_psnr` `+0.142 / +0.212 dB`（`18.5053 / 18.3757 dB`）、视觉清理前景人影（`fixed_11`/`fixed_17`）、保留全部 `84` 训练帧与 `0.000 ms` 同步差（校准 `+0.100 s` 交叉杆臂 `ATE 0.665 cm`）；等高斯上限下 `F_zero+BDG` 压降 $\Delta_{\mathrm{forget}}$ 至 `-0.1400 dB`、`3/3` 种子离窗零重放 `0.00%`（`0/52`）、更新率 `+1.88 iter/s`（`23.95 iter/s`, `CRED P95 <= 14.43 ms`），但全图 `PSNR` 较 uncapped `F_zero+B0` 微退 `-0.146 dB` 且四组 `fixed40 PSNR`（`16.728–16.989 dB`）仍低于 `DEC-014` `22.0 dB` 线。**`In flight: none`**，残留 ROS/前端/2DGS 进程 `0`，`G8 / G10 / G14 / G15 / G16 / G17` 维持 `open`，后续可推进 `Oxford keble_04` 3 种子、`2^3 × 3` 模块消融、Track B 采集或 Phase D（`M2DGR` / `UrbanNav`）。[报告](../docs/graduation/backend_zero_r1_report.md) · [复核](../docs/graduation/backend_zero_r1_review.md) · [档案](experiments/closed/BACKEND-ZERO-R1/meta.md)

FRONT-ZERO-R2 结案（`closed`，`13/13` 隔离臂 `exit=0`，`0` 核心 SLAM 改动，Codex `PASS WITH ERRATA`）。修复全部 4 项 `FRONT-ZERO-R1` Codex 勘误并通过编译 C++/Python/CUDA 单测；Stage 1 实证室外全球 LIO 长尾降权（`c=3.5`，仅降权 `0.8%`）在 `Oxford` 因 Z 轴误差扩大触发 **`+7.42% / +6.89% > +3.0%`** 静态护栏失败、`R2_ncc25` 未在 `Dynamic03` 胜过 `R1_Z1`，触发 **`no CPU winner`** 回退 `R2_z1_fix`（`ncc=0.5`）；Stage 2 `R2_gs_relaxed`（`alpha >= 0.65`, `d_min - z > 0.25 m`, `<= 25 m`, 精确查询位姿）使 `Dynamic01/02` 交叉杆臂 ATE 保持 **`0.6005 / 0.5976 cm`（`-60.86% / -55.20%` vs `A_raw`）**、`Dynamic03` `17.4387 cm (-0.55%)`、`Oxford` **`3.5573 cm (-1.10% PASS)`** 且 0 误剔（峰显存 `105.6–137.6 MiB`、`0` 因果违例），并由漏斗遥测揭示 `Dynamic03` `120k/8-step` 稀疏 2DGS 仅 `0.66%` LIO 点通过中心先验支撑（`alpha_p50=p90=0.0`）。建议停止前端定位微调，按已批准计划直接转入 **Option B（`BACKEND-ZERO-R1`，多种子后端 `B/D/G` 闭环建图）**。残留 ROS/前端/2DGS 进程为 `0`。[报告](../docs/graduation/front_zero_r2_report.md) · [复核](../docs/graduation/front_zero_r2_review.md)

FRONT-ZERO-R1 结案（`closed`，`13/13` 隔离臂 `exit=0`，`0` 核心 SLAM 改动，Codex `PASS WITH ERRATA`）。零语义 `Z1`（原生分辨率+VIO Cauchy/NCC）与因果 2DGS 先验 `Z3_2dgs_prior` 在冻结交叉杆臂口径下将 `Dynamic01/02` 真实 ATE 从 `1.534/1.334 cm` 压低至 `0.596–0.598 / 0.599–0.600 cm`（`-61.1% / -55.1%` vs `A_raw`，保留视觉有效权重 `Vw=9.3–10.4`），静态护栏 `Oxford_keble_04` 达 `3.5789 cm`（`-0.50% <= +3.0%`）且零误剔（`peak VRAM 103.6–137.6 MiB <= 6144 MiB`、`query P50=2.8–3.3 ms`、`0` 因果违例）；未区分三维遮挡的 `Z2` 在 `Oxford` 因跳过 `1.52M` 点退化 `+17.36%`（负结果完整留档）；全序列原始点对点 ATE（`-3.38% / -2.41% / -0.55%~-1.94%`）未跨过 `-10%` 门限，暂不启动 Phase 2 实时多进程联调，待用户决定：室外轻量化 LIO 长尾/放宽 NCC 消融或推进 `B/D/G` 多种子闭环。残留 ROS/前端/2DGS 进程为 `0`。[报告](../docs/graduation/front_zero_r1_report.md) · [复核](../docs/graduation/front_zero_r1_review.md)

FRONT-BASE-R1 结案（`closed`，`18/18` 臂隔离回放 `exit=0`，`0` 核心 SLAM 改动）。完成 `Dynamic01/02/03` + `Oxford_keble_04`（`300 s`）全量基线与零语义残差摸底，并定位出此前 `M3DGR` 表观 `14 cm` 地板来自约 `20 cm` 未标定刚体杆臂（交叉去杆臂后 `Dynamic01/02` `B_lio` 达 `0.556/0.563 cm`，未过滤 VIO `A_raw` 拉升至 `1.534/1.334 cm`、`640×480` 达 `2.606/2.427 cm`；`Dynamic03` 原生 `640×480+th150` 降至 `17.329 cm` 且 LiDAR `>10 cm` 为室内 10×；静态 `Oxford` `3.597/3.504/3.681 cm`）。下一步待批 **Round 2 (`FRONT-ZERO-R1`)**：零语义静态 2DGS 渲染先验 + LiDAR/VIO 残差软降权反哺 ESIKF（彻底无语义）。残留 ROS/前端进程为 `0`。[报告](../docs/graduation/front_base_r1_report.md) · [复核](../docs/graduation/front_base_r1_review.md)

FRONT-MOTION-R4 结案（`closed_limited`，`0` 核心 SLAM 改动）。协同实施 `(U,A,Z,H)` 后，已知 192 点检出升至 `119/138`（`46/53` 区）并救回 `D02 P25`；盲锁独立验证中室内 `D01-val4`（运动 `30/30`、静态 `11/11`、`+7` 区）与 `D02-val4`（静态 `3/3`、运动 `44/44`）全部过门，但室外 `D03-val4` 运动 `24/41 < 2/3` 且因远距双目 `z²` 深度噪声底丢失 `F26-R3`。按预注册阻断 `FRONT-DYN-R2` 定位试跑，建议停止纯图像/双目 RGB-D 配对深度规则修补，转向直接利用三维 LiDAR 局部地图一致性残差 + 静态 2DGS/3DGS 先验的紧耦合动态降权路线（待用户审批）。残留 ROS/前端进程为 0。[报告](../docs/graduation/front_motion_r4_report.md) · [复核](../docs/graduation/front_motion_r4_review.md)

FRONT-MOTION-R3 结案。背景参照显著改善（D03-diag `F14` 补回 9 运动点、D03-new 轴向 `6/41→16/41`），但 D03-new 联合门因 `F42 P46` 回退阻断少检 1 区域（`13/19` vs `14/19`）、D01-new 轴向 `0/29`（联合 `19/29 < 2/3`）、D02 `P25` 仍误剔（`|dz|=0.259 > 0.109 m`）。未晋级定位试跑，残留 ROS/前端进程为 0。[报告](../docs/graduation/front_motion_r3_report.md) · [复核](../docs/graduation/front_motion_r3_review.md)

FRONT-MOTION-R2 结案。配对深度在 D03 补回 2 个运动点（同一区域），D02 新时段未增加运动区域，反而误剔 1 个站定者点。未晋级定位试跑。 [报告](../docs/graduation/front_motion_r2_report.md) · [独审](../docs/graduation/front_motion_r2_review.md)

FRONT-MOTION-R1 已结案。D03 补偿位移救回 7/7 静态点、继续剔除 11/32 运动点，风险 1/12。联合门未过，未启动定位试跑。 [报告](../docs/graduation/front_motion_r1_report.md) · [独审](../docs/graduation/front_motion_r1_review.md)

FRONT-MASK-R2 已结案。D01 截断运动行人 1/14 → 13/14，静态点救回 14/15；新增剔点中静态或未知 13/24 超标，旧池运动样本仅 1 个。不晋级定位试跑。 [报告](../docs/graduation/front_mask_r2_report.md) · [复核](../docs/graduation/front_mask_r2_review.md)

FRONT-MASK-R1 D02 抽查完成。16 帧中运动行人漏 4/6；32 个剔除点中 12 静态、8 运动、12 不确定。 [报告](../docs/graduation/front_mask_r1_report.md) · [独审](../docs/graduation/front_mask_r1_review.md)

FRONT-DYN-R1 已结案。D02 1,497 个共同时间点，A / B / C150 / D 双剔除 ATE 为 14.1473 / 13.7367 / 13.8820 / 13.8841 cm。D 相对 A 改善 1.86%，低于 10%；静态未测，停止扩展。 [报告](../docs/graduation/front_dyn_r1_report.md) · [独审](../docs/graduation/front_dyn_r1_review.md)

## 前轮交接记录（以下待批动作已由 FRONT-DYN-R1 执行）

**交接核对日期** 2026-12-02。最近实验结案为 `DIAG-CEILING-R1`（`0` 核心 SLAM 改动，`PASS WITH ERRATA — PIVOT RULE MET`）；前一轮 `SEED-D02-R1` 结案提交为 `5c89791`、`SLAM-POSE-R6` 为 `6695285`。

## 从哪个分支接手

工作目录为 `/home/zcyf/Project/2d-gaussian-splatting`，研究分支为 `code-advice-priority-implementation`。开头交接的 `4f26521` 是 `6695285`、`5c89791` 和 `DIAG-CEILING-R1` 结案提交的祖先。核对时，本地和远端 main 都在 `335ad61`，是研究分支的祖先。每次换机器重新核对远端和本地 HEAD；在项目拥有者授权推送后，用同名研究分支交接即可。实验原始记录及模型保存在 Git 忽略的 `output/`，换机器复算还需同步相应数据。`submodules/simple-knn` 下的 `build/` 和 `simple_knn.egg-info/` 是本地构建产物，切勿暂存提交。

## 当前选择与待批计划

- **`DIAG-CEILING-R1` 已证实当前 `320×240` 下游管线天花板并触发转向（Pivot）**：
  - 纯 CPU 拆解：动态行人框仅占 `12.98%` 像素却贡献 `34.97%–36.82%` RGB 误差；`BDG` 靠压低遗忘但离窗时已比 `B0` 低 `1.17 dB`（`anchor_slots=24/32` 尾帧更新偏少 + IS 降权 + 未开 SSIM 掩膜）；轨迹 `dt=0.00 s` 已是 `12.83 cm` 最小误差；`FAST-LIVO2` 前端 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp`（`:358` vs `:439`）中 `handleVIO` **根本未向 `/aft_mapped_to_init` 发布融合相机后的位姿**，且 `config/m3dgr_mid360.yaml:46` `vio/outlier_threshold=1000`、`config/camera_pinhole_m3dgr.yaml:4` `scale=0.5`。[报告](../docs/graduation/diag_ceiling_r1_report.md) · [复核](../docs/graduation/diag_ceiling_r1_review.md)
  - 离线续训天花板（基于 `d02_b0_s1` `82` 准入训练帧 `0` 泄漏，固定 `224,706` surfels）：`3,898 → 10,000 → 15,000` 步 `fixed40 PSNR` 为 `16.9351 → 17.4309 → 17.5336 dB`（`outside_box 18.2265 → 18.6809 → 18.7600 dB`），`10k→15k` 框外仅增 `+0.0791 dB`、总增 `+0.5986 dB`（定位 `0.00 cm` 改善）。
- **待用户批准的新方向（Phase 2 Pivot）**：停止在 `320×240` 下游管线微调，转向在原生 `640×480` 原始 M3DGR 包（`Dynamic01/02/03.bag`）上建设 **Pre-ESIKF 同步动态门控 `FAST-LIVO2` + 静态 2DGS/3DGS 地图先验**。第一步待批动作：先跑一个 **约 5 分钟的 `FAST-LIVO2` 前端同步动态门控定位诊断**（对比 `LIO-only` / 原始 `LIVO` / `handleVIO` 发布+动态门控后 `LIVO`，独立核验 ATE/RPE、观测接收率与耗时），确认真正优于单 `FAST-LIVO2` 后再增量接入静态 2DGS/3DGS 先验。

## 可复制给新对话

> 请在 /home/zcyf/Project/2d-gaussian-splatting 的 code-advice-priority-implementation 分支接手。先核对当前路径、分支、HEAD 和工作区状态，确认包含 DIAG-CEILING-R1 结案提交。阅读 AGENTS.md、research/handoff.md、research/current_state.md、plan.md 和 docs/graduation/diag_ceiling_r1_report.md。当前已证实下游 320×240 2DGS 管线收敛上限并批准停微调，请向用户确认是否批准启动原生 640×480 上的 5 分钟 FAST-LIVO2 前端同步动态门控定位诊断后再动手。用简单中文汇报。

## 最近一轮

DIAG-CEILING-R1（`0` 核心 SLAM 改动，`PASS WITH ERRATA — PIVOT RULE MET`）已结案：Attempt #1（冷启动 4.16 s 超 preflight 窗口）与 Attempt #2（Stage 1 `d02_dg_ssim_s1` 完成 `16.315 dB / 12.92 cm`，Stage 2 在 `pc2.read_points` 超时）均已原样留档；Attempt #3 独立 RGB 续训（`193.568 s`，`0` 泄漏，0 步一致性 `4.77e-5 dB`）实证 `10k→15k` 框外仅 `+0.0791 dB`、总增 `+0.5986 dB`，`pivot_rule_met = true`。无运行中实验。[报告](../docs/graduation/diag_ceiling_r1_report.md) · [复核](../docs/graduation/diag_ceiling_r1_review.md)

## 前轮 SEED-D02-R1

SEED-D02-R1 D02 三种子（`seed=1,2,3`）`B0` 对 `BDG`（等高斯上限、500 点、原始 FAST-LIVO2 定位）已有限结案（PASS WITH ERRATA，GPU `1,155.793 s <= 1,560 s`）。BDG 遗忘率 `Δ_forget` `0.058 ± 0.083 vs 1.332 ± 0.334 dB`（配对 `−1.275 ± 0.360 dB`）、零重放率 `0.72% vs 8.38%`、更新率 `+6.71% ± 4.45%`（`24.44 vs 22.91 iter/s`），`fixed40 PSNR` `16.573 vs 16.853 dB`（配对 `−0.281 ± 0.155 dB`，距 `DEC-014` 22 dB 门限差 `−5.427 / −5.147 dB`），0 泄漏。无运行中实验。[报告](../docs/graduation/seed_d02_r1_report.md) · [复核](../docs/graduation/seed_d02_r1_review.md)

## 前轮 SLAM-POSE-R6

SLAM-POSE-R6 D02 地图辅助旁路定位已有限结案（ACCEPT NEGATIVE RESULT，GPU 441.436 s <= 1,080 s）。全部 78/78 帧安全回退（0/78 接受），68 共同帧 ATE RMSE 均 12.670 cm（未达 −5%），RPE 2.0 s（62 对）1.3600 m / 7.4901 deg，更新率 +7.60%，fixed40 平均 PSNR 16.642 vs 16.875 dB（−0.233 dB），0 泄漏/0 因果违例/0 回写。不晋级 `--map_loc_sidecar`，保留 FAST-LIVO2 原始定位与 500 点默认配置。无运行中实验。[报告](../docs/graduation/slam_pose_r6_report.md) · [复核](../docs/graduation/slam_pose_r6_review.md)

## 前轮 CLOUD-BATCH-R1

CLOUD-BATCH-R1 D02 1,000 点组少写入 20.8%，有效更新率仅 +2.98%，全图 +0.096 dB，未达到晋级条件。默认保留 500 点。 无运行中实验。[报告](../docs/graduation/cloud_batch_r1_report.md)

## 前轮 SLAM-TIMING-R1

SLAM-TIMING-R1 D02 在线更新计时通过：3,368 / 3,300 次有效更新，计时组差 −2.02%，共享地图锁请求到取得平均 14.15 ms。 无运行中实验。后续已完成批量对照。[报告](../docs/graduation/slam_timing_r1_report.md)

## 前轮 VIEW-AUDIT-R1

VIEW-AUDIT-R1 完成 CPU 诊断和独立复核。下一项建议为 D02 在线计时对照，已完成。当前无运行中实验。[报告](../docs/graduation/view_audit_r1_report.md)

## 前轮 EDGE-MAP-R1

EDGE-MAP-R1 已有限结案。关闭后端精修时可信边缘加权达到单种子预注册条件，目前仅保留实验候选。[报告](../docs/graduation/edge_map_r1_report.md)

## 前轮 R5

R5 重评关闭精修的地图，复用两组已存结果。同一 40 帧上，关闭精修画质最好。[报告](../docs/graduation/slam_pose_r5_report.md)

## 前轮 R4

`SLAM-POSE-R4` 成功完成并通过独审，显卡无运行中任务。D02 前端原始位姿优于含深度及仅图像的重复精修。下一轮建议评估地图质量。[R4 结果](../docs/graduation/slam_pose_r4_report.md)

## R3 深度修复

`SLAM-POSE-R3` 已完成并通过结果独审，运行结束。代码修复消除了非有限损失，但在同一在线预算下定位更差、建图吞吐下降，继续保持后端重复精修默认关闭。[结果与结论](../docs/graduation/slam_pose_r3_report.md)

## R2 位姿对照

`SLAM-POSE-R2` 已停止，GPU 无计算任务。D02 成对结果已核验；Oxford 在第一个臂收尾时超时，退出码 124，检查点保留在原目录。历史两次训练的配置存在差异，Oxford 的步数选择仍需受控配对。硬截止与单种子限制见[本轮报告](../docs/graduation/slam_pose_r2_report.md)。

## 之前轮次

`SLAM-QUAL-R1` 已独审结案。参数偏离、Oxford 显存超限和 TLS 几何退化的证据见[档案](experiments/closed/SLAM-QUAL-R1/meta.md)。

1. **`SLAM-POSE-R1` 已完成并获独立只读审查 `REV-SLAM-POSE-R1: PASS`**（零阻塞勘误，附 `PR1-E1..PR1-E5`）：
   - **正式场景治理**：`M3DGR Occlusion01` (`occ_b0/bd3/bdg3`) 已于 `DEC-058` **正式作废（INVALIDATED）**（真值为纯青色镜头遮挡屏，严禁引用），并排除剧烈光照变化的 `Varying-illu01`。有效评测严格限定于正常光照 `D02` 与 `Oxford keble_04`。
   - **代码健康与门禁**：`train_slam.py=7516`、**`training()=3060 <= 3072 (-12` 净缩)**、`flags=271 (+15` `[SLAM-POSE-R1, experimental]` 默认关闭)、`ros_bridge=1325`/`replay_bridge=967`/`gaussian_renderer=286`/冻结 `A6` `0` 改动、`scene/__init__=2229`、`scene/gaussian_model=1523 [_merge=158]`、`utils=51`、`scripts=391`；AST `<= 139 <= 150`；纯 CPU 门禁 `5/5 + 4/4 + 4/4` PASS；6/6 最终臂 `0` 泄漏、`0` OOM、`hard_stops=[]`、`100.0 W / 1455.0 MHz`，7 次尝试原样留档。
   - **`D02`（4 臂，`140 s`）**：`--cred_d2_raw_cadence` 闭环 `S2-E3`（`q_mean` 4.11× `0.1259->0.5170`, `CRED P95 <= 13.66 ms`）；`d02_fix_b0` 修复灰雾崩塌（`LPIPS 0.5599`, `outside_box 16.892 dB`, `22.0 iter/s`）；`d02_fix_bdg_pose`（`24.2 iter/s`, `842 MiB`, `Δ_forget -23.3%`）在零语义先验下**视觉消除前景行走人影鬼影**；`TrajectoryBridge` 实测 `ATE 0.1288–0.1300 m`（`pose acc 0%/1.28%` 安全拒收稀疏视角）。
   - **`Oxford keble_04`（2 臂，`360 s`, `--white_background`）**：官方 NVS-128 跃升 **`+4.49 dB`**（`17.4053 dB`）/ **`+5.00 dB`**（`out105`），同域 `raw_virtual_rgb 20.3887 / 20.4729 (in) dB`；`oxf_fix_bdg_pose` 消除遗忘（`+2.5080 -> -0.2026 dB`）并达 `PoseRefiner 247/248 (99.60%)`（`ATE mean -2.2% / med -6.1% / RPE trans -6.2 mm`, `RMSE 0.0366->0.0381 m`, `tls_360s: not_run`）。
   - **目标与 Phase D 盘点**：`/home/zcyf/dataset_search`（`M2DGR` / `UrbanNav`）已完成盘点（`not_measured`）；**`G4 / G8 / G10 / G14 / G15 / G16 / G17` 如实维持 `open`**。
2. **产物路径、运行状态与 GPU 恢复提醒**：
   - **In flight**: `none`（GPU 0 空闲、`0` 残留 `roscore`/`train_slam.py`）。
   - **产物与档案**：`output/graduation/slam_pose_r1/`；[closed SLAM-POSE-R1](experiments/closed/SLAM-POSE-R1/meta.md) · [report](../docs/graduation/slam_pose_fix_report.md) · [review `REV-SLAM-POSE-R1`](../docs/graduation/slam_pose_fix_review.md) · [checkpoint](../docs/arch/slam_pose_fix_checkpoint.md) · [Track B SOP](../docs/graduation/track_b_capture_protocol.md)。
   - **GPU 锁提醒**：用户可于本轮交接后恢复台式机 RTX 3060 出厂功耗/频率（若尚未恢复）：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
