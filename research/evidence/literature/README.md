# Literature evidence index (`research/evidence/literature/`)

本目录供 `literature-reviewer` 存放文献核查笔记与基线可比性表。新笔记须严格区分：
**原文实测事实 / 作者主张 / 本团队解释 / 未核查未知项（unknown）**。

## 已有文献库入口

| 来源 | 内容 | 说明 |
|---|---|---|
| [`../../../dissertation/review/00_lineage_and_evolution_map.md`](../../../dissertation/review/00_lineage_and_evolution_map.md) | 领域脉络与演化图谱 | Ch.1–Ch.2 基础 |
| [`../../../dissertation/review/01_3dgs_and_surfel_representations.md`](../../../dissertation/review/01_3dgs_and_surfel_representations.md) | 3DGS / 2DGS / SuGaR / GOF 表征综述 | Ch.2.2 基础 |
| [`../../../dissertation/review/02_neural_and_gaussian_slam.md`](../../../dissertation/review/02_neural_and_gaussian_slam.md) | 神经与高斯 SLAM 系统 | Ch.2.3 基础 |
| [`../../../dissertation/review/03_lio_livo_multisensor_slam.md`](../../../dissertation/review/03_lio_livo_multisensor_slam.md) | LIO / LIVO 多传感器里程计 | Ch.2.1 基础 |
| [`../../../dissertation/review/04_lidar_guided_gaussian_slam.md`](../../../dissertation/review/04_lidar_guided_gaussian_slam.md) | 激光引导高斯建图（GS-LIVM, Gaussian-LIC 等） | Ch.2.4 基础 |
| [`../../../dissertation/review/05_dynamic_slam_and_antighosting.md`](../../../dissertation/review/05_dynamic_slam_and_antighosting.md) | 动态 SLAM 与抗鬼影 | Ch.2.5 基础 |
| [`../../../dissertation/review/06_thesis_introduction_synthesis.md`](../../../dissertation/review/06_thesis_introduction_synthesis.md) | 绪论综合 | Ch.1 基础 |
| [`../../../dissertation/review/references.bib`](../../../dissertation/review/references.bib) | 文献 BibTeX 总库 | 投稿前须核查更新 |
| [`../../../docs/research/research_notes.md`](../../../docs/research/research_notes.md) | 2026-10 早期文献笔记 | 历史笔记 |
| [`baseline_comparability_20261125.md`](baseline_comparability_20261125.md) | 四大外部基线可比性、查新边界、6 GB 可行性矩阵与 G13 数据集审计 | G9 / G13 / Ch.2 核查（2026-11-25） |

## 2026-11-22 讨论新增待核查项（投稿/冻结基线前必查）

依据 [`../../../dissertation/thesis_innovation_and_targets_20261122.md`](../../../dissertation/thesis_innovation_and_targets_20261122.md) §2 与 §6.4，在声称差异化创新或选定外部基线前须逐篇核查：

1. **多模态 LiDAR-GS 在线系统**：`GS-LIVM (ICCV 2025)`、`GS-LIVO (arXiv 2501.08672)`、`Gaussian-LIC` —— 核查代码/权重开源状态、输入传感器要求、是否在 6 GB 显存可运行，以及重要帧回放/几何自适应增密是否与本工作重合并明确差异点（稀疏非重复扫描 LiDAR + 类无关时空可信度 + 抗遗忘）。
2. **动态 Gaussian SLAM**：`WildGS-SLAM (CVPR 2025)` 等 —— 核查单目 vs LiDAR-Inertial-Visual 协议差异、静态掩膜生成方式与未知类别测试协议。
3. **M3DGR / 跨数据集协议**：核实 M3DGR 各动态/遮挡/光照序列及外部数据集（如 Oxford-Spires、自采未知类别测试集、TUM RGB-D/Bonn 仅作视觉检测机理对照）的传感器完整性与真值可用性。
