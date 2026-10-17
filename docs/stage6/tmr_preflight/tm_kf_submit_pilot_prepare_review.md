# KF-OBS-P 单臂观测准备独立复核

日期：2026-10-22  
范围：只复核 `kf_submit_pilot` 的新编排、CPU 索引、预注册与分析入口、最小 code diff。  
未启动 GPU/ROS，未重跑四臂、未补 reference；不重审已通过的 KF-END 快照/ledger/规范化/AUX/时钟。

## 裁决

**`prepare_ready = false`。** 单臂包、配置、索引和默认拒绝执行基本成立，但分析入口仍只是事件计数，run 缺少运行前冻结/索引核验，production wrapper 的 fake launcher/master 测试也未真正执行。**本轮只有准备授权，不给新 GPU 执行。**

## 1. 已通过

- 包只含 `ctl_s0`；train/publisher 均单臂；`run` 无 `--execute` 拒绝；没有包外四臂回退。
- ctl_s0 train argv 实际包含 `--tmr_submit_ledger`、`--tmr_r3_manifest`、固定 40/替代位姿、
  `--pair_live_bag_index` 新索引；`slam_cfg.json` 的 `tmr_submit_ledger=true`。
- N0、window32、reset0.1、AUX skip、recv、139.869257 s、rate 1.0、hard 150、发布尾 ≤10 s
  未改；R3 存在。
- 新索引 `odom-full-v2`：lookup 5859、lookup_normalized **2930**；
  index sha `233cb2b7…`；旧 index `c3ee8d70…` 未覆盖，reference 未改。
- `scripts/test_tm_kf_submit_pilot.py` 本 Reviewer 复跑 **13/13**；prepare/dry-run
  不启动 ROS/训练；测试使用 fake launcher/master，没有实际训练或真实 master。

## 2. 具体阻断

### 2.1 分析命令不可执行/不满足统计合同

`tm_kf_submit_pilot_prereg.md` §9 的实际命令只有：

```sql
select payload from events where stage like 'optimizer_%'
```

然后打印 attempt 和 `events=len(rows)`。这只是事件条数，**不是**预注册承诺的分析入口：

- 没有按真实 token 配对 `optimizer_submit_request` / `optimizer_step_submitted` /
  `optimizer_sync_completed`；
- 没有锁请求→获取（`optimizer_lock_acquired`）字段；
- 没有读取 R3 `map_mutation` 的独立表/CSV/jsonl；
- 没有全窗、最后 20 s、末 20 次三范围；
- 没有 n/p50/p95/p99/max、缺失/删失/拒绝/跨截止污染；
- `map_write_queue_depth` 仅在文字中 unknown，没有分析输出中的明确 `null/unknown` 字段。

另外排序定义未冻结：§5 写“按 submit/start 或 completion 排序，报告注明”，
允许执行后选择排序，违反“定义冻结”。必须在运行前固定一个字段（建议
`submit_monotonic_ns`/`start_monotonic_ns`）及 quantile 方法。

最小修法：新增一个只读 `scripts/tm_kf_submit_pilot_analyze.py`（或函数），直接读取
R4 `events` 表与 R3 `events.jsonl`/terminal，按 token 配对并按冻结排序输出上述三范围
和计数；附一个有意义的 CPU 合成样例（含缺 submit、缺 completion、锁跨截止、跨截止、
map mutation），不新平台。

### 2.2 run 缺少运行前冻结/索引核验

`run()` 目前只检查 `commands['train'] == {'ctl_s0'}` 后直接调用
`runner.run(..., arm=ARM)`：

- 没有调用 `_check_index(INDEX)`；缺索引/非法索引可能在 master/attempt/train 启动后
  才失败；
- 没有核对 `prepare.json` 的 `normalized_index.sha256`、fixed40/替代/输入 hash；
- 没有在运行前确认 ctl_s0 argv 仍含 `--tmr_submit_ledger`、R3 与单臂 publisher；
- `prepare.source_sha256` 只含 runner/pilot/train/terminal/tm_pair_live/bag_index_builder，
  缺 `utils/submit_ledger.py`、`utils/tmr_boundary.py`（以及 runner 依赖的 n5 runner）；
  新 flag 的核心源码没有被冻结。

最小修法：在 `run` 启动 master/子进程前做 `_preflight_run`：校验 package 单臂、
index 版本/lookup/哈希与 prepare 一致、所有 source/input hash、submit flag/R3；
不一致即非零退出，不创建 attempt。补缺索引/source hash 变更的反例。

### 2.3 CPU 测试未执行 production wrapper

`test_tm_kf_submit_pilot.py` 通过 `pilot.runner.run = fake_runner_run` 替换了整个
`tm_kf_e_runner.run`；fake launcher/master 只被传入这个 fake，**没有执行真实
production wrapper**。因此不能证明真实 wrapper 在 fake launcher/master 下只启动
ctl_s0、失败不补臂、attempt/ledger 保留。

同时测试没有 run 级“缺索引/非法索引/source hash 不符”反例；`bad_index.json` 只测
`_check_index` helper，并把它写进 package 的 `inputs/`，该文件不在 manifest。

最小修法：保留真实 `runner.run`，注入 fake `_launch` 与 fake `_master_factory`，
用 fake process 返回成功/失败，验证只有 ctl_s0、attempt/ledger 保留、无第二臂；
另补 run 级非法/缺 index 与 source hash 变更加负例。测试临时文件使用 tempdir，不写入包。

### 2.4 文件清单/基线完整性

- `manifest.files` 未包含 `runs/ctl_s0/{slam_cfg,r3_manifest,release_plan}.json`、
  `bag_facts.json`；`inputs/bad_index.json` 是测试写入包内的残留，也未入 manifest。
- `baseline/new_files.sha256` 只有 pilot/test；新 index 只在 manifest 中，未列入
  new_files；旧 index/reference 未覆盖这一点通过。
- 若“所有实际 touch 文件”包括 prepared runs/test 残留，应把生成物列为 generated/
  cleanup，或全部纳入 manifest；否则包不能仅凭 source patch + index hash 完整复算。

## 3. 端点与分析边界

- 端点合法性（terminal/fixed40）与 ledger 诊断有效性已在文档分开；失败不删除 ledger，
  不自动补臂/重试；这是正确方向。
- 不判质量/95% 服务、不设 guard、不把仪器耗时当吞吐，文档正确。
- 观测不足按实际 n；mapqueue 保持 unknown；但分析入口不存在，上述仍主要是文字合同。
- 当前 13/13 测试通过不能抵消 §2.1–2.3 的可执行性缺口。

## 4. 结论

`prepare_ready=false`，剩余阻断为：

1. 预注册分析入口只计数，且排序未冻结；需要最小只读分析函数+CPU 合成样例。
2. `run` 缺少 index/source/argv 运行前核验；source hash 集合不完整。
3. CPU 测试替换了 `runner.run`，未执行 production wrapper；缺少 run 级失败/非法索引反例。
4. package/manifest 的 generated runs、test bad_index 和 new index 文件清单不完整。

本轮不启动 GPU/ROS，不给新 GPU 执行授权，不设 guard；三项任务 CPU 范围结论不变。

产物：

- 本审查：`docs/stage6/tmr_preflight/tm_kf_submit_pilot_prepare_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_submit_pilot/review/kf_submit_pilot_prepare_review.json`
