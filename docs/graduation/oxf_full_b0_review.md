# OXF-FULL-B0 — 独立只读预检停机审查

2026-11-18 UTC · 独立 Reviewer（只读审查：仅使用 `read_file`，未运行任何命令，未编辑或新建任何文件，未改动实现或判据）。

依据文件：[oxf_full_b0_prereg.md](oxf_full_b0_prereg.md)、[oxf_full_b0_report.md](oxf_full_b0_report.md)、[preflight_b0.py](../../cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py)、[preflight_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_summary.json)、[preflight_bag_headers.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_bag_headers.json)、[preflight_budget.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_budget.json)、[preflight_env.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_env.json)，并对照 global8 实际磁盘保护接线：[commands.txt](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/commands.txt)、[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/bridge_status.json)、[global8_ledger.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/global8_ledger.json)、[oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)、[oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)、[oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)（及同构 [utils/oxford_replay.py](../../utils/oxford_replay.py)）、[official_cam0_split.json](../../output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json)。

---

## 审查裁定：**ACCEPT_STOP_BEFORE_DERIVATION（准予派生前停机归档；预检阻塞已核实，B0 核心科学门全项保持 `not_measured`）**

1. `oxf_full_b0_report.md` 与 `20261118T_oxf_full_b0/preflight/` 四份 JSON 产物及 `preflight_b0.py` 实现完全自洽；派生前停止（`derivation_started=false`，未创建 `replay/`，零 ROS/CUDA/训练/下载/清盘动作）**符合原卡预检余量不足则不写及不得绕过权限/修改旧轮的约束**。
2. **`OXF-FULL-B0` 的科学问题与通过门均未执行**（`b0_derivation`、`b0_legacy_vs_gate_trace`、`b0_isolation_audit`、`b0_exploratory_appendix` 均为 `not_measured`），本结论不构成 `OXF-FULL-B0` 科学通过或进入 B1 的依据；也不得将预检停机等同于数据流失效或宿主机缺少 ROS/FAST-LIVO2。

---

## 一、14 GiB 限制的实际执行依据与接线对照

1. **global8 真实代码与参数接线**：
   * 启动入口 [commands.txt](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/commands.txt)（L7-L11） 向 [oxford_run_controller.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L91-L96） 传入 `--max-gib 0.7 --total-cap-gib 14 --reserve-mib 512 --log-reserve-mib 64 --min-free-gib 4`。
   * `oxford_run_controller.py` 启动前仅核验 `shutil.disk_usage(args.budget_root).free >= 4 GiB`（[L106-L108](../../output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py)（L106-L108）），并将上述配额参数透传给 [oxford_bridge_consume.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_bridge_consume.py)（L158-L163）。
   * 真正执行 `14 GiB` 硬保护的是 [oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)（L77-L100） 中的 `OxfordReplayRecorder.__init__`：`budget_root` 为 `output/cross_dataset/oxford_spires`，当
     $$\text{allowed}=\min\big(\text{max\_bytes},\ \text{total\_cap\_bytes}-\text{used\_at\_start}-\text{reserve\_bytes}-\text{log\_reserve\_bytes},\ \text{free}-\text{reserve\_bytes}-\text{log\_reserve\_bytes}\big)\le 0$$
     时立即置 `self._incomplete = True` 并抛出 `ReplayBudgetError`；[bridge_status.json](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/bridge_status.json)（L43-L44） 的 `used_at_start=13,744,380,356`、`budget_bytes=684,025,404` 正好等于 $15,032,385,536 - 13,744,380,356 - 536,870,912 - 67,108,864$，实证 global8 当时即受 `14 GiB total_cap_gib` 约束而非 `--max-gib 0.7`（`751,619,276` B）。
2. **对照原卡的 Reviewer 判断**：
   * **原卡 [oxf_full_b0_prereg.md](oxf_full_b0_prereg.md)（L7-L9） 本身并未设定 `14 GiB` 目录配额**：原卡仅规定本轮 replay 磁盘上限为 `旧 replay 实占 × 360 / 旧覆盖秒数 × 1.5`（按预检数值为 `1,951,143,081` B / `1.817 GiB`），并要求“按既有 global8 启动图……使用现有数据路径；不搬移旧轮”。
   * **文件系统物理余量充足（`PASS`）**：`47,381,143,552` B（`44.127 GiB`）远超 `min_free (4 GiB) + reserves (576 MiB) + B0 cap (1.817 GiB)`。
   * **14 GiB 阻塞属于“既有 global8 运维保护接线与当前目录存量占用 `14,645,364,595` B（`13.640 GiB`）的策略冲突”**：在不修改 `--total-cap-gib 14`（及附带的 `--max-gib 0.7`）且不清理/外移 `output/cross_dataset/oxford_spires` 旧内容的前提下，直接调用既有 global8 接线必然立即触发 `ReplayBudgetError`（扣 `576 MiB` reserve 后剩余 `-216,958,835` B / `-206.908 MiB`；不扣 reserve 也仅剩 `387,020,941` B / `369.09 MiB`，无法容纳预期 `1.211 GiB` 或上限 `1.817 GiB`）。若后续放行重派，除处理 `14 GiB` 外还须由 Architect landing / 参数授权将 `--max-gib 0.7` 同步调至 B0 上限（否则 `0.7 GiB` 同样会截断 360 s replay）。

---

## 二、实占字节 vs 逻辑字节核查

1. **实际测量口径**：
   * [preflight_b0.py](../../cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py)（L106-L118） 的 `_tree_bytes` 与 [oxford_replay.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/oxford_replay.py)（L35-L46） 的 `_tree_bytes` 均使用 `os.walk(..., followlinks=False)` + `os.path.getsize(...)`。
   * **`os.path.getsize` 读取的是逻辑文件字节（`st_size`），并非文件系统物理块占用（`st_blocks * 512` / `du`）**。对于大量 `.npz` 文件（global8 含 `2,581` 个 keyframe + `1,461` 个 pointcloud），块对齐使物理块占用通常略高于 `st_size`；若有文件级软链接或稀疏文件，两者亦会不同。
2. **数值与一致性评价**：
   * 报告中 `old_replay_tree_bytes = 506,207,397` B、`oxford_spires_used_bytes = 14,645,364,595` B 与 [preflight_budget.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_budget.json)（L4-L24） 全部算术逐位吻合；并与 `bridge_status.json` 记录的 `bytes_written (505,217,809) + manifest_bytes (828,496) = 506,046,305` B 高度一致（差 `161,092` B）。
   * 仅在 `preflight_b0.py` 与 `OxfordReplayRecorder` 交互时存在一个微小口径差：`preflight_b0.py` 排除了本次 `run_root`（`exclude_prefix=run_root`），而真实 `OxfordReplayRecorder` 会把 `preflight/` 下已生成的 4 个小 JSON 一并计入 `used_at_start`，但不影响结论。
   * **报告措辞边界**：报告将 `_tree_bytes` 简称为 `"actual size"` / `"actual usage"`，归档口径应明确其为**与 `OxfordReplayRecorder._tree_bytes` 同口径的 `os.path.getsize` 逻辑字节和**，本只读审查未运行 `du` 复核物理块占用。

---

## 三、`post-test` 候选与实际准入的区别核查

1. **`preflight_b0.py` 验证的仅为 bag 原始消息层候选存在性**：
   * [check_bag_headers()](../../cross_dataset/oxford_spires/oxf_full_b0/preflight_b0.py)（L121-L259） 直接解压 `bag0.bag` 全部 `10,256` 个 chunk（`9,467,104,685` B），读取 `cam0`（`9,935` 条）、`imu`（`199,782` 条）、`/hesai/pandar`（`5,014` 条）的 `header.stamp`，确认三路均 `non_monotone_hdr = 0`、`gaps_gt_0.5s_count = 0`。
   * 按精确整型纳秒（未四舍五入为 `354.4 s`）核实：`first_kf` (`cam0:1710256665.328850535`) 至 `last_out` (`cam0:1710257019.724817184`) 精确跨度为 `354,395,966,649` ns（`354.395966649 s`）；`first_kf`、`23/23` `in`、`105/105` `out` 全部存在于 `bag0.bag`；`last_out` 之后存在 `2,887` 帧非 held-out 的 `cam0` `train` 候选帧，其中 `112` 帧落在 `first_kf + 360 s`（`1710257025328850535` ns）窗口内（末帧 `cam0:1710257025.324755484`）。
2. **候选 ≠ 实际准入**：
   * raw `bag0.bag` 中的 `post-last_out` `train` 候选帧能否成为**实际训练准入帧**，仍取决于从未启动的运行时链路：FAST-LIVO2 前端生存与位姿连续性、ROS bridge 同步与去畸变、`OxfordReplayRecorder` 落盘，以及 `CameraProvider` 的 `0.7 Hz` 限频门与 `2 m / 45°` 位姿门（含 legacy 与 GATE 两臂各自行为）及最终 cutoff。
   * 核对 [oxf_full_b0_report.md](oxf_full_b0_report.md)（L11-L18） 与 [L62-L66](oxf_full_b0_report.md)（L62-L66）：报告严格使用 `post-last_out train frames`、`train candidate check` 与 `data availability`，未将 raw bag 候选帧混称为 GATE 实际准入。

---

## 四、未测门、停止合规性与 ROS 沙盒不可见边界

| 检查项 | 实际核验结果 | Reviewer 边界说明 |
|---|---|---|
| **未测门 (`not_measured`)** | `b0_derivation`、`b0_legacy_vs_gate_trace`、`b0_isolation_audit`、`b0_exploratory_appendix` 四项在 [preflight_summary.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_summary.json)（L13-L16） 与报告中均为 **`not_measured`** | 一次 360 s 派生、前段 bridge 检查、legacy vs GATE 逐帧跳变/拒因对照、test 零泄漏审计、out105 几何支持均未运行，不得外推任何通过或失败结论 |
| **停止是否符合原卡** | **符合** | 满足先核三路时间戳/端点/`post-test` 候选/可写空间再写盘、预检余量不足不写盘、不覆盖不搬移旧轮、禁止 CUDA/训练/下载/绕过沙盒等全部约束；`derivation_started=false`，不消耗重派生许可（但后续若改参/清盘重派仍须按原卡与流程放行） |
| **ROS 不可见边界** | [preflight_env.json](../../output/cross_dataset/oxford_spires/runs/20261118T_oxf_full_b0/preflight/preflight_env.json)（L2-L54） 记录 `/opt/ros/noetic/*`、`FAST_LIVO2_ws`、`gs_env/bin/python`、`rospy`、`torch` 在标准沙盒中 `exists=false` / `ok=false` | **仅证明当前 `BypassSandbox: false` 标准沙盒隔离上下文不可访问（`sandbox_ros_fastlivo_reachable = false`），绝不得推断宿主机缺少 ROS Noetic、FAST-LIVO2 或 `gs_env`**；报告第 5、14、103 行已明确限定“in standard sandbox / in this execution context”，表述合规 |

---

## 五、非阻断文书与复核附注

1. **流程表述微瑕（非技术阻断）**：[oxf_full_b0_report.md](oxf_full_b0_report.md)（L22） 写为 `independent closure review reserved for Planner`（按 [oxf_full_b0_prereg.md](oxf_full_b0_prereg.md)（L18） 应为独立 Reviewer 审查、Planner 验收）；第 108 行写 `check_links.py: verified after writing this report (see check run below)`，但正文下文未附输出摘要块。
2. **只读审查范围说明**：本审查严格仅使用 `read_file`，未复跑 `preflight_b0.py`、`research/tools/code_metrics.py`、`research/tools/check_links.py` 或 `du`，报告中这两项检查输出沿用 Coder 报告记录；审查过程未修改任何代码、数据、配置或判据。

## 可归档结论

* **`OXF-FULL-B0`（预检阶段）**：**接收派生前停机证据（`ACCEPT_STOP_BEFORE_DERIVATION`）**。`bag0.bag` 三路数据与精确 `first_kf -> last_out`（`354.395966649 s`）及 `post-last_out` `train` 候选（`112` 帧/360 s 窗、`2,887` 帧至 bag 尾）预检 `PASS`；停机由标准沙盒隔离不可访问 ROS/FAST-LIVO2/`gs_env`（非宿主缺失）与既有 global8 `--total-cap-gib 14`（及 `--max-gib 0.7`）接线在当前逻辑字节占用 `13.640 GiB` 下余量不足（非物理磁盘不足）共同触发；`OXF-FULL-B0` 全部四项核心执行/科学/探索门仍为 `not_measured`，保持停在派生前且不进入 B1。
