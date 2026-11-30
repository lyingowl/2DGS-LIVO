# 独立审查索引（Review）

> 本文件仅保留最新一轮独立审查结论及历史归档索引；更早详细审查记录位于 `research/archive/legacy/`（详见下方索引及 [更早历史](../../../research/archive/legacy/review_history.md)）。

## 最新一轮审查：Phase A `REV-CRED-D3` & `REV-DENS-G3`（Freeze Gate F1）

- **审查对象**：Phase A Task `A0`（`b0_r2_measured` TLS 回填）、`CRED-D3`（`bd_r2`, `bdg_r2`）与 `DENS-G3`（`bg_r2`, `bdg_r2`）（Oxford `360 s @ 1.0x`, `seed=1`, RTX 3060 6 GB 仿真 + 9 臂 360 s TLS 汇总）
- **审查结论**：
  - **`REV-CRED-D3`**：**`ACCEPT WITH ERRATA`** | **Freeze Gate F1: `PASS — FREEZE`**（[完整审查](../../../docs/graduation/cred_d3_review.md)）
  - **`REV-DENS-G3`**：**`ACCEPT WITH ERRATA`** | **Freeze Gate F1: `CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`**（[完整审查](../../../docs/graduation/dens_g3_review.md)）
  - **关联决策**：[DEC-056](../../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)
- **核心核查**：
  1. **代码健康与 Pre-GPU 门禁（`#82` PASS）**：`train_slam.py=7474`（净缩 `-29` 行）、`training()=3072`（`0` 增量）、`flags=256`（`0` 新增 `CRED-D3` flag，`+2` `[DENS-G3, experimental]` 旧默认 flag）、核心文件与冻结仓库 `0` 改动、AST `<= 123 <= 150`、5 套纯 CPU 单测全 PASS、`0` 泄漏/`0` OOM/`0` 硬停/`0` 豁免。
  2. **`REV-CRED-D3`**：`D-E1..D-E3` 全部闭环（`bd_r2 P95=16.15 ms`, `bdg_r2 P95=17.41 ms <= 20 ms`, `248` 行 10 列 CSV，`bd_r2` 全划分超越 `B3a` 且 `ledger_closed=True`）；冷启动 `bd_r2_attempt1_rc124` 原样披露；记录 2 项非阻塞勘误 `D3-E1`（`bd_r2` $\Delta_{\mathrm{forget}}$ P90 `+2.943 dB` 未达 `< +2.5 dB` 线）与 `D3-E2`（Oxford `~1.45 s` 步长致 `dt_prev_ms=500 ms` 截断与 `odom_desawtooth=0/0`），并完成 `q_mean` 分母对齐（timed `n=243` `0.4436/0.4449` vs all `n=248` `0.4548/0.4561`）。
  3. **`REV-DENS-G3`**：核验 Task `A0` `b0_r2_measured` 位级复现（`in23=14.723990 dB`, TLS `chamfer 0.5718 m / F1 0.5401`，闭环 `G-E1`）、`bg_r2` 全面帕累托支配 `bg`（`N=593,098`, `all128 +0.516 dB`, TLS `acc -10.41% / chamfer -8.25%`）与 `bdg_r2`（`ledger_closed=True`, `acc -15.02%`, `P95=17.41 ms`）；记录 5 项非阻塞勘误 `G3-E1..G3-E5` 及冻结条件 `(C1)` 如实披露 Oxford 折中与 `(C2)` Stage 2 `15–30 Hz` 下核验 `q_mean` 相对 `tau_static_densify=0.65` 与上限利用率。
  4. **目标边界**：`G15 / G16 / G17` 均维持 `open` 待 Stage 2 M3DGR D01/D02 与 Track B 实测。

## 历史审查归档索引

| 归档范围 | 归档文件 |
|---|---|
| `PHASE-A`（`CRED-D3 / DENS-G3`）结案前（`PHASE2-DBG`） | [archive](../../../research/archive/legacy/review_before_phase_a_close_20261126.md) |
| `PHASE2-DBG`（`CRED-D2 / DENS-G2 / BDG`）结案前（`SCHED-B2-R3`） | [archive](../../../research/archive/legacy/review_before_phase2_dbg_close_20261126.md) |
| `SCHED-B2-R3` 结案前（`SCHED-B2-R2` 单因素消融） | [archive](../../../research/archive/legacy/review_before_sched_b2_r3_close_20261126.md) |
| `SCHED-B2-R2` 结案前（`SCHED-B2` Stage 1 & 并行 4 线） | [archive](../../../research/archive/legacy/review_before_sched_b2_r2_close_20261126.md) |
| `SCHED-B2` 结案前（`CRED-D1 & DENS-G1`） | [archive](../../../research/archive/legacy/review_before_sched_b2_close_20261126.md) |
| `CRED-D1 & DENS-G1` 结案前（`SCHED-B1`） | [archive](../../../research/archive/legacy/review_before_cred_d1_dens_g1_close_20261124.md) |
| `SCHED-B1` 结案前（`PHASE1-DIAG`） | [archive](../../../research/archive/legacy/review_before_sched_b1_close_20261123.md) |
| `PHASE1-DIAG` 结案前（`OXF-FULL-B1-SUPP`） | [archive](../../../research/archive/legacy/review_before_phase1_diag_close_20261123.md) |
| `OXF-FULL-B1-SUPP` 及此前 | [archive](../../../research/archive/legacy/review_oxf_full_b1_supp_before_close_20261123.md) |
| `OXF-FULL-B1-HOST` 及此前索引 | [archive](../../../research/archive/legacy/review_before_oxf_full_b1_host_close_20261120.md) |
| OXF-FULL-B1及此前索引 | [archive](../../../research/archive/legacy/review_oxf_b1_cpu_fix_before_close_20261119.md) |
| FIX及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b1_before_close_20261119.md) |
| OXF-RAM-OBS及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_fix_before_close_20261119.md) |
| OXF-RAM及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_obs_before_close_20261118.md) |
| R1及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_before_close_20261118.md) |
| B0预检停及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b0_r1_before_close_20261118.md) |
| OXF-HOLE及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b0_before_close_20261118.md) |
| OXF-GATE/DOMAIN及结案前索引 | [archive](../../../research/archive/legacy/review_oxf_hole_before_close_20261118.md) |
| OXF-ENTRY及结案前索引 | [archive](../../../research/archive/legacy/review_oxf_cpu_before_close_20261117.md) |
