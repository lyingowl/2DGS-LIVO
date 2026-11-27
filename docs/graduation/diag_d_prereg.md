# DIAG-D — Approved Pure-CPU Preregistration

2026-11-23 UTC。用户批准 Phase 1 纯 CPU 只读诊断打包方案，归属 `G15`（创新点 I / 模块 D：多模态时空一致性的类别无关动态可信度估计）。本轮严格执行 **0 GPU 训练、0 ROS master、0 核心 SLAM 源码改动**。

## 1. Question

在**完全不使用语义行人框作为检测器输入**的前提下，仅利用本地已冻结的 M3DGR D02 320×240 图像流、FAST-LIVO2 位姿与 LiDAR 点云深度，构造自运动补偿静态光流预测 $\mathbf f_s$ 与观测光流 $\mathbf f_o$ 的残差 $\mathbf r = \mathbf f_o - \mathbf f_s$ 及不确定性归一化二维马氏检验 $D^2 = \mathbf r^\top \Sigma_r^{-1} \mathbf r$，能否有效区分动态物体区域并显著压低静态背景区的误报率，且单帧计算耗时满足 Track B 在线预算（P95 $\le 20\text{ ms}$）？

## 2. Frozen Inputs & Reference Isolation

- **源数据**：`output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag`（`/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`）与 `output/stage_sota/dyn_v1/input/calibration.json`（320×240 内参及 `T_imu_lidar`、`T_lidar_camera`）。
- **评测参考标签（严格隔离）**：`output/stage_sota/dyn_v1/runs/arm_A/attempts/20261111T070425Z_dyn_v1_a/model/dyn_v1_detection/detections.jsonl`（共 160 行 JSONL 记录，实际包含 `84` 帧准入检测关键帧：`42` 帧 `ready` 含行人框 + `42` 帧 `ready_empty` 全静态零框，以及 `76` 行 `schema="dyn-v1-detection-wait-v1", frame_uid=null` 的 `train_wait` 等待记录）。**该文件仅用作离线评价动态 ROI 与静态背景的分母参照，绝不输入三组检测器算法。**
  > **数据核对注记（执行前实测修正）**：预注册初稿按文件总行数 `160` 误写作“160 帧准入关键帧（42 含框 + 118 零框）”；逐条统计确认实际准入关键帧分母为 `84` 帧（`42 ready + 42 ready_empty`，外加 `76` 条 `train_wait` 占位行）。后续提取与评测统一以真实 `84` 帧为严谨分母（静态基准为 `42 ready_empty` 帧及 `42 ready` 帧框外静态像素）。

## 3. Arms (Zero Semantic Prior)

在同一批冻结 D02 帧对 $(I_{t-1}, I_t, T_{w,c_{t-1}}, T_{w,c_t}, D_t)$ 上并行评测：
1. **Arm 1 (`Raw-Photometric-Diff`)**：无自运动补偿的相邻帧灰度/亮度绝对差 $|I_t(\mathbf u) - I_{t-1}(\mathbf u)|_1$（以及无位姿补偿纯观测光流幅值 $\|\mathbf f_o\|_2$ 作补充对比）。
2. **Arm 2 (`Ego-Flow-Residual`)**：仅用位姿变换 $T_{c_{t-1}, c_t}$ 与深度 $D_t$ 计算静态预测光流 $\mathbf f_s(\mathbf u)$，输出欧氏光流残差 $\|\mathbf r(\mathbf u)\|_2 = \|\mathbf f_o(\mathbf u) - \mathbf f_s(\mathbf u)\|_2$。
3. **Arm 3 (`Mahalanobis-Chi2`)**：引入测量与深度雅可比不确定性协方差 $\Sigma_r(\mathbf u) = \sigma_f^2 I_2 + \sigma_{\mathrm{grad}}^2 \nabla I \nabla I^\top + \sigma_d^2 J_d(\mathbf u) J_d(\mathbf u)^\top$ 计算 $D^2(\mathbf u) = \mathbf r(\mathbf u)^\top \Sigma_r(\mathbf u)^{-1} \mathbf r(\mathbf u)$，测试理论显著性门限 $\chi^2_{2, 1-\alpha}$（$\alpha \in \{0.05, 0.01\}$）与全阈值 AUROC。

## 4. Metrics & Denominators

- **静态背景误报率（FPR）**：分列 (a) `42` 帧全静态零框图像（`ready_empty`）全体有效像素，与 (b) `42` 帧含行人帧的框外静态像素（实测 FPR vs 理论 $\alpha$）。
- **动态区检测精度**：以 42 帧行人框内部区域为动态参考（分别评估“全部像素（稀疏深度插值）”与“仅含有效 LiDAR 投影深度像素”两套严格分母），报告 Pixel AUROC、最佳/固定阈值 Precision / Recall / F1。
  *(注：YOLO 矩形框包含少量背景缝隙，报告需明确标注矩形框作为动态像素代理边界的固有上限。)*
- **单帧 CPU 耗时**：统计 `Farneback 光流 + 自运动投影 + 马氏检验` 逐帧 wall-clock 耗时（mean, P50, P90, P95 ms/frame），对照 `P95 <= 20 ms` 指标门限。

## 5. Budget, Stop Rule & Pass Criterion

- **预算与环境**：两阶段纯 CPU 脚本存于 `output/graduation/diag_d/`（阶段 1 用 `/usr/bin/python3` 读取 `rosbag` 提取离线 `.npz` 样本包；阶段 2 用 `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python` 运行三臂评测），总计 `<= 15 min`（0 GPU、0 ROS master、0 核心代码改动）。
- **停止条件**：若 `derived_dynamic02.bag` 无法按 `source_ts` 精确匹配 `detections.jsonl` 或位姿/点云时间对齐异常则停止并记 `not_measured`。
- **通过判据**：完整产出三臂对比表、静态 FPR 与动态 AUROC/F1 分层表及单帧耗时统计，并通过独立只读 `research` 子代理审查（`docs/graduation/diag_d_review.md`）。

## 6. Roles

- **Planner / Execution**: AGY Orchestrator。
- **Architect**: `docs/arch/diag_d_landing.md` 与 `diag_d_checkpoint.md`。
- **Independent Reviewer**: AGY 独立只读 `research` 子代理。
