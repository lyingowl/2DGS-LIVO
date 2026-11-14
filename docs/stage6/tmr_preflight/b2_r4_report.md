# B2-R4 保护退出后的单次 15 s ON：恢复、人物响应与静态确认占比

日期：2026-10-28。Dynamic01 开头 0–15 s、1×、清理 ON、单次；未重跑，未改 `WARMUP_SEC=6.0`、检测参数、投票或清理策略。

## 运行与时间口径

运行：`source /opt/ros/noetic/setup.bash && /usr/bin/python3 scripts/tm_b2_r4_run.py --duration 15 --exit-timeout 30`。单臂 `on`，`run_ok=true`，bag/D5/FAST-LIVO2 退出码均为 0，wall 22.31 s；同一会话仅一次 warm-up（源时间 `0.3194→6.2496 s`，`clears=2`，`active_at_exit=false`），退出后有效输入/LIO 172 帧。

源时间日志滞后≤67ms。

| 阶段（源时间 s） | 帧 | confirmed 消息 | confirmed 点 | 静态邻域消息（精确同格） | 人物精确消息 | main 删除 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 保护内 0.319–6.2496 | 119 | 0 | 0 | 0 (0) | 0 | 0 |
| 退出到人物 6.2496–7.0 | 15 | 10 | 86 | 0 (0) | 0 | 10 |
| 人物 7–12 | 100 | 94 | 1583 | 7 (3) | 61 | 576 |
| 离场过渡 12–13 | 20 | 20 | 419 | 3 (1) | 7 | 164 |
| 离场 13–15 | 37 | 37 | 546 | 4 (0) | 1 | 291 |
| 合计 | 291 | 161 | 2634 | 14 (4) | 69 | 1041 |

## 8/10/12 s 标图核对

completed JSON 含 person 与 static 多边形。取 `RGB header+0.1 s` 与 D5 confirmed 源时间相差 ≤50 ms 的帧（多帧取点更多者、再取最近），投影后用同图 depth 的 5×5 patch（≥23 有效、MAD≤0.02 m、极差≤0.1 m）核对；人工标签深度容差 0.1 m，事件分类脚本用 0.15 m。person 优先，深度边缘按规则计 unknown，不计入误报。

| 标图 | D5 帧 / dt | 点 | person_valid | static_valid | static 掩膜内点构成 | 3D static 候选 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| 8 s | src 8.0526, seq 310 / −33.3 ms | 12 | 0 | **2** | 4 点：2 valid + 2 深度边缘 unknown | 0 |
| 10 s | src 10.0543, seq 390 / −33.6 ms | 30 | **3** | 0 | 5 点：3 深度不匹配 + 2 深度边缘 | 0 |
| 12 s | src 12.0583, seq 470 / −33.3 ms | 30 | 0 | 0 | 5 点：3 深度边缘 + 2 深度不匹配 | 1（0.056 m，person 0.039 m，不匹配 unknown） |

## 静态确认占比与两点判断

全部按 confirmed 点次计数。`label_check.csv` 共 72 点（8/10/12 s 为 12/30/30），其中 `static_valid=2`、`person_valid=3`、`unknown=67`；`confirmed_frames.csv` 为 2634 点，`n_static_near=21`。

| 口径 | 数值 | 同范围分母与含义 |
| --- | ---: | --- |
| 已标时刻静态确认 | **2/72 = 2.78%** | 三个标图对应 D5 帧的 72 个 confirmed 点；非整体误报率 |
| 可判定覆盖 | **5/72 = 6.94%** | 2 static + 3 person；67 unknown 留在 72 分母，不计入可判定 |
| 静态 3D 邻域候选 | **21/2634 = 0.80%** | 含遮挡和人物重叠的候选，未证误报 |

同一两点占全窗口 2/2634=0.076%，仅作参考，不是整体误报率。

8 s 两点：u115.69/v117.18（depth4.8，差−0.068 m）距人工 person 多边形175.4 px、实际人体可见表面2.85 m；位于人工 static 掩膜内、深度一致的表面，5×5 patch 25/25 有效，按标签与深度判定的较可信静态误报。u105.92/v421.45（depth1.715，差−0.094 m）距 person 多边形222.0 px、实际人体表面0.974 m；patch 25/25 有效，但0.1 m 判定仅余6 mm，保留为深度边界不确定。有限参考 1.51 m/0.164 m 分别对应第一/第二点。

## 历史可恢复性

没有逐格 free/occupied 历史：`node_frames.jsonl` 只有逐帧聚合和 candidate/confirmed 子集，`census.json.cells.jsonl` 是最终快照，`dyn_cleanup.jsonl` 只有 requested/executed 格及删除审计；目标格 `[62,18,45]` 虽出现在 3 条 `status_executed` 的 cells 列表中，也不是 free/occupied 历史。完整 D5 输入同样未保存，缺逐帧 `/cloud_registered` 点云及位姿、顺序、扫描 ID；原始 bag 不是已处理的 D5 输入。故无法仅凭现有数据做确定性单点重放。

## 结论

测量交付、恢复链路和人物响应仍成立；静态方面只有 8 s 第一点为按标签与深度判定的较可信静态误报，第二点处于深度边界，21/2634 只是候选。现有标图覆盖仅 5/72，不能证明整体误报已低，整体严重程度仍无法定量；是否进入 R5 由 Planner 决定。本版以占比、覆盖和单点判断取代旧的“全局零误报”目标，旧 review 不改。

## 产物

单 run 与退出状态：`output/s6/tmr_preflight/b2_r4/on/`；汇总：`b2_r4/{summary.json,runs.json,manifest.json}`；分析：`analysis/{summary.json,segments.csv,confirmed_frames.csv,confirmed_cells.csv,removed_points.csv,alignment.json,static_neighborhood.json}`；事件图 `analysis/event_frames/`；核对 `analysis/label_check/`；本次复核 `analysis/ratio_check/`；任务 diff `b2_r4/{task.patch,native_task.patch}`。旧 B2-R 的定位/地图收益判断不变；本轮不评价新定位或地图收益，未改检测逻辑，未新增回放。
