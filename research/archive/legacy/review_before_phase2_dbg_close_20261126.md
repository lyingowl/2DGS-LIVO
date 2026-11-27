# 独立审查索引（Review）

> 本文件仅保留最新一轮独立审查结论及历史归档索引；更早详细审查记录位于 `research/archive/legacy/`（详见下方索引及 [更早历史](../../../research/archive/legacy/review_history.md)）。

## 最新一轮审查：`REV-SCHED-B2-R3`

- **审查对象**：`SCHED-B2-R3`（`B3a: IS=ON, anc=24, u=6` 与 `B3b: IS=ON, anc=24, u=4`，Oxford-Spires `360 s @ 1.0x`, `seed=1`, RTX 3060 6 GB 仿真）
- **审查结论**：**`ACCEPT WITH ERRATA`**（[完整审查意见](../../../docs/graduation/sched_b2_r3_review.md) · [DEC-054](../../../research/decisions.md#dec-054-sched-b2-r3-22-矩阵补齐与-u_floor-消融结案accept-with-errata)）
- **核心核查**：
  1. 硬件锁（`100.00 W / 1455 MHz` + `6144 MiB`）与 `prepare_sched_b2.py` / `train_sched_b2.sh` preset 参数传递一致，`0` 核心 SLAM 代码改动（`train_slam.py=7345`, `training()=3100`, `flags=242`, `scene/__init__.py=2201`）；
  2. `B3a` / `B3b` 报告数据与 `output/graduation/sched_b2_r3/{b3a,b3b}/` 原始指标文件逐项一致，无篡改与回放后离线训练；
  3. 勘误记录：`B3a` 的 `r4/integrity_service.json` 为 `invalid`（含 `3` 个 `:cloud:10432` 校验错误），但 `7,365/7,365` RGB 帧与 Sim3 对齐（`scale=10.496032`）均正常；`B3b` `gradient_roster.json` 为 `closed=True`（`0` cloud error）；
  4. **`G14` 维持 `open`**：`B3a` 验证了 `2×2` 协同并在 `three_tier` 组达到 Pareto 最优、`u_floor=6` 优于 `4`，但纯调度单模块 `in23`（`14.566 dB`）仍较 `B0`（`14.724 dB`）低 `-0.158 dB`。

## 历史审查归档索引

| 归档范围 | 归档文件 |
|---|---|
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
