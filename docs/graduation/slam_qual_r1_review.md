# REV-SLAM-QUAL-R1 独立审查记录

2026-11-30 UTC。用户同意由独立 Codex 审查员 `/root/independent_review` 代替原定 Neon，只读核查七次实际运行和补算证据。本页根据该审查员发回的意见登记。**接受单种子的负结果，状态为 `closed_limited`，实验通过条件未满足。**

- 两次 D02 首次尝试、一次 Oxford 超时和四个最终臂均已留档。四个最终臂的失真损失和剪枝日程偏离预注册，Oxford 的尺度上限也有变化。
- D02 最终两臂固定 40 张留出图像的平均 PSNR 为 16.5931、15.9301 dB，均低于预注册的 17.03 dB 参考值。
- 两个 Oxford 臂各核验 248/248 个相机的原始预测深度。CPU 补算的 Chamfer 为 0.7731、0.8011 m，均高于对应 Phase A 的 0.5718、0.6233 m。完整臂还以 4838 MiB 超过 4608 MiB 的预留显存限制。
- 这些运行支持记录此次配置和资源边界下的结果。协议偏离和单种子限制了归因，也不足以支持质量提升或几何保持的论文主张。

各臂命令、终态数据、两份 TLS 补算的位置以及完整七次运行顺序见[实验档案](../../research/experiments/closed/SLAM-QUAL-R1/meta.md)。[预注册](slam_qual_r1_prereg.md) · [工程检查](../arch/slam_qual_r1_checkpoint.md)
