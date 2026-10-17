# T-M2 budget pilot 实测报告（seed-0 OFF → ON）

> **correction1（2026-10-20）**：第 1 版报告把停止后的 `eval_frames.csv`
> 当成 R3 `final`，因此错误地给出 7 个合法三元和 `D≈+3.318`。本版改正为
> **严格合法三元 = 0、`D = null`**；7 对 first/exit 的 `G` 保留（中位
> `2.426384 dB`），`final_reeval` 配对只作为描述性结果。ON R4 integrity
> 仍为 `invalid`，重复 `policy_reject` 和 transport 掉包按事实单列。
> 原始 run/manifest/事件不改；第 1 版报告与 summary 存于
> `correction1/before/`。

本报告是 `plan.md` §12.8.24.24 M2 的真实 GPU/ROS 两跑结果。输入固定为当前
派生 bag，OFF/ON 只切 R3 first/exit/120/140 质量探针；其余完成 receipt、
FrameLifecycle、身份记录和资源监控两臂共同开启。本文所有数字来自
`output/s6/tmr_preflight/m2_budget_pilot/` 下的原始事件与派生产物；没有把
CPU fixture、旧 checkpoint 或事后补选当成实测。

## 0. 结论摘要

- **两跑都真实完成**：OFF 和 ON 都发布了 11718/11718 条记录、训练循环在共同
  截止前结束、`train_rc=0`、`publisher_rc=0`，无 OOM。
- **主吞吐**：窗口 `[ready+5s, ready+139.869257s)`，`W=134.869256735 s`。
  OFF `N=1365`, `r=10.120913/s`；ON `N=1401`, `r=10.387838/s`。
  `C = 1 - r_ON/r_OFF = -0.026374`（**-2.64%**；ON 反而更快，按实测负值报告，
  不截断）。但 ON 接受的 train 帧从 393 降到 274，不能把这个负值解释为
  “探针零成本”。
- **ON 的 120/140 目标快照缺失**：`checkpoints[].captured=false` 全部为假，
  `measurement_stopped.missing_targets=[120,140]`，原因是共同截止到达时
  Provider 仅在消费边界接纳到 bag progress **119.822 s**（观察到 137.301 s，
  但其中大量输入为 unknown/未接纳），没有形成 rgb+cloud 的 future 对。
  按预注册不延期，记缺测。
- **严格合法 first/exit/final 三元 = 0（<20）**：R3 没有任何 `final` phase
  测量。当前 bag 只出现了 **11 个实际接受的 train40 身份**（8 train +
  3 test）；其中 8 个 train 身份被 R3 观察，7 个已离窗并形成 **7 对有效
  first/exit**。`G=exit-first` 中位 **+2.426384 dB**（7/7 >0）可保留；
  **`D=null`**。
- **描述性 final-only 单列**：把停止后 `eval_frames.csv` 与 exit 配对得到
  7 对、中位 `D=+3.317627 dB`（6/7 >0）；这**不是**合法三元，不用于验收、
  覆盖或 M3 选择。
- **覆盖**：ON 实际已离窗且命中 train40 的分母 **7**，其中有合法 first/exit
  的分子 **7**，比值 **1.0**；分母只有 7，且严格三元 = 0，不能当作稳健通过。
  右删失的 uid 312 不计入分母。
- **支持域目标评测全部 null**：train40/CAL21/HIST60/近期 10 s/累计五域的
  120/140 目标测量均因 barrier 缺失而为空；报告只给明确标注的 final-only
  参考值（见 §7）。
- **工程线**：≥20 合法三元 **不满足（0）**；覆盖率数值 1.0 但分母过小；
  `C≤5%` 数值满足（-2.64%）但不能当作探针成本结论；无 OOM **满足**。
- **R4 完整性**：ON integrity=`invalid`，同一 occurrence `rgb:10976` 在
  deadline 后重复 254 次 `policy_reject`；transport drop ON `1183/2687`
  vs OFF `0/2494`。ON provider flush 事件 `964` vs OFF `2`，日志
  stale-flush 行 `58` vs `1`，两类计数分开。重复发生在 deadline 后，不改
  窗内 receipt。
- **M3 建议（不执行）**：ctl(OFF) 零更新 0%、窗内更新中位 **4 (<5)**，只保留
  “Provider 新帧优先 N=5”的数值提示；严格 `D=null`，不能据描述性 final-only
  D 选择历史重放。本轮不启动 M3。见 §10。

## 1. 固定输入与冻结口径

| 项 | 值 |
|---|---|
| bag | `output/s6_iso/derived_w1.bag` |
| bag SHA256 | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| PF1 manifest | `output/s6/tmr_preflight/pf1_current_bag/manifest.json` |
| 记录数 | 11718 |
| 启动前缀 | 8 条（end index 7，0.120677 s） |
| 首余流 | index 8，progress 0.130743 s |
| 目标 | `checkpoint_targets_sec=[120,140]` |
| 共同截止 | `ready + 139.869257 s` |
| 硬上限 | 150 s（异常退出保护，不延长优化预算） |
| seed / 顺序 | 0；OFF → ON 串行 |
| 相机 | 320×240（由 `config/pinhole_m3dgr.yaml` + 实际输入缩放；fx≈303.899） |

两臂的显式 argv 在 `commands/commands.json`。OFF 只开完成事件、资源监控、
FrameLifecycle 与身份探针；ON 额外挂 R3 manifest。旧 prequential、按迭代、
按墙钟质量评测在两臂都显式关闭。

## 2. 运行、失败与修复记录

成功运行：

| 臂 | attempt / run 路径 | stdout / stderr |
|---|---|---|
| OFF | `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024015Z/off_s0` | `logs/off_s0_run4.stdout.log` / `.stderr.log` |
| ON | `output/s6/tmr_preflight/m2_budget_pilot/attempts/attempt_20261020T024255Z/on_s0` | `logs/on_s0_run1.stdout.log` / `.stderr.log` |

为保留失败证据，早期失败 attempt 没有删除：

1. **attempt_01 — publisher 解释器**：publisher 用 `gs_env` python 启动，
   `import rosbag` 失败于 `ModuleNotFoundError: No module named 'Cryptodome'`；
   train 被监督器停止。证据：`failures/attempt_01_publisher_cryptodome/`。
2. **attempt_02 — 前缀早于订阅**：publisher 在 train 订阅前就发了 8 条前缀，
   publisher 等 ready 30 s 超时，train 等首云 300 s 后以 rc=0 退出，实际没有
   训练。证据：`failures/attempt_02_prefix_before_subscriber/`。
3. **attempt_03 — 旧 header 被判 stale**：bag header 是 2024 年时间戳，
   `time_alignment_mode=header` 下 bootstrap 相机被 `age=6.0e7 s` 判 stale
   丢弃；train 等相机 30 s 超时。证据：`failures/attempt_03_header_stale/`。

attempt_02/03 的旧 `run_result.json` 仍是 `ok=true`、`publisher_rc=0`、
`train_rc=0`，这是旧 runner 只看 rc 的缺陷；本次**原样保留**，由
`correction1/reconciled_run_index.json` 标出它们的 handshake
`phase=failed`、`released=false`、`published_total=8`，新 runner 已改为
同时校验 handshake 报告并只在 `phase=complete/released/published_total`
匹配冻结记录数时判成功。

针对真实阻塞的最小修复（均记入 `baseline/`、`increment.patch`、
`patch_check.json`）：

| 修复 | 文件 | 内容 |
|---|---|---|
| publisher 解释器 | `scripts/tm_budget_runner.py` | 新增 `PUBLISHER_PYTHON`（默认 `/usr/bin/python3`，有 ROS/rosbag+Cryptodome）；train 仍用 `gs_env` |
| `--package` 透传 | `scripts/tm_budget_runner.py` | `prepare` 现在真正写入 `--package` 指定目录 |
| 订阅门 | `scripts/pf1_handshake.py` | 发布前缀前等待 cloud/odom/rgb 三个 topic 都有订阅连接（30 s 上限；不是固定 sleep） |
| 运行期时间对齐 | 环境参数 | `rosparam set /slam_2dgs_train/time_alignment_mode recv`；header 仍由 sidecar 记录，未改写消息 header |

补丁 SHA256 `ed77f59c28b46d9bde19eaf1ee3393629b18958b7f629377f8f1ff56f2f70ec8`。
在临时树中对 `baseline/*.before` 做 `git apply --check --whitespace=error-all`
`rc=0`、`git apply rc=0`，2/2 文件与工作树逐字节一致。修改后源的 SHA256：
`tm_budget_runner.py 595c88f49a5a25d7324e688a1e26548d8ef55c72b6f9d8a29b88e7d46c158610`、
`pf1_handshake.py 2c46f3ec5868b8d4bf9372d40f053d1ce5ca1bbae505a8dad14b9c7ac1846fea`。
correction1 进一步修改了 handshake 退出码、runner 成功语义、R3 close 与停止
路径；新的增量补丁和字节校验在 `correction1/`，不覆盖上述 M2 首轮 patch
记录。

**M1 封包意外写穿（已保留并恢复）**：首轮 `prepare` 未透传 `--package`，
把 9 个 JSON 写进了冻结的 M1 包。写穿副本保存在
`incidents/m1_overwrite/`（含 `SHA256SUMS.txt`），随后用 M1 原默认数据集路径
`/home/zcyf/Project/2d-gaussian-splatting/data/m3dgr` 重新生成 M1 输出。M1
`delivery_manifest.json` 文件本身未改（它记录的是 M1 时点 hash）；上述两个源码
文件因 M2 修复而与 M1 时点 hash 不同，这是独立 M2 delta，不回写 M1 审查结论。

## 3. 命令、环境、PID

完整命令见 `commands/run_commands.txt`；逐臂 argv 见 `commands/commands.json`。
环境见 `environment.json`。要点：

- ROS noetic，task-local master `http://127.0.0.1:11331`；`roscore` PID **205167**
  （只清理了这个自己启动的进程）。
- publisher：`/usr/bin/python3`；train：`/home/zcyf/anaconda3/envs/gs_env/bin/python`
  （torch 2.7.1+cu118，CUDA True）。
- GPU：RTX 3060 Laptop 6 GB，driver 535.230.02。
- publisher PID：OFF 206791，ON 207526；train PID：OFF 206792，ON 207527。
- `ROS_HOME`/`ROS_LOG_DIR` 均在本次 M2 输出目录内。
- 启动耗时（探针 start → ready）：OFF 0.548 s，ON 0.564 s；ready→首余流
  发布与训练进入由 PF1 事件记录，非固定 sleep。

## 4. 吞吐、零变化与 5 s 分段

窗口统一为 `[ready+5, ready+139.869257)`，`W=134.869256735 s`。主吞吐只计
窗口内 `optimizer_completed`（R4F4 已要求参数真实变化的完成 receipt）；
deadline 后完成、已提交未完成和越界步单列。

| 指标 | OFF | ON |
|---|---:|---:|
| 窗内完成 receipt `N` | 1365 | 1401 |
| `r=N/W` (1/s) | 10.120913 | 10.387838 |
| 窗口前完成 | 63 | 111 |
| deadline 后完成 | 0 | 0 |
| 窗内 selected | 1374 | 1412 |
| 窗内 verified | 1374 | 1411 |
| verified 但 changed=false（窗内 token） | 9 (0.655%) | 10 (0.709%) |
| 完整 5 s 段数 | 26 | 26 |
| 5 s 段 p10（linear，含零段） | 8.0 | 7.7 |
| 5 s 段最小 | 7.6 | 7.0 |
| 尾段 | 4.869 s / 37 完成 | 4.869 s / 44 完成 |

`C = 1 - 10.387838/10.120913 = -0.026374`。负值说明 ON 的完成 receipt 率不低于
OFF；但两臂接受集不同（见 §8），且 R3 快照自身耗时 5.252 s（15 次，
中位 193.76 ms；first 8 次 2.879 s，exit 7 次 2.373 s）。因此这里只能说
“完成 receipt 口径下未观察到吞吐损失”，不能外推为探针零成本或服务帧率。

## 5. 帧生命周期、首次完成延迟与“未选/未完成”

| 指标 | OFF | ON |
|---|---:|---:|
| accepted train 帧 | 393 | 274 |
| 已离窗 train 帧 | 361 | 242 |
| 已离窗帧窗内零完成 | 0 | 0 |
| 已离窗帧窗内更新中位 | 4.0 | 5.0 |
| 已离窗帧窗内更新均值 | 3.690 | 4.901 |
| 全部 train 帧窗内零完成 | 11 | 0 |
| 未选（n_selections=0） | 11 | 0 |
| 选中但无完成 receipt | 0 | 0 |
| first_after_exit | 0 | 0 |
| 无首次完成 | 11 | 0 |
| 首次完成延迟中位 | 2.530 s | 2.373 s |
| 首次完成延迟 p90（linear） | 4.466 s | 4.502 s |
| 首次完成延迟最大 | 7.352 s | 7.609 s |

OFF 的 11 个零完成帧全部是 `in_window_at_end`，不是“已离窗零更新”；因此
M3 的“已接受且已离窗窗内零有效更新”在两臂都是 0%。ON 的 274 个 train 帧
全部至少完成一次更新。

## 6. first/exit/final 三元与 G/D（correction1）

ON 的 R3 lifecycle 只跟踪冻结 train40。当前 bag 中实际接受的 train40 身份
为 **11**（8 train + 3 test）；R3 观察到 8 个 train 身份，其中 7 个已离窗并
具有 first+exit，uid 312 在窗口结束时仍为 right-censored。

R3 `measurements.jsonl` 没有任何 `final` phase 行。停止后 `eval_frames.csv`
是独立的终评事件，不能补成 R3 `final`。因此：

- **严格合法 `(first, exit, final)` 三元 = 0（<20）**
- **`D = null`**
- 7 对有效 first/exit 的 `G = exit - first` 保留，中位 **+2.426384 dB**
  （7/7 > 0）

| uid | MD5 前缀 | first | exit | G |
|---:|---|---:|---:|---:|
| 4 | 52ab1aee | 7.834917 | 18.939317 | +11.104400 |
| 29 | 3301e768 | 14.504476 | 16.930860 | +2.426384 |
| 54 | e431f7f1 | 11.602490 | 15.202697 | +3.600208 |
| 85 | 2f504a35 | 13.748001 | 16.170968 | +2.422968 |
| 120 | e05b72de | 14.414422 | 18.282042 | +3.867620 |
| 224 | f75d3393 | 15.524651 | 16.649713 | +1.125062 |
| 261 | b63c5f8b | 17.661341 | 18.583141 | +0.921800 |

**描述性 final-only（不用于验收/M3）**：把上表 7 个 exit 与停止后
`final_reeval` 配对，得到 7 对，中位 `D=+3.317627 dB`，6/7 >0（uid 54 为
-0.024164）。该结果仅说明停止后终评相对 exit 的差异，保留了“回退”方向的
观察，但不构成合法三元；`summary.json` 中归档在
`triples.descriptive_final_reeval_pairs`。

覆盖按预注册定义：分母 7（ON 已离窗且命中 train40），分子 7（有效
first/exit），比值 **1.0**；分母只有 7，且严格三元 = 0，不能当作稳健的
≥90% 通过。右删失 uid 312 不计入分母（若误计为 7/8=87.5%，那不是冻结
定义）。

## 7. 五类支持域（目标屏障缺失，final-only 单列）

R3 `checkpoints[].captured` 全为 false；`measurement_stopped` 记录
`missing_targets=[120,140]`，`stop_status=insufficient: common deadline reached
before all checkpoints`。原因：共同截止时观察到 bag progress 137.301 s，但
Provider 消费边界只接纳到 **119.822 s**；`rgb admitted=995, unknown=568,
discarded=4, pending=5`，`cloud admitted=898, unknown=2175, pending=0`，
没有形成 rgb+cloud 的 future 对，因此没有目标快照。预算未延长。

下表的目标测量因此为 null；`final-only` 是 140 s 停止后的 `final_reeval`
参考，不是 120/140 目标快照，不能替代支持域契约。

| 域 | 冻结分母 | 实际到达 | 目标测量 | final-only n | final-only PSNR 中位 |
|---|---:|---:|---|---:|---:|
| train40 | 40 | 接受 11 个身份（8 train + 3 test）；R3 train 8 个 / 8 帧 | null（barrier 缺失） | 8 | 14.582 |
| CAL21 | 21 | 1 test 身份 / 1 帧 | null（barrier 缺失） | 1 | 15.779 |
| HIST60 | 60 | 8 train 身份 / 8 帧 | null（barrier 缺失） | 8 | 13.927 |
| recent_holdout_10s | 实际 test 池 [130,140] | 0 帧 | null（空域+barrier 缺失） | 0 | null |
| cumulative_holdout | 实际 test 池 ≤140 | 39 帧 | null（barrier 缺失） | 39 | 15.198 |

train40 的 11 个接受身份与 R3 的 8 个 train 观测是不同口径：3 个 test 身份
不混入 train 分母；R3 train 8 个中 7 个离窗形成 first/exit，uid 312 右删失。
`support_domains_actual.json` 分别记录
`accepted_identities_all_splits=11`、`accepted_train_identities=8`、
`accepted_test_identities=3`、`r3_measured_train_identities=8`。

39 个 test 帧映射后的 bag progress 范围 2.435–119.329 s；[130,140] 内没有
test 帧，因此近期 10 s 域为空，未用 CAL21 或其它身份补选。完整逐行结果在
`support_domains_actual.json`。

## 8. 接受域、共同 MD5 与 split 冲突

| 域 | OFF unique | ON unique | 共同 | OFF-only | ON-only |
|---|---:|---:|---:|---:|---:|
| 全体接受（train+test） | 449 | 313 | 87 | 362 | 226 |
| train 接受 | 393 | 274 | 64 | 329 | 210 |

- 两臂内部均未出现同一 MD5 的多 occurrence（max occurrences=1）。
- 跨臂 split 冲突 **22** 个：同一 MD5 在一臂为 train、另一臂为 test。完整
  列表和每臂 split 计数在 `cross_arm_md5.json`，没有事后取交集美化。
- ON 接受的 train 帧明显少于 OFF（274 vs 393），R3 探针的同步测量改变了
  实际接受集；这也是为什么两臂的共同 MD5 域必须与全体域分报，且 C 的负值
  不能直接解释为“探针免费”。
- **R4 事实单列**：ON `integrity=invalid`，原因是同一 occurrence
  `c787dc18...:rgb:10976` 在 deadline 后重复 254 次 `policy_reject`
  （`measurement_budget_end`）；OFF `integrity=partial`。
  ON transport drop `1183/2687`，OFF `0/2494`。
- **两类 flush 计数不可混用**：R4 `provider_flush_events` ON `964` /
  OFF `2`；stderr 中 `CameraProvider Flushed ... stale frames` 日志行
  ON `58` / OFF `1`。前者是事件计数，后者是节流后的日志行数。
- 上述重复事件都在 deadline 之后，不改变窗内 `optimizer_completed`
  receipt（OFF 1365 / ON 1401）；但不得声称 ON 通过完整性检查。

## 9. 资源、OOM、越界与 140 后终评

| 指标 | OFF | ON |
|---|---:|---:|
| 资源样本数 | 134 | 131 |
| 进程 RSS 峰 (bytes) | 1,498,529,792 | 1,542,340,608 |
| CUDA peak allocated (bytes) | 221,870,592 | 216,942,080 |
| CUDA peak reserved (bytes) | 738,197,504 | 562,036,736 |
| 高斯点数峰 | 42,008 | 48,275 |
| 整卡 peak | null | null |
| OOM / CUDA OOM | 0 | 0 |
| deadline 后完成 receipt | 0 | 0 |
| 越界步 | 0 | 0 |
| stop→run_end | 7.808 s | 4.783 s |
| deadline→run_end | 7.814 s | 4.837 s |

整卡 peak 为 null 的原因是 R4 资源记录明确写
`whole_card_status="unknown: allocator is not whole-device usage"`；本次没有
独立整卡采样，不能把“未观察到 OOM”写成“整卡峰值已知”。140 后终评耗时单列
在 stop→run_end，不混入优化预算。

## 10. M3 分流建议（本轮不执行）

冻结规则只会从 ctl(OFF) 的训练行为取“零更新/中位<5”的数值提示；历史重放
需要严格 `D>0`，而本包严格 `D=null`，因此不能用描述性 final-only D 去选择
重放。

| 口径 | 零更新 | 窗内更新中位 | G/D | 可用分支 |
|---|---:|---:|---|---|
| ctl OFF（训练行为） | 0% | **4 (<5)** | 不适用 | Provider 新帧优先 N=5（数值提示） |
| probe ON（探针臂） | 0% | 5.0（不 <5） | G=+2.426384; D=null | 不能据 D 选择历史重放 |

OFF 的窗内更新中位 4 是当前唯一有数值依据的 M3 分流提示，保留为
“Provider 新帧优先 N=5”的候选依据；但严格三元 = 0（<20）、120/140 目标
屏障缺失、覆盖分母只有 7，且 ON 接受集被探针改变（393→274）。
**本轮不启动 M3，也不改 N 或重放间隔；是否接受该分流由 Planner 决定。**

## 11. 工程准备线对照

| 线 | 结果 | 说明 |
|---|---|---|
| ≥20 合法 first/exit/final 三元 | **不满足（0）** | R3 无 final phase；7 对 first/exit 只保留 G |
| 已离窗 train40 覆盖 ≥90% | **7/7=100%，但分母=7** | 有效 first/exit；分母过小，严格三元仍为 0 |
| `C≤5%`（OFF 分母>0） | **数值满足（-2.64%）** | ON 更快；但 ON 接受帧更少，不能当作探针零成本 |
| 两臂无 OOM | **满足** | 进程/CUDA allocator 未见 OOM；整卡 peak 未知 |

没有为了让上述线通过而放宽来源、身份、完成 receipt 或目标触发条件；缺测
按 null 和原因保留。`C` 的负值只表示完成 receipt 率差异，不是“零成本”。

## 12. R3 manifest 摘要不一致与本次修复

ON `model/tmr_r3/manifest.json`（原始 run）的顶层
`all_target_barriers_captured=true`、`checkpoint_captured=true` 与自身的
`checkpoints[].captured=false`、`events.jsonl` 的
`measurement_stopped.missing_targets=[120,140]` 矛盾。旧 `close()` 用
“checkpoint 行数”而不是“实际 captured 布尔”设置顶层标志。

本次已修正 `utils/tmr_boundary.py`：成功 checkpoint 写入 `captured=True`，
`close()` 由逐行 `captured` 计算 `checkpoint_captured` 与
`all_target_barriers_captured`；空/缺测行不再通过。该修复**只对后续运行
有效**，原始 ON manifest 仍保持 `invalid` 事实，不被回填为通过。本报告和
`summary.json` 以逐 checkpoint `captured` 与事件流为准；`summary.json`
保留 `manifest_reported_*` 与 `manifest_summary_inconsistent` 以便审计。

同时定位到同一 occurrence 重复 `policy_reject` 的生产原因：R3 pending
keyframe 在共同截止后仍被 ingest 循环重试，`flow.expired()` 分支每轮都发一次
`measurement_budget_end`（`rgb:10976` 共 254 次）。修复后 pending 项在停止
路径只记一次终结事件并结束 ingest，其他必要事件保留；不是靠流量校验器吞掉
重复。

## 13. 产物索引

| 产物 | 路径 |
|---|---|
| 运行索引 / 原始事件引用 | `output/s6/tmr_preflight/m2_budget_pilot/run_index.json` |
| 交付清单（含关键文件 hash） | `output/s6/tmr_preflight/m2_budget_pilot/delivery_manifest.json` |
| 命令 / 环境 / PID | `commands/run_commands.txt`, `commands/commands.json`, `environment.json` |
| 两跑 stdout/stderr | `logs/off_s0_run4.*`, `logs/on_s0_run1.*` |
| 失败 attempt 证据 | `failures/attempt_01_*`, `attempt_02_*`, `attempt_03_*` |
| 逐 frame CSV | `per_frame_off_s0.csv`, `per_frame_on_s0.csv` |
| 支持域 | `support_domains_actual.json` |
| 共同 MD5 / split 冲突 | `cross_arm_md5.json` |
| 汇总 | `summary.json` |
| 分析脚本 / 运行日志 | `analysis/analyze_m2.py`, `analysis/run.log` |
| 修复基线 / 补丁 / 校验 | `baseline/`, `increment.patch`, `patch_check.json` |
| 回归测试 | `tests/pf1_handshake/`, `tests/tm_budget_runner/` |
| M1 写穿事件 | `incidents/m1_overwrite/` |
| **correction1 基线** | `correction1/baseline/`（本轮修改前的 dirty 源码） |
| **correction1 旧报告/summary** | `correction1/before/`（第 1 版，供对照） |
| **correction1 增量补丁/校验** | `correction1/increment_correction1.patch`, `correction1/patch_check.json` |
| **失败 attempt 事实索引** | `correction1/reconciled_run_index.json` |
| **correction1 报告** | `docs/stage6/tmr_preflight/tm_budget_pilot_correction1_report.md` |
| **终端设计建议（只读接口）** | `docs/stage6/tmr_preflight/tm_budget_terminal_design.md` |
| **correction1 测试/分析运行目录** | `correction1/check/`，均为唯一新目录 |

直接受影响的 CPU 回归（correction1）：`test_pf1_handshake.py` 21/21、
`test_tm_budget_runner.py` 28/28、`test_tmr_r4.py` 19/19，均 rc=0，使用
`correction1/check/<unique>` 新 `--out`；R4 套件在 `gs_env` 下运行。
没有重跑 GPU/ROS/训练，原始 attempt 事件与 handshake 未改写。

## 14. 声明边界

- 本报告是当前 bag、seed-0、OFF→ON 的**后端 RGB 训练预算/保持诊断**；不是
  严格新视角泛化、曝光真值、完整 ATS 来源或全系统实时性结论。
- 消息身份仍以 bag payload header/record sidecar 关联；运行期 `recv` 时间
  对齐只影响相机窗口时钟，不改写 ROS header，也不改变 sidecar 身份。
- R3 目标快照缺失、支持域目标测量为空、整卡 peak 未知、provenance unknown
  均按缺测保留；没有用 final-only 冒充目标快照，也没有用 CAL21/其它身份填补
  近期域。
- 本报告不写新的阶段通过或论文质量结论；M3 未执行，R5/H6/Q1 状态不变。
