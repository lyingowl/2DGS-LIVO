# B2-R3 冷启动误报诊断与 6.0 s warm-up（单次 ON）

日期：2026-10-28。`Dynamic01.bag` 开头 6 s 前缀、1×、清理 ON、新 D5，只跑一次。

## 三项优先假设（待验）

1. **初期 free/占据冲突（优先假设）。** 首批 confirmed 在 `1.261–1.404 s`，正好落在 `free_min_scans=2` 加 `confirm_hits=3` 的最早可满足时段；首批格为 `y≈−1.3 m` 的平面带（z `1.35–3.85 m`、距原点 `1.9–5.1 m`），0–6 s 新 confirmed 格累计 379/393/376，不是人物轨迹。
2. **初始化位姿。** `odom_out_of_order=0`；B2-R 的 `fastlivo_mat_out` 在首批确认前后连续旋转增量中位 `0.14–0.16°`、最大 `0.32–0.36°`，前 2 s 最大 `0.37°`，未见明显跳变。但姿态与 deskew 尚未分离，不能仅凭现有旋转/平移量排除该项。
3. **起始帧运动补偿。** 首批确认前后逐帧平移中位 `2.4–2.8 cm`、最大约 `4.1 cm`；缺少逐点时间/去畸变记录，无法与旋转和 free/占据冲突分离，记为待查而非已排除。

首批格仅凭 y 相同只能称 `y≈−1.3 m` 平面带；没有图像证据，不称“同一静态墙面”。

早期诊断附件（`early_diagnosis.json`、`early_confirmed_*.csv`）取自旧 `output/s6/tmr_preflight/b2_r30/{on1,on2,on3}` 的 `dyn_cleanup.jsonl`、`node_frames.jsonl`、`fastlivo_mat_out.txt`；`rel_s` 零点为各 run `run_window.json` 的 `bag_start_unix`，即 `rel_s = header_ts − bag_start_unix`（D5 墙钟，非 bag 源时间戳）。首个 confirmed 时刻复算：

```bash
for r in on1 on2 on3; do python3 -c "import json; r='$r'; b=f'output/s6/tmr_preflight/b2_r30/{r}'; bw=json.load(open(f'{b}/run_window.json'))['bag_start_unix']; print(r, min(float(json.loads(l)['header_ts']) for l in open(f'{b}/dyn_cleanup.jsonl') if json.loads(l)['event']=='status_executed') - bw)"; done
```

## 实现与单次验证

默认 `WARMUP_SEC=6.0`，从同会话首个已接纳且位姿已解析的 LIO 输入 `header_ts` 起计；节点空等不耗秒，会话变化仅重置计时与动态票，free/占据保留。实现是节点发布 gate 加边界 `clear_dynamic`：core 照常累积 free/occupancy；warm-up 内 candidate/confirmed 发布被覆盖为 `unknown/warmup`，core 内部仍有确认统计（本 run 77 帧有确认、最多 40 格，均仅受抑制）；边界清除动态投票，保留 free、占据和 LRU。未改 warm-up 算法，未重跑。

```bash
source /opt/ros/noetic/setup.bash
/usr/bin/python3 scripts/tm_b2_r3_run.py --duration 6 --exit-timeout 30
```

实际 argv 只有一个 ON 臂、`duration=6`，run 目录隔离在 `b2_r3/on`；runner RC=0。

| 项目 | 实际值 |
| --- | ---: |
| 首个/末个 publication header（输入 header 墙钟） | `1793188911.057392` / `1793188916.574870` |
| 相对 playback wall 起点 | `1.0015 s` / `6.5190 s` |
| native census bag 源水位：started / last | `1732437229.441298` / `1732437235.249452` |
| bag 原起点 / 相对水位 | `1732437229.399620` / `+0.0417 s`、`+5.8498 s` |
| warm-up 已历时 / 状态 | `5.5175 s`；6 s 回放未跨边界，仍 active |
| confirmed 发布消息 / 发布格 | `0 / 0` |
| 清理执行事件 / 执行格 / 主支持删除 | `0 / 0 / 0` |
| 有效 LIO 输入 / free 更新帧 | `111 / 111` |
| free 射线 / ray-cell 计数 | `237559 / 17986326` |

原始 cleanup 日志 `dyn_cleanup.jsonl` 计 111 `status_recv`（decision=`none`）与 111 `status_skipped`（decision=`not_confirmed`）；无 `status_executed`，故执行事件/执行格为 0。

CPU 检查覆盖 `WarmupGate` 与 core 绑定层（`clear_dynamic`/`process`）：空等不启动；6.0 s 由 active→end；清动态后边界帧 confirmed=0，随后 candidate 恢复，+0.3 s confirmed 恢复，free 证据保留。`Detector._process/_publish` 的调用顺序与发布门控由审查静态核对，未由该 CPU 检查执行。真实 6 s run 未到边界。

旧三次 ON 同期主支持删除为 523/451/511；本轮修后为 0。结论仅限：6 s bag 前缀、首个有效输入后 `5.5175 s` 观察内 0 发布、0 删除。

## 产物

- 报告：`docs/stage6/tmr_preflight/b2_r3_report.md`
- 单次 run 与汇总：`output/s6/tmr_preflight/b2_r3/{on/,summary.json,early_confirmed_cells.csv,early_confirmed_per_second.csv,early_diagnosis.json,cpu_warmup_check.log}`；诊断附件来源旧 `b2_r30/{on1,on2,on3}`。
- 命令/隔离：`output/s6/tmr_preflight/b2_r3/{manifest.json,prepare/commands_on.json,prepare/root_isolation.json}`
- 任务 diff：`output/s6/tmr_preflight/b2_r3/task.patch`
