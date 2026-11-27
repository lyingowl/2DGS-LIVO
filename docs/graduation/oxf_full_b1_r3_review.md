# OXF-FULL-B1-R3 · 独立只读补审意见

- **审查范围（只读）**：核对 [`oxf_full_b1_r3_report.md`](oxf_full_b1_r3_report.md)、[`oxf_full_b1_r3_checkpoint.md`](../arch/oxf_full_b1_r3_checkpoint.md)、[`oxf_full_b1_r3_prereg.md`](oxf_full_b1_r3_prereg.md)、[`oxf_full_b1_r3_landing.md`](../arch/oxf_full_b1_r3_landing.md)、实际 R3 工件（[`build_b1_r3_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py)、[`config_and_gate_r3.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py)、[`verify_b1_r3_cpu.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/verify_b1_r3_cpu.py)、[`oxf_b1_r3_workcopy.patch`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/oxf_b1_r3_workcopy.patch)、[`workcopy/`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/utils/causal_replay.py)）、机读账本 [`b1_r3_cpu_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r3/b1_r3_cpu_summary.json)、失败运行 [`20261119T_oxf_full_b1_r1`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/)、历史对照 [`20261117T_oxf_entry_compensation1`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/) 以及现有宿主入口 [`oxf_full_b1/`](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)。未运行实验、未编辑文件、未重跑测试。

---

## 1. 正式审查结论

1. **R3 CPU 身份接口修复与门禁逻辑：有条件签收（CPU-FIX PASS）**
   - 独立 R3 工作副本已完成“训练运行身份 `run_id` 与冻结采集来源身份 `source_bag_run_id` 分离”，未放宽 `BoundaryLedger` 校验、未将 `unknown` 视作 `train`、未把 FIX ID 填入训练 `run_id`、未新增 CLI flag，且 `train_slam.py` / `training()` 维持 `0` 净增行。
   - 深度绑定告警已只读核实与历史基线 `20261117T_oxf_entry_compensation1` 行为一致，未静默改变模态。
2. **宿主启动与评测放行：明确阻断（NOT LAUNCH-READY / NO GPU AUTHORIZATION）**
   - **阻断原因 1（实际宿主入口未接线）**：现有宿主编排 [`prepare_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[`train_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)、[`eval_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)、[`eval_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py) **完全未接入** R3 builder 与 `config_and_gate_r3.py`，仍硬编码指向失败的 `20261119T_oxf_full_b1_r1`、旧 `build_b1_workcopy.py` 与缺失 `READY`/checkpoint 门禁的旧检查。
   - **阻断原因 2（CPU 替身外推边界）**：`verify_b1_r3_cpu.py` 的 `51/51` 检查均为纯 CPU 替身结果，**不能**证明 GPU CUDA 内存/锁、ROS master 实时通信或 419 s / 480 s 墙钟；且本轮签收**不授权**任何 GPU 训练。

---

## 2. 实际代码与配置门禁核查

### 2.1 R3 工作副本最小改动（已核实）
- [`workcopy/utils/causal_replay.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/utils/causal_replay.py)（总 `568` 行，对比 `integration/source/repo` `532` 行，实增 `36` 行）：
  - 新增 `resolve_release_plan_source_bag_run_id(release_plan, r3_probe=None)`：当 `release_plan` 缺失 `'source_bag_run_id'` 键时返回 `None` 保持旧兼容；一旦显式存在该键，对非字符串、空串、前后空白或 `None` 均抛出 `CausalReplayError`（fail-closed，不会回退到 `run_id` 或传 `None` 绕过 `tmr_boundary.py:242`）；当 `r3_probe` 存在时强制校验 `r3_probe.ledger.bag_run_id` 非空且与之一致。
  - `CausalReplayBridge.__init__` 新增 `source_bag_run_id=None`：省略时 `self.source_bag_run_id = self.run_id or None`（兼容旧调用），显式传非法/空白串时抛 `CausalReplayError`；`_provenance()` 第 `261` 行仅写入 `'bag_run_id': self.source_bag_run_id`，而 `mark_ready()` 第 `508` 行继续写入 `'run_id': self.run_id`。
- [`workcopy/train_slam.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/train_slam.py)（`8253` 行，与 `oxf_full_b1/workcopy/train_slam.py` 行数完全一致，`0` 净增行，`0` 新 CLI flag）：
  - 在既有 import 行增加 `resolve_release_plan_source_bag_run_id`，向 `CausalReplayBridge` 传入 `source_bag_run_id=resolve_release_plan_source_bag_run_id(_release_plan, r3_probe)`，保持 `run_id` 不变。
- **报告细节勘误（非阻断）**：[`oxf_full_b1_r3_report.md`](oxf_full_b1_r3_report.md) 称补丁大小为 `23,083 bytes`，磁盘实际 [`oxf_b1_r3_workcopy.patch`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/oxf_b1_r3_workcopy.patch) 为 `23,523 bytes`（`461` 行）；[`b1_r3_cpu_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r3/b1_r3_cpu_summary.json) 中 `s0.workcopy_patch_consistent` 通过时间戳晚于补丁落盘时间。

### 2.2 [`config_and_gate_r3.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/config_and_gate_r3.py) 核查（`387` 行）
- `build_b1_r3_configs`（L90–141）：强制 `run_id` 与 `source_bag_run_id` 非空且 `run_id != source_bag_run_id`；分别写入 `rp['source_bag_run_id']` 与 `r3['mapping']['bag_run_id']`，保持 `rp['run_id'] == r3['run_id'] == run_id`，并固定 `480.0 / 419.0 / 360.0 / 1.0` 合同参数及 `first_remaining_progress_sec=None`。
- `validate_b1_r3_configs`（L144–256）：严格拒收 `DRAFT`/`UNAPPROVED`、缺或空 `source_bag_run_id`、`source_bag_run_id != expected_source_bag_run_id`（默认 `'20261119T_oxf_ram_fix'`）、`run_id == source_bag_run_id`、`r3.mapping.bag_run_id` 为 `None`/空/不一致、陈旧预算值 `{140.0, 160.0, 170.0}`，并调用 `inspect_replay_identity` 核对磁盘 `manifest.jsonl`（父目录名、`bridge_status.json` 指向、事件数与 `source_first` 一致性）。
- `check_train_run_ready_for_eval`（L259–387）：不以 `exit_code == 0` 放行评测，要求无 `LEAK_STOP_ABORT.json`、`leak_watchdog_status.json` 为 `clean` 且 `leaks_detected == 0`、有效 `ready_runtime.json`（`state == 'runtime-ready'`、`bootstrap_timeout is False`、`prefix_released_events >= 2`、非空 `run_id` 且不与 `source_bag_run_id` 混同）、若存在 `guard_status.json` 则 `ready_wall_sec` 非空、非空 `tmr_r3/events.jsonl` 且无 `measurement_stopped`、`tmr_r3/manifest.json` 无 `insufficient*`/`diagnostic_stop*`、存在 `tmr_r3/terminal/manifest.json`、非空 `terminal_checkpoint/*.pth`、以及 `r4/events.jsonl` 含 `stage == 'flow_closed'`。
- **R4 接线前须加固的两处边界（供下一轮编排修复，不阻断 R3 CPU 签收）**：
  1. `check_train_run_ready_for_eval` 第 `291-292` 行与第 `316-323` 行对 `release_plan.json` 和 `guard_status.json` 采用“存在才校验”（`if ...is_file()`）；真实宿主评测门应要求两者**必须存在**（且 `guard_status.watermark.status` 合法），防止缺失治理文件时跳过 `run_id` 交叉校验或 guard 检查。
  2. `build_b1_r3_configs` 对 `run_id` 仅检查 `not run_id.strip()`，建议与 `validate_b1_r3_configs` 的 `src_bag_id` 一致增加首尾空白拒绝（`run_id != run_id.strip()`）。

---

## 3. CPU Fixture 正反例与深度告警核实

1. **R1 失败复现与账本对齐**：
   - 实查失败 run [`20261119T_oxf_full_b1_r1`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/governance/guard_status.json) 确为 `elapsed_sec=315.487717`、`exit_code=0`、`ready_wall_sec=null`、`watermark.status="missing"`；[`leak_watchdog_status.json`](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/governance/leak_watchdog_status.json) 为 `clean/0`；`tmr_r3/inputs.sqlite3` 仅 2 条记录（`cloud:cam0:1710256665.328850535` 与 `keyframe:cam0:1710256665.278851035`）均标记 `unknown / bag run id mismatch`；`r4/events.sqlite3` 第 7 条为 `cloud_outcome: unknown_provenance`；`tmr_r3/events.jsonl` 为 `measurement_stopped`（`insufficient: no valid point-cloud bootstrap before startup budget`）。
   - [`verify_b1_r3_cpu.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/verify_b1_r3_cpu.py) S2 在 CPU 真实复制上述 SQLite/状态；S5（L862–871）实证 `check_train_run_ready_for_eval` 会拒绝该 `exit_code=0` 目录。
2. **正反例门禁（[`b1_r3_cpu_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r3/b1_r3_cpu_summary.json)，`51/51` passed，`torch_cuda_initialized=false`）**：
   - S3 实测真实 10,468 事件 FIX replay（1×）首两事件 `recv_ts` 顺序为 `keyframe`（`1795055008.1252341`）→ `cloud`（`1795055008.1319637`）；分离 ID 下 `R3Probe` 与真实 `CameraProvider`/`PointCloudProvider` 均在 `mark_ready()` 前完成 bootstrap 与首帧入窗，写入 `ready_runtime.json`（保留训练 `run_id='20261119T_oxf_full_b1_r3'`，未混同 `20261119T_oxf_ram_fix`）。
   - S3 反例证明：仅队列排空但缺失点云初始化（`bootstrap_timeout=1`）或首相机为 held-out `test`（`has_cameras()=False`）均不会触发 READY；S4 证明错 `source_bag_run_id`、held-out `in`/`out`、`unknown` 均零泄漏（`train/test` 窗口、history、`a3_obs` 均 `0`）；S5 证明缺 READY、`bootstrap_timeout=True`、`measurement_stopped`、缺 `.pth`、未闭合 R4 单因素均被拒。
3. **深度边界只读对照**：
   - [`workcopy/scene/__init__.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/scene/__init__.py) 在 `self._bridge is not None` 时调用 `get_lidar_depth_with_metadata`；`CausalReplayBridge` 无此方法，异常被捕获为 `lidar_bind_error` 并置 `cam.lidar_depth = None`。
   - [`workcopy/train_slam.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/workcopy/train_slam.py) 中 `_aux_training_gate(..., policy='skip', ...)` 在 `cam.lidar_depth is None` 时返回 `action='use', status='no_aux_depth'`，继续 RGB 训练。
   - 核对原始日志：[`20261117T_oxf_entry_compensation1/train_console.log`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/train_console.log) 确实出现 `32` 次完全相同的绑定告警（B1-R1 出现 `1` 次），其 [`loss_log.csv`](../../output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/model/loss_log.csv) 含 `444` 条数据行（总 `445` 行含表头），前几行实查 `lidar_valid_pixels=0, lidar_depth_loss=0.0, aux_depth_policy=skip, aux_depth_other_skip_total=0`（全量 444 行一致由 S6 脚本断言记录）。该路径本轮未改。

---

## 4. 关键边界：CPU 替身 vs 实际宿主入口未接线

### 4.1 CPU 替身覆盖边界（不可外推至 GPU/真实宿主运行）
[`verify_b1_r3_cpu.py`](../../cross_dataset/oxford_spires/oxf_full_b1_r3/verify_b1_r3_cpu.py) 使用了明确标记的 CPU 替身与裁剪装配：
- `_install_cpu_stubs()` 注入 `rospy`、`plyfile`、`simple_knn._C` 桩，并将 `torch.Tensor.cuda` 替换为恒等函数（`CUDA_VISIBLE_DEVICES=""`、`torch_cuda_initialized=false`）。
- `_DummyGaussians` 替代真实 `GaussianModel`（不执行 `simple_knn.distCUDA2`、GPU tensor 分配、Adam/MaskedAdam 或 `diff_surfel_rasterization`）。
- `_start_pipeline()` 直接实例化 `CausalReplayBridge` + `R3Probe`（`pipe=None, background=None, evaluate=lambda *a, **k: []`）+ 双 Provider，**未经过** `train_slam.py:training()` 主循环、未启用真实运行时采用的 `lockfree_dedup=True` / `A6SourceFilter`（`--gs_a6_arm Q_clean`）/ `--tmr_stop_gate`；且 10,468 事件 1× 测试在 `READY` 后仅释放至第 4 条即停止，22 事件子集以 `speed=50.0` 排空。
- 因此，CPU 验证**只证明**“R3 身份分离、配置校验、Bridge→R3→Provider 准入交接与 READY/评测前门状态机逻辑正确”；**不证明**真实 CUDA 锁竞争、6 GiB 显存余量、ROS master 通信、419 s 工作窗口 / 480 s 硬限墙钟或终端画质/几何指标。

### 4.2 实际宿主入口未接线清单（直接阻断任何下一轮 GPU 执行）
现有 [`cross_dataset/oxford_spires/oxf_full_b1/`](../../cross_dataset/oxford_spires/oxf_full_b1/) 入口仍停留在 R1 状态，未接任何 R3 资产：
1. [`prepare_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)：硬编码 `RUN_ID = '20261119T_oxf_full_b1_r1'`；调用旧 [`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)（不含 R3 `source_bag_run_id` 修复）；生成的 `release_plan.json` 缺少 `source_bag_run_id` 且未调用 `config_and_gate_r3.build_b1_r3_configs` / `validate_b1_r3_configs`。
2. [`train_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)：硬编码旧目录 `20261119T_oxf_full_b1_r1` 及 `--frame_lifecycle_run_id` / `--frame_identity_probe_run_id`；内联校验仅核对 `APPROVED_FOR_OXF_FULL_B1_R1`，未校验 `source_bag_run_id`、`r3_manifest.mapping.bag_run_id`、磁盘 replay 身份与 R3 workcopy 一致性。
3. [`eval_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh) 与 [`eval_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py)：默认指向 `20261119T_oxf_full_b1_r1`，仅检查 `LEAK_STOP_ABORT.json`、`leak_watchdog_status.json`、非空 `r4/events.jsonl` 与 `terminal_checkpoint` 目录存在，**未调用** `config_and_gate_r3.check_train_run_ready_for_eval`（不拦缺 `ready_runtime.json`、缺 `guard_status.ready_wall_sec`、`r3_measurement_stopped`、缺 `.pth` 或未闭合 R4 的 `exit_code=0` 空跑）。

---

## 5. 放行条件（转入 R4 前置硬门）

在另行批准任何宿主 GPU 运行前，须先完成：
1. 新建或更新实际宿主入口（对应新鲜未占用 `run_id`，如 [`oxf_full_b1_r4_host_intake.md`](oxf_full_b1_r4_host_intake.md) 所述），使其明确调用 `build_b1_r3_workcopy.py`、`config_and_gate_r3.build_b1_r3_configs` / `validate_b1_r3_configs` 与 `check_train_run_ready_for_eval`（并补齐 `release_plan.json` / `guard_status.json` 必存在校验）。
2. 在零 CUDA 条件下对新真实入口完成前置检查、Architect 验收与独立审查签收，并由用户/Planner 另批单次 `480 + 180 s` 宿主预算。在此之前，禁止启动 GPU 训练或评测。
