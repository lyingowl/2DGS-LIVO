# T-M2V-R seed-0 OFF/ON 独立复核

日期：2026-10-21  
复核对象：`docs/stage6/tmr_preflight/tm_budget_v2_run_report.md`、`output/s6/tmr_preflight/m2v_run/` 及冻结预注册 `docs/stage6/tmr_preflight/tm_budget_v2_prereg.md`。  
复核方式：只读当前实验包；用 CPU 从原始 `events.jsonl`、`frame_lifecycle.csv`、`terminal/manifest.json`、`train_event_summary.csv`、`measurements.jsonl` 重新计算；独立重放两处定向检查；独立把 `fix.patch` 应用到 `pre_fix_baseline/` 并与当前文件逐字节比较。未启动 GPU、ROS、publisher 或训练进程；未重扫或重算大 bag hash；未改旧 M2V 包、plan、review 或 paper_evidence。

## 1. 复核结论

本轮成功取得一組可比的 OFF/ON 真实两跑，但**严格同预算质量终评没有成立**。ON 的 terminal 快照因 `invalid render tensor: _scaling` 没有产生任何 terminal 测量，`D_terminal` 为 null；同时一次 `pointcloud_extend` 跨过共同 deadline，`overrun_contaminated=true`、`strict_same_budget_quality_adopt=false`。因此本轮不能判断“欠训练/遗忘”，也不能用 final re-evaluation 回填严格 D。

吞吐工程线也未通过：`C=0.142969364`（ON 比 OFF 低 14.30%），高于预注册的 `C≤0.05`。合法 `(first, exit, terminal)` 三元为 0，ON 已离窗 probe 覆盖为 5/6=83.33%，均未达预注册线。两臂 OOM 为 0，固定 split 没有跨臂冲突，test 帧选择与更新均为 0，这些工程完整性检查通过。

严格终评与描述性结果必须分开看：G 的 5 个合法 first/exit pair 全部为正，中位 +1.555583 dB，均值 +1.884475 dB；这只是 first→exit 的描述性变化，不是 terminal 保持量，不能替代 D，也不能支持“同图保持”或“遗忘可控”的结论。

## 2. 预注册判据逐条

| 预注册线 | 实测 | 判定 |
|---|---|---|
| 两臂同输入、同预算、同 W，OFF 分母 >0 | bag SHA256 均沿用 `e2934eac...`；first remaining index 8、progress 0.130743 s、target 140、rate 1.0；W 均 134.869256735 s；OFF 完成数 >0 | **pass** |
| 主吞吐 `C=1-r_ON/r_OFF ≤ 0.05` | OFF 1273、ON 1091；r=9.438771 / 8.089316；C=0.142969364 | **fail** |
| 合法 `(first, exit, terminal)` ≥20 | 0；即使 terminal 修复，本跑最多也只有 5 个 first/exit pair | **fail**（样本分母本身也不足） |
| ON 已离窗冻结 train 覆盖 ≥90% | 5/6=83.33% | **fail** |
| 两臂无 OOM | stderr/stdout 扫描均 0；两臂 rc=0 | **pass** |
| terminal：deadline known/reached、receipt 完整、≥1 个有效 D、无 overrun | deadline known/reached=true；receipt_status=complete；但 terminal 测量为空、D=0、map mutation 跨 deadline | **fail**（strict adoption=false） |
| 固定 split 消除跨臂冲突 | 两臂使用同一 identity manifest；split mismatch=0；cross-arm conflict=0 | **pass** |
| test 帧不训练 | OFF 0/55 有选择、0/55 有更新；ON 0/42 有选择、0/42 有更新 | **pass** |
| whole-card 1 Hz 采样 | 两臂各 134 次、1 Hz；峰值为采样下界 | **pass as lower bound；真实峰值 unknown** |
| 120/140 目标 | 两者均未捕获，`missing_reason=common deadline reached before all checkpoints` | **diagnostic missing，不是 gate；unknown** |
| 成功两跑位于修复后且版本/输入/预算一致 | fix.patch 10:35:19、定向检查 10:35:23；OFF attempt3 events 10:37:57、ON 10:40:38；两臂日志均打印 `explicit time_alignment_mode=recv time_offset_sec=0.000000` | **pass（有时间序列与 patch 一致性证据；运行物未写构建哈希）** |

## 3. 吞吐复算

两臂的 `ready` 与 `common_deadline_ns` 不同，但 `W=deadline−(ready+5 s)` 都等于 134.869256735 s。主吞吐只取 `[ready+5 s, deadline)` 内的 `optimizer_completed`：OFF 1273、ON 1091。两臂窗内完成的有效标志（`finite_loss=true`、`effective_gradient=true`）均没有失败项，所以有效完成数与完成数相同。`r_OFF=1273/W=9.438770783`，`r_ON=1091/W=8.089315730`，`C=1−r_ON/r_OFF=0.142969364`。由于 W 相同，这等价于 `1−1091/1273`。

OFF 在 deadline 后有 1 次完成（iter 1331），已按预注册排除在主吞吐之外；ON 没有 deadline 后完成。两臂 5 s 完整段 p10 分别为 7.6/s 和 6.4/s，尾段不足 5 s 的次数分别为 33 和 39，尾段时长均为 4.869257 s。独立复算与 coder 的 `analysis/summary.json` 在这些主数字上一致。

需要更正报告第 4 节的一行：报告写“窗内 verified / selected”为 OFF 1273/1273、ON 1091/1091，但原始事件给的是 OFF **1281/1281**、ON **1097/1096**。1273 和 1091 是 `optimizer_completed` 的数量，不是 verified/selected 的数量。这个笔误不改变 C 和主判定，但应在报告中更正。

## 4. Terminal 实际捕获与严格性

ON terminal 的 deadline 已知且已到达：`common_deadline_ns=7129116600728`，`deadline_detected=7129183594909`（deadline 后约 67.0 ms），最后一次 R3 optimizer completion 为 `7129030569795`（deadline 前约 86.0 ms）。terminal 实际消费水位是 **119.821883678 s**，observed progress max 是 **137.532975674 s**；`capture_monotonic_ns=null`，实现没有写该时间，复核不补造。120 和 140 两个 checkpoint 都没有捕获，但它们只是诊断，不延长预算，也不改变 terminal 的实际水位。

terminal 快照失败是主阻断之一。`terminal/measurements.csv` 只有表头（20 B），`terminal_measurements_nonempty=false`，`snapshot_digest=null`，`n_supported=0`，`n_D_terminal_non_null=0`。失败事件为：

- exit 阶段，iteration 851，map_epoch 1293，`invalid render tensor: _scaling`，total_ms=580.180467；
- terminal 阶段，iteration 1146，map_epoch 1754，`invalid render tensor: _scaling`，total_ms=842.119689。

字段已经定位到 `_scaling`，校验代码在 `utils/render_snapshot.py:21,52,58-61`：它检查 shape、CPU device、`requires_grad=false`、float32 和 `torch.isfinite(...).all()`。`_scaling` 在 2DGS 中应为 `(n,2)`；`capture` 已经 `detach().to(device='cpu', copy=True)`，所以 shape/dtype/device/requires_grad 通常不是问题，剩余最可能是非有限值，但错误字符串没有记录具体是哪一个谓词失败，运行包也没有保存 terminal 的 map 张量或 checkpoint，因此本轮**不能**把原因断言为“确定是 NaN/Inf”，只能定位到字段和校验点。两次失败（exit 851 与 terminal 1146）说明这不是单次采样的偶发异常，下一轮应先补足失败谓词的诊断，而不是放宽校验。

即使 terminal 快照成功，本轮严格采纳仍然会被 overrun 判 false：唯一跨 deadline 的 map mutation 是 `pointcloud_extend`，event_seq 1798，start `7129101959001`（deadline 前约 14.6 ms），completion `7129156874854`（deadline 后约 40.3 ms），iteration 1146，map_epoch 1753→1754。`overrun_contaminated=true`、`quality_adopt=false`、`strict_same_budget_quality_adopt=false`，因此不能把该地图称为“140 s map”。

receipt 层面有一个报告没有展开的口径差异：terminal manifest 的 `receipt_count=1146`、`receipt_status=complete`、`receipt_invalid=[]`，这是 R3 侧 `_gpu_completions` 账本；R4 的 `optimizer_completed` 只有 1140 条。差额 6 条正好对应 R4 标记为 `skip`、reason=`no_parameter_change` 的 iteration 600、700、800、900、1000、1100；另有 49 条 receipt 发生在 5 s 吞吐窗开始之前（iteration 1–49）。也就是说，“complete”是对 R3 receipt 账本完整，不等同于吞吐分母的 1091/1146 口径。由于 strict adoption 已经因为 overrun 和空 terminal 为 false，这个差异不改变结论，但报告在引用“receipt 完整”时应说明它是 R3 账本，而不是 R4 完成账本。

## 5. G、覆盖与合法三元

ON 实际接纳且属于冻结 probe 的身份只有 6 个（候选接受 6/40=15.00%），全部离窗。合法 first/exit pair 为 5 个；uid 261 的 exit 快照也因同一个 `_scaling` 错误失败，所以只有 first、没有 exit。合法 terminal 三元为 **0**。覆盖分母是 ON 已离窗且命中冻结 train 的 6 个身份，分子是 5 个合法 first/exit，conditional coverage=83.33%，未达 90%。

G 的独立复算与报告一致：n=5，正号 5/5，median +1.5555834840750613 dB，mean +1.8844753673768415 dB，min +0.45454638863726515，max +3.2792944670069737。这里的 G 是 exit−first，只描述窗口内从首次选中到离窗的变化；它不是 `D_terminal=exit−terminal`，也没有 terminal 测量。因此 G 全部为正只能作为描述性观察，不能写成“无遗忘”或“质量通过”。本轮没有用 final re-evaluation 回填严格 D，复核确认 `D_terminal` 全为 null。

合法三元的分母问题比 terminal 失败更早出现：40 个 probe 候选中只有 6 个被接纳，即使 terminal 全部成功，最多也只有 5–6 个三元，达不到预注册的 ≥20。ON 的大量 `drop_full=2668`、`flush=1152`、`policy_reject low_motion=1018` 说明当前 probe 候选没有受到保护；这是下一轮必须一起处理的采样设计问题，不能靠事后补选或重跑凑样本解决。

## 6. Split、测试零更新与资源

两臂都使用 `output/s6/tmr_preflight/m2v_run/identity/identity_split.json`，训练 argv 的 `--tmr_identity_split` 指向同一文件。独立核对每个接纳帧的 lifecycle split 与 identity manifest，未发现 split mismatch；OFF 359 个唯一 MD5（304 train / 55 test），ON 356 个（314 train / 42 test），共同 MD5 110 个（97 train / 13 test），跨臂 split 冲突为 0。

test 帧没有进入训练：OFF 55 个 test 帧中 0 个有选择、0 个有更新；ON 42 个 test 帧中同样 0/0。这个结论来自 `frame_lifecycle.csv` 的 `n_selections`/`n_updates`，并与 `accept_test`/`accept_train` 事件分离一致。

资源方面，两臂各 134 次 1 Hz 整卡采样，峰值 OFF 1.707 GB、ON 2.0615 GB（总显存 6.442 GB），语义明确是采样下界，不是真实设备峰值；CUDA peak allocated/reserved 分别 OFF 214.87/824.18 MB、ON 208.50/817.89 MB；RSS 峰 OFF 1.519 GB、ON 1.485 GB；Gaussians last/max OFF 41838/41838、ON 36713/36842。两臂 stderr/stdout 均未命中 OOM/`cuda error`/`MemoryError`/`allocation failed`。

## 7. 两次失败与两项修复

失败的两跑都保留在包内。`runs/off_s0`（第一次）的 `r4/events.sqlite3` 有 2 个 `accept_test`、0 个 `accept_train`，没有 identity reject；首帧是固定 ordinal split 下的 test，`wait_for_first_frame` 只等 train 相机，于是训练端 30 s 超时、publisher 等 ready 也超时，rc=1。`attempts/attempt_20261021T023345Z/off_s0`（第二次）的 `r4/events.sqlite3` 有 `policy_reject`，reason 为 `identity_missing_record_provenance`，同样在 30 s ready timeout 后失败，rc=1。报告对第二次失败的描述可以在该 SQLite 事件中得到证实，虽然 stderr 没有直接打印这个 reason。

修复内容与独立核对结果：

- `fix.patch` 同时包含 `scene/__init__.py` 的 `wait_for_first_frame` 修改（允许 test-only 相机解除启动等待，但不把 test 帧放进 train 窗口）和 `utils/tmr_handshake.py` 的 `BagRecordProvenanceReader.next()` `RLock`。
- 把 `fix.patch` 应用到 `pre_fix_baseline/` 后，`scene/__init__.py` 与 `utils/tmr_handshake.py` 均与当前工作树逐字节一致；应用和 dry-run 均 rc=0。
- 重跑 `checks/post_fix_wait_for_first_frame.py`：empty=false、test-only=true、test 不进入 train、train-only=true，全部通过。
- 重跑 `checks/post_fix_provenance_reader_threadsafe.py`：200 trials，missing=0、duplicate=0，通过。
- 独立用同一并发 harness 在 `pre_fix_baseline/tmr_handshake.py` 上复现：200 trials 中 120 次 missing、120 次 duplicate；修复后为 0/0。方向和失败模式与报告一致，但报告写的“修复前 135/200”没有被精确复现，且包内没有 pre-fix 反例输出文件；这是时序相关的计数，建议报告标注为代表性结果并附上原始 pre-fix 运行输出，或直接引用本次可复现的 120/200。

两份 patch 的实际 SHA256：`fix.patch`=`b3d69bbaff1b6274aeb886b90f43926c6b0a754a8e798e2f8441109fcd37a119`，`fix_provenance_lock.patch`=`57c6d837f8f30cd0f56bbe418bfe1fd0e4f1488d2a4308aefc3897628da6a7ab`。`analysis/summary.json` 与 `fix_patches.sha256` 与这两个值一致；但 `fix.patch.sha256` 这个单独的 sidecar 仍写着旧的 `451ec46c4e20de08f583bd44250895593c981ba676ce71de312989ad3f8a6192`，与实际的 `fix.patch` 不一致。实际 patch 本身是正确的，问题只在 sidecar 文件；这是证据卫生问题，不影响修复是否生效，但应在交付前更正，避免后续哈希核对误判。

成功两跑的时间序列是：`fix.patch` 10:35:19、定向检查 10:35:23、OFF attempt3 events 10:37:57、ON events 10:40:38；两次失败在 10:31/10:33。结合 patch 应用后与当前文件逐字节一致，可以判断成功两跑使用的是修复后代码。运行物本身没有记录 git/build hash，因此这是时间序列与 patch 一致性证据，不是哈希级构建证明。

## 8. 报告一致性问题

以下问题不改变主判定，但应在 coder 报告中修正或明确标注：

1. 第 4 节 “窗内 verified / selected” 的 OFF 1273/1273、ON 1091/1091 应为 OFF 1281/1281、ON 1097/1096；1273/1091 是完成数。
2. 第 3 节 “修复前反例 200 次中 135 次缺/重复” 没有被独立精确复现；本次同 harness 得到 120/200 missing、120/200 duplicate，且包内没有 pre-fix 反例产物。方向成立，数字应标为时序相关或补证据。
3. `receipt_count=1146`、`receipt_status=complete` 是 R3 receipt 账本；R4 `optimizer_completed` 为 1140，差额包含 6 个 `no_parameter_change` skip，另有 49 条 receipt 在 5 s 吞吐窗之前。引用“receipt 完整”时应说明口径。
4. `fix.patch.sha256` 的旧值 `451ec46c...` 与实际 `b3d69bba...` 不一致；应更正 sidecar。
5. 第 11 节索引列出的 `analysis/event_index.json` 不存在；event index 实际嵌在 `analysis/summary.json` 中，可改为引用后者。

## 9. 研究问题结论与最小后续行动

**欠训练/遗忘能否判：不能。** 本轮严格终评为 false：terminal 测量为空、`D_terminal` 全 null、合法三元为 0；probe 分母也只有 6 个被接纳身份，远低于 ≥20 的要求。描述性 G 为 5 个正 pair（中位 +1.556 dB），但这只是 first→exit 的变化，不能替代 terminal D，也不能据此判断遗忘。final re-evaluation 没有被当作严格 D，复核也不建议这样做。

**真实直接阻断是什么：** 第一是 terminal/exit 快照对 `_scaling` 的校验失败，连续发生在 exit 851 和 terminal 1146，直接导致 terminal 测量为空；第二是一次 `pointcloud_extend` 跨 deadline，单独就足以使 strict adoption 为 false；第三是 probe 候选接受率只有 15%，使合法三元的分母在 terminal 修复后仍不足。三者中任何一项不解决，都不能得到可判定的严格终评。

**最小后续行动：** 先定位 `_scaling` 失败的具体谓词（shape/dtype/device/requires_grad/finite），尤其确认是否存在非有限 scaling；补足失败诊断，不要静默放宽校验。然后处理 deadline 跨写（要么在截止前停止/回滚，要么按预注册保留 strict=false），并让 probe 真正获得 ≥20 个可评分 left-window train 三元，或在新预注册中明确修改分母。完成这些后，只有再获得用户单独授权，才做一次新的 OFF/ON 两跑；本复核不新增测量平台、不执行 M3、不要求用户重复授权。

## 10. 证据索引

- 独立复算脚本：`output/s6/tmr_preflight/m2v_run_review/recompute_m2v_run.py`
- 独立复算结果：`output/s6/tmr_preflight/m2v_run_review/independent_recompute.json`
- 复核摘要：`output/s6/tmr_preflight/m2v_run_review/review_summary.json`
- 定向检查重跑：`output/s6/tmr_preflight/m2v_run_review/checks_rerun/`
- 原始吞吐：`output/s6/tmr_preflight/m2v_run/attempts/attempt_20261021T023527Z/off_s0/r4/events.jsonl`、`.../attempt_20261021T023807Z/on_s0/r4/events.jsonl`
- 原始 terminal：`.../on_s0/model/tmr_r3/terminal/manifest.json`、`terminal/measurements.csv`、`terminal/train_event_summary.csv`、`.../model/tmr_r3/events.jsonl`
- 快照校验：`utils/render_snapshot.py:21,52,58-61`
- 修复与 baseline：`output/s6/tmr_preflight/m2v_run/fix.patch`、`fix_provenance_lock.patch`、`pre_fix_baseline/`、`checks/`
- 冻结 identity/probe：`output/s6/tmr_preflight/m2v_run/identity/identity_split.json`（SHA256 `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f`）、`probe40.json`（selected-list SHA256 `fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b`）
