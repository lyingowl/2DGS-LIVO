# E-S6-R2 Task-O2a 归因报告：持锁方独立证据与 extend 构成

**状态**：完成（2026-09-27）。对应 `docs/stage6/e_s6_r2_task_o2_prereg.md` §1 的
Task-O2a（低风险前置归因）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**性质**：诊断性。O2a 通过条件为「持锁方被独立证据确认 + extend 构成可分离」，
不以 FPS/lock_wait 数值为通过条件（§BF）。
**预注册**：设计与插桩先于数据采集冻结（commit `269497a`）。
**诊断 run**：`rb_diag003`，2026-09-27 15:48–15:52，sim 时钟，Dynamic01.bag +
FAST-LIVO2 同机，固定窗口 `[T1, T1+60s]`（T1=1790495365.998，T1→end 133.6 s），
1339 条 `[LOCK_PROFILE]`、窗口内 824 条 `[TIMING_SUB]`；完成 1330 迭代
（loss_log 末行）。
**原始产物**：`docs/stage6/s6_rb_diag003_raw_results/`（含分析 JSON）。
**分析**：`scripts/s6_analyze_render_breakdown.py --run rb_diag003 --compare-run rb_diag002`
（结果可复现）。

---

## 1. 插桩与门控（回顾）

- `LockHoldProfile`（`train_slam.py`）：训练线程大锁持有（`train_hold`）、摄入线程
  acquire 等待（`ingest_wait`）与临界区持有（`ingest_hold`）、`extend` 总量与
  `copy_dedup`（GPU→CPU 拷贝 + KD-tree 去重）/`commit`（`extend_xyz` + optimizer
  扩展）拆分；仅 `--enable_render_breakdown` 时创建，默认路径 `None` 无开销。
- `scene/__init__.py`：`PointCloudProvider._process_cloud` 以 `try/finally` 记录等待
  与持有（覆盖早退路径）；`_extend` 三个锚点记录构成。
- 输出：每迭代独立 `[LOCK_PROFILE]` 行（累计计数器），不改 `[TIMING]`/`[TIMING_SUB]`
  格式。

---

## 2. 结果

### 2.1 持锁方守恒三角（§BF P1 的独立证据）

窗口 = `[T1, T1+60s]` 内 824 条 `[LOCK_PROFILE]` 样本（有效覆盖 55.8 s；窗口最后
~4.2 s 无完成迭代，对应 iter1000 评估停顿开始，见 §2.4）：

| 量 | 窗口累计 | 每事件均值 | 守恒对照 |
| --- | --- | --- | --- |
| `train_hold`（训练线程持锁） | 28666 ms / 824 次 | 34.8 ms | `ingest_wait / train_hold = 0.941` |
| `ingest_wait`（摄入线程等锁） | 26980 ms / 848 次 | 31.8 ms | — |
| `ingest_hold`（摄入线程持锁） | 26157 ms / 848 次 | 30.8 ms | `ingest_hold / Σlock_wait = 1.20` |
| `Σ lock_wait`（训练线程逐迭代等待之和） | 21717 ms / 824 次 | 26.4 ms（中位 29 ms，p90 57 ms） | — |
| 摄入线程持锁占用率 | — | — | `ingest_hold / 窗口墙钟 = 46.9%` |

**结论**：摄入线程的持锁总量（26.2 s）覆盖并超过训练线程的等待总量（21.7 s），
超出部分（4.4 s）对应训练线程不在锁等待点的时间；反向的 `ingest_wait`≈`train_hold`
（0.94）。两条守恒关系同时闭合 → **训练线程 `lock_wait` 的持有方是
`PointCloudProvider` 摄入线程**，不再是代码走查推断。且摄入线程持锁约 47% 墙钟，
锁是两个线程的实际串行点。

### 2.2 摄入临界区构成

| 分量 | 窗口累计 | 占 `ingest_hold` | 每次均值 |
| --- | --- | --- | --- |
| `extend`（嵌套） | 24745 ms / 556 次（11 次 noop） | **94.6%** | 44.5 ms |
| 非 extend（pending/EMA gate 等） | 1412 ms | 5.4% | — |

### 2.3 `extend` 内构成（关键发现）

| 分量 | 窗口累计 | 占 `extend` | 每次均值 |
| --- | --- | --- | --- |
| `copy_dedup`（`get_xyz.cpu().numpy()` + KD-tree 去重） | **19452 ms** | **78.6%** | 35.0 ms |
| `commit`（`extend_xyz` + optimizer 状态扩展） | 5278 ms | 21.3% | 9.5 ms（committed） |

**代码佐证**：`_deduplicate` 默认实现（`use_vectorized_dedup=False`）是 **3×3×3 体素
邻域的纯 Python for 循环**，其 docstring 自述「点数上万时会严重占用 CPU/GIL，导致
GPU 空载」；`--use_vectorized_dedup=True` 提供 10–100× 的 numpy 向量化替代（但去重
半径语义不同：约等于 `voxel_size` 而非 `√3·voxel_size`）。当前 runner 未开启该开关，
因此 `copy_dedup` 的 35 ms/次主要由 Python 去重循环贡献，而非 GPU→CPU 拷贝。

### 2.4 FPS 对照登记（§BF 要求，固定评估计划）

`rb_diag002`（归因基线，无 O2a 插桩）与 `rb_diag003`（O2a 插桩）同规格、同输入、
同评估计划（同一 runner 命令；iter1000 评估均发生）：

| 指标 | rb_diag002 | rb_diag003 |
| --- | --- | --- |
| 窗口 FPS 中位 / p10 | 14.2 / 11.2 | 14.1 / 10.8 |
| 窗口 `iter_ms_mean` 中位 | 68.4 ms | 68.4 ms |
| `render` 段中位 / `lock_wait` 中位 / `other` 中位 | 42 / 29 / 0 ms | 45 / 29 / 0 ms |
| T1→end 墙钟 | 133.6 s | 133.6 s |
| 完成迭代（loss_log 末行） | 1340 | 1330 |
| iter1000 评估停顿 | ~50 s（10 个 0 FPS 采样） | ~45 s（10 个 0 FPS 采样，随后 3.2 FPS 恢复） |
| `iter_total` 中位 / p90 / p99 / max | 65.8 / 94.8 / 173.1 / 643.4 ms | 72.8 / 109.1 / 133.0 / 201.5 ms |

**插桩开销**：窗口 FPS 中位（14.2 vs 14.1）与窗口 `iter_ms_mean`（68.4 vs 68.4）
一致，未见可测开销；`iter_total` 的跨 run 分布差异（中位 65.8 vs 72.8 ms）与
`rb_diag001`（65.2 ms）同量级，属单 run 采样/负载波动，按 §BC/§BF 只能记为
「未见明显额外开销」，不构成严格因果证明。**评估停顿（iter1000，约 45–50 s）在两臂
相同存在，窗口内 FPS/中位数会掩盖该停顿，本报告按要求给出完整墙钟/停顿/尾延迟，
不得把窗口 FPS 中位当作端到端吞吐。**

---

## 3. 结论

1. **持锁方独立确认**：`ingest_hold`（26.2 s）≥ `Σlock_wait`（21.7 s），
   `ingest_wait` ≈ `train_hold`（0.94）——`lock_wait` 由摄入线程持锁解释，
   §BF P1 的独立证据要求满足。
2. **构成明确**：`ingest_hold` 的 94.6% 是 `extend`；`extend` 的 78.6% 是
   `copy_dedup`（35 ms/次），其中代码证据指向默认的纯 Python 去重循环为主因；
   `commit`（张量/optimizer 扩展）仅 21.3%（9.5 ms/次）。
3. **O2b 方向**（按数据）：
   - **首选 D1（预注册 §2.1）**：把 `copy_dedup` 移出锁（epoch + 提交时重检），
     目标是把 `ingest_hold` 从 ~26.2 s 降到 ~6.7 s；
   - **并行候选（既有开关消融）**：`--use_vectorized_dedup=True` 可大幅压缩去重
     本身，但改变去重半径语义，必须过重复率/点数/质量守卫（预注册 §2.2/§2.3）；
   - **粗估**（不是承诺）：若 `copy_dedup` 被消除，窗口内 `lock_wait` 均值从
     ~26.4 ms 降至 ~8–10 ms 量级、迭代从 ~68 ms 降至 ~50 ms 量级，具备逼近
     18 FPS 工程目标的空间；O2b 必须以实测与并发测试判定。
   - **O2a 完成条件双满足**：持锁方已独立确认、extend 构成可分离。**GO** 启动
     O2b（按预注册 §2.2–§2.4 交付并发测试、质量守卫与固定评估计划的 FPS 对照）。

---

## 4. 残余疑点与限制

1. **`copy_dedup` 未再拆分**（GPU→CPU 拷贝 vs KD-tree 去重）；代码与 docstring 指向
   去重循环为主因，但未逐项计时；O2b 应补 `copy_ms`/`dedup_ms` 子锚点。
2. **守恒超额 4.4 s**：摄入持锁期间训练线程并非总在等待点（迭代后处理/发布阶段），
   故 `ingest_hold > Σlock_wait`；这不影响持有方归属，但比例不能严格为 1。
3. **单 run、单机、单 bag**：外部效度限制与 run001/run002 一致；评估停顿不进入
   窗口差分，窗口有效覆盖 55.8 s。
4. **整数 ms 分辨率**与 `ingest_wait` 每次仅 ~32 ms 的分布；`[LOCK_PROFILE]` 行仅
   在 verbose+breakdown 下输出，默认路径无数据。

---

## 5. §8 固定模板执行反馈

```text
步骤编号与状态：
  E-S6-R2 Task-O2a（持锁区间归因插桩 + rb_diag003 + 归因）：完成；O2b GO。
假设（可证伪）：
  H1：rb_diag001/002 的 lock_wait 29 ms 由摄入线程 extend 临界区持有；
      copy_dedup 与 commit 可分离。
  可证伪点：守恒关系不闭合（|Δingest_hold−Σlock_wait| 远大于噪声）或 extend 构成
  不可分离。实测：守恒闭合（1.20 与 0.94），构成可分离——H1 成立。
唯一变量与对照组：
  变量：O2a 插桩（门控）。对照：rb_diag002（同规格无插桩）；rb_diag001 作旁证。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机，sim 时钟，T1+60s 窗口，824 迭代；
  离线 smoke 仅验证插桩可用性，不作为归因证据。
实施任务：
  代码：LockHoldProfile + 训练侧/摄入侧插桩；分析脚本守恒核对。
  实验：rb_diag003 全量 run（2026-09-27 15:48–15:52）。
产物路径：
  train_slam.py；scene/__init__.py；scripts/s6_analyze_render_breakdown.py；
  docs/stage6/s6_rb_diag003_raw_results/；本报告。
通过/失败/无结论门槛：
  诊断性；完成条件=持锁方独立确认+构成可分离（已满足）。不设 FPS/lock_wait 通过线。
边界条件与预期失败模式：
  预期失败：守恒不闭合→登记不可归因；实测闭合。
实际结果：
  train_hold 28.7s/824；ingest_wait 27.0s/848（/train_hold=0.94）；
  ingest_hold 26.2s/848（/Σlock_wait=1.20，占用率 46.9%）；extend 占 ingest_hold
  94.6%；copy_dedup 占 extend 78.6%（35ms/次）、commit 21.3%（9.5ms/次）；
  插桩无可见开销（窗口 FPS 14.2 vs 14.1，iter_ms_mean 68.4 vs 68.4）。
阶段性结论（含反证和残余疑点）：
  可确证：lock_wait 的持有方=摄入线程；extend 内 copy_dedup 为主项；
  O2b 的 D1 与向量化去重两候选都有数据支持。
  残余疑点：copy_dedup 内部未拆分；单 run；评估停顿需在 O2b 对照中固定。
下一步决策：
  启动 O2b：先补 copy/dedup 子锚点；对 D1（锁外去重+epoch 重检）与
  --use_vectorized_dedup 做单项消融；并发一致性测试与质量守卫按预注册 §2；
  最终验收与 18 FPS 判定属 E-S6-R2 阶段 3，不在本任务。
论文证据更新：无（诊断性任务）。
```

---

## 6. 附录：关键文件与行号

| 内容 | 位置 |
| --- | --- |
| `LockHoldProfile` | `train_slam.py:509-570` |
| 训练侧持锁记录（进入 2429 / 退出 3076） | `train_slam.py:2429, 3076` |
| `[LOCK_PROFILE]` 输出 | `train_slam.py:3061` |
| 摄入侧等待/持有（try/finally；wait 721 / hold 764） | `scene/__init__.py:716-764` |
| `_extend` copy_dedup/commit 拆分 | `scene/__init__.py:829-880`（record 839/865） |
| 默认去重实现（纯 Python 循环） | `scene/__init__.py:910-997`（`_deduplicate`） |
| 分析脚本守恒核对 | `scripts/s6_analyze_render_breakdown.py`（`LOCK_PROFILE`/`lock_profile_window`） |
| 预注册设计 | `docs/stage6/e_s6_r2_task_o2_prereg.md` |
| 归因原始产物 | `docs/stage6/s6_rb_diag003_raw_results/` |
