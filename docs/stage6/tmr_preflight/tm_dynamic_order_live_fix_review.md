# SVC-D4 修复与短回放独立复核

- Reviewer：`D4_REVIEW_20261025`
- 复核范围：仅本轮修复 diff、`d4_metrics.json`、`run_manifest.json` 与已有短日志；不新回放、不复算全量、不重审旧已过部分。
- 输入：`plan.md` D4、`tm_dynamic_order_live_fix_report.md`、`source_diff.patch`、`checks/provenance_check.json`、attempt `083003`/`083400` 原始日志。

## 裁定

| 项 | 结果 |
|---|---|
| `source_fix_accepted` | **true** |
| `timing_usable` | **true（仅诊断性，未完全闭合）** |
| `latency_fix_complete` | **false** |
| `original_service_gate_available` | **false** |
| `overall_complete` | **false** |

## 1. 来源修复

根因判断正确：同一 stamp 下确有不同 cloud，旧实现按顺序猜会错绑。现实现只接受精确 `(header_time_sec, wire_seq)`；`wire_seq` 由 `pf1_handshake` 在 `impl.c_lock` 内预测 `impl.seq+1`，先写 sidecar 再 publish，并回验 `message.header.seq`。代码核对未发现“唯一 stamp 时降级”或“seq 失配后按顺序 guess”的隐藏回退：`wanted_seq is None`、`seq_matches` 为空或重复均返回 `None`；`_gate` 仍校验 run_id/bag_sha256，`_as_provenance` 仍保留 `bag_record_index`，run/hash/record 合同基本保持。定点检查 `provenance_check.json` 六项全过；实跑 2389 条 cloud 收包 provenance 缺失 0、`source_unknown=0`、`invalid_pair_source=0`。因此接受来源修复。

两点记录瑕疵：sidecar cloud 记录 2391 比实收 2389 多 2 条，可能是已 publish 未被回调接收，不能据此判错绑，但应在报告中说明；`run_manifest.json` 对 `083003` 写 `ready_marker=true`，reason 却写“no ready marker”，与实际 `ready/ready.json` 矛盾。`083003` 已启动且到 ready，只是约 45 s 被中断，必须计一次启动；实际为 2 次启动，只有 `083400` 是 60 s 窗口。

## 2. 计时是否闭合

日志支持 p50 归因：`recv→accept` 152.27 ms，其中 RGB 排队 50.15 ms、等 Gaussian writer lock 50.87 ms；另有 cloud→RGB recv 23.44、binding 1.72（lookup 0.025、depth host 1.67）、锁内到 accept 3.76、append 7.56。两项“各约 50 ms”成立，主耗时不是 lookup。

但计时**未完全闭合**：分项 p50 加总约 137.5 ms，与总 p50 152.27 ms 差约 14.7 ms；按同一观测计算的未打点残差 p50 约 12.0 ms，对应 `dequeue→binding_start`。且 156/156 个 binding 都标记 `depth_cuda_pending=true`，1.67 ms 只是 host 侧提交，不能当作 depth 的纯 GPU 执行时间。故时序可用于方向性归因，不能当作完整预算账本。

两次 render 的日志是 `render_new` 已发生、CUDA 完成分别在 deadline 后约 119.6/25.5 ms，随后以 `render_deadline` 过期；不是“deadline 前被拒”。n=2 不足以判断 GPU 是主要瓶颈。新 CUDA cloud cache 命中 0（156/156 未复用），本轮无收益；它还让最多 30 条 cache 记录额外持有 GPU 张量、无字节上限，且 `_d4_cuda_xyz` 在 `_pc_cache_lock` 外写入共享 dict，存在潜在并发/跨 frame 复用风险。**建议本轮直接移除该缓存**，不要计入延迟优化。

## 3. 三个指标

1. **有效非空发布**：0，原 recv 分母 0，≤100 ms 的 call/return 均 N/A；未完成。
2. **阶段计数/分位**：cloud 2389、offers 156、denied 20、claims 2、commits 0、pending expired 153、publish 0；分项见上，但存在约 12 ms p50 未打点缺口，只能算部分完成。
3. **原 1 s/95% 服务门**：不可用（`fixed-40` 参考 watermark 138.137 s > 本臂 59.325 s，terminal eval 抛错，train rc=1，无 `run_end`）。替代 proxy 为 3/142=2.11%，窗口实际 55 s（ready+5 s 到 deadline），且有 20 个 right-censored 计入未及时，状态 `proxy_only_not_original`；**不能记 pass**。

对照需纠正：D3 `pending_expired` 的年龄 p50 是 **231.5 ms**；报告中的 165.9 ms 是 D3 那 122 个过期样本的 `recv→accept`，不是 pending age。D3 为 6 claims/129 offers、约 140 s 窗口；D4 为 2 claims/156 offers、60 s 窗口，计数不可直接比较，不能据此宣称 offer 前延迟从“约 166 ms 降到 152 ms”。

## 4. 最小下一步代码方案

1. **去掉 accept 的 writer lock 等待**：`scene/__init__.py` 的 accept 临界区不再获取 `_r3_probe.map_lock`，只保留 `_cameras_lock`；把 `R3Probe.offer` 拆出 camera 路径（如 `offer_camera`），用 probe 内 `accept_lock`（或直接复用 `_cameras_lock`）保护 `_seen`/ledger，`offer('cloud')` 仍用 `map_lock`，不要全局替换。
2. **终止一致性**：现有 run-end 已是 `bridge.stop_accepting()` → `camera_provider.stop_ingest()` → terminal capture，这个顺序保留即可保证 terminal 前无 camera 写入。对 `poll_checkpoint()` 的 deadline terminal 路径，同样先停/join camera ingest，或在同一 `accept_lock` 下先置 `frozen` 再快照；`capture_terminal` 的锁序固定为 `map_lock → accept_lock`（GPU 快照仍用 map_lock），camera accept 只取 `accept_lock`，避免反转。
3. **RGB 排队**：不扩队列、不改 split/资格/N0。先靠去掉 writer 等待缩短 ingest 单次占用；若仍高，再把 `_estimate_cameras_extent`、probe/history 的写盘等非准入工作移出 accept 临界区（history 必须在 terminal 前完成）。
4. **运行入口**：60 s 臂改用匹配的 60 s fixed-40 参考或显式 skip，确保写出 `run_end` 和 handshake；本轮不追加运行。

## 5. 结论

来源修复可接受；时序可支持 queue/writer-lock 各约 50 ms 的方向性结论，但未闭合且 depth 异步未同步；CUDA 缓存应删。真正延迟修复（camera accept 去 map lock + RGB 排队）未完成，原服务门因缺 `run_end` 不可用，整体不能标完成。本轮最关键未完成事项：**未实现真正的 accept/queue 延迟修复，也未取得任何有效非空发布或原口径服务门结果。**
