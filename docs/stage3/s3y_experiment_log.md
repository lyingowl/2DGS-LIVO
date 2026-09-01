# S3-Y1 阶段 3 路径 Y 实验记录：多帧 LiDAR 积分深度（C-Y1~C-Y4）

日期：2026-09-01
角色：Coder / Implementer
对应计划：plan.md §9.13（路径 Y，S3-Y1 预注册假设；用户 2026-09-01 裁定选择路径 Y）
机器可读汇总：`output/stage3_eval_y/`（coverage_check.json、s3_1y/2y/3y）
git 基线：`1cc2456`（S3 T3-4）+ 本轮新增提交（见文末）

---

## 1. 背景与预注册假设（plan §9.13.2）

S3.3 失败主因是稀疏单帧 LiDAR 投影覆盖率 ~1.1%（E3-04），depth/AND recall 被物理
限制在 ~0.01。路径 Y 用**多帧 LiDAR 积分深度图**替换单帧投影，目标覆盖 ≥20%。

**S3-Y1 假设**：相同 iter1000、相同 D-01 切片、相同矩形标注协议下，S3.2-Y depth-only
recall 突破 0.05、precision ≥0.1，S3.3-Y AND recall 突破 0.1。
**失败条件**（§13.2）：S3.2-Y recall < 0.05 → 路径 Y 失败。

**唯一变量**：深度图来源（单帧稀疏投影 → 多帧积分）。其余全部固定：D-01 kf150–299、
iter1000、quantile=0.7、abs_threshold 关闭、相同标注 JSON、相同评估脚本 `t3_eval_mask.py`。

---

## 2. C-Y1 实现：MultiFrameLiDARIntegrator

`scripts/multiframe_lidar_integrator.py`：
- 从 replay manifest 加载全部点云（world-frame xyz + ts），按时间窗口
  `[t_kf − window_sec, t_kf + window_sec]` 选取（默认 ±3.0s，点云速率 ~80 Hz）
- 用目标帧 pose（w2c，与 `project_lidar_to_depth` 同约定）把世界点投影到相机系，
  最近点 z-buffer（`scatter_reduce amin`，与 ROS 侧 `_zbuffer_min_depth` 同语义）
- 输出 (H,W) float32，inf 表示无支撑像素（与 `_build_depth_dynamic_mask` 有效性语义一致）
- CPU-only

`scripts/test_multiframe_lidar_integrator.py`：z-buffer 最邻近（重复像素/乱序）、
世界→相机投影 + 非单位 pose、时间窗选择、inf 无效像素，全过（exit 0 PASS）。

## 3. C-Y2 集成：train_slam.py

- 新增 `--depth_source {single_frame,multiframe_integrated}`（默认 single_frame，向后兼容）
- 新增 `--depth_integration_window_sec`（默认 3.0）、`--depth_integration_max_m`（默认 15.0）
- 训练循环中，`multiframe_integrated` 且 offline replay 时，用积分深度替换 `lidar_depth`
  （`lidar_depth_dt` 置 0，积分窗口已对齐）；alpha gate 保留
- 集成器单例在 `training()` 前置初始化

## 4. C-Y3 先验覆盖率检查（gate ≥20%）

| 代表帧 | 覆盖率 | 通过 |
|---|---|---|
| kf150 | 0.420 | ✅ |
| kf175 | 0.653 | ✅ |
| kf200 | 0.522 | ✅ |
| kf250 | 0.682 | ✅ |
| kf299 | 0.247 | ✅ |

`output/stage3_eval_y/coverage_check.json`：**全部 ≥20%（0.25–0.68）**，先验门通过，放行完整消融。

## 5. C-Y4 完整消融结果（iter1000，D-01 全窗训练模型，pooled 15 帧）

| 消融 | precision | recall | F1 | 静态帧 FP |
|---|---|---|---|---|
| S3.1-Y residual-only | 0.132 | 0.819 | 0.228 | 251782 px |
| **S3.2-Y depth-only** | **0.214** | **0.454** | **0.290** | 43432 px |
| **S3.3-Y combined AND** | **0.242** | **0.369** | **0.293** | 32927 px |

dynamic-only（9 帧）：S3.2-Y P=0.266 R=0.454；S3.3-Y **P=0.306 R=0.369**。

与 S3（单帧深度）对照：

| 指标 | S3.2 depth | S3.2-Y | 提升 | S3.3 AND | S3.3-Y | 提升 |
|---|---|---|---|---|---|---|
| recall | 0.007 | **0.454** | 65× | 0.005 | **0.369** | 74× |
| precision | 0.160 | 0.214 | +34% | 0.184 | 0.242 | +32% |

深度门控有效覆盖率：28–60%（单帧 ~1%）。

## 6. §13.2 门槛判定

| 门槛 | 实测 | 判定 |
|---|---|---|
| S3.2-Y depth recall ≥ 0.05 | **0.454** | **通过**（65× 于失败线，远高于 5× 目标） |
| S3.2-Y depth precision ≥ 0.10 | 0.214 | **通过** |
| S3.3-Y AND recall ≥ 0.10 | 0.369 | **通过** |
| S3.3-Y AND precision ≥ 0.30 | 0.242 pooled / **0.306 dynamic-only** | **临界**（pooled 差 0.06，dynamic-only 过线） |
| 深度有效像素覆盖率 ≥ 20% | 28–60% | **通过** |

**阶段性结论（Coder 报告，Planner 裁定）：**
- **S3-Y1 假设成立**：多帧积分将 depth recall 从 0.007 提升至 0.454（65×），AND recall
  从 0.005 提升至 0.369（74×），彻底打破单帧 ~1.1% 覆盖率的物理天花板。
- **S3.2-Y 完全通过**（recall 0.454 >> 0.05，precision 0.214 > 0.10）。
- **S3.3-Y 处于通过/无结论边缘**：pooled precision 0.242 略低于 0.30 门槛，dynamic-only
  0.306 过线。AND 的 precision 仍受 residual 宽召回 + 静态纹理误报拖累（S3.1-Y 本身
  precision 只有 0.13），多帧深度虽改善了召回但无法完全弥补残差路径的精度短板。
- 失败条件未触发（S3.2-Y recall=0.454 > 0.05），**路径 Y 未失败**。

**precision 短板归因**：S3.3-Y precision 上限受 residual mask 的量化宽召回（30% 像素）
约束；多帧深度把 recall 拉高后，FP 更多来自 residual 在静态纹理上的误报 + 深度 ghost
（动态目标多帧位置不同投影后产生 ghost 深度）。frame 级：kf150 P=0.157、kf240 P=0.034
（目标小/贴边）、kf250 P=0.202、kf270 P=0.171 拖低 pooled；kf160 P=0.544、kf180 P=0.418
较好。

---

## 7. 产物清单

```
output/stage3_eval_y/coverage_check.json     # C-Y3 先验覆盖率（全过 20%）
output/stage3_eval_y/s3_masks_mf/{residual,depth,combined}/kf*.png
output/stage3_eval_y/s3_mask_extract.json
output/stage3_eval_y/s3_1y_residual.json     # S3.1-Y
output/stage3_eval_y/s3_2y_depth.json        # S3.2-Y
output/stage3_eval_y/s3_3y_combined.json     # S3.3-Y
docs/stage3/s3y_experiment_log.md            # 本文件
scripts/multiframe_lidar_integrator.py        # C-Y1
scripts/test_multiframe_lidar_integrator.py   # C-Y1 回归
scripts/t3_coverage_check_y.py                # C-Y3
scripts/t3_extract_masks.py                   # 支持 --depth_source
train_slam.py                                 # C-Y2 (--depth_source)
```

---

## 8. 边界条件与残余风险

- 结论范围：D-01（kf150–299）持续移动物体；多帧积分窗口 ±3.0s 与 D-01 训练窗口对齐。
- 覆盖率数字为**多帧时间窗口积分后的等效覆盖率**（§13.4 禁止写作 LiDAR 传感器覆盖率）。
- 单模型单 seed（iter1000，seed 0）；未做 threshold 扫描；S3.3-Y precision 临界留待
  Planner 判定（可补 threshold 扫描 / S3.4 OR / 更多 seed）。
- 失败模式预期（§13.2）已验证为**部分**：动态 ghost 深度确实存在（对 precision 有拖累），
  但 recall 提升远超预期，未导致整体失效。
- T3-5（DynamicVoxelMap 命中分布）在 S3.3-Y 通过前不执行（§13.4）。
