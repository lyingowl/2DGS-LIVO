# OXF-FULL-B0-R1 — 独立只读审查

2026-11-18 UTC · 独立 Reviewer（`Gemini 4 Hydrogen (High)` 新会话；全程仅调用 `read_file`，未运行命令、未派代理、未新建或编辑任何文件）。

依据文件：[oxf_full_b0_r1_prereg.md](oxf_full_b0_r1_prereg.md)、[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)、[oxf_full_b0_r1_checkpoint.md](../arch/oxf_full_b0_r1_checkpoint.md)，以及 `20261118T_oxf_full_b0_r1` 实际运行与 v2 分析产物（[host_preflight_snapshot.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/host_preflight_snapshot.json)、[global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)、[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)、[probe.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/probe.json)、[manifest.jsonl](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/replay/manifest.jsonl)、[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)、[trace_b0_r1.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/trace_b0_r1.csv)、[adjacent_source_jumps_gt2m.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/adjacent_source_jumps_gt2m.csv)、[out105_support_comparison.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/out105_support_comparison.csv)、[consumer.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/consumer.log)、[launch.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/launch.log)、[bag.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bag.log)、[master.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/master.log)）和对应源码（[run_r1_host.sh](../../cross_dataset/oxford_spires/oxf_full_b0/run_r1_host.sh)、[analyze_b0_r1.py](../../cross_dataset/oxford_spires/oxf_full_b0/analyze_b0_r1.py)、[oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)、[oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)、[ros_bridge.py](../../output/cross_dataset/oxford_spires/integration/source/repo/ros_bridge.py)、[oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)、[oxford_source.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_source.py)、[oxf_gate_pose_continuity.py](../../cross_dataset/oxford_spires/oxf_gate/oxf_gate_pose_continuity.py)、[scene/\_\_init\_\_.py](../../output/cross_dataset/oxford_spires/integration/source/repo/scene/__init__.py)）。

---

## 一、审查裁定：**ACCEPT_INCOMPLETE_STOP_AND_WITHDRAWAL（确认 R1 派生/两臂 `FAILED`，阻塞 B1；接受 v2 隔离受限口径与撤回 `54/105`；报告文本须完成勘误后再归档）**

1. **科学门裁定**：`b0_derivation` 与 `b0_legacy_vs_gate_trace` 均为 **`FAILED`**（未覆盖 `target_last_out`，仅推进至 `259.10` 源秒附近）；`b0_isolation_audit` 仅达到 **`PARTIAL_METADATA_ONLY`**；`b0_training_cache_and_full_isolation` 与 `b0_exploratory_appendix` 均为 **`not_measured`**。按 [oxf_full_b0_r1_prereg.md](oxf_full_b0_r1_prereg.md)（L19-L29），**B1/GPU 保持阻断（不启动），45 min 预算不重置，无重派生授权**。
2. **报告存在可修文书勘误（阻断直接按原稿归档，不改变科学裁定）**：[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L1-L39） 存在两段重复拼接正文、首表缺 `b0_exploratory_appendix`、将 `45 min` 墙钟预算错写为 `"45 min 源数据窗口"` / `"原 window 限 45 min"`、将 `361` 源秒混入 `"壁钟限制 361 / 600 s"`，且缺少 `analyze_b0_r1.py` 与各任务墙钟明细。

---

## 二、各门与证据总览

| 门禁 / 核验项 | 审查判定 | 核心核实证据 |
|---|---|---|
| 宿主预检与单次派生合规 | **`PASS`（合规启动；运行未完成）** | [host_preflight_snapshot.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/host_preflight_snapshot.json)（L2-L45） 实测 `CUDA_VISIBLE_DEVICES=""`、`torch_cuda_available=false`、`gs_env`、`max_bytes=1951096268`、完整 `budget_root` 逻辑占用 `14752190257` B、`cap_headroom=2145821698` B、`free=47350824960` B；[probe.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/probe.json)（L57-L74） `15.15 s` `probe_ok=true` 后同流续跑；全轮仅一次派生、无 CUDA/训练/重派 |
| `b0_derivation`（全窗因果 replay） | **`FAILED`** | [global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L5-L10） `status="incomplete"`；[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L2-L6） `phase="incomplete"`、`source_elapsed=259.097 s`；[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L30-L36） `covers_first_kf=true`、`covers_last_out=false`（停在 `cam0:1710256924.275847369`，距 `target_last_out` 差 `95.448969815 s`） |
| `b0_legacy_vs_gate_trace`（同 trace 两臂） | **`FAILED`** | 仅覆盖部分流 `4,658` 帧（`259.146994634 s`）；两臂 `last_accepted_ge_last_out` 均为 `false`（[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L250-L299）） |
| `b0_isolation_audit`（部分 replay 元数据） | **`PARTIAL_METADATA_ONLY`** | `4,658` keyframes + `2,717` clouds `test_total=0`、`unknown=0`、`header_ns/image_md5/cloud_color_uid` 缺失均为 `0`；反例夹具 `fixture_passed=true`（[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L82-L234）） |
| `b0_training_cache_and_full_isolation` | **`not_measured`** | B0 未运行 `CameraProvider`/训练/GPU；物理图像来源未经独立证明（`physical_image_source_provenance_attested=false`）；`58/105` `out` 落在未跑完区段 |
| `b0_exploratory_appendix`（`out105` 几何支持） | **`not_measured`** | 新旧 FAST-LIVO2 运行无已验证公共坐标系，**`54/105` 已正式撤回**；仅保留整纳秒时间戳可达性与 `global8` 自身规范场基线 `0/105`（[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L306-L526）） |

---

## 三、七项专题审查判断

### 1. 预检与单次派生合规性
* **预检真实有效**：[run_r1_host.sh](../../cross_dataset/oxford_spires/oxf_full_b0/run_r1_host.sh)（L69-L334） 先验禁止已存在 `RUN_DIR`/`REPLAY_DIR`/状态文件，再验 `bag0.bag` 大小与已审 [preflight_bag_headers.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_bag_headers.json)（L2-L79） 一致（`9,467,104,685` B，`gate_pass=true`），并使用与 [OxfordReplayRecorder](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)（L35-L100） 相同的 `_tree_bytes` 逻辑字节口径及完整 `budget_root`（未缩窄 root、未降 reserve）。
* **单次派生合规**：[host_preflight_snapshot.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/host_preflight_snapshot.json)（L27-L36） 与 [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L43-L50） 均使用 `max_bytes = 1,951,096,268` B（`int(1.8171 * 2**30)` ≤ `1,951,143,081` B）与 `total_cap_gib = 16.3`。预检快照 `used_at_start_tree_bytes = 14,752,190,257` B，recorder 启动时为 `14,752,273,828` B（差 `+83,571` B 来自快照后写入的 preflight JSON 与 `ros_home` 等，仍留足 `cap_headroom` 使 `budget_bytes == 1,951,096,268` B）。`15.15 s` probe 通过后同进程续跑，无重派生、无覆盖旧轮、无 CUDA。

### 2. 内存保护停机（非已证 OOM）
* **停机机制**：[oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L207-L210） 与 [oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L262-L265） 均按 `/proc/meminfo` `MemAvailable < 1 GiB` 主动中止运行。
* **日志闭合**：[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L3-L55） 于 `06:04:34Z` 记 `fatal: ["MemAvailable < 1 GiB"]`；[global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L4-L10） 于 `06:04:38Z` 记 `["MemAvailable < 1 GiB", "consumer did not finish", "consumer phase=incomplete"]`；[consumer.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/consumer.log)（L311-L312） 为控制器 `_stop_group` 下发的 `rc=-15`（SIGTERM），[bag.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bag.log)（L5）、[launch.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/launch.log)（L187511）、[master.log](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/master.log)（L31） 均为 `rc=0`。无任何 Python `MemoryError` 或内核 OOM-killer 证据，判定为**RAM 安全阈值主动停机，非已证 OOM**，亦不可外推未跑区段是否触发真实 OOM。

### 3. 端点覆盖与两臂结果
* **端点**：部分 replay 覆盖 `[1710256665128852735, 1710256924275847369]` ns（`4,658` keyframes，`2,717` clouds，跨度 `259.146994634 s`，连续性 `0` 非单调、`0` >0.5s 间隔，磁盘 `.npz` `881,204,571` B < 上限 `1,951,096,268` B）。满足 `covers_first_kf = true`，但 `covers_last_out = false`（距 `target_last_out = 1710257019724817184` ns 尚差 `95.448969815 s`）。
* **两臂结果（仅部分 replay 离线 trace 模拟，非实际 GPU 训练准入）**：
  * 相邻真实源跳变 `> 2 m` 为 `0`（[adjacent_source_jumps_gt2m.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/adjacent_source_jumps_gt2m.csv)（L1） 仅表头），旋转 `> 45°` 为 `0`。
  * **Legacy 臂**：`146` 准入，`782` outlier，`196` low_motion，`3,534` rate_limit；首例异常在 `idx=3876`（`cam0:1710256878.576341937`），因相对旧末准入帧（`cam0:1710256877.326355537`）累积旋转 `rot_deg = 45.115957° > 45.0°`（`step_m = 1.286874 m`）触发并自锁至末尾（[trace_b0_r1.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/trace_b0_r1.csv)（L3878））；`last_accepted_ge_last_out = false`。
  * **GATE 臂**：`177` 准入，`0` outlier，`257` low_motion，`4,224` rate_limit，`0` nonfinite；末准入 `cam0:1710256922.975862169`（仍早于 `target_last_out` `96.748955 s`），`last_accepted_ge_last_out = false`。

### 4. 分类隔离限定与未测边界
* **v2 审计逻辑核验通过**：[analyze_b0_r1.py](../../cross_dataset/oxford_spires/oxf_full_b0/analyze_b0_r1.py)（L216-L691） 的 `classify_split_detail()` 将 `Cam0SplitIndex.classify()` 的 `'test'` 映射回权威 `in_set` / `out`，并将 `unknown` 纳入 `zero_test_in_replay_metadata` 判据；合成反例夹具确认可捕获 `in`、`out`、`unknown` 与未匹配 `cloud_color_source_uid`（`violating_records_count=6`）。独立分母（[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L44-L80））清晰分列：官方 `23/105/128`、partial span 内 `23/47/70`、bridge 快照拦截（`image_test=62`、`cloud_heldout_uid=7`、`cloud_unknown_uid=4720`）、落盘 replay（`4,658` / `2,717`）、两臂 trace（`146` / `177`）及未执行的训练缓存。
* **严格限定范围**：`PARTIAL_METADATA_ONLY` **不等同于全流程零泄漏证明**——(1) 仅覆盖 `0..259.15 s` span，未到达的 `58` 帧 `out` test 未经实测；(2) `image_md5` 写入于 [oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)（L203） 落盘时，仅校验磁盘 NPZ 自洽与 `oxford_source_uid` 元数据分类，**未独立证明物理图像像素来源**（`physical_image_source_provenance_attested=false`）；(3) [ros_bridge.py](../../output/cross_dataset/oxford_spires/integration/source/repo/ros_bridge.py)（L738-L759） 拦截 `test` 帧进入 `OxfordReplayRecorder` 但仍将其放入 `keyframe_queue` 供 holdout 留存使用，因 B0 无训练/无 `CameraProvider` 执行，`b0_training_cache_and_full_isolation` 与 `end_to_end_isolation_status` 均严格保持 **`not_measured`**。

### 5. 新旧坐标未验证故撤回 `54/105`
* **撤回完全成立**：两轮独立运行的 FAST-LIVO2 前端即使同源 `bag0.bag` 与同标定，也不自动共享世界坐标系或规范场（[oxf_full_b0_r1_checkpoint.md](../arch/oxf_full_b0_r1_checkpoint.md)（L7））。v2 代码 [analyze_b0_r1.py](../../cross_dataset/oxford_spires/oxf_full_b0/analyze_b0_r1.py)（L1111-L1425） 已撤回将 `global8` `references.json` Sim3 直接用于 R1 相机计算跨运行 `54/105` 的旧输出，将全部 R1 几何支持及 `b0_exploratory_appendix` 置为 `not_measured`（`new_registration_attempted=false`），仅保留坐标系无关的整纳秒时间戳可达性计数（`out105` 到达时间窗内 `47`、Gate trace 时间可达 `45`、Legacy trace `0`）与 `global8` 自身规范场基线（`0/105`）。此撤回合规且必需。

### 6. `bridge_status` vs 磁盘 `+1` 帧差解释强度
* **数值对账精确闭合**：磁盘 `4,658` keyframes / `2,717` clouds / `881,204,571` B `.npz` / `1,515,673` B `manifest.jsonl` 与 [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L36-L50） 快照的 `4,657` / `2,717` / `881,023,574` B / `1,515,483` B 差值分别为 `+1` keyframe、`0` cloud、`+180,997` B `.npz`（精确等于末文件 `keyframes/004657.npz`）、`+190` B manifest（精确等于 [manifest.jsonl](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/replay/manifest.jsonl)（L7375） 末行），且 `bridge.last_image_source_ts = 1710256924.225848` 吻合倒数第二帧 `cam0:1710256924.225847969`（[b0_r1_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/b0_analysis/b0_r1_summary.json)（L125-L147））。
* **因果解释强度评估**：该 `+1` 帧确定为合法 `train` keyframe（`cam0:1710256924.275847369`），无数据损坏或隔离破坏；但报告将原因单列为“`write_status()` 快照后、`rospy.signal_shutdown()` 生效前窗口内写入”属于**高度可信的竞争窗口推断，而非原子序严格证明**——源码 [oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L324-L331） 在 `write_status()` 前未调用 `bridge.stop_accepting()`，且 `bridge.oxford_stats()` 与 `_sync_callback_impl()` 间无跨字段原子锁（`_last_image_source_ts` 与 `save_keyframe` 之间亦存在非锁窗口，且控制器于 `06:04:38Z` 对 consumer 发送了 SIGTERM `rc=-15`）。该解释在数据对账层面完全充足，在并发时序表述上宜标注为“未先关闭回调闸门导致的快照-停机竞争窗口合理解释”。

### 7. `wall` 预算核查
* **实际运行墙钟未超限**：唯一宿主派生（[global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L3-L4））从 `2026-11-18T05:59:38Z` 至 `06:04:38Z`，耗时 **`300 s`（`5 min`）**，低于控制器 `--wall-timeout-sec 600`（`10 min`）及整轮 `≤ 45 min` 预算；[current_state.md](../../research/current_state.md)（L9） 已明确登记 **`45分钟预算不重置`**。
* **预算记录缺口**：报告未给出修订版 `analyze_b0_r1.py` 实际执行 UTC 起止与耗时，也未核算多个超时/重派代理（`64958`/`18889`/`42821`/`49325`）各自的 wall 消耗是否仍计入或贴近 `45 min`（见下节勘误）。

---

## 四、阻断项与勘误清单

### A. 科学 / 执行阻断（不可由文书修补绕过）
1. **`b0_derivation = FAILED` & `b0_legacy_vs_gate_trace = FAILED`**：`MemAvailable < 1 GiB` 保护停机导致未达 `target_last_out`，B1/GPU 严禁启动；无任何重派生许可，若未来需再试须单独提交内存诊断/新预注册审批。
2. **`b0_training_cache_and_full_isolation = not_measured`**：未触及 `58/105` `out` 帧、无 `CameraProvider` 缓存与 GPU 实测、无物理图像来源独立认证。
3. **`b0_exploratory_appendix = not_measured`**：缺 R1 与 `global8` 经验证公共坐标系；`54/105` 已撤回。

### B. 报告与工程文书勘误（建议 Doc Editor / Coder 修正后归档，不改变科学裁定）
1. **[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L1-L39） 结构重复拼接**：第 1–19 行与第 20–156 行存在两套标题与两个 `## 1.`（且第 13–18 行汇总表漏列 `b0_exploratory_appendix`），须合并为单份结构完整的报告。
2. **[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L11） & [L35](oxf_full_b0_r1_report.md)（L35） 源窗口与墙钟预算概念错写（必须勘误）**：文中 `"未跑完预期的 45 min 源数据窗口"` 及 `"原 window 限 45 min"` 属错误表述——`45 min` 是整轮 CPU/ROS 派生与两臂分析的**总墙钟预算**，本轮目标源窗口为 `--duration-sec 361` 源秒（覆盖 `354.395966649 s` 跨度，`bag0.bag` 全长仅约 `500 s`）。
3. **[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L34） 壁钟/源时混写（必须勘误）**：`"壁钟限制 361 / 600 s"` 应拆分为 `源时目标 --duration-sec 361 s` 与 `控制器墙钟上限 --wall-timeout-sec 600 s`（实测 `300 s`）。
4. **Wall 账目补全**：补充宿主派生 `300 s`（`05:59:38Z -> 06:04:38Z`）之外、`analyze_b0_r1.py` CPU 耗时及各会话通道耗时说明，明确“45 min 预算不重置”。
5. **非阻断源码微瑕备忘**（不改冻结源码，仅供后续参考）：[oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L212） 硬编码报错文案 `'group wall timeout 210 s'`、[oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L321） 硬编码 `'140 s source duration not reached'`（均未在本轮触发）；且 `write_status()` 前未调用 `bridge.stop_accepting()`。

---

## 只读审查声明
本审查仅使用 `read_file` 读取上述已存在文档、日志、JSON/CSV 产物与源码；未执行任何终端命令、未启动子代理、未修改或写入任何文件，未更改任何门禁、阈值或历史数据。
