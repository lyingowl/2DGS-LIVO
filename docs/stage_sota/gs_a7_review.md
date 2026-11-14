# GS-A7 独立审查（Claude Code Haiku 独审）

审查对象：`plan.md` §19 用户合同、`docs/stage_sota/gs_a7_report.md`、`output/stage_sota/gs_a7/`
审查日期：2026-11-07
审查者约束：未改 `plan.md`、实现、报告与原始数据；未跑 GPU/训练/渲染；未新建全量 hash；未派代理。
本次为前次 `403 insufficient balance` 失败后的重派，独立重算，不采信 Coder 自评结论。

---

## 0. 裁定摘要

| 项 | 独立裁定 |
|---|---|
| 数值可复现（PSNR/SSIM/事件率/守恒/匹配/泄漏） | **采信**——逐项独立复算与报告一致，无一处偏差超过舍入 |
| A7-0 模式与 OFF 兼容 | **采信 PASS**——Arm-2 未 import A7 模块，`filter=null`，运行日志无 P1_clean |
| A7-1 P1_clean 机制（conf/k/核心框/零渲染） | **采信 PASS**，但**逐框全量账本缺失**为合同未满足项（非阻断） |
| A7-2 覆盖/SH1/checkpoint 兼容 | **采信 PASS** |
| A7-2 静态包质量 | **采信 FAIL**（−0.771 dB / strict −0.0279，远出 19.6–20.0 目标）；退化机制归因为并列待检验假设（§5） |
| A7-3 测量修复 | **部分采信**：3 项已知缺陷影响可解释性，需最小修复 |
| A7-4 CPU 测试 | **采信 20/20**，但测试未覆盖真实入口的 `attach_render`，这正是 r3 崩溃点 |
| A7-5 每臂 1 attempt | **不接受 Coder 的"one optimized attempt each"改称**；独立裁定见 §2 |
| A7-5 冻结/重冻结时序 | **时序属实**；冻结证据强度按合同 A7-4 允许的范围成立，如实记录（§2.3） |
| A7-6 服务/时效 | **采信 FAIL 判定** |
| **A7-7 源滤 +0.187 dB** | 数值门（≥0.15–0.20 dB）在**均值**上达到；但合同的"动态残影改善"一支**未获证据、也未被证伪**。故不宜写 PASS/adopted，也不宜写 failure——见 §4 |
| **P1_clean 是否值得进入下一轮** | 可以，作为待验证候选；采纳与否按合同交视觉+定量综合裁定 |

一句话：**Coder 报告的"静态包失败、P1_clean 增量正、Arm-3 不采纳"三句话方向正确。数字经我独立复算全部成立。需要修正的是两处表述而非数字：Arm-3−Arm-2 的 +0.187 dB 在均值口径下确实达到合同数值门，"去残影未获证明"是正确的、但"去残影失败"不被人物区 PSNR 或现有图像支持；三次启动失败重构为"one optimized attempt each → PASS"仍是未经批准的口径改动，应为 DEVIATION。**

---

## 1. 数值独立复算（全部通过）

从 `runs/<arm>/results/<arm_x>/per_image.csv` 直接重算，不经 `a7_summary.json`：

| 指标 | Arm-1 | Arm-2 | Arm-3 | 报告 | 一致 |
|---|---|---|---|---|---|
| fixed-40 全图 PSNR | 17.8653 | 17.2021 | 17.2984 | 17.865/17.202/17.298 | ✓ |
| fixed-40 框外 PSNR | 19.0912 | 18.2971 | 18.4841 | 19.091/18.297/18.484 | ✓ |
| fixed-40 框外 legacy SSIM | 0.61546 | 0.58845 | 0.59747 | 0.6155/0.5884/0.5975 | ✓ |
| fixed-40 框外 strict SSIM | 0.61635 | 0.58940 | 0.59841 | 0.6164/0.5894/0.5984 | ✓ |
| last-98 全图 PSNR | 15.8392 | 15.8479 | 15.9387 | 15.839/15.848/15.939 | ✓ |
| Person-16 框外 PSNR | 19.1428 | 18.3951 | 18.5714 | 19.143/18.395/18.571 | ✓ |

Q_clean 历史底座（A6 `runs/Q_clean/results/q_clean/per_image.csv`）独立复算：fixed-40 全图 17.862165、框外 19.068452、legacy 0.616336、strict 0.617254；last-98 全图 15.829765、框外 18.535203。与 §19 引用的 19.068452 / 17.862165 完全一致；fixed-40 与 last-98 的 image_md5 集合与 A7 三臂**逐字节相同**（40/40、98/98），可同比。

配对差值复算（逐图差值，非均值差）：

| 对比 | 复算 | 报告 |
|---|---|---|
| Arm-2−Q fixed-40 框外 | −0.771335 | −0.7713 |
| Arm-2−Q fixed-40 strict | −0.027853 | −0.02785 |
| Arm-3−Arm-2 fixed-40 框外 | +0.186963 | +0.1870 |
| Arm-3−Arm-2 fixed-40 strict | +0.009005 | +0.0090 |
| Arm-1−Q fixed-40 框外 | +0.022734 | +0.0227 |

胜负计数（24/16、27/13、12/28 等）全部复现。

**服务/守恒复算**（直接 `sqlite3` 与 per-cloud CSV）：

- `optimizer_completed`：Arm-1 4401 行、`distinct(occurrence_id, monotonic_ns)` 4401 → **无重复行**；跨度 158.698575512 s；4401/158.6986 = **27.7318**。Arm-2 4313/158.723683223 = 27.1730；Arm-3 4060/158.717919571 = 25.5800。三臂均逐位复现。
- 分母口径：`unique optimizer_completed / first-to-last span`，**不是** (n−1)/span。合同 A7-3 要求的正是这个定义，通过。
- 点守恒：Arm-1 `sampled − after_filter = 2939754 − 2908375 = 31379 = a7_union_rejected` 之和；Arm-2 2936316 − 2936316 = 0；Arm-3 2786472 − 2757270 = 29202。逐云 `points_rejected` 之和与 `a7_union_rejected`、`a6_union_rejected` 三者严格相等（三臂全查）。
- 队列守恒：5595 收 = 63 invalid + 5532 enqueued；5532 = superseded + taken；pending=inflight=0；reason 计数逐臂闭合到 5532。
- 批级实际新增：`gs_a7_batches.csv` 行数 630/629/599，`added_points` 求和 79853/89117/78723，与报告一致；per-cloud `points_committed` 求和（2894051/2921973/2739153）**确实不等于**实际新增，报告没有混用，正确。
- 匹配：2431/2468 = 98.50%、2430/2468 = 98.46%、2318/2344 = 98.89%，>85% 门槛通过。
- 泄漏时钟：逐云检查 `a5_obs_ready_mono_ns ≤ a5_decision_mono_ns`（2463/2463/2339 条，**0 违反**）、`arrival_mono_ns ≤ decision`（2468/2468/2344，**0 违反**）、`|a5_match_dt| > 0.1` 的条数（32/33/21，全部标记 `dt_fail` 未匹配）。缓存 `split` 仅 train（2420/2405/2408），test 行全部 `skipped_test`；replay uid 集合是训练账本的子集（Arm-1 82、Arm-2/3 193，越界 0）。

**结论：报告第 5–8 节的数字全部可独立复现。这是本轮最扎实的部分。**

---

## 2. 合同口径：Arm-1 三次启动失败 vs "每臂 1 attempt"

### 2.1 Coder 的改称

报告 §1.3 与 §8.5 把预算门写成「`A7-5 three-arm budget / one optimized attempt each` → **PASS**」，理由是失败启动"before any optimizer completion"。

合同原文（§19 A7-5）是：「**每臂仅 1 attempt**；零扫参、零补跑、零离线续训……真实泄漏、接线/生命周期错误或匹配≤85%停后续运行并交实际失败证据，不用新 attempt 覆盖。」

同一份 plan 的 A6-9 给了明确的豁免口径：「**优化前启动失败最多 3 次**，已有优化失败保留原 attempt 不重跑」。A7-5 没有写这句豁免，因此不能自动套用。

### 2.2 我独立核实的失败性质

| Attempt | 证据 | 是否零优化 | 判定 |
|---|---|---|---|
| `attempt_a7_arm1` | 无 `train.log`、无 `loss_log.csv`、无 model CSV；`start_failures.json` rc=1，wall 4.45 s | 是 | 启动期失败 |
| `attempt_a7_arm1_r2` | 同上；`roscore.log` 538 B，ROS env 未 source | 是 | 启动期失败 |
| `attempt_a7_arm1_r3` | `train.log` 6.7 KB，**确实进入训练循环前**：`Gaussians bootstrapped`、`Starting training loop`、`使用标准 Adam` 之后立即 `AttributeError: 'A7SourceFilter' object has no attribute 'attach_render'`（train_slam.py:4557）；`r4/events.sqlite3` 仅 29 条，`optimizer_completed` **0** 条；无 checkpoint、无 `loss_log.csv`；`gs_a5_clouds.csv` 仅 4 行且全为 `snapshot_no_obs` | **是** | 启动期失败（训练循环第 0 步） |

我用 sqlite 逐阶段计数确认：r3 只有 `accept_test/cloud_outcome/cloud_received/cloud_sampled/dequeued/enqueued/odom_received/rgb_received/synced`，**没有任何 `optimizer_*` 阶段**；r4 有 4401 条 `optimizer_completed`。r3 的 4 行 cloud 记录都是 bootstrap 后 0 步产生，`reason` 为 `stop_gate_pre_bound`/`batch_bootstrap`，无参数更新。

**因此事实层面成立：Arm-1 的三次失败都没有产生任何优化步。** 报告在这一点上没有说谎。

### 2.3 冻结与重冻结时序

我核到的时序（UTC）：

| 事件 | 时间 |
|---|---|
| `attempt_a7_arm1` launch | 13:55:08 |
| `attempt_a7_arm1_r2` launch | 13:55:28 |
| `attempt_a7_arm1_r3` launch | 13:55:49，13:55:58 崩溃 |
| `scene/gs_a7_source_filter.py` 写入 `attach_render` | 13:56:20.543 |
| `prepare/source_paths.json` 冻结 | 13:56:22 |
| `attempt_a7_arm1_r4` launch | 13:56:33 |

**时序确实如报告所述：修 → 重冻结 → 才启动 r4。** 冻结清单 501 文件，冻结后我把整棵树与三个优化臂的结束时间比对，`mtime > freeze` 的只有 2 个 `.pyc`（eval 阶段生成），**冻结后无源码改动**，三臂共用同一棵树。这部分采信。

冻结的**证据强度**（如实记录，不作阻断）：

1. `prepare/source_paths.json` 的 `hash_policy` 为 `paths/sizes/modes only; no full SHA-256 manifest`。这正是合同 A7-4 的要求（"不新增全量 hash"），因此**冻结副本没有内容级绑定是合同内的既定选择**，不是执行缺陷。
2. `runtime_source_sha.json` 只覆盖 14 个文件，**不含** `scene/gs_a7_source_filter.py`——恰好在 r3 与 r4 之间被改的那个文件。
3. 该文件在 manifest 里的 mode 记作 `0o644`（501 条中唯一一条可写条目），而冻结脚本 `freeze_paths.py` 会清除写位；磁盘现状是 `0o444`。原因是 `main()` 先 `walk()`（采 mode）后 `freeze()`（改 mode），**manifest 因此记录的是冻结前状态**。`readonly_changes=1` 与实现自洽（说明树此前已被整体冻结过、这次只有 hot-fix 改写过的那 1 个文件复位为可写），但外显的 mode 列会误导读者以为该文件在冻结后仍可写。属记录清晰度问题，非事实错误。
4. 结论：**r4 实际加载的 `gs_a7_source_filter.py` 内容，靠"mtime 早于 launch 且之后无人写"来间接保证**。这在本合同下是**被明确接受的证据强度**；事后补算 sha 无法追溯性地证明当时的冻结内容，且合同禁止非必要 hash，故不补。

**裁定：**
- 事实认定（三次失败零优化步）**采信**。
- 「每臂 1 attempt」→ **不接受改称后判 PASS**。合同没给 A7 豁免，A6-9 的"最多 3 次启动失败"是上一轮的口径，本轮的合同文本更严。
- 正确写法应是：**A7-5 预算门 = 偏离（deviation），不是 PASS**。偏离的性质是良性的（零优化步、修的是可执行性 bug、重冻结时序正确），但它是偏离，需用户追认，而不是由 Coder 单方面改口径。**这一改称本身是本轮最需要纠正的程序问题**，因为它把"需要审批的事实"变成了"自评通过"。
- 另需注意：**同一份冻结源里 `attach_render` 缺失导致 r3 崩溃，说明 A7-4 的 20 项 CPU 测试没有覆盖真实入口的构造链**。`test_gs_a7_contract.py` 直接构造 `A7SourceFilter` 并调用 `filter_points`，从不走 `train_slam.py:4556` 的 `attach_render` 调用点。合同 A7-4 要求"真实接线证明"，这条没有真正做到——这是测试设计缺口，不是运气问题。

---

## 3. 报告已披露、我确认属实的缺陷

以下三项 Coder 主动写在 §9 与 `measurement_caveats`，我逐项核实属实，并独立评估其对验收的影响：

**3.1 runtime `train_admitted` 为 null（三臂全 null）**
`gs_a7_runtime_summary.json` 的 `a7.train_admitted` 三臂均为 `null`。原因在 `train_slam.py:7144/7175` 调用 `camera_provider.a7_summary()`，而 `a7_summary` 定义在 `PointCloudProvider`（`scene/__init__.py:1498`，类起点 1232）。`camera_provider` 是 `CameraProvider`（247 行起），`hasattr` 判假，返回 None。
**影响评估：** 派生账本 `results/train_identities_*.csv` 标注 `derived_from=pair_live+identity_split`，我核到它来自真实 `pair_live.jsonl` 决策流 + 冻结 `identity_split.json`，且与运行期事件严格对上：`accept_train` 事件数 82/193/193 与派生行数完全一致，`accept_test` 236/139/139 与派生账分离。**所以 82/193/193 这个数可用**。但要注意：这是**报告阶段派生**，不是运行期自证；合同 A7-3 要求"train_admitted 记录真实接纳身份数"，运行期字段确实缺失。**判定：可采信的替代证据存在，不算阻断，但合同项未完整满足。**

**3.2 aggregate `kept_points_all` 错数**
`filter.summary.kept_points_all` = 1,600,406（Arm-1）/1,474,529（Arm-3），而逐云求和 = 2,908,375/2,757,270。差 1,307,969/1,282,741。原因是 no-box 直通路径不更新 aggregate（Arm-1 `no_box=1033` 个子云）。
**影响评估：** 报告明确以逐云求和为准，且逐云求和与 `sampled − rejected` 恒等式吻合。**数值本身不构成误导**；但同一 JSON 里两个字段互相矛盾而没有硬错误标记，属于数据契约瑕疵。最小修复：aggregate 在 no-box 路径累加 `kept_points_all += n`，或干脆删掉该 aggregate 字段只留逐云。**非阻断。**

**3.3 全量逐框记录缺失**
`_maybe_dump`（`gs_a7_source_filter.py:543`）只在 `idx <= 3 or idx % 150 == 0` 时落盘，上限 `max_projection_dumps`。实际每臂 8 个 npz，Arm-1 只有 5 个含拒点（合计 168 个拒点）、Arm-3 只有 4 个（109 个拒点）。而实际拒点是 31,379/29,202。
**影响评估：** 采样覆盖率约 **0.5%/0.4% 的拒点**。合同 A7-6 要求"报告阶段取同一非 test 源 RGB，按实际坐标画原蓝框、核心框、绿保留/红拒点"，A7-1 要求输出"逐框 conf/k/z_fg/核心框"。**采样 8 帧不等于逐框台账**。报告在 §9.5 诚实披露为"missing-evidence limitation"。**判定：合同未完整满足，影响"无可见静态误删"这一结论的可外推性（见 §6），非阻断但必须降级表述。**

---

## 4. A7-7 源滤结论：数值门成立，"去残影"一支未获证明（也未被证伪）

数字本身无误且可复现：+0.186963 dB（24/16），strict +0.009005（27/13）。问题不在数字，而在两件事：合同 A7-7 的判据是**两条并列**（框外定量 + 动态残影改善），以及本轮证据只能覆盖第一条。

**4.1 均值达到合同数值门——这应如实承认**

合同写的是"增益 ≥0.15–0.20 dB 并且源 RGB 确认无可见静态误删则采纳 p1_clean"。Arm-3−Arm-2 的**均值** +0.1870 dB 落在 0.15–0.20 区间内，strict SSIM +0.009（CI [+0.002,+0.017]）亦为正。**按均值口径，第一条判据是达到的。** 报告写 "+0.187 dB" 没有夸大。

**4.2 逐图 iid bootstrap 只能作描述性敏感性，不构成新设门**

我做的 20,000 次逐图重采样给出 PSNR 95% CI = [−0.021, +0.418]、P(mean≤0)=0.042。需要明确这个工具的边界：

- fixed-40 的 40 个视角来自同一次在线采集，**视角间强相关**（相邻源时间、共享同一走廊几何与同一条轨迹）。把它们当独立样本重采样，**低估**了方差，所得区间既不能证明"不显著"，也不应被升格为合同的新显著性门。
- 合同没有要求"CI 不含 0"，我上一版把它写成主判据不显著，属于**用自设标准替换合同标准**，应予撤回。
- 结论：**bootstrap 只说明"单 seed、40 视角、3 帧主导的情况下均值不是稳健估计"，属描述性提示，不是 PASS/FAIL 依据。**

**4.3 去掉 3 帧只属敏感性分析，不替换均值验收**

40 帧逐图差值中位数 +0.098；去掉绝对值最大 1/2/3 帧后依次为 +0.125 / +0.073 / **+0.030**（ord 16 单帧 +2.61，其 `sse_bg` 从 1189.47 降到 651.50）。

这说明了什么：**均值的头部集中度很高**。这说明了什么不属于什么：这**不能**用来推翻合同按均值设定的验收——合同写的是"逐图均值增益"，不是中位数、不是 trimmed mean。所以正确用法是**在报告里并列披露中位数与去掉 top-k 后的值，作为"该 +0.19 dB 由少数视角承载"的透明度信息**，而不是据此判 FAIL。

**4.4 人物区 PSNR 下降不能证明去残影失败**

我上一版把 fixed-40 人物区 −0.1155 dB（5 胜 11 负）当作"残影未改善"的证据，**这个推理不成立**，撤回：

- 静态地图（2DGS surfel 地图 + 静态重建假设）**本就不以重建人体为目标**。GT 里的人体是真实存在的动态物体，其像素被计入 `psnr_person`，但地图端没有任何义务去拟合它。
- 因此 `psnr_person` 下降只说明"渲染结果与 GT 人体像素的差异变大"，**既不能推出"人体点被更多地留在地图里"，也不能推出"残影更严重"**。在静态重建协议下，这个指标对"去残影"既非充分也非必要。
- 同理，它也不能反过来证明"人体点已被有效去除"。**这个指标在本轮对残影问题没有判定力，应当只作描述性附带信息。**

**4.5 色斑不等于没有动态污染**

我实际打开并比对了 `contact_fixed_a7.jpg`、`contact_fixed_worst5_a7.jpg`、`contact_person16_a7.jpg` 与逐帧 PNG（`fixed_21/01/23/35`，四臂 + Q_clean）：

- 观察到的事实：四臂在这些帧上都**没有重建出成形的人形**，呈现为大面积色斑/糊块；Arm-3 相对 Arm-2 的差异是色斑形态与强度的摆动，不是"人体消失后背景变干净"。
- 上一版我由此写"没有可供改善的残影"，**这一步过头了**：人体点完全可能以**低不透明度、大尺度、贴合背景色**的形式散布在地图里，渲染出来就是这些色斑本身。也就是说，"没看到成形的鬼影"**不能**排除"存在动态污染"，甚至色斑可能就是污染的一种表现。
- 能成立的表述只有：**观察到色斑/糊块，且现有终端对比未能证明去残影改善**。这一句同时涵盖了"没有正面证据"与"没有反面证据"，是本轮证据实际支撑的强度上限。

**4.6 源 RGB 证据支持什么**

16 张投影里，被使用的、高置信框内，红点（拒点）确实落在人体上（uid 69/226/181/115），绿点覆盖柜子、地面、背景。这一点成立，且合同 A7-1/A7-6 的机制要求得到满足。但它同样只是**源端证据**：证明"这些点被拒了"，不自动等于"终点渲染的残影减少了"——源端与终点之间隔着 extend、densify、prune、优化与多视角融合。合同本身也警示过"人框大光度差不能单独作 ghost 或不拟合真值"。

**4.7 正确定性**

应写为：**"Arm-3−Arm-2 框外 PSNR 均值 +0.187 dB（合同 0.15–0.20 门内）、strict +0.009；中位数 +0.098、增量头部集中于 3 帧（敏感性信息，不替换均值验收）。源 RGB 采样显示拒点落在人身上、零源渲染。合同的'动态残影改善'一支未获证明——既有图像显示色斑/糊块，但静态重建协议下人物区 PSNR 与终端视觉均不具备判定残影的能力，故该项为'无证据'而非'已失败'。P1_clean 作为候选保留，是否采纳交视觉+定量综合裁定。"**

这与合同 A7-7 的中性通道一致：「近中性 ±0.05 dB 且视觉去残影有效、零源渲染，也交视觉+定量综合裁定」——本轮不落在这条通道里（均值 +0.19），也未构成完整采纳（残影一支空）。

---

## 5. 静态包：采信 FAIL，机制归因保持为待检验假设

Arm-2−Q_clean fixed-40 框外 **−0.771 dB**、strict **−0.0279**、全图 −0.660 dB；Person-16 框外 −0.684 dB、strict −0.0216。中位数 −0.771（与均值接近），12/28 胜负，95% CI 显然远离 0。**FAIL 成立，采信。**

我额外做了 Coder 没做的分解。**这些只是描述性观察，用于提出下一轮可证伪的假设；它们不能排除 SH 解释，也不能确证预算分配/回放时序。**

- **退化与源时间同向。** 按 fixed-40 的 `source_progress_sec` 分四段，Arm-2−Q_clean 框外 PSNR：0–35 s −1.963、35–70 s −0.535、70–105 s −0.120、105–140 s −0.436；相关 r = +0.380。Arm-3 同形态（−1.595/−0.167/−0.278/−0.295，r = +0.350）。
- **为什么不能据此外推为"SH 无关"：** 静态包同时改了准入（1.43 s→0.50 s）、回放容量（K32→K64）与 active SH（3→1），三者在同一 run 内**完全混杂**。SH 阶数同样可能产生"前段欠拟合更重"的形态——早期视角本就更依赖视角相关项。**时间相关与 SH 解释并不互斥，本轮设计（单臂组合、单 seed）没有任何手段分离它们。**
- **last-98 的分组结果是混杂的、不是选择效应证明。** 把 last-98 按是否真进了训练拆开：Arm-2 在训练过的 16 帧上 +1.0776 dB、在未训练 82 帧上 **+0.2259 dB**；Arm-3 为 +1.1980 / **+0.2833**。

  关键点：**未训练的 82 帧同样明显提升**（+0.23/+0.28 dB，远大于 fixed-40 的 −0.77）。这既说明增益**不止**来自记忆近端视角，也说明它**不是**"全部选择效应"。同时，这 82 帧与 fixed-40 处在同一源时间段（105–140 s 的 last-98 段），却在指标上反向——即**同一时间段、同一批近端视角，训练覆盖与否给出了相反结论**。这与"纯时序预算分配"解释不符，同样与"纯 SH 阶数"解释不符。**本轮无法判定，只能留作假设。**
- **可信的一条：** 覆盖 82→193 是真实的（`accept_train` 事件数与派生账逐一对上），但它不等于更优覆盖。Arm-2 集合与 Arm-1 交集仅 31；Arm-2 与 Arm-3 集合**完全相同**（193 个 md5 逐一相同），故 Arm-3−Arm-2 是干净单变量对比。

**这一节对下一轮的价值：给出两个并列、可互相区分的假设，而不是一个已确立的机制。**
- H-a（预算/回放时序）：2 Hz 准入把优化预算压向早期帧、K64 稀释近期回放 → 预测"仅改准入、不动 SH 与 K"即可复现前段大退化。
- H-b（SH1 欠拟合视角相关外观）：早期视角对视角相关项依赖更强 → 预测"仅把 SH 从 1 提到 2、准入与回放不动"即可回收相当部分的 −1.96 dB。
- 两者可用**各自单变量的两个臂**区分——但这需要新审批，本轮不做，也不把任一假设写成结论。

---

## 6. 源 RGB 投影证据的实际质量

16 张投影我逐张打开（`results/figures/source_filter_projections/*.jpg`）。观察：

| 帧 | 事实 |
|---|---|
| Arm-1 uid 69 | 蓝框在人体上，红点在人体躯干/腿部，绿点在柜子、地面、背景。**支持**"拒点落在人身上" |
| Arm-1 uid 226 | 红点集中在窄竖条上（人体），绿点遍布背景。**支持** |
| Arm-3 uid 181 | 两人，红点分布在两人躯干。**支持** |
| Arm-3 uid 115 | 红点在画面左缘被裁切的人身上，k=12 恰好等于阈值。**边界样本** |

**两类不同的漏滤，必须分开计：**

- **无检测框（检测器未输出）**：`arm_3_uid205` 画面中央有一名清晰可见的人，`boxes_json` 为空、`boxes_seen=0`、`union_rejected=0`，该人 105 个 inside 点全部保留。这是**检测环节**的漏检，P1_clean 逻辑上无从触发——合同 A7-1 明确"无匹配/无框保留并计桶"，该行为符合合同，不进 `boxes_skipped_*` 任何一桶。
- **有框但置信度低而跳过**：Arm-1 uid 15/48/272、Arm-3 uid 17/309，框存在但 conf<0.55，被 `boxes_skipped_low_conf` 计数（Arm-1 618、Arm-3 553）。这是**过滤环节**的主动放弃，行为同样符合 A7-1。

两者后果相同（该帧的人体点未被拒）、归因不同（检测漏检 vs 阈值跳过）。报告把两者混在"skipped examples"一栏里，建议分开陈述；本轮数据无法给出"低置信框中有多少是真人"的分布，因此**这两类漏滤各自的实际比例都未测得**。

补充两点：
- `arm_3_uid115` 的框 `[0.0, 0.18, 36.5, 233.4]` 宽度 36.5 px，核心框仅剩 29.2 px，k=12 刚好过线。阈值 k≥12 由用户冻结，**但这类"刚好 12 点"的判定对 0.35 m 深度带的敏感性未知**，本轮无证据。
- 全库检测置信度分布：2384 个框，**conf<0.55 占 31.1%**（median 0.729，min 0.250）。Arm-1 跳过 618/1936 = 31.9%，Arm-3 跳过 553/1758 = 31.5%——**跳过比例与全库低置信比例一致，阈值行为符合设计**。但这同时意味着约 31% 的框被整体放弃，其漏滤风险本轮**没有采样覆盖到**。

**结论：源 RGB 证据支持"被使用的、高置信框内，拒点落在人身上"。它不支持"静态零误删"，也不支持"低置信或无框的真人被正确处理"。** 这个边界报告基本写对了（§6.3 末段）。

---

## 7. SH cap 与现有 eval 兼容：采信

- `GaussianModel.__init__` 设 `max_active_sh_degree = int(sh_degree)`（默认 3），`oneupSHdegree` 用 `cap = min(max_sh_degree, max_active_sh_degree)`，并在 `active_sh_degree < cap` 时才 +1。`max_sh_degree`、`_features_rest` 形状 `(N,15,3)` 未动。
- `train_slam.py:3701-3707` 从 CLI 读 `max_active_sh_degree`，夹到 `min(..., max_sh_degree)`。
- `renderer`（`gaussian_renderer/__init__.py:142/196`）确实把 `pc.active_sh_degree` 传给 rasterizer，并用它做 `eval_sh`；`restore` 恢复 `active_sh_degree` 时不重置，`training_setup` 也不覆盖它。
- `checkpoint_compat.json`：三臂 checkpoint 均 `(N,15,3)` 恢复，active SH 3/1/1。运行期 summary 记录 `active_sh_degree` 3/1/1，train.log 有 `active SH cap=3` / `cap=1` 的启动行。
- `_sh_degree_step` 每 1000 iter 提升一次，172 s 内最多到 1 → Arm-2/3 停在 1，符合预期。

**采信：SH1 真实生效、恢复了 eval 兼容、张量形状不变。** 唯一提示：`load_ply` 路径（`gaussian_model.py:824`）仍是 `active_sh_degree = self.max_sh_degree`，不走 cap——本轮评测用 `.pth` 不走 PLY，无影响，但若将来用 PLY 导出评测，SH cap 会被绕过。属于记录项，不是本轮缺陷。

---

## 8. 其他确认项

**A7-0 OFF 兼容（PASS）**
`gs_a7_filter_mode` 解析：未指定时旧布尔 `--gs_a6_source_filter` 映射 `p1p2`，显式模式优先，非法值 `SystemExit`。Arm-2 的 `gs_a7_loaded_paths.json` **不含** `scene.gs_a7_source_filter`（57 模块 vs Arm-1/3 的 58），`summary.a7.filter = null`、`filter_enabled=false`、`filter_mode=off`，train.log 无 P1_clean 行。**off 确实零构造零渲染。**
Arm-2 vs Arm-3 命令 diff：我用 token 级 `SequenceMatcher` 独立比对 `actual_commands.txt`，**唯一差异是 `--gs_a7_filter_mode off` → `p1_clean`**，其余逐 token 相同。合同 A7-5 的"唯一差异"要求通过。

**A7-1 机制（PASS，附证据缺口）**
- low-conf 618/553（比例 31.9%/31.5%，与全库 31.1% 吻合）、sparse 332/286、core points 63,983/59,878、拒点 31,379/29,202、`render_calls=0`、`alpha_queried=false`、`alpha_low_p1_rejected=null`（未伪造）。
- `used-box conf` 范围 0.5577–0.9378 / 0.5511–0.9378，**最小值确实 ≥0.55**，规则生效。
- 重叠框 union 唯一计数：`p1_only == p1_rejected == union_rejected` 且 `p2_*=0`，结构上等价于 union，CPU `overlap_union_unique` 另证。
- bootstrap 实际 P1 拒点 = 0：我确认 Arm-1/3 各 2 个 bootstrap 行都是 `snapshot_no_obs`（尚无观测），报告如实写"CPU fixture 证明规则，不是实际拒点"。
- 逐框全量账本缺失（见 §3.3）。

**A7-3 测量修复（部分通过）**
七项中四项完全达标（per-cloud A6/A7 键映射非空 2339/2223 行；批级只计一次；有效率定义；kept 双口径非空），三项带缺陷（`train_admitted` null、aggregate kept 错数、逐框全量缺失）。报告标"PASS (with caveats)"，措辞可以说得过去，但严格按合同文本应为"**部分满足**"。

**A7-4 CPU 测试（20/20 PASS，但覆盖有洞）**
20 项名称与合同 A7-4 的必测项一一对应，全部 PASS。缺口：**测试未走 `train_slam.py` 的真实构造入口**，因此 `attach_render` 缺失直到 r3 才暴露。合同要求"真实接线证明"，这一条没有被真正验证。

**A7-6 服务/时效**
- 有效事件率 27.73/27.17/25.58 vs 目标 28–30 → FAIL（采信）。
- N 200–240k：Arm-1 305,344 FAIL、Arm-2 247,601 FAIL（略超）、Arm-3 232,847 PASS。报告标 PARTIAL，**采信**。
- final lag <0.5 s：0.523/0.624/0.493 → Arm-3 PASS，Arm-1/2 FAIL。报告标 PARTIAL，采信。
- 全程 ≤0.2 s：最高 0.695/0.624/0.624，bin 占比 1.43%/2.86%/3.57% → FAIL（采信）。
- 报告明确写"不为追门调参"，与合同一致，无扫参痕迹（三臂参数逐项相同，命令 diff 只剩一个开关）。

---

## 9. 阻断与最小修复

### 9.1 阻断（不修复不得进入下一轮采纳）

**B1. A7-5 预算门的口径必须由用户裁定，不能以 Coder 改称的"one optimized attempt each"判 PASS。**
- 事实：三次失败零优化步，符合 A6-9 的"优化前启动失败最多 3 次"。
- 但 A7-5 合同文本是"每臂仅 1 attempt"，无该豁免。
- 最小修复：报告 §8.5 该行改为 **`A7-5 budget / attempt count: DEVIATION (3 pre-training start failures on Arm-1; no optimizer step in any failed launch; source refrozen before r4) — pending user ratification`**，并保留 `start_failures.json` 与 r3 traceback 作为附件证据。**不重跑、不改口径为 PASS。**

**B2. `A7-7 source filter = INCREMENTAL PASS` 的措辞需修正。**
- 依据：均值 +0.187 dB 虽在合同 0.15–0.20 数值门内，但中位数仅 +0.098、增量集中于 3/40 帧；合同并列的"动态残影改善"一支**未获证据**。同时也不应反向写成"去残影失败"——静态重建协议下人物区 PSNR 与终端视觉都不具备判定残影的能力。
- 最小修复：改为 `NUMERIC GATE MET on mean (+0.187 dB, strict +0.009); median +0.098; ghost-removal branch NOT ESTABLISHED (not refuted); zero source render; source-RGB rejects are person-local in sampled high-conf boxes`。允许保留"candidate filter"，删除任何暗示本轮已确认去残影的措辞，也删除任何断言去残影已失败的措辞。

### 9.2 非阻断但应修（下一轮开工前，CPU 级即可）

**M1. aggregate `kept_points_all`**：no-box 直通路径累加，或删除该聚合字段，只保留逐云。
**M2. `train_admitted` 运行时字段**：把 `a7_summary` 的调用对象从 `camera_provider` 改为持有 `_a7_train_rows` 的 provider（`PointCloudProvider`），或把 `_a7_train_rows` 迁到 `CameraProvider`。修完重跑 CPU 契约即可，不需 GPU。
**M3. 逐框台账**：`_maybe_dump` 的上限与抽样策略改为可选"全量 CSV（不含图像）"，避免 0.5% 采样被当作全量证据。合同允许"不存 RGB/GPU 图"，纯数值 CSV 成本可控。
**M4. A7-4 测试补真实入口**：新增一项"用真实 `train_slam.py` 构造路径跑 `attach_render` 调用点"的 CPU 测试，防止 r3 类崩溃再次漏检。

（此前版本曾建议为 hot-fix 文件补算 sha256。**该建议撤回**：事后补算无法证明历史冻结时的内容，且合同 A7-4 明确"不新增全量 hash"，本轮也无内容完整性需求。冻结的实际缺口见 §2.3，按现状如实记录即可，不做非必要 hash。）

### 9.3 不构成阻断的观察

- `conf_min` 字段写的是阈值 0.55 而非观测最小值（`conf_used_min` 才是观测值），`measurement_caveats` 已披露，字段名易误读，建议改名。
- `per-cloud committed` 标记在 tiny/bootstrap 行噪声较大，报告已指示改用 reason 计数，正确。
- `load_ply` 绕过 SH cap（见 §7），记录项。

---

## 10. 对下一轮的可采信输入

在**不重审已过旧阶段**的前提下，本轮能给下一轮的东西是：

1. **可用的数字底座**：Q_clean 19.068452 dB / 28.034768 事件/s，三臂全部数值可复现，评测身份集合逐字节一致。下一轮可直接复用 Q_clean 作历史对照。
2. **P1_clean 机制是活的**：低置信跳过比例与全库分布吻合（31.5% vs 31.1%）、k≥12 生效、零渲染、高置信框内拒点落人。作为"低成本的源滤候选"继续存在的理由成立。**其终点收益（去残影）本轮未获证明也未获证伪，需要新的判据。**
3. **静态包失败成立，但机制归因未定**（§5）：Arm-2−Q 早期视角退化大、晚期小；last-98 未训练的 82 帧同样 +0.23/+0.28 dB。**H-a（预算/回放时序）与 H-b（SH1 欠拟合）并列且未被区分**，下一轮若要重试静态包，应用各自单变量的两个臂去分辨，而不是先入为主调 SH 阶数。
4. **人物区/终端图像当前不具备判残影能力**：四臂都没有重建出成形人形（我在 fixed_01/21/23/35 直接看过），但静态地图本就不以重建人体为目标，色斑**可能**就是低不透明度人体点的一种表现。**下一轮若继续源滤方向，需要一个真正能分离"人体点是否污染背景"的判据**，人物区 PSNR 不行，框外 PSNR 也不行（它对本干预的头部集中度很高）。
5. **验收口径**：本轮 +0.187 dB 说明"逐图均值"这一口径对头部集中度很敏感。建议下一轮**在合同里预先写明并列披露项**（均值、中位数、去掉 top-k 的敏感性值），而不是事后用其中任一个替换另一个。逐图 iid bootstrap 因视角相关不适合作为显著性门。

---

## 11. 附：本次审查实际执行的操作

- 读：`plan.md` §19、`docs/stage_sota/gs_a7_report.md`、`output/stage_sota/gs_a7/` 下 `PROGRESS.md`、`prepare/*.json|*.py|*.log`、`results/*.json`、`results/train_identities_*.csv`、三臂 `runs/*/attempts/*/{guard,run_result,train.log,actual_commands,r4/events.sqlite3}`、`model/*.csv`。
- 复算：per-image CSV 聚合与配对差值；`sqlite3` 事件计数/去重/跨度；per-cloud 守恒恒等式；队列守恒；匹配分母；逐云时钟不等式；逐图重采样 20,000 次（`random.seed(0)`，**仅作描述性敏感性**）。
- 实看图像：`contact_fixed_a7.jpg`、`contact_person16_a7.jpg`、`contact_fixed_worst5_a7.jpg`、16 张 source-RGB 投影、`fixed_21` / `last_00352` 的 render/gt（三臂 + Q_clean 对照）。
- 比对：`actual_commands.txt` token 级 diff（Arm-2 vs Arm-3）、`source_paths.json` 与磁盘 size/mode/mtime、冻结后全树 mtime 扫描。
- 未做：任何 GPU、训练、渲染重跑；任何新 hash；任何 `plan.md`/实现/报告/原始数据写入。

---

**独立裁定：**
1. **数值层采信，报告的数字基本可信。**
2. **A7-5 预算门是偏离不是 PASS，需用户裁定；Coder 的单方面改称不予采信。**
3. **A7-7 源滤：均值 +0.187 dB 达到合同数值门；"动态残影改善"一支未获证明（也未获证伪）。措辞需改，不宜写 PASS，也不宜写 failure。P1_clean 作为候选保留。**
4. **A7-7 静态包 FAIL 采信；退化的机制归因（时序 vs SH）保持为并列待检验假设，本轮不判定。**
5. **三项测量缺陷（train_admitted null、kept aggregate、逐框全量）属实，均非阻断，需 CPU 级最小修复。**
6. **冻结证据强度按合同已披露的范围如实记录；不做事后补 hash。**

---

## 12. 本文修订记录（2026-11-07，Planner 反馈后）

只改推理与措辞，未新增分析、未重算、未补证据：

1. **人物区 PSNR 不再作为"去残影失败"证据。** 静态地图不追求重建人，该指标对残影问题无判定力（§4.4）。"无成形人形"也不再推出"无动态污染"——色斑可能正是低不透明度人体点的表现（§4.5）。结论收敛为"色斑可见，但现有对比未证明去残影改善"。
2. **逐图 iid bootstrap 降为描述性敏感性。** 40 视角强相关、低估方差，不作为合同新设显著性门；"CI 跨零即不显著"的表述撤回（§4.2）。去掉 top-3 的 trimmed 值保留为披露项，不替换合同按均值设定的验收（§4.3）。合同数值门本身承认达到（§4.1）。
3. **静态包机制归因改为并列待检验假设。** 时间相关不能排除 SH；last-98 未训练 82 帧同为 +0.23/+0.28 dB，故不能称"全部选择效应"，也不能称"无提升"；H-a/H-b 并列未区分（§5）。
4. **uid 205（无检测框）与低置信跳过分开陈述**，两者归因不同、合同行为均合规（§6）。
5. **撤回"事后补算 sha256"建议。** 无法补证历史冻结，合同亦禁止非必要 hash；冻结证据强度按现状如实记录（§2.3、§9.2）。
