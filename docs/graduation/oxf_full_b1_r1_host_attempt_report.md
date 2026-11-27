# OXF-FULL-B1-R1 · 宿主首次尝试：READY 前失败

2026-11-20 UTC。沿用[批准 GPU 合同](oxf_full_b1_r1_prereg.md)与[独审签收的 CPU 候选](oxf_full_b1_r2_review.md)。本报告记录真实宿主尝试，保留 [R1 原 CPU 准备报告](oxf_full_b1_r1_report.md)。

`prepare_b1_r1.py --skip-tls-build` exit 0：新工作副本、导入来源及两配置已物化，CPU 未初始化 CUDA，TLS 资产就绪。宿主可见 RTX 3060 6 GiB；私有 ROS master loopback :54095，在本次单独 PGID 16592 中启动并验证，同 URI 传给 `train_b1_r1.sh`。Architect 条件签收后 02:22:47 UTC 发放唯一启动，结束后只清理本次 master；未启动 rosbag 或动用户进程。实物：[运行目录](../../output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/)（`governance/actual_train_command.json`、`guard_status.json`、`private_ros_master.json`、`preflight_cpu_report.json`）。

## 实际停止与计账

Guard 315.487717 s、`child_exit/exit0`、`group_reaped=true`，未触发 480 s 硬上限；READY 为 null、watermark missing。控制台和 R3 `model/tmr_r3/events.jsonl` 在 300 s bootstrap 等待后报 `insufficient: no valid point-cloud bootstrap before startup budget`，iteration=0。没有优化完成事件、终端 checkpoint 或闭合 R4 JSONL；watchdog clean/0 仅覆盖观察到的 2 条 probe 记录与 7 条 R4 事件。训练未通过，不启动评测，画质/几何未测。相机构造在已出现的深度绑定告警前执行 CUDA 张量路径，计为一个触 CUDA 阶段、315.487717 s；无第二阶段、不补跑。

## 直接根因

`model/tmr_r3/inputs.sqlite3` 记录首图 `cam0:1710256665.278851035` 和首云颜色 UID `cam0:1710256665.328850535` 均为 `unknown / bag run id mismatch`；`r4/events.sqlite3` 独立记录首云 `cloud_outcome: unknown_provenance`。实际训练把 `release_plan.run_id=20261119T_oxf_full_b1_r1` 传给 `CausalReplayBridge`，其 `_provenance` 把同一 ID 用作 `bag_run_id`；R3 明确期待冻结采集 `20261119T_oxf_ram_fix`。这不是罗盘 ROS topic 未发布：replay 已发、已出队，R3 在 bootstrap 提交前拒收，然后 READY 等待让后续回放暂停。

另观察到 `CausalReplayBridge` 缺 `get_lidar_depth_with_metadata` 的绑定告警。它不解释已经明确的 R3 拒收；下一轮须核对与历史基线的辅助深度语义，不能用静默替换模态解决。
