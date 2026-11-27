# DIAG-G — Approved Pure-CPU Preregistration

2026-11-23 UTC。用户批准 Phase 1 纯 CPU 只读诊断打包方案，归属 `G16`（创新点 III / 模块 G：静态可信度约束的自适应二维高斯增密）。本轮严格执行 **0 GPU 训练、0 ROS 进程、0 核心 SLAM 源码改动**。

## 1. Question

既有冻结终端地图（M3DGR D01 `a6_qc` `terminal_004462.pth` $N=305,129$；Oxford-Spires `20261122T_oxf_full_b1_r4` `terminal_009657.pth` 及 `iteration_5000/point_cloud.ply`）在不同局部几何曲率区（平面 vs 高曲率边缘）与动态/静态投影区（D01 行人框内外）的高斯面元密度、2D 尺度 $s_1, s_2$、各向异性比、不透明度 $\alpha$、位置梯度累积及近似误差界 $\hat{\kappa} r^2 / 2$ 是否存在显著失配（动态边界误增密/残留、高曲率区欠增密或大尺度近似误差超标）？

## 2. Frozen Inputs & Arms (Read-Only)

- **Arm 1 — M3DGR D01 (`a6_qc`)**：
  - Checkpoint: `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc/terminal_checkpoint/terminal_004462.pth`（CPU 加载 `weights_only=False`）。
  - 投影与动态参考：`pair_live.jsonl`（accepted train 帧位姿、内参、`T_lidar_camera`）与 `output/stage_sota/gs_a2/prepare/semantic_detections.json`（按 `image_md5` 查表），以及 `model/gs_a3_step_clamp.csv`、`model/prune_log.csv`、`model/merge_log.csv`。
- **Arm 2 — Oxford-Spires (`OXF-FULL-B1-R4`)**：
  - Checkpoint: `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/terminal_checkpoint/terminal_009657.pth`（CPU 加载 `weights_only=False`）。
  - 中途对照点云：`output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/model/point_cloud/iteration_5000/point_cloud.ply`，以及 `model/gs_a3_step_clamp.csv`、`model/prune_log.csv`、`model/merge_log.csv`。

## 3. Metrics & Denominators

1. **全量面元分母闭合**：解析 `GaussianModel.capture()` 元组（`xyz`, `exp(scaling)`, `norm(rot)`, `sigmoid(opacity)`, `max_radii2D`, `xyz_gradient_accum / denom`），总面元数与 checkpoint 完全闭合。
2. **局部曲率与理论误差分层**：
   - 使用 `scipy.spatial.cKDTree`（$k=16$ 近邻）计算局部协方差特征值 $\lambda_1 \le \lambda_2 \le \lambda_3$、表面变异度 $\hat{\kappa}_{\mathrm{var}} = \lambda_1 / (\lambda_1+\lambda_2+\lambda_3)$、曲率代理 $\hat{\kappa} = \sqrt{\lambda_1} / \max(\lambda_3, 10^{-6})$、局部面密度 $\hat{n}(x) = k / (\pi R_k^2)$ 与理论局部误差上界 $e_{\mathrm{geom}} = \frac{1}{2}\hat{\kappa} r^2$（其中 $r = \max(s_1, s_2)$）。
   - 按 $\hat{\kappa}$ 三分位划分低/中/高曲率区（Q1/Q2/Q3），检验实际密度 $\hat{n}(x)$ 与理论最优密度 $n^*(x)\propto [\hat{\kappa}(x)^2]^{1/3}$ 的比值与偏离度。
3. **动态行人框投影锥 vs 纯静态区对比（D01）**：
   - 将终端高斯中心 `xyz` 投影至含 YOLO 行人框的准入训练帧（`z in (0.2, 15.0) m`），统计“曾多次/至少一次落入动态行人框投影锥”的面元 vs “纯静态（0 次命中行人框）”面元在数量占比、有效半径 $r$、各向异性、不透明度 $\alpha$、位置梯度及局部密度上的差异。
4. **生命周期 clamp/prune/merge 统计**：汇总尺度截断、透明度/尺度裁剪及融合日志。

## 4. Budget, Stop Rule & Pass Criterion

- **预算与环境**：纯 CPU（`CUDA_VISIBLE_DEVICES=""`），使用 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，单次预算 `<= 15 min`，脚本与输出存于 `output/graduation/diag_g/`。
- **停止条件**：checkpoint 元组张量维度不匹配或位姿/相机矩阵缺失时停止并记 `not_measured`；禁止修改核心 SLAM 代码、禁止触 GPU/ROS。
- **通过判据**：完整闭合全量面元在不同曲率三分位区及 D01 动态/静态投影锥区的分布统计表与误差分析，并通过独立只读 `research` 子代理审查（`docs/graduation/diag_g_review.md`）。

## 5. Roles

- **Planner / Execution**: AGY Orchestrator。
- **Architect**: `docs/arch/diag_g_landing.md` 与 `diag_g_checkpoint.md`。
- **Independent Reviewer**: AGY 独立只读 `research` 子代理。
