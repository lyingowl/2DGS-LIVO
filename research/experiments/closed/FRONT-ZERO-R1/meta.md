# FRONT-ZERO-R1 · closed

- 目标：`G10` + `G15`（零语义双向闭环路线 Round 2：零语义紧耦合鲁棒 ESIKF + 因果静态 2DGS 先验反哺，`0` 核心 SLAM 编辑）
- 预注册：[front_zero_r1_prereg.md](../../../../docs/graduation/front_zero_r1_prereg.md)
- Architect 落点：[front_zero_r1_landing.md](../../../../docs/arch/front_zero_r1_landing.md)
- 报告：[front_zero_r1_report.md](../../../../docs/graduation/front_zero_r1_report.md)
- 独立复核：[front_zero_r1_review.md](../../../../docs/graduation/front_zero_r1_review.md)
- 汇总数据：[summary.json](summary.json) · [summary_table.csv](summary_table.csv)
- 开启 / 结案时间（UTC）：2026-12-03 / 2026-12-04
- 资源约束：隔离编译副本 `output/graduation/front_zero_r1/ws`（`0` 核心 SLAM 编辑）；`Z1`/`Z2` 纯 CPU；`Z3` 因果 2DGS 实测峰显存 `103.61–137.63 MiB <= 6144 MiB`、`0` 因果违例、单函数 `<= 120` 行。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-03 | Preregistration & Architect landing (`Z0` parity + `Z1/Z2/Z3` across `4` sequences) | `planned` |
| 2 | 2026-12-03 | Isolated `zero_semantic.patch` build + `test_zero.py` (`4/4 OK`) + `Dynamic02/Z0_parity` (`14.1264` vs `14.1566`, `0.030 <= 0.05 cm`) | `passed` |
| 3 | 2026-12-03 | Stage 5A CPU (`8/8` `exit=0`): `Z1` passed Oxford `-0.46%` (`D01 -61.12%`, `D02 -55.06%` lev); `Z2` hit Oxford `+17.36% > +3.0%` guardrail (preserved as negative-guardrail ablation); amended `Z3` to run on `Z1` (`lio_r=false, map_p=false`) | `amended` |
| 4 | 2026-12-04 | Stage 5B `Z3` socket path fix (`/tmp/fzr1_*.sock`) + 60s ready wait (`1` earlier socket-timeout fail preserved); `4/4` GPU `Z3_2dgs_prior` complete (`exit=0`, `0` causal violations, `103.6–137.6 MiB`) | `exit 0` (`0` procs) |
| 5 | 2026-12-04 | Unified 10 Hz eval + Codex independent read-only review (`PASS WITH ERRATA`, 4 non-blocking errata) + closure & hygiene checks | `closed` |

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原复核裁定保留；`Z3` 由 `Z2` 改基至 `Z1` 属事后调整且 `Oxford` `120,896` 存在预算超限封锁与 `normals=0` 退化，不再引用 `Z3` 室外/Oxford 结论。
