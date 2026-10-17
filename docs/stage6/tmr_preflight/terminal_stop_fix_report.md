# N5 首臂 terminal 停止门修复报告（P1-C2）

日期：2026-10-22  
对象：`tm_n5_prepare_final_review.md` §5.3 指出的唯一残余 P1-C2——train 子进程 rc=0、handshake ok，但 terminal 缺失/非法时，`run()` 仍把该臂记为 `ok` 并继续启动后续臂。  
边界：本轮只做该最小修复和对应 CPU 复验；**未启动 GPU、ROS、publisher、训练或四跑，未调用真实四跑的 `run --execute` 入口，未重跑 N0/R4/R1**。原有首版报告、两份独立 review、`plan.md`、`review.md` 与旧 raw 均未改写。

## 1. 修复前事实

最终 review 的独立反例已经显示：fake publisher/train 均 rc=0、handshake mock 为 ok、run 目录完全没有 terminal 文件时，四臂全部被记为 `ok`，`not_started=[]`，共启动 8 个进程。这与预注册 §6 “terminal 缺失立即停止序列、后续臂记入 `not_started`”直接冲突。

原 `run()` 只在 supervisor 与 handshake 之后处理：

```python
if outcome['status'] == 'ok' and not handshake['ok']:
    outcome['status'] = 'handshake_invalid'
...
if outcome['status'] != 'ok':
    not_started = list(run_ids[position + 1:])
    break
```

`handshake_report_status` 只检查 publisher 的 `phase/released/published_total`，不读取 terminal manifest/measurements/attempts/events/R4，因此 terminal 缺失或非法不会改变 `outcome['status']`。

## 2. 本次具体修改

### 2.1 `scripts/tm_n5_runner.py`

在 handshake 判定之后、写 `results[run_id]` 之前增加 terminal 门：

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

行为：

- 复用现有 `_arm_side`，检查该臂真实 terminal manifest、R3 events、terminal CSV/attempts、R4 ledger 和服务窗；只有 `terminal.ok=true` 才继续。
- 任何缺项/非法项都 fail-closed：`status=terminal_invalid`，`terminal_reasons` 保存原因，并走既有首臂 `break`，后续臂写入 `not_started`。
- 不做“等一会再看”的静默重试，不改变 arm 顺序、服务定义或优化窗。
- `--new-attempt` 时使用本次 `attempt_root`；否则从实际启动的 arm 路径解析 runs 根目录，避免把旧 `runs/` 或旧 attempt 当作本臂终点。
- train/publisher 非零、`handshake_invalid`、`publisher_incomplete`/`publisher_failed` 的既有分支不变。

### 2.2 `scripts/test_tm_n5_run_control.py`

新增两个 CPU 用例，并保留原有 5 个 grace/首臂用例：

1. **terminal 缺失负例**：fake publisher/train 均 rc=0，handshake ok，run 目录无 terminal 文件。断言只启动 2 个进程，`ctl_s0.status='terminal_invalid'`，`terminal_reasons` 含 `missing_terminal_manifest`，`not_started=['n5_s0','ctl_s1','n5_s1']`，且不生成 `run_result_n5_s0.json`。
2. **合法同 schema 正例**：直接复用 `test_tm_n5_analysis` 的生产同名字段 fixture（terminal CSV/attempts、R3 manifest/events、真实 SQLite R4 表结构）为四臂写合法终点。断言 8 个 fake 进程全部启动、四臂均 `ok`、`terminal.ok=true`、`not_started=[]`，排除“永远 `terminal_invalid`”的过度收紧。

## 3. CPU 复验结果（无设备）

解释器：`/home/zcyf/anaconda3/envs/gs_env/bin/python`；所有命令 `CUDA_VISIBLE_DEVICES=""`。日志与 rc 在 `output/s6/tmr_preflight/n5_prepare/evidence/terminal_stop/`。

| 检查 | 命令 | 结果 |
|---|---|---|
| 编译 | `python -m py_compile scripts/tm_n5_runner.py scripts/test_tm_n5_run_control.py scripts/test_tm_n5_analysis.py` | rc=0 |
| 受影响运行控制 | `python scripts/test_tm_n5_run_control.py` | rc=0，**7/7** |
| 必要分析器 | `python scripts/test_tm_n5_analysis.py` | rc=0，**8/8** |

负例实际输出：

```text
N5 RUN CONTROL CHECK PASS: process rc=0 + handshake ok but missing terminal -> terminal_invalid, only two processes launched
N5 RUN CONTROL CHECK PASS: valid production-schema terminal keeps the sequence running
N5 RUN CONTROL CHECKS PASSED: 7
```

本轮未重跑 N5 调度/credit、R4、R1、budget-runner、prepare 或 dry-run；这些既有结果不因本修复改变，也没有被追认为本轮新证据。未启动 GPU/ROS/publisher/训练，四跑未执行。

## 4. 产物与基线

- 修改前基线：`output/s6/tmr_preflight/n5_prepare/terminal_stop_before/`，含当时的 `scene__init__.py`、`train_slam.py`、`tm_n5_runner.py`、两个既有 N5 测试、`test_tm_n5_run_control.py`、报告/预注册/revision 摘要，以及 package 元数据和旧 patch 快照；`SHA256SUMS.txt` 固定该基线。
- 本次增量 patch：`terminal_stop_increment.patch`，基线为 `terminal_stop_before/`，只含 terminal 门、运行控制测试和对应文档。
- 上一 revision 基线到最终当前文件：`revision_increment.patch`，基线为 `revision_before/`；已重生成并包含本次 terminal 门。本轮前的 revision1 patch 快照保留在 `terminal_stop_before/`。
- 原 dirty 基线到最终当前文件的总 patch：`increment.patch`，基线为 `before/`；新增文件从 `/dev/null` 创建。
- 校验：`terminal_stop_patch_check.json`、`revision_patch_check.json`、`patch_check.json` 分别在 `/tmp/opencode/` 对对应基线 `patch -p1 --dry-run` 后实际应用，应用结果与当前工作树逐文件 SHA256 一致；`delivery_manifest.json` 更新全部 hash、基线、证据和“四跑未启动”状态。
- 旧 raw、首版报告、`tm_n5_prepare_independent_review.md`、`tm_n5_prepare_final_review.md` 均未覆盖或改写。

## 5. 限定结论

- 可以声明：`run` 的首臂停止合同现在覆盖 train/publisher 非零、`handshake_invalid`、`publisher_incomplete`/`publisher_failed`，以及 **train rc=0 + handshake ok 但 terminal 缺失/非法**；后一种情况记 `terminal_invalid` + `terminal_reasons` 并停止，后续臂 `not_started`。
- 可以声明：负例只启动 2 个 fake 进程；合法同 schema 正例可继续，未把合法终点误判。
- 不能声明：N5 质量有效、四跑可执行、动态发布闭环、旧 M2V/SCALE-V/G/D 失败已回填、预览固定 2 Hz 或所有优化步 finite。
- 本报告只收口 P1-C2；不新增加盖 deadline、等待时间或其他非阻断加固项。
