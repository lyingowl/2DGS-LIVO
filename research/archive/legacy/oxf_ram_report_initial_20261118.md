# OXF-RAM 离线只读定位报告（Coder）

> **执行边界**：本报告依据 [OXF-RAM 预注册卡](../../../docs/graduation/oxf_ram_prereg.md) 与主 Planner 提供的已核材料及项目目录既有记录编制，仅输出至 stdout 归档；未执行任何命令、未修改系统/源码、未启动 ROS 或采样实验、未读取进程私有内存内容。

---

## 1. 结论摘要

1. **停机性质**：R1（`2026-11-18T05:59:38Z → 06:04:38Z`，墙钟 `300 s`，`exit 1`，推进 `259.10` 源秒、落盘 `4658` KF / `2717` cloud）系控制器/消费端轮询 `/proc/meminfo` 命中 **`MemAvailable < 1 GiB`** 保护阈值触发主动停机，**非已证 OOM**。
2. **既有可核对证据**：
   - **FAST-LIVO2 视觉地图计数单调增长**：`launch.log` 中 `Sparse Map Size` 共 `4733` 个读数，从 `3638` 增至 `95172`（单调非降，`0` 次下降）；对应当前源码候选为 `feat_map.size()`（空间桶键数），且当前源码存在滑窗默认关闭、Feature 持 `img_` 引用及删引用路径。
   - **桥接显式缓存/队列计数器有界且末值清零**：R1 `MetaCache` 容量 `4096`、末值 `4096`、累计 `evicted = 14784`（`4096 + 14784 = 18880 = meta_received`）；`cloud_pending` 累计 `5778`、`flushed = 5778`、`expired = 0`、末值 `0`。
3. **归属判定**：**当前证据不足以将 RAM 下降归属到单一组件，亦不能诊断为“内存泄漏”**。原因在于：缺运行起点 `MemAvailable`、缺全过程分组件 RSS/PSS 时序、缺宿主同窗口系统监控日志（`sysstat`/`sa`/`atop` 不可见，内核 journal 对应时间窗及 OOM/memory-pressure 关键字无匹配）。

---

## 2. 事实、路径、静态候选与 Unknown 证据表

| 类别 | 观测项 / 数值或状态 | 依据来源 / 路径 | 约束与语义边界 |
| :--- | :--- | :--- | :--- |
| **运行事实** | R1 时窗 `05:59:38 → 06:04:38 UTC`（`300 s`），`exit 1`；推进 `259.097 s` 源时；部分 replay `4658` KF（快照 `4657`）/ `2717` cloud | [global8_ledger.json](../../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L2-L10）、[bridge_status.json](../../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L1-L10）、[oxf_full_b0_r1_report.md](../../../docs/graduation/oxf_full_b0_r1_report.md)（L18-L37） | CPU-only、无训练/CUDA；实际结束在 `300 s`，未及 `wall_timeout_sec = 600` 或 `duration_sec = 361` |
| **停机机制** | `MemAvailable < 1 GiB` 保护停止（非已证 OOM） | [oxford_run_controller.py](../../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L27-L34）、[L207-L210](../../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L207-L210）、[oxford_bridge_consume.py](../../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L262-L265） | 仅观测整机 `/proc/meminfo` 中 `MemAvailable < 1 GiB`，随后终止整个私有进程组（`bag/consumer/launch/master`） |
| **运行事实** | `launch.log` `Sparse Map Size`：`4733` 个读数，`3638 → 95172`，单调非降，`0` 次下降 | 主 Planner 宿主对 R1 `launch.log` 正则统计（日志路径见 [global8_ledger.json](../../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/global8_ledger.json)（L21）） | 仅记录逻辑计数曲线，**未包含**进程 RSS/PSS 或字节数 |
| **运行事实** | 桥接计数器：`MetaCache` 容量 `4096` / 末值 `4096` / `evicted = 14784`；`cloud_pending` 累计 `5778` / `flushed = 5778` / 末值 `0` | [bridge_status.json](../../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0_r1/bridge_status.json)（L20-L34）、[oxford_bridge_consume.py](../../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L179-L193） | 均为**计数（items / 次），非字节**；仅说明两项显式容器未无限累积，不覆盖 Python/ROS/底层缓冲区全部驻留内存 |
| **静态候选** | `feat_map.size()` 输出空间桶键数；`248` 新桶入图；`Feature` 持有 `img_ = img` 并挂到点上，另含删引用路径 | 当前源码 `FAST-LIVO2/src/vio.cpp:1854`、`880-885`、`959-963`、`920`、`951`（主 Planner 已核材料） | **当前源码候选，非 R1 二进制逐行证明**；存在共享/删引用路径，**不能**按“Feature 数 × 整图大小”估算 RAM |
| **静态候选** | 滑窗默认 `false`（条件启用）；`pcd_save` 默认 `false`；Oxford YAML 未设置二者 | 当前源码 `voxel_map.cpp:50`、`LIVMapper.cpp:101-102`、`456` 与 Oxford YAML（主 Planner 已核材料） | **当前源码候选**；表明默认配置下视觉/体素地图存在随运行持续增长的可能，非运行时实测字节归因 |
| **宿主筛查** | `/var/log/{sysstat,sa,atop}` 未见；内核 journal 按 R1 时窗及 `oom`/`Out of memory`/`Killed process`/`memory pressure` 无匹配 | 主 Planner 宿主既有日志筛查 | 仅限可见记录；未排除非 OOM 下的正常高占用、页缓存增长或宿主并发负载 |
| **Unknown** | ① R1 运行起点 `MemAvailable`；② `fast_livo` / `oxford_bridge_consume` / `rosbag` / `roscore` 各自 RSS/PSS 峰值与斜率；③ 宿主外部进程与内核页缓存贡献；④ R1 实际运行二进制与当前源码是否存在未核差异 | R1 日志与现有记录均未采集 | **不可外推补全**；所有组件级归因及“是否泄漏”判定均受限于上述缺失项 |

---

## 3. 归属边界：区分“视觉地图增长”与“RAM 增长”

1. **指标口径边界**：`Sparse Map Size`（`3638 → 95172`）反映的是 `feat_map.size()`（空间哈希桶键数），属于**视觉稀疏地图拓扑规模**，而非物理内存字节数，也不能线性换算为 `Feature 数 × 整图尺寸`。
2. **源码可能性 ≠ 运行时归因**：`FAST-LIVO2` 当前源码中滑窗默认关闭、体素/特征结构随轨迹累积以及 `Feature` 持 `img_` 引用，仅构成**与 `Sparse Map Size` 单调上升一致的物理内存增长候选机制**；但在没有 `RSS`/`PSS` 测量前，无法确认其实际消耗了多少 GiB，也无法证明 R1 运行二进制与当前源码逐行一致。
3. **桥接边界**：`oxford_bridge_consume.py` 中的 `MetaCache`（满容 `4096`、已驱逐 `14784`）与 `cloud_pending`（末值 `0`、`maxsize=4` 的 `latest_queue`）已证明**桥接显式元数据/待配对队列在计数上保持有界**；但 Python 解释器、NumPy/ROS 缓冲、`rosbag play` 或磁盘写缓存是否推高 RAM 仍属 unknown。
4. **反泄漏过度推断边界**：`MemAvailable < 1 GiB` 只是整机全局瞬时剩余可用内存的单一保护判据。在未知起点 `MemAvailable`、未知非实验进程与页缓存变化的情况下，**单阈值触发既不证明发生 OOM，也不构成任何组件的“内存泄漏”诊断**（可能为正常无滑窗地图扩张、起点余量不足、外部进程占用或分配滞后，当前不可区分）。

---

## 4. 可证伪的单次最小采样草案与止损（仅草案，未执行）

> **执行前提**：本节仅为后续需另行审批的单次受控 CPU 观测建议；**当前未获执行许可，严禁自动启动**。

### 4.1 可证伪假设

- **H1（FAST-LIVO2 主导 `MemAvailable` 下降）**：在运行过程中，`fast_livo` 节点子进程（`VmRSS` / `Pss`）随 `source_elapsed` 与 `Sparse Map Size` 同步单调上升，且其增量占整机 `ΔMemAvailable` 降幅的绝大部分（如 `> 70%`）。**证伪条件**：若 `fast_livo` `ΔVmRSS` 增量很小（如 `< 20%` of `|ΔMemAvailable|`）或很快进入平台期，则否定 H1。
- **H2（桥接 / ROS 传输 / 起点或宿主外部负载主导）**：`oxford_bridge_consume.py`、`rosbag play` 的 `VmRSS` 持续爬升，或运行起点 `MemAvailable` 本身偏低 / `/proc/meminfo` 中 `Cached`、`Shmem` 与非实验进程总占用变化解释了主要降幅。**证伪条件**：若起点 `MemAvailable` 充裕、桥接与外部占用平稳且 `fast_livo` 独占主要增量，则否定 H2。

### 4.2 最小采样设计（纯 `/proc` 只读、1 Hz、无算法与数据格式改动）

1. **采样对象与频率**：仅在独立只读监控线程/脚本中按 **`1 Hz`** 轮询 `/proc`，记录至单独轻量日志（`JSONL/CSV`，严禁读写 `/proc/<pid>/mem` 或任何进程私有数据内容）。
2. **采集字段**：
   - **整机基准与页缓存（`/proc/meminfo`）**：`utc_ts`、`MemTotal`、`MemAvailable`、`MemFree`、`Cached`、`Buffers`、`Shmem`、`SwapUsed`。
   - **实验进程树分组件内存（针对本次私有进程组 `master` / `launch(fast_livo)` / `consumer` / `bag`）**：按 PID 读取 `/proc/<pid>/statm` 或 `/proc/<pid>/status` 中的 `VmRSS`、`VmSize`（若当前用户对自身启动子进程可读 `/proc/<pid>/smaps_rollup`，补充只读汇总 `Pss` 与 `Anonymous`）。
   - **外部负载差额校核**：统计同用户或全机可见进程 `VmRSS` 汇总与实验进程组 `VmRSS` 汇总的差值，用于判断是否受宿主其他进程干扰（不记录无关进程敏感命令行）。
   - **进度对齐锚点**：同步记录 `launch.log` 最新 `Sparse Map Size` 与 `bridge_status` 的 `source_elapsed`，用于绘图检验 `ΔVmRSS(fast_livo)` 与 `ΔSparse Map Size` 的时间相关性。

### 4.3 止损与预算约束

| 控制维度 | 止损 / 上限设置 | 说明 |
| :--- | :--- | :--- |
| **整机内存硬止损** | `MemAvailable < 1.0 GiB` 立即终止进程组；`< 1.5 GiB` 标记预警 | 严格沿用现有控制器安全保护线，不放宽阈值 |
| **墙钟与源时上限** | 墙钟 `≤ 180 s`（或推进至 `120–150` 源秒即停） | 仅需取得起点基准与前半程组件 `ΔRSS/Δt` 斜率即可证伪 H1/H2，无需跑满 `361 s` |
| **磁盘与采样开销** | 采样日志上限 `≤ 10 MiB`；单轮 CPU 轮询 `1 Hz` | 不新增 replay 落盘预算需求，不触及 GPU/CUDA、不改 ROS 节点与配置 |
