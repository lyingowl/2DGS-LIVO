# 独立审查索引（Review）

> 本文件仅保留最新一轮独立审查结论及历史归档索引；更早详细审查记录位于 `research/archive/legacy/`（详见下方索引及 [更早历史](../../../research/archive/legacy/review_history.md)）。

## 最新一轮审查：Phase B `REV-STAGE2-M3DGR`

- **审查对象**：`STAGE2-M3DGR`（Phase B 本地 M3DGR `Dynamic02` 5 臂 + `Occlusion01` 3 臂实机 1× ROS `140 s` 验证，`seed=1`，冻结 `DEC-056` `B/D/G`，`100.0 W / 1455.0 MHz` + `6144 MiB`）与 4 次留档预检失败尝试
- **审查结论**：**`PASS`**（零阻塞报告勘误，附 4 项非阻塞记录 `S2-E1..S2-E4`；[完整审查](../../../docs/graduation/stage2_m3dgr_review.md) · [DEC-057](../../../research/decisions.md#dec-057-stage2-m3dgr-phase-b-实机验证与-phase-c0-track-b-规范结案)）
- **核心核查**：
  1. **原始产物逐项核对与独立零泄漏扫描**：直接重算 `terminal_*.pth`、`model/frame_lifecycle.csv`、`r4/events.jsonl`、`cred_d2_log.csv`、`forgetting_per_frame.csv`、`gpu_telemetry_summary.json` 与 `launch_ledger.jsonl`（`24` 行），与报告/检查点 100% 一致；独立扫描 `350`（`D02`）与 `349`（`OCC01`）留出身份确认 **8/8 臂 `0` 泄漏**、`hard_stops=[]`、`external_hw_lock 100.0 W / 1455.0 MHz`、`torch_reserved <= 1,496 MiB`、实时 `CRED-D3 P95 = 11.46–15.99 ms <= 20 ms`、固定高斯上限严格守住（`d02_bdg3 58,574 <= 64,046`; `occ_bdg3 37,906 <= 38,712`）。
  2. **代码与评测加固核查**：`code_metrics.py` `0` 核心 SLAM 改动（`7474/3072/256/1325/967/2210/1515`, `utils=47`, `scripts=388`）；`diff -u utils/source_identity.py output/stage_sota/dyn_v1/source/repo/utils/source_identity.py` 为空（`0` 字节）；核验 `_wait_file` 与 `_prewarm_and_exec_train_slam`（位于 `6144 MiB` 上限内且调用 `reset_peak_memory_stats()`）；`stage2_m3dgr_test.py` `4/4` PASS，AST `<= 139 <= 150`。
  3. **非阻塞记录（`S2-E1..S2-E4`）与诚实边界**：`S2-E1`（`1,399`/`1,389` ATS 拒收含 `~20 Hz` RGB × `~10 Hz` odom 二次配对与原始重复头）；`S2-E2`（`d02_bd3` 零回放 `8.70% > 5.0%`）；`S2-E3`（`Condition C2` 揭示 `0.7 Hz` 训练准入令 `dt_prev_ms=500.0 ms` 截断、建议后续解耦 `5–10 Hz` 光流参考）；`S2-E4`（`d02_b0` attempt 3 早于预热函数跑通，零偏差）。确认与 Phase A `W1` 及旧 `dyn_v1`/`cross_c1` 严格隔离，**`G4 / G8 / G14 / G15 / G16 / G17` 维持 `open`**。

## 历史审查归档索引

| 归档范围 | 归档文件 |
|---|---|
| `STAGE2-M3DGR`（Phase B）结案前（Phase A `CRED-D3 / DENS-G3`） | [archive](../../../research/archive/legacy/review_before_stage2_m3dgr_close_20261128.md) |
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
