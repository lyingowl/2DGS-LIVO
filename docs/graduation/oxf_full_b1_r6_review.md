Neon `gemini-4-neon-high`，MCP job `job_1795340126293_lwc0zh`，会话 `df577ec6-b267-4b6b-838b-94ff733c01a9`。

### 独立最终 Neon 审查与托管裁决 — `OXF-FULL-B1-R6`

**最终裁决：`PASS_CPU_ENTRY_ONLY`（接受 CPU 入口闭合；不构成宿主 GPU 放行）**  
**运行态停点：到达首次真实 GPU / ROS 关键审批停点，交由用户决策；未获用户明确批准前，严禁物化实时 run 目录、严禁启动 ROS、严禁触碰 GPU。**

---

### 1. 范围与合规核查（是否遵守“只改 fixture”、GPU 未动）

- **代码改动范围合规**：对照 [oxf_full_b1_r6_prereg.md](oxf_full_b1_r6_prereg.md)（mtime `01:29:19`），R6 窗口内仅修改测试脚本 [verify_b1_r5_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r5_entry_cpu.py)（mtime `01:32:36`），在子进程 fixture `_stub_render` 中将满图有效 depth/alpha 改为 stride-2 对齐稀疏采样（`depth[:, ::20, ::20] = 5.0`、`alpha[:, ::20, ::20] = 0.9`，每相机 192 点、150 相机共 28,800 点），并将 `gaussian_renderer` / `scene.gaussian_model` / `scene.cameras` / `lpipsPyTorch.modules.lpips` 替身严格隔离在该子进程内。
- **门禁与真实评测未在 R6 篡改**：[r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py)（`01:15:57`）、[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)（`01:10:42`）、`eval_b1_r1.py`（`00:25:27`）及 `oxford_eval_*.py`（Nov 19）在 R6 期间均未变动；root 四个核心文件零 diff；宿主 `lpipsPyTorch` 完整且启动脚本无 `--skip-lpips`。（注：因 R5 未留独立文件快照，按时间戳与 [oxf_full_b1_r6_checkpoint.md](../arch/oxf_full_b1_r6_checkpoint.md) 交叉核证；R5 已有门禁改动与 R6 定点修复已区分归属。）
- **零 GPU / 零 ROS / 零污染**：[b1_r5_entry_cpu_summary.json](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r5/b1_r5_entry_cpu_summary.json) 记录 `torch_cuda_initialized=false`、`live_r4_run_dir_exists=false`；磁盘核实 `output/cross_dataset/oxford_spires/runs/` 未创建 `20261122T_oxf_full_b1_r4`，失败基准 `20261119T_oxf_full_b1_r1` 原样保留，`ps` 无残留训练/评测/guard/ROS 进程。

---

### 2. CPU 入口闭合证据核验（为何可 CPU 接受）

尽管 MCP Coder 外层在 `430s` 超时未走完包装收尾，但脚本本身已完成并落盘完整可审计产物（[b1_r5_entry_cpu_summary.json](../../output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r5/b1_r5_entry_cpu_summary.json) 与 [oxf_full_b1_r6_report.md](oxf_full_b1_r6_report.md)）：
1. **全量通过**：`78/78` 通过、`failed_checks=[]`，总耗时 `80.744s`（≤8min 约束内）。
2. **真实入口 + 180s guard 实测**：经真实 `eval_b1_r4.sh → eval_b1_r1.sh --r4 → r4_entry_gate.py check-eval → oxford_guard.py --hard-sec 180 → eval_b1_r1.py --r4`，`eval_e2e_wall_sec=9.563s`，`eval_guard_status` 为 `oxford-guard-status-v2`、`state='child_exit'`、`exit_code=0`、`group_reaped=true`、`elapsed_sec=7.875s`、`post_hard_overrun_sec=0.0`。
3. **分母与双 ROI 完整保留**：官方 NVS `128` 帧（`in=23`、`out=105`），梯度名册 `unique_gradient_cameras=150` / `admitted_export_count=150`，双 ROI 均独立 `measured`（`geometry_360s_full_window` 与 `geometry_140s_frozen_historical` 各 `verified_cameras=150`）。
4. **Fail-closed 门禁与硬杀回收**：源码核验 [r4_entry_gate.py](../../cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py) 严格校验 `release_plan`/`r3_manifest`（锁定 FIX `20261119T_oxf_ram_fix`、非 R1/非 source `run_id`）、`guard_status`（`v2`/`child_exit`/`exit_code==0`/`group_reaped`/`watermark` 路径与数值一致）、`ready_runtime`、R3 未停机、`tmr-terminal-v1`、CPU `torch.load` 二元组及无损坏闭合 `r4/events.jsonl`；训练与评测 guard 强杀忽略 `SIGTERM` 孙进程（exit 124、`group_reaped=true`）及 held-out 止损（exit 86、`LEAK_STOP_ABORT.json`）均经真实 shell/CLI 验证。

---

### 3. 重大阻断与非阻断小项（必须如实留档）

- **重大阻断**：**无**（针对纯 CPU 入口闭合目标）。
- **非阻断小项（不需为此重跑 R6，但须明确登记）**：
  1. **单因素反例克隆未重绑 watermark 绝对路径**：[verify_b1_r5_entry_cpu.py](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r5_entry_cpu.py) 的 `_clone_valid` 直接复制 `valid_rd` 而未重写 `guard_status.json` 内 `watermark_path`/`watermark.path`，导致 19 项反例 stderr 附带 `guard_watermark_path_mismatch, guard_watermark_inner_path_mismatch`（正例与每项定向 `expected_token` 断言均实打实命中，门禁语义无误）。后续若再维护该测试，可在 `_clone_valid` 顺手重绑路径（可自动小修，当前非必需）。
  2. **外层 430s 超时与诊断目录名**：MCP Coder 外层超时事实须与持久 JSON（`80.744s`）分开登记；JSON 落盘在 `diagnostics/oxf_full_b1_r5/b1_r5_entry_cpu_summary.json`（因 R5 未写盘故未覆盖旧证据，但目录名沿用 `r5`），Doc 收口时应只读标注其为 R6 产出，无需重跑。
  3. **未来真机前防环境覆盖**：[eval_b1_r1.sh](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh) 支持 `B1_EVAL_RUN_SCRIPT` / `B1_TLS_360` / `B1_TLS_140` 覆盖，未来若获批跑真机评测，启动前必须确保三项环境变量为空（使用全量核准 TLS 与真实 `oxford_eval_run.py` + 真实 `LPIPS('vgg')`）。

---

### 4. GPU 关键停点交接（等待用户决策）

- **本轮证据边界**：纯 CPU 替身（稀疏深度、stub renderer、stub LPIPS `0.1234`、1/1000 下采样 TLS）**仅验证入口、门禁、分母与回收链路**，**不证明**真实 CUDA 渲染/训练、`GaussianModel.restore()` 恢复、全量 32.6M 点 TLS + 真实 `LPIPS('vgg')` 在 `180s` 内的实际耗时，或 480/419s 实机训练收敛。
- **下一步强制停点**：请用户确认是否批准进入首次真实宿主 GPU/ROS 执行窗口（含物化新鲜目录 `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4`、独立 `roscore`、单次 480/419s 实机训练与通过门禁后的 180s 实机评测）。**在用户明确批准前，保持完全冻结，不执行任何物化、ROS 或 GPU 操作。**

*(本次审查严格只读，未修改任何文件，未重跑测试，无后台进程残留。)*
