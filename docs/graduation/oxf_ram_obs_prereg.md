# OXF-RAM-OBS — approved single controlled CPU/ROS memory observation preregistration

2026-11-18 UTC。用户批准 `OXF-RAM-OBS`（源于 [OXF-RAM 后续提案](oxf_ram_planner_synthesis.md)），归属 `G6` 支撑 `G7`。仅批准一次宿主 CPU 受控派生与 1 Hz 只读 `/proc` 数值观测；无重派授权，**B1/GPU 仍严格禁止**。

## 1. 问题与对照边界

- **问题**：在沿用 R1 冻结输入（`bag0.bag`）、前端配置（`mapping_oxford_spires.launch` + `oxford_spires.yaml`）、`pinhole_oxford_320x240.yaml`、`official_cam0_split.json`、准入/安全门及 `361` 源秒 / `600` 秒控制器墙钟上限的前提下，从启动前开始连续每秒对齐整机内存、文件缓存/脏页、各具名实验进程驻留内存与 `Sparse Map Size` 地图桶数直至正常结束或触发保护停机，区分可归属组件贡献、内核缓存变化与 `unknown`。
- **与 R1 关系**：独立新目录运行，不覆盖 `20261118T_oxf_full_b0_r1` 或旧 `global8`；观测本身不证明任何算法修复或画质收益。

## 2. 批准配额与前置检查

- **已批参数**：`--max-gib 1.8171`（`int(1.8171 * 2**30) = 1,951,096,268` B）、**`--total-cap-gib 17.1`**（替代不足的 `16.3` GiB）、`--duration-sec 361`、`--wall-timeout-sec 600`、`--reserve-mib 512`、`--log-reserve-mib 64`、`--min-free-gib 4`，保留完整 `output/cross_dataset/oxford_spires` 为 `budget_root`。
- **启动前强制核验**：重新只读 snapshot 完整 `budget_root` `_tree_bytes` 逻辑字节与文件系统 `free`；若 `17.1 GiB` 扣除实测占用及 `576 MiB` reserves 后不能容纳完整 `1,951,096,268 B` 上限，或 `free < 4 GiB` + 所需空间，则立即停止，**禁止删旧数据/缩窄 `budget_root`/自动提额**。

## 3. 1 Hz 采样、隐私边界与时间轴对齐

- **采样方式与时间轴**：外部只读监控从启动前基线开始以 `1 Hz` 采集，直至控制器及其私有进程组全部退出后再补采终态，对齐记录 `utc_ts`、单调累计 `wall_elapsed_sec`、由前端日志增量解析的 `source_elapsed_sec` 与 `Sparse Map Size`。
- **进程树范围与禁止项**：仅沿自建 `oxford_run_controller.py` 根 PID 经 `/proc/<pid>/task/*/children` 递归追踪实验进程树，分别识别 `controller`、`roscore`/`rosmaster`、`rosout`、`roslaunch`、`republish_cam0`、`fastlivo_mapping`/`fast_livo`、`oxford_bridge_consume`、`rosbag_play`。优先读 `/proc/<pid>/smaps_rollup` 的 `Pss`、`Pss_Anon`/`Anonymous`、`Private_Dirty`、`Swap`/`SwapPss`；若不可读则降级读 `/proc/<pid>/status` `VmRSS`/`VmSwap` 并显式标出缺样/不可读。**严禁读取 `/proc/<pid>/mem` 或无关宿主进程**。
- **整机 `/proc/meminfo`**：同步采集 `MemTotal`、`MemAvailable`、`MemFree`、`Buffers`、`Cached`、`Dirty`、`Writeback`、`Shmem`、`SReclaimable`、`SUnreclaim`、`PageTables`、`SwapTotal`、`SwapFree`。
- **口径约束**：禁止将多进程 `VmRSS` 简单相加或把 `ΔVmRSS / |ΔMemAvailable|` 当作组件归因百分比；须分列进程私有驻留增量/斜率、内核缓存与脏页变化及未解释残差。观测日志总上限 **`≤ 10 MiB`**。

## 4. 通过、停止与预算

- **预算**：整包（含一次受控派生 + 离线采样归因分析）墙钟 ≤ 45 min；`CUDA_VISIBLE_DEVICES=""`，禁止 GPU/训练/下载/系统修改。
- **硬停止与反外推**：保留原 `MemAvailable < 1 GiB` 立即停止门不放宽；若运行未覆盖晚段（或提前停机），**禁止**从早段外推晚段原因，缺样或权限不足显式记 `partial`/`unknown`。仅此一次受控派生，失败不重派。

## 5. 角色与产物

- 先由 Architect 出 [`docs/arch/oxf_ram_obs_landing.md`](../arch/oxf_ram_obs_landing.md)；完成后独立只读 Reviewer 审查，Architect 轮末 checkpoint。
- 运行产物归 `output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/`（含 `≤ 10 MiB` 数值日志）；文档输出 `docs/graduation/oxf_ram_obs_report.md`、`docs/graduation/oxf_ram_obs_review.md`。
