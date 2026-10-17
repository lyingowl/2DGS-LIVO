# T-M2 correction1 独立复验

Review time: 2026-10-20  
Reviewer scope: 只复验 M2 correction1 的 F1–F3 缺陷相关字段、真实接点、封包 hash 与 terminal/train40 设计；不重开旧阶段，不遍历两跑全部事件，不重跑 GPU/ROS/训练。未改实现、plan 或旧原始证据。

复算与定向检查产物：

- `output/s6/tmr_preflight/m2_budget_pilot_review/correction1/recomputed_correction1.json`
- 本文件

## 1. 最终裁定

**限定接受 correction1**。F1 的严格口径、F2 的成功语义和 F3 的 close/停止账本均已修到可核程度；旧原始 run 未被改写；新补丁相对 dirty 基线可 check/apply 且 8/8 文件与当前实现一致。

但 **M2 仍不能按完整 G/D 通过**：

- 严格合法 `(first, exit, final)` 三元 = **0**，严格 `D = null`。
- 120/140 R3 目标快照仍缺失；terminal 设计尚未实现，不能补成本轮 D。
- 7 对 first/exit 的 `G` 可保留；主吞吐比较可保留。
- `M3` 未启动；`D=null` 时不得选 history replay。OFF 中位 4 次更新只保留为 N5 的数值提示。

## 2. F1：分析口径复算

### 2.1 严格三元与 G

直接读取 ON 的 `tmr_r3/measurements.jsonl`：

- 15 行测量 = 8 `first` + 7 `exit` + **0 `final`**。
- `first/exit` 配对 7 对，`G = exit − first` 全部有限且 7/7 > 0；
- 中位 `G = 2.4263837285119365 dB`。
- uid 312 只有 `first`、无 `exit`，是右删失，排除出离窗分母。
- 覆盖仍为 7/7；这是很小的分母，不能外推。

`D` 必须是 `null`。`eval_frames.csv` 的 7 对是停止后 `final_reeval` 与 exit 的配对，按 `exit − final_reeval` 复算中位 **+3.3176270787530147 dB**、6/7 >0；它只作为 descriptive final-only，不是 R3 `final`，不能用于验收、覆盖或 M3 选择。

### 2.2 支持域分母分开

独立按 frame_lifecycle 与冻结 md5 集合复算：

| 口径 | 数量 |
|---|---:|
| train40 实际接受身份（train+test） | 11 |
| 其中 train | 8 |
| 其中 test | 3 |
| R3 观察到的 train 身份 | 8 |
| 已离窗且有 first/exit | 7 |

所以“11 个实际接受身份”与“8 个 R3 合法 train 观测”确实分开；3 个 test 身份没有混入 train 分母。summary/support_domains 的字段与这一复算一致。

### 2.3 R4 事实

- ON `integrity = invalid`。
- 同一 occurrence `c787dc18...:rgb:10976` 在 deadline 后重复 254 次 `policy_reject`。
- transport drop：ON `1183/2687`，OFF `0/2494`。
- provider flush 事件：ON `964`，OFF `2`；stderr stale-flush 行：ON `58`，OFF `1`。两类计数已在报告/summary 中分开。
- 这些事件在 deadline 后，不改变窗内 receipt；但不能称 ON 完整性通过。

### 2.4 吞吐与 M3

`W=134.869256735 s`，OFF 1365、ON 1401，`C=-0.02637362637362628` 保留。该负值只表示完成 receipt 率；两臂接受集不同（ON train 274 vs OFF 393），不能解释为零探针成本。

M3 推荐中已去掉依赖描述性 D 的 history replay；`secondary_recommendation_using_probe_on = not_available`。N5 仅由 OFF 中位 4 次更新给出数值提示，不应在本轮自动启动。

## 3. F2/F3：实现与定向反例

### 3.1 F2 成功语义

当前代码与定向检查一致：

- `scripts/pf1_handshake.py:190`：`phase != complete`、`failure` 非空或报告缺失时主入口返回非 0。
- `scripts/tm_budget_runner.py:449`：runner 同时校 `phase=complete`、`failure` 清空、`released=true`、`published_total == expected`；缺报告或不可读直接失败。
- 每个 arm 单独写 `run_result_<arm>.json`，root aggregate 采用合并而非覆盖。

独立只跑了必要反例，没有重跑基础套件：

- runner 6 个用例：rc0 但 handshake failed、缺报告、published 不匹配、单 arm 不覆盖另一 arm，以及 handshake 退出码的 2 个断言；全部通过。
- 旧失败 attempt 的 `run_result.json` 未改；`correction1/reconciled_run_index.json` 正确标 `reconciled_ok=false`，并保留 `phase=failed`、`released=false`、`published_total=8`。

### 3.2 F3 close 与停止账本

- `utils/tmr_boundary.py:812-816` 已按每个 checkpoint 的实际 `captured` 布尔计算 `checkpoint_captured` 和 `all_target_barriers_captured`；空列表/缺字段不会通过。
- `scene/__init__.py:479-485` 在 pending keyframe 遇到共享 deadline 时只发一次 terminal `policy_reject`，清空 `_r3_pending_kf` 并退出 ingest loop；这不是在校验器里吞重复，而是在生产路径终结一次。
- ON 原始 manifest 顶层仍保留旧的 `all_target_barriers_captured=true`，correction1 没有改写它；summary 已明确标记该字段对本 run 无效，修复只适用于后续 run。这符合“不回填旧 integrity”的边界。

独立只跑 F3 两个反例：`pending_stop_reject_is_emitted_once`、`r3_close_uses_captured_booleans`；均通过。

## 4. 封包、原始证据与补丁

- `delivery_manifest.json` 中 139 个 artifacts/raw/docs 条目逐个 hash 校验：**0 missing，0 mismatch**。
- 相对 correction 前的 59 条 manifest，最终 manifest 的公共条目只有 7 个派生文件变化：`summary.json`、`run_index.json`、两个 per-frame CSV、`support_domains_actual.json`、`tm_budget_pilot_report.md`、`analysis/analyze_m2.py`。两个原始 attempt 的 raw 产物 hash 未变。
- 原 `correction1/before/run_index.json` SHA256 = `4c48423f...a973b`；最终 `run_index.json` = `00968caf...f0b1`。后者是按 correction1 重新生成的索引，不是原始 run 证据；raw attempt 未改。
- correction1 patch SHA256 = `31aa92da...eee6d`，与 patch_check 和报告一致。
- 独立用 tempfile 树 + `subprocess` cwd 从 `correction1/baseline` 做 `git apply --check`/`git apply`：rc 均为 0，8/8 文件与当前实现逐字节一致。
- 关键 hash：
  - `delivery_manifest.json` `27ba76a5...07ee8`
  - `summary.json` `9a37e18a...e593`
  - 更正后 `tm_budget_pilot_report.md` `96986dc4...8ed3`
  - `tm_budget_terminal_design.md` `ff9dd24d...15f7`
  - `tm_budget_pilot_correction1_report.md` `668f37b1...fde9`

## 5. Terminal 设计 review：给 Planner 的明确建议

设计方向正确：**共同 139.869257 s deadline 的 terminal snapshot 必须独立于 120/140 输入 barrier**，不能用 deadline 后的地图冒充 140，也不能因为 120/140 缺失而丢掉 terminal 观测。但当前设计还不能直接实施，存在以下真实接点冲突。

### 5.1 先解决“谁先冻结”的顺序冲突

当前 `R3Probe.poll_checkpoint()` 在 deadline 时若双 topic barrier 不满足，会调用 `_finalize_missing_targets()` 并设置 `frozen=True`（`utils/tmr_boundary.py:481-490`）。随后 `train_slam.py` 在循环外先做 `final_reeval`（`train_slam.py:4577`），再 shutdown providers，最后才到 R3 收尾（`train_slam.py:4630-4644`）。因此：

- 只在 shutdown 里加 terminal 会撞上 `frozen` 或 `checkpoint()` 的 `already finalized` 保护；
- terminal 若放在 `final_reeval` 之后，会看到 final_reeval 期间继续到达的 bag 输入/unknown，watermark 已不是 deadline 时刻；
- `final_reeval` 本身也会产生 GPU 活动，污染“deadline 时已提交 GPU”的边界。

**最小可行顺序**：

1. deadline 到达时先停新优化和新摄入；
2. 在 `map_lock` 下同步已提交 GPU，抓一次 terminal；
3. 再写 120/140 的 `captured=false` 行；
4. 最后才做 `final_reeval`。

实现上建议新增独立的 `capture_terminal()`，而不要直接复用 `checkpoint()`：现有 `checkpoint()` 会把 `target_index` 当 terminal、推进/冻结 targets、写 G/D/triples（`utils/tmr_boundary.py:674` 起）。terminal 应是独立 phase/独立目录，不推进 120/140 target。

### 5.2 GPU 边界与越界

- terminal 前必须显式 `torch.cuda.synchronize()` 或用 CUDA event 等到已提交步完成；不能用“优化循环退出”推定 GPU 已完成。
- 记录最后一个 **deadline 前**完成的 update event id/时间；deadline 后完成的 event 要按 id/occurrence 单列，标 `out_of_bounds`，不能计入窗内 receipt。
- 设计文档写“last `optimizer_completed`”是 R4 语义；R3 路径当前是 `optimized` 事件 + `torch.cuda.synchronize()`（`train_slam.py:4180`），没有同名 `optimizer_completed`。R3-only terminal 需要定义统一 completion 事件，或明确映射，否则字段名会误导。
- 等待期间仍在 GPU 上的操作标 `in_flight` / `not_preemptible`；不要把它算作 terminal 已完成的证据。

### 5.3 实际 watermark、unknown 与支持域

- terminal 记录应使用 capture 时的实际 `consumed_progress_max` / `observed_progress_max` / `bag_progress_sec`，不能把 `ledger.target=140` 写成 terminal 输入。M2 的实际 admitted max 是 **119.82188367843628 s**，observed max 是 **137.3014919757843 s**；terminal 若在 deadline 抓，仍是约 119.82 s 的 admitted 地图，不是 140 s 输入。
- `rgb:unknown=568`、`cloud:unknown=2175`、pending/drop 计数必须在 terminal 事件中保留，并标 `boundary_status=unknown`、`provenance_scope=bag_record`。
- terminal 的支持域选择必须用实际 watermark，而不是 `checkpoint()` 内当前的 `progress <= self.ledger.target`（`utils/tmr_boundary.py` 的 coverage 段）。否则会把超过实际消费水位的 test 帧算进累计 holdout。
- terminal 可以给“exit → terminal”描述性 D，但只能标为 **terminal at actual admitted watermark (~119.8 s)**；它不是 140 s D，也不能让 `all_target_barriers_captured` 变 true。建议把 terminal 行与 120/140 target 行分列表/分 kind，close 时只对 target 行计算 barrier 布尔。

### 5.4 120/140 target 仍然缺失

terminal 不解决 120/140 的目标质量问题。在当前离线 1× 发布和接收滞后下，140 输入在 deadline 前根本没有发布，140 是结构性不可达；120 admitted max 也只有 119.82 s。若 Planner 仍要真实 120/140 目标，最小改动应是：

- 在**首个跨目标的已接纳 RGB**触发目标快照，同时记录双 topic pending/unknown，而不是要求 `pending_topics == {'rgb','cloud'}`；或
- 重新注册 target/deadline，使 140 输入确实能在停止前被消费。

不能在事后延长预算，也不能把 terminal 改名为 140。若不做上述改动，就应把 120/140 明确列为缺测，只保留 terminal 描述性端点。

### 5.5 停止新优化/摄入与 provider 存活

- R4 路径在 optimizer step 前有 `r4_flow.expired()` 检查（`train_slam.py:4076`）；R3-only 终测若也要“deadline 后不再提交新优化”，需要在 R3 路径加同等 pre-step 检查，否则 deadline 落在 iteration 中间时仍可能提交一步，只能事后标越界。
- 当前 shutdown 先 `camera_provider.shutdown()`/`point_provider.shutdown()`，再检查 ingestion thread 是否存活；若存活就只记 `final_missing`。terminal 不应被这个 alive 检查抑制：应在 `map_lock` 下抓取，并把 `ingest_alive=true` 作为已知边界写进 terminal，而不是直接放弃。
- provider 的 deadline 关闭要与 correction1 的 pending 一次终结一致：deadline 后不再 replay retained pending，也不再接纳新帧。

## 6. 从当前 bag 重新冻结 train40：可行性判断

**结论：仅凭现有 artifacts 不可行；需要一次新的 CPU-only bag 身份索引，并重新预注册 probe 负载。** 原因不是“当前 bag 只有 8 个 train 身份”，而是现有可核的 **R3 合法 train 观测只有 8 个**：

- ON 的 R3 只观察到 8 个 train40 train 身份、7 对 left-window first/exit；
- OFF 虽无 R3，但 frame_lifecycle 中接受了 21 个 train40 train-split 身份；这说明“8”不是 bag 的总 train 供给，而是本轮 R3 探针的观测集；
- 两臂的接受集和 split 并不相同，不能把 OFF 的身份直接拼成 ON 的 40。

未来冻结建议：

1. 用 `(bag_sha256, bag_record_index, topic_key)` + 从 RGB payload 计算的 `image_md5` 建离线索引；`frame_uid` 只作运行时局部 key，不能作为跨 run 身份。
2. split 必须来自预先冻结的 sidecar/规则，不能继续依赖 Provider 的 `_total_ingested % test_every`（`scene/__init__.py:629`）。M2 的跨臂 split 冲突 22 个已经证明该计数会随 flush/unknown 改变。
3. 冻结前先检测同一 MD5 的 split 冲突；冲突或 sidecar 缺失的身份标 ambiguous/unknown 并排除，不要静默重分配 split。
4. 用 arrival prefix / 预提交身份列表做确定性选择，不看 PSNR、first/exit 或模型行为；冻结后再运行。
5. 若实际到达不足 40，如实报告短供，不用 test/unknown/CAL21 或事后质量筛选补足；也不要在本轮事后替换 7 对样本。
6. 40 个身份意味着更多同步 first/exit render，探针负载改变，必须作为新配置重新预注册；不能静默塞进当前 M2。

当前严格三元 0 < 20，本来就需要新协议；terminal 只提高 D 的可用性，不解决样本数和目标 barrier，因此不能把 terminal 当作新的“>=20 合法三元”。

## 7. 残余问题与边界

以下不阻塞 correction1 的限定接受，但应写清楚：

1. `tm_budget_pilot_correction1_report.md:98` 的 “current bag supplies only 8 train identities” 表述过强。可核事实是 **R3 观察到 8 个 train 身份**；OFF 的 21 个 train40 train-split 接受身份表明 bag 的总供给需要离线索引才能判断。建议改成“本轮 R3 合法 train 观测为 8”，避免 Planner 误以为 bag 只有 8。
2. ON 原始 `manifest.json` 顶层 `all_target_barriers_captured=true` 仍在；summary/报告已标为本 run 无效，后续引用必须使用 per-checkpoint/event 口径。原始证据不改是正确边界。
3. `primary_recommendation_using_ctl_training_behaviour = provider_new_frame_priority_n5` 仍是数值提示，不是已选择；`D=null` 时 replay 不可选，M3 不应自动启动。
4. 本轮没有独立重算 1365/1401 的全部事件窗；沿用前次独立复验的吞吐结论，只核了 summary/报告口径与 C 的解释。该结论仍受两臂接受集不同限制。

## 8. 结论

Correction1 把 M2 从“把 final_reeval 冒充 final”的错误表述，修成了可核的限定结果：严格三元 0、严格 D null、7 对 G 保留、描述性 final-only 单列、support 分母分开、ON R4 invalid/掉包/flush 如实列出、F2/F3 真实接点修复并有定向 CPU 反例。封包 hash、raw 不变性和 patch apply 均通过。

因此：

- **接受 correction1 作为限定纠正**；
- **不接受 M2 为完整 G/D 通过**；
- 主吞吐比较和 7 对 first/exit G 可保留，但只在小分母、目标快照缺失的限定下引用；
- 后续 terminal 与 train40 需要按上节的最小接点和新预注册推进，不能直接在当前 M2 上补跑或回填 D。
