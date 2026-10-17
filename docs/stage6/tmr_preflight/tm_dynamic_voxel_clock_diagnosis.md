# SVC-2 动态体素异常延迟与时钟诊断

日期：2026-10-23。范围：只读 `plan.md` §12.8.28 与唯一 attempt `attempt_20261022T143722Z` 的 113 条动态体素警告、clock preflight、voxel/FPS 日志、`loss_log.csv` 和必要生产接点。未运行 ROS/GPU/回放/新实验，未改源码、配置、plan、review、原 attempt 或既有交付。本报告不猜测根因，不把“时钟修正”当作检测质量收益，不改变既有实时/AUX 裁定。

## 1. 目标

1. 列出 LiDAR source header、recv/chosen wall、ROS Now、wall、monotonic 各自时钟域及用途，核查是否存在“历史 header 与当前 wall 混减”。
2. 解释 113 条约 `60,242,617–60,242,629 s` latency 警告及对应 empty clear cloud 的产生路径。
3. 解释末窗 `voxel_update_hz=0`/`voxel_source_hz=0` 的可观测含义，区分“时钟混用”与“确实没有动态证据”；后者当前不可判。
4. 给出最小 patch 设计的精确接点、生产 CPU 反例、验证标准与失败边界；本轮不实施。
5. 更正上一版派生 JSON 中不成立的 `6 Hz` 下界推论，并声明 `loss_log.csv` 83/91 列错位造成的数据使用限制。

## 2. 输入

- `ctl_s0/model/clock_preflight.json`：唯一一行 frame_uid=0 的 `header_ts`、`recv_ts/chosen_ts`、`recv_age_sec`、`header_age_sec`、`now_ros`、`wall`、`use_sim_time=false`、`header_semantics="source clock only; not compared with wall"`。
- `ros_log/slam_2dgs_train.log`：113 条 `[dynamic_voxels] latency=...; publishing empty clear cloud`、周期 FPS/末窗 FPS。
- `ctl_s0/model/loss_log.csv`：50 行、表头 83 列、数据行 91 列；仅用于源时间跨度/乱序的**有限**观察，不用于错位列结论。
- `ctl_s0/model/slam_cfg.json`、`ctl_s0/slam_cfg.json`：`min_hits=3`、`observation_window_sec=0.5`、`max_age_sec=0.5`、`frontend_max_latency_sec=0.1`、`min_observation_dt=0.01`、`min_observation_span_sec=0.05`。
- 生产接点：`train_slam.py:4875-4880`（`frontend_now_ts`）、`train_slam.py:1571-1580`（`_select_frontend_voxels`）、`train_slam.py:4395-4417`（`observation_ts`/`voxel_now_ts`）、`train_slam.py:1427-1500`（确认与过期）、`train_slam.py:4888-4897`（发布/clear）。

证据 hash 见 `evidence_hashes.json`，机器计数见 `svc1_svc2_counts.json`，勘正派生结果见 `svc2_derived_corrections.json`。

## 3. 复算方法

1. **时钟表**：把每个时间戳标注为 `source / wall / ros_now / monotonic` 四个域之一，并只允许同域相减；跨域差值必须显式写出换算偏移及其来源。
2. **延迟恒等式**：对 `_select_frontend_voxels` 复算 `latency = now_ts − source_ts`；把日志 warning 的 `latency` 与 `now_ros − header_ts`、`header_age_sec` 对照，确认 warning 的实际输入量。
3. **警告/clear 配对**：逐条匹配 `[dynamic_voxels]` warning 与紧随的发布为空 clear 的路径；统计 warning 数、clear 数、latency min/max。
4. **末窗速率**：读取最后三条 FPS 的 `voxel_update_hz`、`voxel_source_hz`、`expired`、`cells`，按 `source_rate_hz` 的定义解释为“trailing 5 s 内被接受的 distinct source advance 事件率”，不外推原因。
5. **源时间进度**：只从 CSV 读取 LiDAR 源时间列与 runtime 列，统计前进/后退/相等与跨度；不读取列号 22 之后的错位字段作结论。

## 4. 结论证据

### 4.1 时钟域表

| 量 | 值 | 域 | 用途/说明 |
|---|---:|---|---|
| LiDAR source header | `1732437229.8434126 s` | source（LiDAR 传感器） | 体素 observation/age 的唯一源时间；不是 wall |
| recv/chosen | `1792679846.435475 s` | wall（接收） | frame_uid=0 的接收/被选时间 |
| ros_now | `1792679846.614232 s` | wall（ROS，`use_sim_time=false`） | 发布侧“当前”时间 |
| wall | `1792679846.6142492 s` | wall | `now_ros − wall = −1.7166e-5 s`，二者同域 |
| monotonic at ready | `136545502999794 ns`（≈`136545.503 s`） | monotonic | 窗口/门控用；与上述 wall 不可互减 |
| `header_age_sec` | `60242616.770819426 s` | 跨域差值 | `now_ros − header` 的历史量，不是真实等待 |
| `recv_age_sec` | `0.1787569523 s` | wall（同域） | `now_ros − recv_ts`：接收后的真实年龄 |

关键：`header_age = now_ros − header = 60242616.7708`，而 `recv_age = now_ros − recv = 0.178757`。前者是“2024 年 bag 源时间 vs 2026 年运行 wall”的跨域差，后者才是接收后的真实年龄。`clock_preflight.json` 自己也写明 `header_semantics="source clock only; not compared with wall"`。

### 4.2 113 条警告的因果链（proven）

`train_slam.py:4395-4417` 把 `observation_ts` 取为 `viewpoint_cam.lidar_cloud_ts`（回退 `header_ts`），并把它作为 `voxel_now_ts`，即体素源时钟。`train_slam.py:4875-4880` 在非 replay 路径取

```python
frontend_now_ts = rospy.Time.now().to_sec()   # wall
```

然后 `_select_frontend_voxels(voxel_points, ..., voxel_now_ts, frontend_now_ts, 0.1)` 在 `1571-1580` 计算

```python
latency = float(now_ts) - float(source_ts)    # wall − LiDAR source
if not np.isfinite(latency) or latency < 0.0 or latency > max_latency_sec:
    return empty, False, latency
```

数值闭合：

```
now_ros − header = 1792679846.614232 − 1732437229.8434126
                 = 60242616.770819426 s
warning latency min = 60242617.026 s
warning latency max = 60242629.303 s
```

warning 的 `latency` 与同一混减量同量级、随运行时间单调增长，说明 113 条 warning 的输入就是跨域差，不是 6,024 万秒的真实消息等待。

`_select_frontend_voxels` 在 `clock_safe=False` 时返回空数组；`4881` 的 `dynamic_voxel_frontend_safe = clock_safe and len(frontend_points)>0` 因此为 0，`4895-4896` 发 warning 并发布 `_dynamic_voxel_cloud(frontend_points=空)`。所以 **113 条 warning 与 113 条 empty clear 是同一路径的两个输出**，空 clear 不代表体素表一定为空，也不代表场景无动态物体；它只证明该次发布被时钟门强制清空。

### 4.3 末窗 0 Hz 的可观测含义

末尾三条周期统计：

```
voxel_update_hz: 0.60 / 0.40 / 0.20   （最后 5 s 前）
final window:    0.00 / 0.00, expired=9203, cells=225
```

`voxel_source_hz=0` 表示 trailing 5 s 内没有“被接受的 distinct source-time advance”事件；`voxel_update_hz=0` 表示 trailing 5 s 内没有 `update()` 事件。它**不**区分：

- 该窗没有携带有效 LiDAR 的帧；
- 源时间未前进或全部被判乱序；
- stop/drain 阶段没有进入 voxel 调用；
- 其他调度原因。

因此“末窗 0 Hz 是因为时钟混用”或“因为没有动态物体”都不能从现有证据推出，标记 **unknown**。可以确定的只是：该窗没有新的源时间推进/更新事件，`cells=225` 仍在表中等待过期，`expired=9203` 是累计过期删除。

### 4.4 “确实没有动态证据”假设：不可判（unknown）

现有证据不能证明场景无运动物体，也不能证明有。原因：

1. 113 条 clear 是时钟门强制产物，不构成“无动态证据”的独立观察。
2. 若要形成“无确认”结论，需要逐 cell 的 distinct source-time 命中序列；当前未保存该序列。
3. `loss_log.csv` 表头 83 列、数据行 91 列，列号 22（`lidar_valid_ratio`）之后字段错位；此前在原始索引 26/27 读到的 `confirmed_dynamic_voxels=0` **不能作为结论**。错位列只能标 unknown，不能反推为 0。
4. 场景是否确实存在运动物体、遮挡或低纹理导致候选不足，均 **unknown**；本轮不标“静态”，也不引入历史动态标签。

### 4.5 6 Hz 推论撤回（重要）

上一版 `svc1_svc2_counts.json` 写了：

```
arithmetic_min_source_hz_for_3_hits_in_0.5s = 6.0
observed_source_rate_max_below_6hz = true
```

该推论**不成立**，本轮撤回，且不改写旧 JSON（保留可追溯）：

- 3 次命中只有 **2 个间隔**，不是 3 个；没有“每 0.5 s 需要 3 个间隔”的约束。
- 若三次源时间均匀分布，在 `observation_window_sec=0.5` 内只需间隔 `0.25 s`，对应 **4 Hz**；若允许非均匀/突发，命中可任意靠近（仅受 `min_observation_dt=0.01 s` 限制），不存在统一的 6 Hz 硬下界。
- `voxel_source_hz` 是窗口事件率，不是逐 cell 的 distinct timestamp 证据；用全局最大值 1.0 Hz 与一个错误的 6 Hz 下界比较，不能证明“无法确认”。
- 因此“确认饥饿”只能保留为 **suspected / 需要调研**，不能作为 proven 根因，也不能据此调 `min_hits`、`observation_window_sec`、`max_age_sec` 或采样率。

勘正结果写入新文件 `svc2_derived_corrections.json`，旧 JSON 原样保留。

### 4.6 其他可观测但未证的饥饿因素

- 源时间乱序：抽样 49 个相邻转换中 `15` 次后退、`1` 次相等；源跨度 `123.498784 s`，runtime 视图跨度 `134.418323 s`，偏移在 `60242616.779–60242617.852 s` 间漂移约 `1.07 s`。
- `DynamicVoxelMap.update` 在 `ordered=True` 时对 `observation_ts < latest_observation_ts` 直接 `dropped_out_of_order`，故后退源时间会被丢弃；这是可证的**候选损失路径**，但“是否足以导致 0 确认”仍 unknown。
- 末窗 `voxel_source_hz=0` 与上述乱序/无新源推进一致，但不能区分原因。

## 5. 最小修复设计（本轮不实施）

### J1（必要且可证）：修正发布门的时钟域，不改阈值

接点：`train_slam.py:4875-4880`。

设计：

1. 为 LiDAR 流维护一个**同消息测得**的偏移估计 `offset_src_to_rt = recv_wall − header_source`（只用同一 cloud 的 header 与 recv，禁止用图像 header 对 LiDAR header）。
2. 发布门使用 `source_now = rospy.Time.now().to_sec() − offset_src_to_rt`，再调用 `_select_frontend_voxels(..., source_ts=voxel_now_ts, now_ts=source_now, 0.1)`。
3. 偏移必须可用且近期有效（例如在同一运行段内、与最近样本偏差有界）；缺失/非有限/不一致时 **clear 并标 `reason=clock_unbound`**，不得放行。
4. 保留 `0.1 s` 门、保留 `max_age_sec=0.5`、保留 published valid cloud 的 source header 作为 provenance；不把 header 改写成 wall。
5. 明确禁止：`frontend_now_ts = voxel_now_ts`（会把 latency 恒置 0，彻底关闭新鲜度门）；禁止 clamp/置零 latency；禁止改 bag、`use_sim_time`、4 s stale 或 0.1 s 阈值来“消警告”。

**该修正不承诺消除 clear。** 用现有唯一 recv/header 对复算：ready 时 `now − recv = 0.178757 s`，已大于 `0.1 s`；以首条 warning 的 `latency=60242617.026` 反推 `now_warn − header` 再减 `offset`，得到约 `0.434 s`，同样超门。也就是说，即使时钟域正确，该样本的 recv→publish 实耗仍可能让门拒绝；这是真实的时延问题，不能被“时钟修正”掩盖。若要恢复正向输出，必须另行用证据决定是降低实际发布时延还是重评 0.1 s 预算——本轮两者都不做。

### J2（需要调研，不在本轮改）：确认窗口与源节奏

`train_slam.py:1427-1500` 的 `min_hits=3`、`observation_window_sec=0.5`、`max_age_sec=0.5` 与源时间乱序/更新率的关系，当前证据不足。设计上只建议**新增观测**：每 cell 的 distinct source timestamps、候选数、过期数、乱序丢弃数、实际发布时延分布；由一次授权观测决定是否需要改窗口。不得凭 6 Hz 旧推论或单次 0 Hz 调阈值。

### 生产 CPU 反例清单（设计验证用，不在本轮执行）

1. **历史 header + 新鲜接收**：`header=1732437229.8434126`、`recv=1792679846.435475`、`now=1792679846.614232`。旧路径 `latency=60242616.7708 > 0.1` → clear；修正后 `latency=now−offset−header=now−recv=0.178757 > 0.1` → 仍 clear。验证“修正时钟不等于通过”，并防止把 `now−header` 当真实延迟。
2. **真正过期**：`source_now − source_ts = 0.3 s` → 必须 clear；修正后仍 clear，且 reason 应为 stale 而非 clock_unbound。
3. **乱序**：新 header 小于上一 header → `DynamicVoxelMap` 丢弃并计数；发布门不得把它当 fresh，也不得回退到旧 cell。
4. **future**：header 超前 `source_now` 超过容差 → clear 并计 `future`；不得因 `latency<0` 静默放行。
5. **unknown offset**：offset 未建立/非有限/跳变 → clear，reason=`clock_unbound`；不得默认 0。
6. **暂静后复动**：cell 过期（`max_age_sec=0.5`）后必须清除；复动需重新累计命中，不得用历史标签直接确认。
7. **空表但时钟安全**：`len(frontend_points)=0` 且 `clock_safe=True` → clear，reason=`no_confirmed_cells`，与时钟 clear 分列。
8. **重复发布**：同一 source header 的多次发布不得重复计为新的动态命中；`min_observation_dt=0.01` 仅用于 cell 命中去重。

## 6. 验证标准

1. 修复后 warning 的 `latency` 不再出现 `~6.02e7 s`；所有 clear 必须带可区分的 reason（`clock_unbound` / `stale` / `future` / `out_of_order` / `no_confirmed_cells`）。
2. 用同一历史 bag 的 CPU 反例验证：案例 1 仍 clear（真实时延 0.179 s > 0.1 s），案例 2/3/4/5 按各自 reason clear，案例 6 过期后不误确认，案例 7 与时钟 clear 分列。
3. 若存在“header 历史 + 接收新鲜 + 真实时延 ≤0.1 s”的构造，必须发布非空 valid cloud，并保留 source header；当前 attempt 没有该构造，故不能在真实运行上验收正例。
4. `min_hits`、`observation_window_sec`、`max_age_sec`、`frontend_max_latency_sec`、`min_observation_dt`、`min_observation_span_sec` 全部保持现值；未获新观测前不改。
5. 动态检测质量（是否更多/更准的动态体素）不作承诺；只验证语义正确、理由可审计、真正过期/未知仍被拒绝。
6. 既有结论不变：实时/服务 fail 或不足、AUX 无收益、g=0.5 s 非吞吐上界、场景运动未知。

## 7. 失败边界

- **时钟混用 vs 无证据**：前者已证（J1）；后者未知。不得用 clear 数量推断场景无动态物体。
- **0.1 s 门与 0.179 s 实耗**：修正时钟后仍可能全部 clear；不得把“仍有 clear”误判为修正失败，也不得为消除 clear 而放宽阈值。
- **CSV 布局**：表头 83 / 行 91，列 22 之后错位；不得用错位列号得出 `confirmed_dynamic_voxels=0`、命中数或质量结论。若未来要用，必须先修 schema 并重新采集，不能回填。
- **6 Hz**：旧推论已撤回；不得作为阈值依据或“无确认”的证明。
- **源时间乱序**：15 后退/1 相等是抽样观察，不能外推全窗比例；ordered map 的丢弃是已证路径，但其对确认率的贡献 unknown。
- **末窗 0 Hz**：只表示 trailing 5 s 无更新/无源推进；原因 unknown，不能归因于时钟、场景或 stop gate。
- **replay 路径**：`offline_replay_dir` 分支用 `voxel_now_ts` 或 `time.time()`，与 live 分支不同；本诊断只针对 live，不把 replay 行为当生产证据。
- **未做**：未运行 ROS/GPU/回放、未改 bag、未改 `use_sim_time`、未改 4 s stale、未改 0.1 s LiDAR 阈值、未新增历史动态持久标签。

## 8. 参数初值或保留值

| 参数 | 保留值 | 说明 |
|---|---:|---|
| `dynamic_voxel_frontend_max_latency_sec` | `0.1` | 保留；J1 只换时钟域 |
| `dynamic_voxel_min_hits` | `3` | 保留；J2 待观测 |
| `dynamic_voxel_observation_window_sec` | `0.5` | 保留 |
| `dynamic_voxel_max_age_sec` | `0.5` | 保留 |
| `dynamic_voxel_min_observation_dt` | `0.01` | 保留 |
| `dynamic_voxel_min_observation_span_sec` | `0.05` | 保留 |
| LiDAR stale gate | `4.0 s` | 保留，不改 |
| `use_sim_time` | `false` | 保留，不改 |
| 发布 valid cloud 时间戳 | source header | 保留 provenance；clear 用当前 ROS time |

本轮不实施 J1/J2。J1 是必要且可证的时钟域修复；J2 属“需要调研”，须先补逐 cell 观测再决定。待独立 Reviewer 核对新增结论后，再进入最小修复与一次验证。
