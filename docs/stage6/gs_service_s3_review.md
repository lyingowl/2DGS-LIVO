# GS-S3 独立审查与同轮返修关闭（Haiku 5.5 Reviewer，2026-10-30）

对象：`plan.md` §12.8.43、[GS-S3 报告](gs_service_s3_report.md)（v2 返修后）、`output/s6/gs_service_s3/task.patch` 与 `cpu_followup.patch`。

范围与边界：首轮为只读 CPU 审查；本次为同轮定点返修关闭，只核查返修变更、报告与最终 patch/hash，并重跑 CPU 单测。未做 GPU/CUDA 探测、训练、渲染、ROS 回放、新增对照或补跑。v1 实测版本仍唯一；v2 仅 CPU 功能审；>10 iter/s 目标仍未达。

## 0. 裁定

| 项 | 裁定 |
|---|---|
| 代码（WAL、poll 快路径、NVML、legacy 快照惰性化） | **功能审通过**（CPU 单测重跑通过；惰性快照等价性有非空用例与随机化复核支持） |
| 报告 R1–R8 | **已关闭**（§6 逐条状态；R5 末端恢复保留为未解项，不否认 S3 实测持续处理） |
| 问题1 准入断流 | S3 同一输入下 RGB 同步持续（最大空隙 0.348 s）是**实测事实**；账本阻塞→ATS 失配仍为**中等证据**，ATS 内部未直接观测 |
| 问题2 慢迭代 | 同口径 3.6（5 s 窗口中位）/ 3.85（W 整段）iter/s，**未达 >10**；旧 14–17 Hz 配置不同质，不能直接比较。主瓶颈**未唯一识别**；扩展在途、`resources` 采样的成本均未独占识别 |
| 质量 40/40 子集 | 数值复算一致；**不构成正式终点通过**（`quality_adopt=false`，无正式 fixed-40 产物） |
| 性能与功能的区分 | 本轮**功能可通过、性能未达**，二者分开判定 |

## 1. 可追溯性核验（返修后）

| 核验 | 结果 |
|---|---|
| `task.patch` sha256 | `f2b4d7f58303192c59fad69fd667a83cff50b9195b97a8621a7308567da8bb45`；`task.diff` 与之逐字节相同；`task.patch.sha256` 一致 |
| `cpu_followup.patch` sha256 | `87abc4fb413001fbd0a1be2249bbc1fe05a689a41d912788e990d2a59b602ab7`，`.sha256` 一致 |
| patch 含新非空用例 | 是（`test_ordered_mid_read_nonempty_equivalence`）；patch 中新增行与工作树文件一致 |
| v1 快照 `versions/wal_only_verified_3p8475/manifest.sha256` | 9/9 成功，未改 |
| patch 覆盖范围 | 仅三个已跟踪文件的 S3 hunk（`utils/tmr_flow.py`、`utils/tmr_boundary.py`、`train_slam.py`）及 S3 新增脚本/报告；无 P1/Q2/S2 hunk |
| attempt 原始结果 | 未改写；`run_result.json` `ok=true`，`publisher_rc=0`，handshake `complete/released` |

## 2. 问题1：准入断流

### 2.1 事件核验（ready 相对时间，RGB 口径）

| 运行 | RGB `synced` 停滞 | 最大空隙 | 恢复点 |
|---|---|---|---|
| S2（默认 journal） | 37.31→142.65 s | 105.34 s | 142.65 s（最后 RGB 接收约 142.6 s） |
| Q2（默认 journal） | 92.49→143.42 s | 50.93 s | 143.42 s（最后 RGB 接收约 142.3 s） |
| **S3（WAL）** | 无停滞 | **0.348 s** | 不适用 |

- S2 窗口 `[37.31,142.65)` 内 RGB `sync_observation_lost` 为 **2128**（接收 2136，synced 1）；报告 §4 已注明窗内数与全程总数 2136 不可混用，口径已收口。
- Q2 窗内 RGB 接收 969、`sync_observation_lost` 986（事件时间窗，两者口径不同，不相减）。
- S2 的 `policy_reject` 在 37.08–37.56 s 之后、142.76 s 之前无记录，`low_motion` 最后一条 37.557 s；停滞期不是 policy 拒绝。

### 2.2 S3 持续性（同一 140 s 输入，实测）

- W 内 RGB `synced` 2658、`dequeued` 1514、`accept_train` 346；相邻 `synced` 最大空隙 0.348 s，`accept_train` 最大空隙 2.180 s（同期为 low_motion 拒绝，非停滞）。
- 0–135 s 每个 5 s 桶 RGB 各阶段均非零；最后 `accept_train` 与 `synced` 分别在 139.80、139.81 s。
- **RGB 持续处理至 135 s+ 为通过**（源进度至 139.9 s）。

### 2.3 归因强度与未解项

- 已证：同一输入、只改 WAL/synchronous 后，同步停滞在本次运行中消失；账本写路径在 tap 之前（`ros_bridge.py:178–180` 注册顺序）。
- 中等：`账本阻塞 → ATS 配对失配` 仍是假设；ATS 内部队列/逐消息配对未记录。
- **未解**：S2 与 Q2 的恢复都发生在输入末端（约 142.3–143.4 s）附近，原因未知，不能作为 WAL 证据的一部分。
- `sync_observation_lost` 不等于真实丢帧。

## 3. 问题2：慢迭代

### 3.1 同口径复算（5 s 窗口，与旧 `fps_log.csv` 的 `fps` 定义一致）

| 运行 | 窗口中位 | 含 0 窗均值 | 整段 iter/s |
|---|---:|---:|---:|
| 旧 phase3_r1（Arm D） | 16.4 | 12.9 | 12.8 |
| 旧 phase3_base_r1（锁内） | 12.1 | 9.3 | 9.2 |
| **S3 ctl_s0（WAL，W 内）** | **3.6** | **3.84** | **3.85** |

- 旧 14–17 Hz 为窗口中位（稳定子集 17.1）；同口径差距约 3.3–4.6 倍。
- 配置不同质：旧 phase3 `publish_dynamic_voxels=True`；Arm D（r1/r2）去重在锁外，base 在锁内；S3 为 `use_exact_vectorized_dedup=False`+`--loop_dedup`、`lockfree_dedup=False`，且 R4 开启并使 dynamic voxel 锁与 `gaussians_lock` 共享；终点点数 S3 29.3k 低于旧 41.6–45.9k；同机 FAST-LIVO2 在 S3 未核实。
- 结论：旧数据只作口径参照，不能写成"回归"或"唯一来源"。

### 3.2 S3 单周期分解（595 个 selected→next selected，host monotonic，本次复算）

| 区间 | 均值 | 占周期 |
|---|---:|---:|
| selected→submit_request | 0.59 ms | 0.2% |
| submit_request→lock_acquired（训练侧锁等待） | 65.4 ms | 25.2% |
| lock_acquired→submit（锁内计算） | 43.0 ms | 16.6% |
| submit→GPU sync completed | 15.9 ms | 6.1% |
| completed→next selected（循环尾） | 134.5 ms | 51.8% |
| 合计 | 259.4 ms | 100% |

### 3.3 点云扩展在途与锁等待（时间重叠，非独占）

- `pointcloud_extend` 812 次，`submit→completion` 均值 132.1 ms，在途合计 107.27 s。其在途区间**包含扩展自身等锁**，不是持锁时长。
- 训练侧锁等待中约 93% 与扩展在途区间重叠；循环尾约 83% 与在途重叠。
- 这是**时间重叠的相关证据**，不能证明扩展持锁是唯一或主要瓶颈；扩展持锁的真实临界区长度未计时。

### 3.4 `resources` 1 Hz 采样（修正）

- 含 `resources` 的尾部均值 304.7 ms，不含的 84.6 ms，差约 +220 ms。
- 两组尾部与扩展在途的重叠比例分别为 0.81 与 0.86。该比例只能说明**两组都受在途混杂影响**，不能用来判断差异来自扩展还是 `nvidia-smi`。资源查询也可能发生在训练持锁或阻塞期间，二者可能重叠。
- 因此：**`nvidia-smi` 的独占成本未识别，NVML 替换的潜在收益未测**；不得把 +220 ms 当作可回收收益。

### 3.5 训练线程账本成本与 GPU 计算（未识别）

- 全线程 hook 均值 0.90 ms/事件（35.9 s/39904）是跨线程平均，**不是**训练线程的上界估算，线程分布未知，不能用于排除某项成本。
- GPU 计算与 CPU 启动开销未拆分；`submit→completed` 15.9 ms 含 GPU 工作，但不等于纯 GPU 时间。

### 3.6 修复与收益边界

- 账本修复解释了 S2→S3 的准入断流与 +21.8% 吞吐（中等证据）。
- v2 三项 CPU 修复（poll 快路径、NVML、legacy 惰性快照）功能等价，**收益未测**。它们减少训练线程自身的锁获取，若扩展仍持锁则获取仍会阻塞。
- 未用的现有慢路径：`tm_budget_runner` 关闭了 exact-vectorized 去重（注释为保留 baseline）；`train_slam` 默认开启；R4 guard 只禁止 `lockfree_dedup`，不禁止 exact-vectorized。此为测量基线的配置变更，需单独授权与对照。

## 4. 代码复核（CPU）

- **poll 快路径**：原锁内三分支（deadline/terminal、wall budget freeze、pending checkpoint）与预检一致；`before_terminal` 仍在取锁前；锁内重读时钟。小注意：预检不持锁读取 `pending_topics`/`frozen`，并发变化最多推迟一轮 poll，不丢数据。单测 6/6 PASS（重跑）。
- **legacy 快照惰性化**：发布/loss 到期条件与原条件等价；`publisher=None` 时快照无副作用；ordered 模式下 trim 参考时间单调，惰性 trim 等价。新增非空用例 `test_ordered_mid_read_nonempty_equivalence` 通过（最终 confirmed/contains 非空且与无中途读一致）。随机化复核 400 组、399 组非空、0 不一致（前次复核）。单测 9/9 PASS（重跑）。
- **NVML**：字节精确值替代 MiB 整数（粒度变化，非口径变化）；fallback 保留；`pynvml` 存在，本审查未调用 `nvmlInit`。单测 6/6 PASS（重跑）。
- **WAL**：正常关闭后主库 39904 行与 `events.jsonl` 一致，`run_end` 齐备，WAL 0 字节。提醒：复制目录前需同时带 `-wal/-shm` 或先 checkpoint。单测 5/5 PASS（重跑）。
- **不得删除项**：R4 guard（`train_slam.py:3465–3466`）、cloud outcome/accept 计数与日志均在。

## 5. 质量：40/40 子集

- 复算 `per_image.csv`：40 行，唯一 frame_uid，PSNR mean 14.539805 dB，与 `summary.json` 一致；全部 `rgb_progress_sec` ≤ cutoff。
- 冻结 watermark 标量 139.918805 ≥ 138.137329，标量层面满足。
- 但无 `terminal_fixed40/manifest.json`（离线子集分支），终点 manifest `quality_adopt=false`、`strict_same_budget_quality_adopt=false`、`target_rows_status` 注明 120/140 缺行。
- **判断**：按现有协议不构成正式质量终点通过；PSNR 仅作诊断，不与 14.5808 dB 或 Q1/Q2 基线比较。

## 6. R1–R8 关闭状态

| 编号 | 问题 | 状态 |
|---|---|---|
| R1 | `resources` 归因 nvidia-smi | **已关闭**：报告降为混杂证据；`nvidia-smi` 独占成本与 NVML 收益标为未识别、未测（§3.4） |
| R2 | 扩展争用证据偏弱 | **已关闭**：补重叠统计，并注明在途含自身等锁、非持锁时长、非唯一原因（§3.3） |
| R3 | 14–17 Hz 口径与配置 | **已关闭**：同口径三列 + 配置差异表；差距 3.3–4.6 倍，不写"回归" |
| R4 | S2 "2085" 与复算 2128 | **已关闭**：报告改为窗口内 2128 与全程 2136 分列并注明口径 |
| R5 | S2/Q2 末端恢复未讨论、Q2 未引用 | **已关闭（引用部分）**：补 Q2 92.49→143.42 s；**末端恢复原因仍未解释，保留为未解项**，不否认 S3 实测持续 |
| R6 | 质量 terminal manifest 事实 | **已关闭**：报告补 `quality_adopt=false` 等事实，维持诊断定位 |
| R7 | 账本成本与 GPU 拆分未知 | **已关闭（改为未识别）**：删除不可靠上界，标为未识别残余（§3.5） |
| R8 | legacy 快照单测覆盖偏弱 | **已关闭**：新增非空用例，重跑 9/9 PASS |

## 7. 验收结果（独立复算，不变）

| 指标 | 结果 |
|---|---|
| 有效完成 | W 内 595 / 154.646 s = **3.8475 iter/s**（总 607，selected 609） |
| 启动首更 | ready+0.875 s，**仅为启动单样本，不作及时率通过** |
| `train_timely` | **299/346 = 86.42%**，95% 门 **未达** |
| `transport_drop` | 报告 1144/2658，5% 门未达；本次未重算其定义 |
| RGB 持续处理 | **通过**（至 139.8–139.9 s，同步最大空隙 0.348 s） |
| 终点 Gaussians | **29295**，iteration 609（CPU 加载核对） |
| 水位内 PSNR（40/40） | 14.5398 dB，诊断级 |

## 8. 未解项（保留）

1. ATS 内部队列与逐消息配对延迟未直接观测；断流归因为中等证据。
2. S2/Q2 恢复与输入末端的共同时点原因未知。
3. 点云扩展持锁的真实临界区长度未计时；在途与锁等待的关系仅为重叠相关。
4. `nvidia-smi` 1 Hz 采样的独占成本未识别；NVML 收益未测。
5. 训练线程账本成本、GPU 与 CPU 启动开销未拆分。
6. `transport_drop` 定义未重算。
7. **>10 有效 iter/s 未达**；本轮不补跑。

## 9. 结论与下轮候选

- 本轮 GS-S3 功能审通过，报告返修按 R1–R8 关闭；性能目标未达，二者分开判定。
- 下轮候选（仅供 Planner，本次不授权）：完整 v2 修复 + 开启现有逐元素等价的 exact-vectorized 去重，保持 lockfree=False 与 R4 guard；作为单次验证，先由用户确认。
