# Progress.md snapshot before PHASE1-DIAG closure (2026-11-23 UTC)

# 当前进度：OXF-FULL-B1-SUPP 结案 & 2026-11-23 论文结构与目标重整完成（0 GPU / 待批 Phase 1 诊断）

2026-11-23 UTC：已根据 [`dissertation/thesis_innovation_and_targets_20261122.md`](../../../dissertation/thesis_innovation_and_targets_20261122.md) 完成项目结构、目标树、主张账本与学位论文章节规划对齐（[DEC-047](../../decisions.md#dec-047-采纳2026-11-22硕士论文创新点与研究目标重构并同步项目结构)）。既有 `OXF-FULL-B1-SUPP` 与 `OXF-FULL-B1-R4` 裁定及所有历史数值完整保留。

## 最新已完成实验状态（OXF-FULL-B1-SUPP — closed / measured）

- **执行与资源**：纯 CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34 秒，未超 ≤20 分钟预算（消耗 27.8%）；0 GPU、0 ROS、0 重新训练、0 重新渲染。
- **原 R4 判定保持**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0（in23 13.963 dB）、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 裁定永久保持，离线结果单列为补充测量。
- **双 ROI 几何实测闭合**：
  - `360s_full_window`：F1@0.10m = **0.5699**，中位数精度 **0.0637 m**，完成度中位数 **0.1025 m**；
  - `140s_frozen`：F1@0.10m = **0.5981**（较历史 0.3587 大幅跃升 +0.2394），中位数精度 **0.0631 m**，完成度中位数 **0.0912 m**。
- **超时物理瓶颈**：cKDTree 双向查询净耗时 **320.80 秒**（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。
- **文书闭环**：[报告](../../../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [独立审查](../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect检查点](../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md) · [dossier](../../experiments/closed/OXF-FULL-B1-SUPP/meta.md)。

## 2026-11-23 结构与文档重整交付

- **A/B/C 主张账本**：[`research/claims/claim_ledger.md`](../../claims/claim_ledger.md)（已有实测 A-01…A-13 / 待验证假设 D·B·G 与条件数学性质 §4.1–§4.5 / 三赛道与四维三级候选目标）、[`research/evidence/literature/README.md`](../../evidence/literature/README.md)。
- **论文架构与章节待办**：[`dissertation/README.md`](../../../dissertation/README.md)、[`dissertation/thesis_innovation_and_targets_20261122.md`](../../../dissertation/thesis_innovation_and_targets_20261122.md)、重构版 [`dissertation/chapter_plan.md`](../../../dissertation/chapter_plan.md)（`Ch.1–Ch.8`）。
- **计划、目标树、命名与协议**：[`plan.md`](../../../plan.md#thesis-reframe)（`[THESIS-REFRAME]`、`[PHASE1-DIAG]` `DIAG-B/D/G`、`[PHASE2-CORE]`、`[PHASE3-BENCH]`）、[`research/goal_tree.md`](../../goal_tree.md)（`G14–G17`）、[`research/naming.md`](../../naming.md)、[`docs/metrics_protocol.md` §7](../../../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)、[`research/objective.md`](../../objective.md)。

无运行中后台进程，0 GPU。下一步待用户选择：
1. 审批 Phase 1 低侵入诊断步卡（优先 `DIAG-B`，其次 `DIAG-D`、`DIAG-G`）；
2. 或推进 Oxford `G8`（Seeds 2 & 3 挂机均值主表）；
3. 或基于 `claim_ledger.md` 开展 `Ch.1–Ch.3` 写作与 §2 外部文献可比性核查。

[重整前状态及此前索引](progress_oxf_full_b1_supp_before_reframe_20261123.md)。
