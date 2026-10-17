# SVC-F1/F2/F3 独立实现审查

日期：2026-10-23  
审查范围：仅本次 service-fix 增量，对照 `plan.md` §12.8.28 与冻结 attempt。未修改生产源码、plan、既有证据；未运行 ROS、GPU、训练或 bag。

## 总裁定

**拒绝验收（block）。** 提交的 57 项 CPU harness 在 `gs_env` 可复现通过，且本次增量能应用到保存的 dirty tracked baseline；但实际生产接线仍有合同违例，不能以 57 checks 或报告陈述豁免。F1、F2、F3 均有阻断项。

冻结交付也不完整：报告和 `delivery.md` 声称有 `attempt_20261023T035639Z/hashes.sha256`，该文件不存在。审查方自行计算的增量 SHA256 为 `a4094b1b3944ba124fc0a4a3d007d6a9dbac8637bffae813496e49fa1cdbd72e`，不能替代缺失的原交付 hash manifest。baseline tracked patch 的哈希与其 sidecar 一致；它加上增量可重放，六个触及文件与当前树逐字节相同。key-source hashes 中唯一未能从 HEAD+tracked patch 重建的是原本 untracked 的 `utils/tmr_boundary.py`，但当前文件哈希与其记录相符。详细命令输出保存在 attempt 的 `review/`。

## 逐项裁定

| 项 | Verdict | 位置、复现与影响 | 修复建议 |
|---|---|---|---|
| 交付哈希与 baseline | **PARTIAL / BLOCK交付完整性** | `attempt.../hashes.sha256` 缺失，但 `delivery.md:14`、`tm_service_fix_report.md:198` 列为交付物。复核在临时目录用 HEAD + `baseline/tracked_dirty_baseline.patch` + `task_increment.patch` 重放；六个触及文件逐字节匹配。增量可重放，但正式 hash 绑定缺失。 | 补齐/重新签发交付 hash manifest；不得把 reviewer 计算的哈希冒充 coder 冻结哈希。baseline 中未打包的 untracked 基线文件应明确列出边界。 |
| F1 schema 与生产列布局 | **PASS（限 schema/row）** | `utils/loss_log_csv.py:74-87` 定义唯一字段序列，`train_slam.py:3611-14,4978-5049` 用该序列生成 91 列默认 schema、row 与 append；breakdown helper 为 100 列。CPU sentinel round-trip、AUX 位置、错误 83 列历史 header 不破坏原文件均通过。 | 保持此 schema 与生产 callsite。 |
| F1 兼容恢复追加 | **FAIL / BLOCK** | 生产启动 `train_slam.py:3614` 每次调用 `initialize_loss_log()`；`utils/loss_log_csv.py:135-147` 对兼容 header 仍以 `open(path, 'w')` 截断。提交 harness 的“恢复追加”只直接调用 append helper，没有走启动接线。本审查以生产 91 列 schema 写入一行后调用生产初始化 helper，恢复后为 0 行（`review/reviewer_checks.txt`）。这会在兼容历史文件恢复时丢掉已有数据，违反恢复追加合同。 | 初始化时区分新文件与兼容既有文件：新文件写 header，兼容文件保留并追加；不兼容 header 仍须先报错且字节不变。加一项穿过启动初始化 helper 的恢复往返测试。 |
| F2 接收 stamp、同消息绑定、camera reuse | **PASS（有限范围）** | `ros_bridge.py:575-580,665-679` 在 cloud 解析/排队前 stamp monotonic 与唯一 evidence id；`ros_bridge.py:781-802` 从实际被选中的同一 cloud 返回证据；`scene/__init__.py:667-688` 将其复制到 Camera；相同 header 的消息由 bridge sequence 区分。57 项对应测试通过。旧 camera 首次晚选的独立 gate probe 在 120ms 时以 `clock_unbound` 拒绝；复用不重 stamp。 | 保持真实入口 stamp 与原记录传播。 |
| F2 unknown / 无元数据 / 不兼容证据不得写地图 | **FAIL / BLOCK** | `train_slam.py:1484-95` 将 evidence 只用于更新 reference；随后 `1497-1529` 不论 evidence 是否缺失、跨域或不完整，仍推进 `latest_observation_ts`、hits、cells，并返回成功。生产 `_voxel_update_step()` 无 evidence 时也照常调用 map 更新（`train_slam.py:643-656`）。本审查以 `evidence=None` 调真实 `DynamicVoxelMap.update()`，得到 `return=True`、source clock 前进且 cell 被写入；用 foreign clock 的 evidence 同样 `return=True` 并推进地图。它不仅可能影响发布，也影响后续 `contains()`/动态筛选状态。报告所谓 fail-closed 只发生在发布门，不满足“未知/未允许不得改地图”。 | 在任何 voxel 状态或 rate/reference 变更前，校验 evidence、源许可、stream/clock 一致性与时间顺序；不合格时以 unknown/reject 退出，不更新时间、不触碰 cell。显式定义 legacy/replay 缺 metadata 行为。 |
| F2 stream、future 与 source/receive 顺序 | **FAIL / BLOCK** | `utils/evidence_clock.py:37-44,52-73` 的 record/validator 没有 stream identity；`76-155` 只比较 clock domain 与时间数值。真实 `DynamicVoxelMap.update()`（`train_slam.py:1493-95`）接受任何 source 严格增大的同域记录作为最新 reference，没有“latest allowed source”或 future admissibility check。本审查将 cell stream=`lidar-A`、reference stream=`lidar-B` 传入生产 gate，结果 `reason=None`；已知 source 100.1 后的 source 1,000,000 也会更新 reference/cell。另将 source 100.0/100.1/100.2 与 recv 20,000,000,000/20,010,000,000/20,005,000,000 送入 map；source 100.2 的 receive 比先前 source 100.1 更早，仍被接受且 gate 返回 `None`。违反 stream 兼容、future/unallowed 与乱序 fail-closed 合同。 | evidence 增加稳定 stream/source identity；仅同 stream 的已许可 source 可参与 reference；对 source 与 recv 的跨记录顺序回退显式拒绝。测试应从 production update 到 production gate，而非只给 gate 人工构造“future cell”。 |
| F2 发布门、整组与 source stall | **PASS（所测范围）** | 生产 `train_slam.py:4920-65` 从真实 map/cell evidence 取样，调用新 gate，只有 safe 且非空时发有效云，否则发空 clear；`utils/evidence_clock.py:121-155` 任一 cell 不合格则整组拒绝。0.12s publish age、0.6s source age、非空正例、source stall、missing/negative/nonfinite/cross-domain 与旧相机年龄等 probe 结果符合预期。`PROCESS_CLOCK_DOMAIN` 不依赖 R4。 | 修正前述 admissibility 后保留整组保守门；继续保持有效云 source header。 |
| F2 StopGate / 共享锁 / callback shutdown | **PASS（CPU 接线）** | `_dynamic_voxel_lock_for()` 保持 R3/R4 与 Gaussian writer lock 共用；`_voxel_update_step()` 在调用方持锁时用 `run_guarded`；PointCloudProvider 在 offer 前及 map lock 下重检关闭状态；`ros_bridge.py:293-357` 停止接收并 drain callback。提交测试 callback-stop 与 voxel-stop 均过；独立 `gs_env` `scripts/test_tm_kf_stop_callsites.py` 22 checks 通过。没有发现本次改动引入锁序回归。 | 修 F2 gate 时勿把验证移出共享 writer lock/StopGate admission。 |
| F3 unknown 单次终态 / 重试 | **FAIL / BLOCK** | `scene/__init__.py:1174-88` 在当前 `_r3_pending_cloud is pc_data` 时清 pending，覆盖了 future→unknown 的单次循环；但普通 unknown occurrence 没有终态幂等标记。对同一 `pc_data`、同一 occurrence 连续调用生产 `_process_cloud()` 两次，实际生成 2 个 `unknown_provenance` 终态（`review/reviewer_checks.txt`）。现有测试只测 future 后转 unknown 一次，没有测 unknown 重入、重复调用或 shutdown 后重入。 | 在有界 occurrence 生命周期内实现终态幂等，至少阻止相同 occurrence 的重复终态；覆盖 unknown 重入、future 重试、重复/停止后回调。不得增加无界去重集合；合法 accepted 与默认关闭路径保持原样。 |
| F3 topic/occurrence 聚合 | **FAIL / BLOCK** | `utils/tmr_flow.py` 未改。原 `flow_integrity()`（`369-411`）每 occurrence 的 summary 只产出 stages 和 disposition；unknown 的 disposition 只是通用 `cloud_outcome`，丢失 `reason`，也没有 topic 字段或 topic 级汇总。真实 synthetic rows 含 `topic=cloud`、`reason=unknown_provenance` 时，summary 仍是 `disposition='cloud_outcome'`, `has_topic=False`, `has_outcome_reason=False`。因此不能按 topic/occurrence 将 queued、unknown 拒绝和完成态实际拆分；原始事件行可事后手工筛选，不等于合同要求的聚合。 | 最小修改既有 summary 输出：保留 occurrence topic、终态 reason，并分别计 queued、unknown-provenance、accepted/completed；保持其他拒绝原因及 queue-full/invalid 分母独立。加 raw events→aggregate 的端到端断言。 |

## CPU 检查与既有脚本对比

- `conda run -n gs_env python scripts/test_tm_service_fix.py`：**PASS，57 checks**；但上表列出的缺口不在该 harness 覆盖范围。
- 本次 `review/reviewer_checks.py`：复现 F1 startup truncation、F2 invalid map mutation、跨 stream 放行、source/receive 倒序放行、future source 被接受、晚选旧 evidence 被 gate 拒绝、F3 重复 unknown 终态，以及原聚合丢失 topic/reason。
- `scripts/test_dynamic_voxels.py` 与 `scripts/test_dynamic_voxel_pointcloud_contract.py`：在 `gs_env` 均因 AST helper namespace 缺 `deque` 报 `NameError`。两脚本在 baseline status 中已是 untracked，task increment 未修改它们；因此是既有 harness 问题，不是本次引入。其 AST namespace 也未注入 `threading`，但执行先被 `deque` 阻断。
- `conda run -n gs_env python scripts/test_tm_kf_stop_callsites.py`：**PASS，22 checks**。实际使用 `gs_env`，未把默认解释器缺 `rospkg` 推广成整个环境不可用。
- `py_compile`：本次六个 touched Python 文件 **PASS**。

## 证据位置

独立运行输出及复现脚本均在 `output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/review/`：`reviewer_checks.py/.txt`、`test_tm_service_fix.txt`、两份既有 voxel 脚本输出、`test_tm_kf_stop_callsites.txt`、`compile_check.txt`、`baseline_hash_check.txt`、`artifact_hashes.txt`。没有进行 ROS/GPU/bag 或额外实验。
