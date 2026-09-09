# E-T4-R3 实验日志（阶段 4 完整重测第二轮）

**日期**：2026-09-09
**协议**：`docs/stage4/et4_r3_protocol.md`（预注册提交 `1ce4ca6`；替代 E-T4-R2，后者判"协议前提失效→无结论"）
**状态**：执行完成。**按预注册判定线：通过（H1 成立）**——臂 B（ordered 5 s TTL，逐帧快照口径）
P=0.1835 ≥0.161 且 R=0.8780 ≥0.80 且 static FP=58,255 ≤ 臂 A 148,516；无结论条款未触发。

## 1. 执行记录（timebox 2 天，当日完成）

| 步 | 命令 | 产出 |
|----|------|------|
| 前提检查 | 臂 A `et4_r3_run_voxel.py --arm A` → `t4_eval_voxel_pr.py` | P=0.1506（\|Δ−E-A1\|=0.0107≤0.05 ✓），high_hit=39,423 ≥1000 ✓ → **不触发无结论条款，进入 H1 判定** |
| 实验 | 臂 B `--arm B`（15 帧快照） | seed 同（精确和 1,382,616 点/臂），TTL 下 cells=1,724，快照均值 confirmed 4,784.7 |
| 评估 | `voxel_pr_perframe.py`（判定口径） | **P=0.1835 / R=0.8780 / static FP=58,255** |
| 参考 | `voxel_pr_last.py`（末帧单快照） | P=0.000/R=0.000（**预期**：末帧快照只含最后 5 s 确认体素，投到旧帧必然零召回——协议 §2.1 已预警，此口径不得用于判定） |

复现：`conda run -n gs_env python -B scripts/et4_r3_summarize.py`（只读汇总，`et4_r3_summary.json`）。

## 2. 结果表（判定线与参考）

| 口径 | P | R | static FP (px) | high_hit | seed 点（精确和） |
|------|-----|-----|--------|------|------|
| 臂 A（surf_depth, unordered） | 0.1506 | 0.9967 | 148,516 | 39,423（末帧） | 1,382,616 |
| **臂 B（surf_depth, ordered 5 s TTL）逐帧快照（判定）** | **0.1835** | **0.8780** | **58,255** | 均值 4,784.7（15 快照；末帧 546） | 1,382,616 |
| 臂 B 末帧单快照（参考，不可判定） | 0.0000 | 0.0000 | 3,677 | 546 | 同 |
| E-A1 参考（LRRU dense, unordered） | 0.1613 | 0.9353 | 86,198 | 21,402 | – |

逐帧（臂 B）：kf150=0 确认体素（时序窗口起点，min_hits=3 无法在单帧内达成——预期行为），
kf160/170/180/190：R 0.76--1.00、P 0.19--0.34；**kf210/220/230 快照 95/0/0**（该段时间
移动目标缺席场景/暂停，TTL 5 s 令无持续命中的候选全部过期——静态帧 P=R=0、FP≈0）；
kf240--270：R 0.78--0.99；kf280/290 为 static：R=P=0（无参考）。

## 3. 判定线对照（协议 §3 冻结值）

| 条款 | 值 | 实测 | 结果 |
|------|-----|------|------|
| 无结论：任一臂 high_hit<1000 | A=39,423 / B(均值)=4,784.7 | ≥1000 | ✗ 未触发 |
| 无结论：\|P_A−P_E-A1\|>0.05 | 0.0107 | ≤0.05 | ✗ 未触发 |
| 通过：P≥0.161 ∧ R≥0.80 ∧ staticFP_B≤FP_A | 0.1835 / 0.8780 / 58,255≤148,516 | 三项 ✓ | **通过** |

## 4. 归因与机制解读（H1 成立）

1. **5 s TTL 确实滤除了跨帧不稳定的静态误报**：臂 B 相对臂 A（同 seed/同深度，唯一变量
   ordered/TTL）：P **+0.033**（0.151→0.184，过 0.161 线）、static FP **−61%**（148,516→58,255）、
   confirmed cells 由 104,791→1,724（TTL 修剪掉 98.4% 未持续命中的候选）。这与 H1 预测一致。
2. **R 代价可控**：0.997→0.878（−0.119），触发值 ≥0.80 通过线内；召回损失集中在
   kf150（起点窗口效应）与 kf210-230（该时间段目标缺席——属正确行为而非漏检）与
   kf240 附近（混合重影/静止人干扰，P=0.014 该帧仍低）。
3. **与 E-A1/LRRU dense 的关系**：臂 A 的 P=0.151 略低于 E-A1 的 0.161（surf_depth 含
   ghost 深度 + 反投影误差大），说明 depth 数据源对 voxel 上限有影响；但 ordered TTL
   在 surf_depth 上仍把 P 从 0.151 提到 0.184——**时序机制收益独立于深度来源成立**。
4. 0 次乱序丢弃；时间戳单调（承接 E-T4-R2 校验）。

## 5. 边界（协议 §6 + 新增观测）

- 5 s TTL 是**观测窗口/新鲜度**机制，**不等于半衰期指数衰减**（协议勘误，全文如此表述）；
- surf_depth 为渲染深度（动态物体处可能是 ghost 深度），臂 A P 略低于 E-A1 的对比已量化；
- 逐帧快照口径针对离线顺序 replay 优化；在线 ROS 时延/乱序未覆盖；
- D-01 单片、kf150-299 同窗（多传感器辅助渲染口径）、单 seed 零样本 YOLO、静止人语义边界；
- kf150 起点、kf210-230 目标缺席段的"快照近零"属 TTL 正确行为，但会拉低 pooled R
  ——论文引用时需声明 pooled 口径含这些边界段。
- static FP 参考值：臂 A 148,516 px（voxel 口径）；E-A1 86,198 px（`voxel_pr_ea1.json`，
  未采用 2D 口径 3,886）。

## 6. 计划后续（协议 §3 失败预案不适用；§9.5 通过路径）

- 阶段 4「时序体素抑制静态误报」在 combined seed + surf_depth + ordered 5 s TTL 下**成立**；
- 转阶段 5（GS 保护策略）按计划进行（可由 Planner 激活；体素地图/逐帧快照产物可用作
  动态 mask 输入）；
- 论文矩阵"时序体素"可记为**肯定证据（限定口径）**，由 Planner 登记。
- 不自行追加 min_hits/TTL 敏感性网格（另需预注册）。

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：E-T4-R3（阶段 4 方案 B 第二轮；plan §9.5；协议 docs/stage4/et4_r3_protocol.md）
代码修改：
  - scripts/et4_r3_run_voxel.py（--arm A/B；surf_depth 反投影；A=unordered/max_age1/span0；
    B=ordered/max_age5/span0.01 + 15 个评估帧快照 confirmed(ts_kf)）
  - scripts/et4_r3_eval_voxel_pr_perframe.py（逐帧快照评估；project_voxels_to_frame 等复用
    scripts/t4_eval_voxel_pr.py 原函数，不重复实现）
  - scripts/et4_r3_summarize.py（只读汇总→et4_r3_summary.json，按 §3 判定条款输出 verdict）
实验命令与输入：§1（命令全文见协议 §8）；输入 output/ea1/yolo_masks/combined_d5（150 帧只读）
  + S3_D01_train iter1000 render surf_depth + output/stage3_annotation/frames（15 帧）；
  gs_env + CUDA（render 必需，本脚本不可声称 CPU 可执行）
产物路径：output/et4_r3/（A_unordered/{voxel_map,voxel_stats,voxel_pr}.*，
  B_ordered/{voxel_map_last,voxel_stats}.*, B_ordered/snapshots/voxel_map_kf{150..290}.pkl(15),
  B_ordered/voxel_pr_last.json, B_ordered/voxel_pr_perframe.json, et4_r3_summary.json）
实际结果（含失败样本）：150/150×2 臂渲染成功，无 OOM/NaN/中断；seed 精确和 1,382,616/臂；
  臂 A：P=0.1506 R=0.9967 staticFP=148,516 high_hit=39,423；
  臂 B（判定）：P=0.1835 R=0.8780 staticFP=58,255 快照均值 4,784.7；末帧单快照口径 P=R=0（预期，不作判定）。
验收门槛：通过（P≥0.161 ✓ R≥0.80 ✓ staticFP_B≤FP_A ✓；无结论条款均未触发）
边界条件与剩余风险：§5
阶段性结论：ordered 5 s TTL 时序累积在 combined seed + surf_depth 上确实验证了 H1：
  P +0.033、静态 FP −61%（滤除跨帧不稳定候选），R 损失 0.12（受窗口起点/目标缺席段影响，
  仍 ≥0.80）；"时序体素抑制静态误报"机制成立（限定：5 s TTL 窗口而非半衰期衰减）。
建议下一步：Planner 登记阶段 4=通过（限定口径）；按计划激活阶段 5（GS 保护策略，
  E-A1 combined 2D mask + E-T4-R3 体素产物可作为输入）；如需"衰减权重"语义需另行预注册实验。
论文证据更新：无（Coder 不登记；Planner 裁定后可写入，口径限定见 §5/§7）。
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 协议 | `docs/stage4/et4_r3_protocol.md`（`1ce4ca6`；含 R2 勘误） |
| 脚本 | `ae70b6f` 后本轮小修（快照仅 B、summarize 口径、CUDA tensor） |
| E-A1 参考 | `output/ea1/voxel_pr_ea1.json`（P=0.1613/R=0.9353/staticFP=86198/high_hit=21402） |
| 原 E-T4 | `output/stage4_voxel/`（P=0.092/R=0.9999；surf_depth；ordered=False——R2 勘误依据） |
