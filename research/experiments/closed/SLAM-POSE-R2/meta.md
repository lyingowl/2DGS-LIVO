# SLAM-POSE-R2

状态 `closed_limited`，G10/G5/G12。目标是分别验证重复调整 D02 训练帧能否改善定位，以及 Oxford 每次少做五步能否省时并保持定位精度。用户已批准 4 臂、同一个 45 分钟上限。[预注册](../../../../docs/graduation/slam_pose_r2_prereg.md)

- 工程审查：Codex `/root/architect`。沿用原训练与评测入口，核心与 CLI 无改动。上一轮 `training()` 净增一行，后续在 G12 独立验证等价重构。
- 独立放行：按用户授权，由 Codex `/root/independent_review` 替代 Neon。已核实上一轮负结果与 D02 历史触发数。条件是四臂真实命令单变量、同一截止、硬门失败即停、成对轨迹取相同时间戳、查验隔离和硬件记录。
- 运行位置 `output/graduation/slam_pose_r2/`，每臂保存实际命令、退出码和原始记录。

启动于 06:46:30 UTC，启动版本 `bfebecc`，随后两臂记录版本 `77e74f5`（训练源码相同），四臂真实命令与归一化差异见 `output/graduation/slam_pose_r2/preflight.json`。

D02 两臂完成。共同的 68 帧上，重复调整未降低位置误差。Oxford 10 步对照已处理 359.996 s 源数据并保存检查点，收尾超时，退出 124；留存的进程内显存峰值 4666 MiB 高于 4608 MiB。5 步臂与两臂评测均未启动。06:46:30–07:00:41 UTC 共 14 分 11 秒，未重试。完整运行账本见报告。

本轮结果独审为独立 Codex 6.2 Sol（`/root/results_review`）。[报告及账本](../../../../docs/graduation/slam_pose_r2_report.md) · [结果独审](../../../../docs/graduation/slam_pose_r2_review.md) · [工程检查](../../../../docs/arch/slam_pose_r2_checkpoint.md) · [轮前计划](../../../archive/plan_history/plan_history_slam_pose_r2_before_20261130.md)

2026-11-30 CPU 补查：UID 80 至少接受 7 次调整，方向和位置修正均有留存；稀疏深度损失缺陷已复现。[补查报告](../../../../docs/graduation/slam_pose_r2_d02_pose_audit.md)
