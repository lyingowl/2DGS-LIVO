# B2-R5 独立审查（2026-10-28）

范围：本轮 R5 增量（对照 `baseline/`）、唯一一次真实 ON 采集、CPU 复核。未做真实 bag/ROS/GPU 回放，未改 plan、检测代码/参数、raw/标签、Coder 报告。

## 裁定

**需修正（仅文档，无代码阻断）。** R5-1/2 通用能力满足。R5-3 单点未修属于计划可选项，不计主任务失败。

## R5-1/2 验收

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 录制默认关闭 | 满足，`--record-dir` 默认空 | `detector_node.py` 参数定义 |
| 保存 core 实际输入 | 满足：世界 XYZ、origin、recv_unix、scan_id、header_ts、session、warm-up 状态 | `on/recording/frames.jsonl`、`points.bin` |
| CPU 调同一 core | 满足，`.so` sha `1eb5c717…` 与清单一致 | `replay/replay_summary.json` |
| 291 帧 confirmed/published/warm-up 差异 | 均为 0；core 计数差异 0 | `replay/replay_summary.json`、`replay/frame_diff.csv` |
| 参数覆盖有效 | 真实数据 `--set confirm_hits=4`：effective=4，确认帧 163→147 | 本审查 CPU 复核 |
| 查询来源 | 真实 core 每扫描 trace 快照，union 重建 free 历史，非从末态推断 | `replay_offline.py` `run_pass` |

## 独立复核（CPU/数据）

- 无覆盖回放（8 s，输出 `/tmp/opencode/b2r5_review_plain/`）：291 帧，confirmed 差异 0，counter 0，published 0，warm-up 0，清票帧 `[0,119]`。
- `points.bin` 16,804,656 B = 1,400,388 × 12 字节；偏移连续；scan_id 唯一。
- 标签计数与 `analysis/summary.json` 一致：8 s 2/0/12，10 s 1/3/30，12 s 0/0/40，合计 static3/person3/unknown76。
- 样例数值与 `replay/query_*.jsonl` 一致（静态 296/300/310，free 274/278/290/292；人物 370/374/378 free，382/386/390 hit）。
- bag 只启动 1 次：`on/bag.log` 单次 Opening；`attempts/previous_1793241514` 为 roscore 探测失败，无 bag.log。`exit.json` ok，wall 22.21 s。
- 增量：`detector_node.py`/`core_binding.py`/`.cpp/.h` 仅新增观测与录制代码；`DEFAULT_CONFIG` 与 `WARMUP_SEC` 块与 baseline 相同。
- native：`noteSourceStamp` 在 `stateEstimationAndMapping()` 之后，发布时 `last_lio_update_time` 为当前扫描、`last_source_stamp_` 为上一完成水位；仅日志，不入 gate。头文件实际在 `include/dyn_cleanup.h`。

## 实质风险（不阻断）

1. 录制的是 origin 与 pose 匹配方式/dt，不是完整旋转。core 只消费 origin，因此满足 core 可重放需求；完整 odom 不在 recording 内，见 `on/fastlivo_mat_out.txt`。报告不得写成“录制全部原始 odom”。
2. free 槽位上限 4、hit 上限 8，按最旧替换。“确认时 4 个 free”是保留槽位快照，不是总数；历史由逐扫描快照重建，结论成立但需注明。
3. core 比较只覆盖录制的 16 个字段；4 个 `n_truncated_*` 未录制（CPU 重算为 0）。

## 必要文档修正（报告 `b2_r5_report.md`）

1. 开头“未新增真实回放”“未改已有未提交工作”改为：执行一次真实 0–15 s ON 采集（唯一 bag 运行），保留改动前 dirty 工作，本轮增量见 `task.patch`/`native_task.patch`。
2. 末尾“本轮未增加真实数据”删除或改为“真实 bag 本轮 1 次”。
3. 第 52 行 warm-up 时间错误：扫描 0 源相对 0.353 s，扫描 238 源相对 6.283 s（header elapsed 6.014 s）；`[0,119]` 为帧序号。
4. 第 35 行示例含 `--set confirm_hits=4`：基准命令去掉该参数；覆盖命令单列为可选。
5. 第 83 行“确认前 free 扫描”改为“确认时保留的 free 槽位（上限 4）”。
6. 第 19 行补明：frames 存 origin、pose 方法与 dt，不存完整旋转；完整位姿见 `on/fastlivo_mat_out.txt`。
7. 第 75 行注明 core 计数比较范围为 16 项。
8. 报告收敛到约 65 行，文件格式移入工具简短说明。

基准复现命令（无覆盖）：

```bash
python3 scripts/tm_dynamic_cloud_d5/replay_offline.py \
  --record-dir output/s6/tmr_preflight/b2_r5/on/recording \
  --out <replay_dir> --query-cell 62,18,45 --query-window 0,15
```

可选覆盖：在上式后加 `--set confirm_hits=4`（`manifest` 中 `config_overrides` 会记录）。

## 证据路径

- 代码：`scripts/tm_dynamic_cloud_d5/{recording.py,replay_offline.py,detector_node.py,dynamic_cloud_core.cpp,core_binding.py}`；native `dyn_cleanup.cpp`、`LIVMapper.cpp`、`include/dyn_cleanup.h`
- 真实数据：`output/s6/tmr_preflight/b2_r5/on/{run_window.json,exit.json,bag.log,recording/}`
- 回放与分析：`output/s6/tmr_preflight/b2_r5/{replay/replay_summary.json,analysis/summary.json,analysis/label_check/}`
