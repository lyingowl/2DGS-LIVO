# SCALE-D 单次修复版 ON 验证预注册（仅准备，未执行）

日期：2026-10-21  
状态：**未执行，待用户审核**。本文件只准备一次固定版本的单次诊断，不重跑旧 OFF/ON，不做旧根因复现变体。

## 1. 本次回答与不回答的问题

本次只回答：

> 在应用 SCALE-D 最小 extend 修复后，真实 GPU run 中若实际出现 N=1/2（以及单列的 N=3）小批量扩展，其后快照的 `_scaling` 是否保持有效？

本次**不**回答旧 run 的失败谓词/数值，也不试图复现旧 `extend_xyz`。旧 run 的谓词、`+inf`、无 NaN 均未观测；它们只是 CPU float32 机制级结论。修复版 run 即使无失败，也不能反推旧 run 根因；修复版 run 若仍失败，按真实诊断谓词重新定位，不据 `+inf` 自动认定旧机制仍为因。

不回答质量、遗忘、N=5 候选有效性；不生成 OFF/ON 对照；不改变训练参数、budget、identity/probe；不启动 M3、四跑或新采样协议。

## 2. 固定输入、版本与预算

- 输入：本轮 M2V-R 当前 bag（seed 0），同一冻结 identity split 与 probe；运行时从 `output/s6/tmr_preflight/m2v/identity/` 复制并校验。
- 臂：仅 ON 一次，不做 OFF；不准备旧 baseline 复现分支。
- 版本：已应用 SCALE-D 增量补丁（含 extend 小批量修复、失败诊断、可选停止开关）。
- 预算：`ready + (140 - 0.130743) = ready + 139.869257 s`。这是**优化截止**，不是整个进程墙钟；初始化、ready 前启动、失败后 terminal 记录、后终评/收尾可让进程总时长超过它。120/140 仍为附加目标，150 s 仅硬退出上限；不延长、不补 checkpoint。

## 3. 唯一可执行入口

新增：`scripts/tm_scaling_validation.py`，复用 `scripts/tm_budget_v2_runner.py`，运行时生成新包，不写旧 `m2v_run`：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py prepare
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py dry-run
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py run --execute
```

运行时包：`output/s6/tmr_preflight/scaling_validation`。诊断目录固定为：

```text
output/s6/tmr_preflight/scaling_validation/runs/on_s0/diagnostics
```

不保留 `<run_dir>` 占位。`prepare`/`dry-run` 为纯 CPU；只有 `run --execute` 才启动 GPU/ROS，本轮不执行。入口对 train 子进程实际设置 `TMR_SNAPSHOT_DIAG_DIR=output/s6/tmr_preflight/scaling_validation/runs/on_s0/diagnostics`，无需手工 `export`。

## 4. 首次 `_scaling` 失败停止机制

- 入口只对 train 子进程设置 `TMR_SNAPSHOT_DIAG_DIR` 与 `TMR_STOP_ON_SNAPSHOT_MISSING="invalid render tensor: _scaling"`；publisher 不设置。
- 生产代码默认 OFF：`TMR_STOP_ON_SNAPSHOT_MISSING` 未设置、空、`0`、`false` 时行为不变。
- 匹配的 `snapshot_missing` 发生后，`R3Probe` 设置诊断停止标志与 `frozen`，训练循环在下一个 guard 退出；不 killall、不外部杀 publisher。该停止只用于本次诊断，不改变旧 run 或默认训练。
- 首次 `_scaling` 失败后停止是预期；若先出现其他 `snapshot_missing`，不匹配停止选择器，继续到共同截止/terminal，或按异常退出判 invalid。
- 停止机制与命令解析只用 CPU 自检模拟，不启动真 run。

## 5. 必须记录的观测

| 观测 | 用途 |
|---|---|
| 每次 `[EXTEND] … added=N total=M`、对应 ROS 时间、iteration | 确认是否实际发生 N=1/2/3 小批次 |
| 该次 extend 的 `map_epoch_before→after`，以及是否在最后一次成功快照之后 | 连接操作与快照，不把最后 writer 直接当根因 |
| `events.jsonl` 的 `map_mutation.kind` 与 `map_epoch` | 通过事件连接 operation；payload 不单独写该字段 |
| 每次 `snapshot_completed` / `snapshot_missing`、`failure_detail`、诊断 JSON | 真实谓词/计数/最多 32 项异常索引 |
| 失败前 `optimizer_completed.finite_loss` 与 `map_epoch` | 说明 loss 是否有限；有限 loss 不能排除参数非有限 |
| terminal 原始快照的 scale finite 状态 | 成功 terminal 原始快照可作为 scale finite 证据（明确不等于 strictD） |
| `prune_log.csv` 与跨 deadline 的 mutation | 持久性间接证据；跨 deadline strict 结论单独判 |

## 6. 判定规则（替换旧版反向逻辑）

1. **仍出现 `_scaling` 失败**：以诊断 JSON 的真实 `failed_predicates` 和值为准。若为 `finite` 且有 `posinf`，记录实际来源；若修复路径已覆盖 N=1/2，则必须复查补丁是否真正应用/是否走了其他写入路径。若为其他谓词，按新证据定位，不自动宣称旧 `+inf` 机制仍为因。不能只凭日志无 ERROR 判通过。
2. **无 `_scaling` 失败，且实际发生 N=1/2 小批次、其后快照 `_scaling` 有效**：支持对应 N=1/2 分支修复。必须同时具备“实际小批次”和“其后有效快照”两个条件。
3. **只发生 N=3**：N=3 单列；`N=3` 的有限但巨大值需要单独观察质量/尺度风险。只有 N=3 不能证明 N=1/2 分支修复。
4. **没有发生任何 N=1/2/3 小批次**：未覆盖，不是通过；不能拿空结果证明修复有效。
5. **实际发生小批次，但之后没有快照（因 deadline、其他异常或停止）**：对该分支无结论；按其他问题另行定位，不记为通过或失败。
6. **`added=2` 仍出现**：这是正常预期，修复不丢点；它不再是“未覆盖”的证据。覆盖与否只看实际 N 和其后快照有效性。
7. **成功 terminal 原始快照**：可作为 scale finite 的证据，但明确不等于 `strictD`；deadline 跨写/strict 判据不变，严格失败仍保留。
8. 旧 M2V-R 的 `strict_same_budget_quality_adopt=false`、`C`、`G`、`D_terminal` 结论不因本 run 改变。

## 7. 不执行声明

本轮未启动 GPU、ROS、publisher、训练或任何 bag 重放；只做了 CPU prepare/dry-run/selftest 与停止机制模拟。以上仅为审核用预注册。
