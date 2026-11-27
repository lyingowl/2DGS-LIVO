# Architect checkpoint — OXF-FULL-B1-R6 — 2026-11-22 UTC

**工程结论：CPU 入口候选可交独立 Neon 审查，尚非宿主 GPU 放行。** Coder 外层 430 s 超时，仍有持久 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_r5/b1_r5_entry_cpu_summary.json`（78/78、failed=[]、CUDA 未初始化）及 `docs/graduation/oxf_full_b1_r6_report.md`。JSON 记录实际 R4 eval shell 经 180 s guard 正常退出、group_reaped、128 官方图 / 150 roster / 双 ROI 各 150 相机，guard 7.874846 s；这是 renderer、camera、LPIPS 和 TLS 样本替身的 CPU 路由证据，不是 GPU 性能。外层任务未正常交付的事实与持久测试脚本的结果分开保留；独审进行中。

**变更与接口。** 报告称 R6 相对 R5 的定点改变是 `verify_b1_r5_entry_cpu.py` 仅在测试子进程将满图有效 depth/alpha 改为每相机 192 个点，150 相机共 28,800，保留真实 320×240、128/150 分母和双 ROI 接口。当前源码与 JSON 符合这一描述；R5 文件未有独立版本快照，单凭当前工作树不能逐字证明整个轮次仅此一项 diff。R5 本就有 `r4_entry_gate.py` 的结构化门和评测脚本 TLS 可选传参，不能把它们误记作 R6 新科学改动。真实入口仍为 `eval_b1_r4.sh → eval_b1_r1.sh --r4 → r4_entry_gate.py check-eval → 180 s guard → eval_b1_r1.py`；默认不传 `--skip-lpips`。`B1_TLS_360/B1_TLS_140` 是可覆盖环境，真实运行需确认未继承 fixture 小 TLS 路径，使用完整核准资产。

**待关闭与后续运行门。** 独立 Neon 须核持久 JSON、同一候选的真实 shell 反例与 R5 门；CPU 替身不证明真实 CUDA 训练/同步、实际 checkpoint 完整恢复、全量 TLS/LPIPS 的 180 s 耗时或最后梯度。若审查通过，宿主仍须独立核新鲜 run、R3 工作副本及 FIX ID、private ROS master 归属与清理、实际 argv 与 guard；按授权条件决定唯一训练，评测仅在真实 READY、正常收尾、无泄漏、checkpoint 和 roster/配准成立后启动，失败不补跑。真实资源门和端点在运行期判断。

root `code_metrics.py` 实测 `train_slam.py` 7339 / `training()` 3109 / 241 flags，scene 2201 / 404，scripts 379、utils 40，与基线相同；四个 root 核心文件无 Git diff。已交 R5 门和 eval 源文件工作树变更保留，不将其当 root 无改动。只读检查，无重跑测试、ROS 或 GPU。

## 宿主准备签收 — 2026-11-22 UTC

独立 Neon 最终为 `PASS_CPU_ENTRY_ONLY`，其 19 项克隆反例额外带 watermark 路径不一致、外层超时和 fixture 环境覆盖边界按审查记录保留。已核本次 R4 `governance/preflight_cpu_report.json` 和 `actual_train_command.json`：新组装 R3 副本的实际 imports 指向本次 workcopy、CUDA 未初始化；FIX 来源 `20261119T_oxf_ram_fix` 与训练 run `20261122T_oxf_full_b1_r4` 分离，10468 事件（6725/3743），TLS360 ready，磁盘余 38.554 GiB。release/R3 实物目标 360、1x、READY+419、margin 0.5、外部 launch+480；实际 `--write-argv-only` 记录 guard→watchdog→工作副本训练。preflight 中 nvidia-smi exit 9 和默认 master 不可达属该次视野，需按宿主实际状态分别核实，不视为宿主 GPU 缺失。

**条件签收：** 已获用户本次 GPU 停点批准；在唯一私有 loopback master 真正就绪、URI 与训练一致且仅清理自身进程组、GPU 为核准 6 GB 设备、run 仍新鲜且无相关 bag 播放的宿主最后检查成立后，可执行唯一已批训练。真实评测前清除 `B1_EVAL_RUN_SCRIPT`、`B1_TLS_360`、`B1_TLS_140` 等 fixture 覆盖；仅训练正常退出并通过真实 READY/guard 回收、无泄漏、checkpoint/梯度与配准门后启动独立 180 s 评测。两阶段总 660 s，失败不自动补跑。实际 CUDA、末梯度和全量评测耗时为运行期结果，未预先断言通过。本签收不启动 master 或 CUDA。
