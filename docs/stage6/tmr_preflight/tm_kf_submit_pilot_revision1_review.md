# KF-OBS-P R1 限定复核

日期：2026-10-22  
范围：只关闭上一轮 2.1–2.4；不重审 KF-END/输入/配置/AUX/时钟/参考资产。  
未启动 GPU/ROS，未运行训练/真实 master；只做了必要的 CPU 小反例。

## 裁决

**`prepare_ready = false`。** 单臂 preflight 与真实 wrapper 测试已明显改善，但 analyze 仍存在
非只读、token 分类和锚点/窗口语义缺口，且测试仍写实际包。**本轮不给新 GPU 执行授权或 guard。**

## 1. 已通过

- `run` 在 master/attempt 前调用 `_preflight_run`：单臂 train/publisher、source/input/
  generated/commands/index version+hash、ledger/R3 argv 均在 fake master/launcher 前核验。
- CPU 测试实际执行 `tm_kf_e_runner.run`（保留真实 wrapper），注入 fake launcher/master；
  独立 attempt、ctl_s0 argv、失败不产生第二臂；缺/非法 index、source drift 在启动前拒绝。
- 单臂包、N0/window32/reset0.1/AUX skip/recv/139.869257/1×/10s 保持；新索引
  `odom-full-v2` lookup 5859、normalized 2930，旧 index/reference 未覆盖。
- run/prepare 的 source hash 已补 submit_ledger/tmr_boundary/n5/budget runner；
  generated runs/bag_facts/commands 在 prepare/manifest 中。
- analyze 已有实际 R4 SQLite 列读取、R3 `map_mutation` 独立表、token 图、三范围、
  linear percentile、`map_write_queue_depth=null/unknown`；pre-reg §9 已有实际命令。

## 2. 具体阻断

### 2.1 analyze 不是只读，缺 DB 会创建

`_r4_events` 使用 `sqlite3.connect(str(db_path))`（读写模式）。CPU 反例：对不存在的
`events.sqlite3` 调用后文件被创建，再因 schema 缺失报错；应在缺失时直接失败，不能生成
空 DB。最小修法：`sqlite3.connect('file:%s?mode=ro' % path, uri=True)`，先存在性检查，
不执行任何建表/写入。

另 `analyze` 默认输出 `attempt/analysis/submit_observation.json`，pre-reg §9 也把
`--out` 写进 attempt；这不是严格“无 attempt 副作用”。最小修法：默认输出到 attempt
之外的 review 目录，或明确把该输出作为唯一显式文件；测试不能只哈希 DB。

### 2.2 token 分类不完整/错误

当前 records 只从 `request` token 生成：

- **completion-only** 被忽略；CPU 反例：一条 request+正常配对 + 一条 completion-only，
  输出 `completed=2`、`missing_submit=[]`、`observation_valid=true`，孤立 completion
  不可见。
- **submit-only** 不进入 records；只在 `counts.submitted` 计数。
- **request-only** 的主动 `rejected/cancelled` 没有被区分；代码把任何无 submit 的
  request 都放进 `missing_submit`，且 `rejected_reason` 永远 `None`。
- `observation_valid` 因这些 request 直接 false，没有把“主动 reject/cancel”与
  “缺 submit/删失”分开。
- 负时长：`_durations` 直接返回 `(-0.0001 ms)`，CPU 反例已复现；没有标 invalid/不可判。
- `request_ns/submit_ns/acquire_ns` 取事件 `monotonic_ns`，不是 payload 的
  `request_monotonic_ns/submit_monotonic_ns`；不是严格“真实 submit”。

最小修法：按真实 token 建立 request/acquire/submit/completion/reject/cancel 全表；
completion-only 和 submit-only 明确列 orphan/missing；主动 reject/cancel 单独计数；
负时长/重复冲突标不可判并从分位统计排除；时间优先取 payload 的真字段。

### 2.3 窗口/锚点/预算定义未闭合

- `_scope` 使用 `ready_ns <= key <= deadline_ns`，包含 deadline 本身；预注册要求
  submit 归属 `[ready,deadline)`。CPU 反例中 submit 恰在 deadline 被纳入 full_window。
- `anchor` 只比较 R4 deadline 与 terminal `common_deadline_monotonic_ns`；
  没有读取 R3 manifest 的 `ready_monotonic_ns`，不能发现 R3 ready 与 R4 ready
  不一致。
- 没有核验实际 `deadline - ready == 139.869257 s`；只使用 R4 事件值，无法发现预算
  drift。ready marker 的毫秒差也未显式处理/说明。
- 最小修法：读取 R3 manifest ready，比较 R3/R4 ready 与 terminal deadline；
  明确 ready 取 R4 ready，deadline 取 R4 deadline，并校验精确 `139.869257 s`；
  窗口上界改为 `< deadline`；测试加 deadline-exclusive、ready mismatch、budget drift。

### 2.4 测试仍写实际包

`test_tm_kf_submit_pilot.py` 仍执行：

```python
bad = Path(pkg) / 'inputs' / 'bad_index.json'; bad.write_text('{}')
```

它在实际 `kf_submit_pilot/inputs/` 留下 test artifact；报告却写“只在 tempdir/已删除”。
最小修法：用 `tempfile` 的 package/index；测试结束后不修改实际包。当前 report 与代码
不一致。注意：本轮实际 `inputs` 目前只有 normalized index，但重跑该测试会重新生成
bad_index。

## 3. 端点/边界

- `quality_endpoint` 与 `observation_valid` 分列；terminal overrun/receipt/fixed40
  失败不使 ledger 诊断非法；不判质量/95%、不设 guard、不足 n 按实际 n——这些文字正确。
- 但 2.1–2.3 使 analyze 仍不能被当作已闭合的真实分析入口；CPU 14/14 不覆盖上述脏数据。
- `map_write_queue_depth` 明确 null/unknown，pass；`map_mutation` 单独表，pass。

## 4. 结论

`prepare_ready=false`，剩余阻断集中在 analyze + 测试残留：

1. `mode=ro`、缺 DB 不创建、输出不在 attempt（或明确唯一输出）。
2. completion-only/submit-only/request-only reject/cancel/负时长/真实 payload submit
   时间全部按 token 分开；observation 不因主动 reject/cancel 误判。
3. 窗口 `[ready,deadline)`、R3/R4 ready 一致、`139.869257 s` 精确预算。
4. analyze 测试补对应反例；pilot 测试 bad_index 改 tempdir，不留实际包。

三项任务 CPU 结论不变；本轮不启动 GPU/ROS，不给新 GPU 授权，不设 guard。

产物：

- 本审查：`docs/stage6/tmr_preflight/tm_kf_submit_pilot_revision1_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_submit_pilot/review/kf_submit_pilot_revision1_review.json`
