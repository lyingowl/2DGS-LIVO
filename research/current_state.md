# 当前研究状态（Current State）

SEED-OXF-R1 结案（`closed`，`6/6` 臂训练 [`3,035.3 s`] 与加固评测 [`417.5 s`，总墙钟 `3,452.7 s`] 均 `exit=0`，`0` 核心 SLAM 改动、`train_slam.py=7544`/`training()=3059`/`flags=278`，Codex Round 4 **`PASS`**）。在冻结 Oxford Spires `keble_04`（`360 s @ 1.0x`, `--white_background`, `--pose_refine_mode off`, 零语义标志，`100.00 W / 1455 MHz` + `6,144 MiB` + `expandable_segments:True`）下通过隔离工作副本补丁绑定 `PointCloudProvider._sample_pointcloud` 随机种子完成 `seed=1,2,3` 配对评测（`attempts_failed/` 留档 `2` 次初始超时后预热回放页缓存一次跑通，`0` 泄漏/`hard_stops=[]`，训练/评测 `torch_reserved 1,862–2,062 / 612–732 MiB`、`PID_VRAM <= 2,272 / 1,062 MiB`）：`3/3` 种子通过等规模约束（`terminal_N 586,758 <= 637,750`, `-8.0%`）、离窗零重放 **`54.94% ± 0.71% → 8.95% ± 2.55%`（配对 `-45.99 ± 3.08 pp`, `6.1×`）**及静态可信度（`q_mean=0.8818`, `dyn_ratio=4.21%`, `P95=15.07 ± 0.63 ms <= 20 ms`）；但在关闭位姿精修的纯静态大场景上，`BDG` 未优于 `B0` 于 $\Delta_{\mathrm{forget}}$（`1.6015` vs `1.5442 dB`, `+0.0573 dB`）、`all128 PSNR`（`17.2883` vs `17.4667 dB`, `in23 16.8546 / 16.9679 < 22.0 dB`）、`raw_virtual_all_psnr`（`20.3251` vs `21.0800 dB`）与 `360 s` Leica TLS（`chamfer 0.5092` vs `0.4698 m`, `F1@0.10 0.3381` vs `0.4389`）。`G8 / G14 / G15 / G16` 维持 `open`、`G5` 维持 `closed_limited`。[报告](../docs/graduation/seed_oxf_r1_report.md) · [复核](../docs/graduation/seed_oxf_r1_review.md) · [档案](experiments/closed/SEED-OXF-R1/meta.md)

BACKEND-ZERO-R1 结案（`closed`，`12/12` 臂训练与加固评测均 `exit=0`，`0` 核心 SLAM 改动、`train_slam.py=7544`/`training()=3059`/`flags=278`，Codex Round 4 `PASS WITH ERRATA`）。Stage 0 改用确定性锁步 `front_replay` 重建 `F_zero` 派生包（`2,992` 对 `0 ns` RGB/Odom、`5,984` 点云、`149.525 s`、`ATE diff 0.0057 <= 0.15 cm`、`MAD = 0.0/255`、`196` 未匹配帧隔离归 `test`），于桌面 RTX 3060（`170 W / 2100 MHz` + `6,144 MiB` 上限）完成 `D02` `{F0, F_zero} × {B0, BDG} × {seed=1..3}` 反平衡实测：`F_zero` 提升 `B0/BDG` 框外 `outside_box_psnr` `+0.142 / +0.212 dB`（`18.5053 / 18.3757 dB`）、视觉清理前景人影鬼影（`fixed_11`/`fixed_17`）、保留全部 `84` 训练帧与 `0.000 ms` 同步差（校准 `+0.100 s` 交叉杆臂 `ATE 0.665 cm`）；等终点高斯上限下 `F_zero+BDG` 压降 $\Delta_{\mathrm{forget}}$ 至 **`-0.1400 dB`**、`3/3` 种子离窗零重放率 **`0.00%`**（`0/52`）、更新率 `+1.88 iter/s`（`23.95 iter/s`, `CRED P95 11.94–14.43 ms`），伴随全图 `PSNR -0.146 dB` 微退；`fixed40 PSNR`（`16.728–16.989 dB`）距 `DEC-014` `22.0 dB` 线差 `-5.011 to -5.272 dB`，`G8/G10/G14/G15/G16/G17` 如实维持 `open`。[报告](../docs/graduation/backend_zero_r1_report.md) · [复核](../docs/graduation/backend_zero_r1_review.md)

FRONT-ZERO-R2 结案（`closed`，`13/13` 隔离臂 `exit=0`，`0` 核心 SLAM 改动，Codex `PASS WITH ERRATA`）。修复全部 4 项 `FRONT-ZERO-R1` 勘误并经编译 C++/CUDA 单测验证；Stage 1 证实室外 LIO 长尾降权（`R2_lio_tail` / `R2_lio_tail_mprot` 虽降 `Dynamic03` 至 `17.3724 / 17.3052 cm`，但在 `Oxford` 使 Z 轴漂移拉高、退化 **`+7.42% / +6.89% > +3.0%`** 失败）与纯 `ncc=0.25`（未胜 `R1_Z1`）触发 **`no CPU winner`**，回退 `R2_z1_fix`（`ncc=0.5`）；Stage 2 `R2_gs_relaxed`（`alpha >= 0.65`, `d_min - z > 0.25 m`, `<= 25 m`, 精确查询位姿）使 `Dynamic01/02` 交叉杆臂 ATE 保持 **`0.6005 / 0.5976 cm`（`-60.86% / -55.20%` vs `A_raw`）**、`Dynamic03` `17.4387 cm (-0.55%)`、`Oxford` **`3.5573 cm (-1.10% <= +3.0%)`** 且零误剔（峰显存 `105.6–137.6 MiB`、`0` 因果违例），并由漏斗遥测（`Dynamic03 lio_c_alpha=0.66%`、`alpha_p50=p90=0.0`）确立室外稀疏 2DGS 覆盖天花板。下一步按计划转向 **Option B（`BACKEND-ZERO-R1`，多种子后端 `B/D/G` 闭环建图）**。[报告](../docs/graduation/front_zero_r2_report.md) · [复核](../docs/graduation/front_zero_r2_review.md)

FRONT-ZERO-R1 结案（`closed`，`13/13` 隔离臂 `exit=0`，`0` 核心 SLAM 改动，Codex `PASS WITH ERRATA`）。零语义 VIO Cauchy/NCC (`Z1`) 与因果 2DGS 先验反哺 (`Z3_2dgs_prior`) 在跨序列去杆臂口径下将 `Dynamic01/02` 真实 ATE 降至 **`0.596–0.598 / 0.599–0.600 cm`（`-61.1% / -55.1%` vs `A_raw`）**，静态 `Oxford_keble_04` 为 **`3.5789 cm`（`-0.50% <= +3.0%`）** 且 0 误剔、`peak VRAM 103.6–137.6 MiB <= 6144 MiB`、`0` 因果违例；`Z2`（盲删成熟根体素未匹配点+紧密 Cauchy）触发 `Oxford +17.36%` 失败并完整留档；未去杆臂全序列原始 ATE（`-3.38% / -2.41% / -0.55%~-1.94%`）尚未突破 `-10%` 门限。下一步待用户审批：室外 `Dynamic03` 轻量化 LIO 长尾与放宽 NCC 消融，或推进 `B/D/G` 多种子闭环。[报告](../docs/graduation/front_zero_r1_report.md) · [复核](../docs/graduation/front_zero_r1_review.md)

FRONT-BASE-R1 结案（`closed`，`18/18` 臂 `exit=0`，`0` 核心 SLAM 改动）。完成 `Dynamic01/02/03` + `Oxford_keble_04`（`300 s`）全量基线与零语义残差摸底，并定位交叉杆臂偏置根因：`Dynamic01/02` 去杆臂后纯 `B_lio` 达 `0.556 / 0.563 cm`（未过滤 VIO `A_raw` 为 `1.534 / 1.334 cm`、原生 `640×480` 为 `2.606 / 2.427 cm`），室外 `Dynamic03` 原生 `640×480+th150` 最优（`17.329 cm`，LiDAR `>10 cm` 为室内 10×），静态 `Oxford` `3.597 / 3.504 / 3.681 cm`。下一步待批 Round 2 零语义 2DGS 先验反哺 ESIKF。[报告](../docs/graduation/front_base_r1_report.md) · [复核](../docs/graduation/front_base_r1_review.md)

FRONT-MOTION-R4 结案（`closed_limited`，`0` 核心 SLAM 改动）。无压制二维 + 自适应背景参照 + 双目 `z²` 噪声缩放 + 双时间窗（`dk=3, 9`）在已知集（`192` 点）将运动检出推至 `119/138`（`46/53` 区）并救回 `D02 P25`；盲锁独立窗 `D01-val4`（运动 `30/30`、静态 `11/11`、`+7` 区）与 `D02-val4`（运动 `44/44`、静态 `3/3`）全过，但室外 `D03-val4` 运动 `24/41 < 2/3` 且因远距双目 `z²` 噪声底丢失 `F26-R3`。阻断 `FRONT-DYN-R2`，确认单靠半分辨率 RGB-D 配对深度无法突破室外远距上限。[报告](../docs/graduation/front_motion_r4_report.md) · [复核](../docs/graduation/front_motion_r4_review.md)

FRONT-MOTION-R3 结案。局部深度平滑+`20×20` 空间分散背景参照显著改善配对数与覆盖（D03-diag `F14` 补回 9 运动点、D03-new 轴向 `6/41→16/41`），但 D03-new 联合门因 `F42 P46` 在 `bg_pairs=9<15` 时触发 R2 回退阻断而少检 1 区域（`13/19` vs `14/19`），D01-new 轴向 `0/29`（联合 `19/29 < 2/3`），D02 `P25` 仍误剔（`|dz|=0.259 > 0.109 m`）。未晋级定位试跑。[报告](../docs/graduation/front_motion_r3_report.md) · [复核](../docs/graduation/front_motion_r3_review.md)

FRONT-MOTION-R2 结案。配对深度在 D03 补回 2 个运动点（同一区域），D02 新时段未增加运动区域，反而误剔 1 个站定者点。未晋级定位试跑。 [报告](../docs/graduation/front_motion_r2_report.md) · [独审](../docs/graduation/front_motion_r2_review.md)

FRONT-MOTION-R1 已结案。D03 补偿位移救回 7/7 静态点、继续剔除 11/32 运动点，风险 1/12。联合门未过，未启动定位试跑。 [报告](../docs/graduation/front_motion_r1_report.md) · [独审](../docs/graduation/front_motion_r1_review.md)

FRONT-MASK-R2 已结案。D01 截断运动行人 1/14 → 13/14，静态点救回 14/15；新增剔点中静态或未知 13/24 超标，旧池运动样本仅 1 个。不晋级定位试跑。 [报告](../docs/graduation/front_mask_r2_report.md) · [复核](../docs/graduation/front_mask_r2_review.md)

FRONT-MASK-R1 D02 抽查完成。16 帧中运动行人漏 4/6；32 个剔除点中 12 静态、8 运动、12 不确定。 [报告](../docs/graduation/front_mask_r1_report.md) · [独审](../docs/graduation/front_mask_r1_review.md)

FRONT-DYN-R1 已结案。D02 1,497 个共同时间点，A / B / C150 / D 双剔除 ATE 为 14.1473 / 13.7367 / 13.8820 / 13.8841 cm。D 相对 A 改善 1.86%，低于 10%；静态未测，停止扩展。 [报告](../docs/graduation/front_dyn_r1_report.md) · [独审](../docs/graduation/front_dyn_r1_review.md)

DIAG-CEILING-R1 D02 根因透彻拆解与当前下游管线收敛天花板实证已结案（`PASS WITH ERRATA — PIVOT RULE MET`，`0` 核心 SLAM 改动）：CPU 审计定位行人前景 `12.98%` 像素占 `34.97%–36.82%` RGB 误差、`BDG` 离窗弱于 `B0` `1.17 dB`、前端 `LIVMapper.cpp` `handleVIO` 未发布位姿且 `outlier_threshold=1000`/`scale=0.5`；Track A `d02_dg_ssim_s1`（含首步 `34 s` 停顿，入窗 `51` 帧）得 `fixed40 16.315 dB / 12.92 cm`；Track B 离线续训 `d02_plateau_s1`（`d02_b0_s1` `82` 帧 `0` 泄漏、0 步一致性 `4.77e-5 dB`）`10k → 15k` 框外仅增 `+0.0791 dB`、总增 `+0.5986 dB`（`17.5336 vs 16.9351 dB`），`pivot_rule_met = true`。待批新方向：在原生 `640×480` 原始包启动约 5 分钟 `FAST-LIVO2` 同步动态门控定位诊断，随后接入静态 2DGS/3DGS 地图先验。[报告](../docs/graduation/diag_ceiling_r1_report.md) · [复核](../docs/graduation/diag_ceiling_r1_review.md)

SEED-D02-R1 D02 三种子（`seed=1,2,3`）`B0` 对 `BDG`（等高斯上限、500 点、FAST-LIVO2 原始定位）已有限结案（PASS WITH ERRATA，GPU `1,155.793 s`）：`PointCloudProvider._sample_pointcloud` 随机种子已修复绑定 `slam_args.seed`；`BDG` 较 `B0` 将遗忘率 `Δ_forget` 从 `1.332 ± 0.334 dB` 降至 `0.058 ± 0.083 dB`（配对差 `−1.275 ± 0.360 dB`），零重放率从 `8.38% ± 3.92%` 降至 `0.72% ± 1.26%`（配对 `−7.66 ± 5.14 pp`），有效更新率 `+6.71% ± 4.45%`（`22.91 → 24.44 iter/s`），`CRED P95 = 12.48 ± 1.00 ms ≤ 20 ms`，峰值训练显存 `1,847 vs 1,964 MiB`，0 泄漏；但静态 `fixed40 PSNR` 为 `16.573 ± 0.176 vs 16.853 ± 0.114 dB`（配对 `−0.281 ± 0.155 dB`），两臂距 `DEC-014` 22 dB 门限差 `−5.427` 与 `−5.147 dB`。4 项复核口径勘误已写入报告，Architect 脚本检查 `refactor-needed` 已将 `analyze.py` 拆分至单函数 `≤ 93` 行。[报告](../docs/graduation/seed_d02_r1_report.md) · [复核](../docs/graduation/seed_d02_r1_review.md)

SLAM-POSE-R6 D02 地图辅助旁路定位已有限结案（ACCEPT NEGATIVE RESULT）：旁路组 78/78 帧均因路标不足（单帧最高 3 条对应 < 16）安全回退，68 共同源时间戳 ATE RMSE 均 12.670 cm，RPE 2.0 s（62 对）均 1.3600 m / 7.4901 deg，有效更新率 +7.60%（20.78→22.36 次/s），fixed40 平均 PSNR 16.642 vs 16.875 dB（−0.233 dB），0 泄漏/0 因果违例/0 回写。不晋级 `--map_loc_sidecar`（标记 `rejected`），保留 2DGS、500 点默认写入门槛与 FAST-LIVO2 原始定位。[报告](../docs/graduation/slam_pose_r6_report.md) · [复核](../docs/graduation/slam_pose_r6_review.md)

CLOUD-BATCH-R1 D02 1,000 点组少写入 20.8%，有效更新率仅 +2.98%，全图 +0.096 dB，未达到晋级条件。默认保留 500 点。[报告](../docs/graduation/cloud_batch_r1_report.md)

SLAM-TIMING-R1 D02 在线更新计时通过：3,368 / 3,300 次有效更新，计时组差 −2.02%，共享地图锁请求到取得平均 14.15 ms。 批量对照已实测。[报告](../docs/graduation/slam_timing_r1_report.md)

VIEW-AUDIT-R1 已有限结案。两场景在终点多数留出视角有近邻，D02 的 47 个离窗训练帧中有 27 帧画质下降。后续 SLAM-TIMING-R1 已完成计时对照。[本轮结果](../docs/graduation/view_audit_r1_report.md)

**更新时间**：2026-12-02 UTC。EDGE-MAP-R1 单种子小幅通过。框外平均 PSNR 提高 0.118 dB，全图提高 0.058 dB，LPIPS 略差。正式配置关闭边缘加权，多种子复验搁置。[报告](../docs/graduation/edge_map_r1_report.md)

## 项目阶段与核心裁定

- **正式场景治理（`Occlusion01` 作废 & `Varying-illu01` 排除）**：直接视觉面板审计确认 `STAGE2-M3DGR` 中 `M3DGR Occlusion01` (`occ_b0`, `occ_bd3`, `occ_bdg3`) 的真值图像为**近均匀纯青色镜头遮挡屏**（`mean_RGB=[52.8, 147.0, 173.9]`），**已于 `DEC-058` 正式作废（INVALIDATED）**，严禁作为有效 3D NVS 指标引用；同时排除剧烈光照变化的 `Varying-illu01`。有效评测严格限定于正常光照动态（`M3DGR Dynamic02`）与静态（`Oxford Spires keble_04`）。
- **`SLAM-POSE-R1`（`closed / REV-SLAM-POSE-R1 PASS`，`PR1-E1..PR1-E5`）**：在 `100.0 W / 1455.0 MHz` + `6144 MiB` 硬上限、零 YOLO/旧动态掩膜、零离线精修、零 `/media/` 依赖下完成 `6` 臂配对实机/因果回放验证（`seed=1`，`7` 次尝试原样留档，`6/6` 臂 `0` 泄漏、`0` OOM、`hard_stops=[]`）：
  - **动态 `D02`（4 臂，`140 s @ 1.0x`）**：`--cred_d2_raw_cadence` **闭环 `S2-E3`**（`q_mean` 4.11× `0.1259->0.5170`, `dyn_ratio 86.3%->38.3%`, 实时 `CRED-D3 P95=12.81–13.66 ms <= 20 ms`）；`d02_fix_b0` 修复灰雾崩塌（`LPIPS 0.5599`, `outside_box 16.8920 dB`, `22.0 iter/s`, `954 MiB`）；**`d02_fix_bdg_pose`**（`24.2 iter/s`, `842 MiB`, `Δ_forget 1.8756 dB [-23.3%]`, `N=177,902<=183,206`）在零语义先验下**肉眼可见地消除前景行走人影鬼影**（`rep_11_fixed_11.png`）；`TrajectoryBridge` + ROS `/slam_2dgs/{odom,path}` 测得 `ATE 0.1288–0.1300 m`（`D02_GT.tum`），单次出生期 `PoseRefiner` 安全拒收稀疏视角（`0/84`, `1/78`）。
  - **静态 `Oxford keble_04`（2 臂，`360 s @ 1.0x`, `--white_background`）**：消除阴天天空黑洞（`near_black 0.002%–0.005%`），官方 NVS-128 **`all128 +4.490 dB`**（`17.4053 dB`）/**`out105 +5.003 dB`**（`17.5216 dB`），同域 `raw_virtual_rgb`（`bgr->rgb`）达 **`20.3887 dB`**（`oxf_fix_b0`）与 **`20.4729 (in) / 19.7430 (all) dB`**（`oxf_fix_bdg_pose`）；`oxf_fix_bdg_pose` **彻底消除离窗遗忘（`+2.5080 -> -0.2026 dB`）**并达 **`PoseRefiner 247/248 (99.60%)`**（`loss -17.2%`, `CRED P95=14.63 ms`, `4,380 MiB`, `ATE 0.0366->0.0381 m` [`mean -2.2%`, `med -6.1%`], `RPE trans 2.3762->2.3700 m`）；本轮 `tls_360s: not_run`（Phase A TLS 冻结于 `DEC-056`）。
- **Phase D 原始传感器盘点（`/home/zcyf/dataset_search`，均 `not_measured`）**：`M2DGR`（`door_01.bag 5.7 GiB`, `street_01.bag 5.9 GiB`, `walk_01.bag.partial 6.9 GiB` 未完成 + GT/calib）与 `UrbanNav`（`Medium-Urban-1.bag 30 GiB` + `Deep`/`Harsh` + GT），待 FAST-LIVO2 前端回放。
- **目标与代码健康状态**：单 seed 试点不关闭多 seed / Track B / 定位目标，**`G4` / `G8` / `G10` / `G14` / `G15` / `G16` / `G17` 如实维持 `open`**。[`code_metrics.py`](tools/code_metrics.py) 实证 **`train_slam.py=7516 / training()=3060 <= 3072 (-12 净缩)`**、`flags=271 (+15 default-OFF)`、`ros_bridge=1325`/`replay_bridge=967`/`gaussian_renderer=286`/冻结 `A6` `0` 改动、`scene/__init__=2229`、`scene/gaussian_model=1523 [_merge=158]`、`utils=51`、`scripts=391`。

## In flight（运行中任务）

- **In flight**: `none`（`SEED-OXF-R1` 已于 2026-12-06 UTC 经 Codex Round 4 **`PASS`** 结案，活动档案已迁至 [experiments/closed/SEED-OXF-R1/meta.md](experiments/closed/SEED-OXF-R1/meta.md)）。
- 宿主机清点：当前无运行中 `train_slam` / `replay_bridge` / `oxford_guard` / `roscore` / `rosmaster` 进程；GPU 0 当前仍保持 `100.00 W / 1455 MHz` 实验功耗与锁频配置，用户如不再继续笔记本仿真限频实验可执行 `sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170` 恢复桌面默认 `170 W`。

- 前轮 FRONT-MOTION-R2、FRONT-MASK-R2、FRONT-MASK-R1、FRONT-DYN-R1 均已关闭，宿主机清点残留进程为 0。

- 上一轮 `DIAG-CEILING-R1` 已于 2026-12-02 UTC 完成结案（Attempt #3 `diag-ceiling-plateau` 耗时 `5m 1.788 s`），`/dev/shm/diag_ceiling_r1` 已清理，GPU 0 与 ROS 均无计算或驻留任务。
- **宿主机 GPU 锁状态提示**：台式机 RTX 3060 若仍保持 `100.00 W / 1455 MHz` 仿真锁，用户可在交接后按需恢复默认：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`（如已恢复默认则无需操作）。

## `SLAM-POSE-R1` 6 臂实机汇总（`seed=1`, `100.0 W / 1455.0 MHz` + `6144 MiB`）

| Arm | Scene (`dur`) | Main NVS PSNR (dB) | Secondary / LPIPS | $\Delta_{\mathrm{forget}}$ mean (dB) | `ATE trans` raw→ref `rmse / mean` (m) | `RPE trans` (m) / `Pose acc` | `CRED` P95 (ms) / `q_mean` | `torch_res` / `nvsmi` (MiB) | Leaks |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `d02_fix_b0` | `D02` (`140s`) | `15.9435` (`fixed40`) | `out 16.8920` / `0.5599` | `2.4445` | `0.1288 / 0.1173` | `1.2193` / `off` | `off` | `954 / 2,082` | `0` |
| `d02_fix_pose_b0` | `D02` (`140s`) | `15.6571` (`fixed40`) | `out 16.6149` / `0.5753` | `2.8868` | `0.1288 / 0.1175` | `1.2063` / `0/84` | `off` | `994 / 2,118` | `0` |
| `d02_fix_bdg` | `D02` (`140s`) | `15.7446` (`fixed40`) | `out 16.7147` / `0.5631` | `1.9460` | `0.1298 / 0.1180` | `1.4569` / `off` | `13.66` / `0.5170` | `1,002 / 2,178` | `0` |
| **`d02_fix_bdg_pose`** | `D02` (`140s`) | `15.4698` (`fixed40`) | `out 16.4617` / `0.5724` | **`1.8756`** | `0.1298→0.1300` (`0.1181`) | `1.4569` / `1/78` | **`12.81`** / `0.5170` | **`842 / 2,026`** | `0` |
| **`oxf_fix_b0`** | `Oxf` (`360s`) | **`20.3887`** (`raw_rgb`) | `off128 17.4053` (`+4.49`) | `+2.5080` | `0.0366 / 0.0350` | `2.3762` / `off` | `off` | `4,592 / 5,752` | `0` |
| **`oxf_fix_bdg_pose`** | `Oxf` (`360s`) | `19.7430` (**`in 20.4729`**) | `off128 16.5579` (`+4.15`) | **`-0.2026`** | `0.0366→0.0381` (**`0.0343`**) | **`2.3700`** / **`99.6%`** | `14.63` / `0.8801` | **`4,380 / 5,124`** | `0` |

- **证据链**：[SLAM-POSE-R1 报告](../docs/graduation/slam_pose_fix_report.md) · [REV-SLAM-POSE-R1](../docs/graduation/slam_pose_fix_review.md) · [Architect checkpoint](../docs/arch/slam_pose_fix_checkpoint.md) · [closed dossier](experiments/closed/SLAM-POSE-R1/meta.md) · [Track B SOP](../docs/graduation/track_b_capture_protocol.md)

## 候选 A 的结论与剩余问题

D02 的 68 个共同时间点上，原始定位误差为 13.26 cm，每帧调整一次为 13.28 cm，允许重复调整为 13.30 cm。继续保留现有默认设置。Oxford 的 5 步收益尚无同配置配对证据；10 步对照此次就绪耗时 37.40 s（历史同配置为 16.94 s），收尾时触发硬截止。G10 保持开放。[结案档案](experiments/closed/SLAM-POSE-R2/meta.md)

D02 的 CPU 补查确认 UID 80 至少接受过 7 次调整，窗口内与回放时的修正均有留存。稀疏激光深度可使定位误差计算产生 NaN，后续 R3 已完成该修复对照。[补查与待批计划](../docs/graduation/slam_pose_r2_d02_pose_audit.md)

R4 已完成深度项对照。R5 已完成该画质比较，CPU 补查已定位低分帧的前景影响及框外高对比细节误差；已完成可信边缘颜色加权的单种子对照。[补查证据](../docs/graduation/slam_pose_r5_worst_frames.md)

## 历史引用依赖

五处 `output/s6` 外接原件不可见：既定 `/media/zcyf/新加卷` 归档路径当前缺失（含 D01 `derived_w1.bag` 等 Stage 2 派生输入），原软链接保留；不改 knownbroken/历史引用或外盘。恢复原挂载后复核可读性。

## 最新质量主口径

主口径为同一轨迹留出帧的全图 PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=`fixed40`、Oxford=`in23`。每个数据集取 3 个 seed 的主口径 PSNR 均值，≥22 dB 通过（DEC-014）。Oxford `out105` 单列泛化，`all128` 仅汇总参考，人物框外作辅助列。重构后新增三赛道受限基准、$\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 及同协议 $+1.0\text{ dB}$ 候选目标，详见 [`docs/metrics_protocol.md` §7](../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)（在线主结果严禁回放后追加离线训练）。
