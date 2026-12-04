# 独立审查记录 — FRONT-ZERO-R2

- **审查方式**：独立只读 Codex CLI 审查（`codex_ask`，`effort="low"`，核验 `git status/diff`、`scripts/front_zero_r2/*`、`research/experiments/closed/FRONT-ZERO-R2/summary_table.csv` 与 `docs/graduation/front_zero_r2_{prereg,report}.md`），配合已完成的编译 C++ 真实库与 Python/CUDA 单元测试（`ALL_FRONT_ZERO_R2_TESTS_PASSED`）。
- **审查结论**：**`PASS WITH ERRATA`**（零核心 SLAM 文件改动；零语义先验；`Oxford` LIO 长尾负结果及 `no CPU winner` 回退决策与 `summary_table.csv` 完全一致）。

## 核验要点

1. **隔离边界与零语义**：`train_slam.py`、`scene/*`、`ros_bridge.py`、`replay_bridge.py`、`output/stage_sota/gs_a6/source/repo` 均 **0 Git 可见改动**；`scripts/front_zero_r2/*.py` AST 最长函数分别 `51 / 47 / 68 <= 120` 行，全程无 HOG/LR-ASPP/YOLO 或任何语义标签。
2. **`ERRATA-Z1..Z4` 修复验证**：
   - `Z1` 仅在准入检查全部通过后才驱逐第 30 帧旧观测；`Z2` 每次迭代归零权重占比、仅保留更新后 `state_` 匹配点残差保护与 2DGS 否决点；`Z3` 绑定并清空 `(zero_gs_Rcw, zero_gs_Pcw)`；`Z4` 强制有限值与 `(0.3, 25.0] m` 深度上限及 `d_min - p_c.z() > gap`。
3. **数值对齐**：`Oxford R2_lio_tail (+7.42%)` 与 `R2_lio_tail_mprot (+6.89%)` 明确超 `<= +3.0% (3.7049 cm)` 护栏、`R2_ncc25` 未胜 `R1_Z1`、以及 `R2_gs_relaxed` 4 序列 `causal_violations = 0` 与报告一致。

## 非阻断勘误（已于报告修正口径 / 后续记录）

1. **`ERRATA-R2-1`（`vio.cpp` 边框与 NaN MSE 边界）**：`updateVisualMapPoints` 将投影坐标转 `int` 前未先判 `std::isfinite`，且若 `warp_patch` 缺失或出现 NaN `final_mse` 可能绕过 MSE 拒绝阈值（已记为边界，不影响常规收敛轨迹）。
2. **`ERRATA-R2-2`（单测覆盖边界）**：`test_cpp_predicates.cpp` 中紧协方差算例未单独区分「更新前 vs 更新后跨 `0.15 m` 阈值」且直接构造状态验证 `queryPriorConflict3D` 与 `updateVisualMapPoints` 逻辑；端口 `zeroQueryPrior()` 与 `retrieveFromVisualSparseMap()` 的集成回归由 13 组实跑与 `Z0_parity (0.0187 cm)` 验证。
3. **`ERRATA-R2-3`（漏斗中间列导出与报告措辞，已在报告修正）**：`summary_table.csv` 仅导出终态 `lio_funnel_gap` / `vio_funnel_gap`，漏斗中间层（如 `29,839 / 4,512,261 = 0.66%`）存放在 `summary.json` 的 `zero_diag.funnel`，且衡量的是通过中心像素有效深度+`alpha >= 0.65` 的查询点占比，而非整图覆盖率；`Oxford` LIO 长尾退化主要体现在 `Z` 轴误差由 `1.0951` 升至 `1.5391–1.5660 cm`，植被/屋檐物理成因表述为推测（均已在 [front_zero_r2_report.md](front_zero_r2_report.md) 明确标注）。
