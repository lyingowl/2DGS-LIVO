# KF-OBS-P 单臂提交观测准备报告

日期：2026-10-22  
状态：**仅准备；未启动 GPU/ROS/训练、未补旧四臂或 reference、未改 plan/review。**

## 1. 问题与方法

需要为未来一次 `ctl_s0` 真实运行取得：

- 真正不可抢占 optimizer submit→现有同步 completion；
- 锁请求→获得、优化 pending、拒绝/取消；
- pointcloud/map 写入耗时。

本任务只生成独立单臂包，不比较候选、不判质量、不设 guard、不新增同步/sleep/早停。
复用已审 `scripts/tm_kf_e_runner.py` 的 prepare/dry-run/run 与 supervisor；新增最小
`scripts/tm_kf_submit_pilot.py` 只负责：

- 固定 `ctl_s0`；
- 写入 `tmr_submit_ledger=True` 并在 train argv 加 `--tmr_submit_ledger`；
- 使用新版 normalized bag index；
- 拒绝缺省四臂回退。

没有修改训练/算法/调度代码。

## 2. 包与冻结输入

目录：`output/s6/tmr_preflight/kf_submit_pilot/`

| 项 | 值 |
|---|---|
| 包 prepare | `prepare.json` `ba64d53ab14f990aee3df9ca07075556d3f662dfdb693265fd0bdb7aae5efd44` |
| commands | `commands.json` `28aabf4f91109f50c21317df5a2d5211240f41ef94cb184dde2329811466ca17` |
| dry-run | `dry_run.json` `17f79caee0a6e58562df2c0fa9f4d4d81c3371e1f2fbb740be7a2f8306336928` |
| 新版 index | `inputs/bag_index_normalized.json` `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241` |
| 旧 index（未覆盖） | `.../pair_live_prepare/bag_index.json` `c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f` |
| 固定 40 | `.../kf_e_execution_prepare/reference/fixed40_eval_manifest.json` `eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1` |
| 替代位姿 | `.../fixed40_pose_alternatives.json` `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |
| 任务 patch | `task_increment.patch` `763ac8121e0811c5fd0ce6ecbf1da3f2d01d15b2a9538841ec5cfaee9fdb121f` |

新版 index：

- `normalized_version=odom-full-v2`
- `lookup` 5859、`lookup_normalized` 2930
- 每个 record 原始 `payload_sha256/payload_md5` 保留；
- 仅新增 normalized 字段，不覆盖旧 index。

## 3. 单臂入口与配置

```bash
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
$PY scripts/tm_kf_submit_pilot.py prepare
$PY scripts/tm_kf_submit_pilot.py dry-run
$PY scripts/tm_kf_submit_pilot.py run --execute
```

- `prepare`/`dry-run` 不启动 ROS 或训练子进程；
- `run` 必须显式 `--execute`；
- 只生成/执行 `ctl_s0`；包内出现其他臂即拒绝；
- 实际 run 创建独立 `attempts/attempt_*`，调用
  `tm_kf_e_runner.run(..., arm='ctl_s0')`，复用其 supervisor/master/首失败停止/fixed-40 检查。

冻结配置：N=0、window=32、reset=0.1、AUX=skip、recv、init 前 pin false、4 s/0.1 s、
ready+139.869257 s、1×、publisher 尾部 ≤10 s、R3 启用。
`commands.json` 的 ctl_s0 argv 含 `--tmr_submit_ledger`、`--tmr_r3_manifest`、
固定 40/替代、`--pair_live_bag_index <new index>`；`slam_cfg.json` 含
`tmr_submit_ledger=true`。

## 4. CPU 验收

`scripts/test_tm_kf_submit_pilot.py`，`CUDA_VISIBLE_DEVICES=""`，**22/22 通过**：

- 只有 `ctl_s0`（train/publisher 都是单臂）；
- argv/config 均有 submit ledger；R3 存在；
- 路径隔离；新版 index version/lookup/hash 正确；
- 非法/缺 index 拒绝；
- 默认 `run` 无 `--execute` 拒绝；
- 真实 `runner.run` wrapper + fake launcher/master：独立 attempt、保留 ledger，
  实际 argv 仅 ctl_s0 + ledger + 新 index + R3，首臂失败无第二臂/重试；
  run 级缺/非法 index、source hash 漂移在 fake master/launcher 调用前拒绝。

`scripts/test_tm_kf_submit_pilot_analyze.py` **23/23**：真实 R4 SQLite 列 fixture，
按 token 全集分类 request/acquire/submit/completion/reject/cancel，孤立 completion/
submit、missing、reject/cancel、重复冲突、负时长分别标不可判并从分位排除；窗口
`[ready,deadline)`；R3/R4 ready 与 R3/R4/terminal deadline 采用 **0 ns 精确比较**，
仅 `deadline-ready` 对 139.869257 s 保留 1 ms rounding 容差并记录 `budget_offset_ns`；SQLite
`mode=ro`、缺 DB 不创建、默认输出在 attempt 外；map 另表、mapqueue unknown、只读无副作用。

既有 KF-END 测试未重跑（22/22、13/13、14/14 及既有 37/42/8/8 仍为先前已审结果）。
本轮无 GPU/ROS。

## 5. 观测与端点边界

- submit→completion 只取自 `optimizer_submit_request`/`optimizer_step_submitted`/
  `optimizer_sync_completed` 的真实 paired token；缺 submit 或 completion 明确缺失，
  不以 selected/verified/step 间隔代替。
- `pending` 是优化提交请求数；`map_write_queue_depth` 无证据，固定 unknown/null。
- map 写入另读 R3 `map_mutation`，不与 optimizer pending 混表。
- overrun/receipt/fixed40 失败：质量端点不合法；已落盘 ledger 仅诊断。污染时不继续渲染主 40。
- `analyze` 子命令直接读 R4 SQLite `event_id/stage/occurrence_id/monotonic_ns/payload`
  实际列，按 payload token 配对；R3 `map_mutation` 单独按 submit/start→completion。
- 统计全窗/最后 20 s/末 20 次，n/p50/p95/p99/max；含删失/拒绝/跨截止计数；
  不设 guard，不把仪器耗时当吞吐提升。
- `analyze` 的 observation_valid 与 quality_endpoint.legal 分列；缺锚点/缺 submit/
  缺 completion 明确不可判，失败 attempt 可诊断但不假通过。
- 旧 95% 质量/服务门不适用于本单臂诊断，也不放宽未来比较门。

## 6. 源身份与限制

- raw 精确匹配保留 `raw_exact`；normalized 仅 header.seq 归一化，命中仍不标 unique；
- 旧 index 无 normalized version 时返回 `unknown_old_index`；旧 run 的 2792 unknown 不追溯；
- token reuse 保留接收 ID/旧状态，缓存 4096/通道有界，不保活原图/tensor；
- 本任务只准备一次观测，不证明质量、动态、实时性或吞吐。

## 6.1 运行前 preflight 与生成资产

`run` 在 master/attempt 之前调用 `_preflight_run`：核单臂 train/publisher、索引版本/lookup/hash、
terminal/替代/commands 冻结 hash、train argv 的 ledger/R3/index、cfg 的 ledger=true、
generated runs configs/bag_facts hash、source hash（含 submit_ledger/tmr_boundary/n5 runner）。
不一致非零退出，不创建 attempt。

manifest 的 `generated_files` 收录 `runs/ctl_s0/{slam_cfg,r3_manifest,release_plan}.json`、
`commands.json`、`bag_facts.json`；manifest 不含自身 hash。测试 `bad_index` 只在 tempdir，
包内残留已删除。

## 7. 基线/源 diff

- 基线：`output/s6/tmr_preflight/kf_submit_pilot/baseline/`；无既有生产文件被修改，
  仅记录 status/HEAD/branch 与新文件 hash。
- 新增源/测试：`scripts/tm_kf_submit_pilot.py`、`scripts/test_tm_kf_submit_pilot.py`；
  无生产训练/算法 source diff。
- 总任务 patch 仅新增上述 2 文件，空基线重放字节一致。
