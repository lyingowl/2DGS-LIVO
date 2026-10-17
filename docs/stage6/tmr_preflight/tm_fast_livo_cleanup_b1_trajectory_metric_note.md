# B1 轨迹"工程差异"指标的自一致性反例（只读 CPU 复核）

**结论：反例成立，指标不满足自一致性，0.066 m 应撤回。** 用当前 `scripts/tm_fast_livo_cleanup_b1_analyze.py` 的 `trajectory_engineering(off, off)`（同一目录两次）复现出 **max=0.0399855 m、p95=0.0217830 m**，与 `off_only_metrics.json` 完全一致。根因是轨迹日志每个时间戳有两行（LIO/VIO 共用同一 lidar 时间），而 `np.interp` 在重复时间点取**后一行**，所以同一文件自比较也会出现偏差。由此，OFF/ON 的 **0.0662478 m**（及 p50 0.0083895 / p95 0.0242489 / mean 0.0097549）不可作为有效测量，建议撤回；本轮定位仍未验证。

## 复现（未改代码、未回放、未重算地图）

```bash
/usr/bin/python3 - <<'PY'
import importlib.util
spec = importlib.util.spec_from_file_location('b1a', 'scripts/tm_fast_livo_cleanup_b1_analyze.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
root = 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
print(m.trajectory_engineering(root+'/off', root+'/off')['position_difference_m'])
print(m.trajectory_engineering(root+'/off', root+'/on')['position_difference_m'])
PY
```

| 调用 | n | p50 | p95 | max | mean | endpoint |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `off, off`（自比较） | 1185 | 0.0 | 0.0217830 | **0.0399855** | 0.0048699 | 0.0 |
| `off, on`（当前报告值） | 1185 | 0.0083895 | 0.0242489 | **0.0662478** | 0.0097549 | 0.0016325 |

`off_only_metrics.json` 的自比较块与第一行逐位相同，说明该文件确实来自同一路径两次调用。

## 机制：重复时间戳 + 插值取后一行

- `off/fastlivo_mat_out.txt` 共 1185 行，**592 个重复时间戳**，1184/1185 行处于"同时间戳两行"的配对中；其中 **465 对的两行位置不同**。
- 最大对内差为 **0.0399855 m @ t=7.31038 s（第 280/281 行）**，与自比较的 max **完全相等**（已逐位核对）。
- `np.interp` 在重复 `xp` 上取后一行：同一时间点返回 x=2.4127，而该对为 `[2.41691, 2.4127]`；于是每对的"前一行"被拿去和后一行比，自比较非 0。
- 产生两行的代码原因：`fout_out` 在 `handleLIO()` 与 `handleVIO()` 各写一行，且都用同一个 `LidarMeasures.last_lio_update_time`（VIO 包沿用上一条 LIO 时间），所以每个同步包产生 LIO/VIO 两行、时间相同、状态略有差异。
- 去重（同时间戳保留后一行）后 593 行，**自比较 max=0.0**，确认偏差全部来自这一机制。

## 对当前 OFF/ON 数字的影响与撤回建议

- 1184/1185 个 OFF 采样点都落在重复时间戳上；每个差值都取决于"取哪一行 OFF"以及 ON 侧 `np.interp` 的后一行选择，指标定义因此不唯一。
- 去重旁证（保留后一行，**未采纳**）：OFF/ON max 仍为 0.0662478，p50 0.0067376、p95 0.0212568、mean 0.0079283（n=593）。也就是说 max 未必是纯伪影，但 p50/p95/mean 明显被污染（p50 0.00839→0.00674，p95 0.02425→0.02126）。
- 建议：从 `analysis/summary.md:48`、`analysis/analysis.json:135`、`analysis/paired_summary.json:135`、`analysis/reviewer_handoff.json:80` 撤回 `position_difference_m`（0.0662/0.0242/0.0084）及 `off_only_metrics` 的自比较块；保留 `ate_status=unverified`，**不要**用去重后的数字替换成本轮新结论。工程差异数字不得用于任何定位或清理收益推断。
- 本 note 只读，未修改上述任何文件。

## 最小将来修法（本轮不执行）

1. `load_traj` 入口强制时间严格递增；对重复时间戳给出并冻结一条显式规则（只保留 LIO 行 / 只保留 VIO 行 / 后一行覆盖），不得依赖 `np.interp` 的重复点行为。
2. 增自一致性门：每次生成 `position_difference_m` 前先跑同臂自比较，`max` 必须为 0（或 <1e-9），否则该字段标为 invalid 并不输出数值。
3. 两臂包数一致时可按包序号配对；不一致再退回"去重后严格单调时间"的时间连接，并记录采用的行规则。
4. 报告中注明保留的是 LIO 还是 VIO 行，保证数字可复现。

## 边界

未触碰定位外参、未计算 ATE；未重算地图 census、未回放、未改源码/plan/报告；仅对既有轨迹日志调用两次 `trajectory_engineering`。`roi_alignment()`（`:322`）使用同一 `np.interp` 模式，本轮未核其 query 时刻是否与重复 stamp 重合，按指示不展开。
