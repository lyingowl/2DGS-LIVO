# E-S6-R2 Task-O2b 预注册设计（锁外去重 + 原子提交 / 向量化去重）

**状态**：预注册冻结（2026-09-27），先于 O2b 代码与对照 run。
**性质**：E-S6-R2 阶段 2 的优化实现设计（单项消融），**不改判原 H6、不重开阶段 6、
不解锁阶段 7、不写入 `docs/paper_evidence.md`**。
**依据**：`plan.md` §12.7.6（Task-O2b 约束）、`research/archive/legacy/review_history.md` §BG（O2a 部分支持 +
三条实施前约束）、`docs/stage6/e_s6_r2_task_o2_prereg.md`（O2a/O2b 框架）、
`docs/stage6/e_s6_r2_task_o2a_report.md`（守恒与构成数据）。

---

## 0. §BG 约束响应

### 0.1 4.4 s 守恒差额的解释（§BG 约束 1，先于实施登记）

用 rb_diag003 窗口内 **逐迭代配对**（连续 `[LOCK_PROFILE]` 样本各对应一个训练周期，
并与该迭代的 `[TIMING_SUB] lock_wait` 配对；`gap_closure_per_iteration()`）：

| 量 | 逐迭代均值 |
| --- | --- |
| 训练周期 `period` | 67.7 ms |
| Δ`train_hold`（训练持锁） | 34.8 ms |
| `lock_wait`（训练等锁） | 26.4 ms |
| 训练非锁时间 `nonlock = period − Δtrain_hold − lock_wait` | **6.6 ms** |
| Δ`ingest_hold`（摄入持锁） | 31.8 ms |
| 超额 `excess = Δingest_hold − lock_wait` | **5.4 ms** |
| `excess ≤ nonlock + 2 ms` 的迭代占比 | **70.7%（823 对）** |

**解释**：窗口差额 4.44 s = 823 × 5.4 ms（与窗口汇总 26157−21717=4440 ms 一致）。
摄入线程可以在训练线程处于**非锁阶段**（迭代后处理/发布/日志等，均值 6.6 ms/迭代，
总计 5.43 s）时持锁，这部分重叠不属于训练等待，因此计入 `ingest_hold` 而不计入
`Σlock_wait`。观测超额（4.44 s）被非锁预算（5.43 s）覆盖；剩余约 29% 的迭代超出
逐迭代界，来自跨迭代边界的摄入事件（848 次摄入持锁 vs 824 次训练迭代）、多次摄入
重叠单次迭代与累计差分边界。**该差额不构成另一未知持有者的证据；守恒口径在 O2b
中以「同一三角 + 非锁预算界」复核（§2.2）。**

### 0.2 O2a 状态

按 §BG，O2a 记为**部分支持/守恒未达预注册 10% 误差线**（20.4%）；O2b 在本文件冻结后
实施，通过条件不得只含 FPS/lock_wait（§2.3）。

---

## 1. 优化候选（两个单项消融臂，分别测量）

### Arm V：`--use_vectorized_dedup`（既有开关，配置级）

- 用 numpy 体素哈希（O(N log M)，无 Python 循环）替换默认 3×3×3 三重循环；
  `copy_dedup`（35.0 ms/次，占 extend 78.6%）预计大幅下降。
- **语义差异必须验证**：向量化版只检查点自身体素（半径 ≈ `voxel_size`），默认版做
  3×3×3 邻域（≈ √3·voxel_size）；重复率与质量需对照（§2.3）。

### Arm D：`--lockfree-dedup`（代码级，锁外去重 + epoch 重检）

- 流程（三段）：
  1. **锁内（短）**：pending 累积、EMA gate、达到阈值时取批、**锁内快照**
     `get_xyz.cpu().numpy()` 与 `map_epoch`（GPU 拷贝必须在锁内，避免与训练线程的
     optimizer/CUDA 操作并发）；
  2. **锁外**：`_deduplicate(snapshot, batch)`（KD-tree/循环去重离开临界区）；
  3. **锁内（原子提交）**：若 `map_epoch` 未变 → 直接 `extend_xyz` 提交；若已变
     （训练线程 densify/prune/merge 或其它结构变更）→ **用当前地图重做去重**（精确）
     后提交；全程与训练大锁互斥。
- `map_epoch`：`GaussianModel` 的结构变更方法（`extend_xyz`/`densify_and_prune`/
  `prune_points`/`merge_close_points*`/`create_from_pcd`）自增；optimizer 原地更新
  xyz 不改变点集，不触发重检（去重半径 5 cm 远大于优化漂移）。
- **回退**：默认 `False` 走原「锁内拷贝+去重+提交」，无行为变化。
- 每个 extend 记录 `copy_ms`/`dedup_ms` 拆分与 `recheck_n` 计数（扩展
  `[LOCK_PROFILE]` 行，保持旧字段前缀不变，旧日志仍可解析）。

---

## 2. 验证协议（实现后执行）

### 2.1 并发一致性测试（§BG 约束 3）

`scripts/test_lock_snapshot_consistency.py`（真实 `GaussianModel`，GPU）：
- 摄入线程以 Arm D 流程处理合成点云（含已存在点的精确副本 + 新点）；
- 训练线程在同一锁下并发执行 `optimizer.step()`（随机梯度原地更新）、周期性
  `extend_xyz`（模拟 densify 追加）与 `prune_points`（结构缩减）；
- 断言：①最终地图**无精确重复点**（重复副本未被追加）；②点数守恒
  `initial + Σingest_appended + Σtrain_appended − Σpruned == current`；
  ③每个 optimizer state/param 的长度与 `get_xyz` 一致；④无异常；⑤`map_epoch` 单调；
  ⑥`recheck_n > 0`（重检路径被实际触发）。
- 失败即回退 Arm D（配置默认关，代码保留原路径）。

### 2.2 守恒口径（§BG 约束 2）

对照 run 用与 O2a 相同的分析脚本核对同一守恒三角：
`ingest_hold / Σlock_wait`、`ingest_wait / train_hold`、`extend / ingest_hold`、
`copy_dedup + commit / extend`，并附 §0.1 的逐迭代非锁预算界
（`excess ≤ nonlock + 2 ms` 占比）；优化后 `ingest_hold / Σlock_wait` 仍应落在
「非锁预算可解释」范围内，否则登记异常。

### 2.3 通过条件（不得只看 FPS/lock_wait）

1. 并发一致性测试 6/6 通过；
2. 守恒三角复现且未出现新持有者（§2.2）；
3. 质量守卫：与基线（rb_diag003）同评估计划的在线对照中，loss/点数轨迹无异常；
   Arm V 额外报告重复率与去重半径语义差异，若重复率上升超出登记范围则回退；
4. `lock_wait`/`Σlock_wait` 相对基线下降（开发对照）；`T1→end` 墙钟、完成迭代数、
   iter1000 评估停顿、`iter_total` 尾延迟（p90/p99/max）按 §BF 完整报告；
5. **18 FPS 判定属 E-S6-R2 阶段 3 正式验收（≥2 run），不属 O2b 通过条件。**

### 2.4 对照 run 规格

| 臂 | run-id | 命令差异 |
| --- | --- | --- |
| 基线 | `rb_diag003`（已有） | 同 rb_diag001/002 |
| V | `rb_optim_v001` | + `--use_vectorized-dedup`（runner 透传） |
| D | `rb_optim_d001` | + `--lockfree-dedup`（runner 透传；vectorized 保持默认 off，隔离变量） |

均为 sim 时钟、Dynamic01.bag + FAST-LIVO2 同机、`--verbose-logs --render-breakdown
--no-rviz`、T1+60 s 固定窗口、同评估计划。

---

## 3. 产物与回滚

| 产物 | 内容 |
| --- | --- |
| `scene/gaussian_model.py` | `map_epoch` 自增 |
| `scene/__init__.py` | `--lockfree-dedup` 流程 + `copy_ms`/`dedup_ms`/`recheck_n` |
| `train_slam.py` | CLI 参数与 runner 透传 |
| `scripts/test_lock_snapshot_consistency.py` | 并发一致性测试 |
| `scripts/s6_run_online.py` | `--vectorized-dedup`/`--lockfree-dedup` 透传 |
| `docs/stage6/s6_optim_v001_raw_results/`、`s6_optim_d001_raw_results/` | 对照原始产物 |
| `docs/stage6/e_s6_r2_optimization_results.md` | 优化前后对比、守恒复核、质量守卫、尾延迟 |

回滚：两个开关默认关；Arm D 保留原临界区路径；Arm V 仅配置切换。
