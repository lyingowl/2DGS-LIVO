# SVC-D4 修锁与 60 s 短回放报告

- 任务：`D4_LOCK_20261025`
- 结论：camera accept 已不再等待 Gaussian writer `map_lock`；线程测试通过。60 s 内 `recv→accept` p50 由 152.27 ms 降到 **136.59 ms**，但 accept 内部 append 升到 p50 56.61 ms，仍高于 100 ms 预算；无有效非空发布，服务门仍失败。
- 本轮实际启动 **1 次**，启动前已写 `started_marker.json`；未补跑。

## 1. 代码修改

- `R3Probe` 新增独立 `accept_lock`；camera 使用 `offer_camera`/`accept_camera` 只动准入元数据；cloud 仍用 `offer` 和 `map_lock`；不全局替换 map 锁。
- `CameraProvider` 接纳只取 `_cameras_lock`，不再取 `_r3_probe.map_lock`。terminal 固定 `map_lock → accept_lock` 顺序。
- deadline checkpoint 先停/join camera ingest 再取 terminal 锁；运行结束路径在 terminal 前已停止 camera/point ingest。`before_terminal` 回调在 map_lock 之前执行，避免 join 时持 camera 所需锁。
- 补充 `dequeue→camera_ready`、`camera_ready→binding_start` 两个时间点；未写残差核对脚本。
- 60 s 入口跳过与 138 s 参考包不匹配的 fixed-40 终评；publisher 在 target progress 停止并写短窗口 handshake；不再要求 11718 全 bag 发布数。
- 保留 wire-seq 来源精确匹配、已删除的 CUDA cache、N0/32/reset0.1/AUXskip/3hits/0.5s 等全部参数；未改 `plan.md`，未 commit/push/reset。

最小线程测试 `checks/lock_accept.json`：writer `map_lock` 由另一线程持有期间，camera 仍完成接纳，`ok=true`，train_cameras=1。

## 2. 三主指标

### 指标 1：有效非空与 100 ms 发布
有效非空 **0**；原 recv 分母 **0**；call/return ≤100 ms 分子 0，比例 **N/A**。claims=1、commits=0、publish=0。

### 指标 2：阶段计数与分位
cloud 2388、provenance 缺失 **0**、`source_unknown=0`、`invalid_pair_source=0`；offers 172、admission denied 29（全部 test `split_not_train`）、claims 1、commits 0、pending expired 164、offer replaced 7。p50/p95/max（ms）：

| 阶段 | p50 | p95 | max |
|---|---:|---:|---:|
| cloud recv→RGB recv | 31.09 | 71.16 | 110.96 |
| RGB 接收排队 | 20.70 | 51.31 | 108.20 |
| dequeue→camera ready | 9.90 | 32.31 | 48.22 |
| camera ready→binding start | 0.035 | 0.054 | 0.113 |
| lookup/binding 合计 | 1.42 | 3.31 | 32.41 |
| 其中 lookup | 0.023 | 0.031 | 0.086 |
| 其中 depth host | 1.36 | 3.17 | 32.33 |
| 等 writer map_lock | **0（无样本）** | — | — |
| 等 accept metadata lock | 0.0013 | 0.0022 | 0.022 |
| 拿锁后到 accept | 3.30 | 6.58 | 32.34 |
| accept 实际 append | **56.61** | **110.96** | **159.84** |
| accept→offer | 0.155 | 0.741 | 1.146 |
| recv→accept | **136.59** | **218.80** | **311.23** |

render 仅 1 个：lock wait 7.12、锁内到 CUDA 完成 18.14、recv→return 110.22，deadline slack **-10.22 ms**；candidate=3，未 commit。offer 年龄 p50 **136.71**、p95 218.98、max 311.36；129/172 在 offer 时已 >100 ms。pending age p50 273.55、p95 415.86、max 473.39。

### 指标 3：原 R4 1 s/95% 服务门
`run_end` 存在，短窗口 handshake 通过：phase complete、released、published_total=4808（短窗口期望 4808，全 bag 11718），fixed-40 跳过。原口径服务门：**timely 6 / mature 152 = 3.95%，fail**；窗口 54.68 s（ready+5 s 至 measurement_stop），`window_complete=false`，非 proxy。

## 3. 对照与 100 ms 可达性

D4_FIX 对照：recv→accept 152.27→136.59 ms，writer wait 50.87→0，RGB 排队 50.15→20.70；但 accept append 7.56→56.61，成为新的主项；offer p50 152.4→136.7，pending 153/156→164/172，claims 2→1。窗口和样本量不同，只作方向对照。

100 ms 结论：**当前链路不可达**。offer 中位 136.7 ms 已高于预算，pending 过期 164/172（95.3%）、replaced 7；接纳阶段已耗尽 100 ms，render/map/publish 的余量尚未测到（唯一 render 还差 10.2 ms）。这里的 100 ms 是**证据新鲜度**预算，不是首次确认耗时；3hits/0.5s 至少需要约 0.5 s 的观测跨度，首次确认不可能在 100 ms 内完成。即使放宽，也需下游明确允许约 0.5 s 级状态滞后；本次无有效完成样本，不写回新阈值、不扫参。下一步应先查 accept append 的 CPU/GIL/写盘占用，以及 3hits 确认与发布预算的接口定义。

机器结果：`output/s6/tmr_preflight/dynamic_order_live_lock/analysis/d4_lock_metrics.json`；运行/argv/budget/hash：`run_manifest.json`；diff：`source_diff.patch`；锁测试：`checks/lock_accept.json`。
