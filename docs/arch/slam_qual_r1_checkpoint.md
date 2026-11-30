# SLAM-QUAL-R1 代码健康检查

2026-11-30 UTC。只读 Architect 在提交 `2e28686` 运行 `python3 research/tools/code_metrics.py`，以位姿轮次的检查点为基线。裁定为 **`refactor-needed`**。[前一检查点](slam_pose_fix_checkpoint.md) · [本轮落点](slam_qual_r1_landing.md) · [项目规则](../../research/code_health.md)

| 范围 | 基线 | 本轮 |
|---|---:|---:|
| train_slam.py 行数 | 7516 | 7532 |
| training() 行数 | 3060 | 3061 |
| 训练 CLI 项数 | 271 | 274 |
| scene/gaussian_model.py 行数 | 1523 | 1524 |
| scripts/ 顶层条目 | 391 | 393 |
| utils/ 模块数 | 51 | 51 |

`training()` 满足 3072 行上限，同时增长了 1 行，触发 G12 等价重构。安排一个独立小步，把一个已有调用点的逻辑移出主函数。以固定 CPU 输入检验重构前后的返回值、默认行为和调用次数，再核对行数。后继位姿对照沿用原训练入口，在实验脚本组织参数。

本轮结案将 `--sh_upgrade_interval`、`--cred_d2_ssim_weight`、`--slam_extend_init_opacity` 记为 `[SLAM-QUAL-R1, rejected]`。该状态适用于本轮组合方案。三个开关同时改变，单项贡献待测。历史复现接口与兼容默认值（1000、关闭、0.1）暂留；后续 G12 清点调用方后再处理 CLI 生命周期标签。此次检查未认定可安全删除的公共接口。
