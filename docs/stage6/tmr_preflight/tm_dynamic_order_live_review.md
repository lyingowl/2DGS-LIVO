# SVC-D2 生产接线独立复核

- 日期：2026-10-23
- 复核对象：`docs/stage6/tmr_preflight/tm_dynamic_order_live_report.md`、`output/s6/tmr_preflight/dynamic_order_live/` 的五文件增量、dirty baseline、hash manifest、replay、window audit 与 CPU 结果
- 边界：仅审本轮 SVC-D2 增量；未重开 D1/SVC-F/STOP/fixed40 旧验收；未启动 ROS/GPU/bag/新真实实验；未修改源码、`plan.md`、旧报告/审查/冻结交付
- 证据目录：`output/s6/tmr_preflight/dynamic_order_live_review/`
- 结论：**production_wiring_ready=false；cpu_contracts_ready=false；report_usable=false（内容可在本 review 勘误后合读，`report_with_errata_usable`）；real_gpu_budget_validated=false**

本复核先复核提交证据本身（10/10 CPU、D1 48/48、N5 7/7、41 项 hash、五文件 replay），再针对本轮生产接线的三个具体剩余风险做 CPU 反例。10/10 提交套件确实通过，但它没有覆盖“新证据 commit 后的独立 gate/publish”“offer→claim 并发交接”和“depth/evidence 与 provenance 同一实际 cloud”这三项；因此不能据此得出生产接线可用。

## 1. 提交证据复核（通过部分）

### 1.1 增量范围与重放

`task_increment.patch` 只涉及五个文件：2 改 + 3 新。

| 文件 | before sha256 | after/current sha256 |
| --- | --- | --- |
| `scene/__init__.py` | `2d0b7a56…42506b` | `75015a82…f51887` |
| `train_slam.py` | `2ba925f1…c94f08` | `0d7004c8…dab4c7` |
| `utils/dynamic_order_live.py` | 新增 | `e5098150…e0274` |
| `scripts/test_dynamic_order_live.py` | 新增 | `047572ba…54ba4` |
| `scripts/s6_dynamic_order_window_audit.py` | 新增 | `f93f9e6f…2ea58` |

独立把 `replay/before` 复制到 `/tmp`，按 `patch -p1` 应用后，五个文件与当前树、`replay/after` 三者逐字节一致；`replay/replay_check.json` 的结论可复现。`hash_manifest.json` 列出 41 个文件，独立重算 sha256/字节数全部匹配（0 个坏项）；清单按约定排除自身和 stdout 派生文件。dirty baseline 的 `baseline/files/scene/__init__.py`、`train_slam.py` 与 `replay/before` 同 hash，说明增量确实相对编辑前 dirty 状态。

### 1.2 机器结果

- `scripts/test_dynamic_order_live.py`：独立复跑 **10 passed / 0 failed / 10 total**，`CUDA_VISIBLE_DEVICES=""`；`results/cpu_results.json` 可复现。
- `scripts/test_dynamic_order_design.py`：**48/48**，用于确认 D1 合同未被本增量破坏；不重开 D1 验收。
- `scripts/test_tm_n5_provider_priority.py`：**7/7**，N5 provider 回归通过。
- `results/window_audit.json`：独立重跑数值与提交一致（见 4.2；但语义需勘误）。

这些结果说明“提交的 10 个场景”和旧回归通过；不说明 0.1 s 真实预算、GPU 成本、发布独立性或来源绑定原子性。

## 2. 阻断项

### D2-B1（阻断，生产接线）：新 commit 后没有独立 gate/publish，动态输出仍由旧训练分支的时间与 `continue` 决定

**位置。** `train_slam.py:4110-4116` 在每轮选帧前调用 `dynamic_order_live.poll()`；唯一的生产 ROS 发布在 `train_slam.py:5120-5195`，实际发送是 `5178` 的 `dynamic_voxel_pub.publish(...)`。`poll`/`utils/dynamic_order_live.py` 只做 claim、render、commit，没有任何 publish 调用（独立检查 `live_controller_has_publish_call=false`）。发布块位于训练 render/backward/optimizer 之后；AUX unknown/future 的 `continue`（`4296`、`4311`）和“无相机” `continue`（`4154`）都位于 poll 之后、publish 之前。

**后果。** 新观测在 poll 中可已成功写入真实 `DynamicVoxelMap` 并 confirmed，但该轮若走 AUX skip 或没有完成训练块，就不会发布；若训练慢，publish 时的 `publish_mono_ns` 已经远晚于原 cloud receive，`_select_frontend_voxels_evidence` 的 0.1 s gate 会把这个已 confirmed 的组清空。也就是说，动态 map 的 commit 顺序已经独立，但“可见动态输出”仍受旧随机训练/辅助深度分支支配，和 D2 要消除的旧路径耦合没有完全切开。报告第 180 行“发布仍沿既有 service probe”其实已承认这一依赖；这不是仅措辞问题。

**独立正例（CPU，不是实际预算）。** `dynamic_order_live_review/independent_checks.py` 用真实 `CameraProvider` 接纳三次不同 header/evidence 的 train 帧，控制器三次 `commit_accepted`，真实 `DynamicVoxelMap` 得到 300 个 confirmed cells；随后直接调用生产 `_select_frontend_voxels_evidence` 得到 `gate_reason=null`、`publish_age_sec=0.005`、`frontend_clock_safe=true`，再由生产 `_dynamic_voxel_cloud` 构造 300 点消息并经 fake publisher 本地 publish 一次。说明“3 次新证据→真实 confirmed→生产 gate→本地 publish”这条链在 CPU 上可成立；当前代码只是没有在 commit 后调用它。

**最小修复建议。** 把 `5120-5195` 的发布段抽成可复用函数（在 `dynamic_voxel_lock` 内取 `confirmed_with_evidence`/`latest_source_evidence`，释放锁后 gate、组消息、publish；异常计数不穿透 map），在 `poll()` 返回 `commit_accepted` 后立即调用；至少要在 `4296/4311/4154` 的 `continue` 之前调用，且不要依赖 `iteration % publish_interval` 才发布。发布必须是新观测 commit 后的独立路径，不能用“下一轮训练正常完成”兜底。仍需真实 GPU/ROS 冻结实验才能验证 0.1 s。

### D2-B2（阻断，并发/审计）：offer 返回后、admission/evidence 入表前的 claim 会丢失合法观测、丢失审计观测身份并留下无界表项

**位置。** `utils/dynamic_order_live.py:392-420`：`note_camera_accepted` 先 `scheduler.offer(...)`，offer 已经把 pending 暴露给主线程；随后才在 `with self._lock` 写 `_admission_by_token[token]` / `_evidence_by_token[token]`。`poll()` 在 `518-560` 先 `claim_next`，再读这两个 dict；如果 claim 落在 offer 返回与入表之间，`admission is None`，走 `admission_not_permitted` 并 `_finish_active`。offer 的审计行又在 `412-414` 用 `scheduler.snapshot().get('pending')` 取观测；此时 pending 已被 claim，`observation=None`，审计只剩 admission，没有 token/occurrence/evidence identity。

**独立反例（确定性交错，不是新 ROS 运行）。** `independent_checks.py::scenario_offer_claim_interleaving` 在 `scheduler.offer` 返回后、`note_camera_accepted` 入表前调用一次 `poll`：
- `note_result.accepted=true`，但 `poll_in_window.reason=admission_not_permitted`；
- `map_total_updates=0`，合法观测被丢弃；
- `offer_audit_observation_identity_missing=true`（offer 审计行没有 `token/frame_occurrence/frame_uid/evidence_id/cloud_source_ts`）；
- `pending_after=null`、`active_after=null`，但 `admission_maps_after=1`、`evidence_maps_after=1`，表项无人清理，反复交错会无界增长。

**最小修复建议。** 将“offer + admission/evidence 入表”放在同一个临界区，并让 `poll` 的“claim + 读取 admission/evidence”使用同一把控制器/调度器锁；或让 scheduler 的 `offer` 直接接收/保存 admission payload 并返回已构造的 `DynamicObservation`，`poll` 从同一原子结果读取。审计 offer 行必须使用该返回的完整 item，而不是事后 snapshot。另在 `admission is None` 路径清理 token 表项并计数，避免泄漏。

### D2-B3（阻断，来源绑定）：depth/evidence 与 `cam.lidar_input_provenance` 是两次独立最近云查询，缓存更新时可混用不同 cloud

**位置。** `scene/__init__.py:726-753` 先调 `get_lidar_depth_with_metadata(query_ts=...)` 得到 depth/`cloud_ts`/`lidar_evidence`，随后单独调 `get_lidar_provenance(query_ts=...)` 得到 `cam.lidar_input_provenance`。`ros_bridge.py:801-805` 与 `762-768` 各自在 `_pc_cache_lock` 内做一次独立的 `min(self._pc_cache, key=abs(ts-query))`；`_pc_callback_impl` 会在 `726-729` 向同一个 cache 追加新 cloud。两次调用之间没有共同的 `best`/evidence 绑定。

**独立反例（实际 `ros_bridge` 方法，CPU）。** `independent_checks.py::scenario_provenance_lookup_mix` 在 cache 中放 cloud A（`ts=100.00`，provenance `PROV_A`）；第一次 depth/evidence 查询返回 `evA/100.0`；随后按真实缓存追加 cloud B（`ts=100.03`，`PROV_B`）；第二次 provenance 查询返回 `PROV_B`。结果 `same_record=false`：同一个 camera 的 depth/evidence 来自 A，而 admission 的来源许可来自 B。这不是“时间接近”或 caller 声称同一可以补证的；source permission 可能为 B 放行、实际写入 A 的 evidence。

**最小修复建议。** 在 `get_lidar_depth_with_metadata` 同一次 cache 快照中一并返回 `best.get('input_provenance')`（或把 provenance 放进返回的 evidence record），`scene` 只使用这一次返回值，删除第二次 `get_lidar_provenance` 调用；如果保留单独 API，至少要求传入 `evidence_id`/`cloud_ts` 做精确匹配并返回 `None`，不能重新做最近邻。CPU 反例应覆盖“同一 header 不同消息”和“查询间追加更近消息”两种。

### D2-B4（阻断，启动合同）：`--dynamic_order_live` 未要求冻结 split；缺失时不会启动拒绝，而是所有 offer 静默 `split_not_train`

**位置。** `train_slam.py:3748-3760` 只检查 R3 `BoundaryLedger`、`--tmr_stop_gate`、bridge `cloud_topic`；没有检查 `camera_provider._identity_split` 或 `--tmr_identity_split`。`scene/__init__.py:441-449` 在 `_identity_split is None` 时返回 `(None, 'legacy_arrival_count')`；`note_camera_accepted` 以 `split=None` 调 `admit_train_frame`，命中 `split_not_train`（D1 `utils/dynamic_order.py:299-301`）。因此 live 模式可以在没有冻结 split 的配置下启动，所有观测都被拒绝；审计能看到拒绝原因，但启动本身没有 fail closed。

**最小修复建议。** live 启动时显式要求冻结 split（`camera_provider._identity_split is not None` 或 `--tmr_identity_split` 非空），否则 `SystemExit`；同时在报告“启用前置条件”中列出 split，而不是只列 R3/StopGate/stream。此条不改变“无 split 不写 map”的拒绝结果，但避免把配置错误伪装成“运行中全部不合格”。

## 3. 已核通过 / 未发现问题的部分

- **默认关闭与 N0：** `--dynamic_order_live` 默认 `False`；默认 `dynamic_order_live is None`，不创建 controller/audit，不改变 `viewpoint_stack`、RNG、概率调度或旧 `_voxel_update_step` 路径；10/10 的 default-off 场景通过。`train_slam.py` 的增量只在新开关为真时改变旧 voxel 写入。
- **真实 train 接纳后 offer：** `_append_accepted_camera` 之后、释放 `_cameras_lock` 后才 `_notify_dynamic_order`；test/history/held-out 由 D1 admission 拒绝；真实 Provider 正例写入一次 map，重复 evidence 被 `duplicate_evidence` 拒绝。
- **lease/eviction/finally：** `borrow_train_camera` 只查 `_train_cameras`，不回落 test/history；pending 不持 Camera；`poll` 的 `finally: self._release_camera()` 覆盖正常/异常/过期/lease 失败；`_release_camera` 只取控制器锁，不持 Provider 或 Gaussian 锁。淘汰 UID 的 CPU 场景通过。
- **原 receive 年龄：** deadline 取 `item.recv_mono_ns + 100 ms`；claim、borrow 后、render 完成、D1 commit 内重复校验；pending 替换不刷新原 recv；CPU 过期/跨 C 场景通过。
- **StopGate/真实完成：** render 与 commit 分别过 `dynamic_order_render`、`dynamic_order_commit`；`run_guarded(..., allow_unbound=False)`；生产 render 使用 `render()` + `torch.cuda.synchronize()`，commit 在 map 前重新过门。CPU 覆盖 render 跨 C 后 map 拒绝、GPU completion 失败拒绝；但这是 CPU 模拟，不是实际 CUDA 预算验证。
- **C 后无新 map：** commit gate 在 C/D 后拒绝；CPU 跨 C 场景 `total_updates=0`。
- **开启后旧随机写禁用：** live 时 training 只读 `dynamic_voxel_map.latest_observation_ts`，不再调用 `_voxel_update_step`；新写只经 D1 controlled commit。报告已明确不保护绕过新入口的直接 `DynamicVoxelMap.update` 调用。
- **reuse 缓存：** `_last_reuse` 只保存 UID、evidence id、map epoch、完成时刻和 CPU candidate numpy 数组，不保存图像/depth/CUDA tensor；严格匹配 UID/evidence/epoch，epoch 不匹配走独立 render。10/10 覆盖。
- **审计有界/错误不穿透：** `LiveOrderAudit` 200,000 行/128 MiB、512 行尾环、terminal ≤1 KiB、独占创建；审计 I/O 失败被 `_audit` 捕获并计 `audit_failures`，不阻断 map；CPU 注入写失败场景通过。注意 D2-B2 的 admission/evidence 表泄漏不是 audit trace 本身。
- **启动缺 R3/StopGate/stream：** 三者分别 `SystemExit`（`3748-3760`）；但 split 缺失未拒绝，见 D2-B4。

## 4. available-observation 审计的语义复核

### 4.1 脚本没有把 camera header 当 actual cloud source

`scripts/s6_dynamic_order_window_audit.py:122-127` 先要求 `lidar_depth_bound` 且 `lidar_cloud_ts` 有限，然后用 probe 的 `lidar_cloud_ts` 匹配 `bag_provenance.jsonl` 的 `header_time_sec`；`camera_header_ts` 只写进输出记录，不用于匹配。因此“把 camera header/query fallback 当 actual cloud source”这一具体怀疑不成立。

### 4.2 但“唯一 header = 实际 matched cloud”仍是重建，不是实际来源身份

脚本的 `legal` 条件是 `len(candidates)==1 and len(admitted)==1`（`142-147`），`admitted` 只是 `bag_progress_sec <= 140.0`（`53-54`），没有检查 run/hash、没有检查 `BoundaryLedger.classify` 的实际返回，也没有检查 probe 记录的 `input_provenance`/`evidence_id`。实际 `frame_identity_probe.jsonl` 没有 `input_provenance` 或 `evidence_id` 字段（独立检查 `probe_frame_has_input_provenance_field=false`）。

因此本轮只能支持：

- **130**：probe 的 matched-cloud source time 与 bag 日志中唯一同 header 记录的“可重建候选”数量；它是候选机会的上限口径。
- **223**：同 header 有 2–3 条候选记录（`bag_duplicate_headers=1432`）的“header 歧义候选”数量；现有日志不足以证明每次 production `get_lidar_provenance` 都真实返回 unknown，不能把它写成“真实 provenance 拒绝”的已证数量。
- **5/130**：0.5 s 内至少 3 个不同候选 source time 的可用性窗口；不是同 cell 3-hit，也不是实际合法匹配计数。

独立重跑仍得到 130 个唯一-header 候选、223 个 header 歧义候选、5-of-130 个“≥3”可用性窗口；在 5 个“≥3”窗口中，span 分别为 0.399/0.403/0.493/0.493/0.493 s，最小相邻间隔均 >0.19 s，所以即使补上 `min_dt=0.01`、`minspan=0.05` 也仍是 5 个；但脚本本身没有编码这两项（`minspan_0_05_applied_in_script=false`、`mindt_0_01_applied_in_script=false`），窗口边界是 `[t,t+0.5)`，而 `DynamicVoxelMap._is_confirmed` 用的是 `[latest-0.5,latest]` 加阈值。结论仍是“可用观测条件”，不能升级为 cell 命中或饥饿结论。

### 4.3 报告勘误（不改变本轮无实跑的事实）

1. 报告第 37–58 行把 130 称为“唯一 admitted record-level cloud provenance 的合法观测/已按实际 matched cloud 过滤”；应改为“由 probe source time 与 bag 唯一 header 可重建的候选观测”，并把 223 改为“header 歧义候选，实际 production provenance 未在现有 probe 中逐帧记录”。这不是要求重跑；只改报告/审计口径。
2. 报告第 101 行“provenance = cam.lidar_input_provenance（真实 matched cloud）”应加限定：当前实现是第二次独立最近云查询，D2-B3 未闭合前不能声称与 depth/evidence 同一实际 cloud。
3. 报告第 180 行“发布仍沿既有 service probe”应明确为“发布仍依赖训练后段，D2-B1 未闭合”，不能作为生产接线完成的证明。
4. 报告第 200 行 CPU 正例只到 `D1 commit`；应补注“未覆盖 confirmed→生产 gate→本地 publish 的正例”和“未覆盖 offer/claim 交错”。
5. 5/130 的口径应写成“≥3 个不同候选 source time 的 0.5 s 可用性窗口”，并注明脚本未编码 min_dt/minspan；本轮数据补算后仍为 5，但不因此变成同 cell 3 hits。

这些是报告/审计语义勘误；D2-B1/B2/B3/B4 是代码/接线阻断，不能只靠改文字关闭。

## 5. 独立反例与证据

- 脚本：`output/s6/tmr_preflight/dynamic_order_live_review/independent_checks.py`
- 机器结果：`independent_checks.json`、`independent_checks_stdout.txt`
- 提交套件复跑：`cpu_10_rerun.txt`、`d1_48_rerun.txt`、`n5_7_rerun.txt`
- window audit 重跑：`window_audit_rerun.json`
- 提交 hash/replay：`output/s6/tmr_preflight/dynamic_order_live/hash_manifest.json`、`replay/replay_check.json`

反例摘要：

| 检查 | 结果 |
| --- | --- |
| 3 次新证据→confirmed→生产 gate→fake local publish | 3 次 commit、300 confirmed、`gate_reason=null`、`publish_age_sec=0.005`、1 次本地 publish（CPU fake；不证明真实 0.1 s） |
| offer→claim 交错 | `admission_not_permitted`、0 map update、offer 审计缺观测身份、admission/evidence 表各残留 1 项 |
| depth/evidence 与 provenance 原子性 | depth/evidence `evA/100.0`，provenance 第二次查询返回 `PROV_B`，`same_record=false` |
| 发布路径静态控制流 | poll 在 `4112`，唯一 publish 在 `5178`；AUX continue `4296/4311`、无相机 continue `4154` 均在 publish 前；controller 无 publish 调用 |
| window audit | 130/223/5 为可重建候选；probe 无实际 provenance/evidence 字段；min_dt/minspan 未在脚本编码 |

## 6. 明确不宣称

- 不宣称真实 GPU 成本、0.1 s 可达性、95% 服务或动态确认率已经验证；本轮没有真实 ROS/GPU/bag 实跑。
- 不宣称 5/130 或 130/223 是实际 matched-cloud provenance 计数，更不据此推任何 cell 三次饥饿。
- 不宣称旧通用 `DynamicVoxelMap.update` 的任意直接调用已被保护；只审新入口和新开关。
- 不重开旧 SVC-F/STOP/fixed40，不修改旧交付、源码、`plan.md`；本 review 只新增复核文档与证据。
