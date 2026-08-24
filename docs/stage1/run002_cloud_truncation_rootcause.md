# run_002 点云流截断根因分析（plan.md §7.11.6 T0）

日期：2026-08-24
执行者：Coder（按 §0 协议，最终判定权在 Planner）
对象：`output/record_run_v2/recordings/run_002`（2026-07-04 20:42--20:46 录制）
结论状态：**截断定位为录制端消费停止（非发布端停发）；143.79 s 停止的线程级机制（异常死亡 vs 卡死）从盘面证据无法唯一确定**，已按 T0 要求落地永久计数器/日志与回归测试，run_003 录制时可直接检出故障层。

---

## 1. 现象（复核确认）

| 事实 | 数值 | 来源 |
|---|---|---|
| 录制点云数 / 关键帧数 | 1667 / 526 | manifest.jsonl |
| 点云源时间跨度 | 143.79 s | pointclouds/*.npz ts |
| 关键帧源时间跨度 | 174.28 s | keyframes/*.npz ts |
| 最后一个点云文件的**写盘时刻**比最后一个关键帧晚 | +27.27 s（wall） | 文件 mtime |
| 写盘滞后（mtime − ts）p50/p95/max | 54.1 / 61.1 / 62.2 s（点云）；0.067 / 0.242 / 4.70 s（关键帧） | 同上 |
| 点云 count 最小值 / 中位数 | **恰为 100** / 1274 | 同上 |
| count < 100 的录制云数量 | 0 / 1667 | 同上 |
| 相邻点云间隔 p50 / max（截至断流前） | 0.041 s / 3.53 s | 同上 |
| manifest 尾部结构 | 最后一条 KF 之后仍有 **256 条纯 P 条目**继续追加 | manifest.jsonl |

## 2. 四个预设假设的逐一裁决

### H1 `_ingest_loop` 的 min_new_points 过滤先于 save_pointcloud —— **确认存在（已修复），但不能解释截断**

- **证据**：1667 朵录制云的 count 最小值恰好等于阈值 100（`PointCloudProvider.min_new_points` 默认值，`train_slam.py` 未显式传参）。自然分布恰好以阈值截底、且无一低于阈值的概率可忽略——这是过滤生效的直接签名。
- **为何不能解释截断**：过滤只丢弃 count<100 的单朵云；断流前末段点数中位数 ~1200（每 10 s 源时间窗仍有 31--91 朵被录制的云），不存在"全部点云低于阈值"的可能。
- **修复**：`scene/__init__.py::_ingest_loop` 将 `save_pointcloud` 移到 min_new_points 过滤之前；过滤仅影响 bootstrap/extend。回归测试：`scripts/test_recording_counters.py::test_record_before_min_new_points_filter`。

### H2 `pointcloud_queue` 满（maxsize=500）后静默丢弃 —— **确认长期发生（已加计数与告警）**

- **证据**：写盘滞后从 0 单调增长到 ~60 s 后维持（分段滞后 29→37→52→58→55→60→57 s），是 FIFO 队列长期饱和、消费速率 (~11.6 云/s) 远低于生产速率的特征。S0.1 实测同 FAST-LIVO2 版本 `/cloud_registered` ≈40 Hz；本会话仅录得 1667/(143.8 s)≈11.6 云/s，即**约 3/4 的到达点云从未进入录制**（跨会话参考值，非本会话实测到达率）。
- **为何不能单独解释截断**：满队列丢的是"新到的"，队列尾部始终保留较新云；bag 结束后排空积压时最后写出者应为接近 bag 末尾的云，而非 143.79 s 的云。必须叠加"消费在 143.79 s 后不再取出"才能自洽（见 §3）。
- **修复**：`ros_bridge.py::pc_callback` 对 received/enqueued/dropped_queue_full/invalid_empty/missing_fields 全量计数，满队丢弃打节流告警，并周期输出 `[PC_STATS]` 心跳。

### H3 FAST-LIVO2 停止发布 `/cloud_registered` —— **排除**

判别逻辑：`pc_callback` 更新 `_pc_cache`（maxlen=30，约 0.75 s 覆盖）与入队在同一回调中，且**不经过队列**。若发布端在 143.79 s 停发，缓存将冻结在 143.05--143.79 s 的云；之后的关键帧要么拿不到 depth（dt 门控拒绝），要么只能拿到过期投影。

- **投影器阳性对照**：用录制云 + keyframe 自带 pose/K 重投影，kf300/kf350/kf410 与其保存的 `lidar_depth` 有限像素 jaccard = 0.959 / 1.000 / 1.000（dt≈0 时逐像素一致），证明重投影方法与录制时一致。
- **尾帧检验 A（过期投影不可能）**：把最后一朵录制云（src=143.79 s，680 点）投到 kf486--525 的相机，**入界像素 = 0**；缓存同时代（±0.75 s 内）云视角几乎相同，同样无法解释尾帧 63--1665 个有效深度像素。
- **尾帧检验 B（全历史录制云均不符）**：对 kf420/450/480/510/525 用横跨全录制 8 个时代的云逐一投影，最佳 jaccard ≤ 0.011。尾帧深度只能来自**未被录制的晚期新鲜点云**（Mid-360 非重复扫描使相邻云互补，故与任何一朵录制云都不重合；kf200/kf400 的低重叠同样由此解释）。
- **结论**：缓存持续更新至 bag 结束 ⇒ 发布端持续发布 ⇒ 截断不在 FAST-LIVO2 发布端。

### H4 录制线程异常被吞 —— **列为头号嫌疑，线程级机制无法从盘面唯一确定（已加固 + 可观测）**

- **事实链**：(i) 发布端活着（H3 排除）；(ii) 被写出的点云流终止于 src=143.79 s；(iii) 写盘动作持续到 bag 结束后 +27 s（排空积压，manifest 尾部 256 条 P）；(iv) 关键帧录制（CameraProvider 线程）全程正常至 bag 结束。
- **推断**：`pointcloud_queue` 的**消费在 src≈143.79 s 停止**（此后无任何云被出队写盘），而生产与缓存更新继续。旧代码（`scene/__init__.py::_ingest_loop`）中采样 / extent_fn / 加锁 / bootstrap / extend 抛出的任何异常都会直接杀死该 daemon 线程**且不留任何日志**；在该处死锁（如 gaussians_lock）同样表现为消费停止。两种机制与全部盘面证据相容，7 月 4 日当天的源码/字节码已被后续运行覆盖（`__pycache__/` 各 pyc mtime 均 ≥ 7 月 11 日），无法进一步区分。
- **修复（保证复发时可定位）**：
  1. `_process_cloud()` 从 `_ingest_loop()` 拆分，外层 `try/except Exception` 捕获并以 `logerr_throttle` 记录后继续——线程不允许静默死亡；
  2. `_heartbeat()` 每 ≥15 s 输出 `[PointCloudProvider][PC_STATS] dq=... saved=... tiny=... proc=... qsize=N`；
  3. `ros_bridge.pc_callback` 侧计数器（见 H2）。

## 3. 事件时间线（重建）

| wall（相对首个点云写盘） | 源时间 | 事件 |
|---|---|---|
| 0 s | 0 s | 首个点云落盘；随后关键帧开始（+4.3 s） |
| 0--35 s | 0--6.4 s | 队列未饱和，滞后快速爬升 |
| 35--201 s | 6.4--143.8 s | 队列长期饱和；滞后维持 ~55--62 s；录制率 ~9--12 云/s |
| ≈144 s | **≈143.79 s** | **被录制流的最后一朵云（idx1666）的源时间；此后消费侧再无出队** |
| ≈175 s | ≈174.3 s | 最后一个关键帧（kf525）；bag 结束 |
| 175--201 s | （无新数据） | 消费前残留积压继续写盘：manifest 尾部 256 条 P 条目 |
| 201.2 s | — | 最后一次写盘；此后进程存活至训练结束 |

> 注：143.79 s 是"最后被消费的云"的源时间。真实消费停止时刻可能是该云出队的瞬间（其滞后已达 ~57 s），即 wall≈201 s 前后；两者无法从盘面区分，也不影响结论——**消费停摆期间发布端仍在产云并被静默丢弃**。

## 4. 复现步骤

```bash
# 截断取证（§1 表格 + top gaps + 写盘滞后）
conda run -n gs_env python scripts/t0_truncation_analysis.py \
  output/record_run_v2/recordings/run_002 \
  output/S1_1_static_baseline/t0_truncation_analysis.json

# 过期投影判别（H3 排除依据；阳性对照 + 尾帧检验）
conda run -n gs_env python scripts/t0_stale_depth_probe.py

# 逐关键帧覆盖率产物（T0 必须产物格式，T3 门控校验复用）
conda run -n gs_env python scripts/t0_run_coverage.py \
  output/record_run_v2/recordings/run_002 \
  output/S1_1_static_baseline/run002_coverage.json

# 回归测试（CPU，无需 ROS master/CUDA）
conda run -n gs_env python scripts/test_recording_counters.py
```

## 5. 永久计数器/日志检测指南（run_003 起生效）

日志关键字：`[SLAMDataBridge][PC_STATS]`（桥侧）、`[PointCloudProvider][PC_STATS]`（消费侧心跳）。

| 故障层 | 日志特征 |
|---|---|
| FAST-LIVO2 停发 | `recv=` 增长停滞（或增速归零），`last_recv_wall` 不更新；qsize 缓慢下降 |
| 桥解析失败 | `invalid=` 或 `nofields=` 持续增长 |
| 队列饱和丢包 | `drop_full=` 增长且 `enq=` 增速 << `recv=` 增速（run_002 型丢失将从此可见） |
| 消费线程卡死 | `recv=` 正常增长、qsize 持续增大，而 `dq=/saved=` 停滞（心跳仍在打印） |
| 消费线程死亡 | `[PointCloudProvider][PC_STATS]` 心跳完全停止，而桥侧 `recv=` 继续 |
| 单云处理异常 | `cloud processing raised (thread kept alive)` + `rec_err=` 增长（线程存活继续录制） |

## 6. 对 T0 验收标准的对照

- 根因文档给出可复现证据：§2/§3/§4，全部数值可用 §4 脚本重现。
- "重录没复现"不被作为结论：本报告不依赖重录；已落地 §5 永久计数器并在下次录制中检出。
- run_003 重录属 ROS 运行时实验：协议与验收门槛见 `docs/stage1/run003_recording_protocol.md`，由用户执行。

## 7. 边界条件与剩余风险

- 线程级机制（异常 vs 死锁 vs 当时代码的其他分支）标注为**未定论**；当前修复保证的是"必然留下可审计痕迹"，不是对该机制的直接证明。
- H2 的"约 3/4 到达云未被录制"基于跨会话 40 Hz 参考（S0.1），非本会话实测；本会话真实到达率未知。
- 修复后的录制包含 count<100 的小云（此前被过滤），replay 初始化的点数构成会略有变化；这属于恢复完整性，不是行为回退。
- `scripts/t0_stale_depth_probe.py` 的投影使用 keyframe npz 自带 pose/K（软件闭环口径），与 S0.2-R1 相同的限制：只证明软件内部一致性。
