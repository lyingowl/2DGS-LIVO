# T-S6-R3-Q1 smoke 原始产物（离线 replay，短程；B-1/B-2 修复后重跑）

**用途**：机制冒烟（200 iters / 32 关键帧 / full-only / seed 0）；非正式验收数据。
正式 run 与验收结论见 `docs/stage6/e_s6_r3_q1_report.md`。

## 命令（配对；仅差 `--prequential_eval`）

```bash
conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/r3q1_smoke_prequential \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_start_keyframe 0 --replay_max_keyframes 32 \
  --img_width 320 --img_height 240 --seed 0 --iterations 200 --test_every 8 \
  --prequential_eval --prequential_window_size 8 --prequential_run_id r3q1_smoke
conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/r3q1_smoke_control \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_start_keyframe 0 --replay_max_keyframes 32 \
  --img_width 320 --img_height 240 --seed 0 --iterations 200 --test_every 8
```

## 结果摘要

| 项 | 值 |
|---|---|
| 触发帧 | 28/28（`evaluated=28 selected=28 optimized=28 skipped=0`） |
| 事件 | `order_violations=[]`、`duplicate_evaluations=[]`、`all_first_events_are_eval=true` |
| B-1 字段 | 每行 `snapshot_mode=training_lock`、`map_epoch`、`n_gaussians_eval` |
| B-2 输出 | `prequential_outcomes.csv` 28 行（optimized=28，skipped=0） |
| 窗口汇总 | 3 完整窗（8 帧/窗）+ 1 残窗（complete=0） |
| uid 映射 | 28/28 与 replay manifest 一致（`uid_map_consistency.json`） |

## 开销（配对，§O4b 口径；短程）

| 指标 | 序贯 ON | 序贯 OFF | Δ（ON−OFF） | 预算 | 判定 |
|---|---|---|---|---|---|
| FPS | 59.10 | 64.18 | −5.08 Hz | <0.5 Hz | 超线（短程） |
| `iter_ms_mean` | 16.8 | 15.5 | +1.3 ms | <2 ms | ✓ |
| 完整墙钟 | 3.38 s | 3.12 s | +0.26 s | <5 s | ✓ |

**说明**：短程 smoke 的前置评测开销集中，不能外推；正式 120 s 对照见 Q1 报告 §1.3。
