# 独立审查索引（Review）

> 本文件仅保留最新一轮独立审查结论及历史归档索引；更早详细审查记录位于 `research/archive/legacy/`（详见下方索引及 [更早历史](../../../research/archive/legacy/review_history.md)）。

## 最新一轮审查：`REV-DENS-G2` & `REV-CRED-D2`（+ Pre-GPU Gate & `lit-audit`）

- **审查对象**：Phase 2 DBG 多模块试点（`g1`, `bg`, `bd`, `bdg` on Oxford `360 s @ 1.0x`, `seed=1`, RTX 3060 6 GB 仿真 + 纯 CPU 360 s TLS 表面几何）及 `lit-audit` `Ch.2` / `references.bib` 清理
- **审查结论**：**`REV-DENS-G2` `ACCEPT WITH ERRATA`**（[完整审查](../../../docs/graduation/dens_g2_review.md)）、**`REV-CRED-D2` `ACCEPT WITH ERRATA`**（[完整审查](../../../docs/graduation/cred_d2_review.md)）、**Pre-GPU Gate `[gate PASS]`**、**`lit-audit` `[audit PASS]`**（[DEC-055](../../../research/decisions.md#dec-055-phase-2-dbg-多模块-gpu-试点cred-d2--dens-g2--bdg与-ch2-文献清理结案)）
- **核心核查**：
  1. **代码健康与零泄漏**：独立重跑 `code_metrics.py` 与全部 CPU 单测确认 `train_slam.py=7503`、`training()=3072`（净缩 `-37`）、`flags=254`（`6` `[CRED-D2, experimental]` + `6` `[DENS-G2, experimental]` 默认关闭）、`ros_bridge.py=1325 (+6)`、`scene/__init__.py=2210 (+9`，锁外 `not is_test_frame`)、`scene/gaussian_model.py=1515 (_merge=158)`、冻结 `A6`/`integration`/`sched_b2/` `0` 改动、`0` 泄漏/`0` OOM/严禁离线精修。
  2. **`REV-DENS-G2`（4 项非阻塞勘误 G-E1..G-E4）**：原始 TLS/NVS/遗忘/固定高斯上限（`595.8k`, `591.8k`, `571.1k`）逐项核对精确无误（`bdg` `acc -29.3%` / `chamfer -10.44%` / `F1@0.10 0.4720`；`g1` `chamfer 0.5745 m` / `F1 0.5480`）；勘误记录：`dens_g2_report.md` §2 误写 `B3a` "without IS weights"（实测含 `--sched_b2_use_is_weights`）及 §3.3 漏标 `b0_r2` `torch` VRAM `unverified_in_persisted_r4`（G-E1）、`prune_log`/GiB 换算说明（G-E2）、`b0_r2` TLS 与 D01 遮挡后鬼影 `not_measured`（G-E3）、既有 `:cloud:` 排空竞态/`bdg` 延迟豁免与 `in23` PSNR 折中（G-E4）；**`G16`/`G17` 维持 `open`**。
  3. **`REV-CRED-D2`（4 项非阻塞勘误 D-E1..D-E4）**：`0` 数值偏差，确认 `bd` `ledger_closed=True`、`17.30 iter/s (+10.2%)`、active `C_i -> Module B` 交接与 TLS 改善；勘误记录：实时并发 `P95=29.42/32.87 ms > 20 ms`（D-E1）、静态 `in23` 均值 `-0.212/-0.708 dB` 与 `bdg` 零回放 `5.56%`（D-E2）、`--causal_replay_dir` 下 `odom_desawtooth=0/0` 与单行 CSV（D-E3）、Track B 未见类别与 D01/D02 动态去鬼影 `not_measured` + `bdg` `:cloud:` 排空竞态（D-E4）；**`G15`/`G17` 维持 `open`**。
  4. **`lit-audit` `[audit PASS]`**：核实 `dissertation/review/references.bib` `52` 条唯一条目、`361/361` 括号配平、`0` 伪造占位符，以及 `04/05_*.md` 与 [bib_cleanup_20261126.md](../../../research/evidence/literature/bib_cleanup_20261126.md) 口径一致。

## 历史审查归档索引

| 归档范围 | 归档文件 |
|---|---|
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
