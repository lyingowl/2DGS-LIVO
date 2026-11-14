# GS-Q1-R 独立复核：单次 160 s 端点补齐失败（2026-10-30）

## 0. 返修关闭（2026-10-30，CPU/文档，定点）

**结论：失败记录可采信；CPU 接线修正关闭；正式质量证据仍未补齐，不判质量通过。** 未新增训练、ROS、GPU 探测或渲染，未回写原 failed attempt、原 prepared 包或旧 GS-Q1 数据。

用户口径已定：输入保持 GS-Q1 的 140 s 窗口，发布 **11190** 条；训练预算独立为 `ready+160 s`，停止裕量 0.5 s，即 `C=ready+159.5 s`。不扩全 bag。

| 复核项 | 结果 | 证据 |
|---|---|---|
| `revision1/fix.patch` 已在工作树 | 通过。6 个代码文件 blob 与补丁 post-image 一致 | 补丁基线/post-image 哈希比对 |
| 真实路径：writer→parse→attempt 覆盖→绑定 | 通过。`pf1_handshake.parse_args` 读取 target 140、offset 160；`write_run_plan` 覆盖 attempt plan 后 offset 仍为 160，target 仍为 140 | `revision1/cpu_contract_check.py` 在工作树重跑，ALL PASS，见 `revision1_cpu_contract_rerun.txt` |
| 真实绑定 D/C | 通过。`R3Probe`、`FlowLedger` 绑定 `D=ready+160.000000 s`；`StopGate` 绑定 `C=ready+159.500000 s` | 同上 |
| 旧无 offset 兼容 | 通过。无字段时 plan 形状不变，旧公式约 `ready+139.869257 s`；历史失败 plan 仍为 `159.869256735 s` | 同上 |
| 真实释放循环窗口 | 通过。用 `PrefixReplayHandshake` 与全 11718 条 `record_coverage` 模拟：target 140 发布 **11190**（末索引 11189，`window_stopped=true`）；target 160 发布 11718 | `release_loop_window_sim.txt`（假时钟，非 ROS） |
| 528 条对账 | 通过。11190 + 528 = 11718；窗外为 index 11190–11717，进度 140.009371–146.516043 s | `publish_window_count.txt`、上述模拟 |
| prepare 单臂/seed0/160 s | 通过。`run_ids=[ctl_s0]`，`targets=[140]`，`seeds=[0]`，`total_optimization_sec=160`，`input_window=11190` | `revision1/package/prepare.json`（已读取） |
| 报告“C 早 0.631”更正 | 通过。已改为 D/C 各早 `0.130743265 s` | `docs/stage6/gs_quality_service_q1_complete_report.md` |
| 无 ready 时的数值口径 | 通过。D/C 数值标注为配置推导，未经运行验证 | 同上报告 §1、§7 |
| 旧 GS-Q1 勘误 | 通过。缺 528 为窗外记录与错误期望，不是 140 s 窗口丢消息；原水位 138.137 s > consumed 131.110 s 的失败保持 | `docs/stage6/gs_quality_service_q1_report.md` 末尾“勘误” |
| 原 failed attempt 与 prepared 不回写 | 通过。`commands.json`、attempt `release_plan.json`、`runs/ctl_s0/release_plan.json`、`run_result.json` 哈希与记录一致 | `input_and_source_sha256.txt`；`online_run/package/prepare.json` 为本次新增核对项 |

**剩余阻塞（未变）：**

- 质量证据全部缺失：无 ready、无 checkpoint、无 40 图 PSNR/SSIM、无最差 5 图。五图初标不存在，不能评估可信度。
- 160 s 实际契约未实测，只有 CPU 绑定与模拟结果。
- CUDA 尚无恢复证据。上一轮只读 `nvidia-smi` 仍见同卡另一进程占用 1674 MiB（`dsh-tts-server.py`），该查询不能证明根因。本次关闭未再探测。
- 服务两项无分子、分母，不能复算。

**本次取代的旧表述：** §3.2 “需用户确认窗口”已按用户口径解决；§5 “未应用”已在工作树生效；§7 的 CPU 接线工作已完成，但仍不授权新运行。

**非阻塞残留：** `tm_kf_e_runner.dry_run` 仍按旧公式比较 `(target−first)/rate` 与默认 `DEADLINE_OFFSET_SEC`。目标为 140 时它得到 139.869257 并通过，但不校验显式 160 预算，因此不能作为预算门禁。本次运行路径不调用它。

---

审查对象：`plan.md` §12.8.36 的唯一运行 `attempt_20261030T014400Z`，以及 Coder 报告 `docs/stage6/gs_quality_service_q1_complete_report.md` 与任务 patch。仅审本轮增量，不重审旧 GS-Q1 通过项。未新增 ROS、GPU、bag 回放或训练；只做 CPU 复算、静态对比和只读 `nvidia-smi`。未改 `plan.md`、算法、参数、raw 与 Coder 报告。

## 1. 裁定

- **正式质量证据未补齐。** 没有 ready、没有 checkpoint、没有 40 图 PSNR/SSIM、没有最差 5 图。
- **质量与两项服务应记 N/A，不是 0，也不是通过。**
- **代码接线缺陷已由真实发布路径确认。** publisher 在 attempt 内覆盖了 release plan，丢失 `deadline_offset_sec=160`。即使 CUDA 正常，训练也会按 `ready+159.869257 s` 停止，而不是 `ready+160 s`。
- **Coder 报告有一处数值错误。** 停点偏差应为 `0.130743 s`，不是 `0.631 s`。
- **发现一个未在报告中说明的范围变化。** 目标从 140 s 改到 160 s 后，发布窗口从 11190 条扩为全部 11718 条。bag 与前缀哈希不变，但“待发布记录范围不变”不成立。

## 2. 核对结果

| 项 | 结果 | 证据 |
|---|---|---|
| 唯一 attempt，无重试 | 通过 | `attempts/` 仅 1 个目录；`run_result.json` 为 `no_retry=true`、`not_started=[]`；单臂 `ctl_s0` |
| 失败在 ready 前 | 通过 | `run.stdout.log` 报 `train_slam.py:3416` 的 CUDA busy/unavailable；`ready/` 为空；`stop_gate.jsonl` 0 行 |
| 发布器未建立握手 | 通过 | `pf1_handshake` 日志停在“waiting for backend subscribers”，无订阅者；`bag_provenance.jsonl` 0 行 |
| 新目录隔离 | 通过 | 输出根为 `output/s6/gs_quality_service_q1_complete/` |
| 冻结输入哈希 | 通过 | bag `e2934eac…`；fixed40 manifest `eb9b196a…`；frozen_test40 `38b4a1ae…`（40 项，identity list `be3dda86…`）；identity_split `8b1e0ed6…`；见 `input_and_source_sha256.txt` |
| 前缀与 expected | 通过 | 前缀 0–7 不变，`prefix_end=0.120677 s`，首个剩余记录 index 8；`expected=11718` 为全 bag 计数（见 §3.2） |
| train argv 与 GS-Q1 一致 | 通过 | 与旧 `attempt_20261029T140705Z` 的 train argv 逐项对比仅路径不同；seed0、1×、window32、reset0.1、aux skip、priority0、identity、stop margin 0.5 均不变；无新增清理开关 |
| publisher argv 变化 | 仅预期项 | `--target-progress 140→160`，`--hard-limit 150→170`；其余不变 |
| D=ready+160 / C=ready+159.5 | **未满足** | 见 §3.1 |
| 质量 40/40、PSNR/SSIM、最差 5 | **不存在** | 无 checkpoint、无 terminal_fixed40；`quality_service_table.csv` 为 N/A |
| 服务分子/分母 | **不存在** | 无 ready、无有效窗口、无 submit ledger；不可复算 |

## 3. 主要发现

### 3.1 release plan 覆盖导致预算丢失（已确认）

- `prepare` 生成的 `runs/ctl_s0/release_plan.json` 带 `deadline_offset_sec=160.0`，`prepare` 自检正确。
- `write_armed_runs` 也写出了带 160 的 plan，但 publisher 在 `--out-dir attempts/…/ctl_s0` 下调用 `utils/tmr_handshake.write_release_plan`，**同路径覆盖**了它。新 plan 只有 `target=160`、`first_remaining=0.130743`，不含 offset；`deadline_definition` 退回旧公式。
- 训练端 `train_slam.py` 4264 行只在字段存在时使用 offset，因此读取的是无 offset 的 attempt plan。
- 用真实 `tmr_flow.FlowLedger` 与 `tmr_boundary.R3Probe` 的 `bind_common_deadline` 复算（`deadline_bind_real_functions.txt`）：
  - attempt plan：`D=ready+159.869257 s`，`C=ready+159.369257 s`；
  - prepared plan：`D=ready+160.000000 s`，`C=ready+159.5 s`。
- 偏差：`D` 与 `C` 相对批准值各早 `0.130743 s`（`130743265 ns`）。
- 报告 §7 的“停点早 0.631 s”是错误。`0.631` 是 `0.131+0.5`，把停止裕量重复计入。应改为 `0.130743 s`。
- 覆盖发生在 publisher 启动时，早于等待订阅者，因此与 CUDA 失败无关。即使训练正常启动，也会按旧预算运行。

### 3.2 target 变化改变了发布窗口（新增发现，未在报告中说明）

- `stop_bag_time = origin + target_progress`，因此 target 决定发布哪些记录（`utils/tmr_handshake.py`）。
- 用 `record_coverage.csv` 复算（`publish_window_count.txt`）：
  - target 140：11190 条；
  - target 160：11718 条（全 bag）；
  - 多出的 528 条为 index 11190–11717，bag 进度 `140.009371–146.516043 s`。
- 因此“待发布记录范围不变”不成立。bag 哈希与前缀不变，但本次目标会把这 528 条纳入发布。
- 这也解释了 GS-Q1 的“缺 528 条”：旧 GS-Q1 握手报告中 `window_expected_published_total=11190`，`published_total=11190`，`window_stopped=true`，即窗口内完整。那 528 条是 140 s 窗口之外的记录，被错误地与全 bag 的 11718 比较。这修正了 GS-Q1 复核中“bag 与合同不一致”的推测，但不改变 GS-Q1 的结论。
- 后果：若未来按本运行单执行，输入是全 bag 11718 条，不是 GS-Q1 的 11190 条窗口。两者不能按同一输入比较。**需要用户明确接受这一窗口变化。**

### 3.3 预算元数据与报告不一致（文档问题）

- `run_result.json` 与 `prepare.json` 的 `optimization_sec_per_arm=160.0`，来自 runner 常量，不是实际生效的 159.869257。
- `prepare.json` 的 `total_optimization_sec=640.0`、`seeds_required=[0,1]` 是多臂旧默认值，实际只跑 1 臂 160 s。
- 按代码推断（未执行）：`tm_kf_e_runner.dry_run` 用 `(target−first)/rate` 与 `DEADLINE_OFFSET_SEC=160` 比较，会对显式 offset 的 plan 报 `AssertionError`。因此现有 dry-run 无法作为本次门禁，也未捕获覆盖问题。

### 3.4 CUDA 失败与环境（根因未定）

- 失败点为 `train_slam.py:3416` 的首个 `device='cuda'` 张量，发生在 ready 与任何优化步之前。错误为 `CUDA-capable device(s) is/are busy or unavailable`。
- 只读 `nvidia-smi` 现况：RTX 3060 Laptop，`2434 MiB / 6144 MiB` 已用；compute-app pid `317318` 占用 `1674 MiB`。该进程命令行为 `scripts/dsh-tts-server.py`，可执行文件位于 `gs_env`，并非本任务训练进程。
- 这只能说明同卡上有其他进程，不能证明占用就是根因。Coder 的环境探针（`torch.cuda.is_available()==False`）是失败后记录，本次未重跑，也未做 torch CUDA 探测。
- 质量与服务应记 N/A，不能记 0。

## 4. 任务 patch 与报告核对

- `output/s6/gs_quality_service_q1_complete/task.patch` 相对开工 dirty 基线：`train_slam.py` 的 hunk 与 `baseline/orig/train_slam.py` 的差异仅为 offset 行（已核对）；`utils/tmr_boundary.py` 与 `utils/tmr_flow.py` 在基线中为干净文件，其改动为本轮新增。
- 报告 §7 的 `0.631` 需更正为 `0.130743 s`。
- 报告未说明 §3.2 的发布窗口变化，应补充。

## 5. 最小修法（仅 CPU，未应用到仓库）

副本验证补丁：`docs/stage6/gs_quality_service_q1_complete_review_evidence/proposed_min_fix_NOT_APPLIED.patch`。

1. `utils/tmr_handshake.py::write_release_plan` 增加可选 `deadline_offset_sec`；非空时写入该字段并把 `deadline_definition` 改为显式预算。默认路径不变。
2. `scripts/pf1_handshake.py` 增加 `--deadline-offset-sec` 参数并传入上面的函数。
3. `scripts/gs_q1_online_quality_complete.py::run` 在 `runner.run` 期间包装 `runner.build_commands`，只对 `ctl_s0` 的 publisher argv 追加 `--deadline-offset-sec 160.0`。

副本验证结果（`publisher_plan_scratch_check.txt`）：带 offset 时 plan 写入 160；无 offset 时保持旧定义。第 3 点仅做了模拟，未经 `run()` 集成，也未做任何 ROS 或训练。

修法后仍需用户另行授权才能运行。修法本身不新增协议、阈值或训练策略。

## 6. 剩余缺项

- 质量证据全部缺失：无完整 checkpoint、无 40 图 PSNR/SSIM、无最差 5 图。
- 五图初标：**不存在，不能评估可信度**。不得用 GS-Q1 旧诊断子集或 GT-only 图替代。
- 服务两项：无分子、无分母、无窗口完整性证据；不得把 selected/submit 算作有效。
- 修法未经集成验证。
- 窗口选择需用户确认：全 bag（11718 条）还是 GS-Q1 的 140 s 窗口（11190 条）。二者不可直接比较。
- CUDA 根因未定。

## 7. 唯一建议的后续方向

在 CPU 上把 §5 的修法接入真实 publisher 路径，并用模拟 plan 跑一遍 `prepare`+publisher plan 写入，确认 `ctl_s0/release_plan.json` 的 `deadline_offset_sec=160` 不被覆盖；同时请用户确认 §6 的窗口选择。之后是否授权一次新运行，由用户决定。

## 8. 产物

- 证据目录：`docs/stage6/gs_quality_service_q1_complete_review_evidence/`
  - `argv_diff_vs_gsq1.txt`、`deadline_cpu_recompute.txt`、`deadline_bind_real_functions.txt`、`publish_window_count.txt`、`publisher_plan_scratch_check.txt`、`input_and_source_sha256.txt`、`proposed_min_fix_NOT_APPLIED.patch`
  - `repro/`：生成上述输出的脚本
  - `task.patch`（及 `.sha256`）：本轮审查增量，仅含 `review.md` 顶部摘要与本报告，相对开工前副本，不含旧改动；证据文件为独立新增，未纳入补丁
- 未运行：ROS、GPU 训练、bag 回放、checkpoint 渲染、torch CUDA 探测。
