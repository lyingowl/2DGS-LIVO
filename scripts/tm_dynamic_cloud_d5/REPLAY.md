# D5 录制与 CPU 回放

录制默认关闭：`detector_node.py --record-dir` 默认为空；只有显式传入目录才写盘。回放使用同一 C++ core，不需要 ROS master、FAST-LIVO2 或 bag。

## 录制目录

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | core 实际参数、点云布局、帧/点计数、会话、warm-up、源时间说明 |
| `frames.jsonl` | `scan_id`、`recv_unix`、world `origin`、位姿匹配方法与 `dt`、header、session、core 计数、online confirmed、publish 决策 |
| `points.bin` | 完整 world XYZ，little-endian `<f4>`，连续存放 |
| `skipped.jsonl` | 门控拒绝、重复、被替换的 pending 扫描 |
| `events.jsonl` | node start/stop、warm-up clear |

`frames.jsonl` 不存完整旋转；完整位姿见 `output/s6/tmr_preflight/b2_r5/on/fastlivo_mat_out.txt`。

## 基准回放（无参数覆盖）

```bash
python3 scripts/tm_dynamic_cloud_d5/replay_offline.py \
  --record-dir output/s6/tmr_preflight/b2_r5/on/recording \
  --out /tmp/b2r5_replay
```

## 可选覆盖

覆盖 core 参数时单列，例如：

```bash
python3 scripts/tm_dynamic_cloud_d5/replay_offline.py \
  --record-dir output/s6/tmr_preflight/b2_r5/on/recording \
  --out /tmp/b2r5_replay_hits4 --set confirm_hits=4
```

`config_overrides` 会记录覆盖项，`core_config_effective` 记录实际生效值。

## 按格查询

```bash
python3 scripts/tm_dynamic_cloud_d5/replay_offline.py \
  --record-dir output/s6/tmr_preflight/b2_r5/on/recording \
  --out /tmp/b2r5_replay_query \
  --query-cell 62,18,45 --query-window 0,15
```

`--query-cell` 可重复，也可用 `--query-xyz X,Y,Z`；每个查询格额外做一遍确定性回放，只输出该格的 free/occupied/seed/candidate/hit/confirmed 逐扫描快照。`--query-window` 相对首帧 `recv_unix`。

## 口径

- free 槽位上限 4、hit 槽位上限 8，均按最旧替换；查询里的“4 个 free”是确认时保留槽位快照，不是 free 历史总扫描数。
- 一致性比较覆盖录制的 16 项 core 计数；4 项 `n_truncated_*` 未录制，不在比较内。
- 查询 trace 是每个扫描的真实 core 快照，不是从末态反推。
