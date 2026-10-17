# KF-E 失败诊断与收尾勘误（attempt_20261022T082053Z）

日期：2026-10-22  
范围：仅复核已有 R3/R4/PAIR-LIVE/terminal 产物与报告文字。**未启动 GPU/ROS、未补跑、未改源码/plan/review。**

## 1. 报告勘误（已用于 `tm_kf_e_run_report.md` / `execution/delivery.md`）

1. **主 40 已渲染 40 行，但没有输出文件。**
   `tmr_r3/measurements.jsonl` 有 40 条 `phase=terminal_fixed40`，全部
   `valid=true`、`measurement_status=measured`、`mask_id=full`，digest
   `70317b6e2afa714989d3268614ba3d996de306dd5536b3041a4447774f31c889`，
   epoch 1276，n_gaussians 34411。
   但 `validate_rows` 先因 `terminal map is overrun contaminated` 失败，因此
   `terminal_fixed40/`、`measurements.csv`、`manifest.json` 未创建；替代位姿未开始，
   `alternatives.csv` 不存在。原始渲染行只作诊断，不作主 40 结果。

2. **fixed-40 digest 与 terminal digest 不同。**
   40 行 digest `70317b6e…1c889`，terminal digest
   `5446bdef60365bc955c8b2d1e404d3e135685ac0d54bba565c1c1c71a61deed3`；
   epoch/n 相同。即使绕过 overrun，当前 digest 等式也会拒绝。

3. **PairLive 408 不是 R4 accept_train 341。**
   408 = 358 个 `accepted/train` + 50 个 `accepted/test`；R4 的 341 是 W 内 train
   accept，另有 17 个 train accept 在 W 之前。二者不能互换分母。

4. **来源声明收紧。**
   全部 2792 条 pair 的 `source_record_unique_odom=false`、
   `source_equivalence_odom=unknown`；`token_reused` RGB/odom/total = 65/12/77。
   本臂只能声明“真实 ATS runtime 配对/决策计数”，不能声明每个 accepted pair 都有
   唯一 bag-source odom 身份；77 次对象 ID 复用未映射到具体 pair。

5. **发布尾部。**
   最后一条 released record index 11717，观测 release tail **6.523809515 s**
   （deadline 后），但 publisher rc=-15 被终止，clean completion **N/A**，不是正常完成。

6. **越界 completion 不是 pointcloud_extend。**
   越界的是 optimization completion：iteration 2089，deadline 后 **0.012584327 s**。
   最后一条 map mutation 是 `pointcloud_extend`，完成于 deadline **前**
   **0.059212220 s**；`map_mutation_after_deadline=false` 不能抵消该优化越界。

## 2. Fixed-40 与 terminal digest 差异：最小只读诊断

`utils/render_snapshot.py:30-37` 的 `state_digest`：

```python
metadata = {key: value for key, value in state.items() if key != 'tensors'}
digest.update(json.dumps(metadata, sort_keys=True, allow_nan=False).encode())
```

`state` 在 `utils/render_snapshot.py:253-261` 写入
`capture_monotonic_ns=time.monotonic_ns()`。该字段在 metadata 中，因此**每次捕获**
即使地图张量完全不变，digest 也会变化。文档字符串写“excluding timing observations”，
但实现没有排除该顶层 timing 字段，这是摘要口径不一致。

本次两份证据：

| 项 | terminal | terminal_fixed40 |
|---|---|---|
| digest | `5446bdef…deed3` | `70317b6e…1c889` |
| epoch | 1276 | 1276 |
| n_gaussians | 34411 | 34411 |
| iteration | 2089 | 2089 |
| rgb_update_seq | 591 | 591 |
| cloud_ingest_seq | 1503 | 1503 |
| bag_progress_sec | 139.637162685 | 139.637162685 |
| capture_monotonic_ns | 114098565762658 | 114101598769567 |

`capture_monotonic_ns` 差 **3.033006909 s**；其余可见 metadata 完全相同。相机列表、
采样顺序、dtype 顺序不进入 `state_digest`；digest 只对 snapshot state/tensors 计算。
因此当前证据首先支持“**摘要口径（capture time 被纳入）**”解释，不支持“epoch/n
相同但参数发生真实变化”的结论。

限制：没有持久化两时刻的张量字节，无法证明 tensors 逐字节相同；只能说明可见 metadata
相同、无记录到的 deadline 后 map mutation，且 digest 差异已由 capture time 解释。
若未来需要严格同图 digest，应在下一任务增加 map-only digest（排除 capture time）或
保存 snapshot tensor hash；本轮**不修代码、不绕过检查**，fixed-40 仍按失败处理。

## 3. 最后不可抢占 step 与地图写入耗时

数据源：`ctl_s0/model/tmr_r3/events.jsonl`、`ctl_s0/r4/events.sqlite3`；
窗口 `ready=113956248783872`，`deadline=114096118040607`（139.869256735 s）。

### 3.1 优化 step：submit→synchronized completion **未知**

R3 `optimizer_completed` 与 R4 `optimizer_completed` 都只有完成时刻/`step_token`，
没有 `submit_monotonic_ns`。R4 有 `selected`、`optimizer_step_verified`、
`optimizer_completed`，但没有可证明为 submit 的字段。**不以 selected→completion
或 step 间隔冒充 submit**，因此 submit→completion 的 n/p50/p95/p99/max 为 **unknown**。

可用的辅助量（`optimizer_step_verified` → `optimizer_completed`，均为
`cuda_event_synchronize` 证据；不是 submit）：

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---:|---:|---:|---:|---:|
| 全窗 | 585 | 2.548 | 8.451 | 12.231 | 33.041 |
| 最后 20 s | 88 | 4.301 | 9.325 | 10.752 | 13.387 |
| 末 20 次 | 20 | 2.126 | 9.418 | 10.171 | 10.359 |

### 3.2 地图写入（`start=submit`，因此 start→completion 可算）

R3 map mutation 670 条：pointcloud_extend 663、densify_and_prune 6、
pointcloud_bootstrap 1；`start_monotonic_ns == submit_monotonic_ns` 全部成立。

| 范围 | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---:|---:|---:|---:|---:|
| 全部记录 | 670 | 43.831 | 59.960 | 72.104 | 189.719 |
| ready→deadline | 669 | 43.821 | 59.669 | 70.097 | 177.732 |
| 最后 20 s | 97 | 48.837 | 60.201 | 65.559 | 76.061 |
| 末 20 次 | 20 | 48.173 | 58.099 | 60.561 | 61.177 |

### 3.3 锁/队列字段

- R3 没有 lock-wait/submit/queue 字段；R4 没有 lock-wait 字段。
- R4 `enqueued` 有 `queue_size`，但 `dequeued` 等没有对应队列深度；没有可重建的
  锁等待或完整 queue 时间序列。
- 因此不能从现有事件计算“停止提交→排空”的真实锁/队列损失。

### 3.4 吞吐损失范围（仅下界，不设裕量）

本臂 observed completion rate `4.1744131586 Hz`，step interval `239.555 ms`。
以单次地图写入/step proxy 折算：

- map p95 `59.67 ms` ≈ `0.250` step；map max `177.73 ms` ≈ `0.792` step；
- 最后 20 s map p95 `60.20 ms` ≈ `0.251` step；max `76.06 ms` ≈ `0.318` step；
- step verified→completed p95 `8.45 ms` ≈ `0.035` step；max `33.04 ms` ≈ `0.138` step。

这是**观测到的排空下界**，不是完整损失：submit/锁/queue 缺失，不能把它写成 guard band。
若未来需要统一截止前停止提交/排空，应先补记 submit、lock wait、queue depth 和
completion evidence；本轮不建议也不设定裕量。

## 4. odom bag-source 全部 unknown 与 token 复用

### 4.1 具体证据

以本次 pair 的首条为例：

- runtime odom：`header_nsec_key=1732437229863530328`，
  `payload_bytes=721`，`payload_sha256=e11e6549…cda5b`；
- bag index 同 header 记录 4：`payload_bytes=721`，
  `payload_sha256=b0de094c…8d6cf`；
- 按 `kind|header_nsec|payload_sha256` 查 `bag_index.lookup` → **None**。

`BagSourceIndex.describe` 的行号：

- key 定义：`utils/tm_pair_live.py:142-143`
  `kind|header_nsec|payload_sha256`；
- 未命中返回 `status='unknown_no_bag_record'`、`source_record_unique=False`、
  `equivalence='unknown'`：`utils/tm_pair_live.py:194-203`；
- `record_pair` 用它填 `source_record_unique_odom`/`source_equivalence_odom`：
  `utils/tm_pair_live.py:415-416, 486-490`；
- bag index 的指纹生成：`scripts/tm_pair_live_bag_index.py:78-82, 119`；
- runtime receive tap 的指纹生成：`utils/tm_pair_live.py:112-118, 338-343`。

payload 长度相同但 SHA 不同，说明同一 header 下 runtime canonical payload 与
bag-index canonical payload 不一致。现有产物没有保存两侧 canonical bytes，无法确定
具体是哪一个字段/序列化差异；**保留 unknown，不猜字段，不重采 reference**。

### 4.2 token 复用

`utils/tm_pair_live.py:345-353`：`token = id(msg)`；若旧对象尚未被 `_take`/evict，
Python 复用 `id`，recorder 计数 `token_reused_*`，不静默覆盖。summary 中
RGB/odom/total = 65/12/77。summary 没有把这些计数映射到具体 pair，因此这 77 次
接收的旧对象关联不可判；不能据此把全部 accepted pair 标成唯一来源。

## 5. 最小可实现下一任务建议

仅建议下一任务做只读/诊断接线，不启动 GPU、不重跑：

1. 在 snapshot digest 中增加 map-only digest（排除 `capture_monotonic_ns` 等
   timing 字段），或把 snapshot tensor hash 与 capture metadata 分开记录；保留旧
   digest 以兼容旧证据，不绕过现有检查。
2. 在 R3/R4 optimizer 事件补 `submit_monotonic_ns`、lock wait、queue depth；
   在 map mutation 已具备 start/submit/completion 的基础上统一字段。否则维持
   submit/排空损失 unknown，不设 guard band。
3. 在 PAIR-LIVE 接收点保存一份 canonical payload 的短指纹/字段级指纹，定位
   odom SHA 在 runtime 与 bag-index 的差异来源；修好后再声明唯一 bag-source 身份。
   不重采 reference，不修改已冻结 bag/消息。
4. 修正 PAIR-LIVE 绝对路径被二次拼接的落盘位置（本次 summary 实际在
   `ctl_s0/model/output/...`）；只影响路径，不影响本次计数。

这些是下一任务的候选接点，不是本轮修改；本轮继续以“候选未评估、质量/服务/敏感性
N/A、不采纳”收口。

## 6. 本轮未做

- 未启动 GPU/ROS，未补跑，未重采 reference，未改源码/阈值/候选。
- 未改 `plan.md`/`review.md`，未 commit/push。
- 未把 fixed-40 的 40 条渲染行当作有效主结果；未绕过 digest/overrun 检查。
