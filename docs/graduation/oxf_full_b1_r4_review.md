# OXF-FULL-B1-R4 · 最终独立审查意见（只读）

- **审查模式与约束**：纯只读静态代码与落盘证据核查；**零 CUDA、零 ROS、未启动/未重跑重型 CPU 测试**（未执行 [verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py)）。
- **审查依据**：
  - 合同与前序审稿：[oxf_full_b1_r4_prereg.md](oxf_full_b1_r4_prereg.md)、[oxf_full_b1_r4_host_intake.md](oxf_full_b1_r4_host_intake.md)、[oxf_full_b1_r3_review.md](oxf_full_b1_r3_review.md)、[oxf_full_b1_r4_landing.md](../arch/oxf_full_b1_r4_landing.md)、[oxf_full_b1_r4_checkpoint.md](../arch/oxf_full_b1_r4_checkpoint.md)
  - 本轮候选入口与 R3 基础：[prepare_b1_r4.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r4.py)、[prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[train_b1_r4.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r4.sh)、[train_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)、[eval_b1_r4.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r4.sh)、[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)、[eval_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py)、[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)、[b1_r4_entry.json](../../cross_dataset/oxford_spires/oxf_full_b1/b1_r4_entry.json)、[verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py)、[config_and_gate_r3.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py)、[build_b1_r3_workcopy.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py)、[oxford_guard.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_guard.py)、[b1_leak_watchdog.py](../../cross_dataset/oxford_spires/oxf_full_b1/b1_leak_watchdog.py)
  - 落盘证据与失败基准：[20261119T_oxf_full_b1_r1](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/)、候选配置 [release_plan_candidate.json](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/release_plan_candidate.json) / [r3_manifest_candidate.json](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/r3_manifest_candidate.json)

---

## 1. 正式审查结论

**裁定：明确阻断（BLOCKED / NOT LAUNCH-READY / NO GPU AUTHORIZATION）。**

- R4 薄包装与命令行/双 ID 接线在**静态源码层面**已基本成型（未新增核心 CLI flag、未修改 root 核心文件、保留旧 R1 默认、已接入 R3 workcopy 与 `config_and_gate_r3.py`），**但当前不具备签收与放行条件**，存在两项直接阻断项：
  1. **阻断项 1（完整 CPU 入口测试无最终结果）**：Coder 超时退出，[verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py) 预定输出目录 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r4/` **不存在**，`b1_r4_entry_cpu_summary.json` **未落盘**，无任何完整退出状态或汇总 JSON 证明正反例 CLI、guard/watchdog 组回收及完整 CPU 端到端评测通过。
  2. **阻断项 2（R3 补审要求的评测门必存在/guard 终态加固未闭合）**：[oxf_full_b1_r3_review.md](oxf_full_b1_r3_review.md) 与 [oxf_full_b1_r3_review.md](oxf_full_b1_r3_review.md) 明确要求在 R4 放行前补齐 `release_plan.json` 与 `guard_status.json` 的**必须存在**校验及 `guard_status.watermark.status` 合法性检查；当前 [r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 仍未闭合该项检查（仍对缺失 `guard_status.json` / `release_plan.json` 静默放行，且允许 `guard_status.exit_code is None` 与 `state != 'child_exit'`）。
- 依据 [oxf_full_b1_r4_prereg.md](oxf_full_b1_r4_prereg.md)，前门未全部完成且未获正式独立签收前，**严禁进入任何宿主 ROS/CUDA 阶段**。

---

## 2. 逐项核查结果

### 2.1 实际命令与 TB-1 / B1 合同核查
1. **薄适配入口结构**：
   - [prepare_b1_r4.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r4.py) 转发 `prepare_b1_r1.main(['--r4', *sys.argv[1:]])`。
   - [train_b1_r4.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r4.sh) 转发 `exec bash "$HERE/train_b1_r1.sh" --r4 "$@"`。
   - [eval_b1_r4.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r4.sh) 转发 `exec bash "$HERE/eval_b1_r1.sh" --r4 "$@"`。
   - 未另造训练命令或第二套 guard，符合 [oxf_full_b1_r4_landing.md](../arch/oxf_full_b1_r4_landing.md) 最小入口要求。
2. **训练命令参数（[train_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)）**：
   - 执行主体指向 `"$WORKCOPY/train_slam.py"`（R4 模式下由 [build_b1_r3_workcopy.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py) 装配，`PYTHONPATH="$WORKCOPY:..."` 且 `cd "$WORKCOPY"`）。
   - 保留固定合同参数：`--calib_yaml .../pinhole_oxford_320x240.yaml`、`--pose_chain imu_fastlivo`、`--oxf_gate_source_continuity`、`--seed 1`、`--window_size 32`、`--opacity_reset_value 0.1`、`--test_iterations 999999999`、`--train_accept_min_interval_sec 1.4285714286`、`--provider_new_frame_priority_n 1`、`--aux_depth_unknown_policy skip`、`--lockfree_dedup`、`--b8_unlock_lockfree_r4`、`--b8_light_r4_audit`、`--densification_interval 280`、`--opacity_reset_interval 4800`、`--size_prune_from_iter 4800`、`--history_replay_enabled --history_replay_probability 0.3 --history_replay_capacity 32`、`--gs_a3_scale_clamp`、`--gs_a5_latest_enabled --gs_a5_latest_max 4`、`--gs_a6_arm Q_clean`、`--tmr_stop_gate --tmr_stop_margin_sec 0.5`、`--tmr_submit_ledger`。
   - 训练中的 `--eval_skip_lpips`（L218）仅作用于已禁用的在线 `--test_iterations 999999999`；独立评测链路 [eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh) 与 [eval_b1_r4.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r4.sh) **均不含 `--skip-lpips`**，独立评测会正常计算 LPIPS。
   - **重要核实（[b1_r4_entry.json](../../cross_dataset/oxford_spires/oxf_full_b1/b1_r4_entry.json)）**：该 JSON 记录了 `run_id="20261122T_oxf_full_b1_r4"`、`source_bag_run_id="20261119T_oxf_ram_fix"`、`480.0 / 419.0 / 360.0 / 0.5 / 1.0 / 180.0` 及 `lpips_enabled_in_eval=true`，与代码常量一致，但**仅作声明式清单**（仅被测试脚本读取，`prepare_b1_r1.py` / `train_b1_r1.sh` / `eval_b1_r1.sh` / `r4_entry_gate.py` 均未在运行时加载该 JSON）。
3. **只读核实基线未污染**：
   - `python3 research/tools/code_metrics.py` 实测：`train_slam.py` `7339` 行 / `training` `3109` 行 / `flags=241`，`scene/__init__.py` `2201` / `404`，`ros_bridge.py` `1319`，`replay_bridge.py` `967`，`scripts` `379`，`utils` `40`。`git diff --stat` 显示 root 四个核心文件修改为空。
   - `python3 cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --check` 与 `build_b1_workcopy.py --check` 均输出 `consistent`（exit 0）；所有相关 `.py`/`.sh` 经 `py_compile` 与 `bash -n` 校验均返回 `SYNTAX_OK`。

### 2.2 `prepare_b1_r1.py` 与入口脚本的新旧默认对比
| 维度 | 旧默认（无 `--r4`） | R4 opt-in（`--r4` 或 `*_r4` 包装） | 核实位置 |
|---|---|---|---|
| `run_id` | `'20261119T_oxf_full_b1_r1'` | `'20261122T_oxf_full_b1_r4'` | [prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[train_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)、[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh) |
| `source_bag_run_id` | `None`（不写入 `release_plan.json`） | `'20261119T_oxf_ram_fix'` | [prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) |
| Workcopy Builder | `oxf_full_b1/build_b1_workcopy.py` | `oxf_full_b1_r3/build_b1_r3_workcopy.py` | [prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py) |
| 配置构造与校验 | 内联写入 `APPROVED_FOR_OXF_FULL_B1_R1`；无 `source_bag_run_id` | `r4_entry_gate.build_and_validate_r4_configs` → `config_and_gate_r3`（含 `inspect_replay_identity`） | [prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py) |
| 已有目录策略 | 仅检查执行产物不存在，允许已有且一致的 `workcopy` | **任何已存在 `run_dir` 或 `workcopy` 均拒绝**（未写前即先做配置 fail-closed 校验） | [prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[prepare_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py) |
| 评测前门 | 仅查 `LEAK_STOP_ABORT.json`、watchdog、非空 `r4/events.jsonl`、`terminal_checkpoint` 目录 | 调 `r4_entry_gate.py check-eval`（且 `eval_b1_r1.sh` 对检测到 `source_bag_run_id` 或 `APPROVED_FOR_OXF_FULL_B1_R3` 的运行也会自动启用 R4 门禁） | [eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)、[eval_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py) |

结论：旧 R1 默认路径与语义保持向后兼容，R4 为显式 `--r4` opt-in。

### 2.3 双 ID 分离与拒绝逻辑核查
1. **身份分离链条**：
   - `r4_entry_gate.build_and_validate_r4_configs`（[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)）先以 `_reject_reserved_r4_run_id` 拒绝空/首尾空白 `run_id`、保留的旧 ID `'20261119T_oxf_full_b1_r1'` 及 `run_id == source_bag_run_id`，再调用 `config_and_gate_r3.build_b1_r3_configs` 分别写入：
     - `release_plan['run_id'] = run_id`、`release_plan['source_bag_run_id'] = source_bag_run_id`
     - `r3_manifest['run_id'] = run_id`、`r3_manifest['mapping']['bag_run_id'] = source_bag_run_id`
   - 启动命令（[train_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)）将 `--frame_lifecycle_run_id` 与 `--frame_identity_probe_run_id` 绑定到新 `RUN_ID`；R3 workcopy 内 [train_slam.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/train_slam.py)（由 [build_b1_r3_workcopy.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py) 注入）将 `release_plan.run_id` 传给 `CausalReplayBridge.run_id`（写入 `ready_runtime.json`），而将 `resolve_release_plan_source_bag_run_id(_release_plan, r3_probe)` 解析结果传给 `source_bag_run_id`（写入 `_provenance()['bag_run_id']`）。
   - `prepare_b1_r1.py` 仅校验配置与装配 workcopy，**不写** `ready_runtime.json`。
2. **次要边界瑕疵（建议收紧，不单独构成本轮设计失配但应一并修补）**：
   - **默认 `expected_source_bag_run_id` 可被 CLI `--source-bag-run-id` 覆盖**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)、[L173](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)、[L261](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 将入参 `source_bag_run_id` 原样传作 `expected_source_bag_run_id`。针对真实 FIX 目录时，`inspect_replay_identity` 仍会因 `parent_run_name == '20261119T_oxf_ram_fix'` 而拒绝错误 `--source-bag-run-id`；但如果调用方同时把 `--replay-dir` 指向另一目录且匹配同名父目录，`r4_entry_gate.py` 就不会拦截非冻结来源。建议直接固定 `expected_source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID`。
   - **`--rp-cand` 内 `replay_dir` 被静默覆盖**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 在 `str(replay_dir) != str(rp_in.get('replay_dir'))` 时覆写 `rp_in['replay_dir'] = str(replay_dir)`。当 `--replay-dir` 缺省（指向 FIX）而传入了含错误 `replay_dir`（如 `global8`）的 `--rp-cand` 时，该不匹配会被静默覆写而非拒绝。建议在 `rp_cand` 已显式指定不同 `replay_dir` 时直接报错。

### 2.4 入口门与 Guard 核查（含阻断缺陷定位）
1. **训练前门（`check-train`）与训练 Guard**：
   - [train_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh) 在触摸 ROS master/CUDA 之前依次检查：workcopy 关键文件存在性、FIX `replay/manifest.jsonl` 与 `official_cam0_split.json` 存在性、新鲜单次运行禁区文件不存在（若存在则 `exit 3`）、R4 模式下调用 `r4_entry_gate.py check-train`（校验 R3 workcopy 含 `resolve_release_plan_source_bag_run_id` 与 `source_bag_run_id` 参数、验证 `release_plan.json` / `r3_manifest.json` 含 `expected_r3_wall_budget_sec == 419.0` 与磁盘 FIX replay 一致）、禁止 active `rosbag play`（`exit 4`）且要求 ROS master 可达。
   - 进程包装链：`oxford_guard.py`（`--ready-path "$GOV/ready_runtime.json" --hard-sec 480 --work-sec 419 --startup-sec 0 --grace-sec 5 --watermark-path "$RUN/model/tmr_r3/terminal/manifest.json"`）→ `b1_leak_watchdog.py`（`--poll-sec 0.10`，监控 `frame_identity_probe.jsonl`、`r4/events.sqlite3`、`frame_lifecycle_events.csv`、`gs_a5_observations.csv`、`gs_a6_observations.csv`，命中泄漏写 `LEAK_STOP_ABORT.json` 并 `exit 86`）→ `workcopy/train_slam.py`。
   - 核对 [oxford_guard.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_guard.py)：`work_sec=419` 仅作 telemetry 记录不触发外部 `TERM/KILL`，唯一硬限为 `launch + 480s`（含 `REAP_RESERVE_SEC = 0.2`），组回收按整个私有 PGID 执行。
2. **评测前门（`check-eval`）与评测 Guard —— 存在直接阻断缺陷**：
   - 正向结构：[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh) 在 `mkdir -p "$EVAL_OUT"` 与启动 `oxford_guard.py`（`--ready-path "" --hard-sec 180 --work-sec 0 --startup-sec 0 --grace-sec 5`）**之前**执行 `LEAK_STOP_ABORT.json` 阻断（`exit 86`）、防覆盖阻断（`exit 3`）及 `r4_entry_gate.py check-eval`；[eval_b1_r1.py](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py) 在 `--r4` 模式下同样先于 `out_dir.mkdir` 调用 `check_train_run_ready_for_eval_r4`。
   - **阻断级未闭合缺陷（对照 [oxf_full_b1_r3_review.md](oxf_full_b1_r3_review.md) 与 [r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)）**：
     1. **`guard_status.json` 仍非必存在**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 与 [config_and_gate_r3.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py) 均为 `if guard_path.is_file():`——若 `guard_status.json` 缺失，两处校验均会**静默跳过**，不会拒绝评测。
     2. **`release_plan.json` 仍非必存在**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 未校验 `governance/release_plan.json` 存在性；[config_and_gate_r3.py](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py) 若文件缺失则置 `rp = {}`，导致 `ready_runtime.json` 的 `run_id` 与 `source_bag_run_id` 交叉校验（L309–L312）被绕过。
     3. **`guard_status.watermark.status` 未校验**：R3 补审明确要求核验 `guard_status.watermark.status` 合法性（如应为 `'ok'`），当前 [r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 未读取或校验 `watermark`。
     4. **`guard_status` 终态与 `exit_code is None` 放行漏洞**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 仅拦截 `state == 'terminated'` 及 `exit_code not in (0, None)`。结合 [oxford_guard.py](../../output/cross_dataset/oxford_spires/integration/tools/oxford_guard.py) 可知，guard 在 READY 瞬间即写 `state == 'ready', exit_code == None`；若 guard 被外部强杀或训练尚未退出，该校验会允许 `state == 'ready'` 且 `exit_code is None` 通过，而非要求 `state == 'child_exit'`、`exit_code == 0` 及 `group_reaped is True`。
   - **关于 `run_end` 适配（[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)）**：真实 `FlowLedger.close()`（[tmr_flow.py](../../output/cross_dataset/oxford_spires/integration/source/repo/utils/tmr_flow.py)）与 [oxford_eval_prepare.py](../../cross_dataset/oxford_spires/oxford_eval_prepare.py) 写入并核验 `stage == 'run_end'`，而 R3 门仅认 `'flow_closed'`。`r4_entry_gate.py` 仅在 `_has_real_r4_run_end` 为真时从 `reasons` 移除 `'r4_events_not_closed'`，不会豁免任何其他失败原因，该适配单项本身合理（但 `_has_real_r4_run_end` 忽略坏行且未交叉核对 `r4/integrity_service.json`）。

### 2.5 现有落盘证据与 Coder 超时现状（如实记录）
1. **完整 CPU 验证无最终结果**：
   - 目录 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r4/` **不存在**，`b1_r4_entry_cpu_summary.json` **未生成**。
   - 本次审阅前段（`00:37–00:38 UTC`）曾观察到超时 Coder 留下的临时目录 `/tmp/oxf_b1_r4_entry_cpu_ayh2k1gg`，其中 `r4_synthetic_complete_run/eval_b1/eval_console.log`（`00:35`）仅记录至 `[b1-grad-roster] ... closed=True ... unique=150`、`[fit]` `references_360s.json`/`references_140s.json` 及 `[eval] done n=128 elapsed=34.426s`，而 **`eval_guard_status.json`、`b1_eval_summary.json`、`geometry_360s/`、`geometry_140s/` 均未生成**，随后该临时目录在 `00:38` 清理消失。
   - 因此，[verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py) 中全部 `R4-0` 至 `R4-4` 项（含新/旧默认 CLI、负例拒绝、实机 `oxford_guard` 组回收与 1.2s 硬杀、R3 workcopy FIX 实放行、以及 `eval_b1_r4.sh` 完整几何收尾与汇总）**均不能记为通过**。
2. **宿主目录与历史证据保护**：
   - 新运行目录 `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4` **不存在**（未占用、0 CUDA 启动）。
   - 失败基准 [20261119T_oxf_full_b1_r1](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/) 完整保留（[guard_status.json](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/governance/guard_status.json)：`elapsed_sec=315.487717`、`exit_code=0`、`ready_wall_sec=null`、`watermark.status="missing"`；[leak_watchdog_status.json](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/governance/leak_watchdog_status.json)：`clean/0`；[events.jsonl](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/model/tmr_r3/events.jsonl)：`measurement_stopped`）。

---

## 3. 解除阻断的最小前置条件

在重新提交独立审查并申请批准条件性 `480 + 180 s` 宿主 GPU 运行前，须先完成：
1. **修补 [r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)**（并同步在 [verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py) 中增加对应负例）：
   - `check_train_run_ready_for_eval_r4` 强制要求 `governance/release_plan.json` 与 `governance/guard_status.json` **必须存在**；要求 `guard_status.state == 'child_exit'`、`exit_code == 0`、`group_reaped is True` 及 `watermark.status == 'ok'`。
   - 建议同步固定 R4 默认校验中的 `expected_source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID`，并拒绝 `--rp-cand` 中与 `--replay-dir` 不一致的 `replay_dir`（禁止静默覆写）。
2. **完成并落盘纯 CPU 全套测试**：
   - 运行完备的 [verify_b1_r4_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r4_entry_cpu.py)，交付可追溯的 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r4/b1_r4_entry_cpu_summary.json`（确认 `torch_cuda_initialized=false`、`failed_checks=[]`、`live_r4_run_dir_exists=false` 及完整 E2E 结果）。
3. **复审与验收**：由 Architect 与独立 Reviewer 基于修补后代码和完整落盘 CPU 汇总完成签收后，方可按 [oxf_full_b1_r4_prereg.md](oxf_full_b1_r4_prereg.md) 授权条件性宿主运行。
