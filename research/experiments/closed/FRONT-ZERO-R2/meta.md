# FRONT-ZERO-R2 · closed

- 目标：`G10` + `G15`（零语义双向闭环 Round 3：Codex 4 项勘误修复 + 室外 `Dynamic03` 轻量化 LIO 长尾/宽松 NCC/2DGS 先验细化 + `Oxford` 护栏，结案后立即衔接 Option B）
- 预注册：[front_zero_r2_prereg.md](../../../../docs/graduation/front_zero_r2_prereg.md)
- Architect 落点：[front_zero_r2_landing.md](../../../../docs/arch/front_zero_r2_landing.md)
- 报告：[front_zero_r2_report.md](../../../../docs/graduation/front_zero_r2_report.md)
- 独立复核：[front_zero_r2_review.md](../../../../docs/graduation/front_zero_r2_review.md)
- 汇总数据：[summary.json](summary.json) · [summary_table.csv](summary_table.csv)
- 开启 / 结案时间（UTC）：2026-12-04 / 2026-12-04
- 资源约束：隔离工作副本 `output/graduation/front_zero_r2/ws`（`0` 核心 SLAM 编辑），独立 `roscore` 端口 `17355`，GPU 阶段实测峰显存 `105.64–137.63 MiB <= 6144 MiB`、`causal_violations == 0`、`0` 残留进程。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-04 | Preregistration & Architect landing (`ERRATA-Z1..Z4`, 13-run budget w/ indoor stop-rule) | `planned` |
| 2 | 2026-12-04 | Isolated `zero_semantic_r2.patch` build + `test_zero_r2.py` (`ALL_FRONT_ZERO_R2_TESTS_PASSED`, compiled C++ + CUDA 2DGS + Oxford + IPC) | `passed` |
| 3 | 2026-12-04 | `Dynamic02/Z0_parity` (`14.1380` vs `A_raw 14.1566`, `abs_diff = 0.0187 <= 0.05 cm`) | `passed` |
| 4 | 2026-12-04 | Stage 1 CPU outdoor (`6/6` `exit=0`): `D03 R2_ncc25=17.4617`, `R2_lio_tail=17.3724`, `R2_lio_tail_mprot=17.3052`; `Oxford R2_ncc25=3.5632 (-0.94% PASS)` while `R2_lio_tail (+7.42%)` & `R2_lio_tail_mprot (+6.89%)` failed `<=+3%` guardrail -> **`no CPU winner`**, base reverted to `R2_z1_fix` (`ncc=0.5`) | `no_cpu_winner` |
| 5 | 2026-12-04 | Indoor stop-rule (`2/2` `R2_z1_fix` `exit=0`): `Dynamic01 lev=0.5986 cm <= 0.6464` (`-60.98%`), `Dynamic02 lev=0.5985 cm <= 0.6495` (`-55.13%`) | `passed` |
| 6 | 2026-12-04 | Stage 2 GPU `R2_gs_relaxed` (`4/4` `exit=0`, `0` causal violations, `105.6–137.6 MiB`): `D01 lev=0.6005 (-60.86%)`, `D02 lev=0.5976 (-55.20%)`, `D03=17.4387 (-0.55%, lio_c_alpha=0.66%)`, `Oxford=3.5573 (-1.10% PASS, 0 false vetoes)` | `exit 0` (`0` procs) |
| 7 | 2026-12-04 | Unified 10 Hz eval + Codex independent read-only review + closure ledgers & local commit -> handoff to Option B (`BACKEND-ZERO-R1`) | `closed` |

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原复核裁定保留；`D03` 71.3% 死尾与 `Oxford` 0 命中测于 `>120k` 裁剪失效/封锁与 `normals=0` 水平盘面退化及缺少 `R2_z1_fix` 对照条件下，不代表室外 2DGS 天花板或先验零误剔；`ERRATA-R2-1` UB 仍未修复。
