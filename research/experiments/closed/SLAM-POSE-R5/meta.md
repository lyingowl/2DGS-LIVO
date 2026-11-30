# SLAM-POSE-R5

状态 `closed_limited`，G10，用户批准 fixed40 同口径地图质量对照。预算限评测 180 秒。原件 `output/graduation/slam_pose_r5/`。[验证卡](../../../../docs/graduation/slam_pose_r5_prereg.md)

三图均值判据达到，G10 仍开放。新增评测源码 35f717e，共 11.896 s。无核心变更，工程检查 ok。[报告及执行记录](../../../../docs/graduation/slam_pose_r5_report.md) · [独审](../../../../docs/graduation/slam_pose_r5_review.md) · [轮前计划](../../../archive/plan_history/plan_history_slam_pose_r5_before_20261130.md)

CPU 补查：最差 8 帧中，冻结行人框占 32.6% 面积及 60.7% 平方误差；全 40 帧的框外误差占 63.3%。拟测试可信背景边缘的训练权重。[诊断](../../../../docs/graduation/slam_pose_r5_worst_frames.md)
