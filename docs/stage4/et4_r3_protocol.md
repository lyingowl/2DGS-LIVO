# E-T4-R3 协议（阶段 4 完整重测第二轮：combined seed + surf_depth + ordered 5 s TTL）

**日期**：2026-09-09
**来源**：plan.md §9.5 Planner 裁决（对 E-T4-R2 判"协议前提失效 → 无结论"，重新预注册本变体）
**预注册状态**：本文档先于任何推理/实验提交 git；参数与判定线冻结后不得因结果调整
**替代**：本协议替代 `docs/stage4/et4_r2_protocol.md`；E-T4-R2 的两处前提错误在 §2 逐条勘误

---

## 0. E-T4-R2 前提勘误（Planner 承认的协议错误）

| E-T4-R2 协议原文 | 事实（review.md §AM 复核） | 本协议修正 |
|---|---|---|
| "深度 = LiDAR 稀疏，与原 E-T4 相同 ✓" | 原 E-T4 `t4_run_voxel_accumulation.py:109` 使用**渲染 `surf_depth`**（kf150 seed=40,522）；E-T4-R2 实用 run_003 keyframes `lidar_depth`（mean 91 seeds/帧，约 1/440） | 深度改为 **surf_depth**（与原 E-T4 同源），保持"唯一变量 = 种子来源 + 时序模式" |
| "half-life=5 映射到 DynamicVoxelMap" | `train_slam.py:371-460` 的 ordered 模式只做 **5 s 观测保留窗口 + 过期删除**（TTL），无按半衰期的置信度/命中权重指数衰减 | 全文改称 **"5 s TTL / 新鲜度窗口"**；不得在计划或论文中写作已验证"半衰期衰减" |
| "与原 E-T4 差异仅 seed" | 原 E-T4 亦为 **ordered=False**（`voxel_stats.json`: `ordered: false`） | 本协议明确同时改变两件事：seed 与 ordered 模式；因此设 **两臂** 以拆分归因（§2） |
| "深度提取自 `S3_D01_train/point_cloud/iteration_1000/*.npz`" | 该目录只有 `point_cloud.ply` | 深度由渲染在线产生（同 E-T4/E-A1 的 `render()` 路径），不再引用不存在的文件 |

E-T4-R2 字面结果（P=0/R=0，197 cells，high_hit=0）永久保留为**"稀疏 LiDAR 通道在 0.1 m/min_hits=3 下种子不足，不可用"**这一工程结论；**不作为 H1 判定**。

---

## 1. 假设

**H1（核心，原 plan §6 矩阵问题 4）**：在 E-A1 combined seed（2D P=0.654）之上，ordered 5 s TTL 时序累积能滤除跨帧不稳定的静态误报，使 voxel P **不低于** E-A1 unordered 同 seed 的 0.161，且不损失 recall。
**H2**：ordered 时序门控在离线顺序 replay 下不会因时间戳处理而系统性丢弃有效观测（E-T4-R2 已证 0 乱序，视为已满足，只作记录）。

**为什么本轮有统计功效**：surf_depth 为稠密渲染深度（每个 mask 像素都能反投影），预计 seed 规模与原 E-T4 同量级（~10^4/帧），远超 min_hits=3 累积所需。

---

## 2. 冻结方法（两臂，唯一变量 = ordered 模式）

| 项 | 臂 A（对照） | 臂 B（实验） |
|---|---|---|
| Seed | E-A1 combined_d5（`output/ea1/yolo_masks/combined_d5/kf*.png`，150 帧，只读复用） | 同 |
| 反投影深度 | **surf_depth**：`S3_D01_train` iter1000 模型 + `render()`（`pipe.depth_ratio=0.0`，与 E-T4/E-A1 同） | 同 |
| 反投影函数 | `train_slam._dynamic_mask_to_world_points(mask, surf_depth, cam)`（与 E-T4 同） | 同 |
| voxel_size / min_hits / min_observation_dt | 0.1 m / 3 / 0.01 s | 同 |
| **ordered** | **False**（复现 E-T4/E-A1 离线诊断口径） | **True** |
| max_age_sec | 1.0（unordered 下不生效，与 E-A1 同值） | **5.0（TTL 窗口）** |
| min_observation_span_sec | 0.0 | 0.01 |
| confirmed 快照 | `confirmed(last_ts)`（全窗末帧，与 E-T4/E-A1 同） | 同；**另加**逐评估帧快照（§2.1） |
| 评估 | `scripts/t4_eval_voxel_pr.py`，15 帧标注（9 dyn + 6 sta） | 同 |

**臂 A 的作用**：把"seed 换成 combined + 深度换成 surf_depth"的效应与"ordered 时序"分离。臂 A 与 E-A1（LRRU dense, unordered）的差只在深度来源；臂 B 与臂 A 的差只在 ordered。

### 2.1 ordered 模式的评估快照（新增，必须实现）

`t4_eval_voxel_pr.py` 把**单一最终快照**投影到全部 15 帧。unordered 下这与"全窗累积"语义一致；但 ordered+TTL 下，末帧快照只含最后 5 s 内被确认的体素，投到 kf150 等早期帧上必然近零 recall，会把 TTL 的正常行为误判为失败。因此臂 B 增加：
- 在每个评估帧 kf∈{150,160,…,290} 处理完毕后，调用 `confirmed(ts_kf)` 保存快照 `voxel_map_et4_r3_B_kf{kf}.pkl`；
- 评估时逐帧用**该帧对应快照**投影（新脚本 `scripts/et4_r3_eval_voxel_pr_perframe.py`，仅改变加载逻辑，投影/匹配函数原样复用 `t4_eval_voxel_pr.py`）；
- 同时也报告"末帧单快照"口径，用于与臂 A/E-A1 直接对齐。**判定线以逐帧快照口径为准**。

---

## 3. 冻结判定线

对照基线：E-A1 voxel（combined seed + LRRU dense + unordered）P=0.161 / R=0.935 / static FP=86198 px（voxel 口径，`voxel_pr_ea1.json`）。

**通过（H1 成立）**：臂 B（逐帧快照口径）满足 **P ≥ 0.161 且 R ≥ 0.80**，且 static 帧 voxel FP ≤ 臂 A 的 static FP。
**中间状态**：0.15 ≤ P < 0.161 且 R ≥ 0.80，或 P ≥ 0.161 但 0.70 ≤ R < 0.80。由 Planner 裁定。
**失败（H1 证伪）**：P < 0.15，或 R < 0.70，或 static FP > 臂 A。
**无结论（前提失效）**：臂 A 或臂 B 任一臂 high_hit 体素数 < 1000，或臂 A 的 P 与 E-A1 相差 > 0.05（说明 surf_depth 与 LRRU dense 反投影差异过大，seed 同源假设不成立）→ 不判 H1，交 Planner。

**失败预案**：阶段 4 记为否定证据（限定口径：D-01、离线顺序 replay、5 s TTL、无衰减权重），论文矩阵"时序体素"记为否，转阶段 5（GS 保护策略以 E-A1 2D combined mask 为输入，不依赖体素）。**不得**再以 min_hits/TTL 网格作为补救，除非另行预注册。

---

## 4. 产物

```
output/et4_r3/A_unordered/{voxel_map.pkl, voxel_stats.json, voxel_pr.json}
output/et4_r3/B_ordered/{voxel_map_last.pkl, snapshots/voxel_map_kf{150..290}.pkl,
     voxel_stats.json, voxel_pr_last.json, voxel_pr_perframe.json}
output/et4_r3/et4_r3_summary.json          （由脚本生成，见 §5）
docs/stage4/et4_r3_protocol.md     （本文件）
docs/stage4/et4_r3_experiment_log.md       （运行后）
```

---

## 5. 脚本与工程约束（回应 review.md §AM）

- `scripts/et4_r3_run_voxel.py --arm {A,B}`：以 `scripts/ea1_run_voxel.py` 为模板（已含 render + combined mask 加载），仅将 `dense_np` 替换为 `out['surf_depth']`，并按臂设置 DynamicVoxelMap 参数；臂 B 增加 §2.1 快照。
- `scripts/et4_r3_eval_voxel_pr_perframe.py`：逐帧快照评估，复用 `t4_eval_voxel_pr.project_voxels_to_frame / rasterize_labelme / metrics`。
- `scripts/et4_r3_summarize.py`：**只读**汇总 stats/PR JSON → `et4_r3_summary.json`，并打印判定线对照；不得手工编辑汇总文件。
- docstring 不得声称"CPU 可执行"：本轮需 CUDA 渲染。
- 记录统一精确值（seed_points 逐帧求和、覆盖率），不使用"约 1.1%"类近似值作为可复算基准。
- static FP 参考值统一为 **E-A1 voxel 口径 86198 px**；2D 口径 3886 px 不得混用（E-T4-R2 日志曾误写 3586）。

---

## 6. 边界

- 继承 E-A1 全部边界（D-01 单片、kf150-299 同窗、单 seed 零样本 YOLO、静止人语义边界、多传感器辅助渲染）。
- surf_depth 为**渲染深度**，来自被评估的同一 GS 模型；动态物体处的渲染深度本身可能是 ghost 深度，这是 E-T4 原口径的固有限制，须在报告中注明。
- ordered=True 在离线顺序 replay 下与在线 ROS 的差异：replay 为严格单调、无丢帧；在线时延/乱序未覆盖。
- 5 s TTL 不等于半衰期衰减；本轮不验证任何衰减权重机制。
- 不外推：暂静后复动、跨数据集、在线实时性。

---

## 7. 执行计划（timebox 2 天）

- Day 1：实现三脚本；跑臂 A；核对臂 A 与 E-A1 的 P 差（前提检查，§3 无结论条款）。
- Day 2：跑臂 B（含 15 个快照）；两口径评估；汇总；填写 `et4_r3_experiment_log.md` 与 §0 模板；不写 `paper_evidence.md`（Planner 裁定后登记）。

---

## 8. §0 执行反馈模板

```text
步骤/阶段：E-T4-R3（阶段 4 方案 B 第二轮；plan §9.5）
代码修改：scripts/et4_r3_run_voxel.py / et4_r3_eval_voxel_pr_perframe.py / et4_r3_summarize.py
实验命令与输入：
  conda run -n gs_env python -B scripts/et4_r3_run_voxel.py --arm A
  conda run -n gs_env python -B scripts/et4_r3_run_voxel.py --arm B
  conda run -n gs_env python -B scripts/t4_eval_voxel_pr.py --voxel_map output/et4_r3/A_unordered/voxel_map.pkl --out output/et4_r3/A_unordered/voxel_pr.json
  conda run -n gs_env python -B scripts/t4_eval_voxel_pr.py --voxel_map output/et4_r3/B_ordered/voxel_map_last.pkl --out output/et4_r3/B_ordered/voxel_pr_last.json
  conda run -n gs_env python -B scripts/et4_r3_eval_voxel_pr_perframe.py --snapshots output/et4_r3/B_ordered/snapshots --out output/et4_r3/B_ordered/voxel_pr_perframe.json
  conda run -n gs_env python -B scripts/et4_r3_summarize.py
产物路径：§4
实际结果（含失败样本）：[臂 A P/R/high_hit；臂 B 两口径 P/R/high_hit；static FP；seed_points 精确和]
验收门槛：通过 / 中间 / 失败 / 无结论（§3）
边界条件与剩余风险：§6
阶段性结论：
建议下一步：
论文证据更新：无（Planner 裁定后登记）
```
