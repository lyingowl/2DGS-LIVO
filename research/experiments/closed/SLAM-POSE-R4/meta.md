# SLAM-POSE-R4

状态 `closed_limited`。G10 定位验证，D02 仅关闭后端位姿的深度损失，对照复用 R3 已完成的同配置含深度臂。用户已批准新训练与评测 480 秒总预算。产物根目录 `output/graduation/slam_pose_r4/`。[预注册](../../../../docs/graduation/slam_pose_r4_prereg.md)

独立 Codex 6.2 Sol 在只读审核中核实了对照的实际训练参数、修复函数哈希、原始输入及预算。agy MCP 已发现；只读调用返回认证失败，未取得其审查意见。

启动版本 `d77e262`，开始 2026-11-30T08:18:42.753181+00:00。agy edit 调用 300 秒超时，未交付代码。

新臂 08:21:43 UTC 成功结束，共计 180.925 s。76 个共同时间戳的位置 RMSE 为原始 13.04 cm、含深度 15.71 cm、仅图像 17.03 cm。结果独审接受单种子非同期描述性结论。保持后端重复精修默认关闭。[报告和账本](../../../../docs/graduation/slam_pose_r4_report.md) · [独审](../../../../docs/graduation/slam_pose_r4_review.md) · [工程检查](../../../../docs/arch/slam_pose_r4_checkpoint.md) · [轮前计划](../../../archive/plan_history/plan_history_slam_pose_r4_before_20261130.md)
