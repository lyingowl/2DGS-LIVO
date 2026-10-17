# T-M2V-R seed-0 OFF/ON 实跑报告

日期：2026-10-21  
范围：当前冻结 bag `output/s6_iso/derived_w1.bag`，冻结 identity/probe，seed 0，固定顺序 OFF→ON。  
授权：用户 2026-10-21“通过计划，开始实验”。本轮只执行预注册两跑与直接阻断修复，不执行 M3，不改 plan/review/paper_evidence 或旧产物。

## 1. 裁定摘要

两臂训练与发布均正常退出，handshake 完整，未见 OOM。**严格同预算质量采纳未成立**：ON 的 terminal 快照无有效测量，`D_terminal=null`，且 terminal 被一次跨 deadline 的点云写入污染，`overrun_contaminated=true`、`strict_same_budget_quality_adopt=false`。因此本轮不能用 `final_reeval` 回填严格三元，也不把 G 描述性结果写成质量通过。

工程判定：

| 判据 | 实测 | 结论 |
|---|---:|---|
| 合法 `(first, exit, terminal)` 三元 | **0** | 未达 ≥20 |
| ON 已离窗 probe 覆盖 | **5/6 = 83.33%** | 未达 ≥90% |
| `C = 1 - r_ON/r_OFF` | **+14.297%** | 未达 `C≤5%` |
| 两臂 OOM | 0 | 通过 |
| terminal 严格采纳 | false；`D_terminal=null` | 未通过 |

描述性 G（仅 first/exit，不是严格三元）：ON 5 个合法 pair，全部 G>0，中位 **+1.555583 dB**，均值 +1.884475 dB。由于 terminal 无效，G 不能替代 D，也不能单独支持“同图保持”结论。

## 2. 输入、环境与固定预算

- Bag：`output/s6_iso/derived_w1.bag`，沿用冻结 SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`；**未重算大 bag hash，未重扫**。
- Identity：`output/s6/tmr_preflight/m2v_run/identity/identity_split.json`，复制自冻结 M2V 包；文件 SHA256 `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f`，与 `cmp` 一致。
- Probe：40/40，selected-list SHA256 `fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b`；`max_first_exit_renders=80`。
- 固定共同预算：`ready + 139.869257 s`；测量窗 `[ready+5, deadline)`，实际 **W=134.869256735 s**。
- `prepare`/`dry-run` 的 `deadline_offset_sec=139.869257`；两臂显式 `--tmr_time_alignment_mode recv`，`time_offset_sec=0.0`。训练日志两臂均打印：
  `[SLAM] explicit time_alignment_mode=recv time_offset_sec=0.000000`。
- 运行后 ROS 参数回读为 `recv` / `0.0`。外部 `rosparam get` 是运行结束后读取；运行中的 set-and-read 证据来自上述两臂训练日志，未另开进程持续采样。
- 训练：`/home/zcyf/anaconda3/envs/gs_env/bin/python`；发布：`/usr/bin/python3`；均 `source /opt/ros/noetic/setup.bash`。`-s` 使用仓库根作为 live source label，实际输入来自冻结 bag。
- ROS master：开工检查未发现可用 11311 master；本轮自建 task-local 端口 **11331**，PID 19024，`ROS_HOME`/`ROS_LOG_DIR` 在新运行包 `ros/` 下。未使用 `killall`，结束后仅清理该自建进程组。
- 1 Hz 整卡采样两臂均实际有值，峰值明确为采样下界。

固定命令入口：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  prepare --package output/s6/tmr_preflight/m2v_run \
  --dataset /home/zcyf/Project/2d-gaussian-splatting
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  dry-run --package output/s6/tmr_preflight/m2v_run
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  run --package output/s6/tmr_preflight/m2v_run --arm off_s0 --execute --new-attempt
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_budget_v2_runner.py \
  run --package output/s6/tmr_preflight/m2v_run --arm on_s0 --execute --new-attempt
```

## 3. 直接阻断与修复（成功两跑使用修复后代码）

前两次 OFF 未产生完整测量，失败目录保留：

1. `runs/off_s0`（10:31:39 起，36 s）：冻结 ordinal split 下首条 RGB 是 test，prefix 中唯一 train RGB 尚未与 odom 配对；train 在 `wait_for_first_frame` 等待首个 **train** 相机，publisher 等 ready，30 s 双向超时。
2. `attempts/attempt_20261021T023345Z/off_s0`（10:33:45 起，37 s）：首帧被 `identity_missing_record_provenance` 拒绝，publisher 再次 ready timeout。

两处均为直接实跑阻断，修复前保存 dirty baseline，并用单独 patch 记录：

| 修复 | 文件 | 内容 | 定向检查 |
|---|---|---|---|
| 首帧 readiness | `scene/__init__.py` | `wait_for_first_frame` 接受首个已接纳相机（含 test-only），不把 test 帧塞入训练窗口 | `checks/post_fix_wait_for_first_frame.json`：empty=false、test-only=true、test 不进入 train、train-only=true |
| provenance 并发 | `utils/tmr_handshake.py` | `BagRecordProvenanceReader.next()` 加 `RLock`，避免 image/odom 回调并发重复解析/丢行 | `checks/post_fix_provenance_reader_threadsafe.json`：修复前未存原始记录；独立用同一 harness 在 `pre_fix_baseline` 上复现 200 次中 120 次 missing、120 次 duplicate，属时序相关计数；修复后 0/200 |

- 最小 patch：`fix.patch`，SHA256 `b3d69bbaff1b6274aeb886b90f43926c6b0a754a8e798e2f8441109fcd37a119`。
- provenance 单独 patch：`fix_provenance_lock.patch`，SHA256 `57c6d837f8f30cd0f56bbe418bfe1fd0e4f1488d2a4308aefc3897628da6a7ab`。
- `fix_patch_check.json`：相对 pre-fix baseline 的 `git apply --check/apply` 均 rc 0，应用后两文件与当前文件逐字节一致。
- 未改 bag、seed、identity/probe、120/140 目标、139.869257 s 预算或工程阈值；原 M2V 包未改。

成功两跑：

| 臂 | attempt | 运行包 | runner PID | 训练/发布 PID | 结果 |
|---|---|---|---|---:|---|
| OFF | `attempt_20261021T023527Z` | `.../off_s0` | 23422 | 23430 / 23431 | 10:35:27–10:38:00，rc 0 |
| ON | `attempt_20261021T023807Z` | `.../on_s0` | 24824 | 24832 / 24833 | 10:38:07–10:40:45，rc 0 |

两臂 stdout/stderr 完整保存在包根 `run_off_attempt3_*.log`、`run_on_*.log`，失败 attempt 日志保留。

## 4. 吞吐与工程线

| 指标 | OFF | ON |
|---|---:|---:|
| 测量窗 W | 134.869256735 s | 134.869256735 s |
| 窗内 `optimizer_completed`（主吞吐） | 1273 | 1091 |
| `r=N/W` | 9.438771 /s | 8.089316 /s |
| 5 s 完整段 p10 | 7.6 /s | 6.4 /s |
| 尾段不足 5 s 次数 | 33 | 39 |
| 尾段时长 | 4.869257 s | 4.869257 s |
| 窗内 verified / selected | 1281 / 1281 | 1097 / 1096 |
| deadline 后完成 | 1（OFF，iter 1331） | 0 |

窗内 verified / selected 为 OFF **1281/1281**、ON **1097/1096**；主吞吐完成数仍为 OFF 1273、ON 1091。

`C = 1 - 8.089315730/9.438770783 = 0.142969364`，即 **ON 比 OFF 低 14.30%**。工程线 `C≤0.05` 未达；该值是原始测量，未 clamp。OFF deadline 后那 1 次完成不进入主吞吐，但在 OFF 侧单列，见 `analysis/summary.json`。

## 5. Terminal 实际水位与严格性

OFF 无 R3 探针，不产生 terminal；`D_terminal` 只对 ON 定义。ON terminal 位于 `on_s0/model/tmr_r3/terminal/manifest.json`：

| 项 | 实测 |
|---|---|
| kind | `terminal` |
| deadline known / reached | true / true |
| common deadline | 7129116600728 ns |
| deadline detected | 7129183594909 ns（deadline 后约 67.0 ms） |
| 最后 optimizer completion | 7129030569795 ns（deadline 前约 86.0 ms） |
| terminal watermark event | 7130065959243 ns |
| capture_monotonic_ns | **null**（实现未写该时间；不补造） |
| consumed / admitted progress max | **119.821883678 s** |
| observed progress max / bag progress | 137.532975674 s |
| 120 / 140 checkpoint | **均未捕获**，`missing_reason=common deadline reached before all checkpoints` |
| receipt_status / count / invalid | `complete` / 1146 / `[]`（R3 receipt 账本口径） |
| map mutation 跨 deadline | **true**，1 次 `pointcloud_extend` |
| optimizer 越界完成 | `[]` |
| overrun_contaminated | **true** |
| quality_adopt / strict adopt | **false / false** |
| `D_terminal` 非空数 | 0 |
| `G` 非空数 | 5 |
| terminal snapshot | `invalid render tensor: _scaling`，耗时 842.120 ms |

跨 deadline 的唯一 map mutation：

- `pointcloud_extend` event_seq 1798
- start 7129101959001 ns（deadline 前约 14.6 ms）
- completion 7129156874854 ns（deadline 后约 40.3 ms）
- iteration 1146，map_epoch 1753→1754

因此即使 terminal 渲染成功，本轮也已因 map 写跨 deadline 污染而不能 strict 采纳；原文地图不能称为“140 s map”。

receipt 口径：`receipt_count=1146` 是 R3 `_gpu_completions` receipt 账本，不等于 R4 吞吐分母。R4 `optimizer_completed` 总数为 1140，两者相差 6 条，对应 iteration 600/700/800/900/1000/1100 的 `skip`（reason=`no_parameter_change`）；另有 49 条完成发生在 5 s 吞吐窗开始之前。主窗口完成数为 1091，`receipt_status=complete` 仅表示 R3 账本完整。

**terminal 原始测量为空**：`terminal/measurements.csv` 只有表头（20 B），`terminal_measurements_nonempty=false`。exit 侧 uid 261 的快照也无测量，原因同为 `invalid render tensor: _scaling`（580.180 ms）。本轮没有用 `final_reeval` 补 terminal，也没有把 final-only PSNR 写成严格 D。

## 6. 逐身份 G、覆盖与更新

ON 被实际接纳、且属于冻结 probe 的身份 6 个；均离窗。合法 first/exit 5 个，合法三元 0 个。

| uid | image MD5（前缀） | first PSNR | exit PSNR | G (dB) | 窗内完成 | exit 时更新 | 离窗后更新 | exit | terminal |
|---:|---|---:|---:|---:|---:|---:|---:|---|---|
| 28 | `6fe0ce38` | 13.651 | 15.207 | +1.556 | 4 | 3 | 1 | valid | invalid |
| 79 | `1e4d798c` | 14.896 | 16.390 | +1.494 | 2 | 2 | 0 | valid | invalid |
| 139 | `8f41d9a7` | 13.889 | 16.528 | +2.638 | 3 | 2 | 1 | valid | invalid |
| 162 | `05a5a9be` | 14.933 | 15.388 | +0.455 | 2 | 1 | 1 | valid | invalid |
| 183 | `77f8ff16` | 15.226 | 18.506 | +3.279 | 3 | 3 | 0 | valid | invalid |
| 261 | `90293430` | 14.003 | — | — | 3 | 2 | 1 | **invalid `_scaling`** | invalid |

- G：n=5，正号 5/5，median +1.555583 dB，mean +1.884475 dB，min +0.454546，max +3.279294。
- D_terminal：n=0，全部 null；`n_supported=0`。
- 覆盖分母：ON 已离窗且命中冻结 probe 的身份 **6**；分子有合法 first/exit 的 **5**；conditional coverage **83.33%**。
- 候选接受：6/40 = **15.00%**；40 个候选中大多数未进入可评分状态，接受/离窗/合法分母分别 6/6/5。
- first_after_exit：两臂均为 **0**；没有观察到“先离窗后首次选中”的 probe 帧。
- 全量已离窗 train：OFF 272 帧、ON 282 帧；窗内完成中位 OFF **4**、ON **3**；零更新比例两臂均 **0%**。
- 离窗后仍有更新：OFF 187 帧各 1 次、ON 174 帧各 1 次；这是真实训练行为，不当作严格质量证据。
- ON probe 的窗内完成分布 `[4,2,3,2,3,3]`，exit 时更新 `[3,2,2,1,3,2]`，离窗后 `[1,0,1,1,0,1]`。

## 7. MD5、五域与测试零更新

| 项 | OFF | ON |
|---|---:|---:|
| 接纳唯一 MD5（全部 / train / test） | 359 / 304 / 55 | 356 / 314 / 42 |
| 共同 MD5（全部 / train / test） | 110 / 97 / 13 | 同左 |
| 跨臂 split 冲突 | **0** | **0** |
| test 帧有 RGB 更新 | **0 / 55** | **0 / 42** |
| test 帧有选择 | **0 / 55** | **0 / 42** |

两臂接纳集合不同来自队列丢弃/flush，不是 split 冲突；两臂使用同一 identity manifest。

五域（ON，水位 119.821883678 s）：

| 域 | 结果 |
|---|---|
| train40 | 冻结 40；接纳 6（15%）；离窗 6；合法 first/exit 5；合法三元 0；G 见上；D null |
| cal21 | 冻结 21；新 split 0 train / 21 test；实际接纳 test 6，train 0；无训练质量 |
| hist60 | 冻结 60；新 split 51 train / 9 test；实际接纳 train 7、test 1；无 probe 质量 |
| recent_holdout_10s | 水位前 10 s 内实际接纳 test **8 帧 / 8 身份**；质量 null |
| cumulative_holdout | 水位前实际接纳 test **42 帧 / 42 身份**；质量 null |

recent/cumulative 的 test 帧均未进入训练，生命周期更新为 0；因 terminal 无有效测量，五域质量列为 null，不补选、不外推。

## 8. 未知、丢弃与资源

- ON terminal information boundary：`rgb:admitted=1374`、`rgb:discarded=4`、`rgb:pending=5`；`cloud:admitted=1253`、`cloud:unknown=1469`；pending observed `rgb=1, cloud=0`。这些是 Provider 观测计数，不等于上游完整来源审计。
- R4 丢弃/拒绝：
  - OFF：`drop_full=3381`，`flush=0`，`bridge_invalid=63`；policy reject `low_motion=1755`、`outlier=328`、`measurement_budget_end=127`。
  - ON：`drop_full=2668`，`flush=1152`，`bridge_invalid=63`；policy reject `low_motion=1018`、`stale=4`、`r3_common_deadline=1`。
- OOM：两臂日志扫描均 **0**；返回码均 0；handshake 均 complete、published 11718、released 11710/11710。
- 整卡 1 Hz 采样：两臂各 134 次。峰值 OFF **1.707 GB**、ON **2.0615 GB**（总显存 6.442 GB）；这是采样下界，不是真实设备峰值。
- CUDA peak allocated / reserved：OFF 214.87 / 824.18 MB；ON 208.50 / 817.89 MB。
- RSS 峰：OFF 1.519 GB；ON 1.485 GB。
- Gaussians last / max：OFF 41838 / 41838；ON 36713 / 36842。
- 终评：final re-evaluation done 分别在 wall OFF 1792550276.820、ON 1792550438.348；停止到 `run_end` 的上界 OFF 6.916 s、ON 8.251 s（含 terminal 失败 0.842 s 和收尾）。终评单独起止未记录，精确耗时记 null，不把上界写成实测终评耗时。

## 9. M3 建议（不执行）

按本轮预注册的 M3 分流规则：

- ON 已离窗 train 窗内更新中位 **3 < 5**，零更新 0%（未达 ≥10%）；OFF 中位 4 < 5。因此原规则先指向 **Provider 新帧优先 N=5**。
- 另一分支“G>0 且 D>0 再做历史重放”不能成立：G 虽 5/5 为正，但 `D_terminal=null`，且 terminal 被污染/无测量；不能编造 D，也不自动进入重放。

因此仅建议下一版 M3 预注册考虑 **单候选 N=5**，不自动执行；本轮不把该建议写成质量采纳。

## 10. 真正剩余问题

1. **Terminal/exit 快照失败**：uid 261 exit 和 ON terminal 都被 `invalid render tensor: _scaling` 拒绝，terminal 原始测量为空。错误字符串只定位到 `_scaling` 字段，未记录具体失败谓词（shape/dtype/device/requires_grad/finite 中何者），因此不能断言“确定非有限”或“确定形状不一致”，也不能区分是否与地图写并发；这直接阻断 D 和严格三元，是下一轮必须先定位的问题。
2. **跨 deadline 地图写**：一次 `pointcloud_extend` 在 deadline 前开始、deadline 后完成，已正确标 `overrun_contaminated`。即使快照修复，严格采纳仍需新的“截止前可回滚/不跨写”设计，或按预注册判失败。
3. **固定预算与输入消费不匹配**：deadline 时实际消费水位仅 119.8219 s，120 目标差约 0.178 s，140 目标未达；observed bag 已到 137.533 s。queue full/flush 大量发生（ON drop_full 2668、flush 1152），probe 接受率仅 15%。吞吐 C=14.30%、覆盖 83.33%、合法三元 0，均未过工程线；不能把这解释成“探针免费”或“质量通过”。
4. **外部 ROS 参数回读时机**：运行后 readback 为 `recv/0.0`，两臂训练日志也有显式 set-and-read；若要求严格“训练进行中外部 rosparam get”，下一轮需在 run 内单独留证，本轮不补造。
5. **终评耗时未单独打点**：只有停止到 run_end 的上界；1 Hz 整卡峰仍是采样下界。
6. 本轮两处直接阻断修复改变了 `scene/__init__.py` 与 `utils/tmr_handshake.py`，成功结果是在修复后代码上取得；原 M2V 包和旧 M2 证据未改，不能用本轮结果回填旧结论。

## 11. 交付索引

运行包：`output/s6/tmr_preflight/m2v_run/`

- `prepare_*`, `dry_run_*`, `commands.json`, `attempt_commands.json`
- 失败 attempt：`runs/off_s0/`、`attempts/attempt_20261021T023345Z/`
- 成功 attempt：`attempts/attempt_20261021T023527Z/off_s0/`、`attempts/attempt_20261021T023807Z/on_s0/`
- 原始输出：`run_off_attempt3_stdout.log`、`run_off_attempt3_stderr.log`、`run_on_stdout.log`、`run_on_stderr.log`
- 进程/PID：`run_off_attempt3_runner.pid`、`run_on_runner.pid`、`*_processes.log`
- 环境/参数：`env.json`、`ros_params_readback.txt`、`ros/`
- 修复：`pre_fix_baseline/`、`fix.patch`、`fix_provenance_lock.patch`、`fix_patch_check.json`、`checks/`
- 分析：`analysis/analyze_m2v_run.py`、`analysis/summary.json`、`analysis/terminal_audit.json`、`analysis/md5_domains.json`、`analysis/identities_on_s0.csv`、`analysis/frames_*.csv`；event index 见 `analysis/summary.json` 内 `event_index`
- 清单：`run_manifest.json`、`delivery_manifest.json`

结论：两跑执行成功且失败 attempt 保留；严格质量端点 **未通过**，D 为 null；吞吐、覆盖、合法三元均未达预注册工程线。M3 仅按原规则建议新帧 N=5，未执行。
