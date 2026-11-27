# Archive of Progress.md before SCHED-B2-R2 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [progress.md](../../../progress.md) 迁出 `SCHED-B2-R2` 结案前状态正文。

# 当前进度：`SCHED-B2` Stage 1 GPU 试点结案（`closed_limited / ACCEPT WITH ERRATA`）与 `gpu-emu` / `CRED-D2` / `DENS-G2` / `lit-audit` 并行交付通过独审

2026-11-26 UTC：在用户授权 `SCHED-B2` 核心接线与宿主机台式机 RTX 3060 锁频限功（`100 W / 1455 MHz` + `6144 MiB` 显存上限）后，完成五条并行工作线并全部通过独立只读审查员 `@verifier` 核验（[DEC-052](../../../research/decisions.md#dec-052-sched-b2-stage-1-gpu-试点结案accept-with-errata与并行预研包汇总)）。当前无运行中任务、0 GPU 占用、`code_metrics.py` 确认全部核心预算 PASS（`train_slam.py=7343 <= 7359`, `flags=241`, `training()=3100 [-9]`, `scene/__init__.py=2201 [0 delta]`）。

## 最新一轮交付（2026-11-26）

- **`SCHED-B2` Stage 1（`G14` 模块 B Oxford `360 s` 配对 GPU 试点）— `closed_limited / ACCEPT WITH ERRATA`**：
  - 入口：[report](../../../docs/graduation/sched_b2_report.md) · [review `REV-SCHED-B2`](../../../docs/graduation/sched_b2_review.md) · [checkpoint](../../../docs/arch/sched_b2_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2/meta.md) · [adapter](../../../utils/sched_slam_adapter.py) · [CPU test](../../../scripts/sched_b2_test.py)（`5/5` PASS）。
  - 实测：首试 `b0` 因宿主 SMR HDD 单条 SQLite `COMMIT 134.014 s` 触发 `exit 124`（保留原目录）；切换 `/dev/shm` 后配对 `b0_r2` vs `b1_r2` 实现离窗零回放 **`51.85% -> 3.24%`（`112 -> 7 / 216`）PASS**、滑窗末帧 **`min_updates 1 -> 6` PASS**、步数 `+9.3%`（`7,213 -> 7,884`）、`0` 泄漏、`0` OOM、峰值显存 **`-618 MiB`**（`4689 -> 4071 MiB`）、在线 $\Delta_{\mathrm{forget}}$ 均值 `-1.170 dB`（中位 `-1.053` 优于 B0 `-0.892`，正遗忘率 `22.2%` 优于 B0 `26.4%`）；但 `in23` NVS `14.724 -> 14.451 dB`（`-0.273 dB`；`out105` `+0.115 dB`、`all128` 均值 `+0.045`/中位 `+0.274 dB`）且双臂锁频下绝对 `iter/s 16.30 < 20`，附 E1–E3 非阻塞勘误，**`G14` 保持 open 待 `SCHED-B2-R2`**（消融关闭 IS 权重 / 收紧裁剪与调节 `n_replay_sat`）。
- **Laptop RTX 3060 6 GB 仿真器（`gpu-emu`，`@verifier` PASS）**：[utils/gpu_laptop_emu.py](../../../utils/gpu_laptop_emu.py)（`max_fn=61 <= 150`）、[sched_b2_gpu_profile_check.py](../../../scripts/sched_b2_gpu_profile_check.py) 与 [laptop_gpu_emulation.md](../../../docs/arch/laptop_gpu_emulation.md)（`6144 MiB` 硬上限实测 `3000 MiB PASS / 6200 MiB OOM`、`1 Hz` 遥测、外部硬件锁检测与标定步频回退）。
- **`CRED-D2`（`G15`）与 `DENS-G2`（`G16`）纯 CPU 接线前立项（`planned`，`@verifier` PASS，0 核心改动 / 0 GPU）**：
  - `CRED-D2`：[landing](../../../docs/arch/cred_d2_landing.md) · [prereg](../../../docs/graduation/cred_d2_prereg.md) · [active dossier](../../../research/experiments/closed/CRED-D2/meta.md) · [cred_slam_adapter.py](../../../utils/cred_slam_adapter.py)（`max_fn=112`）· [cred_d2_test.py](../../../scripts/cred_d2_test.py)（`5/5` PASS，D02 单线程 CPU `P95=18.18 ms` [独审 `19.09 ms`] `<= 20 ms`）。
  - `DENS-G2`：[landing](../../../docs/arch/dens_g2_landing.md) · [prereg](../../../docs/graduation/dens_g2_prereg.md) · [active dossier](../../../research/experiments/closed/DENS-G2/meta.md) · [dens_slam_adapter.py](../../../utils/dens_slam_adapter.py)（`max_fn=85`）· [dens_g2_test.py](../../../scripts/dens_g2_test.py)（`6/6` PASS，四钩子单线程 CPU `P95 <= 7.75 ms <= 15 ms`）。
- **外部基线与文献核查（`lit-audit` / `G9` / `G13` / Ch.2，`@verifier` PASS）**：[baseline_comparability_20261125.md](../../../research/evidence/literature/baseline_comparability_20261125.md)（严格四分核查 GS-LIVM / GS-LIVO / Gaussian-LIC(2) / WildGS-SLAM、6 GB 可行性矩阵、G13 数据集真值审计及既有综述 `references.bib` / `04,05_*.md` 勘误）。

---

历史索引：[SCHED-B2 结案前状态（三大模块 §4 硬化与 SCHED-B2 立项）](../../../research/archive/legacy/progress_before_sched_b2_close_20261126.md) · [CRED-D1 & DENS-G1 结案前状态（SCHED-B1）](../../../research/archive/legacy/progress_before_cred_d1_dens_g1_close_20261124.md) · [SCHED-B1 结案前状态（PHASE1-DIAG）](../../../research/archive/legacy/progress_before_sched_b1_close_20261123.md)。
