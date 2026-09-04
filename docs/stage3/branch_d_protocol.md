# 分支 D 边缘专项处理协议（预注册）

**日期**：2026-09-04
**来源**：plan.md §9.11（E-B1 失败后激活，边缘外扩主导归因）
**Status**：预注册冻结（本文件先于任何实验运行提交 git；参数网格冻结后不得因结果调整）
**2026-09-04 代码回退说明**：执行结果见 `branch_d_experiment_log.md`；按用户裁定，
本协议涉及的全部专用代码（`scripts/eb1_*.py`、`test_branch_d_helpers.py` 及
`t3_extract_masks.py`/`eb1_run_voxel.py` 增量）已在回退提交中删除，
文档与 `output/eb1/branch_d/` 产物保留供审计；复现需从 git 历史恢复代码。

## 1. 假设（plan §9.11 原文）

对 combined mask 执行边缘处理（erosion / 深度置信度过滤 / 更严阈值），可改善
precision 同时保持 recall。

## 2. 唯一变量与对照

- **基线**：E-B1 C-B1-2 的 combined mask
  （residual quantile=0.7/dilate=5 AND dense-depth gate depth_thr=0.3m/min_alpha=0.5），
  由 E-B1 稠密训练模型（`output/eb1/training/model` iter1000）后置提取。
- **每组实验相对于基线的唯一变量**：仅改动 plan §9.11 定义的 D-1/D-2/D-3 之一，
  其余（模型、窗口、标注帧、residual 参数、depth 参数中未改动部分、评估协议）全部固定。
- **不训练新模型**：D-01 全窗训练产物（iter1000）复用 E-B1 模型，mask 为后置提取，
  与 S3 单模型+后置提取协议一致（funnel 开关不改变训练，E-B1 run summary 已验证）。

## 3. 输入

| 项 | 路径 |
|----|------|
| 模型 | `output/eb1/training/model/point_cloud/iteration_1000/point_cloud.ply`（E-B1 dense 训练，iter1000） |
| 窗口 | run_003 kf150--299（150 帧）；体素累积用全部 150 帧 |
| 标注 | `output/stage3_annotation/frames/`（15 帧：9 dynamic + 6 static，CSV+labelme） |
| LRRU 稠密深度 | `output/eb1/dense_depth/kf{id:06d}_dense.npy`（150 帧，240x320，单位 m） |
| 关键帧 | `output/record_run_v3/recordings/run_003/keyframes/` |

## 4. 预注册参数网格（8 个配置）

所有配置共享：`residual_quantile=0.7`、`residual_dilate=5`、`residual_abs=0.0`、
`depth_min_alpha=0.5`、`depth_dilate=0`、模型 iter1000、输出分辨率 320x240。

| cfg | depth_thr (m) | grad_thr (m/px) | erode_k (px) | 对应任务 | 说明 |
|-----|------|------|------|------|------|
| `bl_repro` | 0.3 | 0（关） | 0（关） | 无（复现检查） | 必须复现 E-B1 C-B1-3-R1 基线数值（2D P=0.1804/R=0.5744；edge P=0.0405/R=0.4165；voxel P=0.1011/R=0.9847），数值一致后才能解释变体差异 |
| `d1_k3` | 0.3 | 0 | 3 | D-1 erosion 3×3 | 对 combined mask 做 3×3 kernel 腐蚀（1 次迭代） |
| `d1_k5` | 0.3 | 0 | 5 | D-1 erosion 5×5 | 对 combined mask 做 5×5 kernel 腐蚀（1 次迭代） |
| `d2_g02` | 0.3 | 0.2 | 0 | D-2 梯度平滑度过滤 | 稠密深度绝对梯度逐像素阈值 0.2 m/px，超过者视为不可靠并从 depth gate 的 valid 集合剔除 |
| `d2_g05` | 0.3 | 0.5 | 0 | D-2 同上 | 阈值 0.5 m/px |
| `d2_g10` | 0.3 | 1.0 | 0 | D-2 同上 | 阈值 1.0 m/px |
| `d3_t05` | 0.5 | 0 | 0 | D-3 提高 depth gate 阈值 | 0.3 → 0.5 m |
| `d3_t10` | 1.0 | 0 | 0 | D-3 同上 | 0.3 → 1.0 m |

### 参数依据（冻结值，先于结果提交）

- **grad_thr 网格 {0.2, 0.5, 1.0} m/px**：D-01 场景深度 1.3--5.5 m（LRRU dense 输出范围），
  40px 物体在 320x240 上投影约 20--60 px 高度。真实物体边缘的深度跳变 ≥1 m/px（sharp edge）
  - 1--2 px 内完成跳变；LRRU 已知边缘外扩/模糊将跳变摊到 4--6 px（≈0.2--0.5 m/px）；
  物体内部平滑区域 <0.1 m/px。网格覆盖“仅剔除极陡边缘”（1.0）、“剔除外扩晕区”（0.5）、
  “剔除一切可能边缘”（0.2）三档，全部数值冻结后一次跑完，不挑单个档。
- **depth_thr {0.3, 0.5, 1.0} m**：0.3 为 E-B1 基线；LRRU 输入点 pooled RMSE≈0.45--0.53 m
  （review.md §AG/§AI 口径），0.5/1.0 两档跨越该 RMSE 区间。
- **erode_k {3, 5}**：plan §9.11 给定 3×3 或 5×5，两档全测。
- 不做“组合”变体（erosion+阈值同时改），保持单变量可归因；是否组合由 Planner 依据网格结果裁定。

### 梯度过滤定义（D-2，冻结实现口径）

```
z = dense LRRU 深度（<=0/非有限记为 NaN 后参与计算）
gx, gy = torch.gradient(z)          # 中心差分，单位 m/px
grad_mag = sqrt(gx^2 + gy^2)        # NaN 传播
reliable = isfinite(z) & isfinite(grad_mag) & (grad_mag <= grad_thr)
depth_gate_valid = _build_depth_dynamic_mask 的原有 valid & reliable
```

即：梯度不可靠像素不再参与 depth gate（既不作正例也不参与分母），
最终 combined = residual AND (depth_gate_valid 内检测到的 depth mask)。

### 腐蚀定义（D-1，冻结实现口径）

`combined_eroded = -max_pool2d(-combined_float, kernel=erode_k, stride=1, padding=erode_k//2) > 0.5`
（与 `_build_residual_dynamic_mask` 对 dilate 用同一 max_pool2d 口径，保持粒度一致性；kernel 奇数。）

## 5. 评估语义（全部冻结，复用已有已审查脚本）

1. **2D P/R**：`scripts/t3_eval_mask.py`（pred_dir=各配置 combined mask 目录），
   15 帧 pooled + per-frame + static-frame FP，语义与计划一致。
2. **边缘 P/R**：`scripts/eb1_eval_edge.py`（C-B1-3-R1 修订口径——
   tp=pred&ring(5px 外环), fp=pred&ref(参考内部), 评估限于 dil 区域），9 个 dynamic 帧 pooled。
3. **体素后 P/R**：`scripts/eb1_run_voxel.py` + `scripts/t4_eval_voxel_pr.py`
   （voxel_size=0.1, min_hits=3, min_observation_dt=0.01, max_age_sec=1.0（离线 unordered 不用于裁剪）,
   min_observation_span_sec=0.0, ordered=False，与 C-B1-4 完全一致以便与 E-B1 voxel P=0.101 直接比较；
   **偏离注明**：plan §9.3 的固定条件写的是 half-life=5，而 E-T4/C-B1-4 实际协议无该参数且
   review.md §AI 已标记为“方案偏离的诊断结果”，本网格维持 C-B1-4 协议，偏离保持记录）。

## 6. 通过线 / 失败线（plan §9.11 原文，不得调整）

- **通过（放宽线）**：combined 2D P ≥ 0.25 且 edge P ≥ 0.15 且 voxel P ≥ 0.12；
  或 combined 2D P ≥ 0.3（原通过线）且 edge P < 0.2。
- **失败线**：combined 2D P < 0.2（无改善），或 recall < 0.3（过滤过度失去覆盖率优势）。

## 7. 产物路径

```
output/eb1/branch_d/masks/<cfg>/{residual,depth,combined}/kf*.png   (15帧×3)
output/eb1/branch_d/eval_2d_<cfg>.json
output/eb1/branch_d/eval_edge_<cfg>.json
output/eb1/branch_d/voxel_<cfg>/voxel_map.pkl + voxel_stats.json + voxel_pr.json
output/eb1/branch_d/branch_d_summary.json
docs/stage3/branch_d_protocol.md   (本文件)
docs/stage3/branch_d_experiment_log.md  (运行后填写)
```

## 8. 已声明边界（承接 plan §9.3/§9.4 与 review.md §AG/§AH/§AI）

- 单模型单 seed、零样本 LRSSU-Base、D-01 单一切片（kf150--299）；不外推跨数据集/实时性。
- 无独立稠密 GT；LRRU 稀疏像素 RMSE 存在 preserve 自评偏差，均不作为通过线。
- 15 帧标注中 kf240/250/260/270 含静止人（`static_human_present=yes`），references 只含
  `dynamic_human`/`dynamic` shape，静止人属参考外背景；该已知标注边界沿用 S3 协议。
- 边缘定义为动态参考 Dilate5 外环；mask 在参考内部的部分计 FP（R1 口径）。
- 本网格评估的"recall"指 combined 2D recall（D 失败线口径），不包含 edge/voxel recall。

## 9. 运行环境

`gs_env`（torch 2.7.1+cu118, cv2 4.12），RTX 3060 Laptop 6 GB；
脚本：`scripts/t3_extract_masks.py`（扩展 grad/erode）、`scripts/eb1_run_voxel.py`（扩展）、
新写 `scripts/eb1_branch_d.py`（网格执行器）。
