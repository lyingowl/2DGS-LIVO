# KF-OBS-P 单臂提交观测预注册

日期：2026-10-22  
状态：**仅准备；未启动 GPU/ROS、未运行训练、未补旧四臂或 reference。**

## 1. 目标与边界

一次未来 `ctl_s0` 真实 ROS/GPU 观测，测：

- optimizer 真实 submit（不可抢占步骤调用前）→ 现有同步 completion；
- 锁请求→获得、优化批 pending、拒绝/取消原因；
- pointcloud/map 写入耗时；
- 不比较候选、不判质量、不设 guard band、不把仪器耗时当吞吐收益。

单臂、一次、失败不重试。任何 terminal overrun/receipt/fixed40 失败只影响“合法质量终点”，
不删除已经落盘的 submit/lock/completion 诊断账本；但**不得主张合法质量端点**。

## 2. 冻结输入与配置

| 项 | 值 |
|---|---|
| bag | `output/s6_iso/derived_w1.bag` |
| bag sha256 | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| split | `output/s6/tmr_preflight/m2v/identity/identity_split.json` |
| 固定参考 40 | `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json` (`eb9b196a…d6e1`) |
| 替代位姿 | `.../fixed40_pose_alternatives.json` (`c6931438…7010`) |
| 新版 bag index | `output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json` (`233cb2b7…3241`) |
| 旧 bag index | `.../pair_live_prepare/bag_index.json` (`c3ee8d70…d90f`)，**不覆盖** |
| 臂 | `ctl_s0` only |
| 训练选择 | N=0、window=32、reset=0.1、AUX=`skip` |
| 时钟 | `recv`、task-local master、init 前 `/use_sim_time=false`、4 s stale、0.1 s LiDAR dt |
| 预算 | `ready+139.869257 s`，1× 发布，publisher 尾部 ≤10 s |
| 诊断 | R3 启用；`--tmr_submit_ledger` 必须出现在 ctl_s0 train argv |

## 3. 单臂执行入口

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python

# prepare: only writes ctl_s0 package; no ROS/training
$PY scripts/tm_kf_submit_pilot.py prepare

# dry-run: parses argv; no ROS/training
$PY scripts/tm_kf_submit_pilot.py dry-run

# one real arm; explicit --execute required
$PY scripts/tm_kf_submit_pilot.py run --execute
```

`prepare`/`dry-run`/`run` 均只接受 ctl_s0；`run` 没有缺省四臂回退。实际 run 会创建独立
`attempts/attempt_YYYYMMDDTHHMMSSZ`，调用已审 `tm_kf_e_runner.run(..., arm='ctl_s0')`。
若包内出现其他臂，拒绝启动。

## 4. 观测合同

### 4.1 优化

启用 `--tmr_submit_ledger` 后，R4 事件应有：

| stage | 必需字段 |
|---|---|
| `optimizer_submit_request` | token, iteration, request_monotonic_ns, pending_before |
| `optimizer_lock_acquired` | acquire_monotonic_ns, lock_request_to_acquire_ns, pending_count, crossed_deadline |
| `optimizer_step_submitted` | submit_monotonic_ns, lock_request_to_submit_ns |
| `optimizer_sync_completed` | submit_monotonic_ns, completion_monotonic_ns, submit_to_completion_ns, lock_request_to_completion_ns, in_window, contaminated, completion_evidence |
| `optimizer_submit_rejected` | token, reason, reject_monotonic_ns |
| `optimizer_submit_cancelled` | token, reason, cancel_monotonic_ns |
| `optimizer_submit_drained` | pending, pending_tokens, at_monotonic_ns |

缺 submit 或缺 completion 的 step 明确计缺失；`selected`、`optimizer_step_verified`、
step 间隔或 completed 分位数**不得**替代 submit→completion。

### 4.2 pending 与地图写入

- `pending` = 优化提交请求数；不是 pointcloud/map-write 队列深度。
- `map_write_queue_depth` 无证据，固定 `null`/`unknown`。
- map 写入单独读 R3 `map_mutation`：`kind`、`start/submit/completion_monotonic_ns`、
  `in_window`、`map_mutation_after_deadline`。

## 5. 统计预注册

对 **真实 submit** 和 **map start/submit** 分别统计：

- 全窗（ready→deadline）；
- 最后 20 s；
- 末 20 次：optimizer 按真实 `submit_monotonic_ns`、map 按 `submit_monotonic_ns`（缺则
  `start_monotonic_ns`）升序；同时间按 token 字典序 tie-break；不足 20 按实际 n。
- 分位数统一 `numpy.percentile(..., method='linear')`；不得按 completion 重新归属。

每范围列 `n / p50 / p95 / p99 / max`（ms），另列：

- 缺 submit、缺 completion、pending 未闭环；
- rejected（截止后/锁跨截止/重复 token/容量）、cancelled；
- 跨截止 completion（污染）；
- map write 单独表，不混入 submit 表。

仪器开销未隔离：不将观测耗时与历史吞吐直接比较，不用旧 95% 服务门判本单臂。

## 6. 端点合法性

- terminal overrun/receipt、watermark、fixed40 digest/alt 失败：**质量端点不合法**；
- 只要 ledger 已落盘，submit/lock/completion 仍可作为诊断，不得改称合法质量问题；
- `--tmr_submit_ledger` 默认关闭；本次只在该单臂打开，不改变训练/调度/同步/预算；
- 任何失败保留 attempt，不自动重试/补跑。

## 7. 源身份

- 原始 payload SHA 保留；raw 精确唯一命中为 `raw_exact`；
- normalized（仅 header.seq 归一化）为等价类，`source_record_unique=false`；
- 旧 index 缺 normalized 合同时返回 `unknown_old_index`；旧 run 的 2792 个 unknown 不追溯。
- token reuse 继续按接收 ID/旧状态记录，缓存 4096/通道有界，不保存原图/设备 tensor。

## 8. 验收与停止

CPU/编排验收：

- 默认不 execute；只一臂；缺 `--arm` 不可能退回四臂；
- `--tmr_submit_ledger` 在 argv 与 `slam_cfg.json`；
- R3 manifest/固定 40/替代/索引路径有效；
- 包路径隔离；非法/缺索引拒绝；
- fake launcher/fake master 下失败不自动后臂。

真实运行验收：只执行一次；失败保留 attempt，不重试；质量/服务/guard 均不在本任务声明。

## 9. 分析命令（运行后，只读）

```bash
ATTEMPT=$(python -c "import json;print(json.load(open('output/s6/tmr_preflight/kf_submit_pilot/run_result.json'))['latest_attempt_root'])")
python scripts/tm_kf_submit_pilot.py analyze --attempt "$ATTEMPT" \
  --out output/s6/tmr_preflight/kf_submit_pilot/analysis/submit_observation.json
```

`analyze` 直接读实际 R4 SQLite 列 `event_id/stage/occurrence_id/monotonic_ns/payload`，
按 payload 中的真实 `token` 配对 request/acquire/step_submitted/sync_completed；
R3 `map_mutation` 单独按 `submit_monotonic_ns`（缺则 start）→completion 统计。

输出 `tmr-kf-submit-pilot-analysis-v1` JSON：

- `anchor`：`r4:ready` 的 monotonic_ns、`r4:deadline_bound.common_deadline_ns`、
  terminal `common_deadline_monotonic_ns`；三者缺一或冲突则 `valid=false`，不从 mtime/wall 反推。
- `optimizer.scopes.{full_window,last20s,last20events}`：真实 submit 归属（升序，
  token tie-break），n/p50/p95/p99/max、missing、contaminated；`last20events.token_order`。
- `optimizer.lock_request_to_acquire`：同三范围，request→acquire n/p 分位。
- `optimizer.missing_submit/missing_completion/pending_requests`、reject/cancel/drain。
- `map_writes.scopes`：独立表；`map_write_queue_depth=null`（unknown_no_evidence）。
- `observation_valid` 与 `quality_endpoint.legal` 分开：缺 submit/completion 或锚点
  不可判时观测无效；terminal overrun/receipt/fixed40 失败时质量端点不合法，即使
  ledger 可诊断。
- `guard_band=null`；统计不用于推导裕量或旧 95% 服务/质量门。

分析器只写显式 `--out` JSON（默认在 package `analysis/`，不在 attempt 内），以
`sqlite mode=ro` 读取 R4，不执行建表/写入，不修改 R4/R3/terminal/attempt 数据。
