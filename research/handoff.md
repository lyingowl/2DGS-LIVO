# Handoff Note

**更新时间**：2026-11-26 UTC（Phase 2 DBG 多模块试点 `CRED-D2 / DENS-G2 / BDG` 与 `Ch.2` 文献清理结案，[DEC-055](decisions.md#dec-055-phase-2-dbg-多模块-gpu-试点cred-d2--dens-g2--bdg与-ch2-文献清理结案)）

## 本轮接手要点

1. **Phase 2 DBG 多模块 GPU 试点与 360 s TLS 评测已闭环结案（`closed_limited / ACCEPT WITH ERRATA`）**：
   - **代码健康全部过门**：`train_slam.py=7503`、**`training()=3072`（净缩 `-37` vs `3109`）**、`flags=254`（新增 `6` `[CRED-D2, experimental]` + `6` `[DENS-G2, experimental]` 默认关闭参数）、`ros_bridge.py=1325 (+6)`、`scene/__init__.py=2210 (+9`，锁外 train-only 零泄漏)、`scene/gaussian_model.py=1515 (_merge=158)`；冻结 `A6`/`integration`/`sched_b2/` `0` 改动；纯 CPU 门禁全 PASS（`sched_b2_test 6/6`, `cred_d2_test 6/6 [P95=18.66 ms]`, `dens_g2_test 7/7 [P95<=7.83 ms]`）。
   - **核心 GPU + 360 s TLS 实测（`100.00 W / 1455 MHz` + `6144 MiB`，`0` 泄漏/`0` OOM/严禁离线精修）**：
     - **`bdg` (`B3a+D+G`, `571,080 <= 593,098`)**：相对同预算 `b3a` 实现 **`acc -29.3%`（`0.4166 -> 0.2944 m`，P95 `-42.9%`）、`chamfer -10.44%`（`0.6459 -> 0.5784 m`）、`F1@0.10 0.4720 (+0.0276)`**、全组最低 $\Delta_{\mathrm{forget}}$ P90（`+1.699 dB`）、`16.20 iter/s (+3.2%)`、最低峰值显存 `4199 MiB`；
     - **`g1` (`B0+G`, `595,835 <= 613,056`)**：取得全 5 组最低 `chamfer 0.5745 m`（较 `OXF-FULL-B1-SUPP 0.6959 m` `-17.4%`）与最高 `F1@0.10 0.5480`（`b0_r2` 直配 TLS `not_measured`）；
     - **`bd` (`B3a+D`)**：`17.30 iter/s (+10.2%)`、`ledger_closed=True`、`243/247` 真 LiDAR 深度、TLS `acc -12.7%` / `F1@0.10 0.4699`、$\Delta_{\mathrm{forget}}$ P90 `+1.984 dB`；
     - **诚实限制与未测项**：实时 SLAM 并发 `CRED-D2` `P95=29.42 ms` (`bd` 硬停) / `32.87 ms` (`bdg` 豁免 `#58`) `> 20 ms`；`in23` 均值出现 `-0.212..-0.708 dB` 折中；Track B 未知动态类别、M3DGR D01/D02 动态去鬼影与 `b0_r2` TLS 仍为 `not_measured`；**`G14 / G15 / G16 / G17` 均维持 `open`**。
2. **`Ch.2` / `references.bib` 清理（`lit-audit`）**：独立审核 `[audit PASS]`（`52` 条实证 BibTeX、`0` 伪造占位符，`04/05_*.md` 同步更新，见 [`bib_cleanup_20261126.md`](evidence/literature/bib_cleanup_20261126.md)）。
3. **产物路径与宿主机 GPU 恢复提醒**：
   - 产物：`output/graduation/phase2_dbg/{g1,bg,bd,bdg}/` 与 `output/graduation/phase2_dbg/tls_eval/tls_360s_summary.json`（`/dev/shm/phase2_dbg_run` 已删，`0` 后台进程/`0` GPU 占用）；
   - 档案与审查：[closed CRED-D2](experiments/closed/CRED-D2/meta.md) · [CRED-D2 report](../docs/graduation/cred_d2_report.md) · [REV-CRED-D2](../docs/graduation/cred_d2_review.md) · [closed DENS-G2](experiments/closed/DENS-G2/meta.md) · [DENS-G2 report](../docs/graduation/dens_g2_report.md) · [REV-DENS-G2](../docs/graduation/dens_g2_review.md) · [laptop_gpu_emulation.md](../docs/arch/laptop_gpu_emulation.md)；
   - **GPU 恢复命令**：Desktop RTX 3060 仍处于 `100.00 W / 1455 MHz` 锁频状态，如暂停 GPU 实验请执行：`sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170`。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
