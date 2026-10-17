# SCALE-D 限定最终复验

日期：2026-10-21  
范围：只复核上一轮独立复核 §10 的必要修订，以及本轮新增的单次 ON 入口与失败停止差异；已接受的 kernel 小 N 缺陷与 `extend_xyz` 修复不重查。未启动 GPU/ROS/publisher/训练，未改源码、plan、旧 run 或旧报告。

## 1. 结论

**限定接受（limited accept），无真实阻断。** 上一轮 §10 的五项必须修订均已落实到报告/预注册；新增停止开关默认 OFF，匹配 `_scaling` 失败时确实冻结/停止，训练与 Provider 均读取 `stop_requested()`；失败发生在 deadline 前时不会被写成 deadline-reached terminal，也不会无限等待 publisher。单次 ON 入口的 `prepare`/`dry-run` CLI、冻结 identity/probe、诊断环境路径、139.869257 s 预算与单臂约束均通过 CPU 复验。

本结论不包含 GPU 实测、旧根因确认或修复版 run 的成功结论；`run --execute` 本轮未执行。

## 2. §10 必要修订核对

| §10 要求 | 当前文本/实现 | 判定 |
|---|---|---|
| 旧 run 只观测到 `_scaling` 字段；`finite`/`+inf`/无 NaN 是 CPU 反例，根因为高置信候选 | 报告 §1/§2 已分开“已观测/未观测”，明确旧 run 无失败张量 | 通过 |
| 最后 map writer 不是小批量本身；候选是 792 后首次 `added=2`；`added == len(new_xyz)` | 报告 §4/§5 已写明，850 只是后继结构写入 | 通过 |
| “正常 hash/指标未改”限定为 `n>=4` 原路径和诊断补丁 | 报告 §1/§6 已限定 `n<4` 修复会改变 digest | 通过 |
| `create_from_pcd` 同类路径须披露或保护 | 报告 §1/§4 明确 bootstrap 点数须 `>=4`，本轮 bootstrap 为 559，未扩 scope | 通过 |
| 预注册只保留一个 run 目的 | §1 明确只回答“修复版 ON 是否在小批量后保持 `_scaling` 有效”，不回答旧根因 | 通过 |

固定 ON 的判定规则仍正确：必须“实际发生 N=1/2 小批次”且“其后快照 `_scaling` 有效”才支持对应分支；没有任何小批次是未覆盖，不是通过；`added=2` 继续出现是修复不丢点的正常预期；运行修复版无失败不能反推旧根因。N=3 单列，有限但异常巨大；有限 loss 不能排除参数已非有限。

## 3. 停止开关与单次入口

- 默认 OFF：选择器只读 `TMR_STOP_ON_SNAPSHOT_MISSING`；未设置、空、`0`/`false`/`off`/`no` 均不停止。精确匹配 `invalid render tensor: _scaling` 时设置冻结/停止标志；其他字段不匹配。
- 真实接口复验：完整构造 `R3Probe` 并绑定未来共同 deadline 后，匹配失败会 `frozen=true`、`stop_requested()=true`，但 `common_deadline_ns` 不变、`deadline_reason=None`。训练循环在 `train_slam.py:3368,4011,4120` 读取停止；Camera/PointCloud Provider 的 `_measurement_closed()` 在摄入前读取 `stop_requested()`（`scene/__init__.py:427,997` 及 bootstrap/extend 前重检）。
- deadline 前停止不写伪 terminal：若 run 在 deadline 前结束，`train_slam.py:4631-4638` 写 `terminal_missing`，`reason=run_ended_before_common_deadline`、`deadline_reached=False`，不创建 `terminal/`；`frozen` 分支也跳过 deadline-missing 目标收尾（`train_slam.py:4713`）。复验记录同结果。
- publisher：`supervise` 只对自己启动的 publisher/train 调用 `_stop`，无 `killall`/`pkill`/`os.kill`；train 退出后终止自己的 publisher，不无限等待。
- 入口：`prepare`/`dry-run`/`run` 均为单 `on_s0`；CLI `prepare` 与 `dry-run` 实际可运行。运行时复制并逐字节校验 `identity_split.json`、`probe40.json`；只给 train 子进程设置诊断目录与停止选择器，publisher 环境不设置；`run` 无 `--execute` 拒绝启动。
- 预算：`ready + (140 - 0.130743) = ready + 139.869257 s` 是优化截止，不是进程总墙钟；初始化、ready 前启动、失败后 terminal 记录与收尾可超过该值。入口与预注册均如此表述。

## 4. 证据与旧 run 事实

- 旧 run 直接事实仍只有 `snapshot_missing.reason = "invalid render tensor: _scaling"`（iteration 851 exit、1146 terminal）；没有失败张量/checkpoint/PLY，谓词与值未观测。
- CPU float32 机制级结论：N=1/2 为 `+inf`；N=3 为有限但异常巨大（`_scaling≈43.812`，激活尺度约 `1e19 m`）；N>=4 正常。不是 GPU kernel 实测，也不是旧 run 捕获。
- 旧 run bootstrap 559 点，满足本轮声明的 `>=4` 前提；`added` 等于 `extend_xyz` 输入点数；792 后两次 `added=2` 是候选时间线证据，不是失败张量直证。
- 诊断仍只在失败分支收集，最多 32 个索引；正常路径不增加全量同步/写文件，正常快照 digest 不受诊断补丁影响。上一轮已核，本轮不重跑数值。

## 5. 交付哈希、补丁与 docs

本轮以最新交付为准，不采用上一轮复核中的中间哈希：

- `increment.patch`：`9ad79ad85cf57113775d2338c895165c16b0e33b3a7acc51928242610dcb3760`
- `check_apply.py`：临时树 dry-run + apply 通过，`mismatches=[]`，`temp_apply_matches_worktree=true`；未写工作树
- `utils/tmr_boundary.py`：`b81c3a40…b21c`
- `scripts/tm_scaling_validation.py`：`f99d3211…4e83`
- 报告：`13b79071…893a`；预注册：`d61f7d18…13b`
- `delivery_manifest.json` 的 baseline、current targets、docs 哈希均与当前文件一致；补丁是相对 dirty baseline 的增量，不是 clean HEAD 补丁

上一轮 `review_checks.json` 中的 `8d3b…`/`f3fb…` 是当时快照，已被本轮 `9ad7…`/`b81c…` 取代，不能当作最终哈希。

## 6. 非阻断备注

- CPU 表仍写 N=3 `_scaling≈43.7`，而 §1 与独立复算为 `43.812`；数值结论一致，只是位数未统一，不影响判定。
- Provider 停止入口复用 `r3_common_deadline` 字符串作为拒绝原因；这是事件标签，不改变 `stop_requested()` 的复合语义，也不写 terminal 或 `deadline_reason`，不构成本轮阻断。
- 本轮未执行真实 GPU 单次 ON；实际失败谓词、旧根因与修复有效性仍只能由后续按预注册执行的 run 回答。

## 7. 产物

- 本文件：`docs/stage6/tmr_preflight/tm_scaling_diagnostic_final_review.md`
- CPU 复验脚本：`output/s6/tmr_preflight/scaling_diagnostic_review/final/verify_final_review.py`
- 复验结果：`output/s6/tmr_preflight/scaling_diagnostic_review/final/final_review_checks.json`
- 官方入口自检复跑：`output/s6/tmr_preflight/scaling_diagnostic_review/final/validation_selftest_recheck.json`
