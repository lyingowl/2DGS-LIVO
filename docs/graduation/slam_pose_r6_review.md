# SLAM-POSE-R6 独立复核与 Architect Checkpoint

2026-12-01 · 独立只读审查与工程检查由 Codex（`codex_ask`, `read-only`）完成。**结论：接受负结果（ACCEPT NEGATIVE RESULT），不晋级 `--map_loc_sidecar`。**

## 科学复核摘要

1. **晋级门槛核对**：两项预注册门槛未通过——在 68 个共同源时间戳（全部匹配 `D02_GT.tum`）上，基线与旁路组平移 ATE RMSE 均为 `12.670 cm`（变化 `+0.0000115%`，未达降低 `>= 5%` 门槛）；`fixed40` 留出集全图平均 PSNR 由 `16.875 dB` 降至 `16.642 dB`（`−0.233 dB`，未达不劣于 `−0.10 dB` 门槛）。
2. **其余检查通过**：主 RPE（`rpe_delta_sec=2.0 s`，62 对，≥50 对）平移（`1.3600 m`）与旋转（`7.4901 deg`）均未上升；140 s 有效更新数 `2,909 -> 3,130`（`+7.60%`）；两臂 `leak_audit` 均为 `clean`（0 泄漏）、发布序列均为 `11,196` 条一致记录；`trajectory_refined.tum` 与 `trajectory_raw_odom.tum` 字节级一致；全 78 帧旁路输出与原始里程计最大差仅 `3.59e-7 m / 1.63e-8` 四元数，4/78 帧非空历史路标时间戳均严格早于查询帧（`causal_violations = 0`）；整卡显存峰值 `1,757 / 1,337 MiB`（基线）与 `1,833 / 1,391 MiB`（旁路）均 ≤`6,144 MiB`，可信度 P95 分别为 `13.85 / 13.83 ms <= 20 ms`，总耗时 `441.436 s <= 1,080 s`。
3. **勘误闭环**：独审指出的四项报告表述收窄要求（区分 77/78 准入关键帧与 68 共同匹配帧口径、如实记录路标确认与第 4 帧 337.18 ms 事实并将稀疏归因标为推测、将 0 接受率限定为验证安全回退而非前端稳定性结论、将硬件遥测与运行前 CPU 测试证据区分）及 `--map_loc_sidecar` 标签由 `experimental` 改为 `rejected` 均已在结案提交前同步修订。

## Architect checkpoint

```text
Architect checkpoint — SLAM-POSE-R6 — 2026-12-01
metrics: train_slam lines 7542→7544, longest fn 3059→3059, flags 277→278, scripts 401→402
new flags: --map_loc_sidecar [SLAM-POSE-R6, rejected]
dead/duplicated code found: confirm_views_min and _worker_done removed at close; none remaining
verdict: waiver(+2 train_slam.py lines for the default-off CLI declaration; training() unchanged)
```
