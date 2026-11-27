# Archive of Progress.md before CRED-D1 & DENS-G1 close (2026-11-24 UTC)

> 2026-11-24 UTC：从 [progress.md](../../../progress.md) 迁出上一轮 `SCHED-B1` 进展正文，保持 [progress.md](../../../progress.md) 聚焦最新进展。

# 当前进度：Phase 2 Round 1（模块 B `SCHED-B1`）结案（0 GPU / 0 核心源码改动）

2026-11-23 UTC：继 Phase 1 诊断包（`DIAG-B/G/D`，[DEC-048](../../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案)）之后，完成 Phase 2 Round 1（模块 B `SCHED-B1` / `G14`）纯 CPU 独立实现、单元测试与 Oxford/D01 5 臂离线轨迹消融，并经独立只读 `research` 子代理 `REV-SCHED-B1` 审查结案（[DEC-049](../../decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)）：**0 GPU、0 ROS master、`code_metrics.py` 确认全部核心 SLAM 源码 0 改动**。

## 最新已完成实验状态（`SCHED-B1` — `closed / measured (CPU)`）

- **`SCHED-B1` (`G14`, 15.468 s CPU 消融 + 6/6 单测)**：[报告](../../../docs/graduation/sched_b1_report.md) · [复核](../../../docs/graduation/sched_b1_review.md) · [Architect检查点](../../../docs/arch/sched_b1_checkpoint.md) · [实现](../../../utils/sched_budget.py) · [dossier](../../experiments/closed/SCHED-B1/meta.md)
  - **独立隔离**：[utils/sched_budget.py](../../../utils/sched_budget.py)（0 CUDA/ROS、AST 最长函数 `82 <= 150` 行）未修改任何核心 SLAM 文件；`ForgettingAwareReplayPool(mode="legacy_b5")` 与 `RepresentativeReplayPool` 及 `model/history_replay_summary.json` 位级对齐（Oxford `216/32/72/112`、`32/32`；D01 `50/32/7/11`、`32/32`）。
  - **固定预算抗饿死与回放轮转**：在相同总步数下（Oxford `9,657` / D01 `4,462`），`A4_SchedB1_ForgettingIS` 将 Oxford 拒绝入池 `112 -> 1`、离窗零回放率 **`52.31% -> 2.31%`**（`211/216` 覆盖）、D01 零回放率 **`22.00% -> 0.00%`**（`50/50`）、滑窗末帧最少更新 **`2 -> 6`（`100% >= 6`）**、留出空间 `tail_gap` 中位降 **`-41.7%`**（Oxford `452.0 -> 263.5`，`A5`: `191.5` `-57.6%`）与 **`-73.0%`**（D01 `135.0 -> 36.5`）；调度步开销 `mean 155.19 / P95 176.44 us`，单测 IS 方差降 `-65.6%`，`A5` 在 `w_model` 上投影 `2,996`（Oxford `31.02%`）/ `976`（D01 `21.87%`）冲突步。
  - **真实边界**：`surrogate_model` 中的 PSNR/$\hat\Delta_{\mathrm{forget}}$（含 `A5` `0.55x` 代理系数）属离线校准代理；真实 2DGS GPU 渲染 PSNR 与 $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 仍为 `not_measured`（待 `SCHED-B2`）。

[SCHED-B1 结案前状态（PHASE1-DIAG）及此前索引](progress_before_sched_b1_close_20261123.md)。
