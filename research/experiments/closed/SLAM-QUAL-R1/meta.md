# SLAM-QUAL-R1 交接复核（2026-11-30 UTC）

状态为 `closed_limited`。独立审查接受本轮单种子负结果。本轮挂靠 G5/G10/G12/G14/G15/G16。预注册要求在相同在线预算下提升留出帧画质，同时满足 TLS 几何不退化、资源硬门和 CPU 门禁。以下记录区分当时训练日志和本次使用已有深度的 CPU 补算。[预注册](../../../../docs/graduation/slam_qual_r1_prereg.md) · [Architect landing](../../../../docs/arch/slam_qual_r1_landing.md)

### 已有运行（seed=1）

所有运行目录位于 `output/graduation/slam_qual_r1/`。起始时间取自各目录的 `run_result.json`，参数取自同目录的 `commands.json`。D02 的诊断指标取自 `eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json`，Oxford 取自 `eval_oxf_pose_r1/oxf_pose_r1_summary.json`。

| 起始 UTC | 目录 | 已记录的结果 |
|---|---|---|
| 02:52 | d02_qual_b0_attempt1_screen_prune_20px | fixed40 全图平均 PSNR 14.3414 dB |
| 02:56 | d02_qual_bdg_pose_attempt1_screen_prune_20px | fixed40 14.2882 dB |
| 02:59 | oxf_qual_b0_attempt1_cold_disk_rc124 | 训练退出码 124 |
| 03:10 | d02_qual_b0 | fixed40 16.5931 dB |
| 03:13 | d02_qual_bdg_pose | fixed40 15.9301 dB |
| 03:16 | oxf_qual_b0 | raw_virtual_rgb 全部可配对帧 21.9300 dB（127/128），其中 in23 为 21.5126 dB |
| 03:24 | oxf_qual_bdg_pose | raw_virtual_rgb 全部可配对帧 20.3809 dB（127/128），其中 in23 为 20.7188 dB；torch reserved 4838 MiB，触发 4608 MiB 硬门 |

四个最终目录均使用 `lambda_dist=0`、`size_prune_from_iter=4800`，且均未启用 `screen_prune_pre_densify_radii`。预注册分别要求 10、D02 为 1000 / Oxford 为 1200、启用屏幕半径剪枝。Oxford 的 scale clamp 上限也从预注册的 1.0 m 改为 0.60 m。两次 D02 首次尝试保留了 10/1000/启用剪枝组合。最终四臂仅作偏离协议的单种子诊断。D02 的两组结果均低于预注册的 17.03 dB 参考线。

### Oxford 360 s TLS 补算

原汇总中 `tls_360s=null`。评测入口查找了错误的深度目录。本次对各臂的 `nvs_and_depth/admitted_depth` 使用原 `gradient_roster.json`、`references_360s.json`、360 s ROI 与 TLS 点云运行 CPU 几何评测。两个 roster 各有 248/248 个相机通过验证。

| 实验臂 | Accuracy (m) ↓ | Completeness (m) ↓ | Chamfer (m) ↓ | Phase A 对应臂 Chamfer (m) ↓ | F1@0.05 ↑ |
|---|---:|---:|---:|---:|---:|
| Oxford B0 | 0.2641 | 1.2821 | 0.7731 | 0.5718 | 0.1168 |
| Oxford B/D/G + pose | 0.3188 | 1.2835 | 0.8011 | 0.6233 | 0.0595 |

两臂 accuracy 改善，completeness 与 Chamfer 均退化。两份补算结果各自保存在运行目录的 `eval_oxf_pose_r1/tls_360s_cpu_recheck/geometry_metrics.json`。参考值来自 Phase A 的 `b0_r2_measured` 与 `bdg_r2`。[Phase A 几何表](../../../../docs/graduation/dens_g3_report.md)

### 工程门禁和待办

- 在 `surfel_splatting` 环境复验通过质量、位姿桥、位姿回归、Stage 2 及 Phase A 的 B/D/G 共七套 CPU 脚本；调度测试使用 ROS Noetic 的 Python 模块路径。代码健康实测为 `training()=3061 ≤ 3072`，CLI 274 项（位姿轮次 271 项加质量轮次 3 项）。
- 链接检查仍报 5 个 `output/s6` 外置历史引用不可读，原归档卷缺席。独审已核对首次尝试、协议偏离、显存硬停止与两份 TLS 补算。整轮通过条件未满足。

[结案报告](../../../../docs/graduation/slam_qual_r1_report.md) · [独立审查](../../../../docs/graduation/slam_qual_r1_review.md) · [Architect 检查与 G12 后续](../../../../docs/arch/slam_qual_r1_checkpoint.md)
