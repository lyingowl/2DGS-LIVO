# SVC-D4 修复与 60 s 短回放报告

- 任务：`D4_FIX_20261025`
- 结论：来源身份缺陷已修复；60 s 内 `source_unknown=0`、cloud provenance 缺失 `0/2389`，但 recv→accept 仍为 p50 152.3 ms，2 次 render 均在 deadline 前被拒，无有效非空发布；服务门未通过。
- 有效 60 s 回放：`attempt_20261025T083400Z`；`D = ready + 59.9999997 s`。另有一次 45 s 旧规则中断试跑，见第 4 节，不计证据。

## 1. 根因与最小修复

根因不是“来源天然缺失”。真实 bag 的 `/cloud_registered` 有 **1,432 个重复 header 组、3,178 条记录**，同 stamp 下是不同点数的真实 cloud。旧 `BagRecordProvenanceReader._next_by_header` 只要同一 stamp 匹配到多条就返回 `None`，D3 因而有 3,023/5,575 条 cloud 收包无 provenance，进而形成 233 个 `source_unknown` 和 7 个 `invalid_pair_source`。

修复保留全部来源许可与 100 ms 门限，只改身份匹配：

1. `pf1_handshake` 在 publish 前把 **rospy 实际 wire seq** 写入 sidecar。已核对本机 `rospy/topics.py:1065-1066` 与 `rospy/msg.py:145`：wire `Header.seq` 是 publisher 的 per-topic 计数器，首次为 1，不是 bag 原 seq。实现为在 `impl.c_lock` 内预测 `impl.seq+1`、先写 sidecar、再 publish，并在 publish 后核对 `message.header.seq == wire_seq`。
2. reader 只接受精确 `(header_time_sec, wire_seq)`，并继续校验 run/hash/bag_record_index；seq 缺失、重复、错误或旧 sidecar 无 seq 全部保持 unknown。**已删除按同 stamp 顺序取 `matches[0]` 的回退**。此前“无 seq 旧 sidecar 恢复 5,575/5,575”的计数依赖顺序猜测，已撤回，不能作为正确性证据。
3. 未新增调度参数；`dynamic_order_live_max_age_ms=100`、`lidar_depth_max_dt=0.1`、`aux_depth_unknown_policy=skip`、`g=0.5` 均未改。

定点检查（`checks/provenance_check.json`）：D3 旧 sidecar 三连查全部 unknown；wire seq 1/2/3 乱序也能精确解析到三条不同 record；错误/缺失 seq、run mismatch 均 fail-closed。实际 D4 sidecar 有 2,391 条 cloud、586 个重复 header 组、1,308 条重复记录，`header_seq` 缺失 0、组内非唯一 0；R4 的 2,389 条 cloud 收包 provenance 缺失 **0**。

## 2. recv→accept 时序拆解

对 156 个 admitted observation，按原 cloud recv 计：`recv→accept` p50 **152.27 ms**、p95 255.35、max 331.51。p50 分项：

| 阶段 | p50 (ms) | p95 (ms) |
|---|---:|---:|
| cloud recv→RGB recv | 23.44 | 64.00 |
| RGB 接收排队 | 50.15 | 91.93 |
| lookup/binding 合计 | 1.72 | 15.37 |
| 其中真实 lookup | 0.025 | 0.033 |
| 其中 depth host 起止 | 1.67 | 15.16 |
| 进入 accept 前 | 0.05 | 0.08 |
| 等 Gaussian writer lock | **50.87** | **121.73** |
| 拿锁后到 accept | 3.76 | 9.86 |
| accept 实际 append | 7.56 | 11.61 |
| accept→offer | 0.16 | 0.32 |

结论清楚：主要耗时是 **RGB 排队 50 ms + writer lock 等待 51 ms**，depth/lookup 不是主因。render 两次的 lock wait p50 24.54 ms、锁内到 CUDA 完成 p50 78.30 ms、recv→return p50 172.53 ms；`return_after_cuda_complete` 仅约 0.1 ms。锁等待与 GPU 工作已分开，不能把 lock+render 叫作纯 GPU 慢。

做了一条最小、安全的优化：同一 immutable cloud 的 CUDA 点张量按 cache record 复用，避免每帧重复 `from_numpy().cuda()`。但本次命中 **0 次**（每帧匹配不同 cloud），depth p50 仍只有 1.67 ms，不能宣称时延收益。未改 accept 的 map-lock 范围：若要让 camera accept 不等 Gaussian writer，需要把 camera ingest 在 terminal capture 前先 join，再移除该锁；这会改变终止原子性，必须再跑一次验证，本次受“最多一次修复后回放”约束未做。

## 3. 三主指标

1. **有效非空发布**：0；原 recv 分母 0；≤100 ms call/return 均为 **N/A**（无有效非空样本）。
2. **阶段计数/分位**：cloud 2,389；offers 156；admission denied 20；claims 2；commits 0；pending expired 153；publish 0。分位见上表。
3. **R4 原 1 s/95% 门**：原口径 **不可用**（进程在 fixed-40 后失败，无 `run_end`）。按同一 5 s warm-up、1 s、95% 规则，以已知 common deadline 作显式 proxy：**timely 3 / mature 142 = 2.11%**，窗口 60 s，状态 `proxy_only_not_original`，**不通过**。D3 为 3/348=0.86%。

来源与 offer：train 156、test 21，共 177；denied 20 全部是 test 的 `split_not_train`，`source_unknown=0`、`invalid_pair_source=0`。offers 中 136/156（87.2%）在 offer 时已 >100 ms，offer age p50 152.4 ms；pending age p50 237.7 ms、p95 371.4 ms。D3 为 233+7/369 来源拒绝、117/129 已过龄、pending p50 165.9 ms；来源覆盖已实质修复，但 offer 前延迟只从约 166 ms 降到 152 ms，仍远高于 100 ms。

## 4. 运行事实与剩余断点

- `output/s6/tmr_preflight/dynamic_order_live_fix/attempts/attempt_20261025T083400Z` 是修复后唯一 60 s 窗口；训练指标在 D 前完整。D 后 fixed-40 参考包 watermark 138.137 s 大于本臂 59.325 s，terminal eval 抛错，train rc=1、publisher 被终止，故无 `run_end`/完整 handshake。短跑不应复用 140 s 参考包，这是运行入口的断点。
- 实际启动 **2 次**：`083003` 为修复前旧规则试跑，约 45 s 被工具中断，虽有 ready 但无 60 s 窗口，不作证据；`083400` 为唯一有效 60 s。没有第三次运行。
- 剩余断点按优先级：① camera accept 的 writer-lock 等待 + RGB 排队，需先停 camera ingest 再做 terminal，才可安全去掉 map lock；② `_append_accepted_camera` p50 7.6 ms，需查 history/probe 写盘；③ render 本身 CUDA p50 78 ms，即使 accept=0，样本仍分别差 25.5/119.6 ms；④ fixed-40 短跑入口需 60 s 参考或显式 skip。未放宽 100 ms、未删来源许可、未扩队列、未加调度参数。

机器结果：`output/s6/tmr_preflight/dynamic_order_live_fix/analysis/d4_metrics.json`；运行/argv/budget/hash：`run_manifest.json`；diff：`source_diff.patch`；检查：`checks/`。`plan.md` 未改，未 commit/push/reset。

## 5. 同轮收尾（`D4_CACHE_CLEANUP_20261025`）

实跑后只做一项代码删除：移除 `ros_bridge.py` 的 `_d4_cuda_xyz` 复用缓存，恢复每次 `torch.from_numpy(points_np).float().cuda()` 的单次分配；`depth_cuda_reused` 字段保留并恒为 `False`，以兼容旧日志分析。未改 writer lock、未改其他算法、未改 `plan.md`，未运行 ROS/GPU/bag，只做了 `py_compile`。

复核事实纠正：两次 render 是 `render_new` 已发生、CUDA 在 deadline 后约 119.6/25.5 ms 完成，随后以 `render_deadline` 过期，**不是 deadline 前拒绝**；D3 `pending_expired` 年龄 p50 是 **231.5 ms**，165.9 ms 是 D3 的 `recv→accept`，不是 pending age；proxy 窗口实际为 **55 s**（ready+5 s 到 deadline），且原服务门因缺 `run_end` **不可用**，proxy 不能记 pass。另：`083003` 确有 ready，只是约 45 s 被中断，故实际启动 2 次、有效 60 s 回放 1 次；D4 sidecar cloud 2391 比 R4 实收 2389 多 2 条，可能是 publish/回调边界，不能据此判错绑。

运行时的 `source_sha256_after.txt`、`source_diff.patch`、`run_manifest.json` 均保留不覆盖；本次删除单独存为 `post_run_cleanup.patch`，当前 hash 见 `source_sha256_after_cleanup.txt`/`cleanup_manifest.json`。未复跑。
