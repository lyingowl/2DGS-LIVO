# S3-Y2 阶段 3 路径 Y-2 实验记录：单目深度估计 + 度量对齐（C-Y2-a~d）

日期：2026-09-01
角色：Coder / Implementer
对应计划：plan.md §9.14（路径 Y-2，S3-Y2 预注册假设；用户 2026-09-01 裁定选择 Y-2）
机器可读汇总：`output/stage3_eval_y2/coverage_check.json`
git 基线：`ef8b38e`（S3-Y1）+ 本轮新增提交（见文末）

---

## 1. 背景与预注册假设（plan §9.14）

S3-Y1 证明多帧 LiDAR 积分能突破覆盖率天花板（depth recall 0.454、AND recall 0.369），
但 S3.3-Y pooled precision 0.242 < 0.30 未达激活门槛，主因是多帧 ghost 深度 + residual
宽召回。路径 Y-2 用**预训练单目深度估计（Depth Anything V2）+ 单帧稀疏 LiDAR 度量对齐**
替换深度来源，期望：mono 稠密覆盖 + 无 ghost、LiDAR 提供度量尺度。

**S3-Y2 假设**：S3.2-Y2 depth recall ≥0.05 且 precision ≥0.10；S3.3-Y2 AND pooled
precision ≥0.30（绑定）且 recall 不回归（≥ S3-Y1 的 0.3693）。
**字面失败线**（§14.2）：S3.2-Y2 recall <0.05，或 **E-Y2 前置检查不满足** → 路径 Y-2 失败。

**唯一变量**：深度来源（多帧积分 → 单目 MDE + 度量对齐）。其余全固定：同一训练模型
`output/S3_D01_train`（iter1000, seed0）、D-01 kf150–299、quantile=0.7、abs_threshold
关闭、相同标注 JSON、相同评估脚本 `t3_eval_mask.py`、相同 pooled 15 帧。

---

## 2. C-Y2-a 实现：MonoDepthAligner

`scripts/mono_depth_aligner.py`：
- 加载 Depth Anything V2（Small，24.8M 参数，Apache-2.0），**仅推理，未在 D-01 微调**（§14.4）
- 对每帧输出稠密相对深度 d_mono（240×320，与 D-01 渲染分辨率一致）
- 度量对齐：用该帧**单帧稀疏 LiDAR 投影**有效像素作 anchor，最小二乘拟合 `d_metric = a·d_mono + b`
- 对齐前置 gate：anchor ≥200 有效 px 且 anchor depth std ≥0.5 m；不满足则该帧标「无结论」
- 输出 (H,W) float32，inf 表示无支撑（与 `_build_depth_dynamic_mask` 有效性语义一致）
- 不使用多帧积分器作校准参考（§14.3：避免 ghost 污染校准）

权重/源码获取（2026-09-01）：
- 权重：`checkpoints/depth_anything_v2_vits.pth`（99 MB），从 hf-mirror.com 下载（HF 官网不可达）
- 源码：`scripts/depth_anything_v2/`（dpt.py + dinov2.py + util/ + dinov2_layers/），
  从 GitHub raw 经 ghfast.top 镜像下载（github raw 直连不稳定）
- 验证：`DepthAnythingV2.load_state_dict` 成功（239 keys），`infer_image` 输出 240×320
  相对深度，端到端推理 OK

`scripts/test_mono_depth_aligner.py`（CPU 回归，exit 0 PASS）：
- LS 拟合恢复 a,b（20 组随机，误差 <1e-4）
- anchor 计数 gate（<200 → 无结论）
- anchor std gate（<0.5m → 无结论）
- 退化输入路径（全零 mono → 不崩溃）
- 完整对齐（gate 通过，metric map 逐像素校验）

## 3. C-Y2-b 集成

- `t3_extract_masks.py`：`--depth_source` 增加 `monocular`；mask 提取时用 mono 对齐深度
  替换 gate 的 depth 输入；back-projection / depth loss 保持原单帧 LiDAR 路径（§14.3 解耦要求）。
- `train_slam.py`：`--depth_source` 增加 `monocular` 分支（与 multiframe_integrated 同构）。

## 4. C-Y2-c E-Y2 前置检查（决定是否放行完整消融）

| 门槛 | 实测 | 判定 |
|---|---|---|
| mono 有效覆盖率 ≥ 90% | **100%**（15/15 帧，DA-V2 稠密） | ✅ 通过 |
| 对齐 anchor gate ≥ 80% pooled 帧 | **67%（10/15 帧）** | ❌ 未达 |

gate 失败帧（5 帧）：**kf150/170/190/210/220**——全部因**单帧稀疏 LiDAR anchor 不足**
（anchor 数 95–227，std 0.15–0.46 m < 0.5 m 或 count <200）。根因：这些帧的 LiDAR
投影本身覆盖稀疏/深度范围窄（单帧 ~1.1% 覆盖率的另一面），anchor 不足以约束 scale/offset。

按 §14.4：**gate 失败帧占比 33% ≥ 20%，整组结果标「无结论」，不硬出 P/R**。
（smoke 试跑 combined P=0.164/R=0.436 仅作信息性参考，非绑定正式结果，因 5 个 gate
失败帧的 depth channel 退化为近零导致 recall 被稀释。）

## 5. 门槛判定（§14.2）

| 门槛项 | 实测 | 判定 |
|---|---|---|
| E-Y2 前置（mono≥90% + anchor gate≥80%） | mono 100% ✅ / anchor gate 67% ❌ | **失败** |
| S3.2-Y2 recall ≥0.05 | 未跑（前置阻塞） | 不可判定 |
| S3.3-Y2 pooled precision ≥0.30 | 未跑（前置阻塞） | 不可判定 |

**阶段性结论（Coder 报告，Planner 裁定）：**
- **路径 Y-2 按字面失败线触发失败**：E-Y2 前置检查不满足（anchor gate 67% < 80%）。
- 失败原因明确且可检验：**单帧稀疏 LiDAR 度量 anchor 不足**。路径 Y-2 的校准设计（mono
  稠密 + 单帧 LiDAR 定尺度）依赖每帧 ≥200 个 anchor 且深度范围 ≥0.5m，但 D-01 中 5/15
  代表帧的 LiDAR 投影本身过稀/过浅，无法满足 gate。
- 这与 S3-Y1 的发现互为印证：多帧积分提升的是**覆盖率**，而路径 Y-2 需要的是**每帧的
  度量 anchor 密度**——两者是不同维度的稀疏性。单帧 LiDAR 在近景/深景分布不均时，
  即使 mono 稠密也无法完成可靠度量对齐。
- 不排除调低 gate（min_anchors<200 / std<0.5m）能放行部分帧，但这会降低对齐质量、
  引入 scale 漂移风险，且属于改变预注册 gate（需 Planner 重新预注册），Coder 不擅自执行。

## 6. 边界条件与残余风险

- 结论范围：D-01（kf150–299）持续移动物体；DA-V2 为 Small 版（Apache-2.0），未微调。
- mono 覆盖率 100% 是**稠密输出的有效比例**，不代表深度准确性；gate 失败帧未参与评估。
- 权重从 hf-mirror 下载、源码经 GitHub 镜像，均记录来源；`checkpoints/` 与
  `scripts/depth_anything_v2/` 已提交。
- 若 Planner 决定降低 gate 重试，需重新预注册 min_anchors / anchor_std_min 取值；
  threshold 扫描（quantile/abs_threshold）是独立预注册消融，不与本步混跑（§14.2 注）。
- T3-5（体素时序）按 §13.4/§14.3 顺序在 S3.3-Y2 通过前不执行。

## 7. 产物清单

```
checkpoints/depth_anything_v2_vits.pth            # DA-V2 Small 权重（hf-mirror）
scripts/depth_anything_v2/                        # DA-V2 源码（GitHub 镜像）
scripts/mono_depth_aligner.py                     # C-Y2-a
scripts/test_mono_depth_aligner.py                # C-Y2-a CPU 回归（PASS）
scripts/t3_extract_masks.py                       # C-Y2-b（--depth_source monocular）
scripts/t3_coverage_check_y2.py                   # C-Y2-c E-Y2 前置检查
output/stage3_eval_y2/coverage_check.json         # E-Y2 结果（anchor gate 67%）
docs/stage3/s3y2_experiment_log.md                # 本文件
```
