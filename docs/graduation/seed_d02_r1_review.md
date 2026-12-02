# SEED-D02-R1 独立复核与 Architect Checkpoint

2026-12-02 UTC · 独立只读审查与工程检查由 Codex（`codex_ask`, `read-only`）完成。**结论：PASS WITH ERRATA（四项报告口径收窄已于结案前同步修订）。**

## 科学复核摘要

1. **复算与门禁核对**：独立运行 `scripts/seed_d02_r1/analyze.py output/graduation/seed_d02_r1` 与已存档 `analysis.json` 字节级一致，全部 9 项运行与对比核查通过。6 组训练与 6 组端点评测耗时 `1,155.793 s`（上限 `1,560 s`），11,196 条发布摘要全同，40 帧 PSNR/SSIM/LPIPS 全部有限，全部离窗快照完整评估且 `missing_bag_frames = 0`，`leak_audit` 均为 `clean`（0 泄漏），`trajectory_refined.tum` 与 `trajectory_raw_odom.tum` 字节级一致。
2. **核心数据核验（3 种子 `mean ± SD`，`ddof=1`）**：
   - 离窗遗忘 $\Delta_{\mathrm{forget}}$：`B0` `1.332 ± 0.334 dB` → `BDG` `0.058 ± 0.083 dB`，配对差 **`−1.275 ± 0.360 dB`**（`−0.862 / −1.525 / −1.437 dB`），零回放率降 `−7.66 ± 5.14 pp`；
   - 140 s 有效更新率：`B0` `22.91 ± 0.50` → `BDG` `24.44 ± 0.80 次/s`（中位 `24.09`，配对 `+6.71% ± 4.45%`）；`CRED` P95 分别为 `12.67 / 13.37 / 11.39 ms <= 20 ms`；
   - `fixed40` 全图 PSNR：`B0` `16.853 ± 0.114` vs `BDG` `16.573 ± 0.176 dB`（配对 `−0.281 ± 0.155 dB`），距 `DEC-014` `22.0 dB` 线分别为 `−5.147` 与 `−5.427 dB`。
3. **勘误闭环**：按独审意见已在结案前于 `seed_d02_r1_report.md` 同步修订：（1）将标题收窄为“3 个 D02 成对种子均降低离窗遗忘均值”并注明快照数差异与组合对比边界；（2）将“同规模”改为“以同种子 `B0` 终点高斯数为上限”，明确区分 9 项对比检查与 `DEC-014` 22 dB 线；（3）补齐零回放百分点、框内 PSNR、其余中位数与逐种子差值，并限定显存下降指“3/3 训练采样峰值”；（4）将 `test_seed_rng.py` 结论收窄为“两两产生不同采样输出”。

## Architect checkpoint

```text
Architect checkpoint — SEED-D02-R1 — 2026-12-02 UTC
metrics: train_slam lines 7544→7544, longest fn 3059→3059, flags 278→278, scripts 402→403
new flags: none
dead/duplicated code found: check_gpu_summary duplicates the CLOUD-BATCH-R1 telemetry check (kept locally for per-batch emit target); _analyze_arm (164 lines) split into _verify_arm_gates (81 lines) + _analyze_arm (93 lines) (<= 93 lines each) at close
verdict: refactor-needed
```
