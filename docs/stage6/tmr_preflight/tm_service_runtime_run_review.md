# SVC-R2 独立结果复核

- 唯一复核对象：`service_runtime_r1/attempts/attempt_20261023T073003Z`
- 输入报告：`docs/stage6/tmr_preflight/tm_service_runtime_run_report.md`
- 结论状态：**`report_with_errata_usable`**。报告主体与关键结果可用；第 7 节有一处单字段抄写错误，且漏核本任务 F1 的 `loss_log.csv`，本复核给出勘误和独立补证。冻结报告未改写。
- 结果判定：**stop gate 通过；95% service gate 失败；dynamic coverage 未验证**。报告可用不代表失败指标豁免。

本复核仅读取指定运行的 attempt 原件、包外分析/交付 hash，以及为解释本轮乱序路径所需的生产接点；不重审此前 SVC-F/STOP/fixed40 规则，不运行测试、不启动 ROS/GPU、不改源码或冻结材料。

## 1. 运行身份及固定终端

`service_runtime_result/actual_argv.json` 给出的实际冻结锚为
`c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080`，与报告一致；实际 train/publisher argv、单臂 `ctl_s0` 和 `--tmr_stop_margin_sec 0.500000000` 均在该文件中。`exit.json` 和 attempt `run_result.json` 相互印证：shell/train/publisher rc 均为 0，runner `ok=true`，只创建该唯一 attempt、没有 retry；publisher handshake `11718 == 11718`。这是发布端握手，不是动态服务订阅方 ACK。

fixed-40 原 manifest 和 terminal manifest 对账：`n=expected=40`、`status=valid`、`terminal_epoch=map_epoch=989`，`terminal_digest=snapshot_digest=1e710f78…54e7a9`，`map_content_digest=12a7c305…b7333`、`n_gaussians=32940`。因此是同一终端快照；runner 的 fixed-40 checks 全 true。姿态 alternatives 没有替代主 40。

### 第 7 节勘误（不改变结果）

报告写成 `eval_started=197448952864`，确与 deadline 比较时显得异常。原 `terminal_fixed40/manifest.json` 的正确字段是 **`eval_started_monotonic_ns=197448952892864`**（报告漏了中间数字），deadline 为 `197446684068583`；评估实际在 deadline 后 **2.268824281 s** 开始，`eval_elapsed_sec=0.350386644`，结束在 deadline 后 2.656354742 s。原 manifest 明确 `timing_semantics="post-deadline evaluation time; excluded from the 139.869257 s budget"`。正确语义是“host monotonic ns 的 deadline 后终端评估，排除于预算”，不是预算内越界训练；这是报告抄写错误，不是 fixed-40 实验失效。

## 2. Stop gate 原始事件核验

直接计数 `stop_gate.jsonl` 2943 行，并与 `stop_gate.json` 对账：1468 started、1468 completed、2 rejected、0 error/failed/aborted；**C 之后新 started=0，D 之后 completed=0**。逐 kind 的 `completion_after_c=0`、`completion_after_d=0`。最后一个真实工作完成是 `pointcloud_extend`，时间 `197446088959002`，即 C 前约 95.11 ms、D 前 595.11 ms。

两条拒绝记录都是 `stop_gate_draining`（`voxel_update` 与 `optimizer_step`），不属于提交/完成。`drain_wait_complete` 在 D 后 0.487 ms，`CLOSED` 状态事件在 D 后 2.189 ms，随后 close 记账在 D 后 2.256 ms；这些是 drain/状态收尾事件，不是 C 后新工作或 D 后工作完成。故 stop gate 通过。

## 3. 95% 服务门：从 R4 原账本复算

从 `r4/events.sqlite3` 读取 `ready`、`deadline_bound`、`measurement_stop` 及 occurrence 级 `rgb_received`、`accept_train`、`optimizer_completed`，不用 full-window flow aggregate 代替：

- ready=`197306814811848`；暖机 5 s 后 start=`197311814811848`；finish/`measurement_stop`=`197446266026365`；deadline=`197446684068583`。
- 实际观测窗 134.451214517 s，截止前停 0.418042218 s，`window_complete=false`。
- 原始 353 个 `accept_train` 中，按暖机后至 finish 的接受时刻选出 339 个。按 receive 时刻排除 finish 前末秒 2 个，成熟分母 **337**（未知 receive=0）。
- 对成熟 occurrence，以 receive→首个有效 optimizer completion 计时：completed **122**，其中及时 **6**、晚 **116**；余 **215** 未完成，按右删失保留，不填造最终耗时。完成项 min/median/max=`0.398366135 / 2.844602993 / 10.341394569 s`；未完成下界 min/median=`1.177277232 / 84.400980528 s`。
- 复算 `6/337=0.0178041543`（1.7804%），远低于 95%；结论 **service gate fail**。末 0.418 s 未补成通过时间。

## 4. Dynamic coverage 及独立分母

本轮 probe 持久化计数：候选帧 484（空 55、非空 429），候选点 58,232；candidate update calls 429、accepted 68、`voxel_state.dropped_out_of_order=360`。另有 1 条 `stop_gate.jsonl` 的 `voxel_update` draining 拒绝。因此 429 的分项有独立持久化计数/拒绝事件支撑，不是只用减法补差；但 360 是 probe 的累计计数而非逐次 occurrence 明细，不能声称存在完整逐调用轨迹。

gate 483 次全部为 `no_confirmed_cells`；local publish events 483/483 均 attempted、returned、0 exception、0 confirmed/published cells、`external_ack=false`。publish/reference/source age 均 `count=0`；`publish_age_at_call_over_budget` 的 483 项全是 null。**年龄和 0.1 s call-age 预算没有观测，不能记 pass。** `clock_unbound=0` 仅是该 gate reason 计数为零，不证明动态路径整体绑定/时钟预算已经验证。结论为 `unverified_no_effective_local_nonempty_attempt`，不是动态发布通过，也不是已证明超时。

彼此独立的输入/流分母（均来自指定 attempt）：

- cloud `unknown_provenance` 拒绝 1538；源发布到 receive 的关联仍 unknown，不能称已确认丢弃。
- cloud queued 497（3329 enqueued − 2832 dequeued），是尚无终态的排队量，不等于地图写入。
- cloud `drop_full` 2180。
- cloud outcome `pending_aggregate` 967，是聚合待完成，不能当作已写图。
- probe `cloud_invalid=63`（R4 `bridge_invalid` 同为 63）；它与 flow `invalid_rejected=0` 是不同口径，不能合并。

R4 cloud outcome 的 2832 项另按 reason 计为 unknown 1538、pending aggregate 967、loss gate 218、tiny 104、stop-gate draining 4、bootstrap 1。以上不把 pending/queued 误记成 completed map writes。

## 5. `loss_log.csv` 补充核验（F1）

原报告第 7 节只审 `frame_lifecycle.csv`/`frame_lifecycle_events.csv`，漏了任务 F1 实际生成的 `ctl_s0/model/loss_log.csv`。只读核验结果：文件有 1 行 header + 40 行数据；header **91 列**，40 行全部各 91 列，无 ragged 行（不是 100 列）。完整列名及每行宽度见随附 `output/s6/tmr_preflight/service_runtime_result_review/independent_checks.json`。

动态列确实存在且列名与记录字段对应：`dynamic_candidate_points`、`confirmed_dynamic_voxels`、`source_to_publish_latency_sec`、`dynamic_voxel_frontend_safe`、`dynamic_voxel_dropped_invalid_ts`、`dynamic_voxel_accepted_out_of_order`，另有 `voxel_update_total/source_total/cells` 等。40 个采样行中 confirmed 全为 0、source-to-publish latency 全为 `nan`，其余对应累计/标志列也都有 40 个字段值。`dynamic_candidate_points` 是 loss-log 记录行所对应训练迭代的点数，不是 429 次 probe candidate-call 账本；该 CSV 也不含 dropped-out-of-order 列。

特别注意：`dynamic_voxel_accepted_out_of_order` 按字面是 **accepted** OOO 计数，40 行为 0；它不能替代被拒绝计数。当前 ordered map 的生产字段另外维护 `dropped_out_of_order`，probe 汇总才记录到 360。故 CSV 列合同本身可读、每行 schema 一致，但不能仅凭其 0 值推断“无乱序拒绝”或重建 429 分解。这是原报告漏列证据的补充，不推翻 probe 原始汇总。

## 6. 乱序证据的边界与下一步

本轮所用生产路径（仅读取运行实际配置及对应生产接点）：`offline_replay_dir` 为空、`mixed_batch=false`、`new_frame_priority_n=0`，`recent_sampling_window=12`、`sample_recent_prob=0.8`，window=32；动态 map ordered 模式由 `not offline_replay_dir` 选择。训练选择在最近窗口或全 stack 内用 `randint` 抽取，而不是严格 latest-only。R4 `selected` 1475 条中只有 341 个不同 occurrence、330 个 occurrence 被重选（共 1134 次额外重选），source-time 相邻回退 728 次。与 360 次 dropped out-of-order 合看，确实存在训练取用旧/重复相机与单调 source 推进冲突的路径证据。

这只能说明冲突路径实际存在且与 OOO 拒绝相容；**不能**由这些总数证明每个 cell 均遭遇三次确认饥饿，也不能断言它是 0 confirmed 的唯一根因。1538 unknown provenance 的上游根因仍为 **unknown**。不应基于当前证据归因于某单一机制。

可执行后续方向（不是本次新实验）：

1. 不要用同一配置立即重跑，也不要放宽 0.1 s、确认次数或年龄门槛来制造通过。
2. 下一项实现/审阅工作优先补齐每次动态候选的关联记录：训练 occurrence/frame uid、camera/cloud source ts、receive monotonic ts、pair/evidence identity、cell key、accept/reject reason、gate/local publish 与年龄。让 429 次调用可逐项闭合，并能检验 OOO 与每 cell hit/span 的关系。
3. 分开处理已知的调度/单调时钟冲突与仍 unknown 的 provenance 上游链：先用现存本轮账本形成可验证的单调/复用诊断；对 unknown 只增加 source→receive 关联观测，不把未知写成丢包根因。是否设计 latest-biased policy 应另行预注册，不在本次结果上追改阈值。

## 7. 证据位置

独立计算记录、原始文件 SHA256 和统计口径：`output/s6/tmr_preflight/service_runtime_result_review/independent_checks.json`。该文件只保存复核摘要，不复制或改写 attempt、analysis、delivery、freeze 包或原报告。
