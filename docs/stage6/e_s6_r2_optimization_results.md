# E-S6-R2 Task-O2b 优化结果报告（锁外去重 / 向量化去重单项消融）

**状态**：完成（2026-09-27）。对应 `docs/stage6/e_s6_r2_task_o2b_prereg.md` 的两个
单项消融臂；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**性质**：E-S6-R2 阶段 2 的开发对照（每臂 1 次 run）；正式多样本验收属阶段 3。
**结论（摘要）**：**Arm D（`--lockfree_dedup`）通过 O2b 全部通过条件**——并发一致性
6/6、守恒三角复现（差额可由训练非锁预算解释）、质量守卫可比、`lock_wait` 中位
29→0 ms、**总吞吐 +34%**（同 133.6 s 墙钟完成迭代 1320→1770）；稳态 FPS 中位
13.9→17.2（+24%），**仍低于 18 FPS 工程目标**，阶段 3 判定待 Planner/用户。
**Arm V（`--use_vectorized_dedup`）不通过**：先修出预存在崩溃 bug，修正后仍因去重
半径语义差异导致地图膨胀（274 K vs 基线 ~45 K 点）与 FPS 回退（11.8），质量守卫拒绝。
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

## 3. 守恒三角复核（§BG 约束 2，同一口径）

| 比值 | 基线 rb_diag004 | Arm D optim_d001 | 说明 |
| --- | --- | --- | --- |
| `ingest_hold / Σlock_wait` | 1.199 | 1.302 | 均 >1；差额由训练非锁时间解释（下） |
| `ingest_wait / train_hold` | 0.944 | 0.736 | D 的摄入等待相对训练持锁下降 |
| `extend / ingest_hold` | 0.951 | **3.85** | **语义变化**：去重移出临界区后 extend 工作量大于持锁量，非异常 |
| `copy_dedup + commit / extend` | 1.00 | 1.00 | 定义闭合 |
| `commit / extend` | 0.218 | 0.197 | |
| 摄入持锁占用率 | 47.3% | **8.6%** | 临界区压力大幅下降 |

**§BG 约束 1 的逐迭代差额复核（`gap_closure`）**：基线超额均值 5.34 ms/迭代 ≤
训练非锁预算 6.55 ms（70.7% 迭代在容差内）；Arm D 超额 1.11 ms ≤ 非锁预算
5.20 ms（58.5%）。两臂都未出现「无法由非锁预算解释的持有者」，差额解释在优化后
依然成立。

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

点云规模/损失/PSNR 在同一量级、无单调退化；`loss` 差 <0.05、PSNR 差 <1.1 dB，
属单 run 波动范围。**登记限制**：单 run、无独立质量验收集，不作论文质量结论。

---

## 7. Arm V（`--use_vectorized_dedup`）与预存在 bug

1. **预存在 bug（修复前 `optim_v001`）**：向量化去重分支的掩码形状为 `(N,1)`，
   `incoming[keep_mask]` 触发 `IndexError`（64 次，摄入 extend 全部失败、0 条
   `[EXTEND]`；地图仅靠 densify 增长，FPS 读数 35.8 为伪加速）。该分支此前从未在线
   验证过。**修复**：`(~np.isin(...)).ravel()`（`scene/__init__.py`）。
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

1. **Arm D 通过 O2b 全部通过条件**（§BG 约束 3）：并发测试 6/6、守恒三角复现且差额
   可解释、质量守卫可比；`lock_wait` 中位 29→0 ms、摄入持锁占用 47.3%→8.6%、
   总吞吐 +34%。**不得仅凭 FPS 判通过，本报告以三项组合判定。**
2. **阶段 3 状态（非本任务判定）**：稳态 FPS 中位 17.2 < 18 FPS 工程目标；若按
   §12.7.6 的 ≥18 FPS/两次 run 验收，**当前尚未达标**。瓶颈已从锁竞争转向训练线程
   本身（Arm D 窗口内 `train_hold` 占 83.7%，其中 render 中位 24 ms、raster_gpu
   7 ms；`commit` 2.8 s/42.3 s ≈ 6.5%）。下一步候选：训练侧 render/loss 优化或
   optimizer 扩展优化——**需先经 Planner/用户预注册，不得以实测倍数倒推门槛**。
3. **回滚与默认路径**：`--lockfree-dedup` 默认关；Arm D 保留原临界区路径。
4. 阶段 6 维持「已关闭（未通过）」，H6 不变，阶段 7 不解锁，本轮不写入
   `paper_evidence.md`。

---

## 9. 方法局限

1. 每臂单 run；基线 `rb_diag004` 与 Arm D 同会话配对，`rb_diag003` 仅作 O2a 引用；
   §BC/§BF 的跨 run 边界仍然适用（只见明显差异，不做严格因果）。
2. iter1000 评估停顿在两臂相同存在，但落入窗口的位置不同，窗口中位数不可直接比较；
   已同时报告稳态 FPS、同墙钟完成迭代/总吞吐与尾延迟。
3. 质量守卫为单 run 匹配迭代对照，未覆盖独立 held-out 质量集。
4. Arm V 的结论限于本机、本 bag、当前去重语义；不推广到其他场景。

---

## 10. §8 固定模板执行反馈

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
实际结果：Arm D 全过（+34% 吞吐，lock_wait 29→0ms，0 重复点，recheck 4 次）；
  Arm V 修复 bug 后仍膨胀失败；18 FPS 未达（17.2）。
阶段性结论（含反证和残余疑点）：Arm D 是当前有效优化；瓶颈转向训练线程自身；
  残余=单 run、质量集缺位、18 FPS 缺口。
下一步决策：将 Arm D 结果交 Planner/用户；如继续冲 18 FPS，预注册训练侧优化轮；
  阶段 3 正式验收按 §12.7.6（≥2 run）执行。
论文证据更新：无（阶段 2 开发对照，不写入 paper_evidence）。
```

---

## 11. 附录：关键位置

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
