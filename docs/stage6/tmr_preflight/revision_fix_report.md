# N5 首版审查阻断修订摘要

日期：2026-10-21。对象：`tm_n5_prepare_independent_review.md` 指出的 P1-A/P1-B/P1-C、首臂失败、attempt 目录与缺 terminal 崩溃。**本轮未启动 GPU/ROS/publisher/训练，四跑未执行。**

首版失败事实保留：`provider_priority_candidate` 曾硬排除 in-stack 欠账帧；`analyze` 曾在 terminal `overrun_contaminated=true`、`receipt_status=missing`、`map_mutation_after_deadline=true` 时仍给出 `quality_adopt=true`；train 退出即停 publisher，已知尾部 `146.3853-139.869257=6.516043 s`；首臂失败未停；`--new-attempt` 与 `analyze` 根目录不一致；缺 terminal 文件会抛异常。首版报告、预注册、patch、命令和 CPU 日志保存在 `output/s6/tmr_preflight/n5_prepare/revision_before/`。

本轮最小修法：

- 候选改为当前 Provider 窗口所有有效完成 `<N` 的 live train 帧按接纳顺序单遍轮转；删除 in-stack 硬排除；新到帧立即有资格但不越过本轮更早欠账；保留一次/轮转/legacy 回退和 `_take_stack_camera` 去重。N=0 路径不变，测试改用冻结 recent-bias（12/0.8）分支。
- terminal 分析独立核 manifest/events/R4：receipt、跨截止、digest、map_epoch、deadline 后 capture、deadline 前 `accept_test`、R4 无截止后 `optimizer_completed`；旧 D/strict 不适用于 terminal-only。
- 服务采纳拆为 `quality_pass`/`protocol_pass`/`service_pass` 并 AND；W=`[ready+5s, deadline)`，`accept_train` 与完成速率均 N5≥ctl 95%；缺失/不可判为 false；首次更新 95%/1s 与预览 2Hz 仅作带状态报告项。
- N5 runner 专用 `publisher_grace_sec=10`：仅 train 成功后等待 publisher 收尾，失败立即停，超时 `publisher_incomplete`；首臂失败 `break` 并记 `not_started`；`--new-attempt` 记录 `attempt_root`，`analyze` 支持 `--runs-root` 并拒绝静默混用；缺 terminal 返回 false+reason 不崩溃。
- `mask_id` 收紧为 `full`，新增 `frame_uid`/`image_md5` 歧义检查；训练循环末尾打一行 `provider_priority_stats` 机制计数。

CPU 复验：N5 调度/credit 7/7；terminal 分析 8/8（含 in-stack、污染/无 receipt、服务缺测、合法正例、attempt 根目录）；发布器 grace/首臂停止 5/5（terminal 停止门追加后 `test_tm_n5_run_control.py` 为 7/7）；budget-runner 28 tests OK；R4 19 tests OK；R1 focused 通过；prepare/dry-run rc=0。日志在 `output/s6/tmr_preflight/n5_prepare/evidence/revision/`。

产物：`revision_increment.patch`（相对本轮前 dirty 基线）、`increment.patch`（相对原 `before/` 的总 patch）、`patch_check.json`、`revision_patch_check.json`、`delivery_manifest.json`。独立 review 原文件保持不变。仍不能声明 N5 质量、四跑可执行、动态发布闭环或旧失败回填；容量/饥饿、terminal 运行期分母、publisher 尾部与 CPU 证据边界见修订报告与预注册。

## P1-C2 补：terminal 缺失/非法也停止首臂

`tm_n5_prepare_final_review.md` 的唯一残余 P1-C2 已按该 review §5.3 最小修复：`run()` 在 train rc=0 且 handshake ok 后，仍复用 `_arm_side` 校验该臂真实 terminal manifest/events/CSV/attempts/R4；仅 `terminal.ok=true` 才继续，否则记 `terminal_invalid` + `terminal_reasons` 并走既有首臂 `break`，后续臂写 `not_started`。`--new-attempt` 使用该次 `attempt_root`。

CPU 负例（无 terminal、进程均 rc=0、handshake ok）只启动 2 个进程，首臂 `terminal_invalid`，后续三臂 `not_started`；同 schema 合法 terminal/R4 正例四臂继续且 `ok`。`test_tm_n5_run_control.py` 7/7、`test_tm_n5_analysis.py` 8/8 通过；未重跑 N0/R4/R1，未启动 GPU/ROS/publisher/训练，四跑未执行。本次修改前基线、增量 patch 与 hash 清单见 `terminal_stop_before/`、`terminal_stop_increment.patch` 和 `delivery_manifest.json`。
