# OXF-RAM-OBS — 单次受控内存观测报告

2026-11-18 UTC · 预注册：[oxf_ram_obs_prereg.md](oxf_ram_obs_prereg.md) · Architect landing：[oxf_ram_obs_landing.md](../arch/oxf_ram_obs_landing.md) · 独立审查：[oxf_ram_obs_review.md](oxf_ram_obs_review.md)。

## 1. 结论摘要

1. **停机性质与覆盖范围**：本次单次受控派生于 `2026-11-18T13:08:39Z` 启动，在墙钟 `349.014 s`（`13:14:28Z`）、源时 `287.097 s`（`bridge_status.json`）/ `287.447 s`（`launch.log` 末条图像 header）因命中 **`MemAvailable < 1 GiB`** 保护门主动停机（`controller_exit_code = 1`，非已证内核 OOM）。相比 R1（`259.10 s` 源时），本次观测完整覆盖了早段（`0–150 s`）及 R1 失效晚段（`150–287 s` 源时）；因停在 `1710256952.325526 s`，距 `last_out`（`1710257019.7248173 s`）尚差 `67.40 s`，**不外推 `287.45 s` 之后区段**，B1/GPU 仍禁止。
2. **明确的组件归因**：**`fastlivo_mapping`（`fast_livo`）是本次可用内存耗尽的绝对主导因素**。在触发保护前的最后一个完整存活采样刻（`idx=347`，`13:14:24Z`，`wall=344.004 s`，`source=287.147 s`）：
   - 实验进程树总 `Pss` 为 **`11,558.697 MiB`（`11.288 GiB`）**，总 `Pss_Anon` 为 **`11,452.582 MiB`（`11.184 GiB`）**；
   - 其中 **`fast_livo` 单进程 `Pss = 11,210.132 MiB`（`10.947 GiB`，占整树 `97.0%`）**，`Anonymous = Private_Dirty = 11,199.883 MiB`（占整树匿名私有内存 `97.8%`），`Swap = 0.906 MiB`；
   - 其余所有实验进程合计 `Pss` 仅 **`348.565 MiB`**（`consumer` `248.186 MiB` 峰值 `420.856 MiB`、`rosbag` `67.181 MiB` 峰值 `75.645 MiB`、`republish_cam0` `22.702 MiB` 峰值 `49.709 MiB`、`rosmaster`/`roslaunch`/`roscore`/`rosout`/`controller` 均 `< 5 MiB` 在驻留或 `< 33 MiB` 峰值），且均呈平稳/有界状态，未随时间持续上涨。
3. **排除了页缓存/脏页/共享内存/外部进程的误归因**：
   - 启动前基线 `MemAvailable = 11,965.324 MiB`，触发前降至 `1,040.648 MiB`（降幅 **`10,924.676 MiB`**）；在此期间 Linux 自动回收了 `Cached`（`4,070.082 → 793.008 MiB`，`-3,277.074 MiB`）与 `Buffers`（`241.734 → 12.918 MiB`，`-228.816 MiB`），`Dirty + Writeback` 仅 `0.758 MiB`、`Shmem` 仅 `19.723 MiB`、`SUnreclaim` 仅 `267.312 MiB`（`-1.481 MiB`）。
   - `SwapUsed` 从 `1,375.414 MiB` 增至 `2,047.996 MiB`（`+672.582 MiB`，2 GiB Swap 满载；其中实验进程树自身占 `177.184 MiB`，其余约 `495 MiB` 由宿主其他空闲进程换出），可完全闭环解释 `10,924.676 MiB` 降幅与 `11,440.300 MiB` 不可回收增量之间的 `-515.624 MiB` 差额。
   - 实验进程退出后 2 秒内（`post_exit`），`MemAvailable` 立即回升 **`+11,446.832 MiB`**（至 `12,487.480 MiB`），直接实证约 `11.2 GiB` 内存确由实验进程（主体 `fast_livo`）匿名私有堆持有并在退出时立即释放。
4. **阶段斜率与 `Sparse Map Size` 的关键分离现象**：
   - `fast_livo` 的 `Pss` / `Anonymous` 在早段（`0–150 s` 源时）以 **`+32.61 MiB/s` 墙钟（`+39.12 MiB/s` 源时）** 增长，在晚段（`150–287.15 s` 源时）仍以 **`+33.01 MiB/s` 墙钟（`+37.38 MiB/s` 源时）** 近乎恒定速率线性增长；
   - 与此同时，FAST-LIVO2 日志输出的空间桶计数 `Sparse Map Size` 从早段 **`+397.39` 桶/秒墙钟**（`+476.59` 桶/源秒）放缓至晚段 **`+87.86` 桶/秒墙钟**（`+99.54` 桶/源秒，放缓约 `4.5×`）。因此 `Sparse Map Size` 桶数放缓**并未**带来 `fast_livo` 物理内存增长放缓——前端存在不随新视觉空间桶数成比例放缓的持续匿名堆增长（具体 C++ 结构归因不在本观测卡直接测量范围内，需后续前端内存/配置专项定位）。

---

## 2. 启动条件、配额快照与采样覆盖分母

| 检查 / 分母项 | 实测值 | 证据来源 |
|---|---|---|
| **启动前磁盘与配额快照** | `used_at_start = 15,654,090,905 B` (`14.579 GiB`)，`free = 46,092,787,712 B` (`42.927 GiB`)，`total_cap_gib = 17.1` (`18,360,985,190 B`)，`cap_headroom = 2,102,914,509 B` >= `max_bytes = 1,951,096,268 B` (`1.8171 GiB`)，`CUDA_VISIBLE_DEVICES = ""` | [host_preflight_snapshot.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/host_preflight_snapshot.json) |
| **控制器与消费端状态** | `controller_exit_code = 1`，`controller_wall_sec = 349.014 s`，`ledger_status = "incomplete"`（`ledger_fatal = ["MemAvailable < 1 GiB", "consumer did not finish", "missing status json"]`），`bridge_phase = "incomplete"`（`bridge_fatal = ["MemAvailable < 1 GiB"]`）；写出 `keyframes = 5,387`、`clouds = 2,978`、`bytes_written = 1,020,755,682 B` (< `1,951,096,268 B`)、`replay_incomplete = false` | [global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/global8_ledger.json) · [bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/bridge_status.json) |
| **1 Hz 采样覆盖率与隐私合规** | 总样本 `354` 条（`pre_launch = 3`、`running = 349`、`post_exit = 2`，其中 `running` 含启动过渡 `2` 帧 `idx=3–4`、共同存活 `active_running = 343` 帧 `idx=5–347`、停机清理 `4` 帧 `idx=348–351`），**`missed_ticks = 0`**；`smaps_ok_reads = 3,453`、`status_fallback_reads = 1`（`idx=349` 退出瞬间的 `fastlivo_mapping` 主进程）、`exited_mid_read = 1`、`unreadable_reads = 0`；日志体积 `1,634,785 B` (`1.56 MiB` <= `10 MiB`) | [ram_obs_meta.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_obs_meta.json) · [ram_obs_analysis.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_analysis/ram_obs_analysis.json) · [ram_obs_samples.jsonl](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_obs_samples.jsonl) |
| **源时段覆盖边界** | `source_elapsed = 287.097 s`（`last_image_source_ts = 1710256952.325526`），未到达 `target_last_out`（`1710257019.7248173`，差 `67.40 s`）；`Sparse Map Size` `5,222 → 95,679`（存活末帧 `idx=347`，停机清理末值 `95,682`） | [ram_obs_analysis.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_analysis/ram_obs_analysis.json) · [ram_obs_samples.jsonl](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_obs_samples.jsonl) |

> 注：停机阶段（`idx=348–351`，共 `4` 帧采样）处于控制器收到 `MemAvailable < 1 GiB` 后按逆序终止 `bag`、`consumer`、`launch`、`master` 的清理窗口内；`global8_ledger.json` 中附带出现 `"missing status json"` 系控制器检查时 `bridge_status.json` 尚未完成原子替换，实际 `bridge_status.json` 已于 `13:14:24Z` 完整落盘。

---

## 3. 整机 `/proc/meminfo` 与实验进程树分项明细

### 3.1 整机 `/proc/meminfo` 增量对照（单位：MiB）

| 指标 | 启动前基线 (`idx=2`) | 停机触发刻 (`idx=347`) | 基线 → 触发变化 | 进程退出后 (`idx=353`) | 触发 → 退出变化 |
|---|---:|---:|---:|---:|---:|
| `MemTotal` | `15,164.105` | `15,164.105` | `0.000` | `15,164.105` | `0.000` |
| `MemAvailable` | `11,965.324` | `1,040.648` | **`-10,924.676`** | `12,487.480` | **`+11,446.832`** |
| `MemFree` | `7,720.504` | `305.816` | `-7,414.688` | `11,711.906` | `+11,406.090` |
| `Cached` | `4,070.082` | `793.008` | `-3,277.074` | `838.578` | `+45.570` |
| `Buffers` | `241.734` | `12.918` | `-228.816` | `12.789` | `-0.129` |
| `Dirty` | `2.625` | `0.703` | `-1.922` | `3.250` | `+2.547` |
| `Writeback` | `0.000` | `0.055` | `+0.055` | `0.000` | `-0.055` |
| `Shmem` | `54.227` | `19.723` | `-34.504` | `19.723` | `0.000` |
| `SReclaimable` | `316.691` | `278.195` | `-38.496` | `277.383` | `-0.812` |
| `SUnreclaim` | `268.793` | `267.312` | `-1.481` | `267.320` | `+0.008` |
| `PageTables` | `50.512` | `76.082` | `+25.570` | `50.449` | `-25.633` |
| `SwapUsed` | `1,375.414` | `2,047.996` | **`+672.582`** | `1,870.664` | `-177.332` |

### 3.2 具名实验进程驻留内存明细（单位：MiB；`Rss (VmRSS)` 仅作不可加参考）

| 进程角色 | 触发刻 `Pss` | 触发刻 `Anonymous` (`Private_Dirty`) | 触发刻 `Swap` | 峰值 `Pss` | 峰值 `Anonymous` | 峰值 `Swap` | 峰值 `Rss (VmRSS, 非可加)` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`fast_livo`** (`fastlivo_mapping`) | **`11,210.132`** | **`11,199.883`** | `0.906` | **`11,210.132`** | **`11,199.883`** *(注)* | `0.906` | `11,225.402` |
| `consumer` (`oxford_bridge_consume`) | `248.186` | `165.129` | `88.156` | `420.856` | `253.965` | `88.156` | `426.617` |
| `rosbag` (`play`) | `67.181` | `65.516` | `0.000` | `75.645` | `68.160` | `0.000` | `98.281` |
| `republish_cam0` | `22.702` | `13.910` | `3.582` | `49.709` | `30.625` | `3.582` | `78.645` |
| `rosmaster` | `4.790` | `4.281` | `23.555` | `30.775` | `27.836` | `23.555` | `41.781` |
| `roslaunch` | `1.815` | `1.336` | `27.730` | `32.559` | `29.066` | `27.730` | `43.371` |
| `controller` | `1.680` | `1.098` | `4.859` | `7.160` | `5.957` | `4.859` | `11.934` |
| `roscore` | `1.559` | `1.086` | `27.711` | `32.057` | `28.797` | `27.711` | `42.949` |
| `rosout` | `0.653` | `0.344` | `0.684` | `3.518` | `1.027` | `0.684` | `11.098` |
| `other_child` (短时子进程) | `0.000` | `0.000` | `0.000` | `31.593` | `28.691` | `0.000` | `43.250` |
| **实验树合计（`Pss` / `Anon` 可加）** | **`11,558.697`** | **`11,452.582`** | **`177.184`** | — | — | — | *(禁止求和)* |

> 注：`fast_livo` 峰值 `Anonymous = 11,199.883 MiB` 严格取自共同存活期 `active_running`（`idx <= 347`）；在停机清理帧 `idx=348`（`consumer`/`rosbag` 已退出瞬间）`fast_livo` `Anonymous` 曾短暂出现 `11,204.609 MiB`（`Pss = 11,209.411 MiB`）。

---

## 4. 早段 vs 晚段斜率对照（仅存活运行期 `idx <= 347`，`active_running = 343` 帧；`idx=5–9` 尚无图像头时间故有效分段样本 `181 + 157 = 338` 帧）

| 观测序列 | 早段 (`0–150 s` 源时，`181` 帧) 墙钟斜率 | 早段 源时斜率 | 晚段 (`150–287.15 s` 源时，`157` 帧) 墙钟斜率 | 晚段 源时斜率 |
|---|---:|---:|---:|---:|
| `MemAvailable` (`MiB/s`) | `-31.2759` | `-37.5186` | `-29.6950` | `-33.6305` |
| `Cached` (`MiB/s`) | `+10.4630` | `+12.5568` | `-27.9550` | `-31.6631` |
| `Dirty` (`MiB/s`) | `+0.0355` | `+0.0417` | `+0.0058` | `+0.0073` |
| `SwapUsed` (`MiB/s`) | `+1.3303` | `+1.5957` | `+3.6810` | `+4.1663` |
| **`fast_livo Pss`** (`MiB/s`) | **`+32.6115`** | **`+39.1208`** | **`+33.0117`** | **`+37.3838`** |
| **`fast_livo Anonymous`** (`MiB/s`) | **`+32.6130`** | **`+39.1226`** | **`+33.1691`** | **`+37.5622`** |
| `consumer Pss` (`MiB/s`) | `+0.1216` | `+0.1458` | `-1.4245` *(受 Swap 压出)* | `-1.6143` |
| `rosbag Pss` (`MiB/s`) | `+0.0087` | `+0.0104` | `-0.0339` | `-0.0383` |
| `republish_cam0 Pss` (`MiB/s`) | `+0.0013` | `+0.0015` | `-0.0906` | `-0.1030` |
| **`Sparse Map Size`** (桶/s) | **`+397.3890`** | **`+476.5898`** | **`+87.8589`** *(放缓 4.5×)* | **`+99.5417`** |

---

## 5. 账本核对、边界与未测项

- **不可回收增量的物理守恒核对**：基线至触发刻，`MemAvailable` 下降 `10,924.676 MiB`；同期实验进程树 `Pss_Anon` + `Δ(Dirty+Writeback)` + `ΔShmem` + `ΔSUnreclaim` + `ΔPageTables` = **`11,440.300 MiB`**，残差 **`-515.624 MiB`**，正对应全机 `SwapUsed` 新增的 `672.582 MiB` 中约 `495 MiB` 由宿主外部空闲进程被换出所释放的物理页。没有证据指向未知外部进程吞噬 RAM。
- **未测项与禁止外推边界**：
  1. `287.45 s` 源时之后区段（含能否到达 `last_out = 354.80 s`〔按 `launch.log` 首帧原点〕/ `354.50 s`〔按 `bridge_status.json` 原点〕与 `361 s` 终点）为 **`not_measured`**；
  2. 本轮仅确立组件级物理 RAM 归属（`fastlivo_mapping` 线性匿名堆增长 `~33 MiB/s` 墙钟 / `~11.0 GiB` 峰值），不直接证明 C++ 内部具体哪一个容器造成该 `~33 MiB/s` 增长（只证其增速在 `Sparse Map Size` 桶增长放缓 `4.5×` 后仍未下降）；
  3. 未修改任何核心 SLAM 代码或冻结配置，B1/GPU 仍禁止。

## 6. 产物清单

- 观测与宿主脚本：[observe_ram_obs.py](../../cross_dataset/oxford_spires/oxf_ram_obs/observe_ram_obs.py) · [run_ram_obs_host.sh](../../cross_dataset/oxford_spires/oxf_ram_obs/run_ram_obs_host.sh) · [analyze_ram_obs.py](../../cross_dataset/oxford_spires/oxf_ram_obs/analyze_ram_obs.py)
- 原始产物目录：[20261118T_oxf_ram_obs](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/)（`ram_obs_samples.jsonl` `1,634,785 B`、`ram_obs_meta.json`、`host_preflight_snapshot.json`、`global8_ledger.json`、`bridge_status.json`）
- 离线汇总产物：[ram_obs_analysis.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_analysis/ram_obs_analysis.json) · [ram_obs_timeseries.csv](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/ram_analysis/ram_obs_timeseries.csv)
