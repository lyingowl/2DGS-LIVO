# Archive of Review.md before CRED-D1 & DENS-G1 close (2026-11-24 UTC)

> 2026-11-24 UTC：从 [review.md](../../../review.md) 迁出上一轮 `SCHED-B1` 摘要，保持 [review.md](../../../review.md) 仅承载最近一轮结论 + 归档索引。

## 上一轮摘要（Phase 2 Round 1: SCHED-B1 — 模块 B 纯 CPU 调度器与 5 臂轨迹消融）

`SCHED-B1`（`G14` Module B）经 AGY 独立只读 `research` 子代理 **`REV-SCHED-B1`**（`6f75cca0-4947-432a-bd1f-5a1b97522cc9`）全面审计并裁定 **`ACCEPT WITH ERRATA`**（0 阻塞缺陷，4 项非阻塞勘误 / `SCHED-B2` 接线前清零项全部闭环，[DEC-049](../../decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)）：[review](../../../docs/graduation/sched_b1_review.md) · [report](../../../docs/graduation/sched_b1_report.md) · [checkpoint](../../../docs/arch/sched_b1_checkpoint.md) · [dossier](../../experiments/closed/SCHED-B1/meta.md)。

- **隔离与代码健康**：`code_metrics.py` 与 `git status` 确认 `train_slam.py` 等全部核心 SLAM 源码 **0 修改**（`0` GPU、`0` ROS）；[utils/sched_budget.py](../../../utils/sched_budget.py) 0 CUDA/ROS 依赖、AST 最长函数 `82 <= 150` 行。
- **单测与数值核对**：`6/6` 单测 PASS（IS 方差 `-65.6%`：`0.06807 -> 0.02342`，非冲突梯度投影 `<g', g_h> >= 0`，窗尾 `min_updates=7`）；`legacy_b5` 与 `RepresentativeReplayPool` 及 `model/history_replay_summary.json` 跨全部淘汰事件 `184/184`（Oxford）与 `18/18`（D01）位级对齐，`A4` 将 Oxford 拒绝入池 `112->1`、离窗零回放率 `52.31%->2.31%`（`211/216`）、D01 `22.00%->0.00%`（`50/50`）、滑窗末帧最少更新 `2->6`（`100% >=6`）、留出空间 `tail_gap` 降 `-41.7%`（`A5`: `-57.6%`）与 `-73.0%`，调度步开销 P95 `176.44 us`；`A5` `0.55x` 代理衰减系数、梯度投影去 `+ float(eps)` 及 `ThreeTierBudgetScheduler` 线程锁已明确披露/入账，真实 2DGS GPU 指标仍为 `not_measured`（待 `SCHED-B2`）。
