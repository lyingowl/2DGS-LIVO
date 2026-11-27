# Archive of Progress.md before SCHED-B2 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [progress.md](../../../progress.md) 迁出 `SCHED-B2` 结案前状态正文，保持 [progress.md](../../../progress.md) 聚焦最新轮次进展。

# 当前进度：三大纯 CPU 模块 §4 硬化清零（`7/7` 单测通过）与 `SCHED-B2` 就绪待批（0 GPU / 0 核心改动）

2026-11-24 UTC：继 Phase 1（`DIAG-B/G/D`，[DEC-048](../../../research/decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案)）与 Phase 2 全部三大独立模块纯 CPU Round（`SCHED-B1` [DEC-049](../../../research/decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案) / `CRED-D1` [DEC-050](../../../research/decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案) / `DENS-G1` [DEC-051](../../../research/decisions.md#dec-051-phase-2-round-3-模块-g-纯-cpu-自适应增密模块与基准dens-g1独立审查结案)）结案之后，已完成全套 **GPU 接线前纯 CPU 工程硬化** 与 **`SCHED-B2` 立项建档**，并在 `protocol.md` §2a 放行门处就绪待批：**0 GPU、0 ROS master、`code_metrics.py` 确认全部核心 SLAM 源码 0 改动（`flags = 241`）**。

## 最新完成工作（选项一首步就绪，0 核心修改）

- **三大独立 `utils/` 模块 §4 硬化清零与回归验证（纯 CPU `7/7` PASS）**：
  - [utils/sched_budget.py](../../../utils/sched_budget.py) + [test_sched_b1.py](../../../scripts/tests/test_sched_b1.py)（AST 最长函数 `82 <= 150`, **`7/7` PASS**）：消除 `project_historical_gradient` 冗余 `+ float(eps)` 并对齐 `float32` 返回张量后遥测；补齐 `ForgettingAwareReplayPool.size()/uids()` 与 `ThreeTierBudgetScheduler` `RLock`；`select_next` 完整透传 `pool` 超参。
  - [utils/cred_dynamic.py](../../../utils/cred_dynamic.py) + [cred_d1_test.py](../../../scripts/cred_d1_test.py)（AST 最长函数 `106 <= 150`, **`7/7` PASS**）：将 `DynamicCredibilityEstimator._get_cache` 与 `process_frame` 内 `_prev_w2c`/时序融合纳入可重入 `RLock`；补齐可选语义先验与非恒等位姿重投影时空变换并发测试。
  - [utils/dens_adaptive.py](../../../utils/dens_adaptive.py) + [dens_g1_test.py](../../../scripts/dens_g1_test.py)（AST 最长函数 `72 <= 150`, **`7/7` PASS**）：`estimate_local_geometry_knn` 新增 `n == 1` 安全兜底；`DelayedFusionBuffer.step` 新增单帧同体素去重与锁内 `buffer_size`；`select_curvature_aware_merge_candidates` 支持 `align_normal_signs=True`；`OcclusionReleaseTracker` 新增像素 `remap_xy` 迁徙与 `update_by_ids` 持久化面元/体素 ID 跟踪。
- **`SCHED-B2`（Priority #1 / `G14` 模块 B GPU 阶段 1）治理件冻结待批**：
  - [sched_b2_landing.md](../../../docs/arch/sched_b2_landing.md)（Architect 落位方案：`utils/sched_slam_adapter.py` + `5` 个 `[SCHED-B2, experimental]` 参数 + `train_slam.py` `<= +20` 行 CLI 豁免且 `training()` 净缩减、`scene/__init__.py` 0 修改）
  - [sched_b2_prereg.md](../../../docs/graduation/sched_b2_prereg.md)（Oxford `360 s` 本地回放 `Arm B0 baseline_b5` vs `Arm B1 sched_b2_a4` 配对实验，`<= 25 min` GPU + CPU 位级等价前门；本地 `20261119T_oxf_ram_fix/replay` 与 `official_cam0_split.json` 已实测可读）
  - [SCHED-B2 dossier](../../../research/experiments/closed/SCHED-B2/meta.md)（`planned`，待用户授权核心接线与 GPU 运行）。

## Phase 2 纯 CPU 已结案底座（`DEC-049..DEC-051`）

- **`SCHED-B1` (`G14`, 15.468 s CPU)**：[report](../../../docs/graduation/sched_b1_report.md) · [review](../../../docs/graduation/sched_b1_review.md) —— `A4` 将 Oxford 离窗零回放 `52.31%->2.31%`（D01 `22.00%->0.00%`）、窗尾最少更新 `2->6`、步开销 P95 `176.44 us`。
- **`CRED-D1` (`G15`, 14.987 s CPU)**：[report](../../../docs/graduation/cred_d1_report.md) · [review](../../../docs/graduation/cred_d1_review.md) —— `C2` 降静态 $\chi^2_{95}$ 误报 `-36.44%`、`C4` 稀疏 `AUROC 0.7231 / Rec@FPR5 0.2771`、`C5` 单线程 CPU `14.01 / P95 15.44 ms`（独审 `13.72 / 15.16 ms <= 20 ms`）。
- **`DENS-G1` (`G16`, 47.893 s CPU)**：[report](../../../docs/graduation/dens_g1_report.md) · [review](../../../docs/graduation/dens_g1_review.md) —— `G2` 消融 `k16 e>0.05m -> 0.00%`、等总数 `G3/G5` 降 Oxford $E_{\mathrm{bound}}$ `-12.09%`（D01 `-9.14%`）、`G4` 滤除 `100%` 出视域与 `1,624->0` 动态锥触发。

---

历史索引：[CRED-D1 & DENS-G1 结案前状态（SCHED-B1）](../../../research/archive/legacy/progress_before_cred_d1_dens_g1_close_20261124.md) · [SCHED-B1 结案前状态（PHASE1-DIAG）](../../../research/archive/legacy/progress_before_sched_b1_close_20261123.md)。
