# SEED-OXF-R1（`closed`）

- **目标节点**：`G8`, `G5`, `G14`, `G15`, `G16`
- **问题**：
  1. 在冻结 Oxford Spires `keble_04`（`360 s @ 1.0x`, `imu_fastlivo`, `--white_background`, `--pose_refine_mode off`, 零语义标志，`100.00 W / 1455 MHz` + `6,144 MiB`）下，对绑定种子的 `B0` 与等高斯上限配对的 `BDG` 执行 `seed=1, 2, 3` 重复实验，白色背景官方 NVS-128、同域 `raw_virtual_rgb`、白色背景抗遗忘 $\Delta_{\mathrm{forget}}$ 与离窗零重放率是否稳定可复现？
  2. 独立纯 CPU `360 s` Leica TLS 几何指标（`accuracy / completeness / chamfer / F1@0.05 / F1@0.10`）在 3 种子下相比 `B0` 是否保持或改善几何效率？
- **实验矩阵与隔离保证**：串行 `3 × 2 = 6` 臂（`oxf_b0_s1 -> oxf_bdg_s1 -> oxf_b0_s2 -> oxf_bdg_s2 -> oxf_b0_s3 -> oxf_bdg_s3`）；`0` 行核心 SLAM 改动（`train_slam.py=7544`, `training()=3059`, `flags=278`），仅通过每臂隔离 `workcopy/scene/__init__.py` 补丁将 `PointCloudProvider._sample_pointcloud` 绑定至 `slam_args.seed`。
- **关键结果与实证权衡**：
  - `6/6` 臂训练（`3,035.276 s`）与加固评测（`417.465 s`，端到端 `3,452.741 s <= 4,500 s`）全部 `exit=0`，`leaks=0`、`raw_ledger_closed=True`、`recv_monotonic=True`、`untimed_probe_events=0`、`hard_stops=[]`，双端显存 `torch_reserved 1,862–2,062 MiB` / `eval_torch_reserved 612–732 MiB`（`PID_VRAM <= 2,272 / 1,062 MiB <= 6,144 MiB`），失败尝试（`oxf_b0_s1_1796525720`、`oxf_b0_s1_1796526263`）完整留档。
  - **通过项（`3/3` 种子一致）**：等规模 `terminal_N(BDG) <= terminal_N(B0)`（`586,758 ± 43,304` vs `637,750 ± 26,596`，`-8.0%`）；离窗零重放率 `54.94% ± 0.71% -> 8.95% ± 2.55%`（配对 `-45.99 ± 3.08 pp`, `6.1×` 降幅）；零语义静态可信度 `q_mean = 0.8818`、`dyn_ratio = 4.21%`、`P95 = 15.07 ± 0.63 ms <= 20 ms`。
  - **负向/退让项（`--pose_refine_mode off` 静态大场景）**：`BDG` 未超越 `B0` 于 $\Delta_{\mathrm{forget}}$（`1.6015` vs `1.5442 dB`, 配对 `+0.0573 ± 0.3166 dB`）、官方 `all128 PSNR`（`17.2883` vs `17.4667 dB`, `-0.1784 dB`；`in23` `-5.032 / -5.145 dB` vs `22.0 dB` 线）、同域 `raw_virtual_all_psnr`（`20.3251` vs `21.0800 dB`）或 `360 s` Leica TLS（`chamfer_mean_m 0.5092` vs `0.4698 m`, `F1@0.10 0.3381` vs `0.4389`）。
- **结论状态**：`closed`（Codex Round 4 **`PASS`**；`G8 / G14 / G15 / G16` 维持 `open`，`G5` 维持 `closed_limited`）。
- **核心档案与产物**：
  - [seed_oxf_r1_prereg.md](../../../../docs/graduation/seed_oxf_r1_prereg.md) · [seed_oxf_r1_landing.md](../../../../docs/arch/seed_oxf_r1_landing.md) · [seed_oxf_r1_report.md](../../../../docs/graduation/seed_oxf_r1_report.md) · [seed_oxf_r1_review.md](../../../../docs/graduation/seed_oxf_r1_review.md)
  - [summary_table.csv](summary_table.csv) · [summary.json](summary.json) · `output/graduation/seed_oxf_r1/analysis.json`

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原 `PASS` 裁定保留；已同步 `all128/in23` 低于 `DEC-014` `22.0 dB` 线、吞吐 `14.24/15.03 < 20 iter/s` 及 `BDG < B0` 边界至总台账，后续需先修复因果深度与提前法向。
