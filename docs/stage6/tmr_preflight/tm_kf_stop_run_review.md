# KF-STOP-3 真实单臂运行独立复核

日期：2026-10-22  
Reviewer 范围：只读复核报告、delivery/hash manifest 与唯一 attempt `output/s6/tmr_preflight/kf_stop_gate/attempts/attempt_20261022T143722Z/` 的原始账本。未重跑准备测试；未运行 ROS/GPU、未重试；未改源码、计划、报告、冻结包或 attempt。本文件与同名 JSON 是本次唯一新增文件。

## 分项裁定

| 项目 | 裁定 | 证据范围 |
|---|---|---|
| `mechanism_acceptance` | **通过（仅限本次受限 ctl_s0）** | stop-gate 原始 JSONL、summary、R3 map mutation ledger、同一 terminal；所有写入在 D 前完成并排空。 |
| `quality_endpoint_legal` | **通过协议合法性门** | R3 terminal receipt complete；fixed40 40/40 valid；两替代均来自同一 digest/epoch。此项不是质量收益或 AUX 采纳。 |
| `realtime/service` | **失败/证据不足** | R4 `realtime_pass=false`、`measured_realtime=false`；timely、transport drop 未达门槛，preview/resource/integrity/window 不足。 |
| `report_usable` | **可用，但应附下述最小勘误和未闭合计数说明** | 实跑、端点和服务结论基本如实；handshake 的 released/published 数字有一处口径错误。 |

## 截止与原始 stop-gate 账本复算

独立从 `release_plan.json`、R4 `ready`/`deadline_bound`、R3 manifest 和 `stop_gate.jsonl` 核对：

- 权威共同 ready 为 `136545502999794 ns`（R4 `ready`，与 R3 `ready_monotonic_ns` 一致）；release plan 的 `(140.0 - 0.13074326515197754) / 1.0` 给出 **139.869256735 s**，因此 D=`136685372256529 ns`。相对名义 139.869257 s 为 −265 ns，R4/R3/terminal deadline 相同。
- C=`136684872256529 ns`，恰为 D−500,000,000 ns。训练 measurement stop=`136684920974294 ns`，即 C 后 48.718 ms、D 前 451.282 ms；R4 service window 因此没有覆盖到原定目标终点。
- 原始 stop-gate JSONL 共 2,983 行：1,489 `started` 与 1,489 `completed`，token 均一对一，无缺失/重复配对；failed、aborted、rejected、unknown completion 均为 0。C/D 时和最终 active 均为 0；`new_starts_after_C/D=0`、`completion_after_D=0`。
- 所有 kind 的 start/completion 数相等：bootstrap 1、pointcloud_extend 607、densify_and_prune 4、SH degree 1、voxel_update 438、optimizer_step 438。唯一跨 C 完成项是 optimizer `iter:1437`：C 前提交 73.831 ms，C 后完成 18.082 ms、D 前 481.918 ms；这是 C 前已接纳工作，不是 C 后新提交。D 后无完成。
- bootstrap 的 gate 记录明确为 `PRE_BOUND`：在绑定 ready 前启动并完成；不与 bound 后 gate writer 混算。R3 map mutation ledger 612 行（bootstrap 1、extend 607、densify 4），无失败、无 sync 失败、无 D 后写入标记。
- DRAINING 后排空等待 442.487 ms，随后 CLOSED、active=0；terminal 于 D 后捕获，未移动 D。map-write queue depth 仍为 unknown/null，不能用 optimizer pending 代替。

## R3/R4、终点快照和 fixed40

- R3 terminal receipt `complete`，438 receipts、59 条受支持 terminal measurement；无 overrun、无 map mutation failure/after-D、`terminal_stop_gate_valid=true`。
- terminal digest=`3ae934f74a151dac5c65fcbce0f7c492ced4ba4dbd82d701186dd6a8210de63d`，`tmr-digest-v2` map-content digest=`94d77a6910df9013130960425ff8a77fa036af13baf7ca35af740365f0b2c0d6`，epoch=1055，31,706 Gaussians。capture source watermark=`138.600041866` bag-progress s。
- 主 fixed40 CSV 为 40 行数据，manifest `status=valid`、40/40；terminal digest、map-content digest、epoch 均相符。主评测 RGB/odom watermark 均为 `138.137328609`，低于 terminal consumed watermark；渲染耗时 0.343 s，明确在 deadline 后。
- 两条替代位姿（records 4136/8224）为 2/2 valid。`alternatives.csv` 两行拥有同一 capture monotonic 时间、same map-content digest、snapshot digest 和 epoch=1055，source consumed watermark 与 terminal 一致；只用于 pose sensitivity，不替代主40。这里验证的是同一冻结快照，不是独立位姿真值或质量对照。
- endpoint analyzer 的 `quality_endpoint.legal=true`、runner terminal/fixed40 checks 均通过；R4 的 integrity `partial`/service 失败不能被改写为服务通过。R3 信息边界仍明确为 Provider observed only、upstream/drop/pending unknown、bag-record boundary，message-internal composition 未验证。

## 实际命令、时钟、退出和冻结完整性

- attempt `commands.json` 中实际 `ctl_s0` train argv 与冻结单相符：包含 release plan、R3/R4、submit ledger、stop gate、0.500000000 s margin、fixed40/alternatives、N0/window32/reset0.1/AUX skip/recv；唯一 arm，无后臂。
- task-local ROS master=`http://127.0.0.1:52123`，在 train node 初始化前 pin，`use_sim_time=false`。`clock_preflight.json` 为 recv 模式、`now_ros` 与 wall 相差约 17 μs，recv/chosen age 0.179 s（门槛4 s）；header age约 60,242,617 s 被明确标为 source-clock only、未与 wall 比较。
- runner/train/publisher rc 均为 0；handshake phase complete、failure=null、released=true，publisher 在 10 s grace 内正常退出。训练清理日志 22:39:51.242，publisher handshake 收尾 22:39:53.499，相差约2.257 s。
- 冻结 anchor 实测 SHA=`e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4`；`hashes.sha256` 的17项逐项匹配。9 named source、16 consumed source、6 input 条目均无漂移；109-file attempt inventory 与实际文件集合完全相同，109/109 digest匹配。
- 本轮 `execution_noop.patch` 为0 bytes；hash manifest 引用已审 R2 总任务 patch `1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e`，没有新源码 patch。原 attempt 未被改写。

## 服务量与未闭合口径

以下是独立从 R4 `events.jsonl`、`integrity_service.json` 与其 counter boundaries 核对的绝对量；不可合并成一个分母：

- R4 接纳 359 train + 59 test = 418；policy reject 1,367、flush 968。RGB/odom 各 receive 2,778、runtime pairs 2,756、runtime conflict/missing 0。
- cloud receive 5,574、enqueued 6,466、dequeued 4,996、sampled 1,332、outcomes 1,451；invalid 63、sync observation lost 7、最大观测队列500、queue-full drops **1,801**。
- R4 共享优化服务窗 `[ready+5s, measurement_stop)`：目标 134.869257 s，实际 134.4179745 s，`complete=false`，缺 451.282 ms。训练 timely 为 **7/338**（≤1 s，fail）；raw 另列3个 last-second right-censored 样本，不纳入 mature 分母。R4 transport drop 为 **953/2,656**（fail，门槛≤5%）。preview freshness 9/9，但 preview rate/gap insufficient、最大 gap 33.432 s；资源/integrity/window 为 insufficient。
- 优化完成计数必须保留口径：stop-gate 及真实 CUDA sync completion 为 **438**；R4 `optimizer_completed` 事件为 **434**；integrity `completed_steps` 为 **419**。419 可由 raw service-window boundary 复算：434 个 `optimizer_completed` 中15个在 `[ready, ready+5s)`，剩419个进入服务窗。另一方面，438 个 `optimizer_sync_completed` 中有4个在 window 内没有对应 `optimizer_completed` stage（iterations 1000、1100、1300、1400）；现有证据未说明为何缺 stage。报告笼统称“语义不同”不足以闭合这4项，最小补充应保留为 unresolved receipt reconciliation；这不改变 stop-gate 的438个真实同步 completion 及合法 terminal。
- 953/2,656 是 R4 transport-drop cohort；1,801 是桥队列 `drop_full` 计数，来源/分母不同，不能相互替代或用相减解释。完整 flow 中还有 upstream bag/drop/pending unknown。
- Train log 有 **113** 条 dynamic-voxel latency 警告，约60,242,617–60,242,629 s，并反复发送 empty clear cloud；无正向动态体素发布被证实。末窗 `voxel_update_hz=0`。该现象根因未查，不能称动态更新通过。NumPy linalg overflow warning亦未诊断。

## 最小报告勘误与后续建议

1. **需要改正文案（不改本次原报告）：** 报告 §1 的“released/published均为11,718/11,718”将不同阶段计数混同。handshake 的 `prefix_count=8`；`published_indices` 为 0–11,717，共11,718条（含 prefix）；publisher日志明确报告 prefix后释放 **11,710/11,710**。建议替换为“prefix 8条；其余 release 11,710/11,710；published total 11,718；phase complete、released=true、failure=null”，避免让有效成功收尾被误报或误读。
2. 将438/434/419及4个缺失 R4 `optimizer_completed` stage 的说明按上节补入；419与5秒warm-up可由计数边界解释，4项原因保持 unknown，不要把其包装成已解决。
3. Planner 可将本次结果限定记为：统一停止/排空机制在这一条 `ctl_s0` 上**解决了被测端点竞态**；不外推其他负载，也不声称0.5 s余量是未来上界。R4实时/服务失败、map queue unknown、动态体素发布异常和 source-boundary unknown 应保持未闭合，下一步优先做这些证据的诊断与分口径对账。
4. 单臂无 paired control，无候选/AUX质量对照；不能归因服务损失或任何质量收益于0.5 s margin，也不能说AUX效果已证实。

**最终限定结论：** 本次受限机制验收与 fixed40 协议端点合法性通过；实时/服务验收失败或不足；报告可在上述最小勘误后用于机制结论。除此之外无新运行建议或授权请求。本 Reviewer 到此停止。
