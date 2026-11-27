# Archive of Progress.md before SCHED-B2-R3 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [progress.md](../../../progress.md) 迁出 `SCHED-B2-R3` 结案前状态正文。

# 当前进度：`SCHED-B2-R2` 单因素消融结案（`ACCEPT WITH ERRATA`）与四臂机理对比

2026-11-26 UTC（[DEC-053](../../../research/decisions.md#dec-053-sched-b2-r2-单因素消融结案accept-with-errata与-g14-stage-1-机制验证)）：依据用户批准 `"选择1"`，在 `100.0 W / 1455.0 MHz` 硬件锁频与 `6144 MiB` 进程硬显存帽下完成 **`SCHED-B2-R2`**（`B2a three_tier_no_is`、`B2b anchor24_rot8_no_is`），经独立只读子代理 `REV-SCHED-B2-R2`（`53649adc-e57a-4ae9-b574-246a36e5b05a`）复核全部代码与原始产物并裁定 **`ACCEPT WITH ERRATA`**。

## 本轮完成工作

- **`SCHED-B2-R2`（`G14` 模块 B Stage 1 单因素消融 — `closed_limited / ACCEPT WITH ERRATA`）**：[prereg](../../../docs/graduation/sched_b2_r2_prereg.md) · [landing](../../../docs/arch/sched_b2_r2_landing.md) · [report](../../../docs/graduation/sched_b2_r2_report.md) · [review `REV-SCHED-B2-R2`](../../../docs/graduation/sched_b2_r2_review.md) · [checkpoint](../../../docs/arch/sched_b2_r2_checkpoint.md) · [dossier](../../../research/experiments/closed/SCHED-B2-R2/meta.md)
  - **代码健康与勘误 E1/E3 闭环**：[utils/sched_budget.py](../../../utils/sched_budget.py) 新增双子池空间锚点保留（`anchor_slots`，AST 最长 `85 <= 150`）、[utils/sched_slam_adapter.py](../../../utils/sched_slam_adapter.py)（AST `69 <= 150`）、[train_slam.py](../../../train_slam.py) `+2` 行 `--sched_b2_anchor_slots [SCHED-B2-R2, experimental]`（`7345 <= 7359`、`training()=3100 <= 3109`、`flags=242`、`scene/__init__.py=2201` `0` 改动）、[utils/gpu_laptop_emu.py](../../../utils/gpu_laptop_emu.py) 持久化 `torch_cuda_peaks_mib`（闭环 E1）、`eval_sched_b2.py` 显式区分 `selected` vs `effective` 回放（闭环 E3）；`test_sched_b1.py` `7/7` 与 [scripts/sched_b2_test.py](../../../scripts/sched_b2_test.py) `6/6` PASS；首试 0.15 s 故障留档于 `b2a_attempt1_emu_bug/`。
  - **四臂实测结论（`B0` vs `B1` vs `B2a` vs `B2b`，`seed=1`，0 泄漏 / 0 OOM / 零回放后离线训练）**：
    - `B2a (no IS, anc=0)` 证伪 IS 权重导致 `in23` 下降假说：`in23 = 14.413 dB`（vs `B1 14.451`），`out105` 反而下降 `-0.237 dB`（`12.397` vs `12.634`），说明裁剪 IS 权重对泛化有益；
    - `B2b (anc=24, rot=8, no IS)` 恢复 `final_pool min_uid = 13`（`E/M/L = 10/5/17`）、`4800` 后早期回放 `178->267`、离窗零回放降至全组最低 **`1.85% (4/216)`**、P90 遗忘降至 **`+2.445 dB`**、重度遗忘降至 **`16.2%`**、均值 $\Delta_{\mathrm{forget}}$ 改善至 `-1.297 dB`、`in23` 回升至 **`14.522 dB`**（中位 `16.010`、SSIM `0.5734`），但仍低于 `B0 (14.724)` `-0.202 dB`、`out105 12.241`（`-0.278`），**`G14` 保持 open**。
- **待批并行线（状态不变）**：`CRED-D2`（[dossier](../../../research/experiments/closed/CRED-D2/meta.md) · `5/5` CPU PASS `P95<=19.09 ms`）与 `DENS-G2`（[dossier](../../../research/experiments/closed/DENS-G2/meta.md) · `6/6` CPU PASS `P95<=7.41 ms`）保持 `planned`，等待用户授权核心修改与 GPU 运行。

---

历史索引：[SCHED-B2-R2 结案前状态（SCHED-B2 Stage 1）](../../../research/archive/legacy/progress_before_sched_b2_r2_close_20261126.md) · [SCHED-B2 结案前状态（三模块硬化与入项）](../../../research/archive/legacy/progress_before_sched_b2_close_20261126.md) · [CRED-D1 & DENS-G1 结案前状态（SCHED-B1）](../../../research/archive/legacy/progress_before_cred_d1_dens_g1_close_20261124.md) · [SCHED-B1 结案前状态（PHASE1-DIAG）](../../../research/archive/legacy/progress_before_sched_b1_close_20261123.md)。
