# 当前进展

FRONT-BASE-R1 结案（`closed`，`18/18` 臂隔离回放 `exit=0`，`0` 核心 SLAM 改动）。定位出 M3DGR 室内约 `20 cm` VRPN 杆臂根因（交叉去杆臂后 `Dynamic01/02` `B_lio` 达 `0.556 / 0.563 cm`，未过滤 VIO `A_raw` 拉升至 `1.534 / 1.334 cm`、`640×480` 达 `2.606 / 2.427 cm`）；室外 `Dynamic03` `640×480+th150` 降至 `17.329 cm` 且 LiDAR `>10 cm` 残差为室内 10×；静态 `Oxford` `3.597/3.504/3.681 cm`。待批 Round 2 零语义双向闭环。[报告](../../../docs/graduation/front_base_r1_report.md) · [复核](../../../docs/graduation/front_base_r1_review.md)

FRONT-MOTION-R4 结案（`closed_limited`，`0` 核心 SLAM 改动）。协同引入 `(U,A,Z,H)` 后，已知集（`192` 点）运动检出升至 `119/138`（`46/53` 区）并救回 `D02 P25`；盲锁验证窗 `D01-val4` 达 `30/30` 运动、`11/11` 静态（全过），`D02-val4` 达 `44/44` 运动、`3/3` 静态（安全门通过），但室外 `D03-val4` 为 `24/41 < 2/3` 且因双目 `z²` 远距噪声底丢失 `F26-R3`。阻断 `FRONT-DYN-R2`，建议转向基于三维激光/地图残差的动态紧耦合路线。[报告](../../../docs/graduation/front_motion_r4_report.md) · [复核](../../../docs/graduation/front_motion_r4_review.md)

FRONT-MOTION-R3 结案。背景参照在 D03-diag/D03-new 显著改善（`F14` 补回 9 点、轴向 `6/41→16/41`），但 D03-new 联合门因 `F42 P46` 被 `bg_pairs=9<15` 回退阻断而少检 1 区域（`13/19` vs `14/19`），D01-new 轴向 `0/29`（联合 `19/29 < 2/3`），D02 `P25` 仍误剔。未晋级定位试跑。[报告](../../../docs/graduation/front_motion_r3_report.md) · [复核](../../../docs/graduation/front_motion_r3_review.md)

FRONT-MOTION-R2 结案。配对深度在 D03 补回 2 个运动点（同一区域），D02 新时段未增加运动区域，反而误剔 1 个站定者点。未晋级定位试跑。 [报告](../../../docs/graduation/front_motion_r2_report.md) · [独审](../../../docs/graduation/front_motion_r2_review.md)

FRONT-MOTION-R1 已结案。D03 补偿位移救回 7/7 静态点、继续剔除 11/32 运动点，风险 1/12。联合门未过，未启动定位试跑。 [报告](../../../docs/graduation/front_motion_r1_report.md) · [独审](../../../docs/graduation/front_motion_r1_review.md)

FRONT-MASK-R2 已结案。D01 截断运动行人 1/14 → 13/14，静态点救回 14/15；新增剔点中静态或未知 13/24 超标，旧池运动样本仅 1 个。不晋级定位试跑。 [报告](../../../docs/graduation/front_mask_r2_report.md) · [复核](../../../docs/graduation/front_mask_r2_review.md)

FRONT-MASK-R1 D02 抽查完成。16 帧中运动行人漏 4/6；32 个剔除点中 12 静态、8 运动、12 不确定。 [报告](../../../docs/graduation/front_mask_r1_report.md) · [独审](../../../docs/graduation/front_mask_r1_review.md)

FRONT-DYN-R1 已结案。D02 1,497 个共同时间点，A / B / C150 / D 双剔除 ATE 为 14.1473 / 13.7367 / 13.8820 / 13.8841 cm。D 相对 A 改善 1.86%，低于 10%；静态未测，停止扩展。 [报告](../../../docs/graduation/front_dyn_r1_report.md) · [独审](../../../docs/graduation/front_dyn_r1_review.md)

DIAG-CEILING-R1（`0` 核心 SLAM 源码改动）已完成并结案（`PASS WITH ERRATA — PIVOT RULE MET`）：纯 CPU 根因拆解定位 `SEED-D02-R1` 框内行人占 `12.98%` 像素却贡献 `34.97%–36.82%` RGB 误差，且 `BDG` 离窗画质低 `B0` `1.17 dB`、`FAST-LIVO2` `handleVIO` 未发布 `VIO` 位姿且 `outlier_threshold=1000`、`scale=0.5`；离线 15k 续训验证 `10k→15k` 框外仅 `+0.0791 dB`、总提升 `+0.5986 dB`（`17.5336 vs 16.9351 dB`），`ATE` 零改善（`12.83–12.98 cm`）。Pivot 判据触发，下一步待批：在原生 `640×480` 原始包上先做约 5 分钟前端 `FAST-LIVO2` 同步动态门控定位诊断。[结果](../../../docs/graduation/diag_ceiling_r1_report.md) · [前轮](../../../research/archive/legacy/progress_before_diag_ceiling_r1_close_20261202.md)
