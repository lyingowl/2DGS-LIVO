# N5 Provider 优先级四跑实跑报告（ctl/N5 × seed0/1）

日期：2026-10-22  
执行者：项目指定 opencode Coder  
预注册：`docs/stage6/tmr_preflight/tm_n5_prereg.md`，SHA256 `e5194f6da63cbdeaccd0c67bb137c790b9cc760b644e32298e7fc4fc25ed2aa6`（与任务给定一致）  
本轮 attempt：`output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z`  
分析根：同上（`run_result.json.latest_attempt_root`）  
状态：**四臂按预注册串行调度；前三臂实际启动，其中 ctl_s0/n5_s0 完成、ctl_s1 训练进程非零退出，n5_s1 未启动。最终 `quality_adopt=false`。** 本报告只陈述本次真实执行结果，不回填 M2V/SCALE-V/G/D 或旧探针结论，不声称动态发布闭环。

勘误记录：本报告已做一次**非阻断文字勘误**（UID 本地性/配对键、四跑措辞、commands 路径、n5_s1 占位文件、机制分母口径、收尾异常补充），详见 `output/s6/tmr_preflight/n5_prepare/execution/correction/CORRECTION.md`；raw 与主 `analysis.json` 数值未改。

---

## 1. 结论摘要

| 项目 | 结果 |
|---|---|
| ctl_s0 | 完成，train rc=0，publisher rc=0，terminal `ok=true` |
| n5_s0 | 完成，train rc=0，publisher rc=0，terminal `ok=true` |
| ctl_s1 | **train rc=-11（SIGSEGV，发生在 terminal capture 与 R4 close 之后的解释器收尾）**；publisher 被 supervisor 立即停止（rc=-15），handshake report 缺失；其 terminal 另因 `overrun_contaminated`、`map_mutation_after_deadline` 不可采纳 |
| n5_s1 | **not_started**（预注册首臂失败停止规则） |
| seed0 质量 | 共同有效 test 16；逐图 PSNR gain 均值 **-0.3497 dB**，中位数 **-0.3070 dB**（未达 ≥+0.2 dB） |
| seed1 质量 | n5 未运行，共同身份 0；无法配对 |
| `quality_pass` | **false** |
| `protocol_pass` | **false**（seed1 ctl terminal 污染、n5 终点缺失） |
| `service_pass` | **false**（seed1 n5 缺失；seed0 服务项为 true） |
| `quality_adopt` | **false** |

seed0 自身的质量中位数为负，因此即使 seed1 完整，本预注册的“两 seed 均 ≥0.2 dB”也不可能成立。ctl_s1 的 SIGSEGV 与 terminal 污染都不是可回填的“无效但可用”终点，按预注册停止，未重跑、未换 attempt、未改阈值。

---

## 2. 执行环境与启动

- 宿主：`zcyf-Legion-R9000P-ARH7H`，RTX 3060 Laptop 6 GiB，驱动见 `execution/nvidia_smi_before.txt`；开工时显存占用 1228 MiB、GPU 51%（桌面占用，无训练进程）。
- `gs_env`：Python 3.9.25，PyTorch 2.7.1+cu118，CUDA 11.8，`torch.cuda.is_available()=True`。
- 任务本地 ROS master：`roscore -p 11331`，`ROS_HOME`/`ROS_LOG_DIR` 均写本任务 `execution/`；实际环境见 `execution/ros_env.txt`、`execution/ros_env_attempt2.txt`。未复用遗留 master，未改全局 ROS 设置。
- 对齐：`/slam_2dgs_train/time_alignment_mode=recv`，`time_offset_sec=0.0`（启动后实测读取）。
- 固定输入：bag/hash、PF1 前缀、identity split、窗口 32、reset 0.1、N=0/5、seed 0/1、共同截止 `ready+139.869257 s` 均由包根 `commands.json` 与 `dry_run.json`（未改）固定；正式 attempt 的逐臂 argv/路径映射见 `execution/attempt2_commands.json`，逐臂配置见 `attempts/.../<arm>/slam_cfg.json`。两 seed 的 ctl/N5 配置差异仅为声明的运行标签与 `provider_new_frame_priority_n`。
- 源码基线：开工时保存 `execution/source_baseline/` 与 `source_baseline.sha256`；运行前后逐文件校验一致。`train_slam.py` `343129d5…`、`scene/__init__.py` `58231f0f…`、`scripts/tm_n5_runner.py` `776ebfbe…`（与 terminal-stop 终审一致），**本次实跑没有修改源码**。

### 2.1 启动尝试 1（不计入四臂，已保留）

首次启动使用了 `ROS_HOSTNAME=localhost`。Noetic `tcpros_base` 在该变量存在时调用 `rosgraph.network.is_local_address`，而 `gs_env` 未安装 `netifaces`，导致 train 的 ROS 连接线程异常、publisher 30 s 内等不到 subscriber：

- `ctl_s0`：`publisher_failed`（publisher rc=1，`no backend subscriber for ['cloud','odom','rgb'] within 30.0s`）；train rc=0 但 R3 记录 `insufficient: no valid point-cloud bootstrap before startup budget`，R4 事件 0 条、`measurement_attempts.jsonl` 0 行，**没有任何优化迭代**。
- 后臂 `n5_s0/ctl_s1/n5_s1` 均 `not_started`。
- 证据保留：`output/s6/tmr_preflight/n5_prepare/runs/ctl_s0/`（未删改）与 `execution/startup_attempt_1/`（含 `INCIDENT.md`、stdout、run_result 副本）。

最小修复仅限启动环境：重启本项目自己的 ROS master 并 **不设置** `ROS_HOSTNAME`，随后用 `--new-attempt` 按预注册顺序调度全部四臂（实际前三臂启动，n5_s1 因 ctl_s1 失败未启动），旧 attempt 原样保留。未改 bag/identity/前缀/deadline/flags/阈值。该修复后的正式 attempt 即 `attempt_20261022T013751Z`；下述所有结果均来自该 attempt。旧 `runs/` 不被分析器读取。

### 2.2 正式 attempt 的 argv 与环境

- 入口：`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py run --package output/s6/tmr_preflight/n5_prepare --execute --new-attempt`
- 完整 argv：`execution/run_command_attempt2.txt`、`execution/attempt2_commands.json`（按同一 `build_commands` 重建）与各臂 `slam_cfg.json`；pub/train 原始 stdout/stderr：`execution/run_stdout_attempt2.log`。
- GPU 1 Hz 整卡采样：`execution/gpu_1hz_attempt2.csv`（正式 attempt 468 个样本，09:37:53–09:45:41 本地时间），四臂代码路径共用；该采样是下界，不宣称真实峰值。`execution/gpu_1hz.csv` 另含 09:36:39 起的启动尝试 1 时段（合计 542 样本），报告中峰值只引用 attempt2 段。

---

## 3. 每臂真实执行与终点

| 顺序 | arm | train rc | publisher rc | handshake | terminal 判定 | 终点来源 |
|---|---|---|---|---|---|---|
| 1 | ctl_s0 | 0 | 0 | ok（11718/11718，complete） | ok=true | `attempts/.../ctl_s0/model/tmr_r3/terminal/` |
| 2 | n5_s0 | 0 | 0 | ok（11718/11718，complete） | ok=true | `attempts/.../n5_s0/model/tmr_r3/terminal/` |
| 3 | ctl_s1 | **-11 (SIGSEGV)** | -15（被 supervisor 停止） | 缺 `handshake_report.json` | **ok=false**（另有 `not_overrun`、`no_map_mutation_after_deadline`） | terminal 文件存在但不可采纳 |
| 4 | n5_s1 | 未启动 | 未启动 | 未启动 | 缺失 | `not_started` |

正式 attempt 的 `run_result.json`：`ok=false`，`not_started=["n5_s1"]`。ctl_s1 的结果记录为 `status=train_failed`；n5_s1 未执行，只有启动时写盘的四臂配置/`r3_manifest.json`/`release_plan.json`，没有训练、terminal 或 R4 运行产物。其 `r4/events.sqlite3` 只是 **0 字节占位文件**（无 events、无 ledger），不能据此认为 R4 已打开或写入。

### 3.1 ctl_s1 的失败细节（不掩盖、不重跑）

- `train_slam.py` 打印 `[train_slam] Training loop ended.`，terminal capture 已落盘（`capture_monotonic_ns=90219406720768`，约 deadline+2.748 s），R4 `run_end` 也已写入（`90220155755199`），随后进程以 -11 退出。
- dmesg：`python[512815]: segfault at 11 ... in libpthread-2.31.so`，uptime `90220.9226 s`；即 **terminal capture 后约 1.52 s、R4 close 后约 0.77 s**，属于解释器/线程收尾阶段，不是优化窗内的显存 OOM。dmesg 无 OOM-killer 记录；当时整卡占用约 2.4/6 GiB。
- supervisor 语义是 train 非零立即停止 publisher、不给 grace，因此 publisher rc=-15、`handshake_report.json` 缺失。这是 train 失败的后果，不是 publisher 自身完成失败。
- 即使忽略 SIGSEGV，ctl_s1 的 terminal 也已被分析器判为非法：
  - `overrun_contaminated=true`；
  - `map_mutation_after_deadline=true`：716 条 map mutation 中 **1 条** `pointcloud_extend` 在 deadline 前 25.22 ms 开始、deadline 后 32.90 ms 完成；
  - `out_of_bounds_completions=[]`、`no_r4_completion_after_deadline=true`、`receipt_status=complete`（623 receipts），因此失败点是“跨截止地图变更”，不是 receipt/跨截止完成计数。
- 按预注册首臂失败规则，`n5_s1` 记入 `not_started`；没有尝试“等 terminal 再读”、没有重试、没有换阈值或补跑。

### 3.2 合法终点的共同字段

ctl_s0 / n5_s0 的 terminal 均为 deadline 后独立快照：

| 字段 | ctl_s0 | n5_s0 |
|---|---|---|
| capture − deadline | +2.622 s | +2.573 s |
| target / admitted / consumed progress | 139.828231 s / 同 / 同 | 139.828231 s / 同 / 同 |
| target_label | actual_consumed_watermark_not_target_140 | 同 |
| map_epoch | 1328 | 1367 |
| n_supported（test） | 58 | 51 |
| n_gaussians | 33303 | 37573 |
| receipt_status / count | complete / 631 | complete / 662 |
| snapshot_digest | `1d2eb536…f54c2` | `a4536278…dfa4` |
| snapshot cost | 1847.9 ms | 1739.7 ms |

terminal CSV 的所有行 `split=test`；duplicate/missing/non-test 计数均为 0；逐行 `snapshot_digest`、`map_epoch`、`capture_monotonic_ns ≥ deadline`、deadline 前 `accept_test` 检查均通过（见 `analysis.json` 的 terminal checks）。

---

## 4. seed0 真实终点质量

固定 `split=test`，R0 整图 PSNR；只配对同一 seed 两臂共同有效的 `image_md5`（不做 score 筛选）。跨臂配对键是 `image_md5`，不是 `frame_uid`：下表的 `ctl_uid`/`n5_uid` 分别是 ctl_s0 与 n5_s0 各自本地的 `frame_uid`，16 个共同身份中有 8 个在两臂取值不同（例如 `b1eb430f` 为 38/37、`49420508` 为 256/260）。

- ctl_s0 measured/attempted = **58/58**
- n5_s0 measured/attempted = **51/51**
- 共同身份 = **16**（≥8）
- 单臂独有：ctl-only **42**，n5-only **35**
- 缺失：ctl missing **0**，n5 missing **0**
- 逐图 gain 均值 **-0.349658 dB**，中位数 **-0.306977 dB**，min **-2.383489 dB**，max **+1.876302 dB**
- 16 张中 6 张为正、10 张为负；中位数未达 +0.2 dB。

| ctl_uid | n5_uid | image_md5 | ctl PSNR | N5 PSNR | gain dB |
|---|---|---|---|---|---|
| 0 | 0 | 220736c521cbf617f9575220a0b71606 | 14.3553 | 13.9856 | -0.3697 |
| 7 | 7 | da8e9b55de7f3666294cca5da6445884 | 14.1825 | 14.1442 | -0.0383 |
| 38 | 37 | b1eb430f117b83508f28ded918e28eca | 13.4801 | 12.9411 | -0.5391 |
| 240 | 243 | 66663a170dbc5964e585b151375cf18b | 14.4221 | 14.5897 | +0.1676 |
| 244 | 247 | 9921f90bc9ab6f863cd4d80d69a31093 | 14.0963 | 13.8520 | -0.2443 |
| 256 | 260 | 49420508a3494f988a07eaab63ffb69b | 16.3607 | 13.9772 | -2.3835 |
| 281 | 284 | 685cf4584eb0004bca224ed6a86b3bd1 | 15.3892 | 16.3562 | +0.9670 |
| 302 | 303 | 8de634198d9e6981ac540162d99174cc | 15.7228 | 15.9540 | +0.2312 |
| 341 | 344 | 8e7a15784c986775ee16841a12706eac | 11.6964 | 12.4778 | +0.7814 |
| 353 | 356 | da985087807dba4d930716c84beb146b | 13.1619 | 15.0382 | +1.8763 |
| 410 | 410 | 534aa309ce54ffe67fc670359f644549 | 18.0817 | 16.9809 | -1.1008 |
| 411 | 411 | d5170e293b4ba08b879bb9b7e5eb589d | 18.1404 | 16.1285 | -2.0119 |
| 412 | 412 | a9bbe8ff7f6a7e018e0b221709239c4f | 18.5999 | 16.7353 | -1.8646 |
| 414 | 414 | 8c500e7ef731c936db9d7ad582112bfe | 18.2534 | 17.1240 | -1.1294 |
| 416 | 416 | 687ea5b05d243b2f0a1f97e9f9015d18 | 17.2245 | 16.0894 | -1.1352 |
| 428 | 428 | d5fa6890b5897cadf41c2fc8cfc60e11 | 13.2506 | 14.4493 | +1.1988 |

完整机器可读表：`execution/derived/seed0_per_image.csv`；逐图/身份 JSON：`analysis.json`、`execution/derived/seed0_identities.json`。

### 4.1 seed1

- ctl_s1 measured/attempted = **50/50**，但其 terminal 因跨截止 map mutation 不可采纳；不能作为合法对照。
- n5_s1 未启动，measured/attempted = **0/0**。
- 共同身份 **0**，中位数不可计算；不存在可用的 seed1 ctl/N5 配对。

因此 seed1 既没有合法 terminal，也没有 N5 臂；**不能**把 ctl_s1 的 50 张 test 结果当作完整 seed1 质量证据。

---

## 5. 采纳分解

预注册最终规则：`quality_adopt = quality_pass AND protocol_pass AND service_pass`。

### 5.1 `quality_pass = false`

1. seed0 共同有效 test = 16（≥8，满足）；seed1 共同 = 0（不满足）。
2. seed0 配对 gain 中位数 = **-0.3070 dB**（要求 ≥+0.2 dB，不满足）；seed1 不可计算。
3. 方向一致性不成立（seed1 缺失，seed0 为负）。

### 5.2 `protocol_pass = false`

- seed0：ctl_s0/n5_s0 terminal checks 全部通过，`protocol_ok=true`。
- seed1：ctl_s1 terminal `ok=false`，失败项 `not_overrun`、`no_map_mutation_after_deadline`；n5_s1 无 terminal/measurement_attempts/R4 ledger，失败项包含 `missing_terminal_manifest`、`terminal_events:missing_file:events.jsonl` 等。
- 因 `all_seeds_protocol_ok=false`，整体 `protocol_pass=false`。
- 未使用旧 `D_terminal`/`strict_same_budget_quality_adopt`（结构上为 null/false，不适用）；receipt、digest、map_epoch、capture、deadline 前 `accept_test`、跨截止完成等检查仍逐项执行。

### 5.3 `service_pass = false`

服务窗固定 `W=[ready+5 s, deadline)`，window 长度 134.869257 s。

| seed | 指标 | ctl | N5 | N5/ctl | 95% 门 |
|---|---|---|---|---|---|
| seed0 | `accept_train` | 354 | 361 | **101.98%** | 通过 |
| seed0 | 窗内 `optimizer_completed` 数 | 604 | 622 | **102.98%** | 通过 |
| seed0 | 完成速率 Hz | 4.478411 | 4.611874 | **102.98%** | 通过 |
| seed1 | `accept_train` | 362 | 0（未启动） | 0% | 不通过 |
| seed1 | 窗内 completion / rate | 594 / 4.404265 | 0 / — | — | 不通过 |

seed0 两臂 ledger 的 `ready`/`deadline_bound`/`run_end` 完整、窗口未提前结束、无跨截止完成；seed0 `service_ok=true`。seed1 n5 ledger 缺失、窗口未完成，故 seed1 `service_ok=false`，整体 `service_pass=false`。缺失即 false，未插补。

### 5.4 最终

`quality_adopt=false`，`quality_adopt_reasons.failed = ["quality_pass","protocol_pass","service_pass"]`；`analysis.json` 的 `quality_pass=false`、`protocol_pass=false`、`service_pass=false`。

---

## 6. 报告项（非新增采纳门）

### 6.1 首次有效更新 95%/1 s

按 mature accepted train occurrence 的 `rgb_received → optimizer_completed` 统计：

| arm | 状态 | 分子/分母 | 比例 | 判定 |
|---|---|---|---|---|
| ctl_s0 | measured | 12/352 | 3.41% | 远低于 95% |
| n5_s0 | measured | 50/358 | 13.97% | 远低于 95% |
| ctl_s1 | measured | 19/358 | 5.31% | 远低于 95% |
| n5_s1 | unmeasured | — | — | 未启动 |

这是报告项，不是本轮采纳门；不得把“未达 95%”写成新的质量结论。

### 6.2 预览 2 Hz

从 R4 close-time `integrity_service.json`：

| arm | 状态 | p10_hz | max_gap_sec | 2 Hz 判定 |
|---|---|---|---|---|
| ctl_s0 | measured | 0.0 | 39.352005 | fail |
| n5_s0 | measured | 0.0 | 20.327271 | fail |
| ctl_s1 | measured | 0.0 | 25.505709 | fail |
| n5_s1 | unmeasured | — | — | 未启动 |

生产预览仍按每 50 iteration 触发，不是固定 2 Hz；以上仅为可判状态的报告项。

---

## 7. 机制证据（只作机制，不单独采纳）

### 7.1 N5 逐帧有效完成分布

把 R4 `accept_train` occurrence 与 deadline 前的 `optimizer_completed` occurrence 做 join（同一 occurrence 可多次完成；deadline 后的完成不计）：

| arm | accepted train | 0 次 | 1–4 次 | ≥5 次 | ≥5 比例 | 中位/均值/max | deadline 后完成 |
|---|---|---|---|---|---|---|---|
| ctl_s0 | 371 | 254 | 50 | 67 | **18.1%** | 0 / 1.69 / 23 | 0 |
| n5_s0 | 378 | 259 | 1 | **118** | **31.2%** | 0 / 1.73 / 13 | 0 |
| ctl_s1（臂无效，仅描述） | 379 | 261 | 46 | 72 | 19.0% | 0 / 1.63 / 24 | 0 |
| n5_s1 | 未启动 | — | — | — | — | — | — |

n5_s0 分布：`{0:259, 3:1, 5:72, 6:39, 7:5, 9:1, 13:1}`；ctl_s0 分布：`{0:254, 1:5, 2:1, 3:13, 4:31, 5:18, 6:23, 7:8, 8:10, 9:4, 10:2, 15:1, 23:1}`。

N5 将“达到 5 次有效完成”的帧比例从 18.1% 提高到 31.2%，且分布集中在 5–6 次；但仍有 259/378 帧 0 次完成（窗口内未被选中/已逐出），因此 **不能**声称每帧都补到 5，也不能把该机制差异单独当作质量收益。运行末 `[N5] provider_priority_stats` 为 `{"attempted":19,"completed":8,"n":28,"quota":5}`（仅当时仍在 live window 的 frames）；`loss_log.csv` 的 `budget_tag` 在 n5_s0 为 `provider_priority` 67/70 条记录（95.7%），ctl_s0 为 0/62。

口径说明：上表的 `accepted train` 371/378 是**全部** `accept_train` occurrence（含 ready+5 s 前的 17 个早接纳帧），不是服务窗计数，因此 31.2% 只对应这个“全部 accept_train”分母。若只取服务窗 `W=[ready+5 s, deadline)`，ctl_s0 为 354 个 accept_train、其中 ≥5 次完成 64 个（18.1%）、0 次完成 240 个（67.8%）；n5_s0 为 361 个、≥5 次完成 112 个（31.0%）、0 次完成 248 个（68.7%）。两种口径方向一致，机制方向不因分母变化而改变。

### 7.2 深度修复后的 lidar/候选/体素

从真实 GPU `loss_log.csv` 逐迭代行统计（非 CPU 回放）：

| 指标 | ctl_s0 | n5_s0 | ctl_s1 |
|---|---|---|---|
| `lidar_valid_pixels` 非零行 | 62/62 | 70/70 | 66/68 |
| `lidar_valid_pixels` min/median/max | 7 / 297.5 / 1597 | 56 / 257.5 / 1287 | 0 / 297 / 1287 |
| `lidar_depth_dt` 非零行 / max | 1 / 0.0201 s | 2 / 0.0302 s | 1 / 0.0201 s |
| `depth_detection_valid_pixels` 非零行 | 62/62 | 70/70 | 66/68 |
| `dynamic_candidate_points` 非零行 | 55/62 | 68/70 | 58/68 |
| `dynamic_candidate_points` max | 669 | 521 | 525 |
| `confirmed_dynamic_voxels` 非零行 / max | 0 / 0 | 0 / 0 | 1 / 1 |
| `voxel_cells` 非零行 / max | 62/62 / 788 | 70/70 / 931 | 68/68 / 727 |
| `dynamic_voxel_frontend_safe` | 0/62 | 0/70 | 0/68 |
| `source_to_publish_latency_sec` | ~6.0196×10⁷ | ~6.0196×10⁷ | ~6.0196×10⁷ |

据实并列：

- 深度绑定修复后，真实 GPU 上的 `lidar_valid_pixels`、`depth_detection_valid_pixels`、`dynamic_candidate_points` 均出现非零值，说明该路径不再像 DEPTH-D 诊断时那样全零。
- 但 `confirmed_dynamic_voxels` 基本仍为 0（仅 ctl_s1 一行 max=1）；`voxel_cells` 非零说明体素工作集存在，不等于已确认动态体素。
- `dynamic_voxel_frontend_safe` 全为 0，`source_to_publish_latency_sec≈6.02×10^7 s`；运行日志中所有 `[dynamic_voxels]` 发布均为 `publishing empty clear cloud`。**第二时钟门未修，本报告不声称动态发布正确或动态地图闭环。**

### 7.3 点云/体素与采样

- PointCloudProvider 启动时 `raw=1445 voxel=1445 final=515 gray=1445`；各臂持续 `[EXTEND]`（n5_s0 末 `points=37531`，ctl_s0 `33194`，ctl_s1 `38212`）。
- 各臂 GPU 日志均出现 `Empty/invalid pointcloud`、`Drop low-motion pose`、`Flushed stale frames` 等已知在线数据现象；未因此修改窗口或重跑。

---

## 8. 点数、内存、显存与整卡采样

| 指标 | ctl_s0 | n5_s0 | ctl_s1 |
|---|---|---|---|
| terminal `n_gaussians` | 33303 | 37573 | 38248 |
| R4 `n_gaussians` max | 38171 | 38359 | 38248 |
| RSS max | 1509.4 MB | 1515.8 MB | 1498.0 MB |
| CUDA allocated max | 150.5 MB | 137.6 MB | 136.6 MB |
| CUDA reserved max | 941.6 MB | 549.5 MB | 801.1 MB |
| CUDA peak allocated | 261.1 MB | 240.9 MB | 242.7 MB |
| 整卡 1 Hz 采样峰值（R4 自报） | 2.461 GB | 2.072 GB | 2.316 GB |
| R4 整卡采样数 | 135 | 135 | 136 |

外部 `execution/gpu_1hz_attempt2.csv`（正式 attempt 共用，468 样本）：`memory.used` 1224–2417 MiB / 6144 MiB，`utilization.gpu` 1–60%，温度 39–52 °C，功耗 17.52–51.44 W，SM clock 210–2010 MHz。**这是一整段共享 1 Hz 采样的下界，不是真实设备峰值，也不能归因到单个 arm。**（`gpu_1hz.csv` 的 542 样本还包含启动尝试 1 的低负载启动段；峰值与 attempt2 段相同。）

OOM：ctl_s0、n5_s0 **无 OOM**；ctl_s1 **无 OOM-killer**，是收尾阶段的 SIGSEGV。n5_s1 未启动，无资源记录。

收尾异常补充：stdout 中 ctl_s0/n5_s0 的收尾阶段共有 457 行 `sqlite3.ProgrammingError: Cannot operate on a closed database` 回调 traceback，均发生在训练循环结束/R4 close 之后；两臂仍 rc=0、terminal 已捕获。这是 **close 之后的回调观察**，不是 OOM，也不是 ctl_s0/n5_s0 的终止原因；同样不能据此认定 ctl_s1 SIGSEGV 的根因。ctl_s1 的直接终止记录仍是 SIGSEGV，根因未定位，本报告不作推断。

---

## 9. 身份分母与缺失交齐

### 9.1 seed0

- 分母：ctl 58 张 measured/attempted；N5 51 张 measured/attempted；共同 16；单臂 ctl-only 42、n5-only 35；缺失均为 0；rejected 均为 0；duplicate/missing md5 均为 0；无非 `split=test` 行。
- 身份说明：以下 `frame_uid` 均为**各臂本地编号**（ctl-only 为 ctl_s0 本地值，n5-only 为 n5_s0 本地值），不是跨臂共享 ID；共同身份只按 `image_md5` 配对，同一 md5 在两臂的本地 `frame_uid` 可以不同，因此共同项同时列出两臂 uid。
- 共同身份（`ctl_uid/n5_uid:md5前8位`）：
  `0/0:220736c5, 7/7:da8e9b55, 38/37:b1eb430f, 240/243:66663a17, 244/247:9921f90b, 256/260:49420508, 281/284:685cf458, 302/303:8de63419, 341/344:8e7a1578, 353/356:da985087, 410/410:534aa309, 411/411:d5170e29, 412/412:a9bbe8ff, 414/414:8c500e7e, 416/416:687ea5b0, 428/428:d5fa6890`
- ctl-only：
  `25:29ef65bb, 31:35502ccc, 45:f15ac6db, 56:2ae51ea9, 100:b501b2d3, 111:24b52a7a, 125:5f2939ab, 140:d60bbabd, 142:586564c3, 158:7717ac8f, 184:8dc5d6c9, 194:1da6491f, 196:0b52455f, 207:80f7e491, 216:6a3ce583, 222:283a09c4, 226:750c4e96, 231:0e76608f, 233:375444e6, 234:79960fb8, 241:44e83325, 261:d0ff53a4, 286:740e3849, 313:6fe66bbe, 316:5b99ee85, 323:c80808ec, 324:88fba614, 329:e93dfaf5, 330:048c3167, 338:cc7a5895, 345:e1984fb8, 346:a4d2f6fe, 349:155a2285, 357:e2ea2bdf, 365:71e45802, 367:abff2793, 384:dd5f38a0, 387:4d73c35c, 388:c50670b5, 392:a3f99c4c, 407:2fce6352, 419:50e883d6`
- n5-only：
  `30:3d832b1e, 45:b4b12c07, 89:4c5a3e42, 98:c19763c3, 101:1d591921, 102:c0125994, 109:7ee832c8, 119:702e9fba, 135:9fb0c45c, 138:38fb1f7c, 162:20b41610, 163:e40ef51b, 214:eefe7ed3, 219:58ae5aba, 223:ade177a7, 234:c6838658, 252:29b85700, 287:19062ac6, 290:83bb5e23, 296:d3ff633b, 297:16ec1d52, 304:fabb2dce, 307:5942463c, 310:e9031b85, 320:58580a47, 329:23526608, 338:ca9f6bbf, 347:e8306a24, 359:f66fb344, 362:4e1b9e77, 365:ffc44aff, 385:d2bb5beb, 395:4ad03817, 398:71fb90ba, 408:d3efa772`
- 完整 md5 列表见 `analysis.json` 的 `per_seed.seed0.ctl_only/n5_only/per_image` 与 `execution/derived/seed0_identities.json`。

### 9.2 seed1

- ctl_s1：50 张 measured/attempted；50 张 ctl-only；n5 没有任何 test 行（臂未启动），故不是“n5 missing=0”的完整对照。
- n5_s1：0 张 measured/attempted；`missing_terminal_manifest`、`terminal_events:missing_file:events.jsonl`、R4 ledger 缺失。
- 共同身份 0，不能配对；没有做任何插补或替代。

---

## 10. 结果文件与本次修改范围

### 10.1 机器可读结果

- `output/s6/tmr_preflight/n5_prepare/analysis.json` / `analysis.md`：本次 `analyze` 正式输出（根为 `attempt_20261022T013751Z`）。
- `output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/run_result.json` 与 `run_result_<arm>.json`：四臂/未启动聚合结果。
- `output/s6/tmr_preflight/n5_prepare/execution/arm_summary.json`：服务、terminal 字段、机制、资源派生汇总。
- `execution/derived/`：analysis 副本、`seed0_per_image.csv`、`seed0_identities.json`。
- 原始事件：各臂 `model/tmr_r3/events.jsonl`、`terminal/measurements.csv`、`terminal/manifest.json`、`measurement_attempts.jsonl`、`r4/events.sqlite3`、`r4/integrity_service.json`、`frame_lifecycle*.csv`、`loss_log.csv`；运行 stdout：`execution/run_stdout_attempt2.log`；GPU 采样：`execution/gpu_1hz.csv`。

### 10.2 本次修改范围

- 新增：`docs/stage6/tmr_preflight/tm_n5_run_report.md`（本文件）、`output/s6/tmr_preflight/n5_prepare/execution/`（基线、日志、派生汇总）。
- 未修改源码：`train_slam.py`、`scene/__init__.py`、`scripts/tm_n5_runner.py` 的 SHA256 与开工基线、与 terminal-stop 终审完全一致；`source_baseline.sha256` 校验通过。`config_baseline.sha256` 校验通过（未改 prepare 配置）。
- 未修改 `plan.md`、`review.md`、旧 review、旧 raw；未启动 N3、未覆盖选帧、未做局部 reset、未修发布时钟。
- **源码没有改动，因此不需要新的 task-only source patch。** 本次新增的证据/报告文件 SHA256 见 `execution/delivery_manifest.json`。

---

## 11. 可以 / 不可以声明

### 可以声明

- 四臂按预注册顺序串行调度；**前三臂（ctl_s0、n5_s0、ctl_s1）实际启动，n5_s1 未启动**；ctl_s0、n5_s0 完成并通过 terminal 协议检查；ctl_s1 因 SIGSEGV 失败；attempt 与原始证据完整保留。
- seed0 的 16 张共同 test 上，N5 配对整图中位 PSNR gain 为 **-0.3070 dB**（均值 -0.3497 dB），不满足 ≥+0.2 dB。
- seed0 服务窗内 `accept_train` 与完成率分别为 ctl 的 101.98% 与 102.98%，满足 95%；首次更新/预览报告项数值如上。
- N5 机制上把“≥5 次有效完成”的 accepted train 帧比例从 18.1% 提高到 31.2%（seed0，全部 `accept_train` 口径；服务窗 W 口径为 18.1%→31.0%）；但仍有过半接受帧 0 次完成。
- 深度绑定修复后真实 GPU 的 `lidar_valid_pixels`、`dynamic_candidate_points` 非零；`confirmed_dynamic_voxels` 仍基本为 0，发布仍为空清云。
- 最终 `quality_adopt=false`，原因已分解给出。

### 不可以声明

- 不能声明 N5 质量优于 ctl、两 seed 均达标或四跑全部完成。
- 不能声明 seed1 有任何合法 ctl/N5 质量对照；不能把 ctl_s1 的 50 张图当作 seed1 完整证据。
- 不能声明动态发布闭环、动态体素确认正常，或第二时钟门已修。
- 不能声明所有优化步 finite；finite 证据边界仍只是“被评分图像 PSNR finite + R4 有效完成计数”。
- 不能回填 M2V/SCALE-V/G/D 或旧失败探针；不能把本次启动尝试 1 的环境错误写成 N5 机制失败，也不能把本次 N5 机制结果写成旧实验的追认。

---

## 12. 建议的下一步（不在本任务执行）

1. 由独立 Reviewer 先复核本报告与 `analysis.json`，特别是 ctl_s1 SIGSEGV 的 `train_failed` 语义与其 terminal 的 `overrun_contaminated` 是否按预注册 fail-closed。
2. 若计划继续 N5，应在**新的预注册**中明确：如何处理“训练窗完整、terminal 已捕获、但收尾 SIGSEGV”的臂；以及如何避免 provider `pointcloud_extend` 跨越 deadline（当前 ctl_s1 已出现 1 条）。在这些规则变更前，不应重跑整个四次或补跑 n5_s1。“在 terminal snapshot 前 quiesce/join provider 写”只是待评估的**候选缓解方向，不是已证明修法**：等待写完成不能回滚已经越过预算的写，也不能据此追认本轮 ctl_s1 的污染 terminal。
3. 质量方向本身在 seed0 已为负；即使修复收尾/污染，继续前应先决定是否接受“同一预注册不因看到 seed0 分数而改阈值/改 N”的约束，另开新预注册而不是复用本轮。

---

## 附录 A：四臂 train argv（与 attempt 内 `slam_cfg.json` 对应）

以下为 `execution/attempt2_commands.json` 中重建的逐臂 train argv；publisher argv、路径映射也保存在同一 JSON。n5_s1 的 argv 虽由 `write_armed_runs` 写盘，但 `run` 在 ctl_s1 失败后没有启动它。

```bash
# ctl_s0
/home/zcyf/anaconda3/envs/gs_env/bin/python /home/zcyf/Project/2d-gaussian-splatting/train_slam.py -s /home/zcyf/Project/2d-gaussian-splatting -m output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/model --calib_yaml config/pinhole_m3dgr.yaml --seed 0 --window_size 32 --opacity_reset_value 0.1 --size_prune_from_iter 3000 --test_iterations 999999999 --loop_dedup --dynamic_mask_from_depth --dynamic_mask_from_residual --publish_dynamic_voxels --dynamic_voxel_frame_id camera_init --frame_lifecycle_csv --frame_lifecycle_run_id ctl_s0 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id ctl_s0 --eval_skip_lpips --tmr_r4_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/r4 --tmr_handshake_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/ready --tmr_handshake_run_id ctl_s0 --bag_provenance_file output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/bag_provenance.jsonl --tmr_release_plan output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/release_plan.json --tmr_r3_manifest output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s0/r3_manifest.json --tmr_identity_split /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/m2v/identity/identity_split.json --tmr_time_alignment_mode recv --provider_new_frame_priority_n 0

# n5_s0
/home/zcyf/anaconda3/envs/gs_env/bin/python /home/zcyf/Project/2d-gaussian-splatting/train_slam.py -s /home/zcyf/Project/2d-gaussian-splatting -m output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/model --calib_yaml config/pinhole_m3dgr.yaml --seed 0 --window_size 32 --opacity_reset_value 0.1 --size_prune_from_iter 3000 --test_iterations 999999999 --loop_dedup --dynamic_mask_from_depth --dynamic_mask_from_residual --publish_dynamic_voxels --dynamic_voxel_frame_id camera_init --frame_lifecycle_csv --frame_lifecycle_run_id n5_s0 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id n5_s0 --eval_skip_lpips --tmr_r4_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/r4 --tmr_handshake_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/ready --tmr_handshake_run_id n5_s0 --bag_provenance_file output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/bag_provenance.jsonl --tmr_release_plan output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/release_plan.json --tmr_r3_manifest output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s0/r3_manifest.json --tmr_identity_split /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/m2v/identity/identity_split.json --tmr_time_alignment_mode recv --provider_new_frame_priority_n 5

# ctl_s1
/home/zcyf/anaconda3/envs/gs_env/bin/python /home/zcyf/Project/2d-gaussian-splatting/train_slam.py -s /home/zcyf/Project/2d-gaussian-splatting -m output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/model --calib_yaml config/pinhole_m3dgr.yaml --seed 1 --window_size 32 --opacity_reset_value 0.1 --size_prune_from_iter 3000 --test_iterations 999999999 --loop_dedup --dynamic_mask_from_depth --dynamic_mask_from_residual --publish_dynamic_voxels --dynamic_voxel_frame_id camera_init --frame_lifecycle_csv --frame_lifecycle_run_id ctl_s1 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id ctl_s1 --eval_skip_lpips --tmr_r4_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/r4 --tmr_handshake_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/ready --tmr_handshake_run_id ctl_s1 --bag_provenance_file output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/bag_provenance.jsonl --tmr_release_plan output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/release_plan.json --tmr_r3_manifest output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/ctl_s1/r3_manifest.json --tmr_identity_split /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/m2v/identity/identity_split.json --tmr_time_alignment_mode recv --provider_new_frame_priority_n 0

# n5_s1 (generated, NOT executed)
/home/zcyf/anaconda3/envs/gs_env/bin/python /home/zcyf/Project/2d-gaussian-splatting/train_slam.py -s /home/zcyf/Project/2d-gaussian-splatting -m output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/model --calib_yaml config/pinhole_m3dgr.yaml --seed 1 --window_size 32 --opacity_reset_value 0.1 --size_prune_from_iter 3000 --test_iterations 999999999 --loop_dedup --dynamic_mask_from_depth --dynamic_mask_from_residual --publish_dynamic_voxels --dynamic_voxel_frame_id camera_init --frame_lifecycle_csv --frame_lifecycle_run_id n5_s1 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id n5_s1 --eval_skip_lpips --tmr_r4_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/r4 --tmr_handshake_dir output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/ready --tmr_handshake_run_id n5_s1 --bag_provenance_file output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/bag_provenance.jsonl --tmr_release_plan output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/release_plan.json --tmr_r3_manifest output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z/n5_s1/r3_manifest.json --tmr_identity_split /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/m2v/identity/identity_split.json --tmr_time_alignment_mode recv --provider_new_frame_priority_n 5
```
