# 独立审查索引

FRONT-BASE-R1 结案。外部独立审查因 Codex CLI 及 Flash 只读子智能体配额耗尽（429）如实记录缺席；已完成 `Dynamic02` 零扰动一致性校验（最大差 `0.0080 cm <= 0.05`）、18 组指标与 `summary.json` 程序化全表交叉核验、`test_base.py` `5/5 OK` 与 `code_metrics.py` 零核心改动检查。[报告](../../../docs/graduation/front_base_r1_report.md) · [复核记录](../../../docs/graduation/front_base_r1_review.md)

FRONT-MOTION-R4 结案。Codex 独立只读复核确认四项机制、盲标哈希锁与零核心 SLAM 改动，指出 Gate 4b 应以纯 `H1` 二维 `two_h1` 为基准并保护非正 `dt`（均已修复补测并重跑 `8/8 OK`），确认阻断 `FRONT-DYN-R2` 裁定稳固。[报告](../../../docs/graduation/front_motion_r4_report.md) · [复核](../../../docs/graduation/front_motion_r4_review.md)

FRONT-MOTION-R3 结案。Codex 独立只读精简复核确认四份产物计数与背景采样隔离边界，支持暂缓定位试跑（前两次全量检查超时）。[报告](../../../docs/graduation/front_motion_r3_report.md) · [复核](../../../docs/graduation/front_motion_r3_review.md)

FRONT-MOTION-R2 结案。配对深度在 D03 补回 2 个运动点（同一区域），D02 新时段未增加运动区域，反而误剔 1 个站定者点。未晋级定位试跑。 [报告](../../../docs/graduation/front_motion_r2_report.md) · [独审](../../../docs/graduation/front_motion_r2_review.md)

FRONT-MOTION-R1 已结案。D03 补偿位移救回 7/7 静态点、继续剔除 11/32 运动点，风险 1/12。联合门未过，未启动定位试跑。 [报告](../../../docs/graduation/front_motion_r1_report.md) · [独审](../../../docs/graduation/front_motion_r1_review.md)

FRONT-MASK-R2 已结案。D01 截断运动行人 1/14 → 13/14，静态点救回 14/15；新增剔点中静态或未知 13/24 超标，旧池运动样本仅 1 个。不晋级定位试跑。 [报告](../../../docs/graduation/front_mask_r2_report.md) · [复核](../../../docs/graduation/front_mask_r2_review.md)

FRONT-MASK-R1 D02 抽查完成。16 帧中运动行人漏 4/6；32 个剔除点中 12 静态、8 运动、12 不确定。 [报告](../../../docs/graduation/front_mask_r1_report.md) · [独审](../../../docs/graduation/front_mask_r1_review.md)

FRONT-DYN-R1 已结案。D02 1,497 个共同时间点，A / B / C150 / D 双剔除 ATE 为 14.1473 / 13.7367 / 13.8820 / 13.8841 cm。D 相对 A 改善 1.86%，低于 10%；静态未测，停止扩展。 [报告](../../../docs/graduation/front_dyn_r1_report.md) · [独审](../../../docs/graduation/front_dyn_r1_review.md)

DIAG-CEILING-R1（`PASS WITH ERRATA`：补正 `plateau.py` 元数据解包顺序与校验逻辑，保留原产物勘误，分离在线/离线口径并限定结论范围）及 Architect 检查（`0` 核心 SLAM 改动，批准转向 5 分钟前端定位诊断）已由 Codex 独立只读复核。[结果](../../../docs/graduation/diag_ceiling_r1_review.md) · [前轮](../../../research/archive/legacy/review_before_diag_ceiling_r1_close_20261202.md)
