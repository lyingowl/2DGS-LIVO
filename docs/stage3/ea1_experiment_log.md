# E-A1 实验日志（语义路径完整实验）

**日期**：2026-09-06
**协议**：`docs/stage3/ea1_protocol.md`（预注册提交 `e362eda`）
**状态**：执行完成。**按预注册判定线：通过**
（combined 2D P=0.6538 ≥0.3 且 R=0.8139 ≥0.5 且 voxel P=0.1611 ≥0.15）。
**前置说明**：R-A1-PILOT 维持"按冻结门槛字面失败（P=0.4706<0.7）"记录，本结果
来自 Planner 一次性例外放行；例外编号与范围见 plan.md §9.13.1/§9.14（2026-09-06）。

## 1. 执行流水线（全步骤耗时 < 6 min，RTX3060 6GB）

```bash
conda run --no-capture-output -n gs_env python -B scripts/ea1_run.py            # YOLO150帧+掩码+评估 (4.6s)
conda run --no-capture-output -n gs_env python -B scripts/ea1_run_voxel.py      # 体素累积
conda run --no-capture-output -n gs_env python -B scripts/t4_eval_voxel_pr.py --voxel_map output/ea1/voxel_map_ea1.pkl --labels output/stage3_annotation/frames --out output/ea1/voxel_pr_ea1.json
conda run --no-capture-output -n gs_env python -B scripts/ea1_verify_static_human.py  # 强制项1精确版
```

输入：S3_D01_train iter1000（residual 源，S3.1 口径 q=0.7/dil5/abs0）；YOLOv8n-pose
（conf=0.25, imgsz=640）run_003 kf150--299 全 150 帧；LRRU dense（E-B1 遗留产物，
体素反投影，与 C-B1-4 同源）。CUDA 曾于 09-05 Xid31 挂死，用户重启后恢复（见
`docs/stage3/ea1_blocked_env_20260906.md`）。

## 2. 主结果（15 帧 pooled，A=膨胀5px 主变体 / B=不膨胀 对照）

| 指标 | S3.1 residual-only | E-B1 combined | 分支D d3_t10 | **E-A1 d5 (A)** | E-A1 d0 (B) |
|------|------|------|------|------|------|
| 2D P | 0.132 | 0.180 | 0.238 | **0.6538** | 0.6822 |
| 2D R | 0.819 | 0.574 | 0.353 | **0.8139** | 0.8020 |
| 2D F1 | 0.228 | 0.275 | 0.284 | **0.7251** | 0.7372 |
| 2D P (dyn-only) | 0.132* | 0.259 | 0.202* | 0.6740 | 0.7006 |
| static 帧 FP | 100k 级 | 100161 | 41396 | **3886** | 3219 |
| edge P (R1) | 0.010 | 0.041 | 0.040 | 0.0327 | 0.0118 |
| edge R (R1) | 0.004 | 0.417 | 0.251 | 0.4721 | 0.1640 |
| voxel P | 0.092 (E-T4) | 0.101 | 0.132 | **0.1611** | – |
| voxel R | 0.9999 | 0.985 | 0.926 | 0.9350 | – |
| voxel F1 | 0.169 | 0.183 | 0.247 | **0.2750** | – |
| high_hit voxels | – | 58976 | 30165 | **21402** | – |

\* 注：S3.1/d3_t10 的 dyn-only 取自既有记录（0.132 为 pooled 全部帧含 static 帧口径；
E-B1 dyn-only=0.2586）。对照列均引用计划 §9.15 基线（S3.1/E-B1/分支D 最优）。

**逐帧（d5）**：

| kf | sem | P | R | 备注 |
|----|-----|-----|-----|------|
| 150 | dyn | 0.933 | 0.777 | E-B1 曾只有 0.109/0.529（困难帧大改善） |
| 160 | dyn | 0.966 | 0.697 | |
| 170 | dyn | **0.398** | 0.772 | 最大 FP 源：纸板纹理区域（combined ~16.9k px FP） |
| 180 | dyn | 0.967 | 0.876 | |
| 190 | dyn | 0.942 | 0.865 | |
| 200/210/220/230 | sta | 0 | 0 | 仅 kf200 1680 px FP（纹理误检框入 mask） |
| 240 | dyn | **0.155** | 0.876 | 静止人框并入 combined → FP 3480 px（详见强制项2） |
| 250 | dyn | 0.653 | 0.942 | |
| 260 | dyn | 0.498 | 0.806 | |
| 270 | dyn | 0.683 | 0.831 | |
| 280 | sta | 0 | 0 | 静止人 FP 2196 px |
| 290 | sta | 0 | 0 | |

## 3. 强制项实测（裁决追加）

### 1. 静止人过滤验证：强式假设**不成立**（重要修正）

用户确认的静止人检测框（`mandate1_static_box_residual.csv`）内 residual：

| 帧 | 静止人框(c) | box_px | meanRes | frac>thr | res-cov | 对照：同帧动态人GT框 res-cov / meanRes |
|----|------|------|---------|----------|---------|------|
| 240 | 0.492 | 5280 | 0.149 | 0.440 | 0.716 | 0.876 / 0.299 |
| 250 | 0.811 | 4784 | 0.109 | 0.411 | 0.775 | 0.942 / 0.164 |
| 260 | 0.860 | 10494 | 0.111 | 0.408 | 0.745 | 0.806 / 0.130 |
| 260 | 0.259 | 850 | 0.079 | 0.279 | 0.839 | ↑ |
| 270 | 0.557 | 3192 | 0.154 | 0.457 | 0.883 | 0.898 / 0.216 |
| 280 | 0.457 | 2109 | 0.110 | 0.424 | 0.879 | —（static 帧无 GT） |

**结论**：静止人框内 res-cov 0.72--0.88，与动态人 GT 框 0.81--0.94 **同量级**、
meanRes 0.08--0.15（非零，略低于动态人 0.13--0.30）。**"静止人不残差→AND 自然滤除"
不成立**；语义 AND 的精度收益主要来自"像素总量约束"（residual 30% → combined ~9%），
静止人框残余 contribution：5 帧共 ~20.7 k px FP（占总 FP 44.8 k 的 46%）。
E-A1 判定线不依赖该假设，故不影响通过判决；该发现修订"选项(a) 预期"（计划与
先前报告的"自然滤除"推测均须按此更新）。

### 2. kf240 类 FN 放大/缓解：**缓解（bbox 级漏检在像素级被救回）**

| 量 | 值 |
|----|----|
| 用户确认 | GT 框（0--10, 0--65, 726 px）= 运动人；YOLO 唯一框（conf 0.49）= 邻位静止人 |
| residual 覆盖 GT | 0.876（iou=1.00） |
| semantic 覆盖 GT | 1.000（静止人框覆盖了同区域边缘） |
| **combined 覆盖 GT** | **0.876（iou=1.00）** → bbox IoU 0.138 的"漏检"在 combined 像素级改为 87.6% 覆盖，**缓解** |
| 代价 | 同帧 FP 3480 px（静止人框在 combined 中部分残留） |

### 3. dilation 5px vs 0px

| | d5 (A) | d0 (B) | 解读 |
|----|-----|-----|------|
| 2D P / R / F1 | 0.654/0.814/0.725 | 0.682/0.802/0.737 | 不膨胀整体 F1 略优（+0.012），P +0.028，R −0.012 |
| edge P / R（R1） | 0.033/0.472 | 0.012/0.164 | **膨胀 5px 使边缘 recall ×2.9、edge R 大幅受益** |
| 结论 | | | 5px 膨胀在"边缘贴合"维度显著（符合计划选择依据：补偿检测框偏紧）；整体 F1 差异小；保留 A 为主变体 |

### 4. 裁剪约定

统一为像素索引 clamp 到 [0, W-1]×[0, H-1]（0..319 / 0..239 含端点）；
GT 提取与 bbox→mask 使用同一约定（`boxes_to_mask` + labelme 提取），
无 `WIDTH`（排他上界）残留（review §AK-4 已处理）。

## 4. 判定线对照（§9.15 阶段 2 冻结值）

| 线 | 值 | 实测(d5) | 结果 |
|----|-----|----------|------|
| 通过：2D P | ≥0.3 | 0.6538 | ✓ |
| 通过：2D R | ≥0.5 | 0.8139 | ✓ |
| 通过：voxel P | ≥0.15 | 0.1611 | ✓ |
| 失败：P<0.25 | 触发者 | 0.6538 | ✗ 未触发 |
| 失败：R<0.3 | 触发者 | 0.8139 | ✗ 未触发 |

**结论：E-A1 按预注册线通过（选项 (a) 语义路径视为通过 → 按裁决进入下一步：
体素/阶段 4 再评估）。**

## 5. 残余风险与边界（不得外推）

1. 单模型单 seed、YOLOv8n-pose 零样本、D-01 单片；
2. S3 协议沿用：评估 15 帧属于训练窗内（同 S3.1/E-B1/分支D 对照口径，均已有双口径
   提示——本结果属于"同窗多传感器辅助渲染"语义，不得写作 RGB-only 泛化 / 新视角评估；
   T7 结论（模式中性化差 ≤0.14 dB）亦表明该口径敏感度有限）；
3. **静止人语义边界仍存在**：FP 的 46% 来自静止人框（强式"自然滤除"已证伪，见 §3.1）；
   例外裁定仅限本片，S3 标注约定不变；
4. kf170 纹理误检区域 FP 大（16.9k px，37% 总 FP）——YOLO 低置信误检经 residual ∩ 后仍存活；
5. edge P（R1）受结构性互斥限制（≤~0.05 上限，见分支D §5.2），0.0327 属同量级正常；
6. voxel 协议仍为 max_age=1.0/span=0/unordered 的诊断协议（§9.13 裁决 2 接受）；
   voxel P 0.161 首破 0.15 线，但 high_hit 21402 少于 E-B1 58976，说明语义种子更紧。
7. 实时性：YOLO 7-8 ms + 渲染/掩码，未做端到端在线测量（阶段 6 范围）。

## 6. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §9.15 阶段 2 + §9.13.1 例外裁定 → E-A1（YOLOv8 语义路径完整实验）
代码修改：
  - scripts/ea1_run.py（150帧YOLO+bbox→mask双变体+S3.1残差+combined+2D/edge评估+强制项1-3汇总）
  - scripts/ea1_run_voxel.py（combined_d5→DynamicVoxelMap 0.1/3hits/max_age1.0/无序→LRRU dense反投影）
  - scripts/ea1_verify_static_human.py（强制项1精确版：静止人框内残差统计，含GT对照）
  - scripts/eb1_eval_edge.py（R1口径，因早前回退而恢复；经C-B1-3-R1语义一致）
实验命令与输入：§1；输入 run_003 kf150--299 + S3_D01_train iter1000
  + output/eb1/dense_depth（只读复用）+ stage3_annotation 15帧；gs_env；GPU于重启后可用
产物路径：output/ea1/{yolo_masks/{semantic_d5,semantic_d0,combined_d5,combined_d0}/kf*.png(150×4),
  yolo_boxes_kf.json, semantic_residual_intersection.csv(150行), mandate1_static_box_residual.csv,
  eval_2d_ea1_{d5,d0}.json, eval_edge_ea1_{d5,d0}.json, voxel_map_ea1.pkl, voxel_ea1_stats.json,
  voxel_pr_ea1.json, ea1_summary.json}
实际结果（含失败样本）：150/150 帧推理与渲染成功，无 OOM/NaN；d5: P=0.6538 R=0.8139
  F1=0.725（动态人域 P=0.674/R=0.814）；edge P=0.0327/R=0.4721；voxel P=0.1611/R=0.935
  （high_hit=21402）；static帧FP 3886px（对比 E-B1 100161px）；d0 同口径 P=0.682/R=0.802。
验收门槛：通过（按预注册线三条件全部满足：P≥0.3✓ R≥0.5✓ voxelP≥0.15✓）
边界条件与剩余风险：§5（同窗口径、静止人语义边界、kf170纹理FP、edge R1互斥、voxel诊断协议）
阶段性结论：
  (1) 语义门控相对 depth 门控的精度飞跃：P 0.18→0.65（3.6×），回忆保持 0.81（≈S3.1 水平），
      静态帧 FP 减少 96%——"语义+残差"漏斗可行性成立；
  (2) 关键证伪：静止人不残差→AND 自然滤除【不成立】（静止人框 res-cov 0.72-0.88 与动态人
      0.81-0.94 同量级），精度收益=像素总量约束而非语义零残差；
  (3) kf240 类 bbox 漏检在 combined 像素级缓解（GT 覆盖 87.6%）；
  (4) voxel P 0.1611 首次跨过 0.15（> E-T4 0.092 / E-B1 0.101），结合 2D 指标，阶段4容器可再评估。
建议下一步：按裁决——选项(a)视为通过，进入"体素/阶段4 再评估"（Planner 激活前不自行启动）；
  若复跑建议投入：多 seed 语义 mask 消融（YOLO conf/NMS）、kf170 类误检框置信度后过滤。
论文证据更新：无（预注册 line 判定已完成可登记为 R 级，由 Planner 按 §9.15 流程登记，
  Coder 不得自行写入 paper_evidence.md——待裁决确认通过后执行）
```

## 7. 可溯源

| 项 | 值 |
|----|----|
| 协议预注册 | `e362eda` |
| 代码 | 本日志 §6；`ea1_run.py`/`ea1_run_voxel.py`/`ea1_verify_static_human.py`/`eb1_eval_edge.py` |
| GPU 阻塞记录 | `docs/stage3/ea1_blocked_env_20260906.md`（用户重启恢复） |
| 对比基准 | 引自 plan §9.15（S3.1/E-B1/分支D d3_t10 均在正确窗口/C-B1-4 口径） |
