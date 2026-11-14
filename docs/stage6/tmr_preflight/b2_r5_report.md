# B2-R5 通用录制/CPU 回放与一次真实 Dynamic01 采集

日期：2026-10-28。本轮执行一次真实 Dynamic01 0–15 s、1×、清理 ON 采集（唯一 bag 运行）；保留改动前 dirty 工作，本轮增量见 `task.patch`/`native_task.patch`。检测/清理参数、默认值、`WARMUP_SEC` 未改。
## 能力与命令

- 录制默认关闭：`detector_node.py --record-dir` 默认空；trace 仅在显式设格时生效。
- `frames.jsonl` 存 core 消费的 world XYZ、origin、`recv_unix`、`scan_id`，以及位姿匹配方式和 `dt`；不存完整旋转。完整位姿另见 `on/fastlivo_mat_out.txt`。
- 点云在 `points.bin`（`<f4>`），另有 `skipped.jsonl`、`events.jsonl`；格式见 `scripts/tm_dynamic_cloud_d5/REPLAY.md`。
- 回放只对指定格做额外 pass，逐扫描记录 seed/candidate/hit/free/occupied/confirmed；free 槽位上限 4，hit 上限 8。

```bash
python3 scripts/tm_dynamic_cloud_d5/replay_offline.py \
  --record-dir output/s6/tmr_preflight/b2_r5/on/recording \
  --out /tmp/b2r5_replay
```

可选覆盖（基准命令不带 `--set`）：`--set confirm_hits=4`，会写入 `config_overrides`。
## 真实采集

| 项 | 数值 |
| --- | ---: |
| 有效输入 | 291 帧 / 1,400,388 点 |
| `points.bin` | 16,804,656 B |
| `skipped.jsonl` | 290 行 |
| online confirmed 非空帧 | 163 |
| 退出码 / errors | bag/D5/FAST-LIVO2 0/0/0；core/late/publish 0/0/0；wall 22.21 s |

warm-up 清票：scan ID 0（源相对 0.3527 s，帧序号 0）、scan ID 238（6.283 s，帧序号 119）；header elapsed 6.014 s。`[0,119]` 是帧序号，不是 scan ID。
## CPU 回放一致性

| 检查 | 结果 |
| --- | --- |
| 帧数 | 291 / 291 |
| 输入顺序 | 一致 |
| confirmed 逐帧差异 | 0 帧；对称差总和 0 |
| core 计数 | 比较录制的 16 项，差异 0 |
| published 结果 | 0 差异 |
| warm-up 状态 | 0 差异 |

另有 4 项 `n_truncated_*` 未录制，不在上述 16 项比较内；Reviewer 独立重算均为 0。Reviewer 的 plain 回放 summary 归档在 `review_evidence/plain/`（非 Coder 测试）。
## 按格查询

| 格 | 首次 occupied | 确认时 free 槽位（上限 4） | hits | 首次 confirmed |
| --- | --- | --- | --- | --- |
| `[62,18,45]` 静态 | scan 6，0.2185 s | 274, 278, 290, 292 | 296, 300, 310 | scan 310，7.8138 s |
| `[43,1,25]` 人物 | scan 382，9.6106 s（3 点） | 370, 374, 378（3/4） | 382, 386, 390 | scan 390，9.8108 s |

静态格 4/4 是确认时的保留槽位快照，不是 free 历史总扫描数；窗口内独立 free 扫描共 58。人物格 3 次 hit 约 0.20 s 内确认，离场后该格重新出现 free（如 scan 422）。静态/人物真值与 `replay/query_*.jsonl` 一致。

## 标签核对（本轮运行）

| 标签 | D5 seq | 源相对 s | confirmed 点 | static | person | unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 s | 310 | 8.0859 | 12 | 2 | 0 | 10 |
| 10 s | 390 | 10.0878 | 30 | 1 | 3 | 26 |
| 12 s | 470 | 12.0916 | 40 | 0 | 0 | 40 |
| 合计 | | | 82 | 3 | 3 | 76 |

全窗口 163 条 confirmed 消息、2771 点、956 格；`unknown = all_confirmed − static_valid − person_valid`。8 s 第一静态点的 seq/格与 R4 相同；12 s 为 40 点、10 s static=1，与 R4 的 30/0 不同，未为对齐重跑。

## 边界与产物

- 未修 R4 单点；未为复现调参；不评价地图/定位收益，H6 及旧判断不变。
- 报告：`docs/stage6/tmr_preflight/b2_r5_report.md`；审查：`docs/stage6/tmr_preflight/b2_r5_review.md`。
- 数据：`output/s6/tmr_preflight/b2_r5/on/`；回放：`replay/`；分析：`analysis/summary.json`、`analysis/label_check/`；diff：`task.patch`、`native_task.patch`。
