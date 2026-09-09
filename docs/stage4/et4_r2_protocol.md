# E-T4-R2 协议（阶段 4 完整重测，方案 B）

> **状态（2026-09-09）：已被 `docs/stage4/et4_r3_protocol.md` 取代。** 本协议 §2 的两个前提在执行中被证伪：原 E-T4 使用渲染 `surf_depth`（非 LiDAR 稀疏）且 `ordered=False`；`DynamicVoxelMap` 实现的是 5 s TTL 窗口而非半衰期衰减。E-T4-R2 结果由 Planner 判"协议前提失效，无结论"（plan.md §9.5）。以下原文保留不改，供追溯。

**日期**：2026-09-06
**来源**：plan.md §9.17 裁决条款 3 方案 B — Planner 选择完整重测路径
**预注册状态**：本文档先于任何推理/实验提交 git；参数与判定线冻结后不得因结果调整
**前置**：E-A1 已通过（voxel P=0.1611>0.15 满足进入条件），但协议差异需重审假设

---

## 1. 假设（原 plan §6 论文实验矩阵问题 4）

**H1（核心）**：时序体素累积与衰减能滤除静态误报（纹理/光照边缘的重复触发），提升 voxel precision
**H2（次要）**：多次命中机制保持动态物体 recall

**E-T4 原实验否定证据（2026-09-01）**：
- 使用 residual-only seed（S3.1 baseline P=0.132/R=0.819）
- voxel P=0.092 < baseline 0.132（**下降**），H1 被证伪
- 6 个 static 帧预测几乎覆盖整幅图，时序机制未能区分稳定重复触发的纹理误报

**E-A1 新发现（2026-09-06）**：
- combined seed（semantic AND residual）使 2D P 从 0.132→0.654（3.6×）
- 体素后 voxel P=0.161（首次 > 0.15 通过线），high_hit=21402（vs E-B1 58976）
- 但使用 LRRU dense 反投影 + 离线 unordered 协议（max_age=1.0/span=0/ordered=False），与原 E-T4 差异巨大

**重审假设的必要性**：
1. E-A1 的 combined seed 质量更高（P +3.6×），可能为时序机制提供更好的种子
2. E-T4 使用 LiDAR 稀疏深度（覆盖率 1.1%），E-A1 使用 LRRU dense（覆盖率 100%），深度来源差异影响反投影质量
3. E-A1 使用 unordered 协议（离线诊断），不能证明 ordered + half-life=5 真实时序累积是否有效
4. 需验证"更好的种子 + LiDAR 稀疏深度 + 真实时序参数"能否实现 H1（voxel P 保持或改善）

---

## 2. 冻结方法（原 E-T4 协议 + E-A1 combined seed 替换）

| 项 | 值 | 与原 E-T4 差异 | 与 E-A1 差异 |
|----|----|----------------|--------------|
| **Seed 来源** | **E-A1 combined mask（d5 膨胀 5px）** | ✓ 改变（原为 S3.1 residual-only） | ✓ 相同 |
| Seed 口径 | YOLOv8n-pose（conf=0.25, imgsz=640, bbox dil 5px）AND S3.1 residual（q=0.7/dil5/abs0） | ✓ 改变（增加语义过滤） | ✓ 相同 |
| Seed 帧数 | 150 帧（run_003 kf150--299 全部） | ✓ 相同 | ✓ 相同 |
| **深度来源** | **LiDAR 稀疏**（单帧反投影，`point_cloud/iteration_1000/*.npz` 的 `depth`） | ✓ 相同 | ✗ 改变（E-A1 用 LRRU dense） |
| 体素参数 | voxel_size=0.1m, min_hits=3 | ✓ 相同 | ✓ 相同 |
| **时序参数** | **half-life=5.0s（映射到 DynamicVoxelMap）**, min_observation_span_sec=0.01, ordered=True | ✓ 相同 | ✗ 改变（E-A1 用 max_age=1.0/span=0/ordered=False） |
| 评估帧 | 15 帧标注（9 dyn + 6 static） | ✓ 相同 | ✓ 相同 |
| 评估指标 | voxel P/R（`scripts/t4_eval_voxel_pr.py`），体素 FP 分布，static 帧 FP 统计 | ✓ 相同 | ✓ 相同（E-A1 也用 t4_eval_voxel_pr.py） |

**关键参数映射（half-life=5 → DynamicVoxelMap）**：

根据 `scene/__init__.py` L292-319 的 `DynamicVoxelMap` 实现：
- `max_age_sec`：体素最后一次观测后保留的最长时间（秒）
- `min_observation_span_sec`：首次到最后一次观测的最小时间跨度（秒），用于过滤瞬态误报
- `ordered=True`：启用时序逻辑（trim 过期、reject 乱序、wipe 长时间未见）

**half-life=5 语义解释**：
- 某体素最后一次被观测到后，如果 5 秒内未再次观测，则从 confirmed voxels 中移除
- 这是"衰减"机制：动态物体离开后，其体素会在 5 秒后自然消失
- 静态误报若持续被观测（如纹理边缘），会一直保留；但如果是瞬态误报（光照闪烁），会在 5 秒后清除

**映射方案（继承原 E-T4 + review.md 澄清）**：
```python
DynamicVoxelMap(
    voxel_size=0.1,
    min_hits=3,
    max_age_sec=5.0,              # half-life=5 直接映射
    min_observation_span_sec=0.01, # 要求至少跨 0.01s 观测（避免单帧误报）
    ordered=True                   # 启用时序逻辑
)
```

**与 E-A1 unordered 协议的对比**：
- E-A1：max_age=1.0, span=0.0, ordered=False（离线 replay 允许乱序，不 trim/reject/wipe）
- E-T4-R2：max_age=5.0, span=0.01, ordered=True（严格时序，过期体素被移除）
- 预期差异：ordered=True 会拒绝时间戳乱序的观测，离线 replay 可能部分数据被丢弃；max_age=5.0 更宽松，允许体素保留更久

---

## 3. 冻结判定线（继承 E-T4 + 调整基线）

**通过**：
1. voxel P ≥ **E-A1 unordered baseline 0.161**（不能低于 E-A1 结果，否则时序参数带来负收益）
2. voxel R ≥ 0.8（保持动态物体召回，允许小幅下降）
3. static 帧 FP **显著低于** E-A1 unordered（3886 px），或至少保持同水平

**中间状态**（需 Planner 裁定）：
- voxel P ≥ 0.15（满足阶段 4 原定通过线）且 < 0.161（低于 E-A1 unordered）
  → 说明 ordered 时序逻辑有轻微负收益，但仍达标
- voxel R 0.7--0.8（轻度 recall 下降）
  → 需判断是否因 ordered 拒绝了部分有效观测

**失败**：
- voxel P < 0.15 → 未达阶段 4 原定通过线，时序参数无效或有害
- voxel R < 0.7 → recall 损失过大，时序过滤过于激进
- static 帧 FP **显著高于** E-A1 unordered（如 >10k px）→ 时序机制引入新误报

**对照基线**：
- 原 E-T4（residual-only seed）：voxel P=0.092/R=0.9999，已失败
- E-B1（dense depth seed + unordered）：voxel P=0.101/R=0.985
- 分支 D d3_t10（depth 阈值优化 + unordered）：voxel P=0.132/R=0.926
- **E-A1（combined seed + unordered）**：voxel P=0.161/R=0.935（**当前最优**）

---

## 4. 产物

```
output/et4_r2/combined_masks_d5/kf{id}.png              (150 帧，从 E-A1 复制)
output/et4_r2/lidar_sparse_depth/kf{id}.npy             (150 帧，从 S3_D01_train 提取)
output/et4_r2/voxel_map_et4_r2.pkl                      (DynamicVoxelMap ordered=True)
output/et4_r2/voxel_et4_r2_stats.json                   (confirmed voxels 统计)
output/et4_r2/voxel_pr_et4_r2.json                      (15 帧 voxel P/R)
output/et4_r2/et4_r2_summary.json                       (汇总 + 判定线对照)
docs/stage4/et4_r2_protocol.md                          (本文件)
docs/stage4/et4_r2_experiment_log.md                    (运行后)
```

---

## 5. 运行环境

gs_env（torch 2.7.1+cu118）；RTX 3060 Laptop 6 GB。

脚本：
- `scripts/et4_r2_prepare_data.py`（从 E-A1 提取 combined masks，从 S3_D01_train 提取 LiDAR 稀疏深度）
- `scripts/et4_r2_run_voxel.py`（体素累积，ordered=True + half-life=5）
- `scripts/t4_eval_voxel_pr.py`（复用 E-T4 原评估脚本）

---

## 6. 边界（继承 E-A1 + 新增）

**继承 E-A1 边界**：
- D-01 单片、kf150-299 同窗（训练+评估）
- 单 seed 零样本 YOLO、5px dilation 经验值
- 静止人语义边界（S3 标注约定不变）
- 评估口径：多传感器辅助渲染（T7 量化影响 ≤0.14dB）

**新增边界**：
- **深度来源固定为 LiDAR 稀疏**（覆盖率 1.1%），不测试 LRRU dense（E-A1 已测）
- **时序参数固定为 half-life=5/ordered=True**，不做网格搜索（本次验证"原定义时序"是否有效）
- **离线 replay 与 ordered=True 的兼容性**：若 run_003 时间戳乱序导致大量观测被拒绝，需在报告中注明并评估影响
- **不外推**：在线 ROS（本次仍为离线验证）、暂静后复动（D-01 无该场景）、跨数据集

---

## 7. 执行计划（timebox 3 天）

### Day 1：数据准备与环境验证
- 从 `output/ea1/yolo_masks/combined_d5/` 复制 150 帧 combined masks 到 `output/et4_r2/combined_masks_d5/`
- 从 `output/S3_D01_train/point_cloud/iteration_1000/*.npz` 提取 150 帧 LiDAR 稀疏深度（`depth` 字段），保存为 `.npy`
- 验证帧数一致性（150/150）、深度覆盖率（预期 ~1.1%）、时间戳单调性（检查是否有乱序）
- 产物：`output/et4_r2/et4_r2_data_preparation_report.json`

### Day 2：体素累积
- 运行 `scripts/et4_r2_run_voxel.py`：逐帧读取 combined mask + LiDAR 稀疏深度，投影到 3D，送入 `DynamicVoxelMap(ordered=True, max_age=5.0, span=0.01)`
- 记录 ordered 拒绝统计（out-of-order rejections）、trim 统计（aged-out voxels）
- 最终 confirmed voxels 数量、high_hit（≥3 次）分布
- 产物：`output/et4_r2/voxel_map_et4_r2.pkl`、`voxel_et4_r2_stats.json`

### Day 3：评估与判定
- 运行 `scripts/t4_eval_voxel_pr.py --voxel_map output/et4_r2/voxel_map_et4_r2.pkl --labels output/stage3_annotation/frames --out output/et4_r2/voxel_pr_et4_r2.json`
- 计算 15 帧 pooled voxel P/R，static 帧 FP，与 E-A1 unordered/原 E-T4 对照
- 按 §3 判定线裁决：通过/中间状态/失败
- 产物：`output/et4_r2/voxel_pr_et4_r2.json`、`et4_r2_summary.json`、`docs/stage4/et4_r2_experiment_log.md`

---

## 8. 关键检查点

1. **时间戳乱序影响**：若 ordered 拒绝率 >30%，需在报告中注明并评估是否因 replay 特性而非真实乱序
2. **Seed 质量传递**：combined mask 从 0.654 precision 开始，若 voxel P 仍 < 0.15，说明时序机制未能保持质量
3. **Static FP 对比**：E-A1 static FP=3886px（unordered），若 ordered 显著高于此值，说明时序过滤失效
4. **High_hit 分布**：E-A1 high_hit=21402（更紧），若 E-T4-R2 显著更多，说明时序累积引入误报

---

## 9. 失败预案

**若触发失败线**：
- 阶段 4"时序体素抑制 ghost"假设在 combined seed + LiDAR 稀疏 + ordered 时序下仍不成立
- 转向阶段 5（GS 保护策略），不再依赖体素过滤
- 论文实验矩阵"时序体素是否抑制 ghost？"记为**否定证据（P 级）**

**若达到中间状态**：
- Planner 裁定是否接受"轻微低于 E-A1 unordered"的结果
- 若接受，阶段 4 记为"条件通过（ordered 有轻微负收益，但达标）"
- 若不接受，按失败处理

**若通过**：
- 阶段 4 正式通过，论文可引用"时序体素（combined seed + ordered + half-life=5）voxel P≥0.161"
- 进入阶段 5（GS 保护策略），体素结果可作为动态 mask 输入
- 需在论文中注明：ordered 时序逻辑在离线 replay 下有兼容性考量，在线 ROS 待验证

---

## 10. §0 执行反馈模板（待填写）

```text
步骤/阶段：E-T4-R2（阶段 4 完整重测，方案 B）
代码修改：
  - scripts/et4_r2_prepare_data.py（新增：从 E-A1 提取 combined masks，从 S3_D01_train 提取 LiDAR 稀疏深度）
  - scripts/et4_r2_run_voxel.py（新增：体素累积，ordered=True + half-life=5）
  - scripts/t4_eval_voxel_pr.py（复用，无修改）
实验命令与输入：
  Day 1: python scripts/et4_r2_prepare_data.py
  Day 2: python scripts/et4_r2_run_voxel.py
  Day 3: python scripts/t4_eval_voxel_pr.py --voxel_map output/et4_r2/voxel_map_et4_r2.pkl --labels output/stage3_annotation/frames --out output/et4_r2/voxel_pr_et4_r2.json
  输入：output/ea1/yolo_masks/combined_d5/（150 帧）+ output/S3_D01_train/point_cloud/iteration_1000/*.npz（150 帧）+ output/stage3_annotation/frames（15 帧标注）
产物路径：output/et4_r2/（combined_masks_d5/, lidar_sparse_depth/, voxel_map_et4_r2.pkl, voxel_et4_r2_stats.json, voxel_pr_et4_r2.json, et4_r2_summary.json）
实际结果（含失败样本）：[待填写]
验收门槛：通过（voxel P≥0.161 且 R≥0.8 且 static FP 不显著高于 E-A1） / 中间状态（P≥0.15 且 <0.161） / 失败（P<0.15 或 R<0.7 或 static FP 显著高于 E-A1）
边界条件与剩余风险：D-01 同窗/单 seed 零样本/静止人语义边界/LiDAR 稀疏深度/ordered 与 replay 兼容性/不外推在线 ROS
阶段性结论：[待填写]
建议下一步：[待填写]
论文证据更新：[待填写]
```
