# SLAM-POSE-R2

状态 `running`，G10/G5/G12。目标是分别验证重复调整 D02 训练帧能否改善定位，以及 Oxford 每次少做五步能否省时并保持定位精度。用户已批准 4 臂、同一个 45 分钟上限。[预注册](../../../../docs/graduation/slam_pose_r2_prereg.md)

- 工程审查：Codex `/root/architect`。沿用原训练与评测入口，核心与 CLI 无改动。上一轮 `training()` 净增一行，后续在 G12 独立验证等价重构。
- 独立放行：按用户授权，由 Codex `/root/independent_review` 替代 Neon。已核实上一轮负结果与 D02 历史触发数。条件是四臂真实命令单变量、同一截止、硬门失败即停、成对轨迹取相同时间戳、查验隔离和硬件记录。
- 运行位置 `output/graduation/slam_pose_r2/`，每臂保存实际命令、退出码和原始记录。

启动于 06:46:30 UTC，训练源码 `bfebecc`，四臂真实命令与归一化差异见 `output/graduation/slam_pose_r2/preflight.json`。
