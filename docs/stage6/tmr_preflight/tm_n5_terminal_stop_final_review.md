# N5 残余 P1-C2（terminal 首臂停止门）定点关闭复核

复核日期：2026-10-22  
复核对象：`tm_n5_prepare_final_review.md` §5.3 的唯一残余 P1-C2，及其修复报告 `terminal_stop_fix_report.md`、本轮 `tm_n5_runner.py` / `test_tm_n5_run_control.py` 增量、`tm_n5_prepare_report.md` 与 `tm_n5_prereg.md` 的对应修订、`n5_prepare/` 的 patch 与元数据。  
复核边界：**只做该残余项的定点关闭；未重审已接受的三项主阻断、N0/分析/R4 旧结论、DEPTH-D/SCALE-V 或其他旧阶段；未修改实现、`plan.md`、`review.md`、旧 review/旧 raw；未启动 GPU、ROS、publisher、训练或四跑；未调用 `run --execute` 的真实入口。** 本文件是本次唯一新增的仓库文件。

## 0. 结论

**残余 P1-C2 已关闭。** `run()` 现在在 train rc=0 且 handshake ok 后、写本臂结果与启动下一臂之前，真实调用 `_arm_side` 校验该臂 terminal 终点；缺失或非法即 `terminal_invalid` + `terminal_reasons`，并走既有首臂 `break`，后臂记 `not_started`。合法同生产 schema 终点不会被误停。

| 定点项 | 裁定 | 依据 |
|---|---|---|
| run 真实调用 `_arm_side` | **通过** | `tm_n5_runner.py:506-517`，无 mock、无旁路 terminal 解析 |
| terminal 缺失 → `terminal_invalid` + reasons | **通过** | 负例：仅启动 2 个 fake 进程，首臂 `terminal_invalid`，reason 含 `missing_terminal_manifest` |
| terminal 非法 → `terminal_invalid` + reasons | **通过** | 同一 `_arm_side` 路径；已接受的 8/8 分析器用例覆盖污染/错 digest/早 capture/晚 accept，均使 `terminal.ok=false` |
| 后臂 `not_started` | **通过** | 负例 `['n5_s0','ctl_s1','n5_s1']`；不生成后臂 `run_result_*.json` |
| 合法同 schema 终点继续 | **通过** | 正例四臂 8 个 fake 进程全部启动，各臂 `ok` 且 `terminal.ok=true` |
| `attempt_root` 选择 | **通过（代码路径）** | `--new-attempt` 直接用本次 `attempt_root`，布局与 `_arm_paths` 的 `<root>/<run_id>` 一致；否则取实际启动 arm 的 `run_dir` 父目录 |
| train/publisher/handshake 旧分支 | **通过** | 增量只新增 `status=='ok'` 后的 terminal 门，既有 `train_failed`/`publisher_failed`/`publisher_incomplete`/`handshake_invalid` 逻辑未改 |
| 本轮 patch 字节对照 | **通过** | 三个 patch 均在 `/tmp` 干净应用，逐文件与工作树字节一致 |
| 报告/预注册一致性 | **通过** | 预注册 §6、修订报告 §5/§11、`delivery_manifest.json` 均写明 terminal 缺失/非法停止且 `four_runs_started=false` |

因此可给：**实现 / CPU / 四跑具体方案准备的限定接受**。这不是四跑启动批准，也不含任何 N5 质量、收益或闭环结论。

---

## 1. 修复实现复核

`run()` 的原有顺序保留为：

1. supervisor 返回失败 → `train_failed` / `publisher_failed` / `publisher_incomplete`；
2. handshake 失败 → `handshake_invalid`；
3. 仅当仍为 `ok` 时进入 terminal 门；
4. 写 `results[run_id]` 与 `run_result_<arm>.json`；
5. `status != ok` → 记录后臂 `not_started` 并 `break`。

terminal 门（`scripts/tm_n5_runner.py:506-517`）：

```python
if outcome['status'] == 'ok':
    arm_root = (Path(attempt_root) if attempt_root is not None
                else Path(paths_by_run[run_id]['run_dir']).parent)
    arm = _arm_side(run_id, arm_root)
    outcome['terminal'] = arm['terminal']
    if not arm['terminal']['ok']:
        outcome['status'] = 'terminal_invalid'
        outcome['terminal_reasons'] = arm['terminal']['reasons']
```

核对结论：

- **是真实调用**：`_arm_side(run_id, arm_root)` 走 `_terminal_rows` → `_service_side` → `_terminal_status`，读取 `<run>/model/tmr_r3/terminal/{manifest.json,measurements.csv}`、`measurement_attempts.jsonl`、`tmr_r3/events.jsonl`、`r4/events.sqlite3`，不是只检查文件名或复用 handshake。
- **fail-closed**：`terminal.ok` 是全部 checks 的 AND；缺失 manifest/measurements/attempts/events/ledger 或任一污染项都为 false。没有“等一会再读”的静默重试，没有改变优化窗或 arm 顺序。
- **读盘时机成立**：train 退出顺序为 terminal capture → provider shutdown → `r4_flow.close()`（写 `run_end` 与 `integrity_service.json`）→ `r3_probe.close()`；supervisor 返回时 train 进程已退出，terminal manifest/CSV 与 R4 ledger 均已落盘。publisher 只写 handshake/provenance/ready，不参与 terminal 证据。
- **旧分支保留**：terminal 门只在 `status == 'ok'` 后执行；train/publisher 非零、grace 超时、handshake 无效仍按原分支失败，不会被 terminal 门改写或吞掉。
- **结果可见**：`terminal` 与 `terminal_reasons` 写入本臂 `outcome`，同时进入 `run_result_<arm>.json` 和聚合 `run_result.json`。

## 2. CPU 负例与正例（本轮独立复跑）

命令：

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_tm_n5_run_control.py
```

结果：**rc=0，7/7**。本轮只复跑运行控制；按任务边界**未重跑** N0/调度、分析器、R4 或 R1，也未调用真实 `run --execute`。

关键两例：

- **缺失负例**：fake publisher/train 均 rc=0、handshake mock 为 ok、run 目录完全没有 terminal 文件。断言并通过：
  - 只启动 2 个 fake 进程（publisher + train）；
  - `ctl_s0.status == 'terminal_invalid'`，`terminal.ok == false`；
  - `terminal_reasons` 含 `missing_terminal_manifest`；
  - `not_started == ['n5_s0','ctl_s1','n5_s1']`；
  - 不生成 `run_result_n5_s0.json`，聚合 `run_result.json` 保留同样状态与 `not_started`。
- **合法正例**：直接复用 `test_tm_n5_analysis` 的生产同名字段 fixture（terminal CSV/attempts、R3 manifest/events、真实 SQLite `events(event_id, stage, occurrence_id, monotonic_ns, payload)`）为四臂写合法终点。断言并通过：
  - 8 个 fake 进程全部启动；
  - 四臂均 `ok`，各臂 `terminal.ok == true`；
  - `not_started == []`，聚合 `ok == true`。

**“非法”分支说明（不新增测试门）**：run 与 analyze 共用同一个 `_arm_side`，已接受的 8/8 分析器用例已在同一函数上验证 `overrun_contaminated`、缺 receipt、错 `snapshot_digest`、早于 deadline 的 capture、deadline 后的 `accept_test` 都会使 `terminal.ok=false`。因此 run 侧对“非法”的映射由构造保证：同一 false → `terminal_invalid` + 同一 `reasons`。本轮不再为此另开 run-level 非法用例。

## 3. `attempt_root` 与首臂失败语义

- `--new-attempt`：`attempt_root = package/attempts/attempt_<nonce>`，`write_armed_runs` 将其写成 `<attempt_root>/<run_id>`；terminal 门直接把同一 `attempt_root` 传给 `_arm_side`，不会回读旧 `runs/`。本臂结果写 `<attempt_root>/run_result_<arm>.json`，聚合写 `<attempt_root>/run_result.json`，包级指针保留 `latest_attempt_root`。
- 非 `--new-attempt`：`arm_root = Path(paths_by_run[run_id]['run_dir']).parent`，即 `runs/`；与 `_arm_paths` 的 `<runs>/<run_id>` 布局一致，且与同一函数内 `residual_artifacts` 使用同一路径基准。
- 失败后：`not_started = run_ids[position+1:]`，只停止后续臂；不自动换 attempt、不自动补跑、不重试 terminal 读取。
- 单臂 `--arm` 同样成立：`_arm_side` 只解析该 `run_id`，不会把其他臂缺失误算到本臂。

## 4. patch 应用与字节一致性

在 `/tmp/opencode/n5_terminal_final/` 对三套基线副本执行 `patch -p1 --dry-run` 后实际应用，未写仓库：

| patch | SHA256 | 应用结果 |
|---|---|---|
| `terminal_stop_increment.patch` | `ceaaf0f0…3acf51804` | 干净；`tm_n5_runner.py`、`test_tm_n5_run_control.py`、报告/预注册/revision 摘要、新 `terminal_stop_fix_report.md` 全部与工作树字节一致 |
| `revision_increment.patch` | `21c6e20f…180a441739` | 干净；累计到 terminal 门后的全部文件字节一致 |
| `increment.patch` | `5e5e4ee6…2e9c59fc3` | 干净；`scene/__init__.py`、`train_slam.py` 与全部新增脚本/文档字节一致 |

关键当前文件 SHA256（与 `delivery_manifest.json` 的 `files` 一致）：

- `scripts/tm_n5_runner.py` `776ebfbe…824da4e6`
- `scripts/test_tm_n5_run_control.py` `fe65de8a…592763e4b`
- `docs/stage6/tmr_preflight/terminal_stop_fix_report.md` `990b6ac9…68cd253445`
- `docs/stage6/tmr_preflight/tm_n5_prepare_report.md` `cbe5c94a…e4e237b8980`
- `docs/stage6/tmr_preflight/tm_n5_prereg.md` `e5194f6d…fc4fc25ed2aa6`

未发现 patch 含整树历史噪声，也未发现对旧 raw/旧 review 的改写。

## 5. 报告/预注册一致性

- 预注册 §6 已写明：首臂失败包含 terminal 缺失或非法；仅 `terminal.ok=true` 继续，否则 `terminal_invalid` + `terminal_reasons` 后停止，不静默重试。
- 修订报告 §5 已补“terminal 缺失/非法也走首臂停止”；§11 记录同一修法、负例/正例和 7/7，并声明未重跑 N0/R4/R1、未启动四跑。
- `terminal_stop_fix_report.md` 的修法、CPU 结果、边界与 patch 描述和实际代码一致；`delivery_manifest.json` 的 `run_control.terminal_invalid_stops=true`、`cpu_checks.test_tm_n5_run_control=rc=0, 7/7`、`four_runs_started=false` 与实际一致。
- 未发现把本轮 terminal 门写成 N5 质量结论、四跑可执行或旧失败回填的表述。

## 6. 可以 / 不可以声明

### 6.1 可以声明（限定接受）

- 残余 P1-C2 已在实现与 CPU 层面关闭：terminal 缺失/非法不再被记为 `ok`，不会继续启动后臂。
- 负例只启动首臂的两个 fake 进程，首臂 `terminal_invalid` + reasons，后臂 `not_started`；合法同生产 schema 正例可继续，没有过度收紧。
- `attempt_root`、既有进程/handshake 失败分支、patch 字节复现、报告/预注册文字均一致。
- **四跑的具体方案准备（命令、停止规则、terminal 采纳门、attempt 布局）可以进入待批准状态。**

### 6.2 仍不能声明

- 不能声明四跑已批准或已可执行；本轮未启动四跑，也未启动 GPU/ROS/publisher/训练。
- 不能声明 N5 质量有效、收益已通过、服务/预览达标或动态发布闭环。
- 不能声明旧 M2V/SCALE-V/G/D 失败已回填，或所有优化步 finite。
- 不能把 SCALE-V 的真实字段探针写成对旧实验结论的重审或追认。

## 7. 一句话复核意见

**§5.3 要求的 terminal 门、失败状态/原因、后臂 `not_started`、合法同 schema 继续、attempt 根目录和旧分支保留均已核实，patch 与报告/预注册一致；残余 P1-C2 关闭，可给实现/CPU/四跑具体方案准备的限定接受，但仍不含任何 N5 效果结论，四跑需用户另行明确批准。**
