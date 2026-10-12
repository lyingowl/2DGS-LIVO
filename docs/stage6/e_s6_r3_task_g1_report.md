# E-S6-R3 Task-G1 结果：live 与 replay 每迭代耗时差距归因

日期：2026-10-11。依据冻结预注册 `e_s6_r3_task_g1_gap_prereg.md`，汇总 `docs/stage6/s6_g1_summary.json`。只用于归因，不入 `paper_evidence.md`。

## 1. 有效性（§4）

| 条件 | 结果 |
|---|---|
| gap_a1 `ext_off` > 0 | 满足（5097） |
| gap_a0 `ext_off` = 0 | 满足 |
| 各臂 `iter_total` 样本 ≥ 300 | **不满足**：a0 = 161，r1 = 181，a1 = 481 |

样本数门槛设错了：`loss_log.csv` 每 10 次迭代才记一行，120 s 窗口的 live run 到不了 300 行。这是预注册本身的错误，但按 §4 原文，**a0 与 r1 无效，不作判定**。下面的数值只作描述性证据，不改写门槛。

## 2. 数值（iteration ≥ 200 的中位数）

| 臂 | iter_total ms | raster GPU | backward GPU | render_post | 高斯数 | TIMING_DETAIL 样本 |
|---|---|---|---|---|---|---|
| gap_a0 live | 47.3 | 4.49 | 11.87 | 5.56 | 36.7K | 1606 |
| gap_a1 live + 冻结 extend | 20.1 | 0.61 | 5.00 | 1.55 | 10.8K | 4801 |
| gap_r1 replay | 16.9 | 0.85 | 6.92 | 1.34 | 146.5K | 1801 |

描述性的 f = (47.3 − 20.1) / (47.3 − 16.9) = 0.895。

## 3. 解读（描述性）

- 冻结在线 extend 后，live 每迭代耗时从 47.3 ms 降到 20.1 ms，接近 replay 的 16.9 ms。
- 预注册已知的混杂确实存在：A1 的高斯数只有 10.8K，A0 是 36.7K。
- 但 replay 有 146.5K 高斯，raster 仍只要 0.85 ms；A0 只有 36.7K，却要 4.49 ms。可见 live 下 GPU 分段变慢不是高斯数造成的，与"后台摄入线程争用"一致。具体是 GIL 还是 CUDA 流争用，本实验无法区分。
- gap_a1 收尾时 train_slam 不响应 INT，runner 强杀了 2 个进程（`force_killed=[57769, 57777]`），之后没有残留。新的 `stop()` 按设计生效。

## 4. 局限
每臂 1 个 run；样本门槛不满足；A1 改变了训练语义；没有 CPU/GIL 剖析。
