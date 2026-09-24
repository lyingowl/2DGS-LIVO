# E-S6-R2 阶段 1 归因报告（`other` 32 ms 构成）

**状态**：归因完成（2026-09-24）。本报告对应 `docs/stage6/e_s6_r2_optimization_plan.md`
的**阶段 1（归因）**，是 E-S6-R2「优化 + 验收轮」的前置步骤；不改判原 H6、不重开
阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`。

**性质声明**：描述性诊断。归因未知本身是合格结果（§BE）；本报告不设固定归因目标，
结论只支持「按数据决定 Task-O2/O3/O4 是否启动及优先级」。

**任务取代关系登记（§BE 要求）**：plan §12.6.2 的 R-3（`lock_wait`/`postraster`
计时器）因路径 2 裁定不启动；本报告的 Task-O1 以互斥规格化的形式**取代** R-3，
R-3 不再作为独立任务存在。

**归因 run**：`rb_diag002`，2026-09-24 20:20–20:24，sim 时钟，Dynamic01.bag +
FAST-LIVO2 同机，固定窗口 `[T1, T1+60s]`（T1=1790252522.8987），窗口内 827 个
迭代、827 条 `[TIMING_SUB]`；与 rb_diag001（T-S6-7b）同规格、同输入。
**原始产物**：`docs/stage6/s6_rb_diag002_raw_results/`（含分析 JSON）。

---

## 1. 新增插桩（Task-O1.1/O1.2）

全部受 `--enable_render_breakdown` 门控（默认路径不变），互斥/嵌套规格（§BE）：

| 新计时器 | 语义 | 与既有计时器关系 | 会计 |
| --- | --- | --- | --- |
| `lock_wait` | `gaussians_lock` acquire 等待（acquire 前到进入块后） | 与 `sched`/`raster` 互斥，覆盖原未计时 gap A | **additive** |
| `postgt` | gtprep 结束 → lidarprep 开始（第二次 `visibility_filter.sum().item()` 同步、skip-low-visibility 逻辑、`[POINTS]`/`[gt]` 日志） | 与 `gtprep`/`lidarprep` 互斥，覆盖原未计时 gap B | **additive** |
| `dynlock_wait` | `dynamic_voxel_lock` acquire 等待 | 嵌套于 `mask`/`voxupdate` | **non-additive**（`_SUB_NON_ADDITIVE`） |

另在 `postgt` 内的第二次可见点同步处补 `inc_sync()`（稳态 `sub_sync_count`
2→3）。`raster→mask` 之间经核验不存在未计时间隙（`unpack`/`gtprep`/`lidarprep`/
`mask` 锚点连续）；收敛判定 `.item()` 同步已由 `convjson`（pending 分支）覆盖。
实现位置：`train_slam.py:417-423`（元组）、`2354-2362`（lock_wait）、
`2450-2459`（postgt）、`2634-2648`（dynlock_wait）、`2411`（inc_sync）。

分析脚本 `scripts/s6_analyze_render_breakdown.py` 同步扩展：
`BREAKDOWN_SUB`/`NON_ADDITIVE` 更新、`key_event_enrichment()`（对 `other`/
`lock_wait`/`postgt` 分别做重迭代事件富集）、`loss_log_correlations()`（
`sub_lock_wait_sec` 与 points/visible_points/voxel_update_hz/iter_total 的 Pearson r）。

**验证**：`py_compile` 通过；breakdown 单元测试（表头列序/闭合会计/嵌套排除/CSV
往返，新元组 8 字段）ALL PASS；既有 `scripts/test_s6_metrics.py` ALL PASS；
离线 breakdown smoke（300 iter）确认三个新计时器落盘到 `[TIMING_SUB]` 与
`loss_log.csv` 新列。

---

## 2. 归因结果（rb_diag002，T1+60s，827 迭代）

### 2.1 render 段（中位 42 ms）构成

| 子项 | 中位 (ms) | p90 (ms) | 占 render 中位 | 说明 |
| --- | --- | --- | --- | --- |
| **lock_wait** | **29** | 58 | **69.0%** | gaussians_lock acquire 等待 |
| raster / raster_gpu（嵌套） | 7 / 7 | 9 / 9 | 16.7% | 核心 rasterizer GPU 执行 |
| mask | 2 | 4 | 4.8% | 掩膜构建 |
| **postgt** | **2** | 3 | 4.8% | 第二次可见点同步 + 日志 + skip 逻辑 |
| depthloss | 1 | 2 | 2.4% | LiDAR Huber |
| 其余（rgbloss/psnr/ssim/reg/sched/gtprep/voxupdate/convjson/dynlock_wait） | 0 | 0–1 | <2.4% 合计 | 亚毫秒 |
| **other（残差）** | **0** | 0 | 0% | 中位 0 ms，均值 0.01 ms，max 1 ms |

- **闭合校验**：`other` 中位 0 ms、8 个样本为正、无负值；闭合残差（
  `of_render − Σadditive`）中位 1 ms（整数 ms 舍入量级）——新计时器与既有计时器
  的互斥规格成立，无重复计数。
- **跨 run 守恒**：rb_diag001 `other` 中位 32 ms ≈ rb_diag002 `lock_wait` 29 ms +
  `postgt` 2 ms（+残差 ~0–1 ms）；render 中位 44→42 ms 在窗口采样噪声内。
- **慢迭代构成**：`total ≥ p90` 的 89 个慢迭代中，`lock_wait` 中位 **63 ms**
  （全体 29 ms），而 raster 7 ms、mask 2 ms、postgt 2 ms 与全体一致——慢迭代的
  增量几乎全部来自 lock_wait。

### 2.2 lock_wait 的机制证据

- **锁的持有方**（代码走查）：`gaussians_lock` 由训练循环（`train_slam.py:2359`）
  与 `PointCloudProvider` 摄入线程共享（`scene/__init__.py:527`，`with self._lock:`
  于 712 行）。摄入线程的临界区包括：EMA loss 门控、pending 缓冲累积，以及
  每累计 ≥500 点触发的 `_extend()`（749 行）——`_extend` 内含
  `get_xyz.detach().cpu().numpy()`（GPU→CPU 同步）、对全部现有高斯建 KD-tree 去重、
  `extend_xyz` 张量追加 + optimizer 状态扩展。训练线程在每次迭代开始时等待该临界区
  释放，即 `lock_wait`。
- **量与频次**：窗口内 `[EXTEND]` 597 次（≈10 Hz）；全 run 1445 次 extend 的耗时
  中位 11 ms、p90 17 ms、max 528 ms，单次新增点中位 21 个。`lock_wait` 中位
  （29 ms）高于单次 extend 中位——等待分布被连续排队的 extend 批处理
  length-biased（队列积压时多次 extend 背靠背执行，等待方观察到的是长偏采样），
  `queue full` 事件（窗口内 11 次）与慢迭代形态一致。
- **相关性**：`lock_wait` 与 map 点数 Pearson r=0.071、visible_points 0.061、
  `voxel_update_hz` −0.086——与地图规模无线性关系；与 `iter_total_sec` r=0.386
  （lock_wait 是迭代时间的组成部分，平凡相关）。lock_wait 重迭代（≥p90=58ms，
  88 个）对各系统事件的富集 0.79–1.09，无显著富集——lock_wait 与具体事件类型
  无关，属稳态持续的锁竞争模式。
- **排除项**：`dynlock_wait` 中位 0 ms（体素锁在大锁内无竞争）；GPU 利用率中位
  26%（p90 39%），`raster_gpu = raster = 7 ms`；loss 各项合计 3–4 ms。这些都不是
  主因。

### 2.3 归因结论

**原 `other` 32 ms（72.7%）的构成已明确**：

1. **`lock_wait` 29 ms（69.0%）**：训练线程等待 `gaussians_lock`，锁被
   `PointCloudProvider` 摄入线程的在线 extend 临界区（GPU→CPU 同步 + 全量 KD-tree
   去重 + 张量/optimizer 扩展）持有；慢迭代的尾部增量全部在此。
2. **`postgt` 2 ms（4.8%）**：第二次可见点 `.item()` 同步 + skip 逻辑 + 逐迭代
   verbose 日志（`[POINTS]` 未限频 `logwarn`、`[gt]`）。
3. **残差 ~0–1 ms**：剩余未归因时间 <10 ms 判定线，归因完成条件满足
   （「残差机制明确 或 残差 <10 ms」两条同时成立）。

**残差已闭合，机制证据链为代码走查 + 计时闭合 + 事件/相关性排除；未使用
py-spy/逐进程 profiler（当前证据已足以支撑结论，无需引入额外工具开销）。**

---

## 3. 阶段 2 启动决策（按数据）

| 任务 | 归因数据支持 | 决策 |
| --- | --- | --- |
| **Task-O2（锁粒度/临界区缩减）** | `lock_wait` 29 ms ≥ 10 ms 门槛，占 render 69%，慢迭代增量全在此；持有方与临界区构成已定位（`scene/__init__.py:712-749`） | **启动**，优先级最高 |
| Task-O3（收敛判定优化） | `convjson` 中位 0 ms（与 §BE 修正一致） | **不启动** |
| Task-O4（GPU 管线优化） | `raster_gpu` 7 ms（16.7%），GPU 利用率 26%；非当前主瓶颈 | **暂缓**，待 O2 完成后评估 |
| GIL/逐进程 profiler | 残差已 <10 ms，无需 | **不启动** |

**Task-O2 方向建议**（供阶段 2 预注册，不在本阶段实施）：
1. **把重计算移出临界区**：`get_xyz.detach().cpu().numpy()` 与 KD-tree 去重不需要
   持锁即可完成（可先在摄入线程无锁计算候选集合，仅把「张量追加 + optimizer
   状态扩展」留在锁内——必须维持 §BE 的原子性约束：render→backward→densify→
   optimizer 与 extend 之间的张量长度/optimizer state 一致性）。
2. **降低 extend 频次/成本**：pending 阈值（当前 500）与 `--use_vectorized_dedup`
   等既有开关的消融；KD-tree 全量重建改为增量结构。
3. **验收口径**：不改预设收益；优化后需重新采集 breakdown 验证 lock_wait 下降与
   张量原子性单元测试；质量守卫与固定输入/seed 对照按 §12.7.5/§BE。

---

## 4. 方法局限

1. **lock_wait 只测「等待」不测「持有方身份」**：由代码走查 + `[EXTEND]` 日志推断
   持有方为摄入线程的 extend 临界区，未用逐线程锁 profiling 直接证实；连续排队
   extend 的批处理时长观测为 length-biased 样本。
2. **单 run、单机、单 bag**：与 T-S6-7b 同级，外部效度限制（单机/单 bag/sim-time/
   FAST-LIVO2 同机租户未隔离满载/批量为 1 的窗口数）与 run001/run002 一致。
3. **整数 ms 分辨率**：亚毫秒子项显示 0 ms；`postgt` 2 ms 内含的日志/同步拆分
   无法进一步细分。
4. **新计时器自身开销**：rb_diag002 FPS 中位 14.2 vs rb_diag001 14.0，未见明显
   插桩开销；跨 run 对照不构成严格因果证明（§BC 边界）。

---

## 5. §8 固定模板执行反馈

```text
步骤编号与状态：
  E-S6-R2 阶段 1（归因）：完成。Task-O1.1/O1.2 插桩 + 最小验证通过；Task-O1.3
  rb_diag002 采集完成；归因报告本文件交付。
假设（可证伪）：
  H1：other 32 ms 可被 lock_wait/postgt/dynlock_wait 闭合归因。
  可证伪点：若新计时器之和远小于原 other，或闭合残差仍大（≥10 ms），则 H1 证伪。
  实测：lock_wait 29 + postgt 2 ≈ other 32，残差中位 0 ms——H1 成立。
唯一变量与对照组：
  变量：三个新互斥计时器（门控）。对照：rb_diag001（同规格、同输入，无新计时器）。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机，sim 时钟，T1+60s 固定窗口，827 迭代；
  排除离线 smoke（仅插桩功能验证，不作为归因数据）。
实施任务：
  代码：train_slam.py 三计时器 + 1 处 inc_sync；scripts/s6_analyze_render_breakdown.py
  扩展（富集泛化 + 相关性）。
  实验：rb_diag002 全量 run（2026-09-24 20:20–20:24）。
产物路径：
  train_slam.py；scripts/s6_analyze_render_breakdown.py；
  docs/stage6/s6_rb_diag002_raw_results/（含 s6_rb_diag002_breakdown.json）；
  docs/stage6/e_s6_r2_attribution_report.md（本文件）。
通过/失败/无结论门槛：
  本任务不设通过/失败门槛；归因完成条件 = 残差机制明确 或 残差 <10 ms（§BE）。
  实测：两者同时成立。
边界条件与预期失败模式：
  预期失败模式：残差仍大 → 转 GIL/py-spy 归因；锁等待不可分 → 如实登记。
  实测：残差 0 ms，无需后备路径。
实际结果：
  other 32 ms = lock_wait 29 ms（69.0%，gaussians_lock，持有方=在线 extend 临界区）
  + postgt 2 ms（4.8%）+ 残差 ~0–1 ms；慢迭代增量全在 lock_wait（63 ms）；
  dynlock_wait 0 ms；lock_wait 与 map 点数/事件无相关。
阶段性结论（含反证和残余疑点）：
  可确证：other 已闭合；瓶颈=锁竞争（extend 临界区），非 GPU 计算/loss/体素锁。
  残余疑点：持有方身份为代码走查推断，未逐线程 profiling；单 run 单机。
下一步决策：
  启动 Task-O2（数据支持：29 ms ≥ 10 ms），方向=临界区外移去重/GPU 同步、
  增量化 KD-tree、pending 阈值与 vectorized_dedup 消融；O3 不启动、O4 暂缓。
  进入阶段 2 前需 Planner/用户确认，并按 §12.7.5/§BE 预注册单项消融与质量守卫。
论文证据更新：无（诊断性任务）。
```

---

## 6. 附录：关键文件与行号

| 内容 | 位置 |
| --- | --- |
| `_SUB_SEGMENTS_BREAKDOWN`（8 字段）/`_SUB_NON_ADDITIVE`（3 项） | `train_slam.py:417-423` |
| `lock_wait` 计时 | `train_slam.py:2354-2362` |
| `postgt` 计时 | `train_slam.py:2450-2459` |
| `postgt` 内第二次可见点同步计数 | `train_slam.py:2411` |
| `dynlock_wait` 计时 | `train_slam.py:2634-2648` |
| 锁持有方（extend 临界区） | `scene/__init__.py:712-749`（`_extend` 于 803） |
| 分析脚本扩展 | `scripts/s6_analyze_render_breakdown.py`（`BREAKDOWN_SUB`/`key_event_enrichment`/`loss_log_correlations`） |
| 归因 run 原始产物 | `docs/stage6/s6_rb_diag002_raw_results/` |
| 分析 JSON | `docs/stage6/s6_rb_diag002_raw_results/s6_rb_diag002_breakdown.json` |
