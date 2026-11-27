# Archive of Review.md before SCHED-B1 close (2026-11-23 UTC)

> 2026-11-23 UTC：从 [review.md](../../../review.md) 迁出上一轮 `PHASE1-DIAG` 摘要，保持 [review.md](../../../review.md) 仅承载最近一轮（`SCHED-B1`）结论 + 归档索引。

## 上一轮摘要（PHASE1-DIAG 纯 CPU 诊断包：DIAG-B / DIAG-G / DIAG-D）

三张 Phase 1 低侵入纯 CPU 诊断卡经 AGY 独立只读 `research` 子代理逐卡审计后全部 **`closed / measured`**（[DEC-048](../../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案)）：**0 GPU 训练、0 ROS master、`code_metrics.py` 确认全部核心 SLAM 源码 0 修改**。

- **`REV-DIAG-B` (`G14`, 会话 `3d8c36a3-7342-4dd4-bb15-6b11396474e3`) — `ACCEPT WITH ERRATA`（勘误已闭环）**：[review](../../../docs/graduation/diag_b_review.md) · [report](../../../docs/graduation/diag_b_report.md)。验证 `0.902 s` CPU 全分母 `<1e-12` 闭合：Oxford 216 离窗关键帧 51.9% 零后续回放、`out105` `-2.663 dB / 100 s`、池保留中位较淘汰高 `+1.559/+2.777 dB`，D01 `P3` 三种子均呈现中段（10–60 s）下探 `16.21–16.53 dB`。
- **`REV-DIAG-G` (`G16`, 会话 `35e80c56-0ef7-4483-a53e-7cad4d7f9944`) — `ACCEPT WITH ERRATA`（6 项勘误已闭环）**：[review](../../../docs/graduation/diag_g_review.md) · [report](../../../docs/graduation/diag_g_report.md)。验证 `15.645 s` CPU 解耦固定半径检查：Oxford `R=0.60m` 密度–曲率斜率 `0.304215`（不足目标 `2/3` 一半）、Q3 密度下跌、27.53% `e_geom>0.05m`、1.353M opacity prune 损耗，D01 动态锥 `aniso>4` 翻倍（11.35% vs 5.93%）及 11,607 未投影延展幽灵面元。
- **`REV-DIAG-D` (`G15`, 会话 `4a309ea0-2948-4890-a80b-3bc61b77465a`) — `ACCEPT WITH ERRATA`（3+1 项勘误/注记已闭环）**：[review](../../../docs/graduation/diag_d_review.md) · [report](../../../docs/graduation/diag_d_report.md)。独立有限差分与协方差验证解析 $J_d$ 与 $D^2$ 精度（`<1e-4`），证实零框泄漏、84/84 MD5 闭环、`/aft_mapped_to_init` 双分支 `d2` 去锯齿（16.79→4.77 mm）、稀疏/Voronoi AUROC `0.6917/0.7167` 与 `0.6980/0.7344`、`fast_preset` CPU P95 `19.20 ms`（`<= 20 ms` 达标），并明确 `dt>=60ms` 跳帧与 `Arm2b` 互补需求。
