# OXF-RAM-OBS — closed_limited

2026-11-18 UTC。[报告](../../../docs/graduation/oxf_ram_obs_report.md) · [独审](../../../docs/graduation/oxf_ram_obs_review.md) · [Architect](../../../docs/arch/oxf_ram_obs_checkpoint.md)。

单次宿主 CPU 受控观测（`13:08:39Z → 13:14:28Z`，墙钟 `349.014 s`，源时 `287.097 s`，`exit 1`）因命中 `MemAvailable < 1 GiB` 停机（非已证 OOM），未到达 `last_out`（`354.50–354.80 s`）。1 Hz 只读 `/proc` 采样共 `354` 条（`0` 丢帧、`1,634,785 B` <= `10 MiB`）完成物理 RAM 归属：触发前存活末帧（`idx=347`）整树 `Pss = 11,558.697 MiB`，其中 **`fast_livo` 占 `11,210.132 MiB`（`97.0%`，`Anonymous 11,199.883 MiB`）**，其余进程均平稳有界；退出后 2 s 内 `MemAvailable` 回升 `+11,446.832 MiB`。早段（`0–150 s`）与晚段（`150–287.15 s`）`fast_livo` 均以 `+32.61 → +33.01 MiB/s` 墙钟线性增长，同期 `Sparse Map Size` 桶增速放缓 `4.5×`（`+397.39 → +87.86` 桶/s）。`287.45 s` 后区段与 `fastlivo_mapping` C++ 内部具体容器仍为 `not_measured`/`unknown`，B1/GPU 继续禁止。

独立只读 Reviewer 子代理（`f31e0fb3-6101-4432-8fcb-cf94f4be86fc`）裁定 `ACCEPT WITH ERRATA`（4 项勘误已全部在报告订正闭合）；Architect checkpoint `ok`（核心文件/flags 无变更）。[前轮 progress 归档](progress_oxf_ram_obs_before_close_20261118.md)。
