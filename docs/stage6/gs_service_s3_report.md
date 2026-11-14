# GS-S3：定位 RGB 准入断点与 ~300 ms 慢迭代，FlowLedger 单点修复（单次 ON）

日期：2026-10-30。对象：`plan.md` §12.8.43。本报告只交付事实，**不宣布审查通过、不宣布吞吐达标**；不改 `plan.md`、`review.md`、旧报告/审查、冻结清单或旧 attempt。新输出根为 `output/s6/gs_service_s3/`。

## 0. 版本边界（必须先读）

| 版本 | 内容 | 证据等级 |
|---|---|---|
| **v1 / WAL-only** | 仅 `PRAGMA journal_mode=WAL` + `synchronous=NORMAL`；唯一一次真实 run `attempt_20261031T015911Z` | **实测**：3.847493 iter/s（595/154.646143 s），A 恢复 |
| **v2 / CPU-only follow-up** | `poll_checkpoint` 无工作快路径、NVML 全卡采样替 `nvidia-smi`、legacy 动态体素快照按需计算、旧快路径差异表、尾部 `resources` 分组复算 | **仅 CPU 定向测试 + 只读日志复算，没有第二次实跑** |

- v1 的源码/patch/报告原样保存在 `output/s6/gs_service_s3/versions/wal_only_verified_3p8475/`（`manifest.sha256` 固定）。v1 报告中的“ATS 容忍度 0.5 s”和“每 iter `_sh_degree_step` 取锁”是错误口径，本 v2 正文已纠正；快照本身不改，以保留实测版本的原始 hash。
- v2 的任何预期收益都**不能**套到 v1 的 3.8475 iter/s 上；v2 没有新的 iter/s、首更、PSNR 或 checkpoint 读数。
- `>10 iter/s` **仍未实测达到**；v1 原日志、`run_result.json`、R4 账本、checkpoint 均未改写。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 入口前置自检 | **通过**：预算/manifest 19 项 + 设备 0 真实 `torch.zeros(1)` / `synchronize`（rc=0，RTX 3060 Laptop，torch 2.7.1+cu118） |
| 在线训练 | **1 次**（`attempt_20261031T015911Z`），`train_rc=0`、`publisher_rc=0`，无重试/补跑 |
| 输入与预算 | 140 s / 11190 条；`D=ready+160.000000 s`、`C=ready+159.500000 s`、hard 170 s、margin 0.5 s |
| run 收尾 | `run_end` 已写出、FlowLedger 已闭合；`measurement_stop=ready+159.646143 s`，W=154.646143 s |
| **A. RGB 准入** | 同一输入单次前后对照下断流消失：`sync_observation_lost` **4285→21**（RGB 2136→12）；`synced` **585→2757**；`accept_train` **69→360**；synced 最大间隔 **105.344 s→0.348 s**；5 s 桶连续到 135 s+。机制（账本阻塞→ATS 失配）为**中等证据**，非直接观测 |
| **B. 慢迭代（v1 实测）** | **部分定位**：账本 hook **258.89 s→35.90 s**（8.72→0.90 ms/event）；有效吞吐 **3.1596→3.8475 iter/s（+21.8%）**；**未达 >10 iter/s**。v1 残差与 `gaussians_lock` 争用、主线程 1 Hz `nvidia-smi`、以及每轮 legacy 快照的纯读锁一致（相关，不是逐项独占因果） |
| **B. CPU 追加（v2，未实跑）** | ① `poll_checkpoint` 无工作不再取 `map_lock`（6/6 CPU 测试）；② 全卡 1 Hz 采样改用 pynvml（6/6 CPU 测试，fallback 保留）；③ legacy 动态体素快照只在发布/loss 到期时取锁（9/9 CPU 测试）；④ 旧快路径差异表：v1 实跑同时关掉了 exact-vectorized dedup 与 Arm D 锁外去重；⑤ 尾部 `resources` 组 304.721 ms vs 其余 84.626 ms，但两组与扩展在途重叠 0.81/0.86，NVML 节省未测 |
| 服务读数 | 首更 **ready+0.875 s（≤1 s 通过）**；有效完成 **3.8475 iter/s（595/154.646 s）**；`train_timely` **299/346=86.42%（fail）**；`transport_drop` **1144/2658（fail）**；成熟帧完成覆盖 **346/346=100%** |
| 终点 checkpoint | **iteration 609，29295 Gaussians**（CPU 直接加载核对） |
| 质量 | RGB 水位内 **40/40**；PSNR mean **14.5398 dB**、median 14.2689、pooled 14.2245、min 11.5142、max 18.1762 |
| 配置 | seed0 / window32 / reset0.1 / AUX skip / P1 几何；`provider_new_frame_priority_n=1`；`publish_dynamic_voxels=false`；D5/清理关闭；`inrun_terminal_eval=false` |
| 解释边界 | v1 只改账本持久化参数；v2 只做 CPU 代码/只读复算。**未调** slop/队列/地图容量/分辨率/loss/优化器；**未删除 R4 guard、未丢 cloud outcome 计数、未启用锁外路径**；不宣称达标 |

## 2. 开工基线与唯一 ON

- HEAD `ffda461daa70106ea71cb4cbd12809f98724eaaf`，branch `code-advice-priority-implementation`；实际模型 `opencode-go/deepseek-v4.1-flash`。
- dirty 快照：`baseline/git_status_at_start.txt`、`baseline/tracked_diff_at_start.patch`、`baseline/sha256_at_start.txt`、`baseline/head.txt`、`baseline/orig/utils/tmr_flow.py`。未 `git add/commit/reset/checkout`，未动 submodule，未安装环境。
- 唯一命令（完整 argv 见 `commands/run_command.sh`）：
  ```bash
  source /opt/ros/noetic/setup.bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/gs_q1_online_quality_complete.py run \
    --package output/s6/gs_service_s3/package \
    --selfcheck-out output/s6/gs_service_s3/selfcheck \
    --provider-priority-n 1 --publish-dynamic-voxels off \
    --inrun-terminal-eval off --execute
  ```
- 实际训练 argv 核对：`--provider_new_frame_priority_n 1`；无 `--publish_dynamic_voxels`；`--tmr_terminal_eval_manifest ''`；其余 N0 参数与 P1 几何不变。
- 输入发布：140 s 窗口 11190/11190，handshake `phase=complete`、`released=true`。

## 3. 定位与最小修复（机制为中等证据）

### 3.1 定位（同一真实调用链）

S2 账本证据：`run_end.hook_elapsed_ns=258889528077`（258.9 s 线程时间）覆盖 29692 条事件（≈**8.72 ms/event**）。注意这是**多线程累计的 hook 线程时间**，`258.9 > 160.7` 本身**不能**证明 DB 串行饱和；更强的证据是同一 `INSERT`+`commit` 语句的 CPU 微基准（default 1.765 ms/event vs WAL+NORMAL 0.032 ms/event，约 55×）以及单改 WAL 后接收/同步流的恢复。`utils/tmr_flow.FlowLedger.event()` 对**每条事件**执行一次 `INSERT`+`commit()`，且全部事件共用同一把全局 `RLock`：

```python
with self.lock:
    self.db.execute('INSERT INTO events VALUES(?,?,?,?,?)', ...)
    self.db.commit()          # 默认 journal + 每次 fsync
```

这条路径同时被 **ROS 接收/ATS 配对/同步回调/桥接队列/Provider 出队** 和 **训练循环** 调用。默认 rollback journal 下每次 commit 的 fsync 把持锁时间拉长到毫秒级，接收侧被串行拖慢。

### 3.2 为什么这会让 ATS 同步先断

发布侧按计划发出（lateness ≤6 ms）。先校准 ATS 口径：`ros_bridge.py:188-193` 实际是 `ApproximateTimeSynchronizer([img, odom], queue_size=10, slop=0.05)`；`time_alignment_mode` 只在 `sync_callback` 里选 `chosen_ts`（`header`/`recv`/`offset`），**不改变 ATS 的消息头配对**。因此**不能**写“ATS 容忍度 = 10 × 0.05 = 0.5 s”；`0.05 s` 是 ATS slop，`10` 是队列深度；10 帧在约 20 Hz 输入下约 0.5 s 只是**队列时间跨度估计**，不是 slop，也不是被超过的门限。

机制证据按强弱分开：

- **强证据**：flow receive tap 在 `ros_bridge.py:178-180` 注册在 ATS 之前（源码顺序），所以 tap 的 DB 写入会挡在 ATS 之前；单改 WAL（不动 ATS/slop/queue）后，`synced` 585→2757、`sync_observation_lost` 4285→21、synced 最大间隔 105.344→0.348 s，且输入与其余配置不变。S2 中 sync 于 ready+**37.31 s** 停摆、ready+**142.65 s** 恢复；按 ready 相对时间窗 `[37.31, 142.65)` 复算，窗内 RGB 接收 **2136**、同窗 `sync_observation_lost` **2128**、`synced` 1（旧报告“2085”没有窗口来源，不再沿用）。断点在**同步之前**，不是 `low_motion`（`low_motion` 最后一条是 ready+37.557 s，之后没有）。
- **Q2 同模式**：Q2（默认 journal）RGB `synced` 停于 ready+**92.49 s**、恢复于 ready+**143.42 s**，最大间隔 50.93 s；与 S2 一样，恢复点都靠近最后一个 RGB 接收（约 142.3–142.6 s，即输入 140 s + 源时钟偏移末端）。这个“末端恢复”的共同模式**未解释**，可能是 ATS 释放/冲刷与输入末端相关，也可能是巧合；它**不作为 WAL 证据的一部分**。
- **中等证据**：停摆/恢复的时刻与“接收侧被阻塞 → ATS 队列在 10 帧容量内凑不齐对 → tap 记录被逐出/ID 复用”的路径一致；`sync_observation_lost` 的原始 reason 是 `receive_object_id_reused_after_ATS_release` 与 `receive_tap_cache_eviction; ATS outcome not directly observable`。
- **弱/未证**：没有直接 instrument ATS 内部逐消息配对延迟或队列丢弃；不能声称“odom/rgb 延迟差超过 0.05 s slop”，也不能把 0.5 s 当 ATS 容忍度。WAL 后流恢复支持“阻塞在接收/账本侧”的机制，但精确的 ATS 失配点仍未被直接观测。

### 3.3 最小修复

`utils/tmr_flow.FlowLedger.__init__` 增加两行 PRAGMA：

```python
self.db.execute('PRAGMA journal_mode=WAL')
self.db.execute('PRAGMA synchronous=NORMAL')
```

- 保留全部事件、`event_id`、`monotonic_ns`、payload 与顺序；不改任何计数器/门限/指标定义。
- `synchronous=NORMAL` 只放弃“每次 commit 的掉电持久性”，崩溃一致性仍由 WAL 保证。
- 只改这一个主导写入点；R3 `inputs.sqlite3`（~10/s）与 `frame_lifecycle`（~90 行）量级远小于 185/s，未改。

### 3.4 CPU 自检（全部 exit 0）

`analysis/ledger_tests.log`（`scripts/test_gs_s3_ledger.py`，5/5 PASS）：

| 测试 | 内容 |
|---|---|
| `test_pragma_wal_normal` | 连接实际 `journal_mode=wal`、`synchronous=1(NORMAL)` |
| `test_round_trip_preserves_every_field` | 写入/读回事件字段逐字节一致 |
| `test_concurrent_writers_no_loss_no_duplicate` | 多线程并发写入无丢失、无重复 |
| `test_wal_commit_is_far_cheaper_than_default` | 同一 INSERT+commit 语句 WAL≥5× 便宜 |
| `test_integrity_matches_in_memory_rows` | 关闭后 `events.jsonl`/完整性评估与内存行一致 |

同一语句的独立微基准 `analysis/s2_ledger_cost.json`：default **1.765 ms/event**（p50 1.671），WAL+NORMAL **0.032 ms/event**（p50 0.038），约 **55×**。

既有 R4 回归 `scripts/test_tmr_r4.py`：**21/21 PASS**，证据 `analysis/tmr_r4_regression/`。

## 4. A：准入连续性（S2 → S3）

### 4.1 计数与间隔

| 计数 | S2 | S3 | 说明 |
|---|---:|---:|---|
| `rgb_received` | 2721 | 2797 | 同一 140 s 输入 |
| `odom_received` | 2798 | 2798 | 同一输入 |
| `sync_observation_lost`（总） | **4285** | **21** | RGB 2136→12；odom 2149→9 |
| `synced` | **585** | **2757** | 几乎全部接收帧完成同步 |
| `enqueued` | 585 | 2757 | 同步后全部入队 |
| `dequeued` | 435 | 1559 | 队列满前的准入 |
| `drop_full` | 3100 | 3573 | 更多帧进入队列 → 绝对丢数上升 |
| `policy_reject` | 345 | 1128 | **全部 `low_motion`**（无 outlier） |
| `accept_train` | **69** | **360** | 唯一 occurrence 360/360 |
| `accept_test` | 21 | 71 | |
| `flush` | 150 | 1198 | |

注：S2 的 RGB `sync_observation_lost` **总计 2136**，其中 ready 窗 `[37.31,142.65)` 内 **2128**、`synced` 1；S3 RGB 总 **12**。窗内数与全程总数不可混用。

| 最大间隔（s） | S2 | S3 |
|---|---:|---:|
| `synced`（RGB） | **105.344** | **0.348** |
| `enqueued`（RGB） | 105.362 | 0.349 |
| `dequeued`（RGB） | 105.187 | 0.524 |
| `rgb_received` | 0.405 | 0.351 |
| `accept_train` | 2.808 | 2.180 |
| `optimizer_completed` | 0.709 | 1.111 |

`optimizer_completed` 最大间隔从 0.709 s 升到 1.111 s，是**更多帧被训练**带来的正常尾部；不是断档。

### 4.2 源进度水位（按源流，不混用 wall）

| 阶段 | S2 源进度最大（s） | S3 源进度最大（s） |
|---|---:|---:|
| RGB `rgb_received` | 136.637282 | **139.918805** |
| RGB `synced` | 136.637282 | **139.918805** |
| RGB ledger admitted（`dequeued`） | 136.637282 | **139.918805** |
| RGB `accept_train` | **28.607137** | **139.868476** |
| RGB `optimizer_completed` | **28.607137** | **139.868476** |
| odom `odom_received` | 139.928871 | 139.928871 |
| cloud admitted | 84.436536 | 104.007037 |

S3 的训练接纳/完成水位到达 **139.868 s**（S2 只有 28.607 s），说明 RGB 消费是**连续**到发布结束，而不是尾部少量包。cloud 水位单列，不当作 RGB cutoff。

### 4.3 5 s 桶（RGB）

| bin start (s) | recv | synced | enq | deq | accept_train | policy_reject |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 99 | 98 | 97 | 44 | 14 | 27 |
| 30 | 100 | 97 | 97 | 61 | 16 | 42 |
| 60 | 100 | 100 | 100 | 71 | 10 | 60 |
| 90 | 100 | 100 | 100 | 55 | 9 | 42 |
| 120 | 101 | 100 | 100 | 36 | 15 | 17 |
| **135** | **98** | **98** | **98** | **45** | **13** | **30** |

0–135 s 的 28 个桶中 `recv/synced/enq/deq/accept_train` 全部非零；140 s 桶无事件（发布已结束）。完整 29 桶见 `analysis/s3_ledger_analysis.json`。

**A 结论：** 断点确实在账本写入饱和→ATS 配对失配，修复后准入/训练连续到源流末尾。`sync_observation_lost` 已不再是尾部主导（21 条，其中 RGB 12），但仍是未关联记录，不等同真实丢帧。

## 5. B：~300 ms 慢迭代（部分定位，未达标）

### 5.1 账本本身已不再是主因

| 项 | S2 | S3 |
|---|---:|---:|
| `run_end.hook_elapsed_ns` | 258.890 s | **35.897 s** |
| 每事件 hook | 8.719 ms | **0.900 ms** |
| 有效完成 iter/s（W 内） | 3.1596（489/154.764） | **3.8475（595/154.646）** |
| ready→D 完成数 | 499 | 607 |

账本修复贡献 **+21.8%** 吞吐，但没有达到 >10 iter/s。

### 5.2 精确不相交分解（594 个 selected 区间，host monotonic）

| 区间 | 均值 | p50 | p90 | max |
|---|---:|---:|---:|---:|
| selected → submit_request | **0.59 ms** | 0.09 | 0.44 | 135.3 |
| submit_request → lock_acquired | **65.54 ms** | 25.59 | 182.39 | 331.0 |
| lock_acquired → submit | **42.95 ms** | 42.74 | 54.60 | 128.8 |
| submit → completed（GPU event sync） | **15.64 ms** | 15.48 | 21.21 | 41.4 |
| completed → next selected | **134.65 ms** | 91.98 | 332.43 | 1003.8 |
| **合计（selected→next selected）** | **259.37 ms** | — | — | — |

`submit_request → lock_acquired` 就是 `gaussians_lock` 的**获取等待**（`utils/submit_ledger.acquired` 记录）；`lock_acquired → submit` 是锁内的 render+loss+backward+densify（`submit_after_lock` 在 `optimizer.step` 前）。`completed → next selected` 是下一轮循环头：`r3_probe.poll_checkpoint()`（v1 无条件取同一把 `map_lock`）、`r4_flow.resource()`、`_sh_degree_step()`（**只在 `iteration % 1000 == 0` 时取锁；v1 仅 609 迭代，实际 0 次**）、选帧、`selected` 事件。

**边界跨度不等于纯 GPU 下限。** `lock_acquired→submit + submit→completed = 58.6 ms` 包含锁内 CPU（render/loss/backward/densify、账本 emit）与 GPU event sync，是“该段边界”的跨度；它的算术倒数约 17.1 iter/s 只是零等待假设，**不是历史 14–17 Hz 的实测口径**（历史值来自 phase3 的 60 s 窗口、不同配置/输入，见 §9.1）。因此本报告只说本 run 约 200 ms 的超出量出现在锁等待与循环尾，**不**把它当作“render/optimizer 纯 GPU 时间”的证明，也不与旧 14–17 Hz 作“回归”式单一归因。

### 5.3 既有 loss_log 分模块计时（每 10 iter 采样，非全量）

| 字段 | S2 mean | S3 mean | 备注 |
|---|---:|---:|---|
| `iter_total_sec` | 167.04 ms | **134.53 ms** | `_t0`→`_t3` |
| `render_loss_sec` | 112.63 ms | **93.33 ms** | 跨度含 sched+选帧+锁等待+render/loss，**不是纯 render** |
| `backward_sec` | 4.06 ms | 3.75 ms | |
| `optimizer_step_sec` | 50.35 ms | 36.58 ms | |
| `densify_merge_sec` | 0.00 ms | 0.88 ms | |

loss_log 的 `iter_total_sec`（134.5 ms）与账本 `selected→completed`（124.7 ms）同量级；两者采样口径不同（60 行 vs 594 区间），不互相替代。`render_loss_sec`/`optimizer_step_sec` 是主机 wall-clock 跨度，含 CPU 启动与同步；**GPU 纯计算未单独计时**。训练线程在账本上的**独占时长也未知**；不能用全线程 hook 平均乘训练事件数当上界。

### 5.4 未解 junction：`gaussians_lock` 串行化

同一把 `gaussians_lock` 在本 run 中被以下路径争用（先纠正 v1 报告的两处误判）：

| 使用者 | v1 实际次数 | 持锁/跨度 |
|---|---:|---:|
| 训练迭代（render→…→optimizer.step） | 594 | `lock_acquired→submit` 42.95 ms 均值 |
| 训练循环头 `poll_checkpoint` | **每 iter 1 次**（v1 无条件取 `map_lock`） | 含在 134.65 ms 尾部 |
| `_sh_degree_step` | **0 次**（`iteration % 1000 != 0` 时在锁外返回；v1 仅 609 iter） | — |
| legacy `_publish_dynamic_voxel_snapshot` | **每 iter 1 次**（`publish_dynamic_voxels=false` 时仍调用，`publisher=None` 在取锁后才返回） | 含在 134.65 ms 尾部 |
| 点云摄入 `pointcloud_extend` | **812** | submit→completion **132.10 ms 均值**（p50 129.33、p90 209.17、max 321.77），总计 **107.27 s** |

`pointcloud_extend` 的 submit→completion 含“等训练释放锁”的时间，现有事件无法把等待与实际 extend 拆开；812 次 × 132 ms 与训练侧 65.5 ms 获取等待、134.6 ms 循环尾同量级，但**不能当作逐项独占因果**。

已有 CPU 复算（`review_evidence/recount_extend_overlap.*`）：训练侧锁等待 596 次、合计 **39.0 s**，其中 **93.4%（36.4 s）**与 `pointcloud_extend` 在途区间重叠；循环尾合计 **80.0 s**，其中 **83.4%（66.7 s）**与在途重叠。注意这里的“在途”=`submit→completion`，**包含扩展自身等待锁的时间**，不是持锁时长，也不能证明扩展是唯一原因。它说明：扩展在途/锁争用是重要候选，但实际持锁长度与采样独占时间仍未知。

v1 按真实 run 的最小范围只修了 WAL；**本轮明确授权阻塞类 CPU 修复**，v2 已追加：① `poll_checkpoint` 无工作快路径；② NVML 替换 1 Hz `nvidia-smi`；③ legacy 快照仅在“真实发布到期或 loss 行到期”时计算。三项都没有第二次实跑，不能把它们写成已实现的 iter/s。测量入口关掉的 exact-vectorized / Arm D 快路径见 §9；较大的 R4 锁外观测兼容**尚未实施**，原因是技术范围与等价性未证，**不是“没有授权”**。

**B 结论：** 账本拥塞已修复并带来 +21.8%；剩余 ~200 ms/iter 的边界跨度与 `gaussians_lock` 争用/循环尾一致，但 v1 未逐项证明独占因果；目标 >10 iter/s **未达成**，不伪造通过。

## 6. 服务读数（同 S2 的 W/成熟定义）

`W=[ready+5 s, min(measurement_stop, run_end))`；本次 W=154.646143 s（`window_complete=false`，距 D 0.354 s）。

| 指标 | S2 | 本次 S3 | 备注 |
|---|---:|---:|---|
| **首更（first update）** | — | **ready+0.875 s** | 首个有效 `optimizer_completed` 的**启动单样本**；不是 ≤1 s 门，也不代表后续及时率 |
| **有效完成 iter/s** | 3.159648 | **3.847493（595/154.646）** | W 内唯一有效完成 |
| `train_timely`（recv→首更 ≤1 s） | 49/61=80.33% | **299/346=86.42%** | 95% 门 **fail** |
| `transport_drop` | 122/517 | **1144/2658** | 5% 门 **fail**；准入变多后队列溢出绝对数上升 |
| 成熟帧完成覆盖 | 61/61 | **346/346=100%** | `mature_uncompleted=0` |
| recv→accept p50 | 0.329 s | **0.031 s** | n=346 |
| accept→首次完成 p50 / p95 | 0.353 / 0.542 s | **0.453 / 1.273 s** | 单帧变慢与锁争用一致 |
| recv→首次完成 p50 / p95 | 0.663 / 1.520 s | **0.504 / 1.405 s** | |
| 终点 Gaussian | 40959 | **29295** | iter 609 |

- `train_timely` 的分母从 61 升到 346，是“更多帧真的被接纳”的直接结果；86.42% 仍低于 95%，按原门禁记为 fail。
- `transport_drop` 上升不是 A 回退：同步恢复后更多帧进入队列，队列满丢弃绝对数自然上升；该计数按原定义保留，未调队列容量。
- 首更 0.875 s 是**服务启动单样本**，不是“≤1 s 通过”；持续及时率只有 **299/346=86.42%**（95% 门 fail）。GPU 纯计算时长与训练线程账本独占时长仍**未知**，不能从边界跨度反推。

## 7. 质量（同一终点 checkpoint，原固定 40 清单，RGB 水位内）

- cutoff 使用独立 RGB admitted **139.918805 s**；原 40 图 **40/40** 全部满足 `rgb_progress_sec <= cutoff`（S2 为 39/40）。
- 汇总（`fixed40_rgb_watermark_subset/summary.json`）：PSNR mean **14.5398049**、median 14.2688570、pooled 14.2244645、min 11.5141623、max 18.1761854；SSIM mean 0.5506369。
- 逐图 `per_image.csv`；最差 5 图 `worst_*_compare.png` 仅作诊断，不作质量结论。
- 与 S2 的 39/40 均值 14.5419 dB 相差 −0.0021 dB，量级在诊断噪声内；**不同子集/不同 checkpoint，不能判质量升降**。
- **正式质量不可采纳的 manifest 事实**：终点 manifest 写明 `quality_adopt=false`、`strict_same_budget_quality_adopt=false`、`target_rows_status='independent; 120/140 missing rows remain separate'`、`target_label='actual_consumed_watermark_not_target_140'`；本轮 `inrun_terminal_eval=off`，没有 `terminal_fixed40/manifest.json`。因此正式 fixed-40 终点未生成，14.5398 **仅为诊断**。

## 8. 缺失、失败与边界

- **B 未达标**：3.8475 iter/s，目标 >10 iter/s；v1 残差与 `gaussians_lock` 争用/扩展在途（训练等待 93.4%、循环尾 83.4% 重叠）、1 Hz 全卡采样、legacy 纯读锁一致，但都是相关/候选，不是逐项独占因果。v2 只做 CPU 修复/复算（见 §5.4、§9–13）。
- **v2 没有第二次实跑**：`>10 iter/s` 未实测达到；v2 的 poll fast path、NVML、legacy 快照、快路径差异表都没有新的 iter/s/首更/PSNR 读数，不能套到 v1 的 3.8475。
- `transport_drop` 与 `train_timely` 均为 **fail**，按原门禁保留；未调队列/slop/地图容量/分辨率/loss/优化器。
- 5 s 桶只覆盖 RGB/odom 接收、同步、入队/出队、接纳/拒绝；`drop_full` 按原定义保留，未进入接纳连续性表。
- `sync_observation_lost` 仍是未关联同步记录（RGB 12、odom 9），不等同真实丢帧或积压。
- S2 恢复于 ready+142.65 s、Q2 恢复于 ready+143.42 s，都靠近输入末端（最后一个 RGB 接收约 142.3–142.6 s）；这个共同模式**未解释**，不能作为 WAL 证据的一部分。Q2 停滞 92.49→143.42 s 已补入 §3.2。
- 账本 `hook_ns` 的 `+=` 在锁外，存在轻微数据竞争；本轮未改，避免改变指标定义。它只影响 `run_end.hook_elapsed_ns` 的精确性，不影响事件/计数。
- 未更新 `docs/paper_evidence.md`；不修改 `plan.md`/`review.md`/冻结清单/旧 attempt；不宣布审查通过。
- v1 只改 `utils/tmr_flow.py` 的两行 PRAGMA；v2 追加 `utils/tmr_boundary.py` 的无工作快路径、`utils/tmr_flow.py` 的 NVML 分支、`train_slam.py` 的 legacy 快照按需计算。`task.diff/task.patch` 相对**开工 dirty 基线**生成，只含本任务改动（`bind_common_deadline`、既有 `train_slam.py` dirty 等被排除，`train_slam.py` 只出现本任务的 `_legacy_dynamic_voxel_log_fields` hunk）。
- `scripts/test_tm_kf_stop_gate.py` 在本工作树会因 `scripts/tm_kf_e_runner.py` 既有 dirty 源哈希不匹配而 rc=1；这是预检环境条件，不是本轮改动，未用它作回归证据。

## 9. CPU-only 追加：旧快路径被测量入口关掉的差异（未实跑）

### 9.1 早期“14–17 Hz”的实际口径与配置差异

旧报告的 17.1/17.2 Hz 是 phase3 **稳定 12 窗子集**的中位；同口径（`fps_log.csv` 5 s 窗口）复算（`review_evidence/recount_fps5s.*`）：

| 运行 | 5 s 窗口中位 | 含 0 窗均值 | 整段 iter/s | 备注 |
|---|---:|---:|---:|---|
| `phase3_r1`（Arm D） | 16.4 | 12.9 | 12.8 | 30 窗；17.1 为稳定 12 窗子集中位 |
| `phase3_r2`（Arm D） | 16.2 | 12.6 | 12.5 | |
| `phase3_base_r1`（锁内） | 12.1 | 9.3 | 9.2 | |
| `phase3_base_r2`（锁内） | 12.2 | 9.4 | 9.3 | |
| **S3 ctl_s0（WAL，W 内）** | **3.6** | **3.84** | **3.85** | 31 窗；595/154.646=3.8475 |

- 同口径差距约 **3.3–4.6 倍**，不是“14–17 → 3.1–3.6”；也不能用 17.1 的算术倒数当历史实测。
- 旧 phase3 的 `iter_total` 中位 63.6/60.9（base）、42.6/41.7（Arm D），`lock_wait` 29→0 ms（`e_s6_r2_phase3_report.md` §3）。

配置不同质（核 `slam_cfg.json`/run_notes）：

| 项 | 旧 phase3 | S3 |
|---|---|---|
| dynamic voxel 发布 | `publish_dynamic_voxels=True`，每轮发布+快照 | `False`；legacy 快照仍每轮调用（v2 已按需） |
| dedup | r1/r2 `lockfree_dedup=True`（锁外）；base 锁内；无 exact 键 | `use_exact_vectorized_dedup=False` + `--loop_dedup`；`lockfree_dedup=False` |
| R3/R4 账本与共享锁 | 无 R3/R4；voxel 锁与 `gaussians_lock` 分离 | R4 开；voxel 锁=`gaussians_lock`；SQLite + resources 1 Hz |
| 同机 FAST-LIVO2 | 是 | **未在 S3 核实，不能确认相同** |
| 终点点数 | 41.6k–45.9k | 29.3k |
| 输入/窗口 | Dynamic01，120 s 测量 | 140 s 输入，W=154.6 s |

**结论：旧 14–17 Hz 只能作口径参照，不能据此写“回归”或“唯一来源”。** R3 G2/G4 的 exact-vectorized 是另一条已落地路径（`iter_total` −23.0%/−24.7%，`extend_copy_dedup` 54→24 s；离线 69/69 逐元素一致，约 17–18×）。

### 9.3 当前 S3 实跑实际关掉了什么

| 快路径 | 代码/入口 | 当前 S3 | 结果 |
|---|---|---|---|
| exact-vectorized dedup | `train_slam.py:6642` 默认 `True`；`:6645 --loop_dedup` 置 `False`；`scripts/tm_budget_runner.py:264` 写 `use_exact_vectorized_dedup=False`、`:375` 追加 `--loop_dedup` | **OFF**（实际 train argv 含 `--loop_dedup`；`slam_cfg.json.use_exact_vectorized_dedup=false`） | 摄入锁内跑 Python 3×3×3 循环去重 |
| Arm D 锁外去重 | `--lockfree_dedup` / `:6650 --use_epoch_dedup` 别名 | **OFF**：`train_slam.py:3427-3428` 在 `--tmr_r4_dir` 开启时直接 `raise ValueError('R4 cloud outcome tracing currently requires lockfree_dedup OFF')` | R4 计数完整，但 17.1–17.2 Hz 路径不可用 |
| 当前实际路径 | `--loop_dedup` + R4 guard | 两者都关 | **最慢去重配置**，不能与 14–17 Hz 两臂直接比较 |

**等价性证据（CPU）：** `scripts/test_exact_vectorized_dedup.py` 69/69 PASS：8 个边界用例 + 61 个真实点云帧的 `kept` 与循环路径逐元素一致；真实帧 `loop≈10.5–10.7 s` vs `exact≈0.60 s`，**约 17–18×**（`analysis/cpu_followup/test_exact_vectorized_dedup.log`）。

### 9.4 具体适配方案（本轮不启用）

1. **exact-vectorized（低风险，建议下一步单独 ON）**：把测量入口的 arm 配置从 `use_exact_vectorized_dedup=False` 改为 `True`（或去掉 `--loop_dedup`）。这是已落地、默认 ON、逐元素等价的路径；需要更新 T-M4 parity 断言并**再跑一次真实验证**才能报告吞吐。本轮不改，因为唯一实跑已经用掉，改了入口就没有对应的实测读数。
2. **R4 + Arm D（中风险，先做 CPU 适配）**：R4 guard 不能删；需要把 `cloud_sampled` / `cloud_outcome` / `map_epoch` 的发射点接到锁外路径的“锁内 epoch 重检 + 原子提交”分支，按 occurrence 保持一次且计数不丢；用现有 `test_lock_snapshot_consistency.py`（需要 CUDA）和 R4 fixture 对照 in-lock/out-of-lock 的 cloud outcome 总数。未完成前保持 guard，不启新路径。

> §10–§12 均为 CPU-only 修复，未做第二次实跑；没有新的 iter/s/首更/PSNR 读数。

## 10. CPU-only 修复：`poll_checkpoint` 无工作快路径（未实跑）

- 接点：`utils/tmr_boundary.py:1089` 的 `poll_checkpoint` 原来**每轮无条件** `with self.map_lock`；在无 deadline、无 wall-budget、无 pending snapshot 工作时，这次取锁是纯开销，且在下一 `selected` 之前再抢一次 `gaussians_lock`。
- 修改：先计算 `deadline_due / wall_due / pending_due`，三者都不成立时直接 `return None`；任一成立才进入原锁内逻辑。原 `before_terminal` join 仍在取锁之前；锁内仍用**新读的时钟**重新判断 deadline；stop gate / terminal capture / `_finalize_missing_targets` / pending topics 分支原样保留。`hard_limit_ns` 本来就不在 `poll_checkpoint` 内，而由训练循环随后的 `stop_requested()` 检查，未改；wall budget 仍走慢路径。
- 无“不能安全改”的分支：三个 in-lock 分支正好覆盖全部副作用；frozen 且无 deadline 时旧代码取锁后也不做任何事，因此快路径返回 `None` 与旧行为等价（`test_frozen_without_deadline_skips_map_lock`）。
- CPU 测试（`scripts/test_gs_s3_poll_fastpath.py`，6/6 PASS，`analysis/cpu_followup/test_gs_s3_poll_fastpath.log`）：
  - 无工作 → `map_lock.enters==0`；
  - deadline 未到 → 不取锁；frozen 且无 deadline → 不取锁；
  - deadline 到 → 先 `before_terminal` 再取锁、仍 checkpoint；
  - wall budget 到 → 取锁、freeze、写 `measurement_stopped`；
  - pending `{'rgb','cloud'}` → 取锁、仍 checkpoint。
- 并发语义：预检读取 `pending_topics`/`frozen` 不持锁；若与摄入线程同时变化，最多推迟到下一次 poll（约一轮）生效，不丢数据。既有 R3/R4 边界回归此前已跑（4/4、16/16、21/21），本轮未重跑。

## 11. CPU-only 修复：NVML 全卡 1 Hz 采样（未实跑）

- 接点：`utils/tmr_flow.FlowLedger.resource()` 每 1 Hz 在**训练主线程**调用 `_whole_card_sample()`；旧实现 `subprocess.run(['nvidia-smi', ...], timeout=1.0)`，每次创建子进程并等待。
- 修改：优先用进程内 `pynvml.nvmlDeviceGetMemoryInfo(nvmlDeviceGetHandleByIndex(0))` 读**全卡 used/total 字节**；`nvmlInit`/查询失败时保留原 `nvidia-smi` fallback。采样频率、`whole_card_peak_bytes`、`whole_card_total_bytes`、`whole_card_sampled_peak_bytes`、`whole_card_sample_count`、`whole_card_sample_hz=1`、`whole_card_peak_semantics`、`whole_card_status` 与收尾 `whole_card_sampling_summary` 均未改。数值粒度由旧 `nvidia-smi` 的 **1 MiB 整数**变为 NVML **字节精确值**（更精确，不是口径变化）。
- CPU 测试（`scripts/test_gs_s3_resource_nvml.py`，6/6 PASS，`analysis/cpu_followup/test_gs_s3_resource_nvml.log`）：NVML 成功且不 spawn 子进程；init 失败回退 `nvidia-smi`；query 失败回退；两者都失败返回 `unavailable`；`resource()` 三次采样的峰值/总量/计数/状态字段逐项核对。

## 12. CPU-only 修复：legacy 动态体素快照按需计算（未实跑）

- 接点：`train_slam.py` 训练尾部的 legacy 分支。v1 在 `publish_dynamic_voxels=false`（`dynamic_voxel_pub=None`）时仍**每轮**调用 `_publish_dynamic_voxel_snapshot(publisher=None)`；该函数在 `train_slam.py` 的 `with dynamic_voxel_lock:` 处取锁，而 `_dynamic_voxel_lock_for` 在 R3/R4 开启时把 `dynamic_voxel_lock` 映射为 `gaussians_lock`。`publisher=None` 的提前返回发生在取锁和 `confirmed_with_evidence` **之后**，所以这是一次纯读锁。
- 修改：新增模块级 `_legacy_dynamic_voxel_log_fields(...)`，只在 `真实发布到期`（`publisher is not None and iteration % publish_interval == 0`）或 `loss 行到期`（`iteration % loss_log_interval == 0`）时调用快照；其余轮次返回 `(0, 0.0, 0, None)`，不取锁。`dynamic_order_live` 分支、原发布节拍、发布时传入的 publisher、以及所有裁剪/日志字段语义保持不变。判定**只看** `publish_due`/`log_due`，**不看** `svc_runtime is not None`（它是 import 模块；`publisher=None` 时原函数在 `observe_publish` 之前就 return）。
- 为什么跳过纯读不改变输出：`confirmed_with_evidence` 的 `_is_confirmed` 会 `_trim_observations`，但 `update()` 在每次接受观测时也 trim，`contains()` 也走 `_is_confirmed`；trim 是按时间戳的单调过滤，因此在同一个 `now_ts` 上“中途读过”与“只到最后读”得到同一列表。`update()` 的 ordered stale-cell 删除和 `total_expired_removals` 不在 `_is_confirmed` 里，未受影响。
- 调用点核对（无“更小 now_ts”反例）：`contains()` 的两处调用都用当前/最新观测时间——`train_slam.py:5393` 用本轮 `voxel_now_ts`（:4996/:5005 取自 `latest_observation_ts`），`_dynamic_voxel_contains_locked`（:1673）用 `voxel_map.latest_observation_ts`；`latest_observation_ts` 在 ordered 模式下单调不减（`update` 只在 `observation_ts < latest` 时拒绝）。因此跳过中间读不会让后续 `contains` 在更小的 `now_ts` 上看到“被提前裁掉”的列表。
- CPU 测试（`scripts/test_gs_s3_legacy_snapshot.py`，**9/9 PASS**，`analysis/cpu_followup/test_gs_s3_legacy_snapshot.log`）：
  - pub 关 + 非 loss 轮 → 快照不调用、`map_lock.enters==0`；
  - loss 到期 → 调用、publisher=None、真实 map 下取锁一次且字段与直接调用一致；
  - 真实发布到期 → 调用且 publisher 原样传入；
  - pub 开但既非发布也非 loss → 不调用；
  - ordered map：中途 `confirmed_with_evidence`/`contains` 与完全不读的最终 `confirmed/contains` 数组逐元素一致；窗口内仍确认、窗口外为空；
  - **R8 非空用例**：4 个观测（0.5/1.0/1.5/2.0）、窗口 2.0；中途读 2.6 先裁 0.5，最终读 3.1 再裁 1.0，两侧最终 `confirmed` 均非空（保留 [1.5,2.0]）、`contains=True`、centres/conf/ages/evidence 逐元素一致。

## 13. 尾部统一窗口复算：`resources` 组与 R3 completion 交叉

窗口：`W=[ready+5, min(run_end, measurement_stop))`，`154.646143 s`；594 个“有下一次 selected”的完成区间（W 内 595 个 completion，最后 1 个没有下一 selected）。

| 分组 | n | tail 均值 | R4 completed→R3 completion 均值 | R3 completion→next selected 均值 |
|---|---:|---:|---:|---:|
| tail 内有 `resources` | **135** | **304.721 ms** | 0.421 ms | 304.300 ms |
| tail 内无 `resources` | 459 | **84.626 ms** | 0.423 ms | 84.204 ms |
| `resources` + loss_log | 18 | 361.115 ms | 0.450 ms | 360.665 ms |
| 仅 `resources` | 117 | 296.045 ms | 0.417 ms | 295.629 ms |
| 仅 loss_log | 40 | 109.325 ms | 0.462 ms | 108.863 ms |
| 两者都无 | 419 | **82.268 ms** | 0.419 ms | 81.849 ms |
| preview 在 tail | 11 | 275.001 ms | 0.497 ms | 274.504 ms |
| 无 preview | 583 | 131.999 ms | 0.421 ms | 131.579 ms |

- 全 594 区间：tail 134.648 ms，R4→R3 **0.422 ms**，R3→next **134.226 ms**（与 Planner 的 134.169 ms 同量级）。
- 与 Planner 的数对照：`resources` 组 **135 / 304.721 ms 完全一致**；`无 resources` 本地 459 / 84.626 ms vs Planner 460 / 84.662 ms，只差 1 个区间（W 边界上“最后一个 completion 是否有下一 selected”的记账），不是数据差异。
- **混杂证据（Reviewer 复算，必须一起读）**：含 `resources` 的尾部与 `pointcloud_extend` 在途重叠比例 **0.81**，不含 `resources` 的为 **0.86**；两组尾部都主要由扩展在途时间占据。这**只能说明混杂**：既不能证明“resources 组更长是扩展导致”，也**不能排除** `nvidia-smi` 的独立成本。报告保留 `resources` 组的长尾相关性，但**NVML 节省量未知**，不能把 +220 ms 当作可回收收益。
- **候选归因**：`pointcloud_extend` 在途/锁争用是重要候选（§5.4：训练等待 93.4%、循环尾 83.4% 与在途重叠），但“在途”包含扩展自身等锁，实际持锁长度与采样独占时间均未知。
- **不要**把所有尾部都算作 R3 `note_gpu_completion`：R4→R3 只有 0.42 ms，尾部主要发生在 R3 completion **之后**（采样、poll、选帧、日志）。
- **不要**把跨线程 `hook_elapsed_ns` 总时长当串行占比：S2 的 258.9 s、S3 的 35.9 s 都是多线程累计的 hook 线程时间，不是主循环被串行阻塞的秒数。也不能用“35.9 s / 39904 事件 × 训练事件数”得到 ≤4.5 s 的上界——这是全线程平均的粗估，事件分布/线程差异未知，不是上界，不能用来排除训练线程的账本开销。

## 14. 产物索引

| 路径 | 内容 |
|---|---|
| `output/s6/gs_service_s3/baseline/` | 开工 dirty 快照 + `orig/utils/tmr_flow.py` |
| `output/s6/gs_service_s3/analysis/s3_ledger_analysis.json` | 5 s 桶、间隔、源水位、594 区间分解 |
| `output/s6/gs_service_s3/analysis/s2_ledger_analysis.json` | S2 基线同口径 |
| `output/s6/gs_service_s3/analysis/s3_compare.json` | S2→S3 前后对照 |
| `output/s6/gs_service_s3/analysis/s3_service.json` / `s2_service.json` | 服务读数 |
| `output/s6/gs_service_s3/analysis/s3_watermark.json` / `s2_watermark.json` | 分阶段源水位 |
| `output/s6/gs_service_s3/analysis/s3_timing.json` | 账本区间 + loss_log + 摄入 mutation |
| `output/s6/gs_service_s3/analysis/s2_ledger_cost.json` / `ledger_cost/` | SQLite 写入成本微基准 |
| `output/s6/gs_service_s3/analysis/ledger_tests.log` | 新增 5 项 CPU 回归 |
| `output/s6/gs_service_s3/analysis/tmr_r4_regression/` | 既有 R4 21/21 |
| `output/s6/gs_service_s3/analysis/cpu_followup/` | v2 CPU 回归日志：ledger/poll/NVML/legacy-snapshot/R3a/R3b/R4 + exact-vectorized 等价 |
| `output/s6/gs_service_s3/analysis/s3_tail_groups.json` / `.csv` | `resources`/loss/preview 分组与 R3 completion 交叉 |
| `output/s6/gs_service_s3/versions/wal_only_verified_3p8475/` | v1 实测源码/patch/报告快照 + `manifest.sha256` |
| `output/s6/gs_service_s3/cpu_followup.patch` / `.sha256` | v2 相对 v1 快照的 CPU-only delta |
| `output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/` | 唯一 run 原始日志/账本/checkpoint/R4（未改写） |
| `output/s6/gs_service_s3/fixed40_rgb_watermark_subset/` | 40 图 PSNR 诊断子集 |
| `output/s6/gs_service_s3/commands/` | 实际命令 + 只读分析命令 |
| `output/s6/gs_service_s3/task.diff` / `task.patch` / `task.patch.sha256` | 本轮最小 diff |
