# KF-STOP 单臂统一截止预注册

日期：2026-10-22  
状态：**实现与 CPU 准备完成；未启动 ROS/GPU、未运行训练、未重试旧 attempt。**  
范围：`KF-STOP-2` 实现准备；真实 `KF-STOP-3` 只在独立 Reviewer 通过后按用户既有授权执行一次。

## 1. 目标

在一次真实 `ctl_s0` 中验证统一停止接纳/排空机制：

- 统一 `OPEN → DRAINING → CLOSED`；
- `D = ready + 139.869257 s`，不移动；
- `g = 0.500 s` 固定，不现场扫参；`C = D - g`；
- C 后不再接纳新的渲染状态写操作；
- 已接纳工作在真实同步后完成；跨 D completion 仍按污染失败；
- C 时不得提前 terminal，必须等到原 D 再走原 R3 terminal 冻结；
- 保持已有 single-arm、N0/window32/reset0.1/AUXskip/recv/4s/0.1s、R3/R4/submit ledger、40/替代和 odom-full-v2 索引合同。

## 2. 冻结输入

| 项 | 值 |
|---|---|
| bag | `output/s6_iso/derived_w1.bag` |
| bag sha256 | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| identity split | `output/s6/tmr_preflight/m2v/identity/identity_split.json` |
| split sha256 | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| 固定参考 40 | `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json` |
| fixed40 sha256 | `eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1` |
| 替代位姿 | `.../fixed40_pose_alternatives.json` |
| alternatives sha256 | `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |
| normalized index | `output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json` |
| index sha256 | `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241` |
| arm | `ctl_s0` only |

不覆盖旧 `kf_submit_pilot` 包、旧 attempt、旧 analysis 或参考资产。

## 3. 控制器语义

### 3.1 状态与时间

```text
OPEN      [ready, C)        new render-state writes allowed
DRAINING  [C, D)            no new admission; admitted work may complete
CLOSED    [D, infinity)     no new admission; freeze after in-flight drain
C = D - 500000000 ns
```

- 只用 host `time.monotonic_ns`；不使用 ROS header/wall 作为控制时钟。
- D 来自当前 R3/R4 `common_deadline_ns`，由 release plan 绑定；名义偏移为 `139.869257 s`，实际值以绑定为准。
- 时间状态单调，不允许从 DRAINING/CLOSED 回到 OPEN。
- `C <= ready`、`C >= D`、D 未绑定、margin 缺失/非法：训练启动拒绝；不做自动 clamp。
- C 是 admission cutoff，不是质量门、不是 95% 服务门、不是 guard band；`guard_band` 仍为 `null`。

`g=0.5 s` 的来源仅为一次 `ctl_s0` 的经验初值：

```text
max request lock wait       183.733030 ms
max map mutation            172.851126 ms
max submit->sync completion 100.306288 ms
sum                          456.890444 ms
ceil                          0.500 s
```

这是不同样本、不同阶段的 max 相加后的向上取整，**不是联合实测、不是未来上界、不是保证**；失败时不得现场调大 g 重跑。

### 3.2 准入合同

每个顶层渲染状态写操作在共享 `gaussians_lock` 内、实际 body 前：

1. 读取当前 gate 状态；
2. `OPEN` 才 `try_begin`；
3. `DRAINING/CLOSED` 直接拒绝，不调用 body；
4. 已接纳的操作允许完成；
5. 完成时只记录真实完成证据；body 异常/同步失败必须记失败，不能记普通 completion。

覆盖的 top-level writer：

- optimizer step（`submit_ledger` + R4 `gpu_completed`；完成后 `torch.cuda.synchronize`）；
- pointcloud bootstrap（ready 前独立初始化域；gate 未绑定时标记 `PRE_BOUND`，不误拒绝）；
- pointcloud extend（normal 与 lockfree Phase 3；Phase 2 dedup 不写地图）；
- densify + merge；
- opacity reset；
- dynamic prune（decay/prune）；
- SH degree（共享锁内，`host_no_cuda` 完成证据）；
- dynamic voxel update/cleanup（共享锁内，`host_no_cuda` 完成证据）。

嵌套 helper（merge、replace tensor、prune 等）由外层 top-level context 覆盖；不得在 C 后利用父 token 放行新的独立 mutation。

### 3.3 C 后、D 前

- 训练循环在 C 后不再开新 iteration；
- 已开始的 optimizer/map body 可完成并记真实完成；
- C 结束优化后**不提前 terminal**：训练退出后停止 Provider/callback，等待原 D；
- D 到达后 gate CLOSED，冻结既有 R3 terminal；D 不移动、不重算、不延长。

### 3.4 D 与 terminal

- 唯一 terminal 仍是现有 `R3Probe.capture_terminal` / `tmr_r3/terminal/manifest.json`；不新建第二个 snapshot。
- D 后已接纳 in-flight 工作必须按真实 sync 完成；任何 completion >= D 或 map mutation after D 仍污染，质量端点失败。
- body 异常/同步失败记录 `map_mutation_failed`，terminal 和 fixed-40 必须拒绝；不得把部分状态写成成功。
- terminal 的 `overrun_contaminated`、fixed-40、strict quality 语义保持原合同。
- `stop_gate.json` / `stop_gate.jsonl` 是独立诊断，不替换 R3/R4 原证据。

## 4. 默认关闭与支持域

- 生产默认：`--tmr_stop_gate` 不存在，gate 完全 inert；无 gate 文件、无事件、D-only 行为不变。
- 显式开启必须同时提供：
  - `--tmr_stop_gate`
  - `--tmr_stop_margin_sec 0.5`
  - R3 + R4
  - R3 terminal snapshot
  - R3/R4 bound common deadline / release plan
  - `--tmr_submit_ledger`
- 以下启动前拒绝，不默默关闭功能：
  - 只给 margin、不给 gate；
  - gate 但缺 margin、R3、R4、terminal、D、release plan、submit ledger；
  - offline replay；
  - margin 非有限/非正；
  - C 不在 `(ready, D)` 内。
- 不改 N0/window32/reset0.1/AUXskip/recv/4s/0.1s。

## 5. Publisher/Handshake

- 正常 train 成功（rc=0）时沿用已有 `PUBLISHER_GRACE_SEC=10.0 s`：从 train 退出起等待 publisher 完成；本 bag 的 release tail 为 `6.516043 s`，在 10s 内。
- publisher 只在完成 release 后写 `handshake_report.json`；失败 train 仍立即停止 publisher，不掩盖 train 非零退出码。
- 本轮不修改既有 grace/失败路径；新入口使用 `tm_kf_e_runner` 的既有 `_supervise_with_grace`。

## 6. 冻结执行命令

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python

$PY scripts/tm_kf_stop_gate.py prepare
$PY scripts/tm_kf_stop_gate.py dry-run

# exactly one real arm, explicit execute
$PY scripts/tm_kf_stop_gate.py run --execute --freeze-anchor-sha <externally-frozen-sha256>

# after attempt, read-only
$PY scripts/tm_kf_stop_gate.py analyze \
  --attempt "$ATTEMPT" \
  --out output/s6/tmr_preflight/kf_stop_gate/analysis/stop_gate.json
```

`run` 无 `--execute` 必须拒绝；仅 `ctl_s0`；首失败保留 attempt、不自动重试/补后臂。

## 7. 真实验收

实验成功必须同时满足：

- gate 在启动时 `enabled=true`、`bound=true`，`C=D-500000000 ns`；
- 所有 kind 的 `new_starts_after_C=0`、`new_starts_after_D=0`；
- 所有已接纳写操作在 D 前真实完成；`completions_after_D=0`；`active_count=0`；
- terminal 无 overrun/map_mutation_failed，且与 D 同锚；
- 主 40/替代从同一 terminal 快照评测，40/40 合法；
- train 成功时 publisher tail ≤10 s 且 handshake 正常；
- 若任一失败：保留 attempt、停止，不重试、不调大 g、不补后臂。

即使通过，本实验只采纳受限固定预算控制机制；不宣称 AUX 候选质量改善、95% 服务通过或算法收益。

## 8. CPU 准备验收

- StopGate/真实 `R3Probe.map_mutation`/Provider admission/锁跨 C/迟到 completion/body/sync 失败/默认 off：`scripts/test_tm_kf_stop_gate.py` **51/51**。
- 既有对齐：`test_tmr_r3b` 16/16、`test_tm_kf_end1` 22/22、`test_tm_kf_e_execution` 37/37、`test_tm_kf_submit_pilot` 22/22、`test_tm_kf_submit_pilot_analyze` 23/23。
- `prepare`、`dry-run`、package preflight 实际执行通过；未启动 ROS/GPU/training。
- 本预注册不授权在 Reviewer 前实跑；Reviewer 通过后按用户既有授权执行一次带外部 anchor SHA 的 `run --execute`。

## R2 amendment — external freeze handoff and call-site CPU evidence

The one-arm `run` command must receive `--freeze-anchor-sha` from the trusted
handoff (the SHA256 of `freeze_anchor.json`). It is an external execution input:
the runner never derives the expected value from the package it is checking and
the value is not embedded in the manifest/anchor, avoiding a self-hash cycle.
Preflight checks this external value, the anchor's prepare/manifest/task-patch
bindings, and the manifest's report/prereg/delivery plus `docs.sha256` entries.
The value to pass is delivered out-of-band after the final manifest and anchor
are frozen.

R2 CPU coverage executes the production optimizer admission/sync helpers, SH
helper with the real `GaussianModel.oneupSHdegree`/`_map_writer`, voxel helper
under the aliased shared lock, actual `PointCloudProvider._process_cloud_lockfree`
phase-3 commit, and production terminal-tail helpers. Only CUDA synchronization
and the CUDA-only point append body are replaced with CPU fixtures. No ROS/GPU
or training run is part of this amendment; all original D/C, margin, arm,
publisher, input, and stopping contracts remain unchanged.
