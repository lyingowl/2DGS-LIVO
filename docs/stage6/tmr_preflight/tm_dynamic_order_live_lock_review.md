# SVC-D4 修锁与 60 s 短回放独立复核

- Reviewer：`D4_LOCK_REVIEW_20261025`
- 范围：仅复核本轮一次回放及既有证据；不新回放、不独立重算大脚本、不全量 hash/旧测试，不修改生产代码、Coder 报告或 plan。
- 输入：`plan.md` 末尾 D4、`tm_dynamic_order_live_lock_report.md`、`source_diff.patch`、`checks/lock_accept.json`、`analysis/d4_lock_metrics.json`、`run_manifest.json` 及必要日志。

## 裁定

| 标志 | 结论 | 依据 |
|---|---|---|
| `lock_fix_accepted` | **true** | camera 接纳路径不再取 Gaussian writer `map_lock`；writer 持锁时 camera 接纳测试通过；终止锁序固定 `map_lock → accept_lock`，未发现死锁。 |
| `single_replay_completed` | **true** | 实际唯一 attempt `attempt_20261025T092519Z`；train/publisher rc=0；`run_end` 存在；handshake 4808/4808；无重试。窗口 54.68 s 不完整，属结果限制。 |
| `service_protocol_valid` | **true** | 使用原 ready+5 s→finish、1 s 期限、95% 门，未用 proxy；6/152=3.947% fail；`window_complete=false`，只能判观测子窗，不能判完整 60 s 通过。 |
| `budget_100ms_supported` | **false** | offer 年龄 p50=136.71 ms，recv→accept p50=136.59 ms；有效非空发布 0。100 ms 不能作为此通道本次实测的稳定硬门。 |
| `budget_explanation_errata` | **true** | 纠正“3hits/0.5s 至少 0.5 s”“map_wait=0 是实测零等待”“append 56.61 ms 高于 100 ms”等表述。 |
| `overall_task_complete` | **true** | 修锁、单次回放、服务门口径、预算评估均完成；完成不等于 100 ms 或 95% 门通过。 |

## 1. 修锁与锁序

`scene/__init__.py` 已删除接纳临界区对 `_r3_probe.map_lock` 的获取，只保留 `_cameras_lock`；`R3Probe.offer_camera` 只取新增的 `accept_lock`，cloud 的 `offer` 仍取 `map_lock`，`accept_camera` 只取 `accept_lock`。`_append_accepted_camera` 不取 map 锁。实际 camera 接纳路径不再等待 Gaussian writer，结论成立。

终止路径 `capture_terminal` 与 `checkpoint` 均为 `map_lock → accept_lock`；`poll_checkpoint` 先执行 `before_terminal`（停止并 join camera ingest）再取 `map_lock`；训练结束尾段也在 terminal 前停止 camera/point ingest。未发现反向 `accept_lock → map_lock` 或死锁路径。保留边界：线程测试使用 FakeProbe、单 camera，未覆盖 terminal 并发；`stop_ingest` join 超时只记 `terminal_stop_ingest_failed` 后仍进入 terminal，该错误路径未证明无竞争。

`map_lock_wait_ms` 的 n=0 必须区分：这是 camera 路径已不再取/记录 map 锁，**不是实测 0 ms 等待**；writer 等待消除由代码与线程测试证明，不由该空样本证明。

线程测试 `lock_accept.json` 中，writer 线程持有 `probe.map_lock`，真实 `CameraProvider` 的 ingest 线程仍完成接纳，`train_cameras=1`，且 writer 在接纳期间保持持锁。它真实证明了“writer 持锁时 camera 能接纳”，但不等于完整 R3Probe/terminal 锁序证明。

`accept_append` p50=56.61 ms 包含 `_append_accepted_camera` 内对窗口 camera 的 `_estimate_cameras_extent`，其 `camera_center.cpu()` 在代码上具备隐式 GPU 同步机制；未独立计时，不能把 56.61 ms 全部归因于 CPU/GIL/写盘，也不据此再开 append 优化轮。

## 2. 单次回放与服务门

来源覆盖保持：cloud 2388、provenance 缺失 0、`source_unknown=0`、`invalid_pair_source=0`；offers 172、admission denied 29（均为 test `split_not_train`）、claims 1、commits 0、publish 0、pending expired 164、replaced 7。60 s 入口跳过 fixed-40，run_end 与短窗 handshake 正常；publisher 4808/4808，full bag 11718，phase complete、released、window_stopped。

原服务门 timely 6 / mature 152 = **3.947%，fail**；窗口 54.68 s，`window_complete=false`。这是原口径的观测子窗结果，不是完整 60 s 服务通过，也不能用 proxy 替代。

## 3. 预算与勘误

- offer 年龄 p50 **136.71 ms**、p95 218.98、max 311.36；recv→accept p50 **136.59 ms**、p95 218.80；pending 过期 164/172=95.3%，pending 年龄 p50 273.55、p95 415.86；唯一 render recv→return 110.22 ms，deadline slack -10.22 ms。有效非空 0，原 recv 分母 0，≤100 ms 发布比例 N/A。
- 129/172 在 offer 时已 >100 ms；剩余 43 个虽在 offer 时 ≤100 ms，但没有形成有效非空发布。故 100 ms 作为稳定硬门不匹配本次实测，但 129/172 不能证明数学上任何观测都不可达；有效非空为 0，也不能给“放宽后一定成功”的承诺。
- writer wait 从 50.87 ms 降到 0（修后 n=0），但 recv→accept 仅 152.27→136.59（-15.68 ms），同期 RGB 排队约 -29.45 ms、append 约 +49.05 ms；两窗口样本和负载不同，不能把 51 ms 当作因果精确收益。
- **勘误 1**：0.5 s 是观察窗上限，不是首次确认所需的最小跨度；实际 `min_dt=0.01 s`、`min_span=0.05 s`，三次同 cell 观测的数学最小跨度至少 0.05 s，具体由同 cell 实际命中决定。不能据此推断下游必须允许 0.5 s 状态滞后。
- **勘误 2**：证据新鲜度应从最新原始 recv 计（本轮 offer p50=136.71 ms）；首次同 cell 确认耗时是另一量。本轮 gate_attempts=0、confirmed cells=0，没有确认样本，不能把两者混用。
- **勘误 3**：报告称 append 56.61 ms“仍高于 100 ms 预算”不准确；高于 100 ms 的是 recv→accept 136.59 ms，56.61 ms 只是其中一个分项。
- **勘误 4**：报告“下一步先查 accept append 的 CPU/GIL/写盘”不作为本轮结论；当前应进入预算需求决策，而不是继续逐轮压延迟。

## 4. 预算决策方向

当前没有下游允许状态滞后/位移误差的约束，只能给工程可达性判断：100 ms 硬门在本次通道未达成，测得 offer/pending 年龄范围如上；render/map/publish 余量因无有效完成样本而未测。评估时应由下游给出允许状态滞后 `L`（s）或允许位移 `E`（m）与最大速度 `v`（m/s），以 `min(L, E/v)` 作为所需新鲜度，再与本轮 p50/p95 对照；确认跨度（3 hits）单独计算，不默认 0.5 s。

本轮保持 100 ms 不改阈值、不再回放。方向是**预算需求决策**：若下游容限明显大于 136.7 ms，则现 100 ms 可能过严；若小于该值，则需重新设计通道/观测方式，而不是在同一配置上继续扫延迟。未测的 render/map/publish 余量不得用推断补齐。
