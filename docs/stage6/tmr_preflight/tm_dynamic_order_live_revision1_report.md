# SVC-D2 revision1：四项阻断返工与 CPU 验收

- 日期：2026-10-23
- 角色：Coder（只做 D2-B1..B4 与报告/审计勘误）
- 输入：`tm_dynamic_order_live_review.md/json`、`plan.md` 末尾 D2 返工、首版 `tm_dynamic_order_live_report.md`
- 边界：未启动 ROS/GPU/bag/live/renderer/训练实跑；未改 `plan.md`、旧交付、旧报告、旧 review；未 commit/push；未重开 D1/SVC-F/STOP/fixed40
- 证据目录：`output/s6/tmr_preflight/dynamic_order_live/revision1/`
- 原报告：`docs/stage6/tmr_preflight/tm_dynamic_order_live_report.md` 保留为历史；本报告勘误优先

## 0. 工程结论（先说结果）

1. **四缺口是否关闭（代码/CPU 层面）。** D2-B1、D2-B2、D2-B3、D2-B4 均已按审查要求完成独立修复，并由新增 CPU 检查覆盖：4/4 通过。这里关闭的是“审查指出的接线/并发/绑定/启动合同缺口”，**不是**真实 ROS/GPU/0.1 s 预算验收。
2. **新发布何时触发。** 只在 `dynamic_order_live.poll()` 返回 `commit_accepted` 时，立即在训练主循环的同一轮调用共用 gate/publish helper；该调用位于无相机 `continue`、AUX `continue`、训练 render/backward 之前。已提交结果不再等待下一次随机训练或慢训练完成。
3. **绑定如何保证。** `ros_bridge.get_lidar_depth_with_metadata(..., return_binding=True)` 在一次 `_pc_cache_lock` 内只做一次 `min(...)`，同一 `best` 同时产出 depth、evidence、`input_provenance` 和 identity；新模式下 `scene` 只消费该 binding，不再调用第二次最近邻 provenance 查询。旧默认 3 值/4 值返回合同保留。
4. **仍无真实环境实测。** 没有真实 ROS publish/subscriber 时延、GPU render 成本、0.1 s 可达性、动态确认率或 95% 服务数据；本地 `publish()` 返回不当作外部 ACK。
5. **旧行为。** 默认关闭不变；旧发布仍按原 `iteration % publish_interval` 时机执行，新 live 模式不在训练尾部重复发布。原 10 场景回归 10/10，D1 48/48，N5 7/7。

## 1. D2-B1：commit 后独立 gate/publish

**实现。**

- 将原 `train_slam.py` 训练尾部的发布段抽成 `_publish_dynamic_voxel_snapshot(...)`：
  - `dynamic_voxel_lock` 内取 `confirmed_with_evidence` / `latest_source_evidence`；释放锁后才做 SVC-F2 gate、组消息和 ROS `publish`。
  - 观测记录在本地 `publish` 调用返回后写入；保留 `gate_sample_mono_ns`、`publish_call_mono_ns`、`publish_return_mono_ns`，并新增原 cloud `observation_recv_mono_ns` / `observation_recv_age_sec`；`external_ack=False`。
- `dynamic_order_live.poll()` 返回 `commit_accepted` 时，主循环立即调用该 helper；调用点在无相机 `continue`（当前行 4290）和 AUX `continue`（4437/4447）之前，也在训练段之前。当前 live 调用行 4252。
- 旧模式仍走原发布时机：当前 legacy 调用行 5290，位于无相机/AUX continue 之后；只把内部实现换成共用 helper，不改变触发条件。
- live 模式训练尾部不再 publish，只复用本次立即发布产生的日志字段，避免重复发布。

**CPU 证据。** `test_dynamic_order_live_revision1.py::B1`：3 次不同 header/evidence 的 train 接纳 → 真实 `DynamicVoxelMap` 3 次 controlled commit → 生产 gate → fake 本地 publisher。结果 `map_total_updates=3`、末次 `confirmed_cells=300`、5 次本地 publish（3 次 commit 后立即发布 + 过期 clear + 无 cell clear），`external_ack=false`。另有静态顺序检查确认 live 调用在 no-camera/AUX continue 前、legacy 调用仍在后。

**边界。** 只证明逻辑独立与本地发布路径，不证明真实 ROS 端到端时延或 0.1 s 预算。发布仍由实际 commit 事件驱动，不引入新固定频率。

## 2. D2-B2：offer/claim 短交接锁

**实现。**

- 新增控制器 `_handoff_lock`（短 RLock）：
  - `note_camera_accepted`：`scheduler.offer` + admission/evidence 入表 + 取稳定 pending item + 替换清理在同一临界区。
  - `poll`：`claim_next` + admission/evidence 读取 + 缺上下文清理在同一临界区。
- 释放该锁后才 `borrow_train_camera`、render、StopGate、map commit；不持交接锁等待 Provider/Gaussian/GPU。
- offer 审计使用同一临界区得到的 `DynamicObservation`，不再事后读 `scheduler.snapshot()['pending']`。
- 替换 pending 清理旧 token；缺上下文路径清理并计 `handoff_missing_context`；`shutdown()` 清空两张 token 表。新增 `handoff_cleanups` / `handoff_missing_context` 计数。

**CPU 证据。** `B2` 使用真实 `DynamicOrderLiveController` 的 producer/consumer 两线程：producer 24 次 `note_camera_accepted`，consumer 同时 `poll` 并真实 commit。结果 `offer_accepted=24`、`committed=24`、`map_total_updates=24`、`handoff_missing_context=0`、审计 offer 行身份缺失 0、结束后 admission/evidence 表均为 0。

## 3. D2-B3：同一 best cloud 的 depth/evidence/provenance

**实现。**

- `ros_bridge.get_lidar_depth_with_metadata` 新增 opt-in `return_binding=True`：在已有单次 `best = min(self._pc_cache, ...)` 的同一快照上，额外返回 `tmr-lidar-cloud-binding-v1`，包含 `cloud_ts`、`evidence_id`、`input_provenance`、`stream_id`、`clock_domain`、`recv_mono_ns`、`pair_source_ts` 及紧凑 identity。
- `return_binding=False` 时仍严格返回旧 3 值（默认）或 4 值（`return_evidence=True`）合同。
- 新 live 模式 `scene` 使用 5 值 binding，并只从该 binding 设置 `cam.lidar_input_provenance` / `cam.lidar_binding`；不再调用 `get_lidar_provenance` 二次最近邻。旧模式保留原查询。
- 为避免启动窗口内 controller 尚未 attach 的帧走旧二次查询，`CameraProvider` 新增 `dynamic_order_binding` 启动标志，`train_slam` 在 live 开关为真时传入。
- provenance 只留在相机/binding 与 admission digest，不嵌入每个 dynamic cell 状态。

**CPU 证据。** `B3` 使用真实 `ros_bridge` 缓存方法：

- cache A(`ts=100.00`, `PROV_A`) 查询得 depth/evidence/binding 全为 A；追加更近 B(`ts=100.03`, `PROV_B`) 后第二次查询全为 B，两次 `same_record=true`；
- 同 header 不同消息 A/C 时仍由同一次 tie 选择返回同一记录（A）；
- `return_binding=False` 的 3 值、`return_evidence=True` 的 4 值合同通过；
- live `CameraProvider` 注入“二次 provenance 查询即抛错”的 bridge，仍成功接纳并得到 binding provenance。

## 4. D2-B4：启动前冻结 split/前置检查

**实现。** 抽出 `_validate_dynamic_order_live_preconditions(camera_provider, r3_probe, stop_gate)`：live 启动必须同时满足有效冻结 identity split（非空 records）、真实 R3 `BoundaryLedger`、共享 `StopGate`、bridge `cloud_topic`；缺 split 时直接 `SystemExit` 并明确说明拒绝原因，不再启动后静默 `split_not_train`。生产启动与 CPU 检查共用该 helper。

**CPU 证据。** `B4` 对 missing_split / empty_split / missing_ledger / missing_gate / missing_stream 五项分别得到明确 `SystemExit`，有效配置正常返回。

## 5. 报告与审计脚本勘误

本轮不改旧报告，只在新报告和更新后的审计脚本中采用以下口径：

1. **130** 是由 probe 的 matched-cloud source time 与 bag 唯一 header **可重建的 candidate** 数量，不是 actual matched-cloud provenance 身份数量。
2. **223** 是同 header 有 2–3 条记录的 **header 歧义 candidate** 数量，不是已证实的 production unknown provenance 拒绝数量。
3. **5/130** 是 0.5 s 内至少有 3 个不同 candidate source time 的**机会窗**，不是 same-cell 3-hit，不是实际 matched provenance 计数，也不能据此推出实际接纳频率或逐 cell 确认。
4. 窗口边界明确为 `[t, t+0.5)`；map confirmation 边界是 `[latest-0.5, latest]` 加 `min_observation_dt=0.01 s`、`min_observation_span=0.05 s`。更新后的 `s6_dynamic_order_window_audit.py` 显式输出这两项，并给出 `candidate_windows_ge3_timing_eligible`。
5. probe 无 `input_provenance` / `evidence_id` 字段，`admitted` 规则仍只是 `bag_progress_sec <= 140.0`，所以不能从该审计推导实际来源身份或 unknown 拒绝率。

修订脚本重跑同一 attempt：`reconstructable_candidate_observations=130`、`header_ambiguous_candidates=223`、`candidate_windows_ge3=5`、`candidate_windows_ge3_timing_eligible=5`。数值不变，但语义已更正。

## 6. CPU / 回归结果

| 检查 | 结果 |
| --- | ---: |
| `scripts/test_dynamic_order_live_revision1.py`（B1..B4） | **4 / 4** |
| `scripts/test_dynamic_order_live.py`（原 10 场景） | **10 / 10** |
| `scripts/test_dynamic_order_design.py`（D1 回归，不重开验收） | **48 / 48** |
| `scripts/test_tm_n5_provider_priority.py` | **7 / 7** |
| py_compile（8 个改动/新增文件） | 通过 |
| window audit v2 重跑 | 130 / 223 / 5 / 5 |

命令均设置 `CUDA_VISIBLE_DEVICES=""`。CPU 检查只 fake 相机图像/深度输入与 GPU render 输出；没有 mock 被测的 `CameraProvider` 接纳、controller、D1 commit、真实 `DynamicVoxelMap`、`StopGate`、生产 candidate helper、生产 gate/publish helper、`ros_bridge` 缓存方法或启动校验 helper。

旧 10 场景未新增用例；仅其 CPU `FakeBridge` 增加 opt-in `return_binding` 兼容参数，以适配真实新 API 的 5 值返回，不改变原 10 项断言。

## 7. 明确不宣称

- 不宣称真实 GPU render 成本、0.1 s 可达性、ROS 端到端发布时延、动态确认率或 95% 服务已验证。
- 不宣称本地 `publish()` 返回是外部订阅者 ACK。
- 不宣称 130/223/5 是 actual matched-cloud provenance、实际 unknown 拒绝或逐 cell 3-hit。
- 不宣称低运动关键帧过滤外的静态相机/运动物体覆盖。
- 不宣称旧通用 `DynamicVoxelMap.update` 的任意直接调用已受保护；只审新入口与新开关。
- 不重开 D1/SVC-F/STOP/fixed40；未改 `plan.md`、旧报告、旧 review；未 commit/push。

## 8. 交付与可重放证据

目录：`output/s6/tmr_preflight/dynamic_order_live/revision1/`

- `before_edit/`、`before_edit_hashes.json`：本轮编辑前相关源码/旧报告/旧 review 与 hash。
- `minimal_fix.patch`：相对本轮编辑前快照的源码/测试/审计脚本最小修复。
- `full_patch_vs_original_dirty_baseline.patch`：相对首版原 dirty 基线快照的完整 patch；原基线缺失的新增文件按新增处理。
- `replay/before`、`replay/after`、`replay/replay_check.json`：从 before 重放最小 patch 后与当前文件逐字节比较。
- `results/cpu_revision1.json`、`results/cpu_revision1_output.txt`：四项新检查。
- `results/cpu_original10.*`、`d1_48_output.txt`、`n5_7_output.txt`：回归。
- `results/window_audit_revision1.json`：勘误后的审计。
- `hash_manifest.json`：程序生成的 sha256/字节数清单，不含自身与 stdout 文件。
