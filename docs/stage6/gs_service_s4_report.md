# GS-S4 主运行与探针只读汇总（交付）

**范围。** 本报告整理阶段仅对既有产物做 CPU 只读汇总、短报告与差分打包。主运行本身已按计划执行；未启动训练、ROS/bag 播放、CUDA/GPU 探测或渲染，未修改生产源码、统计定义、旧 attempt、冻结清单及 plan/review/paper_evidence。两个既有分析器（`scripts/gs_q1_analyze_service.py`、`scripts/gs_s3_analyze.py`）在 `/tmp` 重放到原始 R4 账本：`service.json` 完全一致，`ledger_analysis.json` 全部报告字段一致（仅 iteration 汇总均值末位浮点舍入差异）；未重跑 CPU 测试套件。

**文档勘误（2026-10-31，仅文档，不改原始产物/`task.patch`/数据）：** 明确本报告整理阶段为 CPU；持锁计时为 `time.time()` 墙钟且只含 extend、不含等锁与 bootstrap；NVML 查询计数含异常调用；max gap 为全程 host-monotonic 相邻事件间隔；包级 `prepare.json`/`commands.json` 与实际 attempt argv 的差异以 attempt 级为准；其余文件“与主运行字节相同”仅为 mtime 推断，主运行 `train_slam.py` 字节快照仍缺证。

## 1. 主运行（唯一 attempt）

- attempt：`output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z`，2026-10-31T14:10:09Z→14:13:04Z。
- 状态：publisher/train `rc=0`，握手 `complete` 11190/11190，R4 `run_end` 闭合，终点评测 `ok`；iteration 2359，map_epoch 4126，终点 checkpoint `terminal_002359.pth`（sha256 `0bf04911…c5521`）。
- 实际配置（`slam_cfg.json`/argv）：seed 0、window 32、reset cap 0.1、AUX skip、首更 n=1；`use_exact_vectorized_dedup=True`、`use_vectorized_dedup=False`、`lockfree_dedup=False`、R4 开启；legacy 发布/D5/清理关闭；140 s 输入、ready+160 s、hard 170 s、margin 0.5 s。

### 1.1 目标一：持续准入（独立裁定：通过）

- 水位：`rgb_received`/`synced`/`rgb_ledger_admitted`（dequeued 准入）/`accept_train`/`optimizer_completed` 最大源进度均为 **139.918805 s**；`cloud_ledger_admitted` 127.40503 s 属另一 topic，不作 RGB 截止。
- 5 s 桶：-5–135 s 共 29 桶；**[0,135) 内每桶 RGB 接收/同步/出队/训练准入均非空**；135 s 桶 `rgb_received=97, synced=98, dequeued=97, accept_train=15`。
- 最大空隙：`rgb_received` 0.281280 s、`synced` 0.249918 s、`enqueued` 0.248434 s、`dequeued` 0.248507 s、`accept_train` 1.903749 s、`optimizer_completed` 0.439199 s。**口径：**这些是全程 host-monotonic 相邻事件间隔（不限 W）；`accept_train` 的 1.903749 s 即全程最大，且位于 W 内，但不破坏 5 s 桶连续性，不能写成“准入每秒都有”。

满足“RGB 同步/出队/准入持续到源 135 s+”。

### 1.2 目标二：W 内有效完成吞吐（独立裁定：通过）

- 窗口 W = ready+5 s → min(deadline, run_end, measurement_stop)：`154.626844113 s`（`window_complete=false`，距公共 deadline 短 0.373156 s；与 S1–S3 同一 W 定义）。
- 有效完成 = `optimizer_completed` 且 `cuda_event_synchronize`、`finite_loss`、`effective_gradient`、唯一 `step_token`：**总 2340**，**W 内 2270**，**14.6805039773 iter/s**（warm-up 剔除 70）。
- 接收→首更 ≤1 s：**374/376 = 99.4681%**；成熟 376、未完成 0、late 2、末秒截断 0；中位 0.125408 s、p90 0.162376 s、max 2.952755 s。
- 终点 Gaussian：**68476**（checkpoint/terminal manifest）；terminal n_supported 77、receipt 2358、snapshot digest `da988911…a134c`。

### 1.3 两个新增累计计时（既有统计出口，整段累计）

`[S4_TIMING]`（训练日志 `main/logs/run.out:2086`，现有出口一次性输出，非 W 内、未改账本 schema）：

- 点云扩展实际持锁（acquired→released，排除等锁）：**30446.195 ms / 1732 次**（均值 17.58 ms）。此前一次 PC_STATS 心跳快照为 28929.208 ms / 1651 次，单调增长一致。**口径：**该累计使用 `time.time()` 墙钟（CLOCK_REALTIME），不是 host monotonic；只统计 extend 持锁段，排除等锁、不含 bootstrap，应视为墙钟近似。
- NVML 实际查询（仅 `nvmlDeviceGetMemoryInfo`，排除 init/handle 与 `nvidia-smi` 回退）：**21197437 ns / 155 次**（均值 0.1368 ms）；155 与 R4 `resources` 事件数一致。**计数口径：**`nvml_query_n` 在查询耗时非零时自增，抛异常但已耗时的调用也会计入（实现返回已耗时间），故 155 为含失败查询的调用计数；init/handle 与 `nvidia-smi` 回退不计。

### 1.4 PSNR（仅附既有输出，不作画质/水位分析）

`main/fixed40_rgb_watermark_subset/summary.json`（`diagnostic_only=true`，终点为部分进度 139.9188 s，**不是** fixed-40 正式终点）：40 图 PSNR mean **14.5924 dB**、median **13.8720**、pooled **14.0723**、min 10.7965、max 21.5592；SSIM mean 0.542857。逐图见同目录 `per_image.csv`。

## 2. 探针：四次 attempt 全部保留

探针配置（四次同）：60 s 目标/deadline、70 s hard、margin 0.5 s；R4 关闭，`lockfree_dedup=True` 与 exact 同开，`--tmr_stop_gate_r3_only`、`--tmr_provider_priority_without_r4`。

| attempt | 次数授权 | 状态 | exit | 关键错误/产物 | 日志 iter/s |
|---|---|---|---|---|---|
| `attempt_20261031T141414Z` | 初次授权 | `publisher_failed` | publisher 1 / train 0 | ready timeout after 30.0 s，published 8/4796 | 无（未进入训练） |
| `attempt_20261031T141716Z` | 唯一授权重跑 | `publisher_failed` | publisher 1 / train 0 | ready timeout after 30.0 s，published 8/4796 | 无 |
| `attempt_20261031T141850Z` | **超额** | `train_failed` | train 1 / publisher −15 | `AttributeError: 'R3Probe' object has no attribute 'ready_monotonic_ns'`（train_slam.py:4332），0 iter | 无 |
| `attempt_20261031T141916Z` | **超额** | `ok` | 0 / 0 | 4796/4796，checkpoint `terminal_000882`；`[S4_TIMING]` 持锁 6390.668 ms/1023，NVML `None`（R4 关） | 880 iter @00:59，tqdm 14.76–15.44（仅事件记录） |

**裁定。** 本任务仅允许一次基础设施重跑，实际 4 次，后两次超出授权。授权范围内两次均停在 ready 前，**探针未获得任何可用的速度信号**；第 4 次虽 `ok`，但属超额运行，不得用于验收、速度上限或自动分支。上表 iter/s 仅为原始日志事件记录，不构成已验证上限或优胜配置。

## 3. 主运行版本与探针版本必须分开

- 主运行 `prepare.json`（07:10:04，早于 07:10:09 启动）记录 `train_slam.py` sha256 `4c4b2a73…c32ec0`，runner `1566c9a5…0592a`（现树未变）。
- 现树中 mtime 早于主运行启动且其后未再写的文件：`scene/__init__.py` `594d42f3…`、`utils/tmr_flow.py` `56b99fb2…`、`scripts/tm_budget_runner.py` `afe71b9c…`、`scripts/test_tm_budget_runner.py` `7bbf5068…`、`scripts/gs_q1_online_quality_complete.py` `158a8c24…`。这些只是“当前树 hash + mtime 推断”，**不能仅以 mtime 证明与主运行字节相同**；主运行期未记录这些文件的 hash。
- **包级记录差异：**主运行 `package/prepare.json` 与 `package/commands.json` 记录 `pair_live_bag_index=tmr_preflight/pair_live_prepare/bag_index.json`，且未列 `--tmr_submit_ledger/--tmr_stop_gate`；实际 attempt 级 argv、`ctl_s0/slam_cfg.json` 和 `[PAIR-LIVE]` 日志使用 `kf_submit_pilot/inputs/bag_index_normalized.json` 且含 stop gate。**以 attempt 实际 argv/cfg 为准**，包级记录按旧版记录保留。
- `ros_bridge.py`：现树相对开工快照的改动（07:18 写入）全部是 R4-off receive-tap 接线；主运行 R4 开启时该分支不生效，但主运行 ros_bridge 未单独记 hash，不能逐字节确认。
- `train_slam.py`：主运行字节**未保留**（现树 `7f680c37…`）。现树相对开工快照的差分同时含主运行期改动（`[S4_TIMING]` 出口，主运行日志可证）与主运行后的探针接线（`--tmr_stop_gate_r3_only`、`--tmr_provider_priority_without_r4`、`R3Probe.ready_monotonic_ns` getattr 修复）。无法安全还原主运行源文件，**不伪造历史 snapshot**；留给 Haiku 以“记录 hash + 实跑日志 + slam_cfg/argv”核验。
- `scripts/gs_s4_probe.py`（07:17）为探针新增，主运行未使用。

**主运行已验证**：S4 两个累计计时出口、`PointCloudProvider` 持锁累计（主运行日志有 `ext_lock_ms/ext_lock_n`）、`FlowLedger` NVML 累计（155 次）、exact 去重基线及启动前 selfcheck（含 dedup/R4 硬断言，失败即退出、不落 checks 列表）。**仅探针尝试、未在主运行验证**：R3-only stop gate、provider-priority-without-R4、ros_bridge R4-off 接线、getattr 修复、探针脚本。不得把现树全部源码称作“已由主运行验证”。

## 4. 外推与分支

24% 单项粗外推（3.8475/0.76≈5.1 iter/s）与实测组合 14.6805 iter/s 差异很大；本轮没有单变量消融，**不对 exact 去重、WAL、v2 修复或计时接点作单项归因**，14.68 只作组合实测。

按 §12.8.45：主运行 **>10 iter/s 且持续准入通过**（两项独立通过），命中第 1 行——**GS-Q3 质量基线**（冻结本次有效配置/checkpoint，复用原 40 清单做同终点离线 PSNR/SSIM 与最差 5 张，不新增在线训练），待 Haiku 一次独立核对后派发。探针结果不参与该路由。

## 5. 已知限制

- W 因 `run_end` 比公共 deadline 早 0.373 s 而 `window_complete=false`；吞吐仍按实际 W 秒数计算，与 S1–S3 同口径。
- R4 `integrity_service.json` 为 `partial`（0 errors、11190 unknown，均为 source publication/sync outcome 未知），沿用 S2/S3 已登记问题；本报告服务指标取逐 stage 事件时间，不依赖该跨 topic 完整性核算。
- 主运行 `train_slam.py` 无字节快照，仅 hash 级可追溯（见 §3）。

## 6. 交付物

- 主运行原始/分析/PSNR：`output/s6/gs_service_s4/main/`；探针：`output/s6/gs_service_s4/probe/`；开工快照：`output/s6/gs_service_s4/baseline/`（均未改写）。
- 本轮差分：`output/s6/gs_service_s4/task.diff`、`task.patch`（逐字节相同；仅本轮 7 个改动文件 + 新增 `scripts/gs_s4_probe.py`，相对开工 dirty 快照，已排除 plan/review/更早轮次脏改动）。
- 索引与哈希：`output/s6/gs_service_s4/index.json`、`SHA256SUMS.txt`。
