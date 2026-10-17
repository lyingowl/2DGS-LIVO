# KF-E 真实运行独立复核（attempt_20261022T082053Z）

日期：2026-10-22  
范围：`attempt_20261022T082053Z`、`tm_kf_e_run_report.md` 与必要原始产物；不重采、不重跑、不改源码/plan/旧证据。  
没有新 GPU/ROS 运行。

## 裁决

**本次执行有效但不满足预注册终点：只启动 ctl_s0，train_rc=1，cand_s0/ctl_s1/cand_s1 均 `not_started`，无重试/补跑。**

- **不采纳该候选**，但**不判候选质量失败**：没有候选臂、seed1、固定 40 或配对对照。
- terminal receipt 完整，但含一次 deadline 后优化 completion；`overrun_contaminated=true` 是真实的，`fixed-40` 拒绝合法。
- 报告大部分数值复算一致；需补正 fixed-40 已渲染但未落盘、PairLive 口径、publisher 尾部三处表述。

## 1. 源码、命令与首失败停止

- 尝试 `commands.json` 的 ctl_s0 为 `aux_depth_unknown_policy=skip`、`seed=0`、
  `tmr_time_alignment_mode=recv`、`provider_new_frame_priority_n=0`，并带固定 40 与
  替代位姿路径；与已审 runner/命令一致。
- `run_result.json`：`ok=false`、`ctl_s0.status=train_failed`、train_rc=1、
  publisher_rc=-15；`not_started=[cand_s0,ctl_s1,cand_s1]`。
- ctl_s0 之外没有 model/ready/terminal 结果；首失败停止真实发生。
- runner wrapper 返回 0 只是 `run` 已写出 `run_result`，不是臂成功；以
  `run_result.ok=false`/`train_failed` 为准。
- 报告给出的 source/attempt hash 与当前文件一致；本 attempt 未改源码。

## 2. 真实时钟与 handshake

- `ctl_s0/model/clock_preflight.json`：`use_sim_time=false`、`mode=recv`、
  `now_ros-wall=-2.861e-05 s`、`recv_age=chosen_age=0.2828419 s`、
  `header_age=60,220,027.519 s`（仅记录）；`ok=true`。
- 日志显示 clock preflight 在 ready marker 之前（16:20:57.363 vs 16:20:57.375），
  task-local master `pinned_before_node_init=true`。
- `ready.json` startup `0.670582 s`；`handshake_report.json` `phase=complete`，
  发布 `11718/11718`，release `11710/11710`。
- **Publisher 尾部**：raw `replay_log` 最后一条 `released_record` 为 index 11717，
  `at_sec=114102.641850122`；deadline `114096.118040607 s`，可算得观测
  release tail **6.523809515 s**（<10 s），且所有记录已释放。但 publisher rc=-15，
  进程被终止，**“正常完成”的尾部仍是 N/A**。报告保留 N/A 可接受；若需要诊断值，
  应写成“observed release tail 6.5238 s；clean completion N/A”。

## 3. Terminal 污染判定

- `receipt_status=complete`，`receipt_count=591`，`receipt_invalid=[]`；这不等于
  无污染，必须同时看 `overrun_contaminated`。
- `overrun_contaminated=true`；一条 `out_of_bounds_completion`：
  frame_uid 380、iteration 2089、step_index 591、map_epoch 1276，
  `completion_monotonic_ns=114096130624934`，deadline `114096118040607`，
  超时 **0.012584327 s**。
- R4 同 step 的 `optimizer_completed` event 41162 也晚于 deadline
  **0.010168077 s**（`cuda_event_synchronize`）；R3/R4 时间差是不同完成证据，
  但结论一致：优化 completion 越界。
- `map_mutation_after_deadline=false` 只说明记录到的 map mutation 事件没有跨截止；
  本次最后一条 map mutation 是 `pointcloud_extend`，完成于 deadline **前**
  `0.059212220 s`。**不能把这次越界 completion 说成 pointcloud_extend**。
- 因而 `map_mutation_after_deadline=false` 不能用来宣布“无污染”：真实污染是
  优化 completion 越界；报告把 `overrun_contaminated=true` 和 `map_mutation_after_deadline=false`
  并列是正确的，不能互相抵消。

## 4. Fixed-40：确实已经渲染，只是没有落盘

`run_terminal_fixed40` 路径为：`check_arm_watermark` → `build_cameras` →
`probe.batch('terminal_fixed40')` → `validate_rows`。因此：

- **已渲染 40 行**：`tmr_r3/measurements.jsonl` 有 40 条
  `phase=terminal_fixed40`，全部 `valid=true`、`measurement_status=measured`、
  `mask_id=full`；digest 均为 `70317b6e…1c889`，epoch 1276，n_gaussians 34411。
- `validate_rows` 先因 `terminal map is overrun contaminated` 抛错，故
  未创建 `terminal_fixed40/`、`measurements.csv`、`manifest.json`；替代位姿未开始，
  `terminal_fixed40_alt` 行数为 0，`alternatives.csv` 不存在。
- 还有一个独立问题：40 行 digest `70317b6e…` 与 terminal digest
  `5446bdef…` 不同（epoch/n 相同）。即使绕过 overrun 检查，`validate_rows`
  也会因“fixed-40 snapshot differs from terminal snapshot”拒绝。报告写“固定 40
  无有效输出/N/A”作为终点正确，但应补上“已渲染 40 行、仅无输出文件，且 digest
  也与 terminal 不同”，不能留下“只是开始就失败”的印象。

## 5. R4 服务与首更新分母

复算 `_service_side`：

| 项 | 值 |
|---|---:|
| accept_train | **341** |
| completions | **563** |
| completion_rate_hz | 4.1744131586 |
| W（ready+5s→deadline） | **134.869256735 s** |
| window_complete | false |
| overrun_completed | `[41162]` |
| first_update | **15 / 337 = 4.451%**（另 censored_last_second=4，仅报告项） |
| preview | unmeasured（missing_r4_integrity_summary） |

`window_complete=false` 来自 train 失败/R4 未完整收口，故这些不是可用于 ctl/cand
95% 保护的服务对照。报告只把它们作为本臂描述，正确。

## 6. PAIR-LIVE 与 R4 口径

summary 复算：pairs 2792，received RGB/odom 2883/2883，
accepted/rejected/flushed **408/1346/1038**（408+1346+1038=2792），
token_reused RGB/odom/total **65/12/77**，pair_missing_runtime=0，
runtime_odom_conflicts=0。

**408 不是 R4 accept_train 341。** 408 = 358 个 `accepted/train` + 50 个
`accepted/test`；其中 341 个 train accept 落在服务窗 W 内，17 个 train accept 在
W 之前；因此 R4 的 341 与 PairLive 的 408 不能互换分母。报告应在表旁明确写出
这层口径，而不是只并列两个数字。

`token_reused` 的含义：`id(msg)` 在旧消息尚未被 `_take`/evict 前被新消息复用；
recorder 不静默覆盖，而是计数。它使这 77 次接收的旧对象关联不可判；summary
没有映射到具体 pair。加上全部 2792 条 pair 的 `source_record_unique_odom=false`
（equivalence=`unknown`），本臂 PairLive 可支持“真实 ATS runtime 配对/决策计数”，
但**不足以声明每个 accepted pair 都有唯一 bag-source odom 身份**。这不推翻 R4
service、terminal 或 stop 结论，只限制“精确来源配对”的措辞。

## 7. N/A 与下一步

只有 ctl_s0，且 fixed-40 未成立：

- 两 seed 主 40 PSNR/质量：**N/A**；
- 接受 train/有效完成率相对 ctl 的 95%：**N/A**；
- 两替代位姿三组合/任一 seed OR：**N/A**；
- 首次更新 15/337、preview unmeasured 只作本臂报告项，不升级为采纳门；
- 不因 N/A 判候选质量失败，也不把本失败追认为 H6/阶段状态变化。

**最小后续技术方向（仅用本次已有事件，不新跑）**：统计 deadline 前最后若干次
优化 step 的 submit→completion→map mutation 时长、lock/queue 深度和 terminal
capture 延迟，形成“最后不可抢占优化/写入”的分布；据此评估未来是否需要排空/提前
停止证据。不得凭空设定裕量，也不启动新实验或扩 native SIGSEGV 调查。

## 8. 产物

- 最小复算：`output/s6/tmr_preflight/kf_e_execution_prepare/review/run_recompute_attempt_20261022T082053Z.json`
- 结论：执行记录有效、首失败停止有效、terminal overrun 真实、fixed-40 拒绝合法；
  候选未评估，质量/服务/敏感性 N/A；不重跑、不补跑。
