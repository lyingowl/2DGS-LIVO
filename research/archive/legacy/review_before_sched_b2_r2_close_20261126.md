# Archive of Review.md before SCHED-B2-R2 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [review.md](../../../review.md) 迁出 `SCHED-B2-R2` 结案前审查摘要。

# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](../../../research/archive/legacy/review_before_slim_20261114.md)（更早轮次见 [review_history.md](../../../research/archive/legacy/review_history.md)）。
> 2026-11-26 UTC 瘦身：上一轮 `CRED-D1 & DENS-G1` 审查正文已移至 [review_before_sched_b2_close_20261126.md](../../../research/archive/legacy/review_before_sched_b2_close_20261126.md)；本页仅保留最新收官轮（`SCHED-B2` Stage 1 正式独立审查 `REV-SCHED-B2` + 同轮并行四项独立审计）与历史归档索引。

## 最近一轮审查结论（`SCHED-B2` Stage 1 — `ACCEPT WITH ERRATA`；并行 `gpu-emu` / `CRED-D2` / `DENS-G2` / `lit-audit` 全部 PASS）

经独立只读审查员 `@verifier`（严守 `protocol.md` §2 角色分离，零改动作者代码、报告与原始输出）独立复算全部指标、重跑单测与核查代码健康（[DEC-052](../../../research/decisions.md#dec-052-sched-b2-stage-1-gpu-试点结案accept-with-errata与并行预研包汇总)）：

- **正式独立审查 `REV-SCHED-B2`（`G14` 模块 B Stage 1 Oxford `360 s` 配对 GPU 试点）— `ACCEPT WITH ERRATA`（`G14` 保持 open）**：[review](../../../docs/graduation/sched_b2_review.md) · [report](../../../docs/graduation/sched_b2_report.md) · [checkpoint](../../../docs/arch/sched_b2_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2/meta.md)
  - **代码健康与隔离 PASS**：`code_metrics.py` 实证 `train_slam.py=7343 <= 7359`、`training()=3100`（`-9`）、`flags=241`（5 个默认 OFF `[SCHED-B2, experimental]` 参数）、`scene/__init__.py=2201`（`0` 改动）、其余核心 SLAM 文件与冻结 `A6` 均 `0` 改动；[utils/sched_slam_adapter.py](../../../utils/sched_slam_adapter.py) AST 最长函数 `67 <= 150`；[scripts/sched_b2_test.py](../../../scripts/sched_b2_test.py) 独立重跑 `5/5` PASS；`build_sched_b2_workcopy.py --check` 一致；双臂 `b1_leak_watchdog = 0` 泄漏、零回放后离线训练、零 OOM。
  - **原始产物独立复算全项一致**：在用户硬件锁频 `100.0 W / 1455.0 MHz` + `6144 MiB` 硬上限（`external_hw_lock`）下，Arm B1 将离窗零回放率由 **`51.85% (112/216) -> 3.24% (7/216)`**（PASS）、滑窗末帧 `min_updates` 由 **`1 -> 6`**（PASS）、步数提升 `+9.3%`（`7,213 -> 7,884`）、系统峰值显存降 `-618 MiB`（`4689 -> 4071 MiB`）、在线 $\Delta_{\mathrm{forget}}$ 均值 `-1.170 dB`（中位 `-1.053` 优于 B0 `-0.892`，正遗忘率 `22.2%` 优于 B0 `26.4%`）；但 `in23` NVS 略降 `-0.273 dB`（`14.724 -> 14.451`；`out105` `+0.115`、`all128` 均值 `+0.045`/中位 `+0.274`）、均值 $\Delta_{\mathrm{forget}}$ 较 B0 `-1.546 dB` 偏高 `+0.376 dB`、双臂绝对 `iter/s 16.30 < 20` -> **`G14` 保持未毕业**，建议 `SCHED-B2-R2` 消融关闭 IS 权重 / 收紧裁剪与调节 `n_replay_sat`。
  - **3 项非阻塞勘误**：(E1) `r4/events.jsonl` 未从 `/dev/shm` 持久化，致 `torch_alloc_max`/`torch_reserved_max` 标为 `unverified_in_persisted_r4`（`nvidia-smi` 1 Hz 峰值已完整落盘核验）；(E2) B1 收尾 `GS-A5` 既有 `cloud:10434` 排空竞态致原始 `gradient_roster.json` `ledger_closed=False`（`7,857/7,857` RGB 归属干净且 Sim3 一致）；(E3) `selected`（`1,810`/`1,906`）vs `effective`（`1,804`/`1,899`）回放计数口径区分及 `/dev/shm` 日志路径说明。
- **同轮并行四项独立审计（全部 PASS）**：
  - `gpu-emu`（[laptop_gpu_emulation.md](../../../docs/arch/laptop_gpu_emulation.md)）：`utils/gpu_laptop_emu.py` `max_fn=61 <= 150`、`6144 MiB` 限额 `3000 MiB PASS / 6200 MiB OOM`、硬件权限失败与手动 `sudo` 锁频命令如实披露、步频回退实测 `22.425 iter/s`。
  - `CRED-D2` 预准备（[cred_d2_landing.md](../../../docs/arch/cred_d2_landing.md) · [cred_d2_prereg.md](../../../docs/graduation/cred_d2_prereg.md)）：`utils/cred_slam_adapter.py` `max_fn=112 <= 150`、`0` 核心修改、`scripts/cred_d2_test.py` 独立复跑 `5/5` PASS（D02 单线程 CPU `P95=19.09 ms <= 20 ms`）、`planned` 门禁与 A/B/C 分离合规。
  - `DENS-G2` 预准备（[dens_g2_landing.md](../../../docs/arch/dens_g2_landing.md) · [dens_g2_prereg.md](../../../docs/graduation/dens_g2_prereg.md)）：`utils/dens_slam_adapter.py` `max_fn=85 <= 150`、`0` 核心修改、`scripts/dens_g2_test.py` 独立复跑 `6/6` PASS（四钩子单线程 CPU `P95 <= 7.75 ms <= 15 ms`）、`planned` 门禁与 A/B/C 分离合规。
  - `lit-audit`（[baseline_comparability_20261125.md](../../../research/evidence/literature/baseline_comparability_20261125.md)）：四大基线严格四分、6 GB 未测显存严标 `unknown`、G9/G13 矩阵与既有 `references.bib`/`04,05_*.md` 勘误合规且链接零断裂。

## 历史审查归档索引

| 轮次范围 | 归档文件 |
|---|---|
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
