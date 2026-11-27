# Archive of Progress.md before SCHED-B1 close (2026-11-23 UTC)

> 2026-11-23 UTC：从 [progress.md](../../../progress.md) 迁出上一轮 `PHASE1-DIAG` 进展正文，保持 [progress.md](../../../progress.md) 聚焦最新一轮（`SCHED-B1`）。

# 当前进度：Phase 1 纯 CPU 诊断包（DIAG-B / DIAG-G / DIAG-D）全部结案（0 GPU / 0 核心源码改动）

2026-11-23 UTC：用户批准方案 A，在 **0 GPU 训练、0 ROS master、`code_metrics.py` 确认全部核心 SLAM 源码 0 改动** 约束下，顺序执行并独立审查结案 Phase 1 全部三项低侵入只读诊断（[DEC-048](../../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案)）。

## 最新已完成实验状态（PHASE1-DIAG — `DIAG-B / DIAG-G / DIAG-D` closed / measured）

- **`DIAG-B` (`G14`, 0.902 s CPU)**：[报告](../../../docs/graduation/diag_b_report.md) · [复核](../../../docs/graduation/diag_b_review.md) · [Architect检查点](../../../docs/arch/diag_b_checkpoint.md) · [dossier](../../experiments/closed/DIAG-B/meta.md)
  - Oxford（248 帧 / 9,657 步）：仅 32 留窗内（最少仅 `1` 次更新），216 离窗帧中 `51.9%`（112）零后续回放；`out105` 遗忘斜率 **-2.663 dB / 100 s**（`r=-0.361`），回放池保留帧中位较已淘汰高 **+1.559 dB**（`all128`）/**+2.777 dB**（`out105`）；D01 `P3` 三种子均呈现近段领先远段 `+1.48..+1.84 dB` 且中段（10–60 s）下探 `16.21–16.53 dB`。
- **`DIAG-G` (`G16`, 15.645 s CPU)**：[报告](../../../docs/graduation/diag_g_report.md) · [复核](../../../docs/graduation/diag_g_review.md) · [Architect检查点](../../../docs/arch/diag_g_checkpoint.md) · [dossier](../../experiments/closed/DIAG-G/meta.md)
  - Oxford 解耦固定半径 `R=0.60 m` 实测密度–曲率对数斜率仅 **0.304215**（不足目标 `2/3` 一半），高曲率 Q3 密度下跌（`80.46 vs 85.77 /m^2`）且全人群 `k=16` 下 `e_geom>0.05 m` 达 `27.53%`，累计 `1.54M` extend clamp、`20.54M` step clamp、`1.353M` opacity prune 及 `98.30%` merge size 拒收；D01 `dyn_cone_ge3_hits` 极端各向异性率 `>4` 翻倍（`11.35% vs 5.93%`）、密度减半（`628.9 vs 1,221.8 /m^2`），且 `11,607`（`3.80%`）视场外面元滞留初始尺度与低透明度（`<0.1` 占 `87.62%`）。
- **`DIAG-D` (`G15`, 提取 3.778 s + 评测 144.25 s CPU)**：[报告](../../../docs/graduation/diag_d_report.md) · [复核](../../../docs/graduation/diag_d_review.md) · [Architect检查点](../../../docs/arch/diag_d_checkpoint.md) · [dossier](../../experiments/closed/DIAG-D/meta.md)
  - 冻结 D02 `84` 准入关键帧（`42 ready + 42 ready_empty`）：揭露并消除 FAST-LIVO2 `/aft_mapped_to_init` 双分支 `<=25 ms` 锯齿（`d2`: `16.79 -> 4.77 mm`），使静态流残差降至 `0.7280 px`（稀疏）/`0.8696 px`（密实），`Arm3`（零语义先验）将全局/动态帧内 AUROC 从 `0.6134/0.5998` 升至 **0.6917/0.7167**（稀疏）与 **0.6980/0.7344**（Voronoi 全图），`fast_preset`（`w=11, it=2`）CPU 耗时 **P95 = 19.20 ms**（≤ 20 ms 达标，稀疏 AUROC `0.6811`）；识别出 `dt>=60 ms` 跳帧拖尾与 `Arm2b` 光度互补（`rec@fpr5 = 19.86%`）。

[Phase 1 诊断结案前状态及此前索引](progress_before_phase1_diag_close_20261123.md)。
