# KF-E 真实四臂运行报告（attempt_20261022T082053Z）

日期：2026-10-22  
状态：**只执行了 ctl_s0；该臂协议失败，按预注册停止后臂。质量/服务/位姿敏感性均为 N/A，不采纳。**

## 1. 启动前核对

- `tm_kf_e_clock_final_review.md`：`gpu_ready=true`，B1 关闭。
- 关键 source/patch hash 与 Review 一致：runner `e43a2071…321320`、train `691cb02d…5b0ead`、
  terminal_eval `a6d91d71…958f7a`、total patch `bf516c07…8ac2b0`、
  clock_fix `27011edb…13b646`。
- 磁盘剩余约 2.12 GiB；RTX 3060 可用显存约 4.8 GiB；按 N5 四臂约 190 MiB 估计空间足够。
- 未重新 prepare、未改源码/阈值/候选、未重采 reference。

## 2. 实际命令与结果

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_e_runner.py run \
  --package output/s6/tmr_preflight/kf_e_execution_prepare --execute
```

| 项 | 值 |
|---|---|
| attempt | `output/s6/tmr_preflight/kf_e_execution_prepare/attempts/attempt_20261022T082053Z` |
| runner wrapper exit | 0（`run` 返回结果并写出 `run_result.json`） |
| ctl_s0 train rc | 1 |
| ctl_s0 publisher rc | -15（train 失败后 supervisor 终止） |
| ctl_s0 status | `train_failed` |
| cand_s0 / ctl_s1 / cand_s1 | `not_started` |
| 重试/补跑 | 无 |

失败链：terminal 已捕获，但 `overrun_contaminated=true`；固定 40 终点评测在
`validate_rows` 拒绝 `terminal map is overrun contaminated`，train 抛
`TerminalEvalError` 退出 1。runner 按首失败停止后臂。

## 3. 时钟与握手

`ctl_s0/model/clock_preflight.json`：

| 项 | 值 |
|---|---|
| mode | recv |
| use_sim_time | false |
| now_ros - wall | `-2.861e-05 s` |
| recv_age / chosen_age | `0.2828419209 s` / 同值 |
| chosen - recv | 0 |
| header_age | `60,220,027.519 s`（仅记录，不参与 wall） |
| ok | true |

`ready.json`：run_id `ctl_s0`，startup `0.670582 s`，wall `1792657257.376855`。
`handshake_report.json`：`phase=complete`，发布 `11718/11718`，release 了全部
`11710` 条 remaining record；prefix 8 条。

## 3.1 每臂状态

| 臂 | 状态 | clock_preflight | PAIR-LIVE accepted/rejected/flushed | terminal | 固定 40 |
|---|---|---|---|---|---|
| ctl_s0 | train_failed | ok | 408/1346/1038 | overrun_contaminated | N/A（拒绝） |
| cand_s0 | not_started | N/A | N/A | N/A | N/A |
| ctl_s1 | not_started | N/A | N/A | N/A | N/A |
| cand_s1 | not_started | N/A | N/A | N/A | N/A |

## 4. PAIR-LIVE 实际记录

实际 summary 位于（注意：绝对路径被 recorder 当作相对路径二次拼接）：

`.../ctl_s0/model/output/s6/tmr_preflight/kf_e_execution_prepare/attempts/attempt_20261022T082053Z/ctl_s0/pair_live.jsonl.summary.json`

| 项 | 值 |
|---|---:|
| pairs | 2792 |
| received RGB / odom / total | 2883 / 2883 / 5766 |
| decisions | 2792 |
| decision accepted | 408 |
| decision rejected | 1346 |
| decision flushed | 1038 |
| runtime_odom_conflicts | 0 |
| pair_missing_runtime | 0 |
| token_reused rgb/odom/total | 65 / 12 / 77 |
| pair_us_mean / total | 1138.505 µs / 3.178706 s |
| observe_us_mean / total | 643.902 µs / 3.712737 s |

这是本臂真实 ATS 记录，不是 reference run 的配对；参考 run 只用于固定 40 相机。

**口径更正**：PairLive 的 `accepted=408` **不是** R4 `accept_train=341`。408 =
358 个 `accepted/train` + 50 个 `accepted/test`；其中 341 个 train accept 落在
服务窗 W 内，17 个 train accept 发生在 W 之前。两者不能互换分母。

**来源限制**：全部 2792 条 pair 的 `source_record_unique_odom=false`、
`source_equivalence_odom=unknown`；`token_reused` RGB/odom/total = 65/12/77。
因此本臂只能支持“真实 ATS runtime 配对/决策计数”，不能声称每个 accepted pair
都有唯一 bag-source odom 身份；77 次对象 ID 复用未映射到具体 pair。详见
`tm_kf_e_failure_diagnosis.md`。

## 5. Terminal 与固定 40

| 项 | 值 |
|---|---|
| terminal receipt | `complete`，591 条，invalid=[] |
| consumed / admitted watermark | `139.637162685 s` |
| common deadline | `ready + 139.869256735 s` |
| deadline detected after deadline | `0.028187 s` |
| terminal capture after deadline | `2.447722 s` |
| `overrun_contaminated` | **true** |
| out-of-bounds completion | **1**：frame_uid 380，iteration 2089，完成于 deadline 后 `0.012584 s` |
| `map_mutation_after_deadline` | false |
| 最后 map mutation | `pointcloud_extend`，完成于 deadline **前** `0.059212 s` |
| map_write_rejections | 0 |

越界的是**优化 completion**，不是 `pointcloud_extend`；后者在截止前完成。
| terminal test rows | 50，全部 `mask_id=full` |
| terminal digest / epoch / n_gaussians | `5446bdef…deed3` / `1276` / `34411` |
| terminal test rows 同 digest/epoch | 是 |

固定 40：**已实际渲染 40 行，但没有输出目录/CSV/manifest**。
`tmr_r3/measurements.jsonl` 有 40 条 `phase=terminal_fixed40`，全部
`valid=true`、`measurement_status=measured`、`mask_id=full`；digest 均为
`70317b6e…1c889`，epoch 1276，n_gaussians 34411。`validate_rows` 先因
`terminal map is overrun contaminated` 抛错，故 `terminal_fixed40/`、
`measurements.csv`、`manifest.json` 未创建；替代位姿未开始，`alternatives.csv` 不存在。

**独立问题**：这 40 行 digest `70317b6e…` 与 terminal digest `5446bdef…` 不同，
虽然 epoch/n 相同。最小只读诊断见 `tm_kf_e_failure_diagnosis.md`：`state_digest`
把 `capture_monotonic_ns` 纳入摘要，而 terminal 与 fixed-40 捕获时间相差
`3.033007 s`；其余可见 metadata 相同。因此即使绕过 overrun，当前 digest 等式也会
拒绝。原始渲染行只保留为诊断，不作为主 40 输出或采纳结果；没有删帧或缩分母。
由于主 40 未成立，未运行 `tm_kf_e_pose_sensitivity`；两 seed 三组合 OR 无法计算，
不得采纳。

## 6. 时间预算、发布尾与评测耗时

| 项 | 值 |
|---|---|
| 本臂优化窗 | `139.869256735 s`（ready→deadline） |
| 四臂优化预算 | `559.477028 s`（本轮只消耗 1 臂窗口） |
| terminal 捕获（deadline 后） | `2.447722 s` |
| 固定 40 评测尝试 | 已渲染 40 行，因 overrun 在落盘前失败；有效 `eval_elapsed_sec` **N/A** |
| 替代位姿评测 | **N/A**（主 40 未成立；`alternatives.elapsed_sec` 未产生） |
| 发布收尾 | 观测 release tail **6.523809515 s**（最后 record index 11717）；publisher rc=-15 被终止，**clean completion N/A** |
| 发布总量 | handshake 已释放 11718/11718；train 失败后 publisher 被终止 |

## 7. 服务与质量

`ctl_s0` R4 service（仅本臂，不是可比较的 ctl/cand 结果）：

| 项 | 值 |
|---|---:|
| accept_train | 341 |
| completions | 563 |
| completion_rate_hz | 4.1744 |
| service window | `ready+5s → deadline`，134.869257 s |
| window_complete | **false**（train 失败/R4 未完整收口） |
| overrun_completed | [41162] |
| accepted test uids | 50 |
| first_update | 15/337 = 4.451%（1 s 报告项，非采纳门） |
| preview | unmeasured（missing_r4_integrity_summary） |

由于只有 ctl_s0 且固定 40 不成立：

- 每 seed 主 40 配对 PSNR 中位：**N/A**
- 接受 train / 有效完成率相对 ctl 95%：**N/A**（无 cand）
- 首次更新 95%/1 s：本臂 4.451%，非采纳门
- 预览 2 Hz：**unmeasured**
- 质量负向不是停止原因；本次停止原因是 terminal overrun 导致的协议失败。

## 8. 结论

**不采纳、不判质量失败、不重跑、不补跑。** 本轮只证明：

- task-local master/pin false 与 ready 前 wall/recv 时钟核验实际运行；
- 真实 PAIR-LIVE 记录与 handshake 完整；
- terminal 能捕获并识别一次跨截止 completion；
- fixed-40 端点按预注册拒绝 overrun，没有制造分母。

阶段状态、N5 不采纳结论和 H6/阶段 7/8 均不变。独立 Reviewer 后续复核本轮执行。

## 9. 产物 hash

| 文件 | SHA256 |
|---|---|
| `run_result.json` | `9dc36ab92ad8834f3742c261f78b97538c8a131c6e33b6f6b56cbe8677ba9cbb` |
| `commands.json` | `143bcd2d5c99e2803ee31fe75e135d89504abe11b96e74c6b397d28ef729c5c0` |
| `ros_master.json` | `80eca362809702bf90f9370753949ed1db7b95fd74dd9dc8046eb67af4023866` |
| `clock_preflight.json` | `f0b4477d0e97b48b87a38285e5bb274c51b00d44dc7d2e92b1a4e94d83eb4a9e` |
| `terminal/manifest.json` | `23dfa894cd9fcf752553285c65add3381cd3bac3c239b98d2c0fb162f3ae5b5c` |
| `terminal/measurements.csv` | `33ca085d3eadcc9fb0af80ddba47c687d763551cabb5547fd972adeaa34c64cd` |
| `pair_live.jsonl.summary.json` | `ee0068f9015988a61956167c3b3ec0fdab55a02b912c85c25c85a0c0ab0aa69f` |
| `handshake_report.json` | `e9fe1b08b7372039236744ae985832634bd2253f94d3975a0c5eed44a2da24c4` |
| `ready.json` | `56299d7b2950fab9d4d76b18aca3c32e83857d65c9c2514050ebfdf0c38df835` |

本次**无新增 source diff**；源码/补丁沿用已审 `task_increment.patch`
`bf516c07…8ac2b0` 与 `clock_fix_increment.patch` `27011edb…13b646`。
未改 `plan.md`/`review.md`，未 commit/push。
