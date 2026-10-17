# SVC-D1：独立有序动态观测设计与 CPU 原型

## 工程结论

**建议 D2 将独立动态观测入口接在 `CameraProvider._ingest_loop` 完成真实 camera↔cloud 配对之后，而不是接在随机训练视角选择器上。** 该接点已有每个 Camera 的 `flow_occurrence_id`、`header_ts`、`lidar_query_ts`、已匹配 `lidar_evidence` 和 LiDAR depth；它能把“真实新观测最多消费一次”与 N0 的随机历史训练取样分离，直接消除已证实的旧/重复训练视角与动态 map 单调时钟之间的接线冲突。它**不能**证明 0 confirmed 的唯一根因，也不证明动态候选质量或服务及时性已改善。

候选点不是在相机接收时就存在：当前 residual/depth mask 和 3D backprojection 只在训练循环选中该 Camera、完成 GPU `render()` 后生成。只有恰好选中同一个新 occurrence 时，才可复用那次真实训练渲染；任何历史随机视角的旧产物都不是及时新产物。未选中时，要么另做一次该新 Camera 的 GPU render，要么改变 N0 的训练选择；两者都不是免费操作。现有证据没有可用 GPU 余量，且 SVC-R 的 95% 服务门为 **1.7804%（失败）**，新增 GPU 成本及其对 0.1 s 发布预算的影响均为**未知**。因此本轮只落地默认关闭的调度/审计 helper 与 CPU 原型，**不接 live loop，不声称完整 GPU 生产路径已落地**。

## 生产接点核查与推荐接线

现有路径（必要源码核对）：

1. `ros_bridge.py::_pc_callback_impl` 在点云进入队列前记录唯一 `evidence_id`、同进程 `recv_mono_ns`、clock domain、stream id、cloud header source time 和 flow occurrence。消息 header 不应被改写。
2. `scene/__init__.py::CameraProvider._ingest_loop` 在 camera 被接受前调用真实 `get_lidar_depth_with_metadata()`；返回的 evidence 带最近 cloud 的 source time 与实际 camera query (`pair_source_ts`)。`lidar_evidence` 是绑定到 Camera 的原始 receive 证据，选择/复用 Camera 不会刷新 receive 年龄。
3. `train_slam.py` 的 N0 循环从相机 stack 随机抽取历史视角；仅在选中后调用 renderer，再生成 residual/depth mask、候选点并调用 `_voxel_update_step`。因此随机选择不是独立新证据队列。

推荐 D2 事件流：

```text
已接受 Camera + 实际最近 cloud 配对
  → source-permission / evidence / pair 合同核验
  → scheduler.offer(frame occurrence + UID + 标量时钟/身份)
  → 1 active + 1 pending（新 pending 可替换旧 pending）
  → claim 时按原 recv_mono_ns 再查 0.1 s 年龄
  → 由 UID 即时解析 Camera；不在 scheduler 缓存 Camera / image / depth / GPU tensor
  → 同 occurrence 的新 render 或严格匹配的本轮训练 render
  → 现有 candidate helper → 现有 DynamicVoxelMap → 现有 publish gate
```

pending 替换是明确丢弃，不合并、不重打时间戳、不刷新年龄；替换前已登记的 source/receive/pair watermark 不回退，所以被替换事件及更旧事件不能重放。重复 cloud header（即使 evidence/message ID 不同）按严格 source advancement 拒绝，不会混成多个 hit。scheduler 每 cloud stream 只保留固定 4,096 个 evidence ID 用于防止近期 ID 被改时间戳重放；满时逐出最旧 ID 并计数，不是无界 seen 集合。被逐出的**原样**证据仍被全局严格 source/receive/pair watermark 拒绝；若上游在逐出后违规复用 ID 且伪造递增时间，D1 不提供密码学身份保证，须由 receive helper 的不可变 identity 合同阻断。

### 阈值与许可合同（保持冻结）

| 项 | D1/D2 处理 | 明确禁止 |
|---|---|---|
| camera↔cloud | 必须来自现有实际最近邻配对；`pair_source_ts` 精确等于 Camera 的实际 `lidar_query_ts`；cloud source 与 pair 距离仍由既有 `validate_evidence` / 0.1 s 合同校验 | 用 bag record 到达顺序补配对；把 `header_ts`、`recv_ts`、cloud source、host monotonic 混算；改 header |
| 来源许可 | D2 必须先经现有 source/provenance 许可路径；helper 默认 `source_permitted=False`，unknown、缺关联或拒绝均 fail-closed | 以动态候选存在或 scheduler 顺序正确作为来源许可；直接放行 unknown |
| 新证据消费 | cloud source、cloud receive monotonic、pair source、camera source 均严格递增；一个 active、一个 pending；每个进入 pending 的事件只会 claim 一次 | 旧相机复用、同 header 不同消息累计、重复消费、重 stamp |
| freshness / map | pending/active 在提交前沿原 cloud receive 单调时钟检查 0.1 s；`DynamicVoxelMap` 保留 3 hits、0.5 s observation/age window、0.01 s 最小 dt、0.05 s 最小 span；发布 gate 保留 0.1 s publish / LiDAR 配对和 0.5 s source age | 为获得确认而放宽次数、窗口、年龄或发布门；用过期 pending 更新 map |
| 生命周期 / 停止 | Camera UID 无法在 provider 当前有界窗口解析时拒绝；停止 gate 拒绝后不写 map；停止协议、deadline、margin 不变 | 为 pending 保留图像副本；C 后新写；延长预算 |

Camera `header_ts` 与配对 query `lidar_query_ts` 是两个分别记录的源时间字段。`time_alignment_mode=offset` 下二者可以不同；只要求 evidence 中的 `pair_source_ts` 等于实际 query，不把 header 当 query。CPU 测试覆盖此分离。

## 锁序、StopGate 与未来接线表

| 顺序 / 状态 | D2 接线要求 | 当前状态 |
|---|---|---|
| 1. Camera ingest | 在现有 Camera 生命周期/匹配代码中取 occurrence、UID、source/query 与 cloud evidence；不持有 Gaussian writer lock 时 offer 标量元数据 | **未接入** |
| 2. 取 active | claim 一个 UID；在短暂 provider 查询中解析 Camera，释放 provider lock；Camera 只由 active 工作临时持有，不复制/缓存其图像 | **未接入**；provider 当前没有面向此 scheduler 的消费通知/UID pin API，D2 需决定最小 API |
| 3. GPU 工作 | 先 `gaussians_lock`，再在该锁内 `StopGate.try_begin(dynamic_observation, allow_unbound=False)`；提交 render 前后检查 immutable receive age；将 render、candidate 及必要 map 写作为一个受控工作单元 | **未接入**；要验证 admission 与 GPU 完成生命周期，不得把 host enqueue 当 GPU completion |
| 4. map 写入 | 在 Gaussian lock 下按现有路径取得 `dynamic_voxel_lock`（R3/R4 时它与 Gaussian lock 共用；否则按既有调用顺序），再次检查年龄/StopGate 后调用原 `DynamicVoxelMap.update`；不复制 map 算法 | **未接入** |
| 5. 完成/发布/审计 | CUDA 完成证据后完成 gate；仍走原 confirmed-cell 与 publish gate；持久化候选行，审计写入成本单独累计 | CPU audit 已实现；生产连接**未接入** |

避免在持有 Gaussian lock 时等待 CameraProvider 锁：先用 UID 查询/短暂取得 active Camera，再取 writer lock；若 Camera 已被窗口淘汰则拒绝，不做图像 pin。render/map 工作的 StopGate admission、共享锁内写入和真正 CUDA completion 需要 D2 由独立 Reviewer 核查。本设计不改变 N0 训练选帧、随机数或 optimizer 策略。

## GPU 复用与预算风险

| 情况 | 是否能复用 | 预算含义 |
|---|---|---|
| 本轮训练恰选中新 occurrence，render Camera UID、map epoch 与 evidence 全匹配 | 可以复用**本轮** `render_pkg` 中的 `surf_depth`、`rend_alpha` 和 residual；必须在本次 render 下游立即关联到该 event | 无第二次 rasterizer 调用，但 candidate/backprojection、map update、trace 仍有成本；匹配命中率未知 |
| 新 occurrence 未被 N0 随机训练选中，或只找到旧训练产物 | **不能复用**；旧 render 不代表新 Camera/当前 map | 需要一次新的 GPU render（以及 residual/depth candidate）；或者修改训练选择。渲染成本、GPU 排队、锁等待、质量/吞吐影响目前均未知 |
| pending 被更新替换或 active Camera 已从 provider 淘汰 | 拒绝并计数 | 不缓存图像；可能降低动态覆盖，必须作为分母报告 |

唯一可接受的事件工作 freshness 预算来自现有 0.1 s receive/publish 合同：原始 cloud `recv_mono_ns` 到有效处理/发布，不重置起点。source age 仍为 0.5 s；相机 stale 仍 4 s；R4 deadline 及 0.5 s StopGate margin 不变。当前无证据显示存在可消费的额外 0.1 s GPU 预算；SVC-R 服务门失败意味着**不能声称有 spare capacity**。新增渲染很可能与 N0 training 争用同 GPU 与共享锁，是否能满足 0.1 s 必须在另行批准的 SVC-D2 真实预算验证中测 raster、queue、lock、candidate、voxel、publish 延迟，报告候选全分母及漏/替换事件；D1 不启动该验证。

## 有界关联审计

`utils/dynamic_order.py::DynamicOrderAudit` 默认关闭，配置边界如下：

- 固定 key counters 与固定 reason keys；内存尾环最多 512 行；scheduler 另有每 stream 4,096 个 ID 的有界 replay guard，不保留逐 cell 历史索引。
- 每条 occurrence 最多 64 个 touched-cell 摘要，含 cell key、window/total hits、首末 source ts、span；超过 64 时保留 `cell_summary_total` 与 truncated 标志。map 自身仍是唯一 cell 算法/状态源。
- 持久 JSONL 上限 200,000 行或 128 MiB，先到即停止明细追加并置 `trace_incomplete=1`；不以尾环代替全量。记录 candidate frame/occurrence、camera/cloud source、receive monotonic、pair/evidence/stream/domain、许可、cell hit/span、accept/reject 与原因、gate/publish 时刻和可得年龄。
- 同时累计 `record_cost_ns_total/max` 与真实 JSONL `file_write_ns_total`；生产记录开销必须在延迟预算中单列。无图像、depth、Gaussian/CUDA tensor 缓存。

CPU smoke 的三行审计微测共写两行、1,443 bytes，第三行触发 `trace_incomplete`；本环境三次记录总计约 0.125 ms、单次最大约 0.072 ms、两行文件写总计约 0.021 ms。它只测 Python helper 的小型审计行，不是生产吞吐上界，也不证明实时开销可忽略。

## 来源 unknown：按 occurrence 定位（不推断根因）

只检查 SVC-R 指定 attempt 的 R4 occurrence。`cloud:7` 与 `cloud:8` 的 received occurrence 分别在 event 12/17，source header 同为 `1732437229.8635304`，却是不同 occurrence；对应实际点数为 8,492 与 1,657。两条首个 `cloud_received` payload 的 `source_publication_time`、`bag_progress_sec`、`provenance_scope` 已均为 null；随后各自正常出现 enqueued/dequeued，再分别以 `unknown_provenance` 结束（event 24/26）。

因此这两个实例在**最早持久记录的 bridge receive/provenance lookup 边界**就已经是 unknown；该 lookup 在 `ros_bridge.py::_pc_callback_impl` 中调用 `BagRecordProvenanceReader.next(topic, header_ts)`，早于 queue。现有 occurrence 没有记录 `next()` 返回 null 的细分原因，故只能定位“首次可观察 unknown 在 lookup 输出”，不能判定是 sidecar 尚不可见、header 不匹配/不唯一、run/hash 合约还是其他原因。没有按总计数猜根因，也没有重排或重放。

若后续证据确认异步 source↔receive 关联需要跨回调保留，D2 可另提 metadata-only、每 channel 最多 4,096 项的生命周期表：键只能是已有明确 occurrence/evidence/source identity；在 accepted/dequeued/terminal 后释放；逐出必须形成 unknown/incomplete 计数且 fail-closed。不得按到达序号猜 bag record。当前 occurrence 不能证明此缓存会恢复任何关联，**本轮未实现该缓存，也不放行 unknown**。

## CPU 原型与边界

新增 `utils/dynamic_order.py` 提供 default-off scheduler/audit；它不依赖 ROS/Torch/GPU。`scripts/test_dynamic_order_design.py` AST 编译调用 dirty baseline 中的真实 `train_slam.py::_compute_dynamic_candidates` 与 `DynamicVoxelMap`，并直接调用现有 `build_evidence`、`evaluate_publish_gate`、`StopGate`、`run_guarded`；没有复制被测算法或 mock 整个被测 helper。

命令：

```bash
python scripts/test_dynamic_order_design.py
```

结果：**19/19 PASS**，机器输出 `output/s6/tmr_preflight/dynamic_order_design/cpu_results.json`。覆盖 A/B/A/C 旧 A 不续命且三次唯一合法同 cell 观测确认、header 相同但 message 不同拒绝、近期相同 evidence ID 即使改时间戳也拒绝、ID cache 固定 4,096、pending 替换/保留 receive 年龄、pending/active 超过 0.1 s 拒绝、乱序/跨域/缺 pair/不匹配/source unknown fail-closed、offset 下 header 与 query 区分、遮挡 unknown 不写负证据、0.5 s 后暂静旧 hit 失效并由复动重新确认、C 后 StopGate 不发生 map 写、默认关闭、原 publish gate、审计行/预算/开销字段及 512 尾环上限。

测试未启动 ROS、未读 bag、未用 GPU、未执行真实 render；遮挡/暂静是 CPU 状态机边界，不是视觉检测质量验证。无新候选的生产覆盖仍未验证。

## 交付、基线与变更范围

本轮输入限定为：`plan.md` 末尾 SVC-D1、`tm_service_runtime_run_review.md/json`、其指定的 `tm_service_runtime_run_report.md` 与唯一 attempt 的 R4 occurrence 账本，以及 `train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、`utils/evidence_clock.py`、`utils/stop_gate.py`、`utils/tmr_flow.py`、`utils/tmr_handshake.py` 等必要接点。按要求不重开 SVC-F/STOP/fixed40，不重审旧阶段或冻结包。

- 报告：`docs/stage6/tmr_preflight/tm_dynamic_order_design_report.md`
- 最小原型：`utils/dynamic_order.py`（未连 live loop）
- CPU 检查：`scripts/test_dynamic_order_design.py`
- CPU 结果：`output/s6/tmr_preflight/dynamic_order_design/cpu_results.json`
- 实际 dirty 基线：同目录 `dirty_status_preflight.txt`（352 条 status 行）、`dirty_tracked_diff_preflight.patch`（修改/删除/暂存 tracked 内容，含二进制 diff）及 `preflight_manifest.json`
- 相关源码快照：同目录 `source_snapshot/`，包括当时 dirty `train_slam.py` 和必要的新/未跟踪 evidence、stop、runtime probe 源；程序生成 SHA-256 与字节数在 `preflight_manifest.json`。这是实际 dirty tree 基线，不声称等同 HEAD 干净版。
- 相对该基线的可重放最小代码 patch：同目录 `dynamic_order_task.patch`，只增加上述 helper 与 CPU 测试；`task_hash_manifest.json` 由程序生成其 SHA-256 及交付文件 hash。hash 文件不自哈希，不纳入本轮运行冻结 stdout。

本轮没有改 `plan.md`、旧实验/审查/冻结包、训练随机策略、生产 loop、ROS/CUDA/renderer、阈值或 source许可；没有 commit/push。仅 CPU 原型完成，不宣称 SVC-D1 的 live 接线或 SVC-R 性能问题已解决。无新的 SOTA/算法主张，不需以文献调研替代证据。

## 工程交接（供独立 Reviewer）

- **已实现**：有序事件 helper、fail-closed 来源许可、1+1 有界状态、pending replacement/receive-age 保留、fixed counters/512 tail/JSONL 双预算和 cell 摘要；16 项真实 helper CPU 检查通过。
- **D2 必须实施/审查**：CameraProvider 配对后 event 接线及 UID 生命周期；fresh render reuse 的 epoch/occurrence 绑定；未命中新帧时是否新增 GPU render（在服务门失败背景下先冻结预算）；writer lock/StopGate/CUDA completion 全生命周期；生产审计接线和全分母成本；来源 unknown 的 occurrence 细因若可观测。
- **仍未知**：独立新帧渲染 GPU 成本、0.1 s 可达性、实际候选质量/confirmed cell 覆盖、pending 替换率、unknown provenance 根因、类别外动态能力。

本阶段不继续运行扩大检查；交此报告、最小 patch、hash 清单和 CPU 结果给独立 Reviewer。
