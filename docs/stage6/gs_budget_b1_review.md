# GS-B1 独立审查（2026-11-02，只读 CPU）

**范围与裁定。** 仅审 plan.md §12.8.50；未重审 GS-Q6-D 或此前阶段。读取当前节、`review.md` 背景、`docs/stage6/gs_budget_b1_report.md`、`output/s6/gs_budget_b1/` 的 README/provenance/当前 patch 及必要产物。未做 CUDA 可用性查询、未初始化 GPU、未训练/渲染/ROS/bag；未使用 `torch.load`。当前 HEAD `ffda461d…`，初版 `task.diff`=`task.patch` `37a77910…`，初版 `SHA256SUMS.txt` **361/361 OK**；baseline + 生产 hunks 复现 `scene/__init__.py` `bb3bb8b7…`、`train_slam.py` `5b0c7e7c…`、新文件 `scene/train_rate_limit.py` `ef389e4f…`，与运行时副本逐字节一致。**裁定：实现与关键读数通过（有限定）；结论/口径已同轮修正并关闭；质量方向有支持但本配置不宜直接推广；不新增实验、不补跑。** CPU 复算证据见 [`recompute_b1.json`](gs_budget_b1_review_evidence/recompute_b1.json)。

**同轮返修关闭（2026-11-02，定点核对）。** Coder 已修本审查 §4 七项与 §5 的 `invalid_last_accept` 说明；§5 的 CPU-check helper/static 限定保留为无碍残余（`analysis/cpu_check.json.limitations` 已记录）。当前 `task.diff`=`task.patch` `65aeac763a1e…`、报告 `ad5886e0…1036dbc`、`SHA256SUMS` `cbbd532e…cde65`（**368/368 OK**）、`provenance` `a0bb59ca…08c49`。逐项核对：① §5.1/§5.2 已加配对 Δ 列说明；② 分层/摘要已写 **accepted train（3/98，不含 test）**；③ §4/§6/§7 已改为 GS 吞吐下降、地图点数/规模增加、实际接纳集合变化，并声明未测 ATE/前端 p95/与 GT 对齐的地图覆盖；④ 已改为单接点配置的观测总效果+中介，不再写“不能归因于单一限频参数/不是干净的单一变量”；⑤ §3.2/§5.2/§7 已补末段 19 帧 mean 10.58、median 10、0/19≥20（末帧 5–6）及尾段截断混杂，结论为质量方向有支持但不均匀、本配置不直接推广、停止不调低 rate；⑥ §6 已明确失败调用完成 40 次 fixed-40 前向、成功重渲染 40+98=138 张、是入口 `uid` 修复/重复前向、非在线重试、非整个 GPU 只跑一次；⑦ §3.1/README/STATUS 已补 236 全在冻结 test 域、丢失 14/新增 173（170 旧 low_motion、3 not seen）、split 未改、无 eval 训练泄漏；§1.1 已加 `invalid_last_accept` 不可达说明。旧 354 个 raw 条目在 legacy/current SHA 中 **0 changed / 0 missing**；生产源码、运行时快照、attempt/endpoint_eval 原始 CSV/PNG/checkpoint/log 未变（在线 attempt 仍 1，endpoint_eval 仍 1 失败 + 1 成功）。旧版文档/哈希在 `legacy_v1_20261102/`；报告未嵌入当前 patch/report/SHA/provenance hash，无自引用。**无阻断残余，收口；不追加文档往返。**

**限定残余（不影响关闭）：** §7 以“质量方向有支持/整体质量改善”表达整体预算方向，未逐字写“预算方向有支持”，语义等价；§1.2 未重复 CPU 检查的“helper/static/no ROS”限定（`analysis/cpu_check.json.limitations` 已记录）；报告 §7 末尾“停止等待独立审查”与 STATUS 顶部“待独立审查”为本审查关闭前的状态标签，属滞后，不影响哈希、读数或关闭。

## 1. 实现与证据链

- 生产 diff 只新增 `--train_accept_min_interval_sec`（默认 `0.0`）和 `CameraProvider` 内一个 train 接点。门控位于原 identity split、pose/outlier、low-motion 之后，且只在 `not is_test_frame` 时调用；读取 `kf['header_ts']`（RGB 源时间），不回退 host time；只有 `_append_accepted_camera` 返回后才推进 `_last_train_accept_source_ts`。test、原规则拒绝、无效/逆序源时间都不推进限频水位。拒绝走既有 `policy_reject` + `rate_limit_cause`，未新增账本 schema/事件类型。身份键仍是 `image_md5 + source_time`，run-local uid 不参与跨 run 关联。未发现实质实现缺陷。
- 实际 argv/cfg 与 S4 `ctl_s0` 对比：train 仅多 `--train_accept_min_interval_sec 1.4285714286`；publisher 仅多启动超时参数；cfg 的语义差异只有该 interval。其余路径/run-id 差异和 `tmr_provider_priority_without_r4=False` 的默认序列化不构成有效配置改动；loss/window/priority/densify/merge/reset/LiDAR 等实际值未变。未还原工作区既有的 dirty 旧改动。
- 在线 attempt 只有 1 个（`attempt_20261102T031158Z`，publisher/train rc=0，handshake 11,190/11,190），无在线重试；`run_result.no_retry=false` 是结果字段，不是发生重试的证据，attempt/进程组只有 1 组。终点评测第一次在 fixed-40 渲染后、train 渲染前因 `_camera_from_entry` 缺 `uid` 报 `KeyError`，失败日志保留；失败 traceback 位于 fixed-40 循环之后、失败目录无 `per_image.csv`，据此是 **40 次 fixed-40 前向**完成后失败。修正入口后重跑完成 138 张（40+98）。因此是“1 次在线训练、GPU 前向多于 1 轮”，不是整个 GPU 只跑一次。修复未重训、未按画质补跑，也没有新增 attempt 守卫。
- CPU 检查覆盖默认 0、精确边界/边内、test/原 policy reject 不消耗、无效/逆序源时间、静态接点顺序和固定 manifest hash，足够支撑本接点，不需要另造框架。`train_accept_rate_decision` 还有一条 `invalid_last_accept` 分支，正常状态不可达，报告 §1.1 的原因枚举未列出；属非阻断说明项。

## 2. 关键读数（独立 CPU 复算）

- **接纳/拒绝**：accept_train **82**、accept_test **236**、rate_limit **811**（全部 `too_soon`）、low_motion **1,611**、optimizer_completed **2,073**。82 个接纳 train 的源时间间隔 n=81，min **1.428695 s**、p10 1.4798、median 1.6022、mean 1.7053、max 2.8919，**0 次低于 1.4285714286 s**。
- **服务**：W **154.602685466 s**，W 内唯一有效完成 **1,996**，有效 iter/s **12.9105**（S4 14.6805）；总有效完成 **2,073**；首更≤1 s **77/79=97.47%**（S4 374/376）。W 的定义与 S4 相同，`window_complete=False`/右侧截断也与 S4 一致，不是本轮新口径。
- **每帧有效更新**：n=82，min 5、p10 9.1、median **23**、mean **25.28**、≥20 **53/82（64.6%）**；S4 为 3/4/5.5/5.94/0-394。总体均值不能代表末段：105–140 s 的 **19** 个接纳 train 为 mean **10.58**、median **10**、min 5、max 16、**0/19 ≥20**；越接近运行结束越低（末两帧 6、5）。这 19 帧中只有 **3** 帧在冻结旧 98 内，另外 **16** 帧是本轮新接纳、不在旧 98；不能只挑旧 98 的 accepted 3 帧来说质量。总体 25.28 也不能宣称“每帧都到 20”。
- **质量**：fixed-40 n=40，PSNR mean **16.506** vs Q4 **14.592**，Δ **+1.913**，改善/下降 **29/11**；last-train n=98，**16.199 vs 15.222**，Δ **+0.977**，**67/31**；分段 Δ **+3.912 / +1.942 / −1.219 dB**（105–115/115–125/125–140）。但 fixed-40 的配对 Δ p10/min 仍为负（−0.821/−3.172），last-train 也有 31 张下降；改善是均值/多数而非全面。逐图配对 Δ 的 median/p10/min/max 与 `summary.json` 一致；报告第三列是 **Δ 分布的统计量**，不是左右两列同名分位数的差（见 §4 第 1 条）。125–140 s 的下降与末端更新截断、该段多为未接纳帧混杂，不能读成“每帧更新多导致质量下降”。
- **公式声明**：只读核对 `utils/rgb_metrics.metric_record` 与 Q4 脚本——SSE 为 float64 的逐像素逐通道平方和，`n_elements=3HW`，MSE=SSE/n，PSNR=`-10log10(max(MSE,1e-12))`，SSIM 用项目 `project_ssim`（11×11）；B1 与 Q4 均对 render/GT clamp [0,1]，fixed manifest 内参与 P1 一致。未做 GPU 像素复现。
- **冻结身份**：fixed-40 **40**、last-train **98**（98 个唯一 md5/uid，全部 `105≤source_progress_sec<140`），逐 ordinal 的 fixed-40 md5/路径、以及 last-train 的 Q4 md5/w2c/内参均与冻结源一致，0 个 mismatch；`per_image.csv` 的 Q4 基线数值与 `per_camera.csv` 0 个 mismatch。fixed-40 用原 fixed-40 manifest（逐 ordinal 与 Q4 eval 0 mismatch），last-train 用 Q4 `camera_manifest`；GT/pose 与冻结 Q4 一致，不是本轮重选。
- **fixed-40 与训练泄漏**：fixed-40 40 张全部在冻结 test 域；本轮 25 张 accepted test、15 张 low_motion（S4 为 12/28），**0 张 accepted train**。身份集合未变，变的只是本轮实际接纳状态；没有 eval 图进入训练。test 接纳 236 全部在冻结 test 域；identity split sha256 `8b1e0ed6…` 与 S4 `r3_manifest` 同值。相对 S4 丢失 14 个旧 test 身份（B1 全为 low_motion），新增 173 个（其中 170 个在 S4 为 low_motion，3 个 not seen）。因此 test 236 vs 77 是 **motion-anchor 中介/实际接纳集合变化**，不是 split 被改写，也不是训练 eval 泄漏或计数 bug。

## 3. 机制与结论口径

- 本轮是**单接点配置对照**（生产参数只改 interval），也是单袋一次的观测总效果。rate-limited train reject 不推进 `_prev_cam_center`，导致后续 low_motion/test 接纳变化，并进一步改变点数/地图规模；这些是同一干预的**中介效应**，不是另外改动的参数。不能把质量收益单独归因于“每帧更新预算”这一条机制；但也不应说“没有单变量配置对照”或“另有参数被偷偷改动”。
- 线上服务只测了 **GS 有效吞吐**。`accept_test 236 vs 77` 是接纳集合变化，`144,202 vs 68,476 GS` 是地图点数/规模；二者都不是 ATE、前端 p95 或与 GT 对齐的地图覆盖实测。未测前端，不能写“前端服务下降”；未测覆盖，不能写“地图覆盖下降”。
- 结论应分开写：**实现生效**（811 rate_limit、0 间隔违规、每帧更新中位 5.5→23）；**质量方向有支持但不均匀**（fixed-40 与 last-train 整体改善，125–140 s 尾段下降）；**代价存在**（GS 吞吐 −12.1%，点数 144,202 vs 68,476，接纳集合变化）。整体预算方向有支持，但**本配置不宜直接推广**；先停止，不调低 rate。下一轮计划由 Planner 制定，本审查不加新实验或未来任务要求。

## 4. 同轮修正的文档项（已关闭，不重跑）

1. **配对差列**：在 §5.1/§5.2 表下加一句——“GS-B1/Q4 两列分别是各自逐图分布的统计量；第三列是逐图配对 Δ 的同名统计量（mean/median/p10/min/max），不是左右两列同名分位数相减。”当前数值复算一致，不需重算全部图像。
2. **accepted 层标签**：98 帧分层中的 accepted=3 经 pair_live `reason` 核对全部为 `accepted/train`，不含 test；把该层写为“accepted train（3/98，不含 test）”，避免与全量 test 236 混淆。`summary.json` 的 `decision_counts.accepted` 同义注明。
3. **服务/覆盖口径**：把 §7 的“覆盖/前端服务下降”改为“GS 有效 iter/s 下降；地图点数/规模增加；本轮实际接纳集合变化”，并明确未测 ATE、前端 p95、与 GT 对齐的地图覆盖。README/STATUS 同步改。不能保留“前端服务下降”或“地图覆盖下降”的措辞。
4. **单接点/中介措辞**：把 §4 的“不能归因于单一限频参数”和 §5/§7（以及 README/STATUS 的对应句）的“不是干净的单一变量质量因果”改为“单接点配置对照的观测总效果；每帧更新、地图规模、test/low-motion 接纳是中介，不是另外改动的参数；不能把质量收益单独归因于每帧更新预算这一条机制”。不要写成“没有单变量对照”。
5. **末段预算与总括**：补 105–140 s 的 19 个接纳 train：mean 10.58、median 10、0/19 ≥20（末帧 5–6），总体 mean 25.28 不代表末段；说明 125–140 s 的 −1.219 dB 与末端更新截断/未接纳帧混杂，不能解释为“更新多导致变差”。同时把结论落成“fixed-40 与 last-train 整体改善，尾部下降；整体预算方向有支持，但本配置不宜直接推广；停止，不调低 rate”。
6. **终点评测重跑**：明确失败调用已完成 fixed-40 的 40 次前向，成功调用重渲染 40+98=138 张；这是评测入口 `uid` 修复/重复前向，不是在线重试，也不是“整个 GPU 只跑一次”。未重训、未按画质补跑，不新增 attempt 守卫。
7. **test 计数证据**：补一句 236 个 accepted test 全部在冻结 test 域；相对 S4 丢失 14 个旧 test 身份（B1 全为 low_motion），新增 173 个（170 个在 S4 为 low_motion，3 个 not seen）；split 未改、无 eval 图训练泄漏。把“test 236 vs 77”定性为 motion-anchor 中介，而不是 split 改变或 bug。

## 5. 非阻断残余（记录，不追加往返）

- `invalid_last_accept` 原因初版报告 §1.1 未枚举；正常状态不可达，本轮未触发。返修已在 §1.1 补“不可达/未触发”，不需补测试。
- CPU 检查里的“test/原 policy reject 不消耗”是 helper/静态调用检查，不是 live provider 集成；live 证据是 811 次 rate_limit、0 间隔违规。`analysis/cpu_check.json.limitations` 已记录“pure helper + static integration checks; no ROS/CUDA run”；报告 §1.2 未逐字重复该限定，属无碍残余，不要求扩框架。
- 未发现需要重跑或修源码的实质缺陷；上述均为报告/README/STATUS 的口径与标签修正。已核对这些文字及相应哈希并关闭，不重复全套审查。
