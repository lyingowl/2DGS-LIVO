# 当前研究状态（Current State）

**更新时间**：2026-11-26 UTC（Phase 2 DBG 多模块试点 `CRED-D2 / DENS-G2 / BDG` 与 `Ch.2` 文献清理结案，[DEC-055](decisions.md#dec-055-phase-2-dbg-多模块-gpu-试点cred-d2--dens-g2--bdg与-ch2-文献清理结案)）

## 项目阶段与目标状态

- **Phase 2 DBG 多模块试点（`G14 / G15 / G16 / G17` 均维持 `open`）**：在 `100.00 W / 1455.0 MHz` + `6144 MiB` 仿真下完成 Oxford-Spires `360 s @ 1.0x`（`seed=1`，严禁回放后离线训练）四臂串行 GPU 运行（`g1`, `bg`, `bd`, `bdg`）与纯 CPU 360 s TLS 表面几何评测（`b3a`, `g1`, `bg`, `bd`, `bdg`；`b0_r2` 无深度 NPZ 记 `not_measured`），经 `@verifier` 独立审核 `REV-DENS-G2` 与 `REV-CRED-D2` 均裁定 **`closed_limited / ACCEPT WITH ERRATA`**：
  - **几何与抗遗忘收益显著**：等预算三模块组合 **`bdg`（`571.1k <= 593k`）** 相对 `B3a` 实现 360 s TLS **`acc -29.3%`（`0.4166 -> 0.2944 m`，P95 `-42.9%`）、`chamfer -10.44%`（`0.6459 -> 0.5784 m`）、`F1@0.10 +0.0276`（`0.4720`）** 与全组最低 $\Delta_{\mathrm{forget}}$ P90（`+1.699 dB`）；`g1` 达全 5 组最低 `chamfer 0.5745 m` 与最高 `F1@0.10 0.5480`；`bd` 达 `17.30 iter/s (+10.2%)` 且 `ledger_closed=True`。
  - **诚实短板与未测项**：`CRED-D2` 实时 SLAM 并发 CPU 耗时为 `bd P95=29.42 ms`（硬停）/ `bdg P95=32.87 ms`（`#58` 豁免）`> 20.0 ms`（闲置 D02 为 `18.66 ms <= 20 ms`）；`in23` 原始 RGB PSNR 出现 `-0.212..-0.708 dB` 折中；**Track B 未见动态类别 macro-F1、Stage 2 M3DGR D01/D02 动态去鬼影与 `b0_r2` 直配 TLS 仍为 `not_measured`**。
- **代码健康度基线（[`code_metrics.py`](tools/code_metrics.py)）**：`train_slam.py=7503`、**`training()=3072`（较 `3109` 净缩 `-37`）**、`flags=254`（新增 `6` `[CRED-D2, experimental]` + `6` `[DENS-G2, experimental]` 默认关闭）、`ros_bridge.py=1325 (+6)`、`scene/__init__.py=2210 (+9)`、`scene/gaussian_model.py=1515 (_merge=158)`；冻结 `A6` / `integration` / `sched_b2/` `0` 改动。
- **Ch.2 / `references.bib` 清理（`lit-audit`）**：经 `@verifier` 独立审核 `[audit PASS]`（`52` 条实证 BibTeX、`0` 伪造占位符，`04/05_*.md` 同步更新，详见 [`bib_cleanup_20261126.md`](evidence/literature/bib_cleanup_20261126.md)）。

## In flight（运行中任务）

- **无运行中 GPU / ROS / 后台实验任务**：`/dev/shm/phase2_dbg_run` 已清理，GPU 占用 `0` 进程，`0` 残留 `roscore` / `train_slam.py`。
- **宿主机硬件状态提示**：Desktop RTX 3060 当前仍维持实验锁频 `100.00 W / 1455 MHz`；若暂停后续 GPU 实验，请执行 `sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170` 恢复出厂设置。

## 最新 6 臂 NVS + 360 s TLS 汇总（Oxford `360 s @ 1.0x`, `seed=1`, RTX 3060 6 GB 仿真）

| Arm | `in23` PSNR (med) | `out105` / `all128` | $\Delta_{\mathrm{forget}}$ mean / P90 (dB) | 360 s TLS `acc` / `chamfer` (m) | TLS `F1@0.10` | `iter/s` med / `N_term` | `nvsmi` Peak | 裁定 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `B0` (`b0_r2`) | `14.724` (`16.375`) | `12.519 / 12.915` | `-1.546 / +2.841` | `not_measured` | `not_measured` | `16.30 / 613,056` | `4689 MiB` | `DEC-052` |
| `B3a` (`b3a`) | `14.566` (`16.261`) | `12.566 / 12.925` | `-1.397 / +2.920` | `0.4166 / 0.6459` | `0.4444` | `15.70 / 593,098` | `4263 MiB` | `DEC-054` |
| **`g1`** (`B0+G`) | `14.463` (`15.545`) | `11.697 / 12.194` | `-0.991 / +2.697` | `0.3282 / 0.5745` | **`0.5480`** | `14.80 / 595,835` | `4233 MiB` | `DEC-055` |
| **`bg`** (`B3a+G`) | `14.174` (`15.579`) | `11.670 / 12.120` | `-0.974 / +1.997` | `0.3588 / 0.6287` | `0.4485` | `15.00 / 591,777` | `4405 MiB` | `DEC-055` |
| **`bd`** (`B3a+D`) | `14.354` (`16.271`) | `12.167 / 12.560` | `-1.261 / +1.984` | `0.3635 / 0.6268` | `0.4699` | **`17.30`** `/ 619,784` | `4560 MiB` | `DEC-055` (P95 `29.42ms`) |
| **`bdg`** (`B3a+D+G`) | `13.858` (`14.507`) | `11.334 / 11.787` | `-1.152 /` **`+1.699`** | **`0.2944 / 0.5784`** | `0.4720` | `16.20 / 571,080` | **`4199 MiB`** | `DEC-055` (P95 `32.87ms`) |

- **证据链**：[DENS-G2 报告](../docs/graduation/dens_g2_report.md) · [REV-DENS-G2](../docs/graduation/dens_g2_review.md) · [CRED-D2 报告](../docs/graduation/cred_d2_report.md) · [REV-CRED-D2](../docs/graduation/cred_d2_review.md) · [closed DENS-G2](experiments/closed/DENS-G2/meta.md) · [closed CRED-D2](experiments/closed/CRED-D2/meta.md)

## 下一步建议

1. **挂载 `/media/zcyf/新加卷`（D01/D02 派生包）并采集 Track B 未知动态类别序列**，解锁 `CRED-D2` 动态泛化与 `DENS-G2` 遮挡后鬼影验证；
2. **定向优化两项 Stage 1 瓶颈**：(a) `CRED-D2-R2` 降低实时并发 CPU 延迟至 `P95 <= 20 ms`（如半分辨率 DIS 光流或进程解耦）；(b) `DENS-G2-R2` 放宽曲率尺度/门控以在保留 TLS `-10.44%` Chamfer 收益的同时恢复 `in23` PSNR（并可选补导 `b0_r2` 深度 NPZ 闭合 `g1 vs b0_r2` 直配 TLS）；
3. **进入 Phase 3**：3-seed `G8`、冻结 $2^3$ 消融 `G17` 与 `G9` 外部基线（`GS-LIVM` 30 s smoke）。

## 历史引用依赖

五处 `output/s6` 外接原件不可见：既定 `/media/zcyf/新加卷` 归档路径当前缺失（含 D01 `derived_w1.bag` 等 Stage 2 派生输入），原软链接保留；不改 knownbroken/历史引用或外盘。恢复原挂载后复核可读性。

## 最新质量主口径

主口径为同一轨迹留出帧的全图 PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=`fixed40`、Oxford=`in23`。每个数据集取 3 个 seed 的主口径 PSNR 均值，≥22 dB 通过（DEC-014）。Oxford `out105` 单列泛化，`all128` 仅汇总参考，人物框外作辅助列。重构后新增三赛道受限基准、$\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 及同协议 $+1.0\text{ dB}$ 候选目标，详见 [`docs/metrics_protocol.md` §7](../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)（在线主结果严禁回放后追加离线训练）。
