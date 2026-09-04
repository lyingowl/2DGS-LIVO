# R-A1-PILOT 协议（YOLOv8 零样本前置测试，预注册冻结）

**日期**：2026-09-04
**来源**：plan.md §9.15（选项 a-1 阶段 1；§9.14 已激活选项 (a) 语义/光流漏斗）
**Status**：预注册（阈值、匹配规则、门槛全部先于推理冻结；产物见 `output/ra1_pilot/`，记录见 `docs/stage3/ra1_pilot_report.md`）

## 1. 假设与目标

验证 YOLOv8n-pose（COCO 预训练，零样本）在 M3DGR D-01 15 帧标注集上的泛化性：
2D bbox 人检测的 pooled P/R（IoU≥0.5）、per-frame AP50、失败帧（遮挡/姿态/远端）分析。

## 2. 冻结输入与模型

| 项 | 值 |
|----|----|
| 帧 | `output/stage3_annotation/frames/kf0001{50..90}_rgb.png` 与 kf0002{00..90}_rgb.png，共 15 帧（150..290 步长 10，320×240） |
| 参考 | labelme JSON 中 `dynamic_human`/`dynamic` 标签矩形（静态帧无 JSON → 无参考）；9 动态 + 6 静态 |
| 模型 | `output/ra1_pilot/yolov8n-pose.pt`（Ultralytics assets v8.4.0, sha256 前缀 `c6fa93dd1ee4a2c1`，COCO 预训练，类别 {0:'person'}） |
| 运行 | ultralytics 8.4.138（gs_env，torch 2.7.1+cu118，RTX 3060 Laptop 6 GB） |
| 推理 | `conf=0.25`（plan 冻结），`imgsz=640`（模型默认 letterbox，bbox 由 ultralytics 映射回 320×240 原图坐标） |
| 记录 | 权重 sha256、包版本、每帧推理 ms、NMS IoU 默认 0.7 |

## 3. 冻结评估规则（唯一决定项）

1. **GT box**：labelme rectangle = 两角点（polygon 取 min/max），裁剪到 [0,319]×[0,239]。
2. **Det box**：类别 0=person，conf>0.25，xyxy 裁剪到画幅。
3. **匹配**：逐帧贪心：对每个 GT，找 IoU≥0.5 且未被占用（每检测最多匹配一次）的最大 IoU 检测；剩余检测 = FP。
4. **汇总**：
   - pooled P = ΣTP/(ΣTP+ΣFP)，pooled R = ΣTP/ΣGT（15 帧）
   - dyn-only pooled（9 帧）
   - 静态帧检测数（6 帧无参考，全部计 FP 但单列）
   - 含静止人动态帧（kf240/250/260/270，CSV `static_human_present=yes`）的未匹配检测单列（该静止人为参考外，属边界）
   - 额外：与 GT 重叠的最大 IoU 统计（匹配质量）
5. **AP50**：逐动态帧 COCO 标准（conf 降序、IoU=0.5 匹配、101 点插值）；静态帧无 GT = NA。
6. **失败帧分析**：det=0、max conf、重叠 IoU 最低帧单列，并附遮挡/姿态/远端观察。

## 4. 门槛（plan §9.15 原文，不得修改）

- **通过**：pooled P≥0.7 且 R≥0.5
- **中间状态**：P≥0.7 且 R<0.5（精度高但遮挡漏检）→ 进入阶段 2，预期 combined recall 受限
- **失败**：P<0.7 → 泛化性不足，转光流备选（R-A2-PILOT）

## 5. 产物与命令

```bash
conda run -n gs_env python -B scripts/ra1_pilot_yolo.py
# -> output/ra1_pilot/yolo_detections.json, yolo_metrics.json,
#    yolo_visualizations/kf*.png, ra1_pilot_run_summary.json
```

## 6. 边界声明（plan §9.15 原文继承）

- 零样本（COCO 预训练未微调）、D-01 单片、单模型单 seed；
- 不外推：暂静后复动（YOLO 检测静止人）、跨数据集、实时在线 ROS（当前离线验证）；
- bbox→mask 膨胀 5px 属阶段 2（E-A1）；本测试仅到 bbox 指标。
