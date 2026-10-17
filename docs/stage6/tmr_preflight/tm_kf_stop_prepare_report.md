# KF-STOP-2 实现与 CPU 准备报告

日期：2026-10-22  
状态：**实现、CPU 验证和新单臂包准备完成；未启动 ROS/GPU、未运行训练、未重试旧 attempt。**  
下一步：独立 Reviewer 定点复核；通过后按用户既有授权执行一次 `ctl_s0` 实跑，不再重复询问。

## 1. 交付范围

- 新增共享控制器 `utils/stop_gate.py`；
- 新增单臂入口 `scripts/tm_kf_stop_gate.py`；
- 新增独立包 `output/s6/tmr_preflight/kf_stop_gate/`，不覆盖 `kf_submit_pilot`；
- 修改生产接线：`train_slam.py`、`utils/tmr_boundary.py`、`scene/__init__.py`、`utils/terminal_eval.py`、`scripts/tm_n5_runner.py`；
- 新增实现文档 `docs/stage6/tmr_preflight/tm_kf_stop_prereg.md`、本报告，以及 CPU 测试/包生成物；
- 未修改 `plan.md`、review 文件/JSON、旧 attempt、旧 analysis、旧参考资产。

源码编辑前基线保存在 `output/s6/tmr_preflight/kf_stop_gate/baseline/source_baseline.json`：HEAD
`630f0f9ca334084647d4ec5207d41896f2e9f18a`，dirty status SHA256
`02184886e63616836b210dd32936dc567a44a211dc7259c9567c0b969edadb4f`，tracked diff SHA256
`3b3a581cfaab0378e9a7177b9810151af5f558b5a88d5d05b674f0a0e935bc3f`；基线文件副本在
`baseline/files/`。任务 patch 只覆盖 8 个源码/脚本/测试文件，不混入其他用户改动。
实际 pre-R1 源码快照保存在 `revision1/pre_r1/files/`（snapshot `revision1/pre_r1/snapshot.json`），
R1 增量 patch 为 `revision1/increment_r1.patch`；总 patch 为 `task_increment.patch`。

## 2. 实现摘要

### 2.1 StopGate

- `OPEN / DRAINING / CLOSED`；`D` 来自 R3/R4 已绑定 `common_deadline_ns`，`C=D-margin`。
- 所有 top-level 写操作在共享 `gaussians_lock` 内调用 `try_begin`；锁等待跨 C 后拒绝。
- `complete` 只记录调用方提供的真实完成证据；body 异常和 CUDA sync 失败分别记为 `failed`，不写普通成功。
- 事件写入有界 append-only `stop_gate.jsonl`；终态汇总写 `stop_gate.json`；不使用无界队列。
- 默认关闭；未绑定时仅 bootstrap/pre-ready 初始化域以 `PRE_BOUND` 放行。

### 2.2 生产接线

| 位置 | 行为 |
|---|---|
| `train_slam.py` | 创建/绑定 StopGate；循环顶部 C 后退出新迭代；C 后等待原 D；D 后关闭 gate 并走原 R3 terminal；optimizer/SH/voxel 接点登记；启动期支持域拒绝 |
| `utils/tmr_boundary.py` | map mutation 由 gate 复核；`end_map_mutation` 增加 `success/sync_ok/failure_reason`；terminal 读取 live gate 状态并增加 `map_mutation_failed`/`stop_gate_valid` |
| `scene/__init__.py` | Camera/PointCloud Provider 在共享锁前/后按 C 停止新接纳；map 拒绝原因带 gate reason |
| `utils/terminal_eval.py` | terminal `map_mutation_failed` 或 gate invalid 在 fixed-40 前拒绝 |
| `scripts/tm_n5_runner.py` | terminal 检查增加 `not_map_mutation_failed`/`not_stop_gate_invalid`；publisher grace 未改 |
| `utils/stop_gate.py` | 新共享控制器 |
| `scripts/tm_kf_stop_gate.py` | 新单臂 prepare/dry-run/run/analyze 入口 |

### 2.3 C 后不提前 terminal

训练循环在 C 进入 DRAINING 后不再开新 iteration；退出循环后先停止 callback/Provider，再等待原 D。D 到达后关闭 gate、设置 R3 freeze barrier，再由既有 `capture_terminal` 捕获唯一共享 terminal。D 不移动，等待时间单独记录。

### 2.4 失败关闭

- map body 异常：`end_map_mutation(success=False)` + gate failed；terminal `map_mutation_failed=true`；fixed-40 拒绝。
- sync 失败：`sync_ok=false`，不得清除污染；terminal 失败关闭。
- 缺失/孤立/重复/负时长等原 submit ledger 口径不变，不造 proxy。
- 支持域外组合（无 R3/R4、无 submit ledger、无 terminal、无 bound D/release plan、offline replay、缺/非法 margin）启动前拒绝。

## 3. 包与命令

包：`output/s6/tmr_preflight/kf_stop_gate/`  
唯一 arm：`ctl_s0`  
冻结输入：原 bag、identity split、fixed40/替代、normalized odom-full-v2 索引；D 名义 `139.869257 s`，g=`0.500 s`。

完整命令：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python

$PY scripts/tm_kf_stop_gate.py prepare
$PY scripts/tm_kf_stop_gate.py dry-run

# one real arm, only after Reviewer release and user's existing authorization
$PY scripts/tm_kf_stop_gate.py run --execute

# read-only after attempt
$PY scripts/tm_kf_stop_gate.py analyze \
  --attempt "$ATTEMPT" \
  --out output/s6/tmr_preflight/kf_stop_gate/analysis/stop_gate.json
```

实际 train argv 包含：

- `--tmr_submit_ledger`
- `--tmr_stop_gate`
- `--tmr_stop_margin_sec 0.500000000`
- R3/R4/release-plan/terminal/fixed40/替代/索引路径
- N0/window32/reset0.1/AUXskip/recv/4s/0.1s 不变

`prepare`、`dry-run`、package preflight 实际通过；`prepare.json` 冻结 16 个 preflight consumed source，`source.sha256` 只列 8 个本任务命名 source。

## 4. CPU 结果

全部 CPU，`CUDA_VISIBLE_DEVICES=""`，未启动 ROS/GPU/training：

| 测试 | 结果 |
|---|---:|
| `scripts/test_tm_kf_stop_gate.py` | **51/51** |
| `scripts/test_tmr_r3b.py` | 16/16 |
| `scripts/test_tm_kf_end1.py` | 22/22 |
| `scripts/test_tm_kf_e_execution.py` | 37/37 |
| `scripts/test_tm_kf_submit_pilot.py` | 22/22 |
| `scripts/test_tm_kf_submit_pilot_analyze.py` | 23/23 |

新测试覆盖：

- OPEN/C/D 精确边界与不可回退；
- 锁等待跨 C 后拒绝（真实共享锁线程反例）；
- C 前接纳、C 后完成；D 后 completion 污染；
- body 异常与 fake CUDA sync 失败均不得成为普通成功；
- 实际 `R3Probe.map_mutation` normal/gate/异常路径；
- Camera/PointCloud Provider 的实际 `_measurement_closed`；
- pre-ready bootstrap 放行、非 bootstrap unbound 拒绝（真实 R3Probe/Provider 路径）；
- active/failed/late completion 让真实 `capture_terminal` 短路，`terminal_eval` 拒绝；
- `run` 无 execute 拒绝及 fake launcher/master 单臂负例；
- 默认 off 无 gate 文件/事件；
- 现有 R3/R3 terminal/submit pilot 回归。

`prepare`/`dry-run` 日志、各测试日志保存在包 `execution/`；`test_stop_gate.json` 是新测试完整结果。

## 5. 已知边界

- `g=0.5 s` 是固定经验初值（max 锁/地图/优化相加向上取整），非联合实测、非未来上界、非 guard；失败不调参补跑。
- C 只能阻止新接纳，不能抢占已提交的 CUDA 工作；跨 D 完成仍污染并失败。
- `oneupSHdegree` 与 voxel cleanup 以 host 证据登记，不声称 CUDA sync；optimizer 与 map 仍用既有 CUDA 同步证据。
- 真实 publisher 成功路径沿用 `<=10 s` grace；失败 train 仍立即停止 publisher，不掩盖非零退出码。
- 旧 KF-OBS/KF-E 失败 attempt 未改判、未重跑。

## 6. 交付文件

- `task_increment.patch`：相对 `baseline/files/` 的 8 个源码/脚本/测试文件增量；重放已验证。
- `source.sha256`：本任务命名的 8 个源码/脚本/测试哈希。
- `consumed_source.sha256`：实际 preflight 检查的 16 个 consumed source 哈希；两者 scope 不同，不混称。
- `input.sha256`：bag/split/fixed40/替代/索引哈希。
- `generated.sha256`：prepare/dry-run/commands/runs/测试日志包生成物哈希。
- `manifest.json`：交付清单与 hash（不含自身）；明确 named task 8 与 preflight consumed 16。
- `delivery.md`：命令与主要 hash 汇总。
- `execution/`：prepare/dry-run/preflight/测试 CPU 证据。
- `docs/stage6/tmr_preflight/tm_kf_stop_prereg.md`：冻结预注册。
- 本报告。

真实实验尚未启动；必须等独立 Reviewer 复核本实现准备后，按用户既有授权执行一次 `ctl_s0`。

## R2 定点收口（CPU only）

针对 R1 剩余项仅作以下补齐，未重开已通过的停止状态机语义：

- `run --execute` 现在必须显式接收带外 `--freeze-anchor-sha`；在任何 launcher/master 前校验其与 `freeze_anchor.json` 实际 SHA 一致，再校验 anchor 对 prepare/manifest/task patch 的绑定。
- preflight 同时逐项验证 manifest 的 report/prereg/delivery 与 `docs.sha256` 内容，避免报告更新后 manifest 内部陈旧或自洽但未冻结的包被接受。
- `dry_run()` 通过实际调用共享 `_require_execute(False)` 验证无 execute 拒绝行为，不再搜索源码字符串。正确、错误、缺失外部 SHA，以及报告 hash 陈旧均有行为反例。
- 生产调用点由 `train_slam.py` 中最小 helper 承载，且原生产位置实际调用：optimizer admission/sync completion、SH degree、voxel update、共享 voxel lock 选择、停止 gate seal 与 terminal capture。CPU夹具另执行真实 `PointCloudProvider._process_cloud_lockfree` phase-3、真实 `GaussianModel.oneupSHdegree`/`_map_writer` 跨 C 与冻结拒绝。只用 CPU 模型替代 CUDA 张量、mock CUDA synchronize，并替代 CUDA-only `extend_xyz` body；Provider phase-3、R3 map mutation/gate、epoch recheck及terminal生产路径均为真实代码。

### CPU 实际结果

所有运行均设置 `CUDA_VISIBLE_DEVICES=''`；未启动 ROS master、GPU、训练或真实 attempt。

| 检查 | 实际结果 |
|---|---:|
| `scripts/test_tm_kf_stop_callsites.py`（新增真实 call-site、外部 anchor、dry-run 行为） | **22/22** |
| `scripts/test_tm_kf_stop_gate.py`（含真实 package preflight及fake单臂编排） | **51/51** |
| `scripts/test_tmr_r3b.py` | **16/16** |
| `scripts/test_tm_kf_end1.py` | **22/22** |
| `scripts/test_tm_kf_e_execution.py` | **37/37** |
| `scripts/test_tm_kf_submit_pilot.py` | **22/22** |
| `scripts/test_tm_kf_submit_pilot_analyze.py` | **23/23** |
| 合计 | **193/193** |

新增夹具覆盖：optimizer真实CPU Adam调用及gate同步收据；真实SH writer过C及C处拒绝；voxel共享锁别名、真实更新/拒绝后不推进source time和ingest查询锁序；PointCloudProvider真实lock-free Phase 3提交、epoch recheck及C处不提交；GaussianModel真实`_map_writer`在C后可完成、冻结后拒绝；生产terminal tail等D后捕获及提前退出只写missing；外部SHA正负/缺失和manifest报告字段陈旧拒绝；dry-run的行为保护正例与保护被削弱时的反例。

原固定合同不变：`C=D-0.500s`、`D=ready+139.869257s`、唯一`ctl_s0`、N0/window32/reset0.1/AUXskip/recv、R3/R4/submit ledger、固定40及替代位姿、publisher尾部≤10s。真实ROS/GPU单臂未启动；仍须独立Reviewer通过后，按用户已有授权执行一次，不重试、不调参。

R2可重放总patch SHA256：`1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e`；R2增量patch SHA256：`644ffeba2a8e73ec92f1ca314eae8b1ba6e8ec325bd1f28c13633da2daea0e52`；pre-R2快照清单SHA256：`4f6c5dbc4cf4b96dfbbc30d7ec80a1435bf7493ea39d271158a88431be3f7d8f`。快照保存在包内`revision2/pre_r2/`，旧R1冻结交付件保留在其`package/`子目录。
