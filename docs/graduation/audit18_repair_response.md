# AUDIT-18 独审定点返修响应

返修时间：2026-11-12T06:09Z（运行时 UTC）
Coder：单一 Coder / run owner。模型实际顺位：DeepSeek v4.1 Flash Free（429）→ GLM5.3 Flash Free（429）→ OpenCode Go DeepSeek v4.1 Flash（当前）。
独审：Codex（实际 Reviewer；Gemini 超时、无裁定，不记为已审）。审查文件：`docs/graduation/audit18_review_codex.md`。
裁定：**REQUEST CHANGES；R0-F 原“一次 GPU 会话”协议 FAIL。**
本文件只登记返修，不自我关闭审查；等待 Codex 定点确认。

## 0. 返修边界

- 允许改动：`docs/graduation/audit18_report.md`、`docs/graduation/external_online_readiness.md`、`output/graduation/audit18/` 的状态/派生 CSV/解释字段、必要 CPU 例。
- 未做：GPU、ROS、重放、训练、下载、安装、新 hash、派代理、重开原实验。
- 未改：`plan.md`、`progress.md`、`research/archive/legacy/plan_audit.md`、旧产物、冻结源、原测量 `frames.csv`/`summary.json`/`states.csv` 数值。
- 新增解释性文件：`output/graduation/audit18/errata_20261112.json`。

## 1. 逐条返修

| 独审点 | 实际改动 | 证据 | 剩余限制 |
|---|---|---|---|
| 会话总数应为 2，原单次协议 FAIL | `status.gpu_session_count=2`；`gpu_sessions` 明确 valid=1、invalidated=1、pre-CUDA=2、original_protocol=FAIL；报告新增“触 CUDA 会话总数=2”“累计 ~7.4 s 不能抵次数” | `status.json`；`docs/graduation/audit18_report.md` 2.1/2.2；`gpu_run_attempt1_failed.log` | 无效会话 ~4 s 是估计，精确未测；总时长不能合并为一次 |
| R0-T 状态时间/正式 ATE | 保留源码核对：状态是 LIVO 流程的 LIO 发布相位（图像 header+0.1 s），不是原始 header/扫描末/VIO 后状态；正式 ATE 仍 NA，0.1457569392 m 仅诊断代理 | 报告 1.2/1.3；`ate_summary.json` | 外参未证，不能升级为定位精度 |
| R0-T 时钟/GT 证据强度 | 报告改为“起中末抽样，不是全包逐条无漂移”；GT 是 180 采样、≤1 µs 时间邻域、最大位置差约 5e-7 m，不是 52,134 条逐条严格相等 | `clock_audit.json`；报告 1.2 | 抽样证据 |
| 不追认前置 source freeze/测试时序 | 报告写明 `source_freeze.json` 05:32:15Z 晚于重放 05:21:23–05:24:06Z，只能作事后身份记录；12 项测试缩窄为后处理/关联/ATE/CSV，不覆盖 ONLY_LIO/LIVO 顺序/原 odom-TF 注入时钟；无运行前通过留存 | `timebase/source_freeze.json`；`attempts/replay_attempt1/meta.txt`；报告 1.1/1.2/7 | 脚本 mtime/命令支持窗口身份，但完整源码/命令预冻结仍 UNVERIFIED |
| R0-F 事件/host 口径 | 报告明确 event 只覆盖当前流、冻结快照无 submodules、扩展来自 gs_env、跨流关系未证；host 含调度/同步；两套不相加；无调用方 D2H/写图记为“未测”，不外推扩展内部标量传输 | 报告 2.2；`summary.json` | 不能称经核实的全设备 GPU-only |
| protocol 事后重建不可伪作预冻结 | `protocol.json` 保留 `reconstructed_after_preflight_overwrite=true`、`created_unix` 为产物 mtime 上界，并新增 `pre_freeze_proven=false`；preflight 改只写 `preflight.json` | `render_benchmark/protocol.json`；`preflight.json`；报告 2.2 | 没有持久化运行前冻结证据 |
| R0-T play 143.43 s 与 meta 约 163 s 分开 | 报告拆为“rosbag play 墙钟 143.432677243 s”和“meta 起末 163 s（含启动/排空/关闭）”；构建 76 s 标明只是 attempt3 成功构建 | `meta.txt`；`build_attempt3.log`；报告 1.1/1.3 | 三次诊断总时长未保留 |
| 所有历史手写 UTC 无法核记 | 报告执行账本改为“时间来源混合”；明确除 replay meta 起末和本次返修运行时外未独立核记；`status.timestamp_integrity` 同样记录 | 报告第 6 节；`status.json` | 不新伪造，不追认旧标签 |
| observation 均值单位/分母错误 | CSV 改为 `594.4005361930294 us/received message`，derivation `observe_us_total / received_total = 3325671 / 5595`；报告同步 | `provenance/service_evidence.csv`；报告 3.2 | 仍是 observation timer，不是端到端延迟 |
| batch_extended 查询条件错误 | CSV 改为 `stage=cloud_outcome AND reason=batch_extended`，保留 2358；注明 `stage=batch_extended` 单独为 0 | `service_evidence.csv`；A6 `r4/events.jsonl` 复核 | 仅派生计数 |
| lifecycle 4462 vs 4461 不归因 | CSV/报告删除“一次 step 提交未完成”；只保留计数，注明差 1 原因未独证，不改 TB-1 固定 4462 事件/速率口径 | `frame_lifecycle.csv`；`service_evidence.csv`；报告 3.2 | 无提交/完成收据，不归因 |
| 显存单位/差额/采样下界 | 删除错误换算与“硬件缩水”解释；分别记 torch 5913.25 MiB（6,200,492,032 B）与 nvidia 6144 MiB，差额 unknown；整卡 1934 MiB 改为 sampled lower bound；并行负载保持 unknown | `summary.json`；`parallel_load_note.json`；报告 2.2 | 3 个 0.2 s 采样，非真峰值；事后空 compute-apps 不证明运行时无并行负载 |
| 关闭 depth_completion 不能绕过 | R0-B 文档删除 `depth_completion:false` 可行路径，改为：`Dataset` 无条件构造 `DepthCompleter`，构造期仍读取/反序列化 engine；需改代码并另立合同，本轮未执行 | `external_online_readiness.md` 第 6 节；报告 R0-B 第 2 条 | 未改代码、未构建、未运行 |
| 27.3 dB 与 8 GB 归属过强 | 27.3 保持 UNRESOLVED；原文只写 PC 平台 RTX 3060，不是明确 Laptop/6GB；8 GB 不归当前 6144 MiB，不能据此否定原实验或 27.3 复现 | `claim_27_3.json`；报告 3.1 | 原实验硬件/协议仍未知 |
| sim_time 不能由 source==publication 推导 | `load_states` 读取 CSV 真实 `sim_time`；`publication_clock.sim_time` 使用该字段；新增 `sim_time=1` 且两时钟不等的 CPU 回归，只运行该用例 | `timebase/audit18_timebase_ate.py`；`test_audit18_timebase_ate.py`；运行输出 | 原 `states.csv` 全为 0；修复不改变 ATE |
| 保护范围/根工作树 | 报告与状态保留：根 scripts 仅 benchmark+测试，R0-T 工具在 output，未改 plan/progress/audit/旧产物/冻结源；其他未提交工作不归罪于本轮 | `status.protected_not_modified`；报告写入范围 | 证据强度限于本轮改动 |
| 额外 SHA 不背书 | R0-B 文档注明 8 个 SHA 前缀是额外动作、非必要证据、未复算；benchmark 移除新增整份 frozen-manifest SHA 计算，保留原恢复链 `verify_images=True` 图像身份校验 | `external_online_readiness.md`；`scripts/benchmark_terminal_render.py` | 历史额外 hash 已发生，如实记，不重复算 |
| 不得篡改原测量数值 | 未改 `frames.csv`、`summary.json`、`states.csv`；修正写入 `errata_20261112.json` 和派生 CSV/状态 | `errata_20261112.json` | 解释字段修正不覆盖原证据 |

## 2. 本次实际运行的 CPU 检查

1. `python3 -m unittest test_audit18_timebase_ate.StateAuditTest.test_publication_clock_reads_sim_time_not_equality -v` → 1 test OK。
2. `load_states(states.csv)` 读取 2800 行，`sim_time_values=[0]`，`source_equals_publication=0`，确认字段来源改变但原数据不变。
3. `python3 -m py_compile scripts/benchmark_terminal_render.py` → OK（移除 SHA 门后仅做语法检查）。
4. `json.tool` 校验 `status.json`、`claim_27_3.json`、`parallel_load_note.json`、`protocol.json`、`errata_20261112.json` → 通过。

未重跑 15 项 render 全套、未重跑 12 项后处理全套、未重跑 GPU/ROS/回放；符合“只核变更字段及相关 CPU 例”。

## 3. 不可擦除的失败与仍未解决项

- **R0-F 原单会话协议 FAIL 保留**：2 次触 CUDA（valid=1 + invalidated=1，pre-CUDA 失败=2）；累计约 7.4 s 不能抵次数。数值只可引用为第二次有效会话的纯 render 观测。
- **R0-T 正式 ATE 仍 NA**：UGV marker/body → MID-360 IMU 外参未证；0.1457569392 m 只是异原点诊断代理。
- **27.3 dB 仍 UNRESOLVED**：无数据集/split/分辨率/预算/checkpoint/度量定义；8 GB 不归当前机器。
- **Gaussian-LIC 仍 NOT READY**：缺权重/engine/依赖/四路适配器/fixed40 排除；6 GB 未知。
- **R0-F 整卡峰值/并行负载**：采样下界，非真峰值；并行负载 unknown。
- **前置冻结/测试时序**：未证，不追认。

## 4. 状态

本返修不声称独审已关闭，也不自评 PASS。请 Codex 只按上表定点确认；Planner 入账时请分开“数字可限定引用”“文书返修待确认”“执行协议 FAIL 不可擦除”。
