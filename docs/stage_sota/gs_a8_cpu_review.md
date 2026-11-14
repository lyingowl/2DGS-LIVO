# GS-A8 CPU 独立审查（Claude Code Haiku 独审）

审查对象：`plan.md` §20（A8-0 … A8-0d）、`docs/stage_sota/gs_a8_cpu_report.md`、`output/stage_sota/gs_a8_cpu/`
审查日期：2026-11-08（首版）；2026-11-08 定点复核修订版（仅 F1–F4）
审查者约束：未改 `plan.md`、实现、报告与原始运行数据；未跑 GPU/训练/渲染/新 hash；未派代理；未重审 A1–A7 旧实验；复核轮不重复已有效的数值复算。
独立复算脚本：`docs/stage_sota/gs_a8_cpu_review_evidence/recompute_a8_review.py`（直接读原始 SQLite/CSV/JSONL，不 import Coder 的生成器，不以 `results/*.csv` 为输入）；真实写出路径检查 `check_write_path_isolation.py`；首版 A/B 探针 `probe_provider_a7_state.py`。

> **修订状态（2026-11-08 复核）**：F1–F4 已由 Coder 修订，本轮逐项验收通过，见 §9。
> §1 与 §5、§6 保留首版发现原文（作为失败证据与修复依据），不再代表当前代码状态。

---

## 0. 裁定摘要

| 项 | 独立裁定 |
|---|---|
| A8-0b 全部数值（4,313/4,447、14/15、193/82、31 common） | **采信**——从原始日志独立复算，逐位一致 |
| A8-0b 身份关联 / 去重 / batch 次数语义 | **采信**——0 重复键，每个完成回执恰 1 selection + 1 participant |
| A8-0b 分段、共同身份、末更时钟、位姿距离 | **采信**（分段分母 50/50/48/45 vs 22/21/20/19 复现；末更用 `measurement_stop` 正确） |
| A8-0c ±2 s 邻域 0.7574 / ±1 s 0.7333 / ±3 s 0.7632 | **数值采信**；三估算量已并列（多重 0.7574 / 唯一 0.7243 / 每身份均值 0.3431）。**每身份均值回答不同问题，不得替换邻域总比使 conjunction 通过**（见 §3.2、§9.4） |
| “去掉最大正增益”之外的分流阈值不替换因果 | **采信**——报告明确写 0.70 为资源分流阈值、非因果门，连续值优先 |
| A8-0 真实入口修复（off 零构造 / p1_clean 零渲染 / 旧布尔） | **采信**——逐项复核成立 |
| **A8-0 消除 runtime `train_admitted` 空值** | **首版阻断（F1）→ 修订后采信**：`__init__` 经共享 initializer 拥有四字段，真实摘要非空；真实写出路径错误隔离已独立验证（§9.1） |
| **A8-0 train_admitted 真实所有者** | **首版阻断 → 修订后采信**：`CameraProvider.__init__` 第 364 行调用 `_init_a7_train_state(self)`，与 `PointCloudProvider` 共用同一 initializer |
| 结论 `undetermined_by_operational_thresholds` | **采信**——在报告自己声明的阈值下推导正确，且与连续值一致 |
| “Independent recomputation PASS 66/66” | **首版降级 → 修订后采信改名**：现为 “derived-table internal consistency 70/70”，报告与 schema 均已更正（F2） |

一句话：**A8-0b/0c 的分析数字可信、可独立复算，分流结论 `undetermined` 成立，且连续稀释证据（共同中位 0.3187、邻域均值 0.3431 等）保留有效；首版阻断缺陷 F1 已在修订版修复 —— 真实 `CameraProvider.__init__` 现在经共享 initializer 初始化四个身份字段，真实写出路径在单字段故障时只写入 `train_admitted_error` 而不再丢失整段摘要。F1–F4 验收通过。**

---

## 1. A8-0：真实入口修复（首版阻断缺陷 F1；已在修订版修复，见 §9.1）

> 本节为首版（2026-11-08 首轮）发现原文，保留为失败证据与修复依据。
> 当前代码状态以下方 §9.1 为准：该缺陷已修复并验收通过。

### 1.1 事实

`scene/__init__.py` 中四个身份属性**只在 `PointCloudProvider.__init__` 赋值**：

```
scene/__init__.py:1389   self._a7_train_events = 0        # PointCloudProvider.__init__
scene/__init__.py:1390   self._a7_train_rows = []
scene/__init__.py:1391   self._a7_train_seen_md5 = set()
scene/__init__.py:1392   self._a7_train_seen_uid = set()
```

`CameraProvider`（`class` 起于 286 行）的 `__init__` 里**没有任何 `_a7_*` 赋值**（AST 检查：`CameraProvider_init_assigns_a7_state = []`，`PointCloudProvider = [4 个属性]`）。而 A8 把 `a7_summary()` / `write_a7_train_ledger()` 加到了 `CameraProvider`（649/653 行），读取的正是这四者；同时 `CameraProvider._append_accepted_camera`（584 行）在第 602–611 行写入它们。写入者与初始化者仍然错位。

### 1.2 实测后果（`probe_provider_a7_state.log`）

```
A7 frozen  CameraProvider has a7_summary = False
A7 frozen    -> hasattr()==False 兜底，train_admitted 保持 None，运行末摘要仍写出
A7 frozen    accept-branch increment raises AttributeError (swallowed by bare except: pass)
A8 working CameraProvider has a7_summary = True
A8 working   -> RAISES AttributeError: 'CameraProvider' object has no attribute '_a7_train_rows'
A8 working   accept-branch increment raises AttributeError (swallowed by bare except: pass)
```

三点结论：

1. **A8-0 目标未达成且反向恶化。** A7 时 `hasattr` 守卫使 `train_admitted=None`、摘要文件照常落盘；A8 去掉了守卫，同一输入变成 `AttributeError`。
2. **回归范围超出单字段。** `train_slam.py:7125` 的 `_a5_summary = dict(...)` 是**一次性字典构造**，`train_admitted=a7_runtime_identity(camera_provider)` 在 7146 行位于其中；外层 `try` 起于 7085、`except Exception as _a5_summary_error` 在 7260 行仅 `rospy.logwarn`。因此该异常会跳过 7085–7260 整段：`gs_a5/gs_a6/gs_a7_runtime_summary.json`、`gs_a7_train_identities.csv`（7238）、`gs_a7_batches.csv`（7246）、`gs_a7_loaded_paths.json`、`gs_a7_observations.csv`（7186–7192）全部不写。复算脚本已动态验证：`a5_summary_construction = "AttributeError -> 整段跳过"`。
3. **即使摘要不抛错，接纳记录仍是空的。** 602 行 `self._a7_train_events += 1` 同样抛 `AttributeError`，被 573–574 的 `except Exception: pass` 吞掉，因此 `_a7_train_rows` 永远不会追加任何一行。两条路径都坏。

A7 三臂与 Q_clean 都是 **live ROS 运行**（`actual_commands.txt` 无 `offline_replay_dir`，且带 `--gs_a5_latest_enabled`），走的就是 `CameraProvider` 分支（4220 行），所以该缺陷会在下一次 live 运行上直接生效，**不是死代码**。

### 1.3 为什么 14/14 没抓到

`scripts/test_gs_a8_entry.py:155` 用 `CameraProvider.__new__(CameraProvider)`（跳过 `__init__`），紧接着 157–160 行**手工写入**四个属性：

```
155  provider = CameraProvider.__new__(CameraProvider)
157  provider._a7_train_events = 0
158  provider._a7_train_rows = []
159  provider._a7_train_seen_md5 = set()
160  provider._a7_train_seen_uid = set()
```

`runtime_summary_non_null`、`accept_train_matches_runtime_summary`、`provider_owned_csv_matches_summary` 三项因此只证明了 helper 与 CSV 写盘逻辑自洽，**没有证明真实构造路径**。这与 A7 那次“直接构造 filter 而未走 `attach_render`”是同一类测试保真度缺口，只是搬到了身份统计上。报告 §1.3 把 fixture 描述为“feeds … through the real `CameraProvider._append_accepted_camera` branch”本身不假（确实调用了真实方法），但未披露前置播种，读者会误以为覆盖了 `__init__`。

### 1.4 应当被采信的部分

A8-0 的另三项确实修好，逐项复核通过：

- `resolve_a7_filter_mode`：`None+False→off`、`None+True→p1p2`、显式优先、非法值 `SystemExit`（`test_gs_a8_entry.log` 前 4 行 + 我复核 `scene/gs_a8_entry.py`）。
- OFF 不构造、不 import：子进程探针输出 `True False`，与 `gs_a8_entry.py` 的惰性 import 一致。
- `p1_clean` 零源渲染：`render_fn` 为 `None`；把抛错哨兵塞进 `render_fn` 后 `union_rejected=12, render_calls=0`。`scene/gs_a7_source_filter.py:134` 对 `MODE_P1_CLEAN` 直接 `return None`，语义闭合。
- `attach_render` 接线：`attach_a7_snapshot` 单点调用，A4/A6/A7 三个 filter 均有该方法（`gs_a4_pipeline.py:252`、`gs_a6_source_filter.py:81`、`gs_a7_source_filter.py:115`）。

---

## 2. A8-0b 数值独立复算（全部采信）

从 `r4/events.sqlite3` + `model/frame_lifecycle_events.csv` + `history_replay_log.csv` + `pair_live.jsonl` 直接重算，不经 `results/*.csv`：

| 量 | 我复算 Arm-2 | 我复算 Q_clean | 报告 | 一致 |
|---|---:|---:|---:|---|
| 训练身份 | 193 | 82 | 193 / 82 | ✓ |
| accept_train | 193 | 82 | 193 / 82 | ✓ |
| selected | 4,327 | 4,462 | 4,327 / 4,462 | ✓ |
| optimizer_completed 回执 | 4,313 | 4,447 | 4,313 / 4,447 | ✓ |
| selected 未完成 | 14 | 15 | 14 / 15 | ✓ |
| 零更新身份 | 0 | 0 | 0 / 0 | ✓ |
| 身份键重复 | 0 | 0 | 0 / 0 | ✓ |
| 共同身份 / 各自独有 | 31；162 / 51 | 同 | 31；162 / 51 | ✓ |

**batch 次数语义**（用户指定核项）成立：所有完成回执的 `selection_event_ids` 长度分布为 `{1: 4313}` / `{1: 4447}`，`participant_occurrence_ids` 同为 `{1: …}`，**不存在一个回执含多个参与者**。因此“按回执计数 = 按实际更新次数计数”，未把 batch 参与次数当作更新数，也未用 `selected` 冒充 `completed`。派生检查闭合：`completed_sum = 4313/4447 = 回执数`，`selected − completed = 14/15`。

`lifecycle_optimized` 不能替代完成证据也成立：Arm-2 4,327 条带 optimized 标记全在 selected 上，其中 14 条无回执；Q_clean 4,461 条 + 1 条 run-end selected 无标记，故 4,462−4,447=15。报告将 lifecycle 排除在完成证据外的做法正确。

**早期共同身份**（我复算，与报告逐位相同）：
- 逐身份更新数 Arm-2 `[16,24,28,28,30,38,65,106]`，Q_clean `[53,63,76,84,98,107,187,291]`；
- 合计 335 / 959 = **0.349322**；中位 29.0 / 91.0 = **0.318681**；配对中位比 **0.351367**。

---

## 3. A8-0c 邻域与分流判据（数值采信，口径须公开）

### 3.1 复核结果

早期 `[0,35)` 固定 10 个 fixed40 相机，两臂均无“无邻域”相机：

| 窗口 | 总更新 A / Q | 总比 | 唯一身份更新 A / Q | 唯一比 | 每身份均值 A / Q | 均值比 |
|---|---:|---:|---:|---:|---:|---:|
| ±1 s | 1,295 / 1,766 | 0.7333 | 879 / 1,184 | 0.7424 | 39.95 / 118.40 | **0.3375** |
| ±2 s | 2,295 / 3,030 | **0.7574** | 1,400 / 1,933 | 0.7243 | 36.84 / 107.39 | **0.3431** |
| ±3 s | 2,942 / 3,855 | 0.7632 | 1,589 / 1,933 | 0.8220 | 36.11 / 107.39 | **0.3363** |

报告采用的 0.7574 是**按 fixed40 相机求和的多重计数口径**：38 个唯一身份，但同一身份落在多个 ±2 s 邻域时会被重复计入“总更新”。A8-0c 原文要求“报告邻域实际更新总数和身份数”，所以多重计数是对合同的字面读法，0.7574 站得住。

### 3.2 三个估算量的关系（首版此处解释已更正，见 §9.4）

`plan.md` §20 的 conjunction 是“共同身份中位比 ≤0.70 **且** 2 s 邻域**总更新** ≤0.70”。三个估算量并列如下：

| 估算量 | ±2 s 值 | 是否 ≤0.70 | 它回答的问题 |
|---|---:|---|---|
| 多重计数邻域总比 | **0.7574** | 否 | 早期 fixed40 邻域**实际获得的总更新量**之比（合同指定） |
| 唯一身份总比 | 0.7243 | 否 | 同上，去掉同一身份被多相机重复计数的部分 |
| 每身份均值比 | 0.3431 | 是 | **平均每个被覆盖身份**获得多少更新 |

**首版解释需要更正。** 首版把它写成“换口径后 conjunction 会通过”，暗示 0.343 是一种可与 0.7574 竞争、并能翻转判定的读数。这个表述是错的，两点原因：

1. **它不是同一个量的另一种分母，而是另一个量。** 均值比 = `(1400/38) / (1933/18)`。两臂的邻域身份数本身是 38 vs 18（Q_clean 早期接纳身份总数只有 22），分母不同。均值比衡量“被覆盖身份的平均深度”，总比衡量“该邻域的总投入”。合同点名的是后者。
2. **均值比会被集合规模差异放大，不是更干净的度量。** Q_clean 早期只有 18/22 个身份，更新高度集中在少数帧上，于是每个身份的平均值天然更高。`plan.md` §20 明确警示“两臂训练集合不同……避免新增帧拉低均值便判旧帧饥饿”，正是针对这种由集合构成驱动的均值差异。因此 0.343 是稀释**幅度**的描述性证据，不能反过来当作“总更新也 ≤0.70”的证明。

**Planner 裁定（已采纳）**：每身份均值 0.343 回答不同问题，**不得替换**邻域总比 0.7574 使 conjunction 通过。连续稀释证据保留有效——共同身份中位比 0.3187、合计比 0.3493、邻域均值 0.3431 共同说明早期更新确实更少；但形式化 conjunction 仍为失败（0.7574 > 0.70，唯一总比 0.7243 亦 >0.70），结论维持 `undetermined_by_operational_thresholds`。

补充两点对机制解释有用的实测，报告未点明：

- **早期身份在臂 A2 里回放更多而非更少**：`[0,35)` 段 Arm-2 50/50 身份全部被回放，Q_clean 22/22 也全部被回放；A2 拿到更多回放却拿到更少更新（中位 31.0 vs 93.5）。因此“早期饥饿”不能由“没有回放”解释，与计数稀释方向一致。
- **末段反超**：`[105,140)` ±2 s 总比 1.5197、共同中位比 0.9535，早期劣势不是全程常数 —— 报告已指出，我复算一致。

### 3.3 位姿距离（采信）

早期 ±2 s 每相机最近邻取中位：位置 **0.104732 m / 0.105402 m**，角度 **0.788935° / 0.717595°**，两臂几乎相同。与报告数字逐位一致，说明早期邻域未因位姿或标定差异被系统性分开；时间邻近仍不等于可见性，报告对此的限定正确。

---

## 4. 时钟与分母（采信，附一处补充）

- `ready → measurement_stop`：Arm-2 159.554 s，Q_clean 159.573 s，两臂几乎同时停止，**用 `measurement_stop` 作末端时钟是正确的**。
- 早期共同身份“末更距终点”中位：**62.7649 s vs 1.5366 s**（报告值一致）。改用 `run_end` 作终点则为 **66.4312 s vs 5.7272 s**，方向与量级相同、更保守，结论不变。报告只给 `stop` 口径，建议并列两个（不影响判定）。
- 分段身份分母：Arm-2 50/50/48/45，Q_clean 22/21/20/19，与报告一致；报告已声明边际分段不可配对、只做共同身份配对，做法正确。
- `missing_completion_events.csv` 的 14 行确实落在 560/840/…/4200（280 间隔），Q_clean 另有 1 条 run-end；报告标注为“观察到的关联、非已证原因”，措辞恰当。

---

## 5. 其他证据问题（首版 F2/F3/F4；修订后均已处理，见 §9.2–§9.4）

**F2（表述过度，可修）**：首版 §5 交付清单写 “Independent recomputation | PASS 66/66”。`crosscheck_results.py` 只 import `csv/json/math/pathlib`，只读 `results/` 下的派生表，不触 `events.sqlite3`、`frame_lifecycle_events.csv`、`pair_live.jsonl`。它验证的是“派生表内部加总自洽”，无法发现抽取阶段的错误（例如 sqlite 查询写错）。真正的原始日志复算由本审查提供（§2/§3）。**修订后**：已改名 “derived-table internal consistency”，schema 改为 `gs-a8-cpu-derived-consistency-v1`，计数 70/70，并在报告中明确写“not raw-log recomputation”。

**F3（披露不足）**：首版 `fixtures/real_entry_accept_train.json` 的 `purpose` 声称证明“provider-owned runtime identity summary is non-null … using the same `CameraProvider.accept_train` branch”，但未提及测试用 `__new__` + 手工播种（§1.3）。**修订后**：fixture 已改为真实 `__init__` 构造，显式写 `manual_a7_state_seeding: false`，并记录 `provider_init_has_four_a7_fields` 与空摘要前置断言。

**F4（影响判据）**：首版邻域分母口径未公开对照。**修订后**：§3.2 三估算量与两种末更时钟并列，并明确“均值不得替换总比”。

**已核实无误的项**：`gs_a8_entry.py` 惰性 import 与 `MODES` 一致；`scene_init.patch` 把实现抽成模块级 initializer/summary/ledger helper 供两 provider 复用，属等价重构（`PointCloudProvider` 行为不变）；`diff/diffstat.txt` 与 `diff/*.patch` 行数一致；A7 冻结源未被修改（`diff` 以 `output/stage_sota/gs_a7/source/repo` 为基）；根工作树未被 A8 改动（根 `scene/` 无 `gs_a8_entry.py`）；也未在 A7/A6 运行目录写入任何文件（`find -newermt` 为空）。本轮确无 GPU、无训练、无渲染、无新 hash。

---

## 6. 最小修复要求（首版提出；修订版已全部落地，见 §9.1–§9.4）

按阻断优先级：

1. **初始化归属**（必修）。在 `CameraProvider.__init__` 里补四项，**且**抽成两个 provider 共用的小 helper。
2. **失败不得拖垮整段**（必修）。`a7_runtime_identity` 软失败化，单字段故障不得连带丢弃 `gs_a5/a6/a7` 摘要与全部 CSV。
3. **测试穿过真实构造**（必修）。断言新实例经真实 `__init__` 后调用 `a7_summary()`/`write_a7_train_ledger()` 不抛错。
4. **报告更正**：A8-0 状态、fixture 的 `__new__` 披露、§5 “Independent recomputation” 改名。
5. **报告补充**：§3 并列邻域三口径与两种末更时钟。

A8-0b/0c 的数值与 `undetermined_by_operational_thresholds` 结论不受 F1 影响。

---

## 7. 未做与边界

未启动 ROS 在线会话、未导入 CUDA、未训练/渲染、未新算全量 hash、未重审 A1–A7 的质量结论、未对 A6 Q_clean / A7 Arm-2 的既有数值做新的判断（仅作为本轮的只读输入）。本审查不对是否启动 TB-1 法向消融或其他 GPU 任务表态。

## 8. 网页账户一句

本轮未见任何网页猜想产物（`docs/stage_sota/*hypotheses_web*` 不存在，`docs/web_hypothesis/` 下无本轮驱动日志），因此**没有发生实际账户切换**；本任务也不是网页猜想任务，账户 `Padlo` 的选择与本审查无关。

---

## 9. 修订版定点复核（2026-11-08，仅 F1–F4）

复核范围：只验 F1–F4 的修复与既有功能回归；**不重复**首版已确认有效的数值复算（§2/§3 的 4,313/4,447、0.3187、0.7574 等保持不变，本轮重新运行复算脚本确认这些值未被改动）。仅更新本 review 与 evidence 目录，未改代码/plan/报告。

### 9.1 F1：状态归属与真实写出路径错误隔离 —— **通过**

**共享 initializer。** `scene/__init__.py:95` 新增 `_init_a7_train_state(owner)`；`CameraProvider.__init__` 第 364 行（紧随 `self._flow = flow`，即 `__init__` 的第一条语句）调用它，`PointCloudProvider.__init__` 第 1402 行调用同一个 helper。AST 检查两个 provider 均得到四个字段，且均标记 `calls_shared_initializer = true`。

**真实构造（非 `__new__`）。** 我用真实 `CameraProvider(...)` + `stop_ingest()` 构造：

```
init owns state: True {'_a7_train_events': 0, '_a7_train_rows': [],
                       '_a7_train_seen_md5': set(), '_a7_train_seen_uid': set()}
empty summary events=0, frozen_split_counts={}
ledger: 仅表头（无数据行）
accept increments events: 2, rows: 2  → summary 报 2/2/2
```

**写出路径错误隔离（用户指定核项，非仅 helper 测试）。** 首版 F1 的要害不是 helper 返回值，而是**整段摘要被跳过**。我为此写了 `check_write_path_isolation.py`：它从磁盘读出 `train_slam.py:7124–7190` 的**源码原文**，以原缩进编译后对桩命名空间执行（不是复制一份实现），因此检验的是真实写出语义：

| 检查 | 结果 |
|---|---|
| 真实块被执行 | lines 7124–7190 |
| 故障 provider 仍写出摘要 | `gs_a5_runtime_summary.json`、`gs_a7_runtime_summary.json` 均存在 |
| 故障被隔离到错误字段 | `train_admitted=null` + `train_admitted_error="AttributeError: 'CameraProvider' object has no attribute '_a7_train_rows'"` |
| 同摘要其余字段完好 | `arm`/`filter_mode`/`final_points` 均正确 |
| 健康 provider 行为不变 | `train_admitted` 完整填充、`error=null` |

5/5 PASS（`check_write_path_isolation.log`）。结构上也核实：`a7_runtime_identity_checked(camera_provider)` 在 7126 行，**早于** 7130 行的 `_a5_summary = dict(...)`；runner 内已无任何直接 `camera_provider.a7_summary()` 调用（残留检查：NONE）。因此单字段故障不再产生 F1 那次的“连带跳过 A5/A6/A7 摘要 + 全部 CSV”后果。

另：`_append_accepted_camera` 的裸 `except: pass` 已改为 `rospy.logwarn_throttle(2.0, '[GS-A7] accepted-train row failed: %s', ...)`，异常不再静默（我在 `gs_env` 下确认 `rospy.logwarn_throttle` 可调用）。

### 9.2 F2：表述 —— **通过**

`crosscheck_results.py` 已改名为 derived-table 一致性检查，schema `gs-a8-cpu-derived-consistency-v1`，n=70（原 66 + 4 条 estimand 检查）。报告 §5 表头与正文均写 “Derived-table internal consistency (not raw-log recomputation)”。这与该脚本的真实能力一致（仍只 import `csv/json/math/pathlib`、只读 `results/`）。原始日志的独立复算是本审查 §2/§3 与本轮 `recompute_a8_review.py` 提供的。

### 9.3 F3：fixture —— **通过**

`fixtures/real_entry_accept_train.json` 已改为真实 `__init__` 构造，`manual_a7_state_seeding: false`，`entry_point` 显式列出 `CameraProvider.__init__ -> _append_accepted_camera -> ...`。测试 `scripts/test_gs_a8_entry.py:171` 现在直接 `CameraProvider(keyframe_queue=queue.Queue(), ...)`，全文无 `__new__`。前置断言 `provider_init_owns_a7_state` 与 `provider_init_summary_empty` 补上了首版缺的“构造即空”证据。

一处语义变化值得记录（非缺陷）：fixture 的 `frozen_split_counts` 期望值从 `{"train": 2}` 变为 `{"unknown": 2}`，`fixed40_in_train_events` 从 0 变为 1。原因是新 fixture 不提供 `identity_split_manifest`，`_resolve_frame_split` 返回 `(None, 'legacy_arrival_count')`，故 split 记为 `unknown`；同时它把 `fixedmd5` 作为一个被接纳的 train 帧传入，以验证 `fixed40_in_train_events` 能计到 1。这是对“fixed40 若进入训练分支会被检出”的更严格检查，方向正确；旧期望值仅在“split manifest 存在”时成立。报告中已如实记录，未把 0 改成 1 来掩盖任何东西。

### 9.4 F4：三估算量并列 —— **通过；审查侧解释已按 Planner 裁定更正**

报告 §3.2 现已并列多重总比 0.7574、唯一总比 0.7243、每身份均值比 0.3431，并并列 last-update 到 `measurement_stop` 与 `run_end` 两种时钟；`results/early_estimands.{csv,json}` 提供可复算表。我独立从原始日志复算了新增的邻域末更时钟：

| 窗口 | A2 last→stop | Q last→stop | A2 last→run_end | Q last→run_end |
|---|---:|---:|---:|---:|
| ±1 s | 63.3603 s | 2.8370 s | 67.0266 s | 7.0275 s |
| ±2 s | 59.9305 s | 3.8636 s | 63.5968 s | 8.0541 s |
| ±3 s | 62.7045 s | 3.8636 s | 66.3709 s | 8.0541 s |

与报告逐位一致。两种时钟下 Arm-2 均更差，方向不变。

**本审查 §3.2 的更正（按 Planner 裁定，已写入 §3.2 正文）**：首版把 0.343 写成“换口径后 conjunction 会通过”，这个说法错误 —— 均值比不是总比的另一种分母，而是另一个量（分母身份数 38 vs 18 不同），且会被 Q_clean 早期仅 18/22 个身份的集合构成放大，正是 `plan.md` §20 警示的“新增帧拉低均值”效应。**0.343 不得替换 0.7574 使 conjunction 通过**；连续稀释证据（0.3187 / 0.3493 / 0.3431）保留有效，形式化 conjunction 仍为失败，结论维持 `undetermined_by_operational_thresholds`。

### 9.5 既有功能回归 —— **无回归**

| 检查 | 结果 |
|---|---|
| 首版 14 项是否为 18 项子集 | 是（`comm -23` 无缺失） |
| A7 contract 套件 v1 vs v2 | 20/20 均通过，唯一差异是 `gate_order...` 的计时数值（51437→52023 ns） |
| `PointCloudProvider` 仍拥有 `a7_batch_summary` / `_a7_batches` | 是（未迁移到 `CameraProvider`） |
| `CameraProvider` 无 `a7_batch_summary`（保持原样） | 是 |
| OFF 不构造/不 import、`p1_clean` 零源渲染、`attach_render` 单点接线 | 均通过（v2 日志） |
| A8-0b/0c 既有数值 | 复跑复算：0.318681 / 0.7574257425742574 / 0.7242628039317124 / 0.34307185449396904，**未变** |
| 原始运行数据 | A7/A6 runs 无 20:01 后修改文件 |

### 9.6 复核结论

**F1–F4 全部通过。** A8-0 现可被引用为“运行期身份可测量且单字段故障不拖垮摘要”。A8-0b/0c 的数据结论与 `undetermined_by_operational_thresholds` 维持不变；早期更新稀释为连续证据成立，但按合同口径 conjunction 仍失败，不得以每身份均值替换邻域总比。仍无 GPU 授权含义 —— 本复核不构成下一 GPU 任务批准。

**未做**：未改任何代码/plan/报告，未跑 GPU/训练/渲染/hash，未派代理，未重跑 Coder 的分析生成器。
