# E-T4-R2 实验日志（阶段 4 完整重测，方案 B）

**日期**：2026-09-06
**协议**：`docs/stage4/et4_r2_protocol.md`（预注册提交 `01124d7`）
**状态**：执行完成。**按字面判定线 = 失败（voxel P=0/R=0）**；**但结果无统计功效可归因
于种子匮乏（非时序机制）**——协议先验事实"与原 E-T4 深度来源相同"在核对中被证伪
（原 E-T4 实测为渲染深度 surf_depth，非 LiDAR 稀疏）。**归因与是否接受失败线由
Planner 裁定**（详见 §4）。

## 1. 执行记录

| 阶段 | 命令 | 结果 |
|------|------|------|
| Day1 准备 | `scripts/et4_r2_prepare_data.py` | 150/150 掩码复制；稀疏深度提取；avg_cov=0.0098（0--0.0234）；**ts 完全单调（0 对逆序）** |
| Day2 体素 | `scripts/et4_r2_run_voxel.py` | total cells=197，**high_hit(≥3 次观测)=0**；dropped_out_of_order=0，invalid_ts=0 |
| Day3 评估 | `scripts/t4_eval_voxel_pr.py` | **P=0.000，R=0.000**（15 帧 pooled；dyn-only 同 0）；static FP=0 |

参数实际值（与协议一致）：voxel=0.1m，min_hits=3，max_age_sec=5.0，span=0.01，ordered=True；
seed=combined_d5（E-A1），深度=run_003 keyframes `lidar_depth`（稀疏）。

## 2. 结果明细

- **种子点总数**：150 帧计 13,661 点（mean 91.1/帧，max 501/帧，95 帧非零，55 帧为 0）
  —— 语义∩残差 mask（每帧 ~2-20k px）与 1.1% 稀疏 LiDAR 覆盖的交叠极小。
- 体素命中直方（hit_count_histogram，total=197）：绝大多数命中 1--2 次；任何时刻 5 s 窗口内
  累计 hit≥3 的细胞为 0 个（中间过程帧计数：frame125 时可见高 hitters≈520，但至
  frame150（尾窗）降至 84，最终 confirmed(last_ts) 按 5 s 新鲜度门槛=0——半衰期机制
  在稀疏种子下把全部候选清空）。
- 时间戳：0 个逆序（ordered=True 没有因 replay 乱序丢弃 → 兼容性检查点 §8.1 通过）。

## 3. 判定线对照（协议 §3 冻结值）

| 线 | 值 | 实测 | 结论 |
|----|-----|------|------|
| 通过 | P≥0.161 ∧ R≥0.8 | P=0.000 | ✗ |
| 中间 | 0.15≤P<0.161 或 R 0.7--0.8 | P=0.000 | ✗ |
| 失败 | **P<0.15 ∨ R<0.7 ∨ static FP 显著>3586** | P<0.15 ✓ R<0.7 ✓ | **字面失败** |

## 4. 归因与关键勘误（需 Planner 裁定，勿直接接受"时序失效"结论）

**协议先验勘误（执行中发现）**：et4_r2_protocol.md §2 写"深度=LiDAR 稀疏（与原 E-T4 差异：✓ 相同）"，
但核对原 E-T4 产物（`output/stage4_voxel/voxel_stats.json`：kf150 seed_points=40,522）
与源码（`t4_run_voxel_accumulation.py:109` 使用 **surf_depth** 渲染深度），原 E-T4
**并非稀疏 LiDAR**。两者种子规模差 ≈**440×**（40,522 vs 91）：
- E-T4-R2（稀疏）的 P=0 是"种子饥饿"的直接结果（1.1% 覆盖 ∩ mask → 197 细胞 → 0 个 ≥3 命中的确认体素），
  **不具有检验 H1（时序滤除静态误报）的统计功效**；
- 在零确认体素下，既不能说"时序机制有效"，也不能说"时序机制失效"——H1 未被有效测试。

**归类建议（供 Planner）**：
1. **按字面失败线判定**（P<0.15，协议文字执行）→ 触发 §9.17 失败预案（阶段4=否定证据、论文
   矩阵"时序体素"=否、转阶段5）——但该判定将建立在"种子饥饿"而非"时序失效"之上，
   与预案归因（时序机制抑制 ghost 不成立）不匹配；
2. **判"协议前提失效 → 无结论"**：保留字面数值，标注"E-T4-R2 与协议 §2 深度来源事实
   不符（原 E-T4=Rendered surf_depth）"，需要 Planner 决定是否重授权"surf_depth 变体"
   （combined seed + surf_depth 渲染深度 + ordered + half-life=5——这才是"原口径
   +更优种子"的功率测试，预计 seed 规模与 E-T4 同量级 ~4 万/帧）；
3. **接受为"稀疏深度变体"否定证据**：记"combined+Lidar稀疏+order 时序=零确认体素，
   稀疏通道不可用"作为结论项，但不作为 H1 判定。

**其余检查点**：
- §8.2 seed 质量传递：combined P=0.654 未传递至 voxel（0.001 voxel——根因种子密度）；
- §8.3 static FP=0（因为无体素，无信息量）；
- §8.4 high_hit=0 vs E-A1 21402 —— 无体素不可比。

## 5. §0 执行反馈（固定模板）

```text
步骤/阶段：E-T4-R2（阶段 4 方案 B 完整重测；plan §9.17 裁决方案B）
代码修改：
  - scripts/et4_r2_prepare_data.py（新：E-A1 combined_d5 复制 + keyframes lidar_depth 稀疏
    深度提取 + 覆盖率/时间戳单调性校验；含"协议文本指 S3...npz 实为 keyframes lidar_depth"澄清）
  - scripts/et4_r2_run_voxel.py（新：ordered=True + max_age=5.0/span=0.01 体素累积 +
    drop/确认统计）
  - 复用 scripts/t4_eval_voxel_pr.py（无修改）
实验命令与输入：§1；输入 output/ea1/yolo_masks/combined_d5（150）+ keyframes lidar_depth
  + stage3_annotation 15 帧；gs_env；GPU 重启后正常
产物路径：output/et4_r2/{combined_masks_d5/, lidar_sparse_depth/, et4_r2_data_preparation_report.json,
  voxel_map_et4_r2.pkl, voxel_et4_r2_stats.json, voxel_pr_et4_r2.json}
实际结果（含失败样本）：150/150；total cells=197；high_hit=0；voxel P=0.000 R=0.000；
  seed_points mean=91.1 max=501（0 深度帧 55 个）；0 乱序拒绝；无 OOM/NaN。
验收门槛：失败（字面 P<0.15 且 R<0.7）；【但】归因=种子饥饿（1.1% 稀疏 ∩ combined mask），
  H1 未被有效检验——协议“与原 E-T4 深度来源相同”勘误（原 E-T4=surf_depth 渲染深度，
  seed 40,522/帧，≈440×）。
边界条件与剩余风险：稀疏深度通道（0.98% avg cov）在任何以 0.1m 体素的 min_hits=3 机制下
  种子不足；half-life=5+ordered 只在“有足够种子”时才有意义；协议无 surf_depth 变体预注册，
  不得未经 Planner 重授权加跑。
阶段性结论：(1) 字面 E-T4-R2=失败（结论边界：稀疏深度通道不可用）；(2) H1（时序滤除静态
  误报）在该运行中未获有效检验（统计功效为 0）；(3) 需要 Planner 在§4 的三类建议中裁决
  （接受失败 / 无结论 / 重新授权 surf_depth 版本）。
建议下一步：Planner 裁定后：(a) 若授权 surf_depth 变体（combined seed + surf_depth +
  ordered half-life≥5，min_hits 或须 3——与 E-T4 同配置），预计种子 ~4 万/帧，可真正测试 H1；
  (b) 若接受失败字面判定：阶段4 记否定证据（限定口径为稀疏深度），转阶段 5；
  (c) 不排除中间方案：half-life 5s 在动态物体持续高速移动下若也存活率低，**另需
  min_hits/span 敏感性**——但这属于新参数面，需另行预注册。
论文证据更新：无（Planner 裁定前不写入；“时序体素=否”若登记必须限定为稀疏深度口径）。
```

## 6. 可溯源

| 项 | 值 |
|----|----|
| 协议 | `docs/stage4/et4_r2_protocol.md`（`01124d7`）|
| 脚本 | §5（本次提交）|
| 原 E-T4 勘误依据 | `output/stage4_voxel/voxel_stats.json`（seed_points=40522 @kf150）、`scripts/t4_run_voxel_accumulation.py:109`（surf_depth）|
| E-A1 对照 | voxel P=0.161/R=0.935（unordered + LRRU dense）|
