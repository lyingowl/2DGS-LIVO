# E-S6-R2 Task-O2b 优化结果报告（锁外去重 / 向量化去重单项消融）

**状态**：完成并**按 review §BH 复审降级/补充**（2026-09-27）。对应
`docs/stage6/e_s6_r2_task_o2b_prereg.md` 的两个单项消融臂；**不改判原 H6、不重开
阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。
**性质**：E-S6-R2 阶段 2 的**开发对照**（每臂 1 次 run）；**不构成阶段 3 正式验收**。
**结论（摘要，按 §BH 降级）**：**Arm D（`--lockfree_dedup`）可接受为开发对照完成**——
并发一致性 6/6、同一守恒口径的**聚合关系**成立（未覆盖质量见 §3.1）、匹配迭代质量
未见病态退化（单 run，不构成训练语义等价证明）、`lock_wait` 中位 30→0 ms、稳态
FPS 13.9→17.2、同墙钟完成迭代 1320→1770（+34%）。**收益为单 run 开发对照，不得写成
可重复因果结论**；**仍低于 18 FPS 工程目标**，阶段 3 判定待 Planner/用户。
**Arm V（`--use_vectorized_dedup`）不通过**：先修出预存在崩溃 bug（独立代码修复，
§7），修正后仍因去重半径语义差异导致地图膨胀（274 K vs 基线 ~45 K 点）与 FPS 回退
（11.8），质量守卫拒绝。
**预注册**：设计冻结于 `docs/stage6/e_s6_r2_task_o2b_prereg.md`（先于实施）。

---

## 1. 运行清单

| 臂 | run-id | 时间 | 关键参数 | 有效样本 |
| --- | --- | --- | --- | --- |
| 归因基线（O2a 引用） | `rb_diag003` | 09-27 15:48 | `--verbose-logs --render-breakdown` | 824 |
| **配对基线（对照）** | `rb_diag004` | 09-27 20:23 | 同上 | 828 |
| Arm V（修复前，bug 证据） | `optim_v001` | 09-27 20:10 | `+ --vectorized-dedup`（预存在 IndexError） | 64 次报错 |
| Arm V（修复后） | `optim_v002` | 09-27 20:17 | `+ --vectorized-dedup` | 706 |
| **Arm D** | `optim_d001` | 09-27 20:13 | `+ --lockfree-dedup`（vectorized 关） | 779 |

原命令：`scripts/s6_run_online.py --run-id <id> --mode full --clock-mode sim
--verbose-logs --render-breakdown [--vectorized-dedup|--lockfree-dedup] --no-rviz`；
sim 时钟、Dynamic01.bag + FAST-LIVO2 同机、T1+60 s 窗口、同评估计划。
原始产物：`docs/stage6/s6_{rb_diag003,rb_diag004,optim_v001,optim_v002,optim_d001}_raw_results/`
（含各自 `*_breakdown.json`，可用 `scripts/s6_analyze_render_breakdown.py` 复算）。

---

## 2. 性能对照（配对基线 rb_diag004 vs Arm D optim_d001）

| 指标 | 基线 | Arm D | 变化 |
| --- | --- | --- | --- |
| 稳态 FPS 中位（非零采样） | 13.9 | **17.2** | +24% |
| 窗口 FPS 中位（含停顿采样） | 13.9 | 17.1 | +23% |
| T1→end 墙钟 | 133.6 s | 133.5 s | 同 |
| 完成迭代（loss_log 末行） | 1320 | **1770** | +34% |
| 总吞吐（含 iter1000 评估停顿） | 9.88 /s | **13.26 /s** | +34% |
| `lock_wait` 中位 / p90 | 30 / 58 ms | **0 / 10 ms** | −30 ms |
| `render` 段中位 | 45 ms | 24 ms | −21 ms |
| `iter_total` 中位 / p90 / p99 / max | 71.1 / 98.4 / 111.1 / 138.1 ms | **43.0** / 82.8 / 98.7 / 110.9 ms | 中位 −28 ms |
| iter1000 评估停顿（0 FPS 采样 / 时长） | 9 / 40.2 s | 8 / 35.3 s | 两臂均存在 |

**停顿口径（§BF/§BG）**：两臂的 iter1000 评估均发生；Arm D 因更快，评估停顿落入
`T1+60 s` 窗口内，故窗口 FPS 中位被 0 采样拉低，窗口有效计时覆盖仅 42.3 s（基线
56.2 s）。**因此以「同墙钟完成迭代数/总吞吐」和「非零稳态 FPS」为主判据**，不把
某一窗口中位数当端到端吞吐。

---

## 3. 守恒三角复核（§BG 约束 2；按 §BH 降级表述）

| 比值 | 基线 rb_diag004 | Arm D optim_d001 | 说明 |
| --- | --- | --- | --- |
| `ingest_hold / Σlock_wait` | 1.199 | 1.302 | 均 >1；差额见 §3.1 |
| `ingest_wait / train_hold` | 0.944 | 0.736 | D 的摄入等待相对训练持锁下降 |
| `extend / ingest_hold` | 0.951 | **3.85** | **语义变化**：去重移出临界区后 extend 工作量大于持锁量，非异常，不可作性能比值 |
| `copy_dedup + commit / extend` | 1.00 | 1.00 | 定义闭合 |
| `commit / extend` | 0.218 | 0.197 | |
| 摄入持锁占用率 | 47.3% | **8.6%** | 临界区压力大幅下降 |

**§BH 约束的定量补充（`gap_closure_per_iteration`，827/778 对）**：

| 逐迭代指标 | 基线 | Arm D |
| --- | --- | --- |
| `excess ≤ nonlock` 覆盖率（tol 0 / 1 / 2 / 5 ms） | 56.8 / 63.6 / **71.0** / 85.2% | 56.3 / 57.6 / **58.5** / 61.2% |
| 聚合超额 `Σexcess` vs 聚合非锁预算 `Σnonlock` | 4413 ≤ 5417 ms（covered） | 867 ≤ 4044 ms（covered） |
| 非锁预算为负的配对（采样边界伪影） | 35.3% | 43.7% |
| **有效配对的未覆盖量** `Σ_{n≥0}max(0,e−n)` | **217 ms（占超额 4.9%；占窗口 0.4%）** | **0 ms（0.0%）** |
| 单区间含 >1 次摄入持锁事件 | 1.5% | 9.1% |

**降级表述（§BH）**：两臂的**聚合**关系（窗口超额 ≤ 训练非锁预算）成立；但逐迭代
+2 ms 覆盖率仅 58.5–71.0%，其余主要来自「非锁预算为负」的采样边界配对（35–44%）
与多事件区间（1.5–9.1%）。**不能写成「守恒三角已充分复现」**；正确表述为
「聚合关系成立，逐迭代闭合受采样边界粒度限制，未覆盖量基线 217 ms、Arm D 0 ms」。
Arm D 的多事件区间占比更高（去重移出后单次 extend 跨两次持锁/更长区间），属结构性
差异而非新持有者。

### 3.1 工作负载等价性核查（§BH「优化是否改变了工作量」）

同窗口 `[PC_STATS]` 累计计数差分（可比较的同源 bag/采样器）与 `[EXTEND]` 记录：

| 窗口内量 | 基线 rb_diag004 | Arm D optim_d001 | 归一化（/窗口有效秒） |
| --- | --- | --- | --- |
| PC_STATS `dq`（出队点数云） | 955 | 812 | 17.0 /s vs 19.2 /s |
| PC_STATS `proc`（处理点数云） | 839 | 754 | 14.9 /s vs 17.8 /s |
| `[EXTEND]` 次数 / 接受点数 | 588 / 30180 | 572 / 28558 | 10.5 /s vs 13.5 /s；537 /s vs 675 /s |
| 接受点/次 extend | 51.3 | 49.9 | −2.7% |
| `loss_skip` / `samp_empty` / `ext_off` | 72 / 0 / 0 | 30 / 0 / 0 | 输入自适应门控 |
| `queue_full` / `low_motion` / `merge`（日志计数） | 11 / 57 / 1 | 11 / 56 / 1 | 同量级 |

**结论**：两臂使用同一 bag/采样器；**单次 extend 接受点数相当（−2.7%）**，Arm D 的
单位时间摄入量反而更高（与其更高的迭代率一致），**未发现 Arm D 通过减少摄入工作量
获得加速的证据**。**残余不确定性**：单 run、窗口有效覆盖不同（56.2 s vs 42.3 s），
`loss_skip` 差分受 EMA 状态影响；不能用本表做严格统计排除（§BH）。

---

## 4. extend 工作分解（窗口累计）

| 分量 | 基线 | Arm D |
| --- | --- | --- |
| `extend` 总工作 | 25257 ms | 13969 ms |
| `copy`（GPU→CPU 快照/拷贝） | 223 ms（0.9%） | 129 ms（0.9%） |
| `dedup`（KD-tree/循环去重） | 19506 ms（77.2%） | 11084 ms（79.3%） |
| `commit`（`extend_xyz`+optimizer） | 5513 ms（21.8%） | 2757 ms（19.7%） |
| `dedup` 所在位置 | 临界区内 | **临界区外** |
| `recheck_n`（epoch 重检触发） | 0 | 4 |

- 确认 O2a 残余疑点：`copy` 仅 ~0.9%，**去重本身是 extend 主项**（此前合并计时）。
- Arm D 将 79% 的去重工作移出 `gaussians_lock`；epoch 重检在在线 run 中真实触发
  （4 次），提交仍与训练大锁原子互斥。

---

## 5. 并发一致性测试（§BG 约束 3）

`scripts/test_lock_snapshot_consistency.py`（真实 `GaussianModel` + 训练/摄入双线程
并发）：**ALL PASS**

| 检查 | 结果 |
| --- | --- |
| 提交点精确重复点（min dist < 1e-9） | **0** |
| 点数守恒 `initial + appended − pruned == current` | 200 + 2636 − 231 == 2605 ✓ |
| optimizer state/param 长度 == xyz 长度 | 0 违例 |
| 线程异常 | 0 |
| `map_epoch` 单调 | ✓ |
| epoch 重检触发 | `recheck_n = 2 > 0` ✓ |

另：既有 `scripts/test_s6_metrics.py`、`scripts/test_s6_lock_profile.py` 全过；
两个新脚本已入库可复跑。

---

## 6. 质量守卫（匹配迭代对照，基线 vs Arm D）

| 迭代 | 基线 points / loss / PSNR | Arm D points / loss / PSNR |
| --- | --- | --- |
| 300 | 21802 / 0.160 / 16.77 | 19398 / 0.151 / 16.88 |
| 600 | 18472 / 0.211 / 15.46 | 16100 / 0.203 / 16.02 |
| 900 | 29932 / 0.167 / 16.12 | 22947 / 0.204 / 15.01 |
| 1200 | 41553 / 0.138 / 17.96 | 39457 / 0.152 / 16.88 |

**§BH 降级表述**：点云规模/loss/PSNR 在同一量级、无单调退化，但**匹配迭代的 PSNR
差异可达 ~1.1 dB、点数轨迹明显不同**；单 run、无独立 held-out 质量集/多 seed/统计区间，
**不足以支持「训练语义等价」**，只能登记为「未见病态退化」。Arm D 的收益与轨迹差异
仍部分耦合（§3.1 已提供工作负载证据，但未构成统计排除）。

---

## 7. Arm V（`--use_vectorized_dedup`）与预存在 bug

### 7.1 独立代码修复登记（§BH：不得当作性能样本）

- **缺陷**：向量化去重分支的掩码形状为 `(N,1)`，`incoming[keep_mask]` 触发
  `IndexError`；`optim_v001` 中 64 次摄入 extend 全部失败、0 条 `[EXTEND]`，
  地图仅靠 densify 增长。
- **修复**：`keep_mask = (~np.isin(incom_codes, exist_codes)).ravel()`，
  并删除重复的掩码计算行（`scene/__init__.py`，随 `2b8fa4a` 提交；见
  `scripts/test_s6_lock_profile.py`/独立基准验证：0 重复接受）。
- **性质**：这是**独立于 O2b 优化的预存在 bug 修复**；修复前 `optim_v001` 的
  「35.8 FPS」是摄入 extend 全部失败后的伪加速，**不得作为任何性能样本**。
2. **修复后 `optim_v002` 仍不通过**：去重半径语义从 3×3×3 邻域（≈√3·voxel）
   变为自身体素（≈voxel），接受率提高 → 在线地图膨胀到 **274 614 点**（基线
   ~45 K，Arm D ~44 K）→ raster 中位 15 ms、`iter_total` 中位 84.4 ms、
   `lock_wait` 中位 39 ms、稳态 FPS 11.8（回退）。质量守卫（点数轨迹）拒绝该臂。
   - 独立基准（无并发）：M=40 K/65 K 时向量化 7.4/13.9 ms vs 默认 32.2/52.4 ms，
     即实现本身快，但在此系统的去重语义/地图增长耦合下不可用。
   - **结论**：Arm V 不作为可用优化；若未来启用，必须先冻结接受语义（如改用
     √3 邻域的向量化实现）并重跑质量守卫。

---

## 8. 结论与下一步

1. **Arm D 可接受为 O2b 开发对照完成（§BH）**：并发测试 6/6；同一守恒口径下
   **聚合关系**成立且未覆盖量基线 217 ms/Arm D 0 ms（§3.1）；工作负载核查未发现
   摄入工作量下降（§3.2）；质量守卫为「未见病态退化」（单 run，非语义等价证明）。
   `lock_wait` 中位 30→0 ms、摄入持锁占用 47.3%→8.6%、同墙钟总吞吐 +34%。
   **收益为单 run 开发对照，不得写成可重复因果结论，也不得据此进入最终通过判定。**
2. **阶段 3 状态（非本任务判定）**：稳态 FPS 中位 17.2 < 18 FPS 工程目标；若按
   §12.7.6 的 ≥18 FPS/两次 run 验收，**当前尚未达标**。瓶颈已从锁竞争转向训练线程
   本身（Arm D 窗口内 `train_hold` 占 83.7%，其中 render 中位 24 ms、raster_gpu
   7 ms；`commit` 2.8 s/42.3 s ≈ 6.5%）。下一步候选：训练侧 render/loss 优化或
   optimizer 扩展优化——**需先经 Planner/用户预注册，不得以实测倍数倒推门槛**。
3. **回滚与默认路径**：`--lockfree-dedup` 默认关；Arm D 保留原临界区路径。
4. 阶段 6 维持「已关闭（未通过）」，H6 不变，阶段 7 不解锁，本轮不写入
   `paper_evidence.md`。

---

## 9. 下一轮预注册要求（Coder 提供固定口径，供 Planner 登记）

按 §BH「下一轮必须预注册多样本 Arm D 验收、固定摄入/质量口径和完整停顿统计」，
建议下一轮至少冻结：

1. **运行规格**：Arm D（`--lockfree-dedup`）≥2 次独立 run，同 bag/FAST-LIVO2/ sim 时钟、
   ≥60 s 稳态窗口、同评估计划；
2. **守恒口径**：同一 `lockprofile` 三角 + 逐迭代 `coverage_by_tolerance` +
   `aggregate_covered` + `uncovered_excess_in_valid_pairs_ms`（本报告 §3.1 定义）；
3. **摄入/工作负载口径**：`[PC_STATS]` 差分（dq/proc/loss_skip/samp_empty/ext_off）、
   `[EXTEND]` 次数/接受点/接受率、queue_full/low_motion/merge 日志计数（§3.2 定义）；
4. **质量口径**：固定 held-out 相机集合或固定预算 replay 的多 seed 质量对照，
   预注册可接受差值（不得用「同量级」事后认定）；
5. **停顿/尾延迟**：完整墙钟、零 FPS 采样次数与跨度、完成迭代数、`iter_total`
   p90/p99/max；**不得只报窗口中位 FPS**；
6. **判定归属**：18 FPS 属阶段 3 工程目标；O2b/Arm D 的通过条件仍为
   「并发测试 + 守恒口径 + 质量守卫 + lock_wait 下降」四项组合。

---

## 10. 方法局限

1. 每臂单 run；基线 `rb_diag004` 与 Arm D 同会话配对，`rb_diag003` 仅作 O2a 引用；
   §BC/§BF 的跨 run 边界仍然适用（只见明显差异，不做严格因果）。
2. iter1000 评估停顿在两臂相同存在，但落入窗口的位置不同，窗口中位数不可直接比较；
   已同时报告稳态 FPS、同墙钟完成迭代/总吞吐与尾延迟。
3. 质量守卫为单 run 匹配迭代对照，未覆盖独立 held-out 质量集。
4. Arm V 的结论限于本机、本 bag、当前去重语义；不推广到其他场景。

---

## 11. §8 固定模板执行反馈

```text
步骤编号与状态：E-S6-R2 Task-O2b（锁外去重/向量化去重单项消融）：完成。
假设（可证伪）：把去重移出 gaussians_lock（Arm D）可在不改变接受语义的前提下
  降低 lock_wait 并提升吞吐；既有 --use_vectorized_dedup（Arm V）可作快速替代。
  可证伪点：并发一致性失败/质量退化/无吞吐提升 → 实测 Arm D 全部通过；Arm V 被
  质量守卫拒绝（地图膨胀+FPS 回退）——Arm V 假设证伪。
唯一变量与对照组：变量=--lockfree-dedup / --use_vectorized_dedup；对照=同会话
  rb_diag004（同规格无优化）。
输入数据及排除理由：Dynamic01.bag+FAST-LIVO2，sim 时钟，T1+60s；排除 optim_v001
  （修复前 bug，仅作 bug 证据）。
实施任务：代码=map_epoch/lockfree 路径/向量化 bug 修复/copy-dedup 拆分/runner 透传/
  分析脚本扩展；实验=4 次在线 run + 并发一致性测试 + 单元测试。
产物路径：scene/__init__.py、scene/gaussian_model.py、train_slam.py、
  scripts/s6_run_online.py、scripts/s6_analyze_render_breakdown.py、
  scripts/test_lock_snapshot_consistency.py、scripts/test_s6_lock_profile.py、
  docs/stage6/e_s6_r2_task_o2b_prereg.md、docs/stage6/e_s6_r2_optimization_results.md、
  docs/stage6/s6_{rb_diag004,optim_v001,optim_v002,optim_d001}_raw_results/。
通过/失败/无结论门槛：并发测试 6/6 + 守恒复核 + 质量守卫 + lock_wait 下降（非仅 FPS）。
实际结果：Arm D 开发对照完成（+34% 同墙钟吞吐，lock_wait 30→0ms，0 重复点，
  recheck 4 次）；Arm V 修复 bug 后仍膨胀失败；18 FPS 未达（17.2）。
阶段性结论（含反证和残余疑点）：Arm D 可接受为开发对照（§BH）；瓶颈转向训练线程
  自身；残余=单 run、逐迭代守恒覆盖受限（未覆盖量 217/0 ms）、质量非语义等价证明、
  18 FPS 缺口。
下一步决策：将 Arm D 结果交 Planner/用户；下一轮预注册要求见 §9；阶段 3 正式验收
  按 §12.7.6（≥2 run）执行。
论文证据更新：无（阶段 2 开发对照，不写入 paper_evidence）。

§BH 复审追加（2026-09-27）：守恒/质量表述已降级（聚合关系成立；逐迭代 +2ms 覆盖
58.5–71%，未覆盖量基线 217ms/Arm D 0ms；质量仅登记「未见病态退化」）；新增工作负载
等价性核查（§3.2）与下一轮预注册要求（§9）；Arm V 修复登记为独立代码修复（§7.1）。
```

---

## 12. 附录：关键位置

| 内容 | 位置 |
| --- | --- |
| `map_epoch`（结构变更计数） | `scene/gaussian_model.py:63, 219, 293, 475` |
| 锁外去重流程 `_process_cloud_lockfree` | `scene/__init__.py:775` |
| 向量化去重 bug 修复（`ravel`） | `scene/__init__.py`（`_deduplicate` 向量化分支，1056+） |
| `--lockfree_dedup` CLI | `train_slam.py:3706`（provider 接线 2048） |
| runner 透传 | `scripts/s6_run_online.py`（`--vectorized-dedup`/`--lockfree-dedup`） |
| 守恒与逐迭代差额 | `scripts/s6_analyze_render_breakdown.py`（`lock_profile_window`/`gap_closure_per_iteration`） |
| 并发一致性测试 | `scripts/test_lock_snapshot_consistency.py` |
| 预注册 | `docs/stage6/e_s6_r2_task_o2b_prereg.md` |
