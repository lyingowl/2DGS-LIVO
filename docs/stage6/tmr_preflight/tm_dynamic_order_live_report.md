# SVC-D2：真实有序动态观测通道的生产接线与 CPU 验收

- 日期：2026-10-23
- 角色：Coder（生产代码 / CPU / 证据 / 任务增量）
- 输入：`plan.md` 末尾 SVC-D2、`tm_dynamic_order_design_revision2_review.md/json` 的 D1 最终裁定、`utils/dynamic_order.py`、唯一 SVC-R attempt 的 R4/Provider 账本
- 边界：未启动 ROS/GPU/bag/live/renderer/新真实实验；未改 `plan.md`、旧报告/review/审查/冻结包；未 commit/push；未重开旧 SVC-F/STOP/fixed40
- 证据目录：`output/s6/tmr_preflight/dynamic_order_live/`
- 交付报告：本文件

## 0. 先说结论

**新增的实际行为。** 新增默认关闭的 `--dynamic_order_live`：只有在冻结 split 解析完成且 `_append_accepted_camera` 真正接纳 train 帧之后，才用该帧与同一实际 matched cloud 的 `BoundaryLedger` 分类/`input_provenance` 生成不可变 admission/permission 并 offer 标量。pending 不保存 Camera；active 最多借用一个既有 train-window Camera 引用，不复制 image/depth/CUDA tensor。训练主进程每轮独立消费新事件：UID/evidence/map_epoch 完全匹配本轮已完成 render 时可复用，否则做一次 `torch.no_grad()` 独立 render；再由 D1 `commit_admitted_observation` 在共享 StopGate 下写入真实 `DynamicVoxelMap`。开启后旧随机动态 voxel 写入被跳过；关闭时原随机路径、N0 选帧与 RNG 不变。

**适用域。** 只覆盖 CameraProvider 实际接纳的 keyframe（且需要冻结 split、真实 R3 BoundaryLedger、共享 StopGate、LiDAR depth/provenance）。低运动过滤会在动态准入之前删除观测；静止相机观察运动物体可能没有合法 camera/cloud 观测。本通道不改变 keyframe 级筛选，也不声称解决该覆盖缺口。

**额外 GPU 成本。** 未知。独立 no-grad render 是真实新增工作；本轮无 GPU 实跑，不能给出 0.1 s 预算可达性、GPU 余量或吞吐上界。可复用本轮 render 只省掉额外 render，不改变训练选帧/RNG。

**生产接线 CPU 是否通过。** 是，CPU 接线验收 **10/10 通过**（`CUDA_VISIBLE_DEVICES=""`）；实际执行了 `scene.CameraProvider` 接纳 → controller offer → train-only UID lease → 生产 candidate helper → D1 controlled commit → 真实 `DynamicVoxelMap`/`StopGate` 路径。该结果只证明接线、拒绝/释放/锁序和审计边界，不证明实时性改善、动态确认率或 95% 服务。

## 1. 唯一 SVC-R attempt 的 available observation 审计

输入仅：

- `output/s6/tmr_preflight/service_runtime_r1/attempts/attempt_20261023T073003Z/ctl_s0/r4/events.jsonl`
- 同 attempt 的 `model/frame_identity_probe.jsonl`
- 同 attempt 的 `model/tmr_r3/inputs.sqlite3`
- 同 attempt 的 `bag_provenance.jsonl`

**未读 bag**，未按 3 hits / 0.5 s 推导全局硬频率。脚本：`scripts/s6_dynamic_order_window_audit.py`；机器结果：`results/window_audit.json`。

计数：

| 项 | 值 |
| --- | ---: |
| `accept_train` 事件 | 353 |
| split=train 的 accepted frames | 353 |
| 唯一 admitted record-level cloud provenance 的合法观测 | 130 |
| 不同合法 cloud source timestamp | 130 |
| 未绑定 LiDAR 的 accepted train | 0 |
| unknown/ambiguous cloud provenance | 223 |
| low_motion drops | 1456 |
| accepted train / (accepted train + low_motion) | 19.51% |

0.5 s 滑窗（以每个合法观测的 source time 为窗起点，`[t, t+0.5)`，不同 source timestamp 去重）：

| 指标 | 结果 |
| --- | ---: |
| 窗口数 | 130 |
| 窗口内不同合法观测数 min / median / mean / p90 / max | 1 / 1 / 1.354 / 2 / **3** |
| 窗口内跨度 min / median / mean / p90 / max | 0 / 0 / 0.109 s / 0.402 s / **0.4935 s** |
| 至少 3 个不同合法观测的窗口 | 5 / 130（3.85%） |
| 最大窗口 | start `1732437324.8490`，3 个观测，span `0.49324 s` |
| 相邻不同合法观测间隔 min / median / mean / p90 / max | 0.191 s / 0.695 s / 1.067 s / 2.276 s / 8.201 s |

解释边界：

- 这是“可用合法观测条件”，不是同一 voxel/cell 的 3-hit 命中证明；没有按 cell 反推。
- 130 个观测已按实际 split + 实际 accept_train + 实际 matched cloud 的 record-level provenance 唯一 admitted 过滤；223 个 accepted train 因 cloud provenance 不唯一/未知而保留 unknown，未放行。
- 0.5 s 内最多只有 3 个不同合法观测，且仅有 5 个窗口达到 3；不能据此推出全局固定采样频率，也不能保证任何 cell 在 0.5 s 内得到 3 hits。
- 相机静止/低运动时关键帧会被 `low_motion` 过滤，动态通道没有独立的 dynamic admission。若需要绕过 keyframe 筛选，必须另列 split/source/R3 合同并独立审核；本轮**没有**偷偷改变 N0 接纳。

## 2. 生产接线

### 2.1 显式开关与默认关闭

`train_slam.py` 新增：

- `--dynamic_order_live`：默认 `False`。
- `--dynamic_order_live_audit`：可选 trace 路径；默认 `<model>/dynamic_order_live/trace.jsonl`。
- `--dynamic_order_live_max_age_ms`：固定 100 ms；传入非 100 直接拒绝，不做扫参。

启用前置条件（启动即失败关闭，不静默降级）：

- 必须有真实 R3 `BoundaryLedger`；
- 必须启用共享 `--tmr_stop_gate`；
- 必须能从真实 bridge 取得 `cloud_topic` 作为 evidence stream；
- live audit 使用独占创建，不覆盖旧 trace。

默认关闭时 `dynamic_order_live is None`：不创建 controller/audit，不改变 Provider 接纳、N0 选帧、随机数或旧 `_voxel_update_step` 路径。

### 2.2 接纳与来源许可

`scene.CameraProvider` 改动：

- 新增可选构造参数 `dynamic_order_live`；新增 `attach_dynamic_order_live()`，用于 controller 构造完成后补接启动窗口内已接纳的 train 帧。
- `_ingest_loop_impl` 在 `_append_accepted_camera` 之后、**释放 `_cameras_lock` 后**调用 `_notify_dynamic_order`。
- `_notify_dynamic_order` 只传实际 `split`、`is_test_frame`、`history=False` 和实际 `accept_event='accept_train'`；异常被日志捕获并失败关闭，不杀 ingestion。
- 新增 `borrow_train_camera(uid)`：只在真实 `_train_cameras` deque 中按冻结 UID 查找，短持 `_cameras_lock`；test/history/已淘汰帧不会作为回退。

`DynamicOrderLiveController.note_camera_accepted` 使用真实字段：

| 许可项 | 来源 | 失败行为 |
| --- | --- | --- |
| accepted | 真实 `_append_accepted_camera` 之后的 `accept_train` | `not_accepted` |
| split | `_resolve_frame_split` 的冻结 split | `split_not_train` / `test_not_train` / `heldout_not_train` |
| history | 新接纳帧为 `False`；显式 history 调用拒绝 | `history_not_train` |
| occurrence | `cam.flow_occurrence_id` | `missing_occurrence` |
| frame UID | `cam.frame_uid` | `missing_frame` |
| camera source | `cam.header_ts` | `invalid_camera_source` |
| pair source | matched cloud evidence `pair_source_ts` | `invalid_pair_source` |
| provenance | `cam.lidar_input_provenance`（真实 matched cloud） | unknown/future/unclassified |
| classification | 真实 `BoundaryLedger.classify('cloud', {'input_provenance': ...})` | 仅 `admitted` 放行 |
| run/hash | ledger 的 `bag_run_id` / `bag_sha256` | `source_run_mismatch` / `source_hash_mismatch` |

没有任意布尔参数可直接放行；`accept_event` 由真实接纳分支传入，controller 再经 D1 `admit_train_frame` 复核。

### 2.3 pending/active 与 UID lease

| 状态 | 保存内容 | Camera 引用 | 释放路径 |
| --- | --- | --- | --- |
| pending | token/UID/evidence 标量 | 0 | 被替换、过期、claim 前 |
| active | token/UID/evidence/admission | 至多 1 个既有 Camera | 完成、空候选、过期、取消、lease 失败、render/commit 异常、`finally` |
| 审计 | 标量 JSONL + 512 行尾环 | 0 | terminal sidecar |

- pending 替换：D1 scheduler 的 `pending_replaced` 计数；旧 pending 被丢弃，不合并，不刷新原 receive 年龄。
- active 淘汰：`borrow_train_camera` 失败即 `lease_failed`，不清空 UID 后猜 bag record，也不回退 test/history。
- active 最多持一个既有引用；不复制 image/depth/GPU tensor；关闭/异常/正常路径均 `_release_camera()`。
- 所有 `poll` 退出路径都有 `finally: self._release_camera()`；`_finish_active` 也显式释放。

### 2.4 训练主进程消费与 render 复用

`training()` 在主循环每轮、选帧之前调用 `dynamic_order_live.poll(...)`：

- `poll` 只 claim 新事件，不依赖随机历史训练是否命中。
- 严格复用条件：Camera UID 完全相同、`evidence_id` 相同、`map_epoch` 相同、该 render 的 `complete_mono_ns` 不超过原 cloud recv + 100 ms。
- 不匹配则调用 `_dynamic_order_live_render`：真实 `render()` + `torch.cuda.synchronize()`，再用现有 `_build_residual_dynamic_mask` / `_compute_depth_dynamic_mask` / `_compute_dynamic_candidates` 生成候选；没有复制算法。
- 训练选帧、`viewpoint_stack`、概率调度、随机数均未改动；`note_training_render` 只记录候选/UID/evidence/epoch/完成时刻。

### 2.5 唯一 deadline 与 StopGate

唯一 deadline：`item.recv_mono_ns + 100_000_000`，来自原始 cloud receive，不是 camera 选择、render 提交或 map 写入时刻。

检查点：

1. `claim_next`：pending 超过原 recv + 100 ms 直接过期；
2. claim 后、borrow 后：再查 active age；
3. 独立 render 完成（真实 `torch.cuda.synchronize`）后：若已超原 recv + 100 ms，拒绝；
4. D1 `commit_admitted_observation` 在 map 锁内、真实 map 调用前再次校验 active/evidence/原 recv 年龄；
5. StopGate `run_guarded(..., allow_unbound=False)` 在 render 与 map 各独立过门。

StopGate kind：

| kind | 位置 | 完成证据 | C 后行为 |
| --- | --- | --- | --- |
| `dynamic_order_render` | 独立 render + `torch.cuda.synchronize` | 同步返回 | 开始前已过 C 则拒绝；开始后完成跨 C 记录 `completion_after_c`，但 map 不因此获准 |
| `dynamic_order_commit` | D1 controlled commit 内真实 `voxel_map.update` | 真实 map helper 返回 | map 前重新过门，C/D 后拒绝 |

GPU 不可抢占：render 已提交后不能收回；若完成跨 C，结果只用于审计/计数，不宣称预算达标；map mutation 必须独立再过 C。

### 2.6 旧路径禁止重复写

- `dynamic_order_live is not None` 时，训练循环不再调用 `_voxel_update_step`；只读 `dynamic_voxel_map.latest_observation_ts` 供既有发布路径使用。
- 新 map 写入只经 D1 `commit_admitted_observation`。
- 同一 evidence occurrence 再次 offer 被 D1 `duplicate_evidence` 拒绝；CPU 用例验证 map 只增加一次。
- 默认关闭时保留旧路径原样；本报告不宣称绕过新入口直接调用旧 `DynamicVoxelMap.update` 的任意调用方已受保护。

## 3. 锁序 / lease / 生命周期

| 阶段 | 持有的锁 | 等待对象 | 说明 |
| --- | --- | --- | --- |
| Provider 接纳 | 既有 `_cameras_lock`（可能加 R3 map_lock） | 无 GPU | 沿用原路径 |
| offer | 释放 Provider 锁后取 controller/scheduler 短锁 | 无 GPU/Gaussian | 只写标量状态 |
| claim | scheduler 锁 | 无 | pending→active |
| borrow | 短取 `_cameras_lock` | 无 GPU | 找到即返回，锁释放后才 render |
| 独立 render | `gaussians_lock`（RLock） | 真实 CUDA render/sync | 不持 Provider 锁 |
| map commit | `dynamic_voxel_lock`（R3/R4 时与 gaussians_lock 同一 RLock） | 真实 map CPU 写入 | 不持 Provider 锁，D1 再查 active/证据/年龄 |
| audit | audit 自锁 | 文件写 | I/O 失败只停止 trace，不穿透 map |

`pending` 不持 Camera；`active` 最多 1 个既有引用。异常、取消、淘汰、过期、空候选、完成均在 `finally`/`_finish_active` 释放。

## 4. 审计

`utils/dynamic_order_live.py::LiveOrderAudit`：

- 默认由 live 模式启用；独占创建 JSONL，不覆盖旧文件；
- 至多 **200,000 行 / 128 MiB**；
- 内存尾环 **512** 行；
- 独立 terminal sidecar 至多 **1 KiB UTF-8**，沿用 D1 的 `read_trace_terminal` 严格 complete 语义；
- 记录：offer/替换/接纳拒绝（含 unknown/future/test/history）、claim、pending/active 过期、lease 失败、reuse/new render、render 拒绝/异常、完成时刻/年龄、候选数、map commit/拒绝/异常、各阶段 cost ns、audit I/O 失败；
- 时间字段保留 `render_submit_mono_ns`、真实 `render_meta.complete_mono_ns`、`render_return_mono_ns`、`map_commit_start_mono_ns`、`map_commit_end_mono_ns` 及原 receive 年龄；发布仍沿既有 service probe，不把本地 write 返回冒充外部 ACK；
- 审计失败被 `_audit()` 捕获并计入 `audit_failures`，**不**中断 render/map；trace 失败在 terminal 中标记 incomplete。
- 不保存图像、depth、CUDA tensor 或逐 cell 历史索引。

边界：`DynamicOrderAudit`（D1）保持不变；D2 使用独立 live audit，二者都不改变旧 `DynamicVoxelMap` API。

## 5. CPU 验收

命令：

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
  scripts/test_dynamic_order_live.py \
  --json output/s6/tmr_preflight/dynamic_order_live/results/cpu_results.json
```

结果：**10 passed / 0 failed / 10 total**（`results/cpu_results.json`、`results/cpu_output.txt`）。

覆盖：

1. 真实 `scene.CameraProvider` ingest/accept → offer → lease → 生产 candidate helper → D1 commit；同 evidence 第二次被 `duplicate_evidence` 拒绝，map 只写一次。
2. split=test 与真实 unknown cloud provenance 失败关闭，不写 map。
3. history 帧即使 split=train/许可有效也拒绝。
4. pending 替换不持 Camera/ref；旧观测不复活；过期不写 map。
5. render 在 C 前开始、CUDA 完成跨 C：render 完成记录后 map 仍被 StopGate 拒绝；GPU completion 失败拒绝并释放。
6. 空候选/遮挡 unknown 清 active 不写 map；后续新 evidence 仍可写；注入 audit 写失败不影响 map。
7. 同一 evidence occurrence 最多一次 map update。
8. 严格 UID/evidence/epoch 复用训练 render；epoch 不匹配走独立 render。
9. 已淘汰 UID lease 失败，不写 map，不泄漏 Camera 引用。
10. 默认关闭：Provider 不被 controller 改动，显式 disabled controller 不 offer。

只 fake 了 CPU 允许的相机图像/深度输入与 GPU render 输出；没有替换被测的 `CameraProvider` 接纳、controller、D1 commit、真实 `DynamicVoxelMap`、`StopGate` 或生产 candidate helper。

附：D1 套件复跑 **48/48** 与 N5 Provider 回归 **7/7** 通过；未扩旧测试集。

## 6. 证据、dirty 基线与可重放增量

目录：`output/s6/tmr_preflight/dynamic_order_live/`

- `baseline/git_status.txt`、`baseline/git_diff_tracked.patch`、`baseline/untracked.txt`：编辑前真实 dirty 状态与 tracked diff。
- `baseline/files/`：编辑前相关源码/配置快照（含 `scene/__init__.py`、`train_slam.py`、`utils/dynamic_order.py`、`utils/evidence_clock.py`、`utils/stop_gate.py`、`utils/tmr_boundary.py`、`ros_bridge.py`、`gaussian_renderer/__init__.py`、`plan.md`、`AGENTS.md`、N5/D1 测试等）。
- `task_increment.patch`：相对上述 dirty 基线的五文件最小增量（2 改 + 3 新）。
- `replay/before`、`replay/after`、`replay/applied`、`replay/patch_apply.txt`：从 before 重放 patch，五个文件逐字节等于当前树。
- `source_snapshot_after/`：修改后源码快照。
- `results/window_audit.json`：第 1 节机器结果。
- `results/cpu_results.json`、`results/cpu_output.txt`：CPU 10 项。
- `hash_manifest.json`：程序生成的 sha256/字节数清单（不含清单自身和 stdout）。
- `delivery.md`：简短交接。

## 7. 明确不宣称

- 不宣称实时性/0.1 s 预算改善、GPU 余量、动态确认率或 95% 服务通过。
- 不宣称静止相机/运动物体在 low-motion 过滤下已有覆盖；若需独立 dynamic admission，必须另列 split/source/R3 合同并独立审核。
- 不宣称 130 个合法观测等价于任何 cell 的 3-hit 命中。
- 不宣称 unknown provenance 根因已定位，或 test/history/unknown 可借新通道放行。
- 不宣称任意绕过新入口的旧 `DynamicVoxelMap.update` 调用已被保护。
- 不重开 SVC-F/STOP/fixed40；未改 `plan.md`、旧报告、旧 review、冻结包；未 commit/push。
