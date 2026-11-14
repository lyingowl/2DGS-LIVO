# GS-A6 独立审查（数值 / OFF 基准等价 / 泄漏 / 分母 / 视觉）

日期：2026-11-06
合同：`plan.md` §18（A6-0 … A6-10）
被审对象：`docs/stage_sota/gs_a6_report.md`（含 Coder 勘误后的 `output/stage_sota/gs_a6/results/review_corrected_summary.json`）
审查者：Claude（未参与 A6 设计、实现、执行）
权限：仅写本文件与 `output/stage_sota/gs_a6/review/clarification_evidence/`；未改代码 / plan / Coder 报告 / 旧数据，未派代理，无 GPU / 新训练 / 在线 / 渲染 / hash。

---

## 0. 结论摘要

| 项 | 判定 |
|---|---|
| 数值（指标/吞吐/延迟/点数） | **通过**（全部可复现；2 处口径标注问题，见 §3） |
| OFF 基准等价（Q_clean 真的是"仅关源滤"的 A5 底座） | **通过** |
| 泄漏（test/fixed-40 是否进入训练） | **通过，未检出泄漏**；报告与审计的"分层身份待定位"结论**过重**，见 §4 |
| 分母（守恒/唯一归宿/拒点分母） | **通过（含 1 项真实缺证）**：逐云 P1/P2 分列缺失，已如实登记 |
| 视觉（接触表 + 源滤投影实看） | **部分通过**：F 静态细节退化可见（ON 整体）；投影图**不足以**支撑"框内前景被准确选中"或任何路径级归因 |

**主验收裁定：** F_clean 在本轮固定规则（0 px / Q25 / +0.6 m / P2 τ）下**未获支持**（质量门失败），该结论成立。Q_clean 机制门成立。**不**采用 F_clean，生产默认不变。

**归因边界（贯穿全文）：** F−Q 是同底座、同 seed、唯一命令差为 `--gs_a6_source_filter` 的**整体开关净效应**，该净效应的方向可判。但其内部构成——几何拒点、额外源渲染开销、地图锁竞争、每批消费云数与采样 RNG 变化——本轮**未分离**，且它们都是 ON 臂的处理后中介，不是可独立剥离的混杂。点数量口径只给出恒等式，不能用于 PSNR 归因。

**必须修正的报告/机器记录问题：6 项**（§9 的 R1–R6）：`consumption.json` 未同步勘误、有效事件率分子差 1、`derived_train_subset=57` 系重复扣减与身份状态过重、`kept_points` 口径、序列不同的理由不完整、视觉"低 alpha 拒点"不能被读作视觉确认。

---

## 1. 审查方法与复用证据

已复用（不重跑）：

- `output/stage_sota/gs_a6/review/audit_extend_points_and_batches.json`
- `audit_leakage_and_sequences.json`
- `audit_metric_verification.json`
- `audit_p1_p2_conservation.json`

本轮仅做**最小 CPU 核验**：从原始产物重算，不回读海量源码。

**2026-11-06 修订说明（v2）**：按用户裁决，本轮不重查源码/数据/图像、不新测试/GPU，只做解释性定点修订。撤回原 §3.2 的"86% 与源滤无关"、§6 的"无框 ord26 退化证明不是源滤造成"、§2.1 的跨运行强度措辞（"边界显著 / 超出合理噪声 / 单 seed 噪声内"）、§5.5 的"观测时刻的地图"重定义、§7.3 的"A6−A5 与源滤效果不可分"。唯一新增的定点核对是 `render_cache` 的作用域，依据是已读代码 `scene/__init__.py:2104`（见 §5.5）。

| 核验对象 | 原始来源（我实际读取的路径） |
|---|---|
| 逐图指标与配对 delta | `runs/{Q,F}_clean/results/*/per_image.csv`（各 138 行） |
| 有效事件与 span | `runs/*/a6_qc|a6_fc/r4/events.sqlite3`（stage=`optimizer_completed`） |
| EXTEND 真实新增 | `runs/*/a6_qc|a6_fc/../train.log` 的 `[EXTEND] … added=` 行 |
| 候选/拒点守恒 | `runs/F_clean/…/model/gs_a5_clouds.csv`（5532 行） |
| 观测缓存身份 | `runs/*/model/gs_a6_observations.csv`（2785 / 2786 行） |
| 接纳/拒绝分支 | `runs/*/a6_qc|a6_fc/pair_live.jsonl`（各 5580 行） |
| 优化器采样身份 | `r4/events.sqlite3` 的 `selected` × `accept_train` occurrence 交集 |
| 冻结真值划分 | `output/s6/tmr_preflight/m2v/identity/identity_split.json`（2929 记录）、`…/reference/fixed40_eval_manifest.json`（40 相机） |
| 源时滞 | `results/consumption.json` → `lag_series`（141 个 1 s 桶） |
| 命令差分 | `runs/*/actual_commands.txt` |
| 视觉 | `results/figures/contact_fixed_a6.jpg`、`contact_person16_a6.jpg`、7 张 `source_filter_projections/*.jpg` |

补充核验产物（只新增裁切图，不改原图）：
`output/stage_sota/gs_a6/review/clarification_evidence/`

---

## 2. 数值复核（独立重算结果）

### 2.1 质量指标 — 完全复现

从 `per_image.csv` 按 `(split, ordinal, image_md5)` 配对重算（Q↔F 138/138 全配对，无缺项）：

| 指标 | n | Q | F | Δ (F−Q) | SE | W/L | 报告值 | 一致 |
|---|---|---|---|---|---|---|---|---|
| fixed40 框外 PSNR | 40 | 19.068452 | 18.772763 | **−0.295689** | 0.129483 | 15/25 | −0.2957 | ✔ |
| fixed40 框外 strict SSIM | 40 | 0.617254 | 0.596899 | **−0.020355** | 0.004291 | 7/33 | −0.0204 | ✔ |
| fixed40 全图 PSNR | 40 | 17.862165 | 17.632835 | −0.229330 | 0.117646 | 14/26 | −0.2293 | ✔ |
| fixed40 Person-16 框外 PSNR | 16 | 19.079247 | 18.697405 | −0.381841 | 0.168162 | 6/10 | −0.3818 | ✔ |
| fixed40 Person-16 框外 strict SSIM | 16 | 0.579998 | 0.560354 | −0.019645 | 0.004839 | 2/14 | −0.0196 | ✔ |
| last98 框外 PSNR | 98 | 18.535203 | 18.107023 | **−0.428180** | 0.090390 | 30/68 | −0.4282 | ✔ |
| last98 框外 strict SSIM | 98 | 0.574539 | 0.554049 | −0.020490 | 0.003995 | 28/70 | −0.0205 | ✔ |
| fixed40 Person PSNR | 16 | 12.763513 | 12.654886 | −0.108628 | 0.109357 | 6/10 | −0.1086 | ✔ |

三项主判据（−0.2957 dB / −0.0204 strict / Person-16 −0.3818）**逐位复现**。

记录 W/L 与逐图 SE 如上，但**不以 SE 推断跨运行噪声上限**：这是单 seed 内跨视角的离散度，只描述"这一组图上视角间差异多大"，不能证明换 seed 后均值的波动范围，也不能给出"显著/不显著"的跨 run 判据。可成立的只有事实层：三项均值均为负、多数图像变差（15/25、7/33、6/10），且未达到**正向**门槛（≥ +0.20 dB / ≥ +0.005）。

### 2.2 吞吐 — 复现，但分子差 1

`optimizer_completed` 事件重算：

| 臂 | 事件数 | span (s) | 我的 n/span | 报告 rate | 报告 rate×span |
|---|---|---|---|---|---|
| Q_clean | 4447 | 158.624459576 | **28.0348** | 28.028464 | **4446** |
| F_clean | 4504 | 158.733284596 | **28.3746** | 28.368341 | **4503** |

结论：报告的 `effective_event_rate` 分母 span 正确，但**分子用的是 n−1**（首次完成到末次完成只有 n−1 个间隔）。这是速率定义上的 off-by-one：

- 若定义为"事件数/首末跨度"，应为 **28.0348 / 28.3746**；
- 若定义为"(n−1)/跨度"（即平均间隔的倒数），才是 28.0285 / 28.3683。

两种口径都落在 28–30 目标内，**不改变 PASS**，但报告与 `a6_summary.json` 的 `field_definitions.effective_event_rate` 写的是 `completed_events / event_span_sec`，与实际算出的 4446/4503 不符。属**定义与实现不一致**，需要修正文字或补字段。

另：`optimizer_completed` 4447/4504 条记录全部满足 `completion_evidence=cuda_event_synchronize ∧ finite_loss=True ∧ effective_gradient=True`，且 `step_token` 唯一（0 缺失、0 重复）。事件时间戳严格单调。**分子本身无重复计数问题。**

### 2.3 源时滞 — 复现

| 臂 | n桶 | max | final | p95(linear) | p95(lower) | ≤0.2 s 占比 |
|---|---|---|---|---|---|---|
| Q_clean | 140 | 0.675763 | 0.331989 | 0.565149 | 0.565099 | 3.57% |
| F_clean | 140 | 0.809888 | 0.492886 | 0.627888 | 0.625468 | 2.14% |

报告 p95 用 lower 口径（0.565 / 0.628），我线性口径为 0.5651 / 0.6279，差异 <0.3 ms，**不影响任何判定**。final <0.5 s PASS、run-long ≤0.2 s FAIL 均成立。

### 2.4 点数与守恒 — 复现

从 `train.log` 的 `[EXTEND]` 行独立计数：

| 臂 | 实际 batch extend 调用 | 实际新增点 |
|---|---|---|
| Q_clean | **634** | **87,102** |
| F_clean | **566** | **73,679** |

与 `audit_extend_points_and_batches.json` **完全一致**。原报告的 2358/315691、2097/260358 确系逐云重复求和（重复因子 3.624 / 3.534），勘误正确。

逐云 CSV 求和（F）：`points_in 16,348,541`、`after_sampling 2,642,628`、`after_filter 2,589,353`、`rejected 53,275`、`committed(pre-dedup) 2,575,911`，`2,642,628 − 53,275 = 2,589,353` **精确闭合**。

`kept_points = 1,303,986` 经我核验是**"有框子云的保留点"**，不是全局保留：`a6_p1p2_filtered`(990 云, 1,335,305 点, 拒 53,275) + `a6_p1p2_kept`(76 云, 21,956 点) = 1,357,261；`1,357,261 − 53,275 = 1,303,986` **精确闭合**。

⚠ 报告/摘要的 `kept_points` 字段名容易被读成"全局保留点"（全图应为 2,589,353）。数值本身对，**字段语义需在 corrected summary 的 `field_definitions` 里补一句**，否则会被误当分母。

### 2.5 终态 N

Q 305,129 / F 271,171，与 checkpoint `n_gaussians` 一致；`[EXTEND] total=` 末值为 243,016 / 242,723（训练期水位），终态更高系 densify 结果。**四类量（候选点 / union 拒点 / 实际新增 / 终态 N）确实分离**，报告 §7.2 的区分正确。

---

## 3. OFF 基准等价性

**结论：通过。Q_clean 是可信的"仅关源滤"对照。**

1. **命令差分**：`actual_commands.txt` 逐 token diff，差异只有 run-id / 输出路径 / `Q_clean`→`F_clean`，以及 F 多一个 `--gs_a6_source_filter`。无其他 A6/A5 参数差异。
2. **运行时自证**：Q 的 `gs_a6_runtime_summary.json` 中 `a6.filter = null`、`source_filter_enabled = false`、`points_filtered = 0`、`provider` 下无 `snapshot_filter` 键；F 则有完整 `snapshot_filter` 块。源渲深度成本只在 F 出现（479 次调用 / 587 缓存命中 / 12.35 s）。
3. **同底座**：两臂 `latest_enabled=true`、`latest_max=4`、interval 280、`max_pending=4`、seed 1、预算 140/160/170 一致。
4. **两臂不是逐位相同的执行轨迹**：history replay 的 RNG 抽样自第 50 行起分叉（同 `p_draw/u_draw` 却抽到不同 uid，因两臂 train 窗口构成和时序不同），且 F 的 `taken` 比 Q 少 261 条（2228 vs 2489）、`superseded` 多 261。**配置差异只有源滤开关**；这些执行差异是开关的下游作用（ON 臂多了源渲染与地图锁占用，改变了批次到达/取批时序），因此**不应称为"配置差异"之外的额外混杂**。报告 §3.2 只提了接纳序列差 1 帧，没提消费侧 261 条差，属说明不全。

   → 点数量口径（仅记账事实）：F 的 after-filter 总量比 Q 少 381,589，恰好等于 union 拒点 53,275 与采样差 328,314 之和。**这只是点数恒等式，不构成 PSNR 归因**：源滤开关本身会带来深度渲染成本、地图锁竞争、每批消费云数与采样 RNG 变化，这些是**处理后中介**（treatment-induced），属于 ON 臂的整体净效应，不是独立混杂。因此不能由 53,275 在 381,589 中的占比推断质量差有多少来自几何拒点、多少来自额外渲染/时序。正确表述是：**几何拒点与渲染/时序的贡献未分离**，需要专门的分解设计，本轮没有。

---

## 4. 泄漏审查（关键澄清）

### 4.1 我实际核到的事实

从 `pair_live.jsonl` + 冻结真值划分独立判定：

| 臂 | accepted 总数 | 其中 test 分支 | 其中 train 分支 | fixed-40 在 accepted 内 | fixed-40 在 train 分支 |
|---|---|---|---|---|---|
| Q_clean | 317 | **235** | **82** | 25 | **0** |
| F_clean | 318 | **236** | **82** | 25 | **0** |

- train 分支 82 个 md5 的**真实冻结划分全部是 `train`**（0 个真值为 test）。
- test 分支 235/236 个 md5 的真实划分**全部是 `test`**（0 个真值为 train）。
- 25 个 fixed-40 **全部落在 test 分支内**，train 分支 0 个。
- 缓存侧：`stored = 2419`，`test_in_stored = 0`、`fixed40_in_stored = 0`；`skipped_test = 366/367`，含 **40/40** fixed-40 md5。
- **优化器采样级定位**（用户点名要求的那一项）：`selected` 事件的 occurrence 与 `accept_train` occurrence 求交集 →

  | 臂 | selected 事件 | 唯一 occurrence | 属于 accept_train | 属于 accept_test |
  |---|---|---|---|---|
  | Q_clean | 4462 | 82 | **82** | **0** |
  | F_clean | 4520 | 82 | **82** | **0** |

  即：**没有任何一次优化器选择指向 test 或 fixed-40 帧**，训练只用 82 个 train 身份轮转。
- history replay：抽中的 39 个 uid 中，真值为 test 的 **0 个**，fixed-40 的 **0 个**（`sample_uid` 只查 `split='train'` 池）。

### 4.2 因此需要修正的结论

审计 `audit_leakage_and_sequences.json` 的字段 `train_accepted_count = 317/318` **是错的**（它是混合总数）。Coder 已识别并改了措辞，但**残留了一个错误的派生量**：

> `derived_train_subset = 317 − 235 − 25 = 57`

**这个 57 是重复扣减。** 25 个 fixed-40 本来就是 test 分支的子集（我已验证 `fixed40 ⊆ test branch`），所以：

```
正确 train 接纳 = accepted − test_branch = 317 − 235 = 82  （318 − 236 = 82）
错误 leftover    = 317 − 235 − 25 = 57
```

`57 ≠ 82`，差 25 正是被扣了两次的 fixed-40。

**故：**

- "分层身份待独审定位"这一定性**不成立**，本轮已经可以定位：训练身份 = 82 帧，全部 train，零 test/fixed-40。
- 审计"never claim sequences are identical"仍然正确，但理由要改：真实原因是**消费侧差 261 条云 / replay RNG 自第 50 行分叉**，而不是"身份分层没查清"。这些差异由源滤开关间接引起（处理后中介），因此也不能反过来当作与源滤无关的独立干扰。
- **不能**由 235/236 test 帧出现在 accepted 总数里推出训练泄漏——它们进的是 `_test_cameras`，只用于渲染评估与最终 reeval，不进 `get_train_cameras()`。

结论：**A6 未检出训练集泄漏**（test/fixed-40 既未进观测缓存、也未进 train 池、也未进历史 replay 池、更未进优化器采样）。报告 §3.2 的保守措辞可以收紧，`review_corrected_summary.json` 的 `actual_train_sampled_identity_status` 应从"待定位"改为"已定位：82/82 train，0 test"。

---

## 5. 分母与机制

### 5.1 匹配分母 — 通过

| 臂 | processed(taken) | matched | dt_fail | no_obs | matched/processed |
|---|---|---|---|---|---|
| Q_clean | 2489 | 2459 | 26 | 4 | **98.79%** |
| F_clean | 2228 | 2196 | 27 | 5 | **98.56%** |

`matched + dt_fail + no_obs = processed` 精确闭合（2459+26+4=2489；2196+27+5=2228），且 `taken = 5532 − superseded`（2489 = 5532−3043；2228 = 5532−3304）。`match_offered = taken` 一致。superseded 未从分母消失。**分母无隐藏。**

### 5.2 缓存分母 — 通过

`offered 2785/2786 = stored 2419 + skipped_test 366/367`（+ 0 skipped_fixed40，因 test 分支先判）。legacy 低运动/限频不再吞掉元数据：low-motion 决定 1653/1657 条，其中 1522/1526 已入缓存。**A6-0 主目标成立。**

### 5.3 拒点路径 — 生效，但实弹覆盖薄

- P1 49,293 / P2 27,455 / union 53,275，`P1-only 25,820 + P2-only 3,982 + both 23,473 = 53,275` 精确等于 union（唯一计数成立）。
- **低 alpha 下 P1 实际拒了 3,012 点** —— 满足"无地图/低 alpha 不得放行全部人体候选"的要求，这是真实的、非 CPU fixture 的证据。
- **但**：`no_map_subclouds = 0`，即"无地图时 P1 仍拒点"在**真实运行中一次都没发生**；`no_map_p1_rejected = 0` 是空集上的 0，不是"验证为 0"。bootstrap 子云唯一一条（cloud_id=1）`snapshot_status = snapshot_no_obs`、无框，所以 `bootstrap_p1_rejected = 0` 同样是空集。这两项**只有 CPU fixture 支撑**，报告 §11.3 的措辞正确，我确认该缺口真实存在。

### 5.4 逐云 P1/P2 分列 — 真实缺证（确认）

`gs_a5_clouds.csv` 的 19 个 `a6_*` 列**全部 5532 行为空**（非空计数全 0），且 `snapshot_boxes` 也全空（0/5532），`a5_obs_boxes` 有 2228 行非空。根因经源码确认：调用方 `scene/__init__.py:2185-2205` 用 `info.get('a6_p1_rejected')`，而 `filter_points` 返回的键无前缀（`p1_rejected`），故全部取到 `None`。

**能用的**：`points_rejected`、`filter_reason`、`points_after_sampling`（逐云可加，闭合到 53,275）、`provider.snapshot_filter`（聚合桶）。
**不能用的**：逐云 P1/P2 拆分、逐云 alpha-low、逐云框数。

→ **无法做逐云 P1 vs P2 的归因**，也无法按云判断"哪些云的退化更重"。这是 F 质量阴性结果**不能分解到具体路径**的直接原因，且该限制是**机械性**的，不是分析口径选择。报告中已如实登记，我确认。

### 5.5 源渲染缓存键与地图版本

`_render_depth` 的缓存键为 `(image_md5, frame_uid)`，不含地图版本。生命周期需按代码确定，不能想当然：

- `render_cache` 在 `scene/__init__.py:2104` 的 `_a4_commit_batch` 内以 `render_cache = {}` 创建，作用域是**单次 batch 调用**，函数返回即销毁（`scene/__init__.py:2180` 是唯一传入点）。
- 因此**同一 batch 内**多条子云命中同一观测时复用首渲深度：该 batch 期间地图不被优化更新（提交在同批合并锁内），复用的就是**该 batch 内同一份地图状态**，与"消费时当前 map"一致，**无陈旧问题**。
- **跨 batch 不复用**（下一 batch 重建空 dict），所以不存在"用旧地图深度评估新地图时刻"的偏离。

结论：按已读代码，缓存生命周期为 batch 内，**未偏离合同**。本项不再是缺口。

注意合同本身的口径：A6 要求的是**消费时的当前 map**渲深度，source 相机的 pose 对应观测源时刻——两者是不同对象，"观测时刻的 map"不是合同要求，不能这样重述。本轮之所以没出问题，是因为缓存恰好只活在一个 batch 内，而不是因为把 map 定义为观测时刻。

---

## 6. 视觉审查（实看结果）

### 6.1 实看情况

我实际打开了（原生图像工具，非像素统计）：

- `results/figures/contact_fixed_a6.jpg`（1600×2048，8 行 × GT/Q/F/diff/mask）
- `results/figures/contact_person16_a6.jpg`（1600×4080，16 行）
- 7 张 `source_filter_projections/*.jpg` 全部
- 另在 `review/clarification_evidence/` 生成 2×–3× 局部裁切以确认细节（只新增，不改原图）

### 6.2 我实际看到的

**F_clean 静态细节退化 — 可见，支持报告结论。**

- fixed ord 23：F 的人物区域比 Q 更"糊成一片"，其 GT−R 残差面板中人体位置出现更整块的高亮残差；背景白墙/网格结构在 F 中更平滑。
- fixed ord 26（该帧无人物框）：F 右侧白色物料与左侧蓝色箱体的**边缘更软**，GT−R 残差在结构边缘更大。**该帧的观测本身无框，不能推出"该处地图未被此前的有框源滤影响"**——地图由多时刻共享高斯构建，某处的结构可能早已被之前 batch 的有框过滤改动过。故这一行只说明"F 在该视角上静态细节更差"，**不构成对拒点路径的判别**。
- fixed ord 28：F 的纸板/网格边缘与三角架细线明显比 Q 更模糊。
- Person-16 ord 16：F 的背景棋盘格与绿色垫子边缘更糊，人物腿部区域出现浅粉色残影（GT−R 面板可见）。

**源滤投影 — 证据强度不足，不能支撑"框内前景被准确选中"。**

投影图**只有散点 + 蓝框，没有源 RGB 底图**（`_maybe_dump` 画在纯白 canvas 上，代码 `gs_a6_source_filter.py:365`）。因此：

- 我能确认**红(P1)/品红(P2)/橙(both)/绿(kept) 四种点确实存在、框内确有红点** → 两条路径确实在跑，与聚合桶 49,293 / 27,455 一致；
- 我**不能**确认这些点是否落在人物身上、而非人物身后的静态背景。没有底图就无法判断"拒的是前景还是背景"。
- 因此报告中"确认 P1 在低 alpha 处拒点"这一条，**只能由聚合计数支撑，不能由图像支撑**。我如实记录：**这一项视觉证据缺失**，不构成虚假陈述，但也不应被当作视觉确认。

### 6.3 与报告 §9 的差异

报告 §9 说"F_clean is visibly worse … (e.g. fixed-40 ord 08/09/21/22/23/26, Person-16 ord 16/22/23/28)"，我实看后**同意方向**。报告 §9 末句"P1 and P2 contributions are not separated"必须保留，并应扩为：**几何拒点、额外源渲染与消费时序变化的贡献在本轮均未分离**。图像只能支持"ON 臂整体质量更差"，不能支持任何单一机制的归因；ord 26 同样退化也不能用来排除或确认源滤，因为地图是跨时刻共享的。

### 6.4 我未能目视确认的项

- 低 alpha 下 P1 拒点的**位置**是否贴人 → 无底图，缺证。
- "背景新增空洞"的具体位置 → 接触表分辨率下我无法可靠区分"空洞"与"本就未重建的区域"，**缺证**，不作断言。
- 人物残影改善/恶化的人物框内定量 → 无动态 GT，报告已声明不伪造 P/R，我同意。

---

## 7. 分项判定

### 7.1 通过

| 项 | 依据 |
|---|---|
| A6-0 完整观测缓存 | stored 2419、low-motion 1522/1526 入缓存、test/fixed-40 0 进缓存 |
| A6-2 同版冻结/两臂唯一差异 | token diff = 仅 run-id/路径/`--gs_a6_source_filter` |
| A6-3 Q_clean 底座 | 19.068 dB、28.03 ev/s、N 305k（N 目标另判失败） |
| A6-4a P1 生效且不依赖 alpha/地图 | P1 49,293；低 alpha 下实际拒 3,012；`p1_mask` 无 map/alpha 前置条件（源码） |
| A6-4b P2 严格不等式 + union 唯一 | `z < depth − τ`（源码）；25,820+3,982+23,473 = 53,275 |
| A6-5 匹配门 | 98.79% / 98.56% > 85%，且三项精确闭合 |
| A6-8 消息/点守恒（部分） | 5595 = 63+0+5532；5532 = superseded+taken；taken = committed+uncommitted；after_sampling − rejected = after_filter |
| A6-9 预算 | 2 臂、各 1 attempt、rc=0、无第三臂/续训/扫参 |
| 泄漏 | **未检出**：train 82/82，test/fixed-40 0 进 train 池 / 0 进优化器采样 / 0 进 replay 池 |

### 7.2 失败

| 项 | 实测 | 目标 |
|---|---|---|
| A6-6 F−Q 框外 PSNR | −0.2957 dB | ≥ +0.20 |
| A6-6 F−Q strict SSIM | −0.0204 | ≥ +0.005 |
| A6-6 Person-16 框外 PSNR | −0.3818 dB | 改善 |
| last98 框外 PSNR | −0.4282 dB | 改善 |
| N 目标 | 305,129 / 271,171 | 200–240 k |
| run-long 源时滞 ≤0.2 s | max 0.676 / 0.810；3.57% / 2.14% 桶达标 | ≤0.2 s |

### 7.3 缺证

| 项 | 缺什么 | 影响 |
|---|---|---|
| 逐云 P1/P2 分列 | 19 个 `a6_*` 列全空（键名前缀不匹配，源码已确认） | **无法**把 F 退化归因到 P1/P2/"0.6 m 裕度"任一条 |
| 无地图 P1 实弹 | `no_map_subclouds = 0` | 非空断言只有 CPU fixture |
| bootstrap P1 实弹 | 唯一 bootstrap 子云无框 | 同上 |
| 投影图语义 | 无源 RGB 底图 | 不能目视确认"拒的是人物而非背景" |
| 视觉"空洞/误删" | 接触表分辨率 + 无 GT | 不作断言（报告亦未断言） |
| A6−A5 分解 | 无臂（已批准不跑） | **A6 vs A5 的组合差**不可分（cache 补全 + interval 220→280 + 源滤同在一步）；这不影响 F−Q 的可比性 |
| F−Q 内部构成 | 无分解臂 | 几何拒点 / 源渲染开销 / 消费时序 三者的份额未拆；逐云 P1/P2 分列缺失使路径级归因也缺证据 |
| 源渲染缓存陈旧度 | 键不含地图版本 | 说明性缺口 |

---

## 8. 可采用结论

1. **A6 机制门成立**：完整观测缓存（低运动/限频不再吞元数据）+ 消费时匹配 98.8% 两项均达成，A5 遗留的机制缺口已关闭。
2. **A6 未检出训练集泄漏**：82 个训练身份全部属 train 划分；test/fixed-40 未进缓存、未进 train 池、未进 replay 池、未进优化器采样。原"分层身份待定位"应改为"已定位，无泄漏"。
3. **Q_clean 是有效的 OFF 对照**：19.068 dB 框外、28.03 ev/s，与 A5 Q_latest 的 19.059 dB 相差 +0.009 dB。单 seed 无法给出该差的跨 run 波动范围，只能说二者**量级一致、方向不冲突**，**不构成对 A5 底座的否定**（底座采用本就是既定事实，此处不重开）。
4. **F_clean 在本固定规则下未获支持**：三个主判据方向一致为负，且 33/40 图 strict SSIM 变差、last98 与 Person-16 同向恶化。
5. **F−Q 是可比的整体开关净效应**（同底座、同 seed、唯一命令差异为 `--gs_a6_source_filter`），其净指标为负这一事实成立。但**净效应内部的构成未分离**：几何拒点、源渲染开销、地图锁竞争、每批消费云数与采样 RNG 的变化都是 ON 臂的处理后中介，属于该净效应的一部分，不是可独立剥离的混杂。点数量口径只给出 381,589 = 53,275 + 328,314 的恒等式，**不能用占比推断 PSNR 归因**。同样不能反过来宣布 P1/P2 算法无效。
6. **吞吐与守恒可信**：634/87,102 与 566/73,679 的实际 extend 计数已从原始日志独立复现；四类点数量已正确分离。
7. **源渲染缓存未偏离合同**：`render_cache` 在单次 `_a4_commit_batch` 内创建并销毁（`scene/__init__.py:2104`），batch 内地图不变、batch 间不复用，符合"消费时当前 map"的口径。

---

## 9. 报告与机器记录的必要修正

| # | 对象 | 现状 | 应改为 |
|---|---|---|---|
| **R1** | `results/consumption.json` → `event_points.points_added_to_map` | 仍为 **315,691 / 260,358**（勘误只改了 `a6_summary.json` 的文字与 corrected summary，未改此文件） | 87,102 / 73,679，或标注该字段为历史错误值 |
| **R2** | `a6_summary.json` / corrected summary 的 `effective_event_rate` | 定义为 `completed_events / span`，实际按 `(n−1)/span` 计算（4446/4503） | 二选一：改用 28.0348 / 28.3746，或把定义改为"平均完成间隔的倒数" |
| **R3** | corrected summary 的 `derived_train_subset = 57` 与 `actual_train_sampled_identity_status = 待定位` | 57 系重复扣减（25 个 fixed-40 已在 test 分支内）；身份**已定位** | 改为 `train_admitted = 82`（accepted − test_branch），状态改为"已定位：82/82 train，0 test/fixed-40 进优化器采样" |
| **R4** | `field_definitions.kept_points` | 名为"kept_points"，实为"有框子云内的保留点"（1,303,986），非全图保留（2,589,353） | 补注明确口径 |
| **R5** | 报告 §3.2 / §13 "sequences not identical" 的理由 | 只归因于"接纳差 1 帧" | 补：消费侧 taken 差 261 条（2489 vs 2228）、history replay RNG 自第 50 行分叉。**但不要把这些说成"与源滤无关的混杂"**：它们由开关引起，属净效应的处理后中介 |
| **R6** | 报告 §9 视觉 | "确认 P1 在低 alpha 处拒点"若被读作视觉确认 | 明确：该结论由聚合计数支撑，投影图无源 RGB 底图，**不构成视觉确认拒点位置** |

以上均**不需要新实验**，属文字/口径修正。

---

## 10. 下一步问题（供 Planner，不含授权）

以下只列**有判别力的算法问题**；不建议重开 FIFO/P5，也不建议为调度再开剖析臂。

1. **P1 的深度带选择是否与"人在框内占比"耦合。** 本轮固定 Q25 + 0.6 m，在人体只占框内一小部分（远背景混入框内）时 Q25 会落在背景深度上，+0.6 m 带因而可能同时覆盖人体与近处静态物。这是可被现有数据判别的假设：逐云记录框内点数、Q25 值、框内点深度分布的分位形状（不需新臂，先修逐云字段）。若分布大量呈"双峰（人 + 背景）"，则下一步应改成**前景分量的稳健估计**（如最小显著簇而非全局分位数），这是算法问题；若已单峰，则 0.6 m 的量级才是主问题。
2. **P2 的 τ 与 alpha≥0.8 的交互。** 5,748 个子云因 alpha 低跳过 P2，说明 P2 在相当比例的真实消费时刻并不生效；此时只剩 P1 单路径。问题：P2 的设计意图（前景遮挡体）在低 alpha 时是否应降级为更宽松的 alpha 或改用 P1 的分布统计。这直接关系到双路径是否为"两路独立证据"还是"多数时刻单路"。
3. **拒点的时间一致性。** 同一物理前景在不同 batch 由不同观测过滤，阈值基于单次观测的框内分位数，会随视角/距离漂移。是否存在"同一物体某帧被拒、下一帧被保留"的抖动，可从逐子云 `points_rejected` 沿 source_ts 的序列看出（同样先修字段，不需新臂）。
4. **N 目标与本轮配置的自洽性**（305k / 271k vs 200–240 k，连 Q 也未达标）。这是预算/参数自洽问题，属"下一轮开跑前先算"，不宜再以实验臂试探。
5. **源时滞 run-long ≤0.2 s 连续两轮未达**（桶内达标率仅 2–4%）。这更像分布性问题而非末端问题，是否把它从验收门降级为观察指标属**用户裁定事项**，不是算法问题。
6. **Q_clean 作为底座候选**：19.068 dB / 28.03 ev/s / 机制门通过，与 A5 Q_latest 的 19.059 dB 一致。相对 A5 只多"完整缓存 + interval 280"，属增量且本轮无负面观察。是否升级为底座需用户批准，不在本审查结论内。

---

## 11. 证据路径

```
output/stage_sota/gs_a6/
├── review/
│   ├── audit_extend_points_and_batches.json      # 复用：extend 634/87102, 566/73679
│   ├── audit_leakage_and_sequences.json          # 复用（含需修正的 57 派生量）
│   ├── audit_metric_verification.json            # 复用：全部指标已逐位复现
│   ├── audit_p1_p2_conservation.json             # 复用：union 唯一性
│   └── clarification_evidence/                   # 本轮新增（仅裁切，不改原图）
│       ├── fixed_ord23_GT_Q_F_x2.png
│       ├── fixed_ord26_Q_F_x3.png
│       ├── fixed_ord26_GT_Q_F_x2.png
│       ├── fixed_ord28_GT_Q_F_x2.png
│       ├── p16_ord16_x2.png
│       ├── person16_ord16_GT_Q_F_x2.png
│       └── person16_ord23_GT_Q_F_x2.png
├── results/
│   ├── review_corrected_summary.json             # 需 R2/R3/R4 修正
│   ├── a6_summary.json                           # 需 R2 修正
│   ├── consumption.json                          # 需 R1 修正
│   ├── paired_deltas.json                        # 已复现，无需改
│   └── figures/{contact_fixed_a6,contact_person16_a6}.jpg
├── runs/Q_clean/attempts/20261106T110636Z_a6_qc/
│   ├── train.log                                 # EXTEND 634 / 87,102
│   ├── actual_commands.txt                       # 命令差分
│   └── a6_qc/
│       ├── r4/events.sqlite3                     # selected 82 occ ⊆ accept_train；completion 4447
│       ├── pair_live.jsonl                       # accepted 317 = 235 test + 82 train
│       ├── history_replay_log.csv                # replay 池无 test/fixed-40
│       └── model/{gs_a6_observations.csv, gs_a5_clouds.csv, gs_a6_runtime_summary.json}
└── runs/F_clean/attempts/20261106T111034Z_a6_fc/  # 同上（318 = 236 test + 82 train；EXTEND 566 / 73,679）

冻结真值：
output/s6/tmr_preflight/m2v/identity/identity_split.json          # test 387 / train 2542
output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json  # 40 相机，全部 split=test

源码位置（只读核对）：
output/stage_sota/gs_a6/source/repo/scene/gs_a6_source_filter.py     # P1/P2 定义与 _maybe_dump
output/stage_sota/gs_a6/source/repo/scene/__init__.py:2185-2205     # a6_ 键前缀不匹配根因
output/stage_sota/gs_a6/source/repo/scene/__init__.py:1020-1098     # 缓存先于 low_motion/rate
output/stage_sota/gs_a6/source/repo/utils/camera_history.py:116     # replay 只查 split='train'
```

---

## 12. 角色与边界声明

- 我未参与 A6 的设计、实现或执行；本审查全部结论来自对既有产物的独立重算与实看。
- 未运行 GPU、训练、在线、渲染或 hash 计算；未派代理。
- 未修改代码、`plan.md`、Coder 报告或旧数据；新增写入仅限本文件与 `review/clarification_evidence/` 的 7 张裁切图。
- 视觉结论以我实际打开的图像为限；无法确认的项已明确记为缺证，未以推断替代。
- 单 seed、组内逐图 SE，不外推为跨 run 显著性；框外 PSNR 不与全图 D2-A′ 直接比较。
