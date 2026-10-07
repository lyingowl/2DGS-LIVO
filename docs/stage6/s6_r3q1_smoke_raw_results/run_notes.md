# T-S6-R3-Q1 smoke 原始产物（离线 replay，短程）

**用途**：验证序贯评测挂点端到端可运行、顺序/唯一性、uid 映射与开销初测。
**非正式验收数据**：200 iters、32 关键帧静态切片、无掩膜（full-only）、单 seed；
正式 run 须按 plan §12.8.12（live + replay 各 ≥2 独立 run、≥60 s 稳态窗口）执行。

## 命令（两次配对；仅差 `--prequential_eval`）

```bash
# 序贯 ON
conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/r3q1_smoke_prequential \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_start_keyframe 0 --replay_max_keyframes 32 \
  --img_width 320 --img_height 240 --seed 0 --iterations 200 --test_every 8 \
  --prequential_eval --prequential_window_size 8 --prequential_run_id r3q1_smoke
# 序贯 OFF（同 seed/输入/迭代）
conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/r3q1_smoke_control \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_start_keyframe 0 --replay_max_keyframes 32 \
  --img_width 320 --img_height 240 --seed 0 --iterations 200 --test_every 8
```

## 结果摘要

| 项 | 值 |
|---|---|
| 触发帧 | 28/28（28 train 帧各一次；`evaluated=28 trained=28`） |
| 事件序列 | 28 eval + 200 train = 228；`order_violations=[]`、`duplicate_evaluations=[]`、`all_first_events_are_eval=true` |
| eval_ms（warm） | 中位 2.54 ms、p90 3.00 ms、max 32.81 ms（首帧 JIT/冷启动）、合计 102.8 ms |
| psnr_full | 中位 11.43 dB、min 9.06、max 13.54（此为 200 iter 短训，非 Q1 结论） |
| 窗户汇总 | 3 个完整窗（8 帧/窗）+ 1 个残缺窗（4 帧，complete=0） |
| uid 映射一致性 | 28/28 行与 replay manifest 逐帧一致（header_ts 原值、image_md5）——`uid_map_consistency.json` |

## 开销（配对，§O4b 口径）

| 指标 | 序贯 ON | 序贯 OFF | Δ（ON−OFF） | 预算 | 判定 |
|---|---|---|---|---|---|
| FPS | 62.76 | 65.31 | **−2.55 Hz** | <0.5 Hz | **超线（短程）** |
| `iter_ms_mean` | 15.9 | 15.2 | **+0.7 ms** | <2 ms | ✓ |
| 完整墙钟 | 3.19 s | 3.06 s | **+0.13 s** | <5 s | ✓ |

**说明**：ΔFPS 超线源于本 smoke 的前置开销（28 次评测集中在前 ~30 iter、占 14% 迭代）
与极短基线；`iter_ms_mean` 与墙钟均在预算内。正式 run 必须用 ≥60 s 稳态窗口重测并
按 plan §12.8.12.2 报告；**不得**用本短程数字声称开销合规或不合规。

## 文件哈希

见 `overhead_comparison.json` 的 `sha256` 字段（生成于全部文件就绪后）。
