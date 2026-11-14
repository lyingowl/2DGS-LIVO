# B2-R6 现行 6.0 s warm-up 下的 30 s 地图方向筛选（首对）

日期：2026-10-29。实际路由：`opencode/deepseek-v4.1-flash-free`。范围：原始 `Dynamic01.bag` 前 30 s、1×、单 bag；本轮只完成首对 **OFF1→ON1**（2 次真实回放）。按批准规则，首对 `ΔR=R_ON−R_OFF=30−24=+6 ≥ 0`，**停在首对**；未运行 OFF2/ON2/OFF3/ON3，未重试、未换 bag、未扩 175 s、未调检测/清理/评分参数。该结果是无改善方向的首对方向筛选，不是稳定收益或方案采纳结论。

**Revision 1（2026-10-29，仅 CPU 返修）**：审查指出对齐截止把播放相对秒当成了 bag 源时间秒；现已改为首删 `header_seq` 对应 cloud 源水位减 0.10 s（实测源相对首删 6.383 s、截止 6.283 s、120 个位姿对），仅静态距离发生 0.1 mm 内变化，R/ΔR、main/plane/ancestor 与停止结论不变。本轮没有新增真实回放，详见“Revision 1”节。

## 实际命令、自检与输入

```bash
source /opt/ros/noetic/setup.bash
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
python3 scripts/tm_b2_r6_run.py --pair 1 --dry-run          # 自检，未启动 ROS/bag
python3 scripts/tm_b2_r6_run.py --pair 1 --duration 30 --exit-timeout 30
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_b2_r30_analyze.py \
  --out output/s6/tmr_preflight/b2_r6 --runs off1 on1
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_b2_r6_reference.py \
  --out output/s6/tmr_preflight/b2_r6/analysis/reference_deletions.json
```

自检 `ok:true`：输出根隔离在 `b2_r6/`、两臂目录唯一、`WARMUP_SEC=6.0`、实际 `.so` 回读 `voxel_size=0.1 / confirm_hits=3 / confirm_window=0.5`。runner RC=0；OFF1/ON1 均 `ok:true`，wall 37.39/38.03 s，bag/FAST-LIVO2/D5 退出码均 0，`bag_timeout=false`，D5 `core_errors=publish_errors=0`。字段检查通过；唯一 warning 是复用检查器仍提示 D5 run-id 不是旧 `b2r30-*`，不是数据错误。

输入身份由 native 地图 census 断言，不用 D5 发布日志冒充：两臂 `bag_sha256=a32001…d7f0`、D5 core `1eb5c…8073`、ROI `996161…0c86` 相同；`started_lidar_stamp=1732437229.341162`、`last_source_stamp=1732437259.274655`、`cloud_publish_count=1185` 完全一致，且两臂 session id 不同。`prefix_check ok:true`。

## 方法与评分口径

固定沿用 M3/B2-R：181 个共同空场格、390 个静态参考端点、0.1 m 格、0.2 m 空场裕量。`R` 为最终 census 中 **真实 main 支持**占据的 181 格数；`main` 只取 `role=main`，`ancestor` 副本单列且不计入 main。静态距离只用包含端点的 node AABB + plane normal/center，不用无限平面；无 footprint 的端点不冒充有效对应，仍保留在 390 分母。点数与占据格独立计数。评分器已断言 main 不含 ancestor-only、valid footprint 与有限距离一致、390 分母不缩小；分析 RC=0。

地图对齐仍用首次真实删点前的同源 LIO 位姿估计 `camera_init` 间 SE(3)，不用人物或终图拟合。首删在 ON1 `header_seq=246` 的 cloud 上执行，该 cloud 的源时间戳为 `1732437235.7825`，即 **源相对 6.383 s**；同一事件在报告窗使用的播放相对（publish）为 7.276 s，两者相差 **0.893 s** 常数处理滞后。Revision 1 起，对齐截止取源时间水位减 0.10 s，即 **6.283 s（源相对）**；两臂各 **120** 个位姿对，残差 median/p95 为 **0.008/0.010 mm**，截止前 **242** 行原始 LIO 位姿逐位一致（首个分歧在 **6.483 s**）。首版误把播放相对 7.176 s 当源时间截止，越过首删约 0.79 s，已废弃；未用近直线段退化的 position-only Umeyama 评分。

## 首对结果

`R/181` 与 `main pts` 为主表；`plane` 为候选格中心 0.1 m 内的 plane centre 覆盖；`anc-only` 不计入 main。静态列为 390 分母上的 plane 覆盖（0.05/0.10/0.20 m）及实际有 footprint 的端点数/缺失数；距离 median/p95 只在有效 footprint 上统计。

| run | R/181 | main pts | plane | anc-only | static cov .05/.10/.20 | valid/missing | static med/p95 m |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| OFF1 | 24 | 64 | 29 | 10 | 99 / 167 / 249 | 320 / 70 | 0.0951 / 0.4064 |
| ON1 | 30 | 75 | 25 | 8 | 99 / 166 / 250 | 320 / 70 | 0.0957 / 0.3990 |
| Δ (ON−OFF) | **+6** | +11 | −4 | −2 | 0 / −1 / +1 | 0 / 0 | +0.0006 / −0.0074 |

| run | ATE RMSE m | ATE med/p95 m | ATE cov / n | front p50/p95 ms | cleanup p50/p95 ms | full main deleted | 0–6 s main deleted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| OFF1 | 0.14909 | 0.13703 / 0.23600 | 1.0 / 593 | 2.414 / 21.586 | – | 0 | 0 |
| ON1 | 0.14780 | 0.13562 / 0.23730 | 1.0 / 593 | 2.347 / 20.450 | 0.215 / 0.424 | 2782 | 0 |
| Δ | −0.00129 | −0.00141 / +0.00131 | 0 / 0 | −0.067 / −1.137 | – | +2782 | 0 |

**方向判断。** 首对 `ΔR=+6`，ON 在 181 格内反而多 6 个真实 main 占据格；main 点数 +11，plane 覆盖 −4。ATE RMSE 低 0.00129 m，但 p95 高 0.00131 m；前端 p95 低 1.14 ms，清理动作 p50/p95 0.215/0.424 ms。定位和成本没有明显不利变化，但主指标没有出现负方向。按已批准规则停在首对：**首对无改善方向**，不补第二、三对。

资源仅作数值列：FAST-LIVO2 RSS median/max OFF 183.0/233.0 MB、ON 186.4/219.0 MB；进程 CPU median/p95 OFF 131.8/145.8%、ON 127.8/145.8%。D5 RSS 168.5/169.4 MB、ON 168.7/169.4 MB；CPU 71.9/85.9%、ON 67.9/85.9%（多线程进程可 >100%）。census 几何导出 `support_points_ms` 82.8/83.9 ms，单列，不计入前端。

## 0–6 s 早期删除与 warm-up 边界

旧三次 ON 的 0–6 s 值为既有 `b2_r30` 日志的 523/451/511；全 30 s 主删除本次只读补算为 3822/2969/3435，旧臂未重跑。新 ON 的 0–6 s 为 0、全 30 s 为 2782。`main = lio_points_removed − lio_ancestor_copy_points_removed`；旧三次 ON 的 0–6 s ancestor 为 15/16/16、全 30 s 为 412/293/420；新 ON 的 0–6 s ancestor 为 0、全 30 s 为 366。

| run | 0–6 s main | full 30 s main | 占比 | 说明 |
| --- | ---: | ---: | ---: | --- |
| old ON1 | 523 | 3822 | 13.68% | 旧 D5，无现行 warm-up |
| old ON2 | 451 | 2969 | 15.19% | 旧 D5，无现行 warm-up |
| old ON3 | 511 | 3435 | 14.88% | 旧 D5，无现行 warm-up |
| new OFF1 | 0 | 0 | – | `apply=false`，本就不删除 |
| new ON1 | **0** | **2782** | **0.00%** | 现行 6.0 s warm-up |

**时间口径。** 上表与旧报告一致，用 `header_ts − run_window.bag_start_unix`，即 **回放相对墙钟秒**，不是 bag 源时间戳。新 ON 的实际 warm-up 由首个有效 LIO 输入触发，区间为回放相对 **1.017→7.029 s**（OFF1 为 0.948→6.964 s），共抑制 119 帧；首个 executed 删除在 **7.234 s**（header）/7.276 s（publish），371 次 executed 全部 ≥7.23 s。同一首删事件的**源相对**时间为 **6.383 s**；6–7 s 窗与 6.0 s warm-up 都是回放相对口径，与源时间相差约 0.893 s 常数，不能与对齐截止 6.283 s 直接比较。因此 `[0,6)` 与“首个有效输入后 6.0 s”并不相同：0–1 s 尚未进入 warm-up，6–7 s 已出报告窗但仍在 warm-up 内。新 ON 的 0 条早期删除是 warm-up 保护的直接结果，不是日志缺失；保护期后仍有正常删除，故不把 0 条解释为 warm-up 失效或清理失效。

全 30 s 主删除从旧 ON 的 2969–3822 降到 2782，符合 warm-up 使早期删除基本消失的预期；点级下降幅度变小不作为失败。旧 ON 与 new ON 的 D5 版本/保护期不同，这组对照只描述现象，不是受控的 warm-up 消融。

## Revision 1：对齐时钟修正（仅 CPU 重算，无新回放）

**审查发现。** Haiku 审查指出分析器 `cutoff_rel = first_deletion_playback_rel − 0.10 = 7.176` 后，又把它加到源时间 `BAG_START` 上，等于把播放相对秒当成源时间秒。该截止实际落在首删源相对 6.383 s 之后约 0.79 s，ON 对齐因此吃进了删后位姿，首版残差 0.44/0.99 mm 不能作为“删点前同源位姿”的证据。

**修法。** 分析器改为用首删 `status_executed.header_seq` 找到同一 `header_seq` 的 `cloud_published.source_stamp`，以该源时间水位为准；截止 = 源相对首删 − 0.10 s。实现中不写死 6.283/6.383，均由日志实测得到。本次观测 `header_seq=246`、cloud 源时间戳 `1732437235.7825`、首删源相对 **6.383 s**、播放相对 7.276 s、两者差 **0.893 s**、截止 **6.283 s**。绑定是同一状态轮次（seq 246 收到即 execute）；若实际变更晚一个状态轮（约 30–80 ms），0.10 s 余量仍覆盖，因此不重构传感器链、不重定时钟。

**重算结果。** 两臂各 **120** 个位姿对，对齐窗口源相对 0.253–6.250 s，残差 median/p95 均为 **0.008/0.010 mm**（两端数值一致）；截止前 242 行原始 LIO 位姿逐位相同，首个分歧在源相对 **6.483 s**，晚于截止 0.200 s。`R/181` 仍为 24/30、`ΔR=+6`；main 点 64/75、plane 29/25、ancestor-only 10/8 全部不变。静态 390 分母与 320/70 有效/缺失不变，plane 覆盖计数 99/167/249 与 99/166/250 逐项不变；仅静态距离发生亚毫米内微调：median 0.0951→0.0957 m、p95 0.4064→0.3990 m（ON 相对 OFF 的 Δ 由 +0.0005/−0.0074 变为 **+0.0006/−0.0074**），没有阈值计数翻转。ATE（0.14909/0.14780 m）、前端 p95（21.59/20.45 ms）、删除计数与运行耗时不依赖该截止，重算后逐位不变。

**证据与边界。** 旧首版产物保存在 `output/s6/tmr_preflight/b2_r6/revision1/before/`；重算日志 `revision1/analysis_console.log`，检查脚本/结果 `revision1/check_fix.py`、`revision1/check.json`（全部 OK）。本轮只读 `off1/on1` 原始日志，未启动 ROS/GPU/bag，未新增或重试任何真实回放，未改 raw、检测/清理/评分参数。

## 停止理由、边界与产物

**停止理由。** `ΔR=+6 ≥ 0`，未达到继续补两对的条件。该结论只说明这一对没有改善方向，不能单凭一对宣称清理使残留变差，也不能宣称稳定收益。首对后即停止会带来选择/停止偏差；本轮不把它当独立验证。

**已知限制。** 单 bag、30 s、单一固定区域、单对；旧三次 ON 早于现行 warm-up，未重跑，不能当同输入配对；静态 70/390 端点无共同 footprint，主表保留 390 分母而距离列只有 320 个有效对应（旧六次的共同 312 不是本轮分母）；ATE 为 VRPN 50 ms 配对口径，单对差值不构成显著性；删除计数窗与 warm-up 仍用 publication header 墙钟（回放相对），与 bag 源时间相差约 0.893 s 常数，对齐已改用源时间水位，两者不可混用；逐点删除来源仍未归因，已知误报仍在。

- 报告：本文件。
- 原始：`output/s6/tmr_preflight/b2_r6/{off1,on1}/`；命令/日志：`commands.txt`、`runner_console.log`、`analysis_console.log`、`reference_console.log`、`prefix_check.json`、`runs.json`。
- 评分：`output/s6/tmr_preflight/b2_r6/analysis/`（`per_run.csv`、`summary.json`、`deletion_counts.json`、`reference_deletions.json`、`sets.json`、`static_common_valid.json`）、`geometry/alignment.json`（v2，源时间截止口径）。
- 代码：`scripts/tm_b2_r6_run.py`、`scripts/tm_b2_r6_reference.py`；复用并补 `--runs`/子集、删除计数与源时间首删绑定的 `scripts/tm_b2_r30_analyze.py`。
- 基线：`output/s6/tmr_preflight/b2_r6/baseline/`（开工前任务相关文件与 native hash 快照）。
- Revision 1：改前首版与首次审查证据在 `revision1/before/`；`revision1/fix.patch` 为本次返修 diff；`revision1/{check_fix.py,check.json,analysis_console.log}` 为重算证据。
- 增量：`output/s6/tmr_preflight/b2_r6/task.patch`（相对最初 dirty 基线，含 Revision 1 最终实现与报告，未 stage）；首版增量保留为 `first_task.patch`；native 无修改，见 `native_task.patch` 说明。
