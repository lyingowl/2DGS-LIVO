# T-MR B1a–B1c 集成返工交付（2026-10-18）

本轮只落实 plan.md §12.8.24.12 的 B1a→B1b→B1c，交独立 Reviewer 复验。两个 P1 的生产集成修复和 FOV 启动保护均已实现并通过下述 CPU 自测；不据此判 R0–R2 整体通过。原独立复审、counterexamples.json、recheck.py、原 R0–R2 报告与产物未改写。R1 完整默认资源有界不足继续保留；未执行 R3/R4/R5、20000 次压力重跑、八臂、GPU 或质量/实时训练。没有 opencode 调用，也未 commit/push、更新 plan/review/paper_evidence。默认 global、reset 0.1、候选 OFF 未改。

## B1a：实际运行完整性合取

`utils/run_integrity.py::audit_run_integrity()` 成为 TM1 `check_a3()` 与 TM4 `frame_values()` 的共用审计。它先验证原始 occurrence/UID/MD5/split，保留逐事件原行；在当前 run 目录内检查 MD5→UID 及 UID→MD5 双向稳定、split 无冲突、实际 optimizer 事件与生命周期累计次数、test 累计和实际更新均为零，以及 final 对 lifecycle 全支持域覆盖。TM4 额外要求 train first 覆盖和 first/evaluation metric schema/version；TM1 的 reload/archived 支持域 join 保留。Reload/archived 是独立参考运行，其 run_id 不和当前运行混合；archived 的历史 split 不冒充当前 split。

新写出的 `frame_lifecycle_events.csv` 使用 `event_schema=1,event_version=lifecycle_events_v1`、run 内连续 event_seq；在 R1 磁盘权威计数更新后同步写出累计计数。审计验证序号连续、事件不重复、每 UID/iteration 实际优化不重复、逐事件累计数和最终数一致。不同 event（如 selected/optimized）可在同迭代合法存在。写出端拒绝覆盖非空旧事件文件，历史记录不追加新 header。

兼容范围明确分开：优先完整版本化 lifecycle events；若其存在但无版本/版本不受支持，判 insufficient，不转用另一日志掩盖缺口。仅在该文件不存在时读取 `prequential_outcomes.csv`，标为 `legacy_prequential_outcomes_v0`，按既有逐 UID/iteration optimized/skipped 协议核对全部实际事件和最终计数；UID 经当前生命周期 join，不把不存在的旧日志补造为事件。缺事件/缺必要 join/不兼容版本为 insufficient，test 更新、身份冲突、重复或计数矛盾为 invalid。任何非 pass 批次都不能产生已知质量 G/D 布尔值；独立实测资源硬失败仍优先于 unknown。

实际 TM4 CLI 的 13 个合成变体见 `output/s6/tmr_batch1_fix/audit_cli/` 和 `integration_results.json`。原反例（20 train 三元帧、额外 test 累计7次、无优化事件）现在 `audit.status=invalid,adopt=null`；删除违规 test 行仍无事件时为 insufficient；补齐合法版本化事件才得到 accepted。删除、重复、篡改事件、实际 test 更新、反向身份冲突、缺 final/first join、事件/指标版本不兼容和混合 run 均不能采纳。另验独立资源失败在质量 unknown 时仍 rejected。这里的服务布尔值和资源值均为合成协议输入，仅证明验收逻辑，不是 R3/R4 完成或真实候选采纳证据。

真实 FrameLifecycle 写出→共用审计→TM1 A3 的回归覆盖 train/test、离窗及离窗后更新，并检查两入口返回一致。R0 既有合成验收 fixture 补齐显式审计前提/事件文件；删除前提仍 unknown，不保留内存 fixture 绕过生产审计的默认通过。

## B1b：训练启动恢复与首云

`train_slam.py::_restore_training_checkpoint()` 在 Provider 构造前执行真实 checkpoint load/restore，只有成功恢复才返回 `model_initialized=True`。普通 replay/live Provider 显式接收该状态；在线在 ingest 线程启动前设定，首云不再 bootstrap；replay 首批云改走正常 dedup/extend 或 freeze，不再 create_from_pcd/training_setup 覆盖恢复地图。恢复异常直接退出，eval_only 无成功恢复也拒绝。

在线保持原有 EMA、采样、500 点缓冲和锁内/lockfree 扩展路径；没有为保统计禁用所有后续输入。Replay 的初始/后续 prequential 输入均服从 extend/freeze，eval_only 禁止初始与后续 advance 写地图；非恢复仍由首云 bootstrap。恢复覆盖缺陷早于 R2，本轮修补的是现有入口契约。

`test_tmr_batch1_fix.py` 直接调用真实 `training()` 到首云完成再停止：替换 Camera transport/logger/ROS publisher，实际执行 torch.save/load、GaussianModel restore、两种点云 Provider、在线 queue/ingest 线程、NPZ/manifest 与下一到期生产合并。CUDA transfer/KNN 沿用 R2 明确标注的 CPU fixture，未执行 CUDA render 或优化训练。普通 resume/eval_only、replay/live、freeze、在线 lockfree ON/OFF 均核对所有参数、真实 Adam state、专用统计及周期8/余数2；下一个 merge_every=3 到期调用与不中断对照及 CSV 行一致。允许扩展时 replay 新增2点、live 走真实500点提交，对比不中断直接 extend 后的参数/Adam/统计与到期合并完全相同。另覆盖非恢复2点 bootstrap、旧12字段 checkpoint 门控 ON 拒绝、prequential 初始和未来云的 extend/freeze/eval 语义。

未承诺恢复 ROS 输入/RNG/Camera 窗口、已处理源云水位、完整训练轨迹或 GPU 数值；未将新输入造成的合法追加误称为 checkpoint 状态应完全不变。

## B1c：FOV 支持边界

本批采用计划指定的启动拒绝，不新增可见域传播。`_validate_fov_merge_configuration()` 在 CLI 参数解析后、seed/network_gui init 前以及 `training()` 第一条业务调用处执行；默认 global 直接保留。显式 FOV 且 merge_every>0 时，对启用的 densify/prune、点云 append（未 freeze）和 dynamic prune 保守拒绝，说明缺少 render→新拓扑索引映射并提示受支持 global 入口。即使点数相等也不放行。

保留 eval_only、merge_every<=0 和明确关闭上述拓扑来源的配置。当前生产 merge 只从 densify tick 调度，因此此保护的无拓扑允许路径不代表已支持活跃 FOV+densify 训练；对于虽已过调度期的 resume 或实际不会追加的云流也保守拒绝。没有静默切换、恢复 catch-and-continue，或以点数判断索引一致。

真实 CLI `train_slam.py --use_fov_merge --offline_replay_dir /tmr-missing-stream ...` 退出2，并给出 topology mapping 配置错误，未尝试读取不存在的流；stderr 保存为 `fov_cli_stderr.txt`。直接调用 training 的 replay/live 危险配置均在 read/bridge/Provider 之前拒绝。global/禁用 merge/eval/无拓扑、append 与 dynamic 来源均有定向回归。

## 实际命令与结果

全部在 `gs_env`，未指定 `--gpu`。最终命令（公共前缀 `conda run --no-capture-output -n gs_env python -B`）及产物如下，完整退出码列入 `output/s6/tmr_batch1_fix/checks.json`。

| 脚本与参数 | 退出码与结果 | 产物（相对 output/s6/tmr_batch1_fix/） |
|---|---|---|
| `scripts/test_tmr_batch1_fix.py --out output/s6/tmr_batch1_fix/integration_results.json` | 0；9项通过（含13个真实CLI审计变体和多分支Provider子例） | `integration_results.json`, `integration_final.log`, `audit_cli/*.json` |
| `scripts/test_tmr_r0.py --out output/s6/tmr_batch1_fix/r0_regression.json` | 0；13项中12通过、1 GPU显式跳过 | `r0_regression.json`, `r0_regression.log` |
| `scripts/test_tmr_r1.py --focused-only --out output/s6/tmr_batch1_fix/r1_focused` | 0；focused检查通过 | `r1_focused/focused_checks.json`, `r1_focused.log` |
| `scripts/test_tmr_r2.py --out output/s6/tmr_batch1_fix/r2_regression.json` | 0；11项通过 | `r2_regression.json`, `r2_regression.log` |
| `git diff --check -- <本轮已跟踪修改文件>`、9个Python文件 `ast.parse`、本轮独立补丁基线应用/whitespace检查 | 0；见 checks.json | `tmr_batch1_fix.patch`, `manifest.json`, `checks.json` |

初始失败保留：R0和新集成测试生产导入创建 network_gui socket，被沙箱以 PermissionError 拒绝（退出1）；随后按权限机制获批重跑，无监听服务启动。第一次新增真实 lifecycle emitter 测试错误使用不可弱引用 SimpleNamespace，相机 fixture 换为普通类后通过（原 `audit_results.json` 后经成功结果覆盖，命令失败记录另列 checks）。首次完整集成在获批后仍有2项 fixture问题：模拟 argparse 缺优化字段、双云 manifest 漏 idx 被既有去重折叠；两项均修正测试 fixture，失败原结果存 `integration_fixture_failure.json`。没有隐藏失败或据失败输出宣称通过。

## 交付与复验边界

基准 commit 为 `630f0f9ca334084647d4ec5207d41896f2e9f18a`。开工时已有大量未提交改动；`start_git_status.txt`、`start_git_diff_stat.txt`、`baseline_manifest.json` 与 `baseline/` 保存了本轮开始时相关文件原文/hash。本轮 patch 仅由该基线→本轮结果生成，含新文件，未混入 R0–R2 依赖补丁和工作树其余 dirty；`manifest.json` 区分本轮改动与未改的R1/R2测试依赖并记录前后SHA256。

Reviewer 应复验共用审计的原反例和版本/必要join，真实训练传参及首云后的恢复状态、下一到期合并，以及 FOV 启动拒绝。R1 的既有 holdout/eager replay/disk 长期边界不变；质量、实时性、完整默认资源有界、H6/Q1、阶段晋级均未通过。本轮三项返工交付后停止，不进入 R3/R4/R5。
