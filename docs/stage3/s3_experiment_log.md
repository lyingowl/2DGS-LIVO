# S3 阶段 3 实验记录：动态候选漏斗（S3.1/S3.2/S3.3 消融）

日期：2026-09-01
角色：Coder / Implementer
对应计划：plan.md §9（阶段 3：动态候选漏斗，S3 进行中）
机器可读汇总：`output/stage3_eval/s3_run_summary.json` + `s3_{1,2,3}_*.json`
git 基线：`d069d26`（T3-1/2/3）+ 本轮新增提交（见文末）

---

## 1. 协议（用户确认 2026-09-01：单模型 + 后置 mask 提取）

- **训练**：D-01 切片（kf150–299，150 帧，约 49 s）作为完整训练窗口
  （`--window_size 150`），固定 S1.1 CLI（1000 iters、320×240、seed 0）。
  funnel 开关仅观测性（`--dynamic_mask_from_residual --dynamic_mask_from_depth`），
  **不开** `--exclude_dynamic_from_rgb_loss`——阶段 3 不改变训练数值，三种消融共享同一模型。
- **评估点**：iter 1000 checkpoint（plan §9.8.2 要求固定迭代数）。
- **后置提取**（`scripts/t3_extract_masks.py`）：用训练时同款函数对全部 15 个标注帧重渲染，
  计算 S3.1 residual-only / S3.2 depth-only / S3.3 combined（AND）三种 mask，
  与用户 labelme 矩形参考逐像素比较（`scripts/t3_eval_mask.py`，CPU-only）。
- **唯一变量**：mask 融合方式。其余（窗口、内参、反投影、VoxelMap 参数）保持默认。

**标注输入（用户 2026-09-01 确认）**：9 帧 dynamic（labelme 矩形 `dynamic_human`，质量：
完整包含、边缘贴近、小框符合实际）+ 6 帧 static（未标注 = 无动态物体）。

---

## 2. 主结果（iter 1000，D-01 全窗训练，pooled 15 帧）

| 消融 | precision | recall | F1 | tp | fp | fn |
|---|---|---|---|---|---|---|
| **S3.1 residual-only** | 0.132 | **0.819** | 0.228 | 85174 | 558699 | 18780 |
| **S3.2 depth-only** | 0.160 | 0.007 | 0.013 | 694 | 3653 | 103260 |
| **S3.3 combined (AND)** | 0.184 | 0.005 | 0.011 | 565 | 2504 | 103389 |

dynamic-only（9 帧）：
| 消融 | precision | recall | F1 |
|---|---|---|---|
| S3.1 | 0.217 | 0.819 | 0.343 |
| S3.2 | 0.197 | 0.007 | 0.013 |
| S3.3 | 0.231 | 0.005 | 0.011 |

静态帧 FP：S3.1=251782 px（主要来源），S3.2=815 px，S3.3=620 px。

---

## 3. 关键发现：depth 门控的 recall 天花板（plan §9.8.3 已预警，现量化）

**depth 有效像素与标注动态区域的重叠率仅为每帧 0.1–2.3%**（kf150=0.1%、kf250=2.2%、
kf260=2.3%）。即 depth-only / combined 的 recall 在数学上被限制在 ~0.01–0.02，
与实测 0.007/0.005 一致。原因：`lidar_depth` 有效像素约 1.1%（E0-04，本文复测
13075/15 帧 ≈1.1%），且持续移动物体很少恰好落在有效 LiDAR 投影像素上。

**S3.1 residual 的精度问题**：quantile=0.7 的残差 mask 天然标记约 30% 像素（wide recall），
静态高频纹理（人体边缘/地面纹理）大量误报 → precision 仅 0.13。静态帧 FP 25 万 px
主要来自此。

**S3.3 AND 组合**：把 residual 的 recall 也砍掉了（0.819→0.005），只保留深度覆盖内的
少量真阳性，precision 未显著提升（0.18）。AND 在当前深度覆盖率下不可用。

---

## 4. 门槛判定（plan §9.7）

| 项目 | 门槛 | 实测 | 判定 |
|---|---|---|---|
| S3.3 precision | ≥0.5 通过 / 0.3–0.5 无结论 / <0.3 失败 | 0.184 | **失败** |
| S3.3 recall | ≥0.5 通过 / 0.3–0.5 无结论 / <0.3 失败 | 0.005 | **失败** |
| depth 门控正向贡献（precision S3.3>S3.1） | 通过 / <0.05 无结论 / 否则失败 | +0.052 | 通过（微弱，代价是 recall 归零） |
| D-01 动态语义确认（≥5 帧） | ≥5 | 9 帧 | 通过 |

**阶段性结论（Coder 报告，Planner 裁定）：**
- **S3.3（当前主路径 residual AND depth）失败**——recall 被 depth 覆盖率天花板压死。
- S3.1 residual-only **recall 达标（0.82）但 precision 远低于门槛（0.13）**。
- 根因分层明确：
  1. depth 门控的瓶颈是 **LiDAR 投影覆盖率（~1.1%）而非算法**——这是 plan §9.8.3
     预见的物理限制，不是 threshold 调参能解决的；
  2. residual 宽召回在静态纹理上的误报是 plan §9.2 预见的"2D 宽召回需要更强
     abs_threshold 或 depth 二次门控"方向，但当前 AND 门控在覆盖率下不可行。

**无结论/失败处理建议（plan §9.7 无结论处理，供 Planner 决策）：**
1. **重调 depth 门控参数**：`dynamic_depth_abs_threshold` 0.3→更低、去掉 `min_alpha` 门控、
   增大 depth 有效判定范围——但受覆盖率物理上限约束，预期收益有限；
2. **更换深度来源**：depth 门控改用 **渲染深度与 LiDAR 的 dense 化**（利用关键帧点云投影），
   或降低对 LiDAR 投影的依赖（如 residual-only + 更强 abs_threshold）；
3. **S3.4 OR 组合**（可选上界实验，plan §9.8.5）：recall 可保 residual 的水平但 precision
   上界仍是 residual 的水平，不解决精度问题；
4. **增加标注帧/更精细 mask**：改 precision/recall 数值但改变不了覆盖率的物理天花板。

按 §9.11，S3 失败不阻塞阶段 4 但必须先定位原因；以上归因已给出可检验证据（覆盖率表）。

---

## 5. 产物清单

```
output/S3_D01_train/                      D-01 训练模型（iter1000 checkpoint, 149146 高斯）
output/stage3_eval/s3_masks/{residual,depth,combined}/kf*.png
output/stage3_eval/s3_mask_extract.json   每帧 mask 像素数 + depth 有效比例
output/stage3_eval/s3_1_residual_only.json
output/stage3_eval/s3_2_depth_only.json
output/stage3_eval/s3_3_combined.json
output/stage3_eval/s3_run_summary.json
docs/stage3/s3_experiment_log.md           # 本文件
scripts/t3_export_frames.py  t3_build_contact_sheet.py
scripts/t3_eval_mask.py  t3_test_world_coords.py
scripts/t3_extract_masks.py  t3_run_s3.py
```

---

## 6. 边界条件与残余风险

- 结论范围：M3DGR Dynamic01.bag 的 D-01（kf150–299）持续移动物体；暂静后复动不适用（§2）。
- 标注为矩形粗标（用户确认边缘贴近）；矩形内若含少量静态背景会略降 precision，方向已注明。
- depth 覆盖率的物理天花板是本阶段最硬限制；任何依赖 LiDAR 投影的深度门控都受此约束。
- 后置提取使用与训练相同的 quantile=0.7/dilate=5/abs=0 与 depth=0.3m/min_alpha=0.5
  默认值（plan §9.3 "使用当前默认值"）；未做 threshold 扫描（属调参，非单变量消融）。
