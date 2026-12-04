# FRONT-ZERO-R2 · active

- 目标：`G10` + `G15`（零语义双向闭环 Round 3：Codex 4 项勘误修复 + 室外 `Dynamic03` 轻量化 LIO 长尾/宽松 NCC/2DGS 先验细化 + `Oxford` 护栏，结案后立即衔接 Option B）
- 预注册：[front_zero_r2_prereg.md](../../../../docs/graduation/front_zero_r2_prereg.md)
- Architect 落点：[front_zero_r2_landing.md](../../../../docs/arch/front_zero_r2_landing.md)
- 开启时间（UTC）：2026-12-04
- 资源约束：隔离工作副本 `output/graduation/front_zero_r2/ws`（`0` 核心 SLAM 编辑），独立 `roscore` 端口 `17355`，GPU 阶段 `<= 6144 MiB`、`causal_violations == 0`。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-04 | Preregistration & Architect landing (`ERRATA-Z1..Z4`, 13-run budget w/ indoor stop-rule) | `planned` |
| 2 | 2026-12-04 | Isolated `zero_semantic_r2.patch` build + `test_zero_r2.py` (`ALL_FRONT_ZERO_R2_TESTS_PASSED`, C++ + CUDA 2DGS + Oxford + IPC) | `passed` |
| 3 | 2026-12-04 | `Dynamic02/Z0_parity` (`14.1380` vs `A_raw 14.1566`, `abs_diff = 0.0187 <= 0.05 cm`) | `passed` |
