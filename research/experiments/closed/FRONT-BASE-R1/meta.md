# FRONT-BASE-R1 · closed

- 目标：`G10`（零语义双向闭环 Round 1：多序列 `FAST-LIVO2` 定位基线与零语义残差摸底，0 核心 SLAM 修改，0 GPU）
- 预注册：[front_base_r1_prereg.md](../../../../docs/graduation/front_base_r1_prereg.md)
- Architect 落点：[front_base_r1_landing.md](../../../../docs/arch/front_base_r1_landing.md)
- 报告：[front_base_r1_report.md](../../../../docs/graduation/front_base_r1_report.md)
- 独立复核：[front_base_r1_review.md](../../../../docs/graduation/front_base_r1_review.md)
- 汇总数据：[summary.json](summary.json) · [summary_table.csv](summary_table.csv)
- 开启 / 结案时间（UTC）：2026-12-03 / 2026-12-03
- 资源约束：纯 CPU 隔离回放（`output/graduation/front_base_r1/ws`），0 GPU，0 核心 SLAM 编辑，单函数最长 `70 <= 120` 行。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-03 | Preregistration & Architect landing (`18` arms across `4` sequences) | `planned` |
| 2 | 2026-12-03 | Isolated `diag.patch` build + M3DGR 15/15 arms (`exit=0`); Oxford `A_raw`/`C_th150` `540s` `exit=124`, `B_lio` `exit=0` | `partial` |
| 3 | 2026-12-03 | Oxford `A_raw` & `C_th150` rerun with `900s` timeout (`exit=0`); all `18/18` arms complete | `exit 0` (`0` procs) |
| 4 | 2026-12-03 | `test_base.py` (`5/5 OK`), `Dynamic02` parity `<= 0.008 cm <= 0.05`, cross-lever & residual evaluation | `closed` |

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原结案记录保留；本轮结案时外部独立审查因 429 缺席且 M3DGR CAD 物理杆臂未核验，作后续引用须附该边界说明。
