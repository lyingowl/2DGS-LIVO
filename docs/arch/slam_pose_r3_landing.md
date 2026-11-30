# SLAM-POSE-R3 工程落点

目标为 G10。深度项修复位于 `utils/pose_refiner.py` 的 `PoseRefiner._compute_loss`，先用同一有效掩膜选取预测、目标和像素权重，再计算 Smooth L1。旧版损失由实验入口在单独训练进程中装载，仅用于同配置控制。现有位姿调用处 `utils/slam_health.py` 可选记录逐次结果，在两臂均启用。沿用 R2 的运行守护与轨迹匹配，训练入口不增 CLI。

轮前统计为训练文件 7532 行、主函数 3061 行、CLI 274 项，utils 51 个模块。CPU 验收覆盖稀疏及全有效深度、日志与控制组来源。由独立 Codex 6.2 Sol 核查放行边界及实测结论。[验证卡](../graduation/slam_pose_r3_prereg.md)
