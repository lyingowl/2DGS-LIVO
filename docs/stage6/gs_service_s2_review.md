# GS-S2 独立审查：新帧单次首更优先 + 关闭 legacy 发布（2026-10-30）

## 0. 同轮定点返修关闭（2026-10-30，CPU 核对）

**裁定：返修关闭。** 服务组合方向有支持，但正式 95% 未达（及时率 80.33% < 95%，吞吐 3.593 → 3.160 iter/s，−12.1%）。质量仅为 39/40 诊断子集，不判质量通过。原始 `run.exit=1`、`run_result*.json` 与历史 attempt 均未回写。

| 原审查问题 | 状态 | 核对依据 |
|---|---|---|
| runner `fixed40_invalid` 状态适配（§6） | **关闭** | `scripts/gs_q1_online_quality_complete.py` 仅 `inrun_terminal_eval=False` 时替换 `runner._fixed40_side`（`_offline_subset_fixed40_side`），默认/ON 分支保持原函数。`scripts/test_gs_s2_runner_status.py` CPU 重跑 7/7 PASS：真实 attempt `ok=True`（`run_end` 存在、checkpoint iteration 500 = terminal manifest iteration 500、terminal manifest `map_epoch` 1302 = R3 terminal `map_epoch` 1302）；临时副本删 `run_end`、删 checkpoint、iteration 冲突、map_epoch 冲突均 fail closed。原始 attempt 的 DB/JSON/checkpoint/`run_result*.json` 哈希前后不变。 |
| 原始 `run.exit=1` 与 `run_result` 不得改写 | **关闭** | `output/s6/gs_service_s2/logs/run.exit` 仍为 `1`；`package/attempts/attempt_20261030T124858Z/run_result_ctl_s0.json` 仍为 `status=fixed40_invalid`、`ok=false`（本审查读取）。 |
| 报告 37–142 s 观测缺口（§4.1） | **关闭** | 报告 §4.1 给出 synced/enqueued/dequeued/policy_reject 在 ready+37.3–37.6 s 断开、142.6 s 恢复的墙钟表；ready+37.6–140 s 的 2085 个接收 RGB 全部为 `sync_observation_lost` 且无 synced；low_motion 最后一次在 37.557 s。与 `pipeline_stall.txt` 一致。 |
| 尾部最大水位（§4、§6） | **关闭** | 报告将 136.637 s 标为“尾部最大值，非连续准入”，并注明其来自 142.6 s 后的尾部帧。 |
| 同轴时间（§4） | **关闭** | Q2 源进度 81.905 s（墙钟 92.15 s）与 S2 源进度 28.607 s（墙钟 37.14 s）分列，并注明不得作“提前”比较。 |
| 质量分层（§6） | **关闭** | 报告表与本审查 `recompute_quality.json` 一致：全部共同 24 图 +0.36 dB（符号检验 p=0.84）；段内 8 图 +1.64 dB（7/1，p=0.07）；段外 16 图 −0.28 dB（6/10，p=0.45）。报告明确不判整体质量提升。 |
| integrity 字段（§4.2） | **关闭** | 报告补充 `integrity=partial`（unknown 18856，含 ATS unknown 4285，errors 0）、`transport_drop` fail 122/517、`train_timely` fail 49/61，并注明按观测字段解释、不推断 ATS 根因。 |
| cloud admitted 84.437 来源（§4） | **关闭** | 本审查独立核对 `ctl_s0/model/tmr_r3/inputs.sqlite3`：`topic='cloud' AND status='admitted'` 共 1180 行，`MAX(json_extract(payload,'$.progress'))` = 84.43653631，与报告一致。 |
| 37 s 后断档的根因（sync 缺失） | **保持未知（非关闭项）** | 报告与本审查均不判定真实 ATS 丢帧或队列根因；`sync_observation_lost` 仅为未关联观测记录，`integrity=partial` 不等于已证明丢帧。 |

**iteration 与 map_epoch 分开核对：** checkpoint iteration 500 只与 terminal manifest iteration 500、R3 `terminal_watermark` iteration 500 比较；map_epoch 1302 只与 terminal manifest `map_epoch` 1302、R3 `terminal_watermark` `map_epoch` 1302 比较。Q2 的 567 / 1369 仅作历史参照，未与 S2 混比。

**剩余项（非阻塞，需记录）**
1. **patch hash 已变化**：返修后 `output/s6/gs_service_s2/task.patch` 与 `task.diff` sha256 为 `5a2411d1c9b81fa0a4701996009f932dbceb374643fab357250dad5d4d5abdaa`（原审查读取时为 `76f352c4…cb65c`，差异来自新增 runner 适配与测试）。Coder 仍在最终打包，须在打包完成后重算并同步 `task.patch.sha256` 与报告。
2. 服务组合方向：及时率与首选等待方向有支持（同段匹配人群 Q2 5.4% / p50 6.025 s 对 S2 80.3% / 0.185 s）；但与 legacy 发布关闭混合，不是单变量因果；吞吐下降，95% 未达。
3. 质量：仍为 39/40 诊断子集，不替代正式全 40 终点；共同 24 图差异不显著，段内 8 图仅方向性线索。
4. 末段同步断档根因未知，不属于本轮修复范围，不扩展修 ATS。

本返修核对未重跑 GPU、训练、渲染或预检，未新增 OFF 或 ON，未审 plan 下一轮草案。

审查对象：`plan.md` §12.8.42 授权的唯一 ON attempt `output/s6/gs_service_s2/package/attempts/attempt_20261030T124858Z/`，报告 `docs/stage6/gs_service_s2_report.md`，增量 `output/s6/gs_service_s2/task.patch`。

本审查仅做 CPU 只读复算、源码核对与 CPU 回归测试；未启动 GPU/CUDA 预检、训练、渲染或回放，未修改 Coder 报告、实现、`plan.md`、`review.md`（仅追加摘要）或 `paper_evidence.md`，未批准补跑。复算脚本与输出见 `docs/stage6/gs_service_s2_review_evidence/`。

## 1. 裁定

| 层面 | 裁定 |
|---|---|
| 实现（N=1 单次优先） | **通过**。最小改动，非空旧栈新帧可见，每个 occurrence 全运行期一次尝试，N=0 / N>1 语义不变；测试调用真实生产代码块。 |
| 服务数字 | **通过（复算一致）**。499 / 489 / 3.159648 iter/s / 49/61 = 80.33% / p50 0.185 s 均可由 R4 事件独立复现。 |
| 服务方向 | **有支持（组合筛选，非单变量因果）**。按同源进度段匹配人群后，及时率与首选等待方向仍一致，见 §4.3。吞吐下降 12.1%，未达既有 95% 门。 |
| 水位与末段归因 | **需修正（报告叙述）**。报告把末段停止归因于位姿门连续拒绝，与事件时序不符；RGB 管线在 ready+37.3 s 断开，142.6 s 才恢复。 |
| 质量 | **仅 39/40 诊断子集，不判质量通过**。共同 24 图 +0.36 dB 不稳健，且主要来自训练覆盖段内 8 图，报告须加限定。 |
| runner 状态（`fixed40_invalid`、`run.exit=1`） | **需修正（适配缺项）**。根因确认：in-run 终点评测关闭，`terminal_fixed40/manifest.json` 按设计不存在，旧 `_fixed40_side` 判失败。训练本身 `train_rc=0`、终点与 `run_end` 正常。原始结果不改，见 §6 最小修法。 |

**总体：需修正。** 服务数字与实现可采信；报告叙述（末段归因、停滞"改善"、质量比较口径）与 runner 未来判定需修正。本轮不构成正式服务通过（95% 门 fail，80.33%）。

## 2. 独立复算（CPU，`recompute_service.py`）

| 项 | Coder 报告 | 本审查复算 | 结论 |
|---|---|---|---|
| D / measurement_stop / run_end（相对 ready） | +160.000 / +159.764069 / +160.748 s | +160.000 / +159.764069 / +160.747673 s | 一致 |
| W | 154.764069 s | 154.764069 s | 一致 |
| loop iteration（lock acquired） | 500（未写明） | 500；submit 500；submitted 499；cancelled 1；drained 1 | 本审查补充 |
| 有效完成 ready→D（unique step_token） | 499 | 499（唯一 token 499） | 一致 |
| 有效完成 W 内 | 489 | 489（热身 10） | 一致 |
| checkpoint iteration / Gaussians | 500 / 40959 | 500 / 40959（CPU torch.load） | 一致 |
| W 内 accepted_train | 61（mature 61） | 61（mature 61，censored 0，unknown 0） | 一致 |
| 及时 / late / uncompleted | 49 / 12 / 0 | 49 / 12 / 0 | 一致 |
| 及时率 | 80.33% | 0.803279 | 一致 |
| recv→accept p50 / p90 | 0.329 / 0.770 s | 0.3294 / 0.7704 s | 一致 |
| accept→首选 p50 / p90 / max | 0.185 / 0.355 / 0.407 s | 0.185 / 0.3553 / 0.4068 s | 一致 |
| accept→首完成 p50 | 0.353 s | 0.3525 s | 一致 |
| recv→首完成 p50 / p90 / max | 0.663 / 1.224 / 1.609 s | 0.6629 / 1.2241 / 1.6092 s | 一致 |
| W 内 RGB 接收去向 | 2652（60/18/121/317/2136） | 2652（accept_train 60、accept_test 18、flush 121、policy_reject 317、sync_obs_lost 2136） | 一致 |
| W 前接收、W 内接纳 | 1（rgb:281） | 1 | 一致 |

分母说明核对：成熟分母 61 = W 内 accept_train 中首次接收不晚于 finish−1 s 者（与 `gs_q2_ledger._maturity` 口径一致）。W 内接收去向中 accept_train 为 60，与 61 不矛盾，差额即 rgb:281。§2 中的 "2652 不是分母" 表述正确。

**口径注记：** 函数内协议字符串 `shared_optimization_window` 与 `[start,end)` 只出现在 integrity 输出中，实际过滤由 `gs_q2_ledger._window` / `_maturity` 的 `start_ns ≤ t < finish_ns` 执行，本审查按实际过滤复算。

## 3. 实现审查

### 3.1 旧复用判断是否准确

- 旧 `provider_new_frame_priority_n` 路径在 `provider_priority_candidate` 中每次迭代调用，与 `viewpoint_stack` 是否非空无关（`train_slam.py` 约 4487 行：`_provider_cam = ... if provider_priority_n > 0`）。因此"非空旧栈中新帧不可见"并非由该接点造成。
- 旧语义的问题在轮次复位：`_provider_attempted.clear()` 后，失败/跳过帧会在下一轮被再次优先，形成霸占。N=1 改为 `lifetime` 集合后，只改 N=1，N>1 保留轮转。这不是"只改 N 仍等旧栈耗尽"的假修复。
- 去重键为 `frame_uid`（`_uid`）；计数 `_provider_count` 对象键回退到 UID，跨解码对象共享计数成立。

### 3.2 生产数据核对

- `selected` 500 次中 `budget_tag=provider_priority` 69 次；69 个 accept_train occurrence 各恰一次 provider_priority 首选（最大重复 1）；iteration 范围 1–115。
- 0 个 skip；AUX unknown skip 0；`optimizer_submit_cancelled` 1（停止收尾）。

### 3.3 测试

- `scripts/test_gs_s2_new_frame_priority.py`：本审查 CPU 重跑 6/6 PASS，exit 0。测试用源码标记抽取 `train_slam.py` 真实选择块，并用真实 `scene.CameraProvider` 与 `BudgetAllocator`，不是另造模拟。
- `scripts/test_tm_n5_provider_priority.py`：本审查 CPU 重跑 7/7 PASS。
- `scripts/test_gs_q2_selfcheck.py`：本审查 CPU 重跑 exit 0，输出 `"ok": true`。

### 3.4 patch 与快照隔离

- `task.patch` 与 `task.diff` 同 sha256 `76f352c412cc67afebdb0015c61e242d74ed26f0cb8791d52c5dda77d9cbb65c`（本审查读取时值；Coder 再次打包后须重算）。
- 文件范围：`train_slam.py`、`scripts/gs_q1_online_quality_complete.py`、`scripts/gs_s2_analyze.py`（新）、`scripts/test_gs_s2_new_frame_priority.py`（新）、`docs/stage6/gs_service_s2_report.md`（新）。
- 隔离核对：`task.diff` 中 `train_slam.py` 的 46 行增删与"开工快照 `baseline/orig/` → 当前"的差异逐行一致；`gs_q1_online_quality_complete.py` 同样一致。P1/Q2 既有修改未混入。

## 4. 服务结果与 Q2 对比

### 4.1 与 Q2 历史（observed）

| 指标 | Q2 历史 | S2 本次 | 注明 |
|---|---:|---:|---|
| W | 154.745608 s | 154.764069 s | 基本同窗 |
| 有效完成 iter/s（W） | 3.592994（556） | 3.159648（489） | −12.1% |
| 及时率 | 4/168 = 2.381% | 49/61 = 80.33% | 分母与接纳数不同 |
| accept→首选 p50 | 7.456 s | 0.185 s | 人群不同，见 4.3 |
| W 内 accept_train | 168（总 175） | 61（总 69） | S2 早期段即耗尽 |
| 共同身份（质量） | — | 24 | 见 §5 |

### 4.2 本次不是 matched 同版控制

本次同时改选帧和关闭 legacy 发布，且为单次 ON，不能分离两者贡献，不能称为单变量因果。

### 4.3 同源进度段匹配人群（`matched_population.py`）

限定为 accept_train 源进度 ≤ 28.607 s（S2 全部 61 个 W 内接纳帧所在段）：

| 运行 | 段内 W 接纳数 | 成熟 | 及时 | 及时率 | accept→首选 p50 |
|---|---:|---:|---:|---:|---:|
| S2 | 61 | 61 | 49 | 80.3% | 0.185 s（n=61） |
| Q2（同段） | 37 | 37 | 2 | 5.4% | 6.025 s（n=37） |
| Q2（W 全量） | 168 | 168 | 4 | 2.4% | 7.456 s（n=168） |

结论：同段比较下，及时率与首选等待方向仍一致，说明方向不完全来自早期人群差异。但 S2 段内接纳 61 帧，Q2 段内仅 37 帧，人群仍不同，且与 legacy 发布关闭混合，因此只支持"组合方向"，不支持单因。

### 4.4 吞吐与 95% 门

- 吞吐下降 12.1%，并非本轮目标。
- 正式门 `_service_gate_95`：fail（49/61 = 80.33% < 95%）。`run_end` 已存在，正式门可计算，不是 unavailable。

## 5. 水位与末段（RGB 按源进度分列，非混合标量）

复算值（`recompute_service.json`）：

| 阶段 | 源进度最大 | 备注 |
|---|---:|---|
| rgb_received | 136.637 s | 2721 条 |
| synced / enqueued | 136.637 s | 585 条 |
| dequeued（ledger admitted） | 136.637 s | 435 条 |
| policy_reject | 136.637 s | 345 条，max 来自 outlier |
| accept_train / optimizer_completed / selected | 28.607 s | 69 条 / 499 完成 |
| cloud admitted | 报告 84.437 s | **本审查未独立复核**（cloud dequeued 事件无 bag 进度字段） |

### 5.1 管线断点（`pipeline_stall.py`）

| 阶段 | S2：墙钟断点（ready 偏移） | Q2：墙钟断点 |
|---|---|---|
| synced / enqueued / dequeued / policy_reject | 停于 37.31–37.56 s，**142.65–142.76 s 恢复** | 停于 92.49–92.52 s，之后不再有 |
| accept_train | 最后 37.14 s（源 28.607） | 最后 92.15 s（源 81.905） |

- S2 在 ready+37.3 s 断开，此后约 105 s 无任何 synced/enqueued/dequeued/policy_reject；142.6 s 后仅少量尾部帧恢复。
- 因此 **136.637 s 准入水位来自 142.6 s 之后的尾部帧，不代表连续准入至 136.6 s**。报告 §4 写"同步/准入停滞明显改善（82.307 → 136.637 s）"不成立。
- Q2 的停滞线索（82 s）并未改善，只是停滞开始得更早（墙钟 37 s vs 92 s；源进度 28.6 vs 81.9）。

### 5.2 末段去向（分段，RGB 接收）

- ready+0–37.6 s：接收 588 帧，终结为 policy_reject（low_motion）、flush、accept_train、accept_test 等。
- ready+37.6–140 s：**2085 个接收 RGB 全部终结为 `sync_observation_lost`，且无任何 synced 事件**（分段 507/608/577/393）。
- ready+140–161 s：尾部 46 帧含 8 个 outlier 拒绝、8 个 dequeued。

结论：末段训练停止点在 **同步前**（synced 之前），不是位姿门。报告中"ready+37 s 后 synced 帧持续被位姿门拒绝（low_motion/outlier）"与事件不符：low_motion 最后一次为 ready+37.557 s，此后无 low_motion；outlier 仅 8 次且在 142.8 s 之后。

`sync_observation_lost` 的 reason 为 `receive_object_id_reused_after_ATS_release`（1784）与 `receive_tap_cache_eviction; ATS outcome not directly observable`（352）。这是未关联的同步观测记录，本审查不据此判定为真实队列丢失，也不扩展修 ATS。其机制（为何 ready+37.3 s 同步路径全部失配）**未知**。

### 5.3 R4 完整性字段（报告未列出）

`integrity_service.json`：`integrity.status=partial`（unknown 18 856 条，含 4 285 条 ATS unknown，errors 0）；`transport_drop` fail（122/517，unique_lost_ids 为 RGB）；`train_timely` fail（49/61）。这些字段应写入报告。

## 6. runner 状态适配（`fixed40_invalid`、`run.exit=1`）

### 6.1 根因（已核对）

- `run_result_ctl_s0.json`：`status=fixed40_invalid`，`train_rc=0`，`publisher_rc=0`，handshake 11190/11190 ok，`terminal.ok=True`，`terminal.reasons=[]`。
- `fixed40_reasons` 全部由 `terminal_fixed40/manifest.json` 缺失引起（`missing_terminal_fixed40_manifest` 及派生检查），因 `inrun_terminal_eval=false`，清单按设计不生成。
- 结论：这是**状态适配缺项**，不是训练失败。`tm_kf_e_runner._fixed40_side` 仍要求在线全 40 清单，而 S2 模式使用离线子集路径。

### 6.2 未来判定的最小 CPU 修法（不改历史结果，不要求重跑）

在 `scripts/gs_q1_online_quality_complete.py` 中，沿用 `_task_arm_config` 的模式（模块属性替换、上下文结束还原），仅当 `inrun_terminal_eval` 为 False 时替换 `runner._fixed40_side`：

- 不再要求 `terminal_fixed40/manifest.json`；
- 改为要求：终点 checkpoint 存在且 iteration 与 `terminal.map_epoch`/R3 终点一致（本次为 500）；R4 事件中存在 `run_end`；
- 返回 `dict(ok=<上述检查结果>, checks=..., reasons=..., manifest_path=None, manifest=None, mode='offline_subset_no_inrun_eval')`。

效果：未来同模式运行若三项齐全则 `status=ok`、`run.exit=0`；缺 `run_end` 或 checkpoint 则仍非 ok。**本次 `run.exit=1` 与 `run_result*.json` 不得改写。**

### 6.3 验证要求（由 Coder 执行，CPU）

- 对本次 attempt 的 `ctl_s0` 调用替换后的判定，应返回 ok；
- 复制一份 attempt、删除 `run_end` 行后，应返回非 ok；
- `scripts/test_tm_kf_e_run_control.py`（in-run 开启的既有分支）仍通过。

本审查未实现该修法，未改 Coder 文件。

## 7. 质量（同一 checkpoint，原固定 40 清单，RGB 准入水位内）

### 7.1 复算（`recompute_quality.py`）

- 子集：`rgb_progress_sec ≤ 136.637282` 为 39/40（排除 ord 39，progress 138.137 s）。
- PSNR：mean 14.5419、median 14.1399、pooled 14.0340、min 11.1364、max 19.4854（与 `summary.json` 一致）。
- 这是诊断子集，不是正式全 40 终点，不得与旧 14.5808 或 Q2 25 图均值直接比较。

### 7.2 共同 24 图配对（Q2 侧 cutoff 82.307303 s）

- Q2 `per_image.csv` 25 图中 24 图在 Q2 水位内；排除的是 `6841eb41`（RGB 87.331 s）。
- 共同身份 24；Δ mean +0.3612、median +0.1077；正 13 / 负 11；符号检验 p=0.84；bootstrap 95% CI [−0.45, +1.22]。**不显著。**

### 7.3 分层（关键限定）

| 段 | n | Δ mean | Δ median | 正/负 | 符号检验 p | bootstrap 95% |
|---|---:|---:|---:|---|---:|---|
| 全部共同 24 | 24 | +0.36 | +0.11 | 13/11 | 0.84 | [−0.45, +1.22] |
| 光度训练覆盖段内（源进度 ≤ 28.607 s） | 8 | +1.64 | +0.56 | 7/1 | 0.07 | [+0.42, +3.01] |
| 覆盖段外（> 28.607 s） | 16 | −0.28 | −0.36 | 6/10 | 0.45 | [−1.15, +0.66] |

解释：
- 光度训练只用了源进度 ≤ 28.607 s 的 69 个帧（499 次有效完成全部落在这 69 帧，单帧最多 14 次）。
- 共同图的正向 Δ 主要来自覆盖段内 8 图；覆盖段外 16 图无改善，均值为负。
- 段内 n=8 太小，结论只能是"方向性线索"，不可写成质量提升。
- 子集 39 图中 31 图源进度超过 28.607 s。地图点云扩展可能覆盖到 cloud admitted（报告称约 84.4 s，本审查未复核），因此 28.6–84.4 s 段的几何支持与纯光度训练不同，不能直接解释为"未见"。

### 7.4 质量结论

- 不判质量通过；不要求 SSIM/worst5、不做新渲染、不补跑。
- 不同子集（39 vs 24 vs 25）的均值不能直接比较。

## 8. 报告需修正清单（Coder 修订，本审查不替写）

1. **§4、§7 末段归因**：删除"ready+37 s 后 synced 帧持续被位姿门拒绝"。改为：synced/enqueued/dequeued/policy_reject 在 ready+37.3–37.6 s 同时断开，142.6 s 恢复；断开后接收 RGB 全部为 sync_observation_lost；low_motion 最后一次为 37.557 s。原因未知。
2. **§4 "同步/准入停滞明显改善"**：改为"准入水位 136.6 s 来自 142.6 s 后的尾部帧，连续准入未恢复；Q2 停滞仍在，且墙钟更晚（92.5 s vs 37.3 s）"。
3. **§4 坐标**：Q2 与 S2 的源进度与墙钟分开列。Q2 `accept_train` 81.905 源进度（墙钟 92.15 s）；S2 28.607 源进度（墙钟 37.14 s）。不得用 Q2 源进度 82 s 与 S2 墙钟 37 s 作"提前"比较。
4. **§6 质量**：增加分层结果（段内 8 图 +1.64 dB，段外 16 图 −0.28 dB，全部 24 图符号检验 p=0.84）。删除"共同图改善"等结论性表述。
5. **§6 水位说明**：RGB admitted 是 dequeued 的最大源进度，不是连续准入；31/39 图超过训练光度段。
6. **§5 与 §2 "同一小窗反复训练"**：改为"499 次有效完成落在 69 个帧上，全部源进度 ≤ 28.607 s"。
7. **§1/§7 runner**：写明 `fixed40_invalid` 为离线子集模式的状态适配缺项，原始 `run.exit=1` 保留；不得改写为 0。
8. **§7 integrity**：补充 `integrity=partial`、`transport_drop` fail 122/517、`train_timely` fail 49/61。
9. **cloud admitted 84.437 s**：报告应注明本审查未复核，或补充来源字段。
10. **task.patch sha256**：Coder 最终打包后更新报告与 `output/s6/gs_service_s2/README.md`。

## 9. 本次审查不改变的既有结论

- P1 几何、AUX skip、seed0/window32/reset0.1、N0 其他参数保持与 Q2 一致（`slam_cfg.json` 差异仅 `provider_new_frame_priority_n` 0→1、`publish_dynamic_voxels` 1→0、in-run 终点评测清单与备选置空，其余仅路径不同）。
- `publish_dynamic_voxels` 实际 false：train argv 无该 flag，`slam_cfg.json` 为 false。
- D5/清理保持关闭。
- 未批准补跑、新 OFF、全 40 或 SSIM 相关实验。

## 10. 证据

- `docs/stage6/gs_service_s2_review_evidence/recompute_service.py` / `recompute_service.json`（服务与水位复算）
- `docs/stage6/gs_service_s2_review_evidence/recompute_quality.py` / `recompute_quality.json`（子集 PSNR、共同 24 图、分层）
- `docs/stage6/gs_service_s2_review_evidence/matched_population.py` / `matched_population.txt`（同段匹配人群）
- `docs/stage6/gs_service_s2_review_evidence/pipeline_stall.py` / `pipeline_stall.txt`（管线断点与分段去向）
- `recompute_service.stdout.txt`（同 JSON 的标准输出）

全部为 CPU 只读脚本，不启动 ROS、GPU 或训练。
