# E-S6-R2 阶段 3 补充：不同 seed 配对复现（回应 review §BJ）

**状态**：补充复现完成（2026-09-28）。**不改变阶段 3 正式验收「未通过」判定**，
不追认/不覆盖原结果，不改判 H6，不解锁阶段 7，不写入 `docs/paper_evidence.md`。
**依据**：`review.md` §BJ（2026-09-28）指出「四个正式 run 的 seed 均为 0，独立
进程 ≠ 不同 seed；需澄清或补真正不同 seed 的重复」；`e_s6_r2_phase3_prereg.md` §2。
**执行方式**：按用户 2026-09-28 裁定的推荐方案——**新增不同 seed 配对 run**
（保留原 seed=0 证据），runner 新增 `--seed` 透传。

---

## 1. seed 口径澄清（§BJ 要求）

- 原阶段 3 四个 run（`phase3_base_r1/r1/base_r2/r2`）为**独立进程、独立运行**，
  但 `train_slam.py --seed` 均取默认值 **0**；预注册文字「不共享 seed/初始状态」
  指的是独立进程/独立运行，未使用不同 seed——此处按要求澄清。
- 本补充新增 `--seed 1` 的**配对复现**：`phase3_base_r1_seed1`（基线）与
  `phase3_r1_seed1`（`--use_epoch_dedup`），与 seed=0 对同规格（sim 时钟、
  Dynamic01.bag + FAST-LIVO2 同机、T1+60 s、同评估计划），`slam_cfg.json` 与
  `s6_run_meta.json` 均记录 `seed=1`。

| 臂 | run-id | seed | 开关 | 原始产物 |
| --- | --- | --- | --- | --- |
| 基线 | `phase3_base_r1_seed1` | 1 | 关 | `docs/stage6/s6_phase3_base_r1_seed1_raw_results/` |
| 优化 | `phase3_r1_seed1` | 1 | `--use_epoch_dedup` | `docs/stage6/s6_phase3_r1_seed1_raw_results/` |

---

## 2. 结果（seed=1，配对）

| 指标 | 基线 seed1 | 优化 seed1 | seed=0 对照（base/opt） |
| --- | --- | --- | --- |
| 窗口 FPS 中位（含停顿） | 14.2 | **17.3** | 14.2–14.5 / 17.1–17.2 |
| 稳态 FPS 中位（非零） | 14.2 | **17.4** | 14.2–14.5 / 17.4–17.6 |
| 完整墙钟 T1→end | 133.5 s | 133.5 s | 133.5–133.6 s |
| 完成迭代数 / 总吞吐 | 1380 / 10.34 /s | 1850 / **13.86 /s（+34.1%）** | 1340–1350 / 1820–1860（+34.8~38.7%） |
| iter1000 停顿（0 FPS / 时长） | 8 / 35.3 s | 7 / 30.2 s（落窗内） | 9 / 40.2 s / 7–8 / 30–35 s |
| `iter_total` 中位 / p90 / p99 / max | 67.4 / 98.5 / 113.4 / 218.6 ms | 42.6 / 83.7 / 111.4 / 183.9 ms | 60.9–63.6 / 41.7–42.6 ms（中位） |
| `lock_wait` 中位 / p90 | 31 / 57 ms | **0 / 9 ms** | 29–30 / 57–58 ms → 0 / 9–10 ms |
| `render` 段中位 / `raster` | 45 / 7 ms | 23 / 7 ms | 43–45 → 23–24 ms |
| held-out iter1000 PSNR | 13.799 | 13.140（**−0.659 dB**） | 13.492–13.692 → 13.076–13.141（−0.42/−0.55 dB） |
| held-out SSIM / LPIPS | 0.531 / 0.708 | 0.514 / 0.726 | 同量级 |
| 点数 @300/600/900/1200 | 21360/18261/28142/40998 | 19427/16045/22990/37424 | 优化臂一致少 ~10–12% |
| 接受点/次 extend | 48.4 | 50.9 | 48.1–48.9 / 48.8–49.6 |
| 守恒覆盖率（+2 ms） | 69.5% | 57.7% | 68.8–69.3% / 57.5–59.0% |
| 聚合 `Σexcess` vs `Σnonlock` | 3729≤4640 | 746≤3196 | 均 covered |
| 有效未覆盖量（占超额） | 234 ms（6.3%） | 0 ms（0.1%） | 247–350 / 0.7–35 ms |
| `recheck_n`（Arm D 生效证据） | 0 | ≥1 | 0 vs ≥2 |
| 门槛③（hz / stamp / frame_id） | 0.305 Hz / 10 严格递增 / `camera_init` | 0.352 Hz / 10 严格递增 / `camera_init` | 同 |
| 门槛④峰值显存 / OOM | 1460 MiB / 无 | 1338 MiB / 无 | 1427–1479 / 1381–1483 |

---

## 3. 结论

1. **不同 seed 复现了 seed=0 的结论**：优化臂 FPS 17.3–17.4 <18（seed=0：
   17.1–17.6）；总吞吐 +34.1%（seed=0：+34.8~38.7%）；`lock_wait` 31→0 ms；
   质量守卫 PSNR −0.659 dB（seed=0：−0.42/−0.55 dB），均 ≤1.0 dB；守恒覆盖率
   57.7% 仍 <70%（按预注册 §5 降级登记，有效未覆盖量 0 ms）。
2. **阶段 3 判定不变**：**未通过（门槛①）**；本补充不改变该判定，也不构成新的
   通过/失败门控；不同 seed 数据支持「收益可重复于两次配对运行、但低于 18 FPS
   工程目标」的窄结论（§BJ 允许的窄结论范围）。
3. **质量结论边界不变**：held-out 为同测试帧集合的单次评估；不同 seed 只增加了
   一次独立重复，仍不构成统计意义上的多 seed 质量等价证明。
4. **后续**：按预注册 §6 仍回 `plan.md §12.7` 由 Planner/用户裁定下一步方向；
   不倒推门槛、不改判 H6、阶段 6 维持关闭（未通过）、阶段 7 不解锁。

---

## 4. 复算命令

```bash
conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_render_breakdown.py \
    --run phase3_r1_seed1 --out output/s6/s6_phase3_r1_seed1_breakdown.json
grep "ITER 1000\] Evaluating test" docs/stage6/s6_phase3_r1_seed1_raw_results/train_stdout.log
```
