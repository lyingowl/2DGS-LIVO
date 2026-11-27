# Archive of Review.md before SCHED-B2-R3 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [review.md](../../../review.md) 迁出 `SCHED-B2-R3` 结案前审查摘要。

# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](../../../research/archive/legacy/review_before_slim_20261114.md)（更早轮次见 [review_history.md](../../../research/archive/legacy/review_history.md)）。
> 2026-11-26 UTC 瘦身：上一轮 `SCHED-B2` 审查正文已移至 [review_before_sched_b2_r2_close_20261126.md](../../../research/archive/legacy/review_before_sched_b2_r2_close_20261126.md)；本页仅保留最新收官轮（`SCHED-B2-R2`）与历史归档索引。

## 最近一轮审查结论（`SCHED-B2-R2` — `ACCEPT WITH ERRATA`，`G14` 保持 open）

由独立只读 `research` 子代理 **`REV-SCHED-B2-R2`**（`53649adc-e57a-4ae9-b574-246a36e5b05a`，严格角色分离，0 修改作者代码或产物）完成代码健康、AST、CPU 单测与 `B0/B1/B2a/B2b` 原始产物交叉复核，裁定 **`ACCEPT WITH ERRATA`**（[review](../../../docs/graduation/sched_b2_r2_review.md) · [report](../../../docs/graduation/sched_b2_r2_report.md) · [checkpoint](../../../docs/arch/sched_b2_r2_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2-R2/meta.md) · [DEC-053](../../../research/decisions.md#dec-053-sched-b2-r2-单因素消融结案accept-with-errata与-g14-stage-1-机制验证)）：

- **代码健康与勘误 E1/E3 闭环（PASS）**：独立重跑 `code_metrics.py`、`scripts/sched_b2_test.py`（`6/6` PASS）与 `build_sched_b2_workcopy.py --check`：`train_slam.py=7345 <= 7359`、`training()=3100 <= 3109`、`flags=242`（新增 `--sched_b2_anchor_slots [SCHED-B2-R2, experimental]` 默认 `0`）、`scene/__init__.py=2201` 与冻结 `A6` `0` 改动、`utils/sched_budget.py` AST `max=85 <= 150`、`utils/sched_slam_adapter.py` `max=69`、`utils/gpu_laptop_emu.py` `max=61`。`torch_cuda_peaks_mib`（E1）与 `replays_after_leave_selected` / `replay_updates_effective_total`（E3）已落盘验证；首试 0.15 s 故障 `b2a_attempt1_emu_bug/` 核实无误。
- **四臂原始数据精确复核（PASS）**：双新臂均在 `external_hw_lock`（`100.0 W / 1455.0 MHz` + `fraction=0.5`）下以 `0` 泄漏、`0` OOM、零回放后离线训练完成（`b2a` `473.45 s`、`b2b` `470.60 s`）。`B2a` 证伪 IS 致降假说（`in23 14.413`, `out105 12.397` 降 `-0.237 dB` vs `B1`）；`B2b (anc=24)` 实现 `min_uid=13`（`E/M/L=10/5/17`）、零回放 **`1.85% (4/216)`**、P90 $\Delta_{\mathrm{forget}}$ **`+2.445 dB`**、重度遗忘 `16.2%`、均值 `-1.297 dB`、`in23 14.522 dB`（仍较 `B0 14.724 dB` 低 `-0.202 dB`、`out105 12.241` 低 `-0.278 dB`），中位 `15.20 iter/s`（`-6.75% <= 15%`）。
- **非阻塞勘误（E2-R2 / E4）**：E2-R2 为继承自 `GS-A5` 的收尾点云排空竞态（`B2a :cloud:10437` / `B2b :cloud:10432` 各 3 条非 RGB 错误，`7,815/7,815` 与 `7,469/7,469` RGB 归属干净且 Sim3 一致）；E4 中 `plan_history_sched_b2_r2_before_20261126.md` 链接路径与报告 §5.3 `-388` 有效步用词已于结案同步修复。因 `in23 >= B0` 未通过，**`G14` 维持 open**。

## 历史审查归档索引

| 轮次范围 | 归档文件 |
|---|---|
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
