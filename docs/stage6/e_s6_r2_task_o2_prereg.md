# E-S6-R2 Task-O2 预注册设计（`other` 归因后的锁优化）

**状态**：预注册冻结（2026-09-27），实施前冻结；本文件先于 O2a 数据采集提交。
**性质**：E-S6-R2（路径 2，优化 + 验收轮）阶段 2 的预注册设计；诊断/优化轮，
**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。
**依据**：`plan.md` §12.7.6（阶段 1 归因完成，commit `dbe7079`，review §BF 接受）、
`docs/stage6/e_s6_r2_optimization_plan.md` Task-O2（含 §BF 约束）、
`docs/stage6/e_s6_r2_attribution_report.md`（`lock_wait` 29 ms 占 render 69%）。

---

## 0. §BF 约束 → 设计映射（必须逐条满足）

| §BF 约束 | 本设计的满足方式 |
| --- | --- |
| P1：锁持有者与机制仍非独立证据 | **Task-O2a**：新增 `LockHoldProfile`，在训练线程大锁与摄入线程 `_process_cloud`/`_extend` 内部逐线程累计持锁/等待时长，用守恒关系独立核对 `lock_wait` 的持有方（不依赖 `[EXTEND]` 限流日志） |
| P1：移锁方案的快照一致性风险 | **Task-O2b**：定义 epoch/版本 + 提交时重检（recheck）机制；锁外计算、锁内原子提交；预注册并发测试（重复率/点数轨迹/optimizer state/异常） |
| P2：启动阈值不一致 | 统一为 **≥10 ms**（归因实测 29 ms，满足；本设计不再使用其他阈值） |
| P1：FPS 对照须固定评估计划 | §4 冻结对照方法：固定评估调度、完整墙钟/停顿/尾延迟/完成迭代数，禁止只报稳态 FPS 中位；开发 run 与正式验收分离 |
| §BE：不预设固定收益 | 本设计不设「必须降低 X ms / 必须达 18 FPS」的 O2a/O2b 通过线；18 FPS 只属于 E-S6-R2 阶段 3 验收 |
| §BE：单项消融与质量守卫 | O2b 改动隔离验证；并发测试 + 固定预算 replay 质量/点数对照 |

---

## 1. Task-O2a：持锁区间归因插桩（低风险前置，本轮实施）

### 1.1 目标

独立回答「`lock_wait` 的持有方是谁」并拆分持锁区间构成，为 O2b 的范围提供数据：

1. 训练线程大锁持有时长（`train_hold`）与摄入线程等待（`ingest_wait`）的守恒；
2. 摄入线程持锁时长（`ingest_hold`）与训练线程 `lock_wait` 的守恒；
3. `ingest_hold` 内 `extend`（嵌套）与非 extend 段（pending/EMA gate）占比；
4. `extend` 内 GPU→CPU 拷贝 + KD-tree 去重（`copy_dedup`）与提交 `extend_xyz`
   （`commit`）占比。

### 1.2 实现规格

- 新增 `LockHoldProfile`（`train_slam.py`，`IterSubProfile` 之后）：线程安全累计计数器，
  `snapshot()` 返回副本，仅在 `--enable_render_breakdown` 时创建（默认路径无对象、
  无开销）。
- 训练侧：`with gaussians_lock:` 进入后记 `_ts_train_hold0`，块结束前
  `record_train_hold(now - _ts_train_hold0)`（块内无 `continue/return/break`，已核验）。
- 摄入侧（`scene/__init__.py`，`PointCloudProvider`）：
  - `_process_cloud`：acquire 前 `_t_wait0`，进入后 `record_ingest_wait`；
    整个临界区用 `try/finally` 包夹，退出时 `record_ingest_hold`（覆盖早退路径）；
  - `_extend`：入口/去重后/提交后三个锚点，`record_extend(total, copy_dedup, commit,
    committed)`；去重后为空计 `noop`。
  - 构造参数新增 `lock_profile=None`（默认 None，行为不变）；仅在在线
    `PointCloudProvider(...)` 处传入；`ReplayPointCloudProvider` 本轮不插桩。
- 输出：每迭代在既有 verbose 块内追加一行独立格式
  `[LOCK_PROFILE] train_hold_ms=… train_hold_n=… ingest_wait_ms=… ingest_wait_n=…
  ingest_hold_ms=… ingest_hold_n=… extend_ms=… extend_n=… extend_noop_n=…
  extend_copy_dedup_ms=… extend_commit_ms=…`（累计值 + 单调墙钟时间戳由 `[WARN] [ts]`
  前缀给出）。不改 `[TIMING]`/`[TIMING_SUB]` 格式（避免破坏既有解析器）。
- 训练侧「读/写」拆分复用现有 `[TIMING]` 子段（render/backward/densify/optstep 均在
  锁内、已有计时），不重复插桩。

### 1.3 诊断 run 规格（rb_diag003）

- 与 rb_diag001/002 完全同规格：`scripts/s6_run_online.py --run-id rb_diag003
  --mode full --clock-mode sim --verbose-logs --render-breakdown --no-rviz`；
  Dynamic01.bag + FAST-LIVO2 同机；固定 `[T1, T1+60s]` 窗口。
- 1 次 run（归因性质，不要求可重复性）。

### 1.4 分析方法（分析脚本扩展）

`scripts/s6_analyze_render_breakdown.py` 新增 `[LOCK_PROFILE]` 解析与窗口差分：

- Δtrain_hold / Δingest_wait / Δingest_hold / Δextend / Δcopy_dedup / Δcommit（窗口内
  累计差分）与计数；
- 守恒核对（§BF P1 的独立证据）：
  1. `Σ lock_wait`（窗口内逐迭代中位数之和/总量）与 `Δingest_hold`；
  2. `Δingest_wait` 与 `Δtrain_hold`；
  3. `Δextend` 与 `Δingest_hold`；
  4. `Δcopy_dedup + Δcommit` 与 `Δextend`。
- 报告比率与残差；摄入线程持锁占用率 `Δingest_hold / 窗口墙钟`。

### 1.5 完成条件（不设固定收益）

- **持锁方被独立证据确认**：守恒关系闭合（相对差 ≤ max(10 ms, 10%)），或如实登记
  「守恒不闭合/机制仍不确定」并给出残差量级；
- **extend 内构成可分离**：`copy_dedup` 与 `commit` 占比可报；
- 无论结果如何，O2a 都不以 FPS/lock_wait 数值作为通过条件（§BF）。

---

## 2. Task-O2b：锁外去重 + 原子提交设计（预注册，待 O2a 数据后实施）

### 2.1 候选机制（实施前按 O2a 数据二选一或组合）

**D1（首选）：epoch + 提交时重检**
- 维护 `map_epoch`：任何改变 `GaussianModel` 张量长度/内容的操作在锁内自增
  （extend、densify prune、merge、dynamic prune）。
- 摄入线程：锁内仅快照 `(map_epoch, xyz_ref)`（不做 CPU 拷贝）→ 锁外
  GPU→CPU 拷贝 + KD-tree 去重 → 重新 acquire → 若 `map_epoch` 未变，
  直接原子提交（`extend_xyz` + optimizer 扩展）；若已变，**对当前地图重做去重**
  （精确语义）后提交。
- 正确性：提交时去重结果基于训练不再并发的时刻；锁内提交与训练大锁互斥。
- 预期收益：把拷贝 + KD-tree（O2a 测得的 `copy_dedup`）移出临界区；epoch 变化时
  的重复去重由 densify/prune 频率决定（默认每 `densification_interval` 次迭代）。

**D2（备选，仅当 D1 重检过频）**：提交时仅对「自快照以来新增点」增量重检
（维护追加日志）；删除不产生重复，精度与 D1 等价的前提是追加日志完整——
需额外单元测试证明。

**禁止**：不做任何「无版本校验的锁外快照直接提交」；不启动不存在的异步化路径。

### 2.2 并发一致性测试（O2b 必须交付，独立于性能）

新增 `scripts/test_lock_snapshot_consistency.py`（离线、GPU 可用时运行）：

1. **重复率**：提交后验证任一新点与提交时刻地图中既有最近邻距离 ≥ `dedup_radius`
   （在去重实现语义内为零重复）；
2. **点数轨迹**：`points(t) == initial + Σ committed − Σ pruned`，记录逐检查点轨迹；
3. **optimizer state**：对每个 param group/state，张量长度 == `get_xyz` 长度；
4. **异常**：并发窗口内不抛异常/不触发索引错位；
5. **epoch 单调性**与「重检触发次数/比例」统计；
6. 训练线程与摄入线程并发压力（≥30 s 或 ≥固定迭代数），固定 seed 与输入。

### 2.3 质量守卫与消融

- 固定预算 replay 对照（归因前 vs O2b）：点数轨迹、PSNR/SSIM、异常——O2b 只改
  去重计算位置，接受点集应与归因前语义一致；若出现差异，登记并回滚。
- 单项消融：O2b 单独上线，不与其他优化（如 densify 阈值、SH 降阶）同轮改动。
- 若 O2a 显示 `commit`（张量/optimizer 扩展）才是主项，则 D1/D2 收益有限，
  转方案 B 的 optimizer 扩展优化评估（需另立预注册）。

### 2.4 FPS 对照方法（§BF，冻结）

- 两臂固定同一评估计划：相同 `--test_iterations`/`--save_iterations`/
  `--loss_log_interval`/verbose/breakdown 设置与相同输入 bag；
- 报告：完整墙钟时长、完成迭代数、评估停顿（iter1000）次数与时长、逐迭代
  `iter_total` 尾延迟（p90/p99/max）、5 s FPS 序列（含 0 值停顿）；
- **禁止**只报窗口稳态 FPS 中位；开发对照 run 与 E-S6-R2 阶段 3 正式验收分离；
- O2b 通过条件：并发测试全过 + 质量守卫通过 + `lock_wait` 降低（对照 dev run），
  **不以「达到 18 FPS」作为 O2b 通过条件**（18 FPS 属阶段 3 验收）。

---

## 3. 不变量与边界

- 所有新代码受诊断门控（O2a）；O2b 改动必须保持默认行为与训练语义等价，不得
  降低 map 接受语义。
- 阶段 6 维持「已关闭（未通过）」，H6 未通过；E-S6-R2 结果不追认、不覆盖原负结果。
- 动态体素无结论与发布内容为空的问题独立存在，不被本设计触及。
- 外部效度限制（单机/单 bag/sim-time/同机租户未隔离满载/批量为 1 窗口）全程保留。

---

## 4. 产物清单

| 阶段 | 产物 |
| --- | --- |
| O2a（本轮） | `train_slam.py`（`LockHoldProfile` + 训练侧插桩）、`scene/__init__.py`（摄入侧插桩）、`scripts/s6_analyze_render_breakdown.py`（`[LOCK_PROFILE]` 解析与守恒）、`docs/stage6/s6_rb_diag003_raw_results/`、`docs/stage6/e_s6_r2_task_o2a_report.md` |
| O2b（后续） | `scene/__init__.py`（epoch + 锁外去重 + 原子提交）、`scripts/test_lock_snapshot_consistency.py`、对照 run 原始产物、`docs/stage6/e_s6_r2_optimization_results.md` |

## 5. 回滚

- O2a 插桩为门控诊断，出问题只需关闭 `--enable_render_breakdown`；
- O2b 保留原「锁内拷贝 + 去重」路径为回退分支（配置开关），并发测试失败即回滚。
