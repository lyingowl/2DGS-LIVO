# B2-R8 独立复核

日期：2026-10-29。审查者：Haiku 5.5 独立 Reviewer。范围：只复核 R8 三类表、缺失确认状态的排除依据与 task.patch；未重审 R6/R7 通过项；未启动 ROS/GPU/bag 回放，未新增日志；未修改算法、参数、raw、标签、plan.md 或 Coder 报告。

## 裁定

**通过。** 28 格“从未确认”、2 格“确认且已清理”的分类可复算；15 个缺接收端 cell 记录的 confirmed 状态，其排除依据由实现保证，不是仅凭已收样本的经验最大值。

## 分类复核

| 集合 | 格数 | ①从未确认 | ②确认但没收到/跳过 | ③确认且已清理 | unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| 28 个未命中 ON 格 | 28 | 28 | 0 | 0 | 0 |
| 30 个 ON 终图格（含 2 参照） | 30 | 28 | 0 | 2 | 0 |

独立脚本 `review_evidence/independent_check.py` 以 Coder 的 30 格清单为输入，其余从 R6 原始日志重算，逐格分类与 Coder 表无差异。

- ③ `(34,0,16)`：confirmed 事件 seq 294，main 删除 3 点，同事件删除。
- ③ `(41,2,22)`：confirmed 事件 seq 358、360，main 删除 11 点，seq 358 为最短删除事件。
- ② 为 0：412 个 skipped 均 `n_cells=0`，无 confirmed 被跳过；所有 371 个已收 confirmed 均有 `status_executed`。

## “从未确认”的完整性基础

1. **处理帧完整**：`counters.processed`、node_frames 的 frame 记录均为 589，与 node_summary 一致。592 个 reject 全部是 `rgb_layout_excluded`，发生在 core 之前，不产生 confirmed。
2. **对外口径**：只取 `status_recv` 中 `status_state=confirmed` 且带 cells 的事件。warm-up 的 119 帧对外均为 unknown、无 cell；其中 93 帧 `warmup_core_counts.n_confirmed_cells>0`，属于内部被抑制计数，不计入对外 confirmed，不影响 28 格结论。
3. **已收 confirmed 的格与点**：`cleanup_cells` 即同一帧 core 的 `confirmed_cells`，非 confirmed 状态不带 cell。已收 371 个状态上，每个发布格与本帧 confirmed_points 的最小 Chebyshev 距离：0 格 4230、1 格 7、无更大偏差（独立复算）。
4. **15 个缺失 confirmed 状态的界，实现保证**：
   - `dynamic_cloud_core.cpp` 中 confirmed cell 只由 `occ_points` 的键产生，而 `occ_points[key]` 包含所有映射到该格的当前点；输出的 confirmed_points 遍历同一批 `kv.second`，因此每个 confirmed cell 至少含一个当前点，且点列表覆盖所有 confirmed 格。
   - 截断不可能：逐帧 `n_confirmed_points` 与列表长度 386/386 一致；最大 54 点 < 40000 缓冲，最大 42 格 < 20000 缓冲。
   - 格偏差 ≤1 的来源：格用 double 的 `floor(x/0.1)`，日志为 float32 后 4 位小数舍入，扰动约 1e-4 m，远小于 0.1 m 格宽，只能造成边界处差 1 格。这是结构性界，不是经验最大值。
   - 变换影响可忽略：alignment 旋转偏差 2.8e-6 rad，平移 1.0e-5 m。
   - 距离余量：15 个缺失状态（raw 与 moved 两种格）到 28 个目标格的最近 Chebyshev 距离为 14，远大于 1 格界。因此这 28 格不可能由缺失状态确认。

结论：28 格的“从未确认”有可靠依据，不需要改为 unknown。

## 需注意的表述（不影响分类）

- Coder 报告把 15 个缺失事件称为“真实的确认接收缺口”。日志层面只能确认 cleanup 侧未记录这些事件，接收丢失与日志丢失的原因未定。建议改为“cleanup 日志未记录”。这不影响分类，可不阻断。

## task.patch 检查

- 仅含 3 个文件：`scripts/tm_b2_r8_classify.py`（新增）、`docs/stage6/tmr_preflight/b2_r8_report.md`（新增）、`docs/paper_evidence.md`（追加第 16 节）。
- `docs/paper_evidence.md` 的 hunk `@@ -282,3 +282,13 @@` 对应开工基线 `baseline/paper_evidence.md`（284 行，sha256 与 manifest 一致），无既有 dirty 改动混入。
- plan.md、review.md、D5 源码、submodules 与其他未跟踪报告不属于 task.patch，符合 manifest 说明。

## 收口

总体按“工程链路打通、收益未证实”收口。R8 只支持本 bag、30 s、单一固定 181 格区域内，28 格在本 run 中未得到对外 confirmed 覆盖。不宣称全局静态安全、稳定地图收益，或清理链路必然无缺陷。

## 证据

- `output/s6/tmr_preflight/b2_r8_review/review_evidence/independent_check.py`
- `output/s6/tmr_preflight/b2_r8_review/review_evidence/independent_check.log`
- `output/s6/tmr_preflight/b2_r8_review/review_evidence/independent_check.json`
- Coder 产物：`output/s6/tmr_preflight/b2_r8/classification_table.csv`、`per_cell_classification.csv`、`missing_confirmed_events.csv`
