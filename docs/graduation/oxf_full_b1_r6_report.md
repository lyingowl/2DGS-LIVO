# OXF-FULL-B1-R5 / R6 — 轻量 CPU 入口闭合与验证报告

2026-11-22 UTC · 角色：Coder · 模式：纯 CPU（`CUDA_VISIBLE_DEVICES=''`、`OMP_NUM_THREADS=2`、`MKL_NUM_THREADS=2`；0 ROS、0 CUDA、未触动 live run 目录、未提交）。

依据：[oxf_full_b1_r5_prereg.md](oxf_full_b1_r5_prereg.md) · [oxf_full_b1_r5_landing.md](../arch/oxf_full_b1_r5_landing.md) · [oxf_full_b1_r4_review.md](oxf_full_b1_r4_review.md)

---

## 1. 结论与门禁闭合状态

- **结论**：`CPU_ENTRY_CLOSED`（`78/78` 项轻量 CPU 检查全部通过，`failed_checks=[]`，总耗时 `80.744 s`）。
- **持久 JSON**：[b1_r5_entry_cpu_summary.json](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r5/b1_r5_entry_cpu_summary.json)（`schema: oxf-b1-r5-entry-cpu-summary-v1`，`torch_cuda_initialized=false`，`live_r4_run_dir_exists=false`）。
- **实时目录保护**：新目录 `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4` 未创建；失败基准 [20261119T_oxf_full_b1_r1](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/) 只读保留。

---

## 2. 本轮改动（R5 门禁闭合 + R6 稀疏深度 fixture 定点修复）

1. **[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)**（评测前与训练前门禁闭合，未修改只读 R3 参考）：
   - `check_train_run_ready_for_eval_r4` 强制要求 `governance/release_plan.json`、`governance/r3_manifest.json`、`governance/guard_status.json`、`model/tmr_r3/terminal/manifest.json`、`terminal_checkpoint/*.pth` 与闭环 `r4/events.jsonl` 均存在且结构合法：
     - 调用 `config_and_gate_r3.validate_b1_r3_configs` 校验 `release_plan.json` / `r3_manifest.json`、固定 `expected_source_bag_run_id='20261119T_oxf_ram_fix'`、`run_id != source_bag_run_id`、`run_id != '20261119T_oxf_full_b1_r1'` 及磁盘 FIX replay 一致性；
     - 核验 `guard_status.json` 为 `oxford-guard-status-v2`、`state == 'child_exit'`、`exit_code == 0`（拒绝 `None`/非零）、`termination_reason is None`、`group_reaped is True`、有限正值 `ready_wall_sec`，以及 `watermark.status == 'ok'` 且路径与数值与当前运行 `model/tmr_r3/terminal/manifest.json`（`tmr-terminal-v1`、`deadline_known=True`、`deadline_reached=True`）一致；
     - 结构化校验 `r4/events.jsonl`（接受真实 `FlowLedger.close()` 的 `stage == 'run_end'` 或 `'flow_closed'`，拒绝任意损坏 JSON 行并校对 `r4/integrity_service.json`），并作为补充交叉检查核对上游 `config_and_gate_r3.check_train_run_ready_for_eval`；
     - 对 `terminal_checkpoint/*.pth` 执行 CPU `torch.load(..., map_location='cpu')` 校验（核实单文件、非空及 `(model_args, iteration)` 二元组结构；注：完整 `GaussianModel.restore()` 仍属 GPU 运行期）；
   - `build_and_validate_r4_configs` 与 `validate_existing_r4_run_configs` 锁定 `expected_source_bag_run_id='20261119T_oxf_ram_fix'`，并拒绝 `release_plan_candidate.replay_dir` / `r3_manifest_candidate.identity_split_manifest` 不一致（取消静默覆写）。
2. **[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)**：仅新增可选环境变量 `B1_TLS_360` / `B1_TLS_140` 透传给 `eval_b1_r1.py`（未设置时保持宿主完整默认 TLS 与无 `--skip-lpips` 合同不变）。
3. **[verify_b1_r5_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r5_entry_cpu.py)**（R6 定点修复：稀疏深度/alpha fixture）：
   - 将仅限于 fixture 子进程（`B1_EVAL_RUN_SCRIPT`）的 `_stub_render` 由全图 `2.88M` 点改为 stride-2 对齐稀疏有效深度/alpha（`depth[:, ::20, ::20] = 5.0`、`alpha[:, ::20, ::20] = 0.9`，每相机 `192` 点，150 相机共 `28,800` 点），并将 test-only `LPIPS` 桩严格限定在该 fixture 子进程内；宿主 `lpipsPyTorch` 与脚本完整保留。
   - 端到端使用从真实资产下采样的轻量 TLS（360s `32,675` 点、140s `28,719` 点）配合真实 360s/140s ROI 轨迹参考。

---

## 3. 轻量 CPU 实测结果（`78/78` 通过）

执行命令：
```bash
CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 /home/zcyf/anaconda3/envs/gs_env/bin/python -B cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r5_entry_cpu.py
```

- **正例端到端（`eval_b1_r4.sh` → `oxford_guard.py --hard-sec 180` → `eval_b1_r1.py --r4`）**：
  - `eval_e2e_wall_sec = 9.563 s`；`eval_guard_status.json`：`schema='oxford-guard-status-v2'`、`state='child_exit'`、`exit_code=0`、`group_reaped=True`、`hard_sec=180.0`、`work_sec=0.0`、`post_hard_overrun_sec=0.0`。
  - 官方 NVS：`n_frames=128`（`in=23`、`out=105`）；梯度名册：`unique_gradient_cameras=150`、`admitted_export_count=150`；双 ROI 均独立产出 `measured`：`geometry_360s_full_window`（`verified_cameras=150`）与 `geometry_140s_frozen_historical`（`verified_cameras=150`）。
  - 合成训练 run 目录由真实 `FlowLedger.close()`、真实 `torch.save`、真实 `tmr-terminal-v1` 及真实 `oxford_guard.py` + `b1_leak_watchdog.py` 生成。
- **反例与回收实测（均经真实 CLI / shell 验证）**：
  - `prepare_b1_r1.py --r4`：已存在目录、保留 R1 ID、混用 `source_bag_run_id`、首尾空白 `run_id`、非 FIX `source_bag_run_id`（含同名伪父目录）、`global8` replay、`rp_cand.replay_dir` 不一致、`r3_cand.identity_split_manifest` 不一致、空 `mapping`、缺 `replay_dir` 均在写目录前拒绝。
  - `train_b1_r4.sh` / `train_b1_r1.sh --r4`：不可达 ROS master、非 R3 workcopy、已有 `ready_runtime.json`（exit 3）、松弛 `bag_run_id`、陈旧 160 预算、`--source-bag-run-id` 覆写均被拒绝；实机 `oxford_guard` 480/419 正常退出与后代回收、1.2s 硬杀忽略 `SIGTERM` 子孙组（exit 124、`group_reaped=True`）及 `b1_leak_watchdog` 命中 held-out 止损（exit 86、`LEAK_STOP_ABORT.json`、`group_reaped=True`）均通过。
  - `eval_b1_r4.sh` 评测前门反例：真实失败 `20261119T_oxf_full_b1_r1` 拒绝；以及 **21 项单因素反例**（缺 `release_plan.json` / `guard_status.json` / `r3_manifest.json` / `ready_runtime.json` / `terminal/manifest.json` / `.pth`，`guard` `state='ready', exit_code=None`、`terminated`、`group_reaped=False`、`watermark.status='missing'`、watermark 数值不匹配，错误 `source_bag_run_id` / `global8` replay，`bootstrap_timeout=True`、`ready_run_id` 不匹配，`r3_measurement_stopped`、`r3_stop_status='stopped: ...'`、非 torch 字节 `.pth`、未闭合 `r4/events.jsonl`、含 `run_end` 但有损坏 JSON 行的 `r4/events.jsonl`、`LEAK_STOP_ABORT.json` exit 86）均在 guard/eval 子进程启动前拒绝。
  - 评测路径 `oxford_guard.py`（`--ready-path "" --hard-sec 8.0`）硬杀挂起 `eval_b1_r1.py --r4` 及其忽略 `SIGTERM` 的孙进程：`exit_code=124`、`state='terminated'`、`group_reaped=True`、`post_hard_overrun_sec=0.0`，孙进程已死亡。
  - 旧默认 R1 兼容：`prepare_b1_r1.py`、`train_b1_r1.sh`、`eval_b1_r1.sh`（无 `--r4`）保持原有 R1 默认配置与门禁行为。

---

## 4. LPIPS、代码健康与真实 GPU 边界

- **LPIPS 说明（不声称消失日志或 GPU 性能）**：
  - 本次 R6 轻量 fixture 子进程对 `lpipsPyTorch.modules.lpips` 使用了 test-only 桩（固定输出 `0.1234`），仅用于在不跑重型 128 图 CPU 前向的前提下验证完整入口链条；宿主 `lpipsPyTorch` 与 `eval_b1_r1.sh` / `eval_b1_r4.sh`（不含 `--skip-lpips`）保持完整。
  - 真实 CPU `LPIPS('vgg')` 本地缓存前向分项仅引用持久 R2 证据：[oxf_full_b1_r2_report.md](oxf_full_b1_r2_report.md) 与 [oxf_full_b1_r2_review.md](oxf_full_b1_r2_review.md)（`verify_b1_r2_b_fixups.py` F1，`36/36 exit 0`，约 `5 s`：核验本地 `~/.cache/torch/hub/checkpoints/{vgg16-397923af.pth,vgg.pth}` 在断网下完成 CPU 前向及空缓存诚实报错）。
- **代码健康（`python research/tools/code_metrics.py`）**：
  - `train_slam.py` `7339` 行 / `training` `3109` 行 / `flags=241`，`scene/__init__.py` `2201` / `404`，`ros_bridge.py` `1319`，`replay_bridge.py` `967`，`scripts` `379`，`utils` `40`（root 核心文件无修改）。
  - `build_b1_r3_workcopy.py --check` 与 `build_b1_workcopy.py --check` 均输出 `consistent`。
- **尚未覆盖边界（留待过门后已批运行期）**：真实 GPU CUDA 渲染、`LPIPS('vgg')` + 全量 32.6M 点 TLS 在 `180 s` 硬限内的真实耗时、真实 ROS master 通信及 480/419 s 实机训练。当前未触发任何 ROS/GPU 运行，后续须由 Architect 与独立 Neon 审查签收后，再按用户节点决定是否放行首次宿主 GPU。
