# OXF-RAM 离线只读定位报告（返修归档版）

> **执行边界**：本报告依据 [OXF-RAM 预注册卡](oxf_ram_prereg.md)、R1 既有落盘产物及主 Planner/独立 Reviewer 已核材料编制（目标归档路径 `docs/graduation/oxf_ram_report.md`）。该返修成稿会话未调用工具；主Planner进行了既有材料的只读检索。本轮未修改系统或源码、未启动ROS或采样实验、未读取进程私有内存内容。

---

## 1. 结论摘要

1. **停机性质**：R1（`2026-11-18T05:59:38Z → 06:04:38Z`，墙钟 `300 s`，`exit 1`，推进 `259.10` 源秒）系控制器/消费端轮询 `/proc/meminfo` 命中 **`MemAvailable < 1 GiB`** 保护阈值触发主动停机，**非已证 OOM**。落盘产出的 `4658` KF（[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L18-L37））与 [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L1-L10）（`06:04:34Z` 快照 `replay.keyframes = 4657 = image_received 4719 - image_test 62`）相差 `1` 帧，与快照（06:04:34Z）至最终停机（06:04:38Z）间存在 `4 s` 时间差及末次落盘写入相容（仅凭两份静态快照无法证明唯一因果）。
2. **既有可核对证据**：
   - **FAST-LIVO2 视觉地图计数单调增长**：`launch.log` 中 `Sparse Map Size` 共 `4733` 条读数，首尾由 `3638` 增至 `95172`（单调非降，`0` 次下降）；对应当前源码候选为 `feat_map.size()`（空间桶键数），且当前源码默认关闭滑窗、`Feature` 持 `img_` 引用并含删引用路径。
   - **桥接显式队列计数有界，但实际 I/O 与拒收吞吐不可忽略**：`oxford_bridge_consume.py` 产出的 `MetaCache` 容量 `4096`、末值 `4096`、累计 `evicted = 14784`（`4096 + 14784 = 18880 = meta_received`）；`cloud_pending` 累计 `5778`、`flushed = 5778`、`expired = 0`、末值 `0`。同时，R1 消费端实际已写出 **`881,023,574 bytes`（约 `840 MiB`）** replay 数据，并在 `7444` 帧输入点云中处理了 **`cloud_unknown_uid = 4720`**、`cloud_rejected_points = 15,999,245`**（Accepted 仅 `2717`）。
3. **归属判定**：**当前证据不足以将 RAM 下降归属到单一组件，亦不能诊断为“内存泄漏”**。原因在于缺少运行起点 `MemAvailable`、全过程分进程组 `PSS`/`Anonymous` 时序、`Sparse Map Size` 分段斜率、宿主外部进程与内核页缓存/脏页变化，以及 R1 运行二进制与当前源码的一一对应核验。

---

## 2. 事实、路径、静态候选与 Unknown 证据表

| 类别 | 观测项 / 数值或状态 | 依据来源 / 路径 | 约束与语义边界 |
| :--- | :--- | :--- | :--- |
| **运行事实** | R1 时窗 `05:59:38 → 06:04:38 UTC`（墙钟 `300 s`），`exit 1`；推进 `259.097 s` 源时；部分 replay `4658` KF（`06:04:34Z` 快照 `4657`）/ `2717` accepted cloud | [global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L2-L10）、[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L1-L10）、[oxf_full_b0_r1_report.md](oxf_full_b0_r1_report.md)（L18-L37） | CPU-only、无训练/CUDA；实际结束在 `300 s`，未及 `wall_timeout_sec = 600` 或 `duration_sec = 361` |
| **停机机制** | `MemAvailable < 1 GiB` 保护停止（非已证 OOM） | [oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L27-L34）、[L207-L210](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L207-L210）、[oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L262-L265） | 仅观测整机 `/proc/meminfo` 中 `MemAvailable < 1 GiB`，随后终止私有进程组（`bag/consumer/launch/master`） |
| **运行事实** | `launch.log` `Sparse Map Size`：`4733` 条读数，`3638 → 95172`，单调非降，`0` 次下降 | 主 Planner 宿主对 R1 `launch.log` 正则统计（路径见 [global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L21）） | 仅记录逻辑计数起止极值，**缺少时间对齐曲率（早段 vs 晚段斜率）**及进程字节数 |
| **运行事实** | 桥接计数与吞吐：`MetaCache`（`4096`/`4096`/`evicted=14784`）；`cloud_pending`（`5778`/`flushed=5778`/`expired=0`/末值 `0`）；replay 写出 `881,023,574 bytes`（~`840 MiB`）；`cloud_unknown_uid=4720`、`cloud_rejected_points=15,999,245` | [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L20-L34）、[oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L179-L193） | 队列计数有界，但高吞吐点云拒收（NumPy/Python 临时缓冲）及 `~840 MiB` 落盘对文件页缓存/脏页的影响均未观测 |
| **静态候选** | `feat_map.size()` 输出空间桶键数；`248` 新桶入图；`Feature` 持有 `img_ = img` 并挂点，另含删引用路径 | 当前源码 `FAST-LIVO2/src/vio.cpp:1854`、`880-885`、`959-963`、`920`、`951`（主 Planner 已核） | **当前源码候选，非 R1 二进制逐行证明**；存在共享与删引用路径，**不能**按“Feature 数 × 整图尺寸”线性估算 RAM |
| **静态候选** | 滑窗默认 `false`（条件启用）；`pcd_save` 默认 `false`；Oxford YAML 未设置二者 | 当前源码 `voxel_map.cpp:50`、`LIVMapper.cpp:101-102`、`456` 与 Oxford YAML（主 Planner 已核） | 说明默认配置下视觉/体素地图随轨迹持续扩张具有结构可能性，非实测字节归因 |
| **代码区分** | `ros_bridge.py:209–212` Oxford pending `OrderedDict` 上限 `16`、TTL `0.25 s` | 宿主已核 `ros_bridge.py:209–212`（在线训练侧队列，非 `latest_queue`） | 属于在线训练侧小缓存，**R1 实际运行为 `oxford_bridge_consume.py`**；两者均无法解释整机 RSS 压穿 `1 GiB` |
| **宿主筛查** | `/var/log/{sysstat,sa,atop}` 未见；内核 journal 按 R1 时窗及 `oom`/`Out of memory`/`Killed process`/`memory pressure` 无匹配 | 主 Planner 宿主既有日志筛查 | 仅限可见记录；未排除非 OOM 下的正常高占用、页缓存增长或宿主并发负载 |
| **Unknown** | ① 运行起点 `MemAvailable`；② `fast_livo`、`roslaunch`、`roscore/rosmaster`、`oxford_bridge_consume`、`rosbag` 各自 `PSS`/`Anonymous`/`Swap` 峰值与斜率；③ `Sparse Map Size` 分段斜率（早段 vs 晚段）；④ 内核页缓存/`Dirty`/`Shmem`/`Slab` 及宿主外部负载贡献；⑤ R1 实际二进制与当前源码一致性 | R1 日志与现有记录均未采集 | **不可外推补全**；在补齐实测前，所有组件归因与“是否泄漏”均属未定 |

---

## 3. 归属边界：区分“视觉地图增长”、“显式队列有界”与“RAM 下降”

1. **视觉地图计数边界**：`Sparse Map Size`（`3638 → 95172`）仅是 `feat_map.size()` 的空间桶键数，既不能直接折算为物理内存字节数，且当前汇总缺少时间序列曲率，无法确认前后半程是否等斜率增长。
2. **桥接边界**：`oxford_bridge_consume.py` 的 `MetaCache` 与 `cloud_pending` 已证在条目计数上有界，但这**不等价于** Python 进程自身驻留内存或 OS I/O 页缓存有界——处理 `7444` 帧点云（含 `4720` 个 `unknown_uid`、`15.999M` 被拒点）以及持续写入 `~840 MiB` replay 文件，仍可能通过 Python 堆碎片、NumPy 缓冲或 Linux `Cached`/`Dirty` 压低 `MemAvailable`。此外，在线训练侧 `ros_bridge.py:209–212`（`OrderedDict` 上限 `16`、TTL `0.25 s`）与 R1 消费链路分属不同环节，对 R1 内存无解释力。
3. **反泄漏过度推断边界**：在缺少起点 `MemAvailable`、分进程私有驻留时序与页缓存明细的情况下，`MemAvailable < 1 GiB` 触发停机既不证明发生 OOM，也不构成任何组件的“内存泄漏”诊断。

---

## 4. 下一次受控观测草案（仅草案，未执行、不新增权限）

> **执行前提**：本节仅为后续需另行审批的单次只读观测方案；**当前未获执行许可，严禁自动启动**。不修改算法、ROS 节点、数据格式或安全门限，亦**不新增任何系统/跨进程读取权限**。

### 4.1 观测目标与反外推原则

- **运行边界沿用原配置**：在原 **`361` 源秒 / `600` 墙秒** 上限内运行，继续使用完全相同的 **`MemAvailable < 1 GiB`** 保护门作为硬停机条件（不放宽阈值、不触及 GPU/CUDA）。
- **早段不可外推、覆盖晚段才判断晚段**：SLAM 地图扩张、容器满容稳态与 I/O 页缓存累积在后半程可能呈非线性变化。因此，**不得**以早段（如前 `120–150` 源秒）增长温和直接“证伪”晚段组件归因；只有当观测实际推进覆盖晚段（`150–260+` 源秒乃至接近 `361` 源秒）或触发 `1 GiB` 门停机时，才可对晚段驱动因素作出判断。

### 4.2 最小采样设计（纯 `/proc` 只读、`1 Hz`、累计计时、`≤ 10 MiB`）

1. **采样率、累计计时与日志预算**：独立只读监控以 **`1 Hz`** 轮询 `/proc`，记录至独立轻量日志（上限 **`≤ 10 MiB`**，严禁读写 `/proc/<pid>/mem` 或进程私有数据内容）。每条样本绑定**累计墙钟耗时**（`wall_elapsed_sec`）、`utc_ts`、**累计源时进度**（`source_elapsed_sec`）及最新 `Sparse Map Size`，用于对齐晚段斜率变化。
2. **整机 `/proc/meminfo` 口径**：同步采集 `MemTotal`、`MemAvailable`、`MemFree`、`Buffers`、`Cached`、`Dirty`、`Writeback`、`Shmem`、`SReclaimable`、`SUnreclaim`、`PageTables`、`SwapTotal`/`SwapFree`。
3. **私有进程树递归采集（无新增权限）**：沿本次自建实验私有进程组（PGID）递归展开子进程树，单独拆分 `fast_livo`（C++ 节点）、`roslaunch`（父进程）、`roscore/rosmaster`、`oxford_bridge_consume` 与 `rosbag` 各自 PID（避免只采到 `roslaunch` 顶层而漏算 `fast_livo`）。优先读取自身可访问的 `/proc/<pid>/smaps_rollup` 与 `/proc/<pid>/status`，采集 **`Pss`**、**`Anonymous` / `Private_Dirty`** 及 **`VmSwap`**（仅当 `smaps_rollup` 不可读时回退记录 `VmRSS` 并显式标注）。**不遍历**宿主其他无关进程。

### 4.3 口径与判别原则：量值不是可加归因

1. **禁止将 `ΔVmRSS` 或绝对值直接作百分比可加归因**：`VmRSS`（`RssAnon + RssFile + RssShmem`）会在进程间重复计入共享库与文件映射页；而 `MemAvailable` 也并非 `MemTotal - Σ Process RSS`（其包含可回收文件页与 `SReclaimable` 并扣除水位线，同时受 `Dirty`/`Writeback`/`Shmem`/`SUnreclaim`/`PageTables` 挤压而这些项不出现在进程 `RssAnon` 中）。因此**不设**“单进程 `ΔVmRSS / |ΔMemAvailable|` 百分比切线（如 `>70%` / `<20%`）”作为判决条件。
2. **分项对照判别**：按时间轴对比以下绝对增量（单位 `MiB` 及晚段斜率 `MiB/s`）：
   - **实验进程私有驻留贡献**：各子进程 `ΔPss` 与 `ΔAnonymous/Private_Dirty`（含 `ΔVmSwap`）随 `wall_elapsed_sec` / `source_elapsed_sec` / `Sparse Map Size` 的增长形态；
   - **内核与缓存项贡献**：`Cached`、`Dirty + Writeback`、`Shmem`、`SReclaimable`/`SUnreclaim` 及 `PageTables` 相对于运行起点的变化；
   - **外部残差校核**：仅当起点 `MemAvailable` 充裕、且上述“实验进程组 `ΔPss` + 内核缓存/脏页变化”仍存在明显未解释降幅时，方归因于宿主外部进程或未统计内核池，否则依据晚段实际主导增长项锁定排查方向。

## 归档状态与实际执行

2026-11-18 UTC：OXF-RAM closed，完成证据定位，组件物理RAM归属unknown。[独审定点关闭](oxf_ram_review.md)要求的机械勘误已落实；[Architect checkpoint](../arch/oxf_ram_checkpoint.md) ok。约12:43→12:54 UTC，20分钟内仅离线，无新测量。Coder89254因read_file权限无稿，78973初稿、97711修订exit0；独审55095权限无稿、8919初审、41264点闭exit0。无额外双猜想外发。
