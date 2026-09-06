# E-A1 协议（语义路径完整实验，预注册冻结）

**日期**：2026-09-06
**来源**：plan.md §9.15 阶段 2 + **§9.13.1 正式裁决（2026-09-06）**：
不按字面转 R-A2，对 R-A1-PILOT 失败线做**一次性例外**放行 E-A1；R-A1-PILOT 在
paper_evidence/plan 中永久记录为**按冻结门槛字面失败**（P=0.4706<0.7），本协议不改变该判定。
**Status**：预注册冻结（本文档先于任何推理/实验提交 git；阈值与判定线冻结后不得因结果调整）

## 1. 假设（plan §9.15 阶段 2 原文）

YOLOv8 检测 mask 作为动态先验，与 residual AND 后 precision 因语义过滤提升。
**核心待验证机制**：静止人是静止的 → 不产生 residual → AND 后被滤除（此前属
“未验证假设”，本实验必须实测——强制项 1）。

## 2. 冻结方法（唯一实现）

| 项 | 值 |
|----|----|
| Residual 来源 | `output/S3_D01_train/point_cloud/iteration_1000/point_cloud.ply`（S3 主路径模型，残差口径 = S3.1：quantile=0.7，dilate=5，abs=0） |
| Semantic 来源 | YOLOv8n-pose（`output/ra1_pilot/yolov8n-pose.pt`，sha256 前缀 c6fa93dd1ee4a2c1，COCO 零样本），conf=0.25，imgsz=640，类别 {0:person}；150 帧（run_003 kf150--299 npz 的 `image`） |
| Bbox→mask | 矩形填充；**统一裁剪约定：GT 与预测 pixel 索引一律 clamped 到 [0, WIDTH-1]=[0,319] × [0, HEIGHT-1]=[0,239]（含端点），任何像素域计算不再出现 WIDTH（排他上界）**（强制项 4） |
| Dilation | 变体 A：dilate 5px（plan §9.15）；变体 B：dilate 0px（强制项 3 对照） |
| combined | residual_mask AND semantic_mask（A/B 两套） |
| 体素 | seed=combined(A)，voxel_size=0.1m，min_hits=3，max_age_sec=1.0，min_observation_dt=0.01，min_observation_span_sec=0.0，ordered=False；back-projection depth = LRRU dense（`output/eb1/dense_depth/`，与 C-B1-4/E-B1 同源同协议，保留对比性） |
| 评估帧 | 15 帧标注（9 dyn + 6 static）；2D P/R 用 `scripts/t3_eval_mask.py`；edge 用 `scripts/eb1_eval_edge.py`（R1 口径）；voxel P/R 用 `scripts/t4_eval_voxel_pr.py` |

## 3. 冻结判定线（plan §9.15 阶段 2 原文 + 裁决，不得修改）

- **通过**：combined 2D P ≥ 0.3 且 R ≥ 0.5 且 **voxel P ≥ 0.15**
  （裁决正文一处 bullet 出现 voxel≥0.12，与 §9.15 阶段 2 及裁决末句均写 0.15 不一致；
  本协议按 **0.15** 冻结并在报告中记录该不一致，如 Planner 裁定 0.12 请知会重判。）
- **失败**：combined 2D P < 0.25 或 R < 0.3 → **立即转 R-A2-PILOT（光流），无二次例外**
- 对照基线：S3.1 residual-only P=0.132/R=0.819；E-B1 combined(P=0.180/R=0.574)；
  分支D最优 d3_t10 (P=0.238/R=0.353)；（供观察，不作为判定线）

## 4. 强制追加实测项（裁决原文，缺一不可）

1. **静止人过滤验证**：逐帧记录 semantic∩residual 像素数与比例（150 帧全部），
   突出含静止人帧 kf240/250/260/270/280；判定"静止人不残差→被 AND 滤除"是否成立
   （语义框内 static-human 区域是否在 residual side 接近 0）。
2. **kf240 类 FN 放大/缓解**：单独统计 kf240（运动人被邻近静止人遮挡漏检模式）
   在 residual mask / semantic mask / combined mask 下对 GT 的覆盖情况（per-frame
   覆盖率 & IoU），给出"combined 是否放大/缓解"结论。
3. **dilation 影响**：A(5px) vs B(0px) 的 combined 2D P/R 与 edge P/R 并排对照
   （一次性对照，不做网格）。
4. **裁剪边界**：§2 统一为 [0,319]/[0,239] 含端点，方法节注明。

## 5. 产物

```
output/ea1/yolo_masks/{semantic_d5,semantic_d0,combined_d5,combined_d0}/kf{id}.png   (150×4)
output/ea1/yolo_boxes_kf{id}.json  (150 帧 bbox+conf)
output/ea1/eval_2d_ea1_d5.json / eval_2d_ea1_d0.json
output/ea1/eval_edge_ea1_d5.json / eval_edge_ea1_d0.json
output/ea1/voxel_map_ea1.pkl / voxel_ea1_stats.json / voxel_pr_ea1.json
output/ea1/semantic_residual_intersection.csv（强制项1，150 行）
output/ea1/ea1_summary.json
docs/stage3/ea1_protocol.md（本文件）；docs/stage3/ea1_experiment_log.md（运行后）
```

## 6. 运行环境

gs_env（torch 2.7.1+cu118, ultralytics 8.4.138）；RTX 3060 Laptop 6 GB。
脚本：`scripts/ea1_run.py`（推理+掩码+2D/edge 评估+强制项 1--3）、
`scripts/ea1_run_voxel.py`（体素累积）、重建 `scripts/eb1_eval_edge.py`（R1 口径，
因早前回退被删除；内容与 C-B1-3-R1 修正版一致）。

## 7. 边界（继承 §9.15 阶段 2 残余风险，裁决适用范围）

- 单模型单 seed；零样本；D-01 单片；不外推暂静后复动/跨数据集/在线 ROS；
- 静止人语义边界：S3/E-B1/分支D 沿用"静止人属参考外背景"约定不变（本例外
  仅针对 D-01 该片，不代表标注协议缺陷的一般结论）；
- bbox→mask 与 dilation 无需网格；edge R1 互斥限制沿用报告说明。
