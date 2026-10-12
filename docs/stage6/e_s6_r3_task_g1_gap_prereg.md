# E-S6-R3 Task-G1 预注册：live 与 replay 每迭代耗时差距的最小归因消融

状态：**已冻结（2026-10-11，用户裁定"先做一"）**。依据：`e_s6_r3_live_replay_gap.md` §3 的最小集合。只用于归因，**不产生可交付配置，不入 `paper_evidence.md`**。

## 1. 假设
- H-G1：live 比 replay 慢，主要原因是在线点云摄入线程（采样、3×3×3 Python 去重、extend）与训练线程并发。
- 反面：冻结在线 extend 后，live 仍然远慢于 replay。那么主因在 ROS 回调、点云解析、FAST-LIVO2 同机负载或其他 live 专属路径。

## 2. 臂（各 1 run，串行，seed 0）
| ID | 路径 | 命令要点 |
|---|---|---|
| gap_a0 | live | `s6_run_online.py --run-id gap_a0 --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --seed 0`（等于 rb_diag030 去掉 `--prep-call-detail`） |
| gap_a1 | live | gap_a0 + `--freeze-map`（透传 `--freeze_map_after_bootstrap`；采样和 ROS 回调保留） |
| gap_r1 | replay | `train_slam.py --offline_replay_dir output/s6/r3q0_run001/replay --replay_ingest_every_n_iters 8 --iterations 2000`，掩膜、诊断开关、`--use_epoch_dedup`、`--timing_detail_sample_every 4` 与 live 相同 |

- R1 选 `r3q0_run001`：它与 live 同为 Dynamic01.bag 源，有 489 个关键帧。
- R1 不发布动态体素：replay 下没有 ROS master。

## 3. 指标（预先固定）
- 主指标：`loss_log.csv` 中 `iteration ≥ 200` 的 `iter_total_sec` 中位数，单位 ms，记作 T(arm)。
- 辅助指标：`[TIMING_DETAIL]` 中 raster_gpu_event、backward_gpu_event、render_post_wall、render_prep_wall 的中位数（iteration ≥ 200）；高斯数中位数；ingest 的 `extend_disabled` 计数。

## 4. 判据
- 解释比例 f = (T(a0) − T(a1)) / (T(a0) − T(r1))。
- f ≥ 0.7：H-G1 成立，摄入线程是主因，下一步做"保留语义的去重向量化"。
- 0.3 ≤ f < 0.7：部分成立，剩余部分转 nsys 剖析。
- f < 0.3：H-G1 不成立，转查 live 专属路径。
- 有效性前提：
  - gap_a1 日志中 `ext_off` 大于 0；
  - gap_a0 的 `ext_off` 等于 0；
  - 三个臂的 `iter_total` 样本数都 ≥ 300。
  不满足任一条，该臂无效，不判定。
- 已知混杂：A1 的高斯数不增长，每迭代工作量会变小。所以要同时报告高斯数中位数，并在相近高斯数下对比分段耗时，不把 f 全部归因于线程争用。

## 5. 停止条件
3 个 run 跑完即停。不追加 seed，不改阈值。
