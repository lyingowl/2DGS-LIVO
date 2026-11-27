# 当前轮次进展（Progress）

> 历史轮次日志已按规范归档至 `research/archive/legacy/`；最近归档：[`progress_before_sched_b2_r3_close_20261126.md`](../../../research/archive/legacy/progress_before_sched_b2_r3_close_20261126.md)。

## 最新一轮：`SCHED-B2-R3`（`G14` Stage 1 `2×2` 矩阵补齐与 `u_floor` 消融）

- **结论与裁定**：`closed_limited / ACCEPT WITH ERRATA`（[DEC-054](../../../research/decisions.md#dec-054-sched-b2-r3-22-矩阵补齐与-u_floor-消融结案accept-with-errata)，独立审查 [`docs/graduation/sched_b2_r3_review.md`](../../../docs/graduation/sched_b2_r3_review.md)）。
- **实验条件**：Oxford-Spires `360 s @ 1.0x`，`seed=1`，Desktop RTX 3060 硬件模拟笔记本 RTX 3060 6 GB（`100.00 W / 1455 MHz` + `6,144 MiB`），`/dev/shm` 临时运行并回收，严格零回放后离线训练（Stage 1 跳过 TLS）。
- **代码变更范围**：零核心 SLAM 代码改动；仅在 [`prepare_sched_b2.py`](../../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py) 与 [`train_sched_b2.sh`](../../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh) 增加 `b3a|b3b` preset；`train_slam.py=7345`、`training()=3100`、`flags=242`、`scene/__init__.py=2201` 全程零变化。
- **运行记录与实测数据**：
  - **`B3a (IS=ON, anc=24, u=6)`**：训练 `469.05 s`，NVS-128 评估 `29.74 s`，`iters/eff = 7,390 / 7,365`，leaks `0`，`min_uid=13`（`E/M/L=10/5/17`），post-4800 `257/337/200`，离窗零回放 `5/216 (2.31%)`，win `6/6.1/9.5`；`in23 = 14.566 dB`（med `16.261`, SSIM `0.5742`, LPIPS `0.5645`），`out105 = 12.566 dB`（med `12.236`），`all128 = 12.925 dB`（med `13.023`），$\Delta_{\mathrm{forget}} = -1.397 / -0.948 / +2.920\text{ dB}$（pos `25.5%`, sev `18.5%`），`fps_log med = 15.70`，`nvidia-smi` med/peak = `2786.0 / 4263.0 MiB`（`torch` `1399.35 / 3530.0 MiB`）。
  - **`B3b (IS=ON, anc=24, u=4)`**：训练 `468.23 s`，NVS-128 评估 `26.97 s`，`iters/eff = 7,380 / 7,355`，leaks `0`，`min_uid=13`（`E/M/L=10/5/17`），post-4800 `248/331/208`，离窗零回放 `5/216 (2.31%)`，win `4/4.1/8.5`；`in23 = 14.509 dB`（med `16.078`, SSIM `0.5765`, LPIPS `0.5632`），`out105 = 12.371 dB`（med `11.659`），`all128 = 12.755 dB`（med `12.541`），$\Delta_{\mathrm{forget}} = -1.292 / -0.999 / +3.176\text{ dB}$（pos `25.0%`, sev `17.6%`），`fps_log med = 15.00`，`nvidia-smi` med/peak = `2827.0 / 4484.0 MiB`（`torch` `1406.034 / 3586.0 MiB`）。
- **产物与文档**：
  - Run 目录：`output/graduation/sched_b2_r3/b3a/`、`output/graduation/sched_b2_r3/b3b/`；
  - 文档链：[预注册](../../../docs/graduation/sched_b2_r3_prereg.md) · [实验报告](../../../docs/graduation/sched_b2_r3_report.md) · [独立审查](../../../docs/graduation/sched_b2_r3_review.md) · [Architect checkpoint](../../../docs/arch/sched_b2_r3_checkpoint.md) · [closed dossier](../../../research/experiments/closed/SCHED-B2-R3/meta.md) · [关停快照](../../../research/archive/plan_history/plan_history_sched_b2_r3_close_20261126.md)。
