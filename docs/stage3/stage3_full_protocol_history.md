# 阶段 3 完整协议历史（已通过，2026-09-06）

**状态**：已完成（E-A1 通过，2026-09-06）
**完整记录**：本文档保存阶段 3 的完整执行历史，包括选项 (a) 语义路径（R-A1-PILOT + E-A1）、选项 (b) 深度补全路径（R-B-PILOT + E-B1 + 分支D）的全部协议、实验记录和裁决。
**归档原因**：按照 plan.md §0 阶段压缩规则，已通过阶段须先逐段原文迁移到归档文件，确认可打开且完整后，plan.md 内才压缩为阶段名称+工作概况+归档链接。

---

## 阶段 3 目标

验证"2D 宽召回 + depth 门控能否提供有效 3D 动态种子"（plan.md §5 论文实验矩阵第 3 问）。

**通过线**（§9.15 阶段 2）：combined 2D P≥0.3 且 R≥0.5 且 voxel P≥0.15
**失败线**：combined 2D P<0.25 或 R<0.3

---

## 选项 (a) 语义路径（通过）

### R-A1-PILOT（YOLOv8 零样本前置测试，2026-09-04）

**协议**：`docs/stage3/ra1_pilot_protocol.md`（预注册提交 `f5f1686`）
**报告**：`docs/stage3/ra1_pilot_report.md`（完整 149 行）
**产物**：`output/ra1_pilot/`

**量化结果（15 帧 pooled）**：
- pooled P=0.4706 / R=0.8889（tp=8, fp=9, gt=9）
- dynamic-only P=0.5333 / R=0.8889
- AP50 均值=1.0（每帧单 GT，命中即 1.0）
- 稳态时延 7-8ms/帧（满足 30 FPS）

**§9.15 门槛字面对照**：P=0.4706 < 0.7 → **字面触发失败线**

**用户逐帧核验后的 FP 归因**（`ra1_user_audit_processed_20260904.csv`）：
- 静止人真实检测（参考语义外）：6-7/9（67-78%）
- 纹理误检（conf≤0.32）：2/9（kf170/kf200，用户确认非人）
- 嵌套重复（kf270）：1/9（uncertain）
- 关键事实：17 个检测中 15 个落在真实人体上，真误检仅 2/17

**Planner 裁决（2026-09-06，plan.md §9.16）**：
- **不按字面转 R-A2-PILOT；对 §9.15 失败线判定一次性例外，有条件放行 E-A1**
- 理由：(1) 失败线本意筛"泛化性不足"，已被 R=0.889/AP50=1.0/15/17 命中率反证；(2) 光流同样无法区分静止/动态人且无语义，预期更差；(3) "静止人被 residual 滤除"是 E-A1 本身要验证的机制，循环论证；(4) 例外代价有界（2 天）
- 强制约束：R-A1-PILOT 永久记录为字面失败；E-A1 须新增 4 项追加实测；E-A1 未达标则立即转 R-A2-PILOT，不再二次例外

---

### E-A1（YOLOv8 完整实验，2026-09-06）

**协议**：`docs/stage3/ea1_protocol.md`（预注册提交 `e362eda`）
**报告**：`docs/stage3/ea1_experiment_log.md`（完整 174 行）
**产物**：`output/ea1/`（150 帧 YOLO masks + 评估结果 + 4 项强制实测）

**量化结果（15 帧 pooled，d5=膨胀 5px 主变体 / d0=不膨胀对照）**：

| 指标 | S3.1 baseline | E-B1 | 分支D d3_t10 | **E-A1 d5** | E-A1 d0 |
|------|------|------|------|------|------|
| 2D P | 0.132 | 0.180 | 0.238 | **0.6538** | 0.6822 |
| 2D R | 0.819 | 0.574 | 0.353 | **0.8139** | 0.8020 |
| 2D F1 | 0.228 | 0.275 | 0.284 | **0.7251** | 0.7372 |
| static FP | ~100k | 100161 | 41396 | **3886** | 3219 |
| edge P (R1) | 0.010 | 0.041 | 0.040 | 0.0327 | 0.0118 |
| edge R (R1) | 0.004 | 0.417 | 0.251 | 0.4721 | 0.1640 |
| voxel P | 0.092 | 0.101 | 0.132 | **0.1611** | – |
| voxel R | 0.9999 | 0.985 | 0.926 | 0.9350 | – |
| voxel F1 | 0.169 | 0.183 | 0.247 | **0.2750** | – |

**按预注册判定线：通过**（P=0.6538≥0.3 且 R=0.8139≥0.5 且 voxel P=0.1611≥0.15）

**强制项实测结果（§9.16 裁决追加的 4 项）**：

1. **静止人过滤验证（强制项 1）**：**核心假设证伪**
   - 静止人框内 residual coverage 0.72-0.88，与动态人 GT 框 0.81-0.94 **同量级**
   - meanRes 0.08-0.15（非零，略低于动态人 0.13-0.30）
   - **"静止人不产生残差 → AND 自然滤除"明确不成立**
   - Precision 改善来自语义 mask 的**像素总量约束**（residual 30% → combined 9%），而非静止人被残差机制自动清除
   - 静止人框残留贡献 5 帧共 ~20.7k px FP（占总 FP 44.8k 的 46%）

2. **kf240 类 FN 放大/缓解（强制项 2）**：**像素级缓解**
   - kf240 的 YOLO bbox IoU=0.138（运动人漏检、检出静止人）
   - residual/semantic/combined 对运动人 GT 框覆盖：0.876/1.000/0.876
   - 语义框与 residual 交集恢复部分 bbox 漏检区域（GT 覆盖 87.6%）
   - 代价：同帧 FP 3480 px（静止人框残留）

3. **dilation 影响（强制项 3）**：
   - d5 vs d0：整体 F1 差异小（0.725 vs 0.737，d0 略优 +0.012）
   - P/R 方向相反（d0 +0.028 P，−0.012 R）
   - **edge R 差异显著**：d5=0.4721，d0=0.1640（膨胀 5px 使边缘 recall ×2.9）

4. **裁剪约定（强制项 4）**：
   - 统一为像素索引 clamp 到 [0, 319]×[0, 239] 含端点
   - GT 提取与 bbox→mask 使用同一约定，无 `WIDTH`（排他上界）残留

**Planner 裁决（2026-09-06，plan.md §9.17）**：

**裁决：E-A1 在限定范围内正式通过，选项 (a) 语义路径视为完成；条件性激活阶段 4 预案**

**理由**：
1. 量化门槛满足（P 改善 3.6×，R 保持 0.81，voxel P 首破 0.15，静态 FP −96%）
2. 机制证伪不影响结论有效性（precision 收益来自面积约束，实测支持，与"静止人零残差"假设正交）
3. 与其他路径优势明确（vs depth 门控 +162× recall，vs E-B1 +3.6× precision）
4. 残余风险已明确边界（同窗评估/离线 unordered voxel/单 seed/静止人语义边界）

**裁决条款**：
1. 证据登记 **P 级**，但须限定适用范围（同窗多传感器辅助/离线 unordered voxel/单 seed 零样本/静止人假设证伪须写入论文）
2. **阶段 3 正式关闭**（选项 a 完成，选项 b 已关闭 §9.13，选项 c 不启动）
3. **条件性激活阶段 4 预案**（voxel P=0.161>0.15 满足进入条件，但协议差异需重审假设；方案 A/B/C 待 Planner 后续单独裁决）
4. 论文矩阵更新："动态候选"已关闭，"时序体素"预案待裁决

**适用范围**：
- ✅ 可引用：D-01 持续移动物体/离线 replay/语义+残差 AND 漏斗/同窗多传感器辅助渲染（T7≤0.14dB）/离线 unordered voxel/单 seed 零样本/静止人语义边界/5px 经验值
- ✗ 不可引用：跨场景/独立测试集/RGB-only 新视角/在线 ROS/严格时序/静止人自然滤除/边缘质量通过（edge P=0.033 受 R1 限制）

---

## 选项 (b) 深度补全路径（已关闭）

### R-B-PILOT（LRRU 零样本前置测试，2026-09-02）

**协议**：`docs/stage3/rb_pilot_protocol.md`
**报告**：`docs/stage3/rb_pilot_report.md`（完整 152 行）
**产物**：`output/rb_pilot/`

**量化结果（15 帧）**：
- 覆盖率：100%（vs 原始 1.31%）✓
- RMSE：0.267m（< 0.5m 门槛）✓
- 规则伪影：无 Velodyne 条纹/网格 ✓
- **边缘贴合质量**：用户 15/15 帧人工复核确认"边缘明显外扩/糊，深度不贴合物体轮廓"✗

**判定**：中间状态（量化门槛达标，边缘质量不足）→ 分支 C（PENet 对照，未执行）

---

### E-B1（LRRU dense 完整实验，2026-09-03）

**协议**：`docs/stage3/eb1_protocol.md`（预注册提交 `6c62bfa`）
**报告**：`docs/stage3/eb1_experiment_log.md`（完整 189 行）
**产物**：`output/eb1/`

**量化结果（15 帧 pooled）**：
- combined 2D P=0.180 / R=0.574 / F1=0.275
- static FP=100161 px（vs S3.1 residual-only ~100k 级，无明显改善）
- edge P/R (R1)=0.041/0.417
- voxel P/R/F1=0.101/0.985/0.183

**§9.12 阶段 1 门槛对照**：P=0.180 < 0.3 → **触发失败线**

**关键发现**：
- Dense depth 门控相对 sparse（S3.3 combined R=0.005）改善 recall（0.574/0.005≈115×）
- 但 precision 未改善（0.180 vs S3.1 residual-only 0.132，仅 +0.048）
- Static FP 仍 100k 级，说明 depth 门控未有效抑制静态误报

---

### 分支 D（depth 阈值网格优化，2026-09-03）

**协议**：`docs/stage3/eb1_branch_d_protocol.md`（预注册提交 `ce7dbac`）
**报告**：`docs/stage3/eb1_branch_d_log.md`（完整 140 行）
**产物**：`output/eb1_branch_d/`

**最优配置（d3_t10）**：depth_diff_threshold=0.3m, time_diff_threshold=1.0s
- combined 2D P=0.238 / R=0.353 / F1=0.284
- static FP=41396 px（vs E-B1 100161，降低 59%）
- voxel P/R/F1=0.132/0.926/0.247

**§9.12 阶段 1 门槛对照**：P=0.238 < 0.3 → **仍触发失败线**

---

### Planner 裁决（2026-09-05，plan.md §9.13）

**裁决：选项 (b) dense depth 路径正式关闭**

**理由**：
1. E-B1 precision 未改善（0.180 vs baseline 0.132）
2. 分支 D 最优 d3_t10 仍未达阶段 1 门槛（P=0.238 < 0.3）
3. Livox 覆盖率物理限制（1.1%）是根本瓶颈，深度补全边缘外扩/糊问题未解决
4. 阈值网格搜索空间已穷尽，无进一步优化方向

---

## 阶段 3 最终结论

**状态**：已完成（2026-09-06）
**通过路径**：选项 (a) 语义路径（YOLOv8 + residual AND）
**关闭路径**：选项 (b) dense depth（E-B1 + 分支 D），选项 (c) 放弃深度门控备选路径

**核心发现**：
1. 语义+残差 AND 漏斗可行（P 0.132→0.654，静态 FP −96%，voxel P 首破 0.15）
2. "静止人自然滤除"假设证伪（静止人 res-cov 与动态人同量级），precision 收益来自面积约束
3. Dense depth 门控改善 recall 但 precision 无改善，阈值优化后仍未达门槛

**下一步**：阶段 4 预案待 Planner 裁决（方案 A 轻量 ghost 指标 / B 完整 E-T4 重测 / C 暂缓补强）

---

## 归档文件列表

### 协议文件（预注册冻结）
- `docs/stage3/ra1_pilot_protocol.md`（R-A1-PILOT，提交 `f5f1686`）
- `docs/stage3/ea1_protocol.md`（E-A1，提交 `e362eda`）
- `docs/stage3/rb_pilot_protocol.md`（R-B-PILOT）
- `docs/stage3/eb1_protocol.md`（E-B1，提交 `6c62bfa`）
- `docs/stage3/eb1_branch_d_protocol.md`（分支 D，提交 `ce7dbac`）

### 实验报告
- `docs/stage3/ra1_pilot_report.md`（R-A1-PILOT，149 行）
- `docs/stage3/ea1_experiment_log.md`（E-A1，174 行）
- `docs/stage3/rb_pilot_report.md`（R-B-PILOT，152 行）
- `docs/stage3/eb1_experiment_log.md`（E-B1，189 行）
- `docs/stage3/eb1_branch_d_log.md`（分支 D，140 行）

### 产物目录
- `output/ra1_pilot/`（R-A1-PILOT：YOLO 检测、可视化、用户复核 CSV）
- `output/ea1/`（E-A1：150 帧 YOLO masks + 评估结果 + 4 项强制实测）
- `output/rb_pilot/`（R-B-PILOT：LRRU 稠密深度、可视化、metrics）
- `output/eb1/`（E-B1：dense depth + combined masks + voxel + edge 评估）
- `output/eb1_branch_d/`（分支 D：8 配置网格 + 最优 d3_t10）

### Planner 裁决记录
- `plan.md` §9.16（R-A1-PILOT 例外放行 E-A1）
- `plan.md` §9.17（E-A1 通过，阶段 3 关闭，阶段 4 预案）
- `plan.md` §9.13（选项 b 关闭）

### 证据登记
- `docs/paper_evidence.md` §7（2026-09-06 行：R-A1-PILOT + E-A1，证据等级 P）
- `docs/paper_evidence.md` §6（论文实验矩阵：动态候选已关闭，时序体素预案待裁决）


---

# 附录：plan.md 阶段 3 原文（逐字迁移，2026-09-09）

以下为 2026-09-09 压缩前 plan.md §9.3–§9.17（含 §9.12）的原文，逐字迁移，仅去掉压缩时遗留的重复标题。


**假设**：使用 LRRU 稠密深度替代稀疏 LiDAR 在 D-01 全窗（150 帧）训练，边缘区域单独统计，能将 combined 2D precision 从 S3.3 的 0.184 提升至 ≥0.3 且体素后 precision ≥0.15 且边缘 precision ≥0.2

**唯一变量**：深度来源（LRRU dense vs sparse LiDAR baseline）

**固定条件**：
- D-01 全窗 kf150-299（150 帧）
- 同一 15 帧标注（9 dynamic + 6 static）
- 同一 residual/depth gate 参数
- 同一 voxel 参数（voxel_size=0.1m, min_hits=3, half-life=5）

**重要说明**（review.md §AH 澄清要求）：
1. **独立稠密 GT 不存在**：D-01 无独立密集深度真值，只能与稀疏 LiDAR baseline 对照
2. **RMSE 不作为通过线**：E-B1 通过标准为 precision/recall，不依赖 RMSE（R-B-PILOT 的 RMSE 仅用于零样本泛化门槛判定）
3. **数据来源**：run_003（manifest-deduped），非 run_002
4. **范围限制**：M3DGR Dynamic01 持续移动物体；零样本（未微调）；单模型单 seed；不外推至暂静后复动、跨数据集、实时性

**通过线**：
- combined 2D precision ≥ 0.3 **且**
- voxel 后 precision ≥ 0.15 **且**
- edge precision ≥ 0.2

**失败线**：
- combined 2D precision < 0.2 **或**
- voxel 后 precision ≤ 0.092（不优于 E-T4 baseline）**或**
- edge precision < 0.1

**中间状态**（需归因+调优）：
- 0.2 ≤ combined 2D precision < 0.3

### 9.4 E-B1 任务分解

**C-B1-1：补全 135 帧 LRRU 推理**（0.5 天）
- 目标：完成 D-01 kf150-299 中剩余 135 帧的 LRRU-Base 稠密深度推理（15 帧已在 R-B-PILOT 完成）
- 输入：run_003 kf150-299 RGB + sparse depth（每帧）
- 输出：
  - `output/eb1/dense_depth/kf{id}_dense.npy`（150 帧 × 240×320 float32）
  - `output/eb1/C-B1-1_inference_report.json`（推理时间、覆盖率统计）
- 验收：150/150 帧稠密深度产出，无推理失败

**C-B1-2：D-01 全窗训练 + 三种 mask 提取**（1 天）
- 目标：使用 LRRU 稠密深度在 D-01 全窗（150 帧）训练 1000 步，iter1000 后置提取三种 mask
- 输入：
  - run_003 kf150-299 keyframes（150 帧）
  - LRRU 稠密深度（150 帧，from C-B1-1）
  - 标注 15 帧（9 dynamic + 6 static）
- 训练配置：
  - `--window_size 150`
  - 1000 iterations
  - 使用 LRRU dense depth 替代 lidar_depth
- mask 提取（iter1000）：
  - residual-only（quantile=0.7，S3.1 协议）
  - depth-only（LRRU dense depth 门控）
  - combined（residual AND depth）
- 输出：
  - `output/eb1/training/model/`（训练产物）
  - `output/eb1/masks/kf{id}_{residual,depth,combined}.png`（15 帧 × 3 masks）
  - `output/eb1/C-B1-2_training_log.csv`（loss、PSNR、时间）
- 验收：训练完成，无 OOM/NaN，150/150 帧 masks 产出

**C-B1-3：边缘专项 P/R 评估**（0.5 天）
- 目标：计算边缘区域（dilate 5px 外环）的 precision/recall
- 输入：
  - 15 帧标注 masks（from T3-1）
  - 15 帧 combined masks（from C-B1-2）
- 边缘定义：
  - 对标注 dynamic 区域执行 `cv2.dilate(kernel=5×5)` 
  - 边缘 = 膨胀后区域 - 原始区域（5px 外环）
- 计算：
  - edge precision = TP_edge / (TP_edge + FP_edge)
  - edge recall = TP_edge / (TP_edge + FN_edge)
  - pooled across 9 dynamic frames
- 输出：
  - `output/eb1/C-B1-3_edge_metrics.json`（per-frame + pooled P/R/F1）
  - `output/eb1/visualizations/kf{id}_edge_overlay.png`（边缘区域可视化）
- 验收：edge precision/recall 数值产出

**C-B1-4：体素后 P/R 评估**（0.5 天）
- 目标：将 combined 2D masks 输入 DynamicVoxelMap，计算体素后 precision/recall
- 输入：
  - 15 帧 combined masks（from C-B1-2）
  - 15 帧标注 masks（from T3-1）
  - D-01 全窗 150 帧 metadata（pose、depth）
- 体素配置：
  - voxel_size=0.1m
  - min_hits=3
  - half-life=5
  - 单帧深度反投影（LRRU dense depth）
- 计算：
  - 体素后 2D mask = DynamicVoxelMap 投影回 15 帧
  - voxel precision = TP_voxel / (TP_voxel + FP_voxel)
  - voxel recall = TP_voxel / (TP_voxel + FN_voxel)
  - pooled across 15 frames
- 输出：
  - `output/eb1/C-B1-4_voxel_metrics.json`（per-frame + pooled P/R/F1）
  - `output/eb1/voxel_map.pkl`（体素地图产物）
  - `output/eb1/visualizations/kf{id}_voxel_overlay.png`（体素投影可视化）
- 验收：voxel precision/recall 数值产出

### 9.5 E-B1 实验记录

**状态**：**C-B1-1~C-B1-4 已全部执行完毕（2026-09-03）**，等待 Planner 按通过线/失败线裁定

**Timebox**：3 天（2026-09-03 起），实际当日完成

**执行协议**：
- 任务按序执行（C-B1-1 → C-B1-2 → C-B1-3 + C-B1-4）
- 每任务完成后由 Coder 更新产物路径和验收状态
- 全部任务完成后由 Planner 根据通过线/失败线裁定 E-B1 结果

**产物与结果汇总**（详见 `output/eb1/E-B1_results_summary.md`）：

| 任务 | 产物 | 关键结果 |
|------|------|----------|
| C-B1-1 | `output/eb1/dense_depth/`（150 帧 npy）+ `C-B1-1_inference_report.json` | 150/150 成功，avg cov 98.7%，avg RMSE 291mm |
| C-B1-2 | `output/eb1/training/model/`（iter1000,dense 训练）+ `output/eb1/masks/`（15 帧×3）+ `C-B1-2_training_log.csv` | depth 覆盖 75-97%；combined 2D P=0.180 R=0.574 |
| C-B1-3 | `C-B1-3_edge_metrics.json` + edge overlays | edge P=0.011 R=0.416（9 dyn 帧 pooled） |
| C-B1-4 | `C-B1-4_voxel_map.pkl` + `C-B1-4_voxel_metrics.json` + voxel overlays | voxel P=0.101 R=0.985（high_hit=58976） |

**对照**（详见汇总 §2-§4）：
- combined 2D：E-B1 P=0.180/R=0.574 vs S3.3 P=0.184/R=0.005 vs S3-Y P=0.242/R=0.369
- voxel 后：E-B1 P=0.101/R=0.985 vs E-T4 baseline P=0.092/R=0.9999
- 边缘：E-B1 P=0.011/R=0.416 vs S3 P=0.010/R=0.004

**按字面通过/失败线判定**：combined 2D P(0.180)<0.2 触发失败线；edge P(0.011)<0.1 触发失败线；
voxel P(0.101) 未达 0.15 通过线但优于 baseline(0.092)。

**归因结论（Coder，待 Planner 裁定）**：
- 覆盖率/recall 侧大幅改善（recall 0.005→0.574，破覆盖率天花板，超越 S3-Y）
- precision 侧未改善：LRRU 边缘外扩 + dense 全图门控引入海量 FP → 边缘外扩主导（对应分支 D）
- 与 R-B-PILOT 用户观察一致，已在完整流程量化（edge P=0.011）

**边界条件**：
- LRRU 边缘外扩伪影已知，E-B1 目标是量化其对完整流程的实际影响 → 已量化：edge P 无改善
- 如 combined 2D precision 落在中间状态区间（0.2-0.3），需归因是否由边缘外扩主导 → 实际 0.180（低于中间态区间，进入失败线区）
- 如触发失败线，需明确是”边缘外扩致命”还是”覆盖率提升无效” → **归因：边缘外扩主导（覆盖率提升真实有效）**

**残余疑点**：
- 补全深度在动态目标边缘的可靠性（ghost/拖影）→ 部分量化于 edge P=0.011
- LRRU preserve 机制对动态区域深度的影响 → 未单独剥离（含在 RMSE 高帧归因中）
- 边缘外扩在不同纹理/光照下的一致性 → 未测（单 seed 单数据局限）

### 9.6 E-B1 后续决策树

**如通过**（combined 2D P≥0.3 且 voxel P≥0.15 且 edge P≥0.2）：
- 选项 (b) 有条件可行
- 需补充 baseline 对照（稀疏 LiDAR depth 同协议训练）
- 需评估推理时间瓶颈（113ms/帧 > 33ms）：离线预计算 vs 实时补全
- 需评估多 seed 稳定性（当前单模型单 seed）
- 论文可写”LiDAR 引导深度补全突破覆盖率瓶颈（1.31% → 100%），提升动态检测 precision 至 X”

**如失败**（触发任一失败线）：
- 归因边缘外扩主导 → 分支 D：测试边缘 mask erosion 或深度置信度过滤
- 归因覆盖率提升无效 → 放弃选项 (b)
- 归因静态边缘锁定（与 E-T4 同根因）→ 需重审阶段 3/4 假设

**如中间状态**（0.2 ≤ combined 2D P < 0.3）：
- 细分边缘/非边缘区域 precision 差异
- 如边缘 P 显著低于非边缘 → 分支 D
- 如整体均匀偏低 → threshold 调优或放弃选项 (b)

### 9.7 与其他路径的关系

- **阶段 3 主路径（S3.1/3.2/3.3）**：已失败，depth 门控 recall 受 1.1% 覆盖率物理限制
- **路径 Y-2（单目深度估计）**：anchor gate 失败（66.67% < 80%），未进入 E-Y2
- **阶段 4（E-T4）**：voxel P=0.092 < baseline 0.132，已失败
- **选项 (a) 语义/光流**：当前未启动，作为选项 (b) 失败后备选
- **选项 (c) 放弃深度门控**：最后备选，需重新设计阶段 3/4 架构

**E-B1 是当前唯一活跃探索路径**，其结果将决定是否继续深度补全方向或转向选项 (a)/(c)。

### 9.8 E-B1 执行结果（2026-09-03）

**状态**：C-B1-1 至 C-B1-4 产物完成，待 Planner 裁定评估实现问题

**产物清单**（`output/eb1/`）：
- C-B1-1：150 帧 LRRU 稠密深度（`dense_depth/kf*.npy`，46MB）+ `C-B1-1_inference_report.json`
- C-B1-2：训练模型（`training/model/`）+ 15 帧三种 masks（residual/depth/combined）+ `C-B1-2_training_log.csv`
- C-B1-3：边缘专项 P/R（`C-B1-3_edge_metrics.json` + visualizations）
- C-B1-4：体素后 P/R（`C-B1-4_voxel_map.pkl` + `C-B1-4_voxel_metrics.json` + `C-B1-4_voxel_stats.json`）
- 汇总：`E-B1_results_summary.md`

**量化结果（15 帧 pooled）**：

| 指标 | S3.3 baseline（稀疏）| E-B1（dense）| 通过线 | 失败线 | 判定 |
|------|---------------------|-------------|--------|--------|------|
| combined 2D P | 0.184 | **0.180** | ≥0.3 | <0.2 | **✗ 失败线** |
| combined 2D R | 0.005 | **0.574** | - | - | ✓ 115× 改善 |
| edge P | 0.010 | **0.011** | ≥0.2 | <0.1 | **✗ 失败线** |
| edge R | 0.004 | **0.416** | - | - | ✓ 104× 改善 |
| voxel P | 0.092 (E-T4) | **0.101** | ≥0.15 | ≤0.092 | ⚠️ 优于 baseline 但 < 通过线 |
| voxel R | 0.9999 (E-T4) | **0.985** | - | - | ✓ 保持高位 |

**按字面判定**：combined 2D P 与 edge P 双触发失败线

**核心发现**：
- ✅ **覆盖率瓶颈彻底打破**：depth mask 有效像素 75-97%（vs 稀疏 1.1%）
- ✅ **recall 显著改善**：combined R 0.005→0.574（115×），edge R 0.004→0.416（104×）
- ✅ **体素质量小幅改善**：voxel P 0.092→0.101（反超 E-T4 baseline）
- ✗ **precision 未改善**：combined P 0.184→0.180（略降），edge P 持平 ~0.01

**初步归因**（Coder）：
1. **深度门控引入海量 FP**：dense 全图覆盖使 depth gate 在任意渲染/补全不一致处报警（threshold 0.3m），static 帧 FP 巨大
2. **LRRU 边缘外扩**：补全深度晕开越过物体边界 → 边缘环内 depth gate 误报集中
3. **combined AND 未滤除 FP**：residual(0.7 quantile) 本身标记 ~30% 像素，AND 后仍覆盖大面积背景

### 9.9 review.md §AI 审查意见（2026-09-03）

Reviewer 复核了 E-B1 产物，指出三个评估实现/协议偏离问题：

**问题 1：edge precision 定义偏离（高优先级）**
- **现象**：`scripts/eb1_eval_edge.py:78` 计算 `fp = pred & ~ring`，将边缘环**外**所有预测计为 FP
- **影响**：当前 edge P=0.0109 是 TP_ring / (TP_ring + FP_全图环外)，而非 plan §9.4 要求的”环内 precision”
- **数据**：`C-B1-3_edge_metrics.json` 显示环外 22.8 万 FP vs 环内 2520 TP，环外误报压倒环内信号
- **Reviewer 建议**：修正为 `fp = pred & ring & ~ref`（环内误报），重算 `C-B1-3_edge_metrics.json`

**问题 2：体素协议偏离（中优先级）**
- **现象**：`scripts/eb1_run_voxel.py:95` 使用 `max_age_sec=1.0`、`min_observation_span_sec=0.0`、`ordered=False`
- **偏离**：plan §9.3 要求 `half-life=5`、同协议时序累积（需明确 half-life 与 max_age_sec 映射）
- **影响**：`min_observation_span_sec=0.0` 允许短时突发命中立即确认，可能引入更多误报体素；D-01 跨度约 50s，当前参数与原 E-T4 可能不同
- **Reviewer 建议**：按 plan §9.3 参数补跑，或标记为”方案偏离的诊断结果”

**问题 3：RMSE 口径风险（低优先级，不影响通过线）**
- **现象**：`C-B1-1_inference_report.json` 报告 “avg RMSE 291 mm” 是逐帧未加权均值
- **Reviewer 重算**：150 帧 pooled RMSE ≈ 0.526m，`n_valid>900` 子集 ≈ 0.583m，均高于 R-B-PILOT 的 0.5m 参考门槛
- **影响**：RMSE 不是 E-B1 通过线，但表述可能误导
- **Reviewer 建议**：同时报告 pooled、逐帧、零支持帧数量，明确 LRRU preserve 自评偏差

**Reviewer 裁定建议**：
- 产物完成、验收失败/评估口径待裁决
- 在修正或归因决策完成前，不得关闭阶段 3，不得激活阶段 4/5

### 9.10 Planner 裁定路径（**已决策，2026-09-03**）

**执行路径 B（C-B1-3-R1）完成**：
- 修正 `scripts/eb1_eval_edge.py`：FP 定义从 `pred & ~ring`（全图环外）改为 `pred & ref`（稠密预测区内、仅 ref 内部），评估域限定为 dilated zone（ref ∪ ring）
- 修正后产物：`output/eb1/C-B1-3-R1_edge_metrics.json`
- **结果**：pooled edge P=0.041（fp: 228,376 → 59,712，~4×缩减），edge R=0.416 不变
- **判定**：edge P=0.041 仍 < 0.1 失败线，verdict 不变

**Planner 正式裁定（2026-09-03）**：

> E-B1 在有效评估口径下**确认失败**。失败依据：
> - combined 2D P=0.180 < 0.2（失败线）
> - edge P=0.041（修正后）< 0.1（失败线）
> - voxel P=0.101 > E-T4 baseline 0.092，但 < 0.15（通过线），不单独触发失败
>
> 归因：LRRU 边缘外扩 + dense depth gate 全图覆盖引入海量 FP；覆盖率突破与 recall 改善真实但 precision 未改善。跳过路径 C（体素参数偏离对 voxel P 影响小，预计仍 < 0.15）。
>
> **决策：进入 §9.11 分支 D（边缘专项处理）**。阶段 3 保持进行中，阶段 4/5 不激活。

### 9.11 分支 D（边缘专项处理，**已关闭，2026-09-04**）

**触发条件满足**：E-B1 路径 B 执行后确认失败（edge P=0.041 < 0.1），归因”边缘外扩主导”

**执行状态**：8 配置网格完成（2026-09-04），Planner 裁定未通过，分支 D 关闭。完整结果见 §9.13。

**假设**：对 combined mask 执行边缘处理（erosion / 深度置信度过滤 / 更严阈值），可改善 precision 同时保持 recall

**任务**：
- **D-1**：erosion（kernel=3×3 或 5×5）
- **D-2**：深度置信度或梯度平滑度过滤
- **D-3**：提高 depth gate 阈值（0.3m → 0.5m 或 1.0m）

**通过线**（放宽）：
- combined 2D P ≥ 0.25 且 edge P ≥ 0.15 且 voxel P ≥ 0.12
- 或 combined 2D P ≥ 0.3（原通过线）但允许 edge P < 0.2（承认边缘为弱点）

**失败线**：
- combined 2D P < 0.2（无改善）
- 或 recall < 0.3（过滤过度，失去覆盖率优势）

### 9.13 分支 D 执行结果与 Planner 裁决（2026-09-04）

**执行完成（Coder，2026-09-04）**：
- 8 个预注册配置（bl_repro + D-1×2 + D-2×3 + D-3×2）全部完成
- 产物：`output/eb1/branch_d/` 含全部 2D/edge/voxel 评估、`branch_d_summary.json`
- 文档：`docs/stage3/branch_d_protocol.md`（协议，commit `fa75263`）、`docs/stage3/branch_d_experiment_log.md`（执行记录）
- 基线复现：bl_repro 与 E-B1 既有结果逐位一致（2D P=0.1804, edge P=0.0405, voxel P=0.1011）
- CPU 回归：`scripts/test_branch_d_helpers.py` PASS

**量化结果（15 帧 pooled）**：

| cfg | depth_thr | grad_thr | erode_k | 2D P | 2D R | edge P | edge R | voxel P | voxel R |
|-----|-----------|----------|---------|------|------|--------|--------|---------|---------|
| bl_repro | 0.3 | 0 | 0 | 0.180 | 0.574 | 0.041 | 0.417 | 0.101 | 0.985 |
| d1_k3 | 0.3 | 0 | 3 | 0.199 | 0.421 | 0.037 | 0.275 | 0.108 | 0.968 |
| d1_k5 | 0.3 | 0 | 5 | 0.220 | 0.310 | 0.034 | 0.187 | 0.117 | 0.920 |
| d2_g02 | 0.3 | 0.2 | 0 | 0.169 | 0.497 | 0.039 | 0.343 | 0.102 | 0.974 |
| d2_g05 | 0.3 | 0.5 | 0 | 0.177 | 0.556 | 0.041 | 0.404 | 0.101 | 0.983 |
| d2_g10 | 0.3 | 1.0 | 0 | 0.179 | 0.569 | 0.041 | 0.413 | 0.101 | 0.984 |
| d3_t05 | 0.5 | 0 | 0 | 0.203 | 0.496 | 0.040 | 0.358 | 0.109 | 0.973 |
| **d3_t10** | 1.0 | 0 | 0 | **0.238** | 0.353 | 0.040 | 0.251 | **0.132** | 0.926 |

**门槛对照（§9.11 原协议通过线）**：
- 放宽线：2D P≥0.25 且 edge P≥0.15 且 voxel P≥0.12 —— **无配置满足**
- 原通过线：2D P≥0.3 —— **无配置满足**
- 失败线 P<0.2：bl_repro/d1_k3/d2_g02/d2_g05/d2_g10 触发（5/8）
- 失败线 R<0.3：d1_k5 最接近（R=0.310），无配置触发

**核心发现**：
1. **D-3 (depth_thr=1.0) 是唯一有效单变量**：2D P +0.058、voxel P=0.132（唯一跨 0.12 通过线）、静态 FP −59%；代价 recall 0.574→0.353（仍 >0.3）
2. **D-1 (erosion) 提升 P 但伤 recall 与 edge P**：k5 使 2D P→0.220，但 R→0.310（接近失败线），edge P 反降至 0.034（腐蚀优先损失环内 TP）
3. **D-2 (梯度过滤) 确认无效（关键负结果）**：grad_thr=0.2 仅剔除 3.16% 像素，2D P 反降，edge P 不变；归因：LRRU 边缘外扩是平滑渐变晕带（梯度 <0.2 m/px），非陡降边缘，梯度检测物理上找不到它
4. **edge P 全网格 [0.034, 0.041]，对三类处理完全不敏感**：边缘问题不限于 mask 边缘后处理

**R1 边缘口径结构性互斥发现（§5.2，需裁决）**：
- R1 定义：tp=pred∩ring, fp=pred∩ref（参考内部覆盖计为 FP）, fn=ring∩~pred
- 数学上限：若 edge P≥0.15，即使全环预测中（|pred∩ring|≤6050），则 |pred∩ref|≤34283 → 2D R≤0.330
- 在 15 帧标注集合上，"edge P≥0.15 且 2D R≥0.3"几乎互斥（R 只能落在 [0.30, 0.33] 的 0.03 窄带）
- Coder 指出：当前 edge P=0.04 不能解释为单纯模型边缘质量，而是"R1 口径 + 大面积内部覆盖"共同结果

**Reviewer 裁决要求（review.md §AJ，2026-09-04）**：
1. **edge 指标定义**：保留 R1（接受互斥限制）vs 改用溢出率/环内 precision 并重算 8 配置
2. **voxel 协议偏离**：接受 max_age=1.0/span=0.0（诊断性结论）vs 按 half-life=5 重跑
3. **后续路径（§7 A/B/C/D）**：结束分支 D 转选项 (a) vs 重注册溢出率口径 vs 测试 d3_t10+d1_k5 组合
4. **归因表述**：修正为"边缘外扩 + 全图门控 + 评估口径共同作用"（非单一机制）

---

**Planner 正式裁决（2026-09-04）**：

**裁决 1：edge 指标定义 — 接受 R1 口径，记录结构性互斥为固有限制**
- **决定**：保留 R1 修订口径（tp=pred∩ring, fp=pred∩ref），不重算
- **理由**：
  - R1 定义有明确物理意义：TP=环内预测（正确边缘检测），FP=内部覆盖（边缘向内推）
  - 结构性互斥是 15 帧标注集合 + R1 定义的固有数学结果，改口径不改变"分支 D 未找到可行配置"的核心结论
  - 溢出率口径需重新定义通过线且难以与既有 E-B1/E-T4 结果直接比较
  - 重算成本虽低（~3 min），但增加口径变体会稀释可解释性
- **边界声明**：edge P=0.04 应解释为"R1 口径下的边缘 + 内部覆盖混合指标"，不得单独作为"边缘质量差"的唯一证据；论文引用需明确 R1 定义与结构性互斥限制

**裁决 2：voxel 协议偏离 — 接受诊断性结论，不重跑**
- **决定**：接受 max_age=1.0/min_observation_span=0.0/ordered=False，记录为"与 E-B1 同协议诊断"
- **理由**：
  - 分支 D 目标是诊断"边缘处理能否改善 E-B1"，与 E-B1 同协议（C-B1-4）是正确对照设计
  - half-life=5 映射到 DynamicVoxelMap 参数不明确（§9.3 遗留问题），强行重跑引入新不确定性
  - d3_t10 voxel P=0.132 已跨 0.12 通过线，说明 depth 阈值提升对体素有效；按 half-life=5 重跑预计不改变"d3_t10 单项达标"结论
- **边界声明**：voxel 结论适用于"离线 replay、unordered、max_age=1.0"场景，不外推至在线 ROS 或严格 half-life=5 时序累积

**裁决 3：后续路径选择 — 结束分支 D，转向选项 (a)**
- **决定**：选择 `docs/stage3/branch_d_experiment_log.md` §7 路径 A：结束分支 D，转 plan §9.6 选项 (a) 语义/光流漏斗
- **理由**：
  - 无配置通过 §9.11 放宽线；d3_t10 是最优配置但仍差 2D P 0.012、edge P 0.110（受 R1 互斥限制）
  - 路径 B（溢出率重算）无法绕过 R1 互斥的数学本质，改口径不改变核心结论
  - 路径 C（d3_t10+d1_k5 组合）未预注册，理论 P/R 折中空间存在但需新协议；成本效益低于直接探索选项 (a)
  - 路径 D（kf150/kf240 困难帧单列）是归因分析而非通过路径
  - D-2 负结果（梯度过滤无效）与 d3_t10 有效性共同说明：**depth 来源本身（LRRU 平滑外扩）是瓶颈**，边缘后处理改不了源头问题
- **下一步**：激活选项 (a)——语义/光流漏斗替代 dense depth gate 作为动态候选生成

**裁决 4：归因表述修正**
- **修正后归因**：E-B1 与分支 D 的 precision 限制由以下因素共同造成：
  1. **LRRU 边缘外扩**（平滑渐变晕带，梯度 <0.2 m/px，D-2 负结果证实）
  2. **dense depth gate 全图覆盖**（threshold=0.3 m 在静态区域引入海量 FP；d3_t10 提升至 1.0 m 改善显著）
  3. **R1 边缘口径**（pred∩ref 计为 edge FP，与 2D recall≥0.3 结构性互斥）
- 不得简化为"边缘外扩主导"单一机制

---

**分支 D 最终判定**：
- **结论**：在预注册 8 配置网格下**未找到满足 §9.11 通过线的可行配置**
- **证据等级**：R（实验完成，单模型单 seed，D-01 单片，诊断性协议）
- **阶段状态**：分支 D 关闭；阶段 3 保持进行中（待选项 (a) 执行）；阶段 4/5 不激活
- **适用范围**：D-01 持续移动物体、LRRU-Base 零样本、R1 边缘口径、离线 unordered voxel；不外推跨数据集/实时性/在线 ROS

---

### 9.14 选项 (a) 语义/光流漏斗（**已激活，2026-09-04**）

**触发条件满足**：分支 D 关闭，选项 (b) dense depth 路径（E-B1 + 分支 D）未找到可行配置

**动机**：
- E-B1/分支 D 证明 dense depth gate 受 LRRU 源头质量限制（边缘外扩 + 全图覆盖引入 FP）
- S3.1 residual-only 已有 P=0.132/R=0.819（宽召回、低精度）
- 假设：用语义分割（人检测）或光流幅值替代 depth gate，提供更干净的动态候选种子

**Planner 正式决策（2026-09-04）**：
- **优先路径**：语义分割（YOLOv8）
- **备选路径**：光流（RAFT），仅当语义路径未通过时启动
- **理由**：
  1. YOLOv8n 实时性可行（~5-8 ms/帧@GPU），nano版本可达30 FPS
  2. COCO预训练人检测AP>0.8，precision上限明确
  3. 实现简单（调用预训练模型），零样本测试成本低（< 1天）
  4. 若通过则光流可作补充recall的第二模态；若未通过再测光流

---

## 9.15 选项 (a-1) 语义路径（YOLOv8）协议

**方法**：YOLOv8 人检测 → 2D bbox/mask → 与 residual mask 取 AND

**执行分为两阶段**：

### 阶段 1：前置零样本测试（R-A1-PILOT，类似 R-B-PILOT）

**目标**：验证 YOLOv8 在 M3DGR D-01 的泛化性（AP、遮挡/姿态鲁棒性）

**输入**：
- D-01 kf150-290 每10帧抽样 15 帧 RGB（已有，`output/stage3_annotation/frames/`）
- 标注：9 帧 dynamic（labelme 矩形）+ 6 帧 static（复用 S3 标注）

**模型**：
- YOLOv8n-pose（COCO预训练，ultralytics官方权重）
- 输入 320×240，置信度阈值 0.25（YOLO默认）

**评估**：
- 2D bbox P/R（IoU>0.5）：与 labelme 矩形对照
- Per-frame AP50（COCO标准）
- 失败帧分析（遮挡/姿态/远端）

**门槛**：
- **通过**：pooled P≥0.7 且 R≥0.5（检测器本身质量门槛）
- **中间状态**：P≥0.7 但 R<0.5（精度高但遮挡导致漏检） → 进入阶段2，预期 combined recall 受限
- **失败**：P<0.7 → 泛化性不足，转光流备选

**产物**：
- `output/ra1_pilot/yolo_detections.json`（15 帧 bbox + conf）
- `output/ra1_pilot/yolo_metrics.json`（P/R/AP50）
- `output/ra1_pilot/yolo_visualizations/`（15 帧叠加 bbox）
- `docs/stage3/ra1_pilot_report.md`

**timebox**：1 天

---

### 阶段 2：完整实验（E-A1，仅当 R-A1-PILOT 通过或中间状态）

**假设**：YOLOv8 检测 mask 作为动态先验，与 residual AND 后 precision 因语义过滤提升

**输入**：
- D-01 全窗 kf150-299（150 帧）
- 已有 residual mask（S3.1，quantile=0.7）
- YOLOv8n-pose 推理全 150 帧 → bbox 转 mask

**处理流程**：
1. YOLO 推理 150 帧 → bbox（conf>0.25）
2. Bbox 膨胀 5px（补偿检测框偏紧） → binary mask
3. `semantic_mask = yolo_mask`
4. `combined_mask = residual_mask AND semantic_mask`

**评估**（15 帧 pooled，复用 S3 标注）：
- **2D P/R**：`scripts/t3_eval_mask.py`，combined mask vs labelme 参考
- **edge P/R**：`scripts/eb1_eval_edge.py`（R1 口径，记录互斥限制）
- **voxel P/R**：`scripts/eb1_run_voxel.py`（与 E-B1 同协议，max_age=1.0）

**通过线**：
- combined 2D P ≥ 0.3 且 R ≥ 0.5
- voxel P ≥ 0.15

**失败线**：
- combined 2D P < 0.25（与分支 D 最优 0.238 持平，无改善）
- 或 R < 0.3（低于 E-B1 baseline 0.574，过滤过度）

**对照基线**：
- S3.1 residual-only: P=0.132/R=0.819
- E-B1 residual AND dense depth: P=0.180/R=0.574
- 分支 D 最优 d3_t10: P=0.238/R=0.353

**预期**：
- Semantic precision 高 → combined P 可能 >0.3
- Semantic recall 受遮挡限制 → combined R 可能 0.4-0.6（低于 residual-only 0.819）
- 若 R-A1-PILOT 为中间状态（R<0.5），E-A1 的 combined R 上限约 0.4

**产物**：
- `output/ea1/yolo_masks/`（150 帧 semantic + combined）
- `output/ea1/eval_2d_ea1.json`
- `output/ea1/eval_edge_ea1.json`
- `output/ea1/voxel_ea1/`
- `output/ea1/ea1_summary.json`
- `docs/stage3/ea1_experiment_log.md`

**timebox**：2 天

---

**残余风险与边界**：
- 单模型单 seed、YOLOv8n-pose COCO预训练零样本、D-01 单片
- 不外推至：暂静后复动（YOLO 检测静止人）、跨数据集、实时在线 ROS（当前离线验证）
- Bbox膨胀5px为经验值，未网格搜索
- 若 E-A1 通过，光流作为补充 recall 的第二模态可选测试；若未通过，启动光流备选（R-A2-PILOT）

---

## 9.16 R-A1-PILOT 执行结果与 Planner 裁决（2026-09-06）

**执行摘要**：15 帧 YOLOv8n-pose 零样本推理完成（`output/ra1_pilot/`，报告
`docs/stage3/ra1_pilot_report.md`）。产物齐全（权重哈希、逐帧检测、可视化、用户复核 CSV）。

**量化结果（15 帧 pooled，冻结逐帧贪心 IoU≥0.5）**：

| 指标 | 值 |
|---|---|
| pooled TP/FP/GT | 8/9/9 |
| **pooled P / R** | **0.4706 / 0.8889** |
| dynamic-only P | 0.5333 |
| AP50（9 帧含 GT）均值 | 1.0 |
| 稳态时延 | 7--8 ms/帧（满足 30 FPS，仅推理部分） |

**§9.15 门槛字面对照**：P=0.4706 < 0.7 → **字面触发失败线**（通过/中间状态均不满足，因两者都要求 P≥0.7）。

**用户逐帧核验后的 FP 归因（`ra1_user_audit_processed_20260904.csv`）**：

- 静止人真实检测（参考语义外，非真误检）：6--7/9（67--78%）
- 重复检测伪影（kf270 嵌套框，用户标 uncertain）：1 个
- 真误检（纹理，conf≤0.32）：2 个（kf170/kf200，用户确认非人）
- 唯一真实召回损失：kf240（运动人被邻近静止人遮挡漏检，FN）

**关键事实**：17 个检测中 15 个落在真实人体上（8 TP + 6--7 静止人），真误检仅 2/17；
匹配后 AP50=1.0；R=0.889。即检测器本身的人体检测泛化能力合格，P=0.4706 主要由
"静止人不在参考标注范围内但被正确检出"这一**标注语义边界**拉低，而非 YOLO 泛化性不足。

**Reviewer 裁决要求（review.md §AK，2026-09-06）**：
1. AP50=1.0 或 dynamic-only P=0.5333 不得替换冻结门槛 P≥0.7；字面判定确认为失败。
2. 该失败线同时测量"动态语义标注一致性"和"人检测质量"两件事，不能单独证明泛化不足；若要继续 E-A1，须由 Planner 明确裁定这是对冻结门槛的例外，不得由 Coder 自行改写为通过。
3. "静止人会被 residual 自然滤除"是未验证假设，不能作为 E-A1 的前置证据，须在 E-A1 中实测。
4. 标注两个小技术边界：GT 裁剪用 `WIDTH-1`、预测用 `WIDTH`（像素边界不一致，需在正式报告统一）；AP50 为简化单帧 101 点插值，不可外推为 COCO 数据集级 AP50。

---

**Planner 正式裁决（2026-09-06）**：

**裁决：不按字面转 R-A2-PILOT；对 §9.15 失败线判定一次性例外，有条件放行 E-A1**

**理由**：
1. §9.15 的失败线本意是筛掉"YOLO 泛化性不足"这一假设；但 R=0.889、AP50=1.0、15/17 检测落在真实人体上的事实，已经**反证**了这个假设——检测器本身工作正常。P 低的真实原因是标注协议的语义边界（静止人不算参考 GT，但被正确检出计为 FP），这是一个**已知的、可结构性缓解的**问题，不是模型能力问题。
2. 光流备选（R-A2-PILOT）不能规避同一问题：光流同样无法区分静止人与动态人（两者都可能因相机运动产生光流），且完全没有类别语义，预期性价比低于"语义 + 静止人过滤"路径（review.md §AK 已指出此点）。在归因清楚指向标注边界而非模型缺陷时，转向一个预期更差的备选不是合理裁决。
3. E-A1 本身的通过/失败线（2D P≥0.3∧R≥0.5∧voxelP≥0.12；失败 P<0.25∨R<0.3）与 R-A1-PILOT 的检测器质量门槛（P≥0.7）是**两个不同问题**：E-A1 测的是 combined=residual AND semantic 之后的效果，而"静止人被 residual 自然滤除"这一假设，恰恰是 E-A1 流程本身要验证的核心机制——用一个前置测试无法验证、必须在完整流程里验证的假设，来否决进入该完整流程，是循环论证。
4. 例外裁定的代价是有界的（timebox 2 天，协议已写好），错误的代价可控（若 E-A1 结果仍不达标，按 §9.15 原定路径转 R-A2-PILOT，损失仅为已投入的 2 天）。

**例外裁定的强制约束（写入 E-A1 执行前提，不得由 Coder 自行放宽）**：
- R-A1-PILOT 在 `docs/paper_evidence.md`/`plan.md` 中永久记录为**按冻结门槛字面失败**（P=0.4706<0.7），不得改写为"通过"或"中间状态"。本裁决是 Planner 对下一步路径的例外放行，不是对 R-A1-PILOT 结果本身的改判。
- E-A1 执行必须新增以下实测项（原协议 §9.15 阶段 2 未列，本次追加）：
  1. 逐帧记录 semantic mask 与 residual mask 的交集比例，尤其是 kf240/250/260/270/280 一类含静止人帧，验证"静止人残差趋近于零、AND 后被滤除"是否成立；
  2. 单独统计 kf240 类"运动人被邻近静止人遮挡漏检"的 FN 模式在 combined mask 下是否被放大或缓解；
  3. 记录 bbox 膨胀 5px 对 P/R 的实际影响（哪怕不做网格搜索，至少与不膨胀做一次对照）；
  4. 统一 GT/预测的像素裁剪边界（`WIDTH-1` vs `WIDTH`）约定，写入 E-A1 报告方法节。
- E-A1 若达到其自身预注册通过线（2D P≥0.3∧R≥0.5∧voxel P≥0.15），选项 (a) 语义路径视为通过，进入下一步（体素/阶段4 再评估）；若触发 E-A1 失败线（P<0.25 或 R<0.3），则 R-A1-PILOT 的例外裁定视为不成立，**立即转 R-A2-PILOT**（不再二次例外，不再对 E-A1 结果做同类"归因例外"讨论）。

---

## 9.17 E-A1 执行结果与 Planner 裁决（2026-09-06）

**执行摘要**：150 帧 YOLOv8 推理 + semantic∩residual AND + 2D/edge/voxel 评估 + 4 项强制实测完成（`output/ea1/`，报告 `docs/stage3/ea1_experiment_log.md`，协议 `docs/stage3/ea1_protocol.md`）。产物齐全，全 150 帧推理成功。

**量化结果（15 帧 pooled，d5=膨胀 5px 主变体 / d0=不膨胀对照）**：

| 指标 | S3.1 baseline | E-B1 | 分支D d3_t10 | **E-A1 d5** | E-A1 d0 |
|------|------|------|------|------|------|
| 2D P | 0.132 | 0.180 | 0.238 | **0.6538** | 0.6822 |
| 2D R | 0.819 | 0.574 | 0.353 | **0.8139** | 0.8020 |
| 2D F1 | 0.228 | 0.275 | 0.284 | **0.7251** | 0.7372 |
| static FP (2D) | ~100k | 100161 | 41396 | **3886** | 3219 |
| edge P (R1) | 0.010 | 0.041 | 0.040 | 0.0327 | 0.0118 |
| edge R (R1) | 0.004 | 0.417 | 0.251 | 0.4721 | 0.1640 |
| voxel P | 0.092 | 0.101 | 0.132 | **0.1611** | – |
| voxel R | 0.9999 | 0.985 | 0.926 | 0.9350 | – |
| voxel F1 | 0.169 | 0.183 | 0.247 | **0.2750** | – |

**§9.15 阶段 2 门槛字面对照**：
- 通过：2D P≥0.3 且 R≥0.5 且 voxel P≥0.15 → d5 为 0.6538 / 0.8139 / 0.1611 → **全部满足**
- 失败：P<0.25 或 R<0.3 → 均未触发

**按预注册判定线：E-A1 通过**（combined 2D P=0.6538≥0.3 且 R=0.8139≥0.5 且 voxel P=0.1611≥0.15）。

**强制项实测结果（§9.16 裁决追加的 4 项）**：

1. **静止人过滤验证（强制项 1）**：**核心假设证伪** — `mandate1_static_box_residual.csv` 显示用户确认的静止人框内 residual coverage 0.72-0.88，与动态人 GT 框 0.81-0.94 **同量级**；meanRes 0.08-0.15（非零，仅略低于动态人 0.13-0.30）。**"静止人不产生残差 → AND 自然滤除"明确不成立**。E-A1 的 precision 改善主要来自 semantic mask 的**像素总量约束**（residual 30% → combined ~9%），而非静止人被残差机制自动清除；静止人框残留贡献 5 帧共 ~20.7k px FP（占总 FP 44.8k 的 46%）。

2. **kf240 类 FN 放大/缓解（强制项 2）**：**像素级缓解（不等同于 bbox 级检测通过）** — kf240 的 YOLO bbox IoU=0.138（运动人漏检、检出静止人），但 residual/semantic/combined 对运动人 GT 框覆盖分别为 0.876/1.000/0.876。说明语义框与 residual 的交集可以**恢复部分 bbox 漏检区域**（GT 覆盖 87.6%），但代价是同帧 FP 3480 px（静止人框残留）。

3. **dilation 影响（强制项 3）**：d5 vs d0 → 整体 F1 差异小（0.725 vs 0.737，d0 略优 +0.012），P/R 方向相反（d0 +0.028 P，−0.012 R）；但 **edge R 差异显著**：d5 为 0.4721，d0 为 0.1640，膨胀 5px 使边缘 recall ×2.9。符合计划选择依据（补偿检测框偏紧），保留 d5 为主变体。

4. **裁剪约定（强制项 4）**：统一为像素索引 clamp 到 [0, 319]×[0, 239] 含端点；GT 提取与 bbox→mask 使用同一约定，无 `WIDTH`（排他上界）残留（review.md §AK-4 已处理）。

**Reviewer 裁决要求（review.md §AL，2026-09-06）**：
1. 强制项 1 反证已记录：静止人残差与动态人同量级，"自然滤除"不成立；不得再把该机制作为解释或论文结论。
2. 强制项 2 结论限定：像素级恢复≠检测器解决遮挡漏检，该缓解带代价（3480 px FP）。
3. 评估口径边界：150 帧训练与 15 帧评估均属同一 kf150-299 窗口，结果为"同窗多传感器辅助渲染"，不是新视角泛化或独立测试集。
4. edge P 限制：R1 edge P=0.0327 仍低（结构性互斥限制沿用），E-A1 通过线无 edge 条件，不得从主门槛通过推出边缘质量通过。
5. 体素口径：voxel P=0.1611 基于 max_age=1.0/span=0/ordered=False 离线诊断协议（与 E-B1/分支D 一致，Planner 已接受），不外推在线 ROS 或真实时序半衰期。
6. 残留风险：kf170 纹理 FP 16.9k px（37% 总 FP）、静止人 FP 46%、静态帧 voxel FP=86198、YOLO 全窗推理时延未保存逐帧分布。
7. Reviewer 建议：E-A1 记为"在一次性例外、同窗评估、离线 unordered voxel 口径下通过"；阶段 4 是否激活仍需单独裁决；阶段 3 不应据此宣称跨场景/独立泛化/在线系统已验证。

---

**Planner 正式裁决（2026-09-06）**：

**裁决：E-A1 在限定范围内正式通过，选项 (a) 语义路径视为完成；条件性激活阶段 4 预案**

**理由**：
1. **量化门槛满足**：combined 2D P=0.6538（**相对 E-B1 0.180 改善 3.6×**）、R=0.8139（回忆保持 S3.1 水平 0.819）、voxel P=0.1611（**首次跨过 0.15 通过线**，高于 E-T4 0.092 / E-B1 0.101 / 分支D 0.132），静态帧 FP 降低 96%（3886 vs 100161）。三条预注册通过线全部满足，未触发失败线。
2. **机制证伪不影响结论有效性**："静止人自然滤除"假设虽被强制项 1 证伪（静止人 res-cov 0.72-0.88 与动态人 0.81-0.94 同量级），但 E-A1 的通过线不依赖该假设——precision 改善来自语义 mask 的**空间面积约束**（residual 30% → combined 9%），这是实测数据直接支持的机制，与"静止人零残差"假设正交。该证伪是科学发现，不是实验失败。
3. **与其他路径的相对优势明确**：
   - vs S3 主路径（depth 门控）：覆盖率瓶颈（1.1%）导致 combined R=0.005，E-A1 为 0.814（**162× 改善**）
   - vs E-B1（dense depth）：precision 0.180→0.654（**3.6×**），static FP 降 96%
   - vs 分支D d3_t10（depth 阈值优化）：precision 0.238→0.654（**2.7×**），recall 0.353→0.814（**2.3×**）
   - vs 潜在光流备选（R-A2-PILOT 未测）：语义已验证且实时（7-8ms/帧），光流同样无法区分静止/动态人且计算量更高
4. **残余风险可控且已明确边界**：同窗评估/离线 unordered voxel/单 seed/零样本 YOLO/静止人语义边界均已在协议与报告中注明；kf170 纹理 FP（16.9k px）与静止人 FP（46%）在已知范围内，不改变相对改善的实质（vs baseline 仍为数量级优势）；edge P 低值受 R1 结构性互斥限制，E-A1 通过线未包含 edge 条件（继承 §9.15 设计）。

**裁决条款（写入执行约束）**：

1. **证据登记限定**：E-A1 在 `paper_evidence.md` 记为 **P 级**，但须同时记录以下适用范围：
   - 评估口径：D-01 单片、kf150-299 同窗训练+评估、多传感器辅助渲染（T7 量化影响 ≤0.14dB），不得写为 RGB-only 新视角泛化
   - 体素协议：max_age=1.0/span=0/ordered=False 离线诊断，不外推在线 ROS 或严格时序半衰期
   - 单模型单 seed、零样本 YOLO、5px dilation 经验值、静止人语义边界
   - 强制项 1 证伪："静止人自然滤除"机制**不成立**，precision 收益来自面积约束，该修正须写入论文方法节

2. **阶段 3 正式关闭**：选项 (a) 语义路径视为完成，达到"combined 2D P≥0.3 且 R≥0.5 且 voxel P≥0.15"通过线；选项 (b) dense depth 路径（E-B1 + 分支D）已在 §9.13 关闭；选项 (c) 放弃深度门控备选路径不再启动。**阶段 3 主目标"动态候选漏斗方法验证"已完成**（语义+残差 AND 可行，相对 baseline 数量级改善）。

3. **条件性激活阶段 4 预案（voxel P=0.1611 > 0.15，首次满足进入条件）**：
   - **进入条件已满足**：E-A1 voxel P=0.1611 > 阶段 4 原定门槛 0.15（见 plan §9.7/E-T4 记录：voxel P=0.092 < baseline 0.132 触发失败），且 high_hit voxels=21402 说明语义种子更紧（vs E-B1 58976 / 分支D d3_t10 30165）
   - **但阶段 4 不自动激活**：当前 voxel 结果基于 **E-A1 combined mask 作为种子 + LRRU dense 反投影 + 离线 unordered 协议**，这三个前提与原 E-T4（residual-only seed + LiDAR 稀疏 + ordered 时序）差异巨大，不可直接外推"时序体素可抑制 ghost"假设（plan §6 论文矩阵原问题）
   - **预案设计**（待 Planner 后续单独裁决是否执行）：
     - **方案 A（轻量验证）**：保持 E-A1 combined seed + LRRU dense + unordered 协议不变，仅在评估时增加"体素后 ghost 指标"（per-frame 训练/held-out 视角下渲染 ghost 面积、PSNR 退化、边缘伪影）；timebox 1 天；通过线 voxel P 保持或改善 且 ghost 指标优于无体素 baseline
     - **方案 B（完整重测）**：按 plan §6 原定义重跑 E-T4（E-A1 combined seed + LiDAR 稀疏 + ordered=True + half-life=5 时序），验证时序累积/衰减对 ghost 抑制的独立效应；timebox 3 天；需新协议预注册
     - **方案 C（暂缓）**：阶段 4 暂不激活，先完成 E-A1 多 seed 稳定性验证（当前单 seed）、YOLO conf/NMS 网格（降低 kf170 类误检）、跨场景泛化测试（需新数据集），待稳健性确认后再评估体素
   - **Planner 决策权保留**：方案 A/B/C 选择、是否先补 multi-seed/跨场景、ghost 指标定义、新协议预注册均由 Planner 后续单独裁决，Coder 不得自行启动阶段 4 任何实验

4. **论文实验矩阵更新**（见 `paper_evidence.md` §6）：
   - "小静态窗口稳定训练？" → **已关闭**（S1.1-R2 通过）
   - "增量滑窗优于静态？" → **已关闭**（S2.1 通过）
   - "动态候选是否有效？" → **已关闭**（E-A1 通过，语义+残差 AND 可行）
   - "时序体素是否抑制 ghost？" → **预案待裁决**（E-A1 voxel P=0.1611 满足进入条件，但协议差异需重审假设；方案 A/B/C 待选）
   - 后续缺口：GS 保护策略、前端过滤与历史删除、实时部署（阶段 5/6）

**适用范围与不适用声明**（同 Reviewer §AL 建议）：
- ✅ 可引用：D-01 持续移动物体、离线 replay、语义+残差 AND 漏斗、同窗多传感器辅助渲染下 P/R/voxelP 数值及相对改善倍数
- ✗ 不可引用：跨场景泛化、独立测试集、新视角 RGB-only、在线 ROS 实时性、严格时序体素、静止人自然滤除机制、边缘质量通过（edge P=0.0327 仍受 R1 限制）

**下一步**：Planner 裁决阶段 4 预案（方案 A/B/C）或优先补强 E-A1 多 seed/跨场景验证

---

**适用范围**：本裁决仅适用于 D-01（kf150-299）单片、YOLOv8n-pose 零样本、15 帧标注集合下的静止人语义边界问题；不代表"标注协议存在缺陷需要修正"的一般结论，S3/E-B1/分支D 沿用的"静止人属参考外背景"标注约定保持不变。

**下一步**：执行 E-A1（YOLOv8 完整实验，150 帧，含上述 4 项追加实测）

---

**本轮更新（2026-09-04）**：
- 新增 §9.13（分支 D 结果 + Planner 四条裁决）
- 新增 §9.14（选项 (a) 预案）
- §9.11 状态从”已激活”改为”已关闭”（见 §9.13 裁决 3）

### 9.12 review.md §AG/§AH/§AI/§AJ 集成确认

**§AG 意见（2026-09-03）**：
- ✅ 数据源不一致：已澄清 run_003，补充说明
- ✅ RMSE 计算澄清：已说明口径，E-B1 不依赖 RMSE
- ✅ 中间状态判定：Planner 已裁决进入 E-B1
- ✅ 缺失证据（动态/静态分层、边缘误差、2D/3D P/R）：C-B1-3/C-B1-4 补足（但存在评估实现问题）

**§AH 意见（2026-09-03）**：
- ✅ Planner 决策正式记录：已在 plan.md §9 完整注册
- ✅ RMSE 口径：已补充 per-frame/pooled/高点集三种口径说明
- ⚠️ “传感器不匹配风险消除”过度表述：已修正为”NRCS 泛化基本可行，无规则伪影”
- ✅ 独立稠密 GT：已明确不存在
- ✅ E-B1 前置澄清：已补充数据源、独立 GT、RMSE 非通过线说明

**§AI 意见（2026-09-03）**：
- ✅ edge precision 定义偏离：C-B1-3-R1 已修正（FP 改为 pred & ref），edge P=0.041 仍 < 0.1
- ⚠️ 体素协议偏离：记录为”与 E-B1 同协议诊断”，未重跑（§9.13 裁决 2）
- ⚠️ RMSE 口径风险：记录在案，不影响通过线判定
- ✅ Planner 裁定：路径 B 完成，E-B1 确认失败，分支 D 激活（§9.10）

**§AJ 意见（2026-09-04）**：
- ✅ 分支 D 执行确认：8 配置完成，基线复现一致，产物齐全
- ✅ edge 指标定义裁决：Planner 接受 R1 口径，记录结构性互斥，不重算（§9.13 裁决 1）
- ✅ voxel 协议偏离裁决：Planner 接受诊断性结论，不重跑（§9.13 裁决 2）
- ✅ 后续路径裁决：选择路径 A，关闭分支 D，转选项 (a)（§9.13 裁决 3）
- ✅ 归因表述修正：改为”边缘外扩 + 全图门控 + 评估口径共同作用”（§9.13 裁决 4）
- ✅ 阶段状态：阶段 3 保持未关闭，阶段 4/5 不激活

