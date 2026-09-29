# E-S6-R2 Task-O3 预注册：训练侧精细归因

**状态**：预注册冻结（2026-09-29），实施前冻结；本文件先于任何 Task-O3 插桩代码或 run 提交。  
**性质**：E-S6-R2 优化轮 Task-O3（训练线程精细归因）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。  
**依据**：`review.md §BH`（阶段 3 正式验收复审 + 对进一步计划的建议，2026-09-28）、`plan.md §12.7.6`（E-S6-R2 当前状态与下一轮方向）。

---

## 0. 背景与动机

阶段 3 正式验收未通过（FPS 17.1/17.2 < 18 Hz 门槛①）。Arm D 已将摄入锁等待清零（`lock_wait` → 0 ms），当前主要制约转向训练线程自身的串行迭代成本：有效迭代中位约 41–42 ms，其中 render 约 23–24 ms、backward 约 4 ms、optimizer step 约 10–11 ms；raster p90 在部分 run 达 39–44 ms，存在尾延迟抖动；全局 GPU 利用率中位约 30%，1 秒采样粒度不足以证明 GPU 饱和或排除 CPU 调度/同步开销。

**当前归因缺口**：
- `[TIMING_SUB]` 的 `raster_gpu` 是 `torch.cuda.synchronize()` 包夹的 wall-clock 区间，不是独立 profiler 的纯 kernel 计时，包含 CPU-GPU 同步开销。
- backward 与 optimizer step 未拆分逐步耗时，不知道梯度计算、optimizer state 更新各占多少。
- p90 raster 尾延迟的来源未知：高斯数量波动？visible mask 数量？extend/结构 epoch 触发？显存分配/碎片？CUDA stream 同步排队？ROS/GIL 调度？

**Task-O3 目标**：在同一进程内补充 CUDA event 和 host timer，对齐 raster / backward / optimizer 的逐步耗时，并按高斯数量、visible mask 数量、extend/结构 epoch 和显存利用率分箱，判断 p90 raster 尾延迟是否与高斯/visible 数高度相关；若相关，后续考虑降低表示预算或调整 densify；若无关，转查 CUDA stream 同步、ROS/GIL 调度和显存分配。

---

## 1. 插桩设计（代码先于 run 冻结）

### 1.1 CUDA event 计时（GPU kernel 纯耗时）

在 `gaussian_renderer/__init__.py` 的 `render()` 函数内部，补充以下 CUDA event 锚点：

| 锚点 | 位置 | 测量目标 |
| --- | --- | --- |
| `evt_raster_start` / `evt_raster_end` | `rasterizer()` 调用前后 | rasterizer CUDA kernel 纯耗时（不含 CPU-GPU 同步） |
| `evt_backward_start` / `evt_backward_end` | `loss.backward()` 前后 | backward 传播 CUDA kernel 纯耗时 |

在 `train_slam.py` 主循环内部，补充以下 host timer 锚点：

| 锚点 | 位置 | 测量目标 |
| --- | --- | --- |
| `t_optimizer_start` / `t_optimizer_end` | `optimizer.step()` / `optimizer.zero_grad()` 包夹 | optimizer 状态更新 + zero_grad 总耗时 |
| `t_render_cpu_start` / `t_render_cpu_end` | `render()` 调用前后 | render 函数 wall-clock 总耗时（含 CPU-GPU 同步） |

**输出格式**（每迭代独立行）：
```
[TIMING_DETAIL] iter=<N> raster_gpu_event=<ms> backward_gpu_event=<ms> optimizer_host=<ms> render_cpu_wall=<ms> gaussian_count=<N> visible_count=<N> extend_epoch=<N> gpu_mem_allocated_mb=<MB>
```

### 1.2 分箱维度（每行附带）

| 维度 | 数据来源 | 用途 |
| --- | --- | --- |
| `gaussian_count` | `len(gaussians.get_xyz)` | 判断 raster p90 是否与高斯总数相关 |
| `visible_count` | `visibility_filter.sum().item()` | 判断 raster p90 是否与可见高斯数相关 |
| `extend_epoch` | `gaussians._xyz_epoch`（新增字段，每次 `extend_xyz` 递增） | 判断慢步是否由结构变化触发 |
| `gpu_mem_allocated_mb` | `torch.cuda.memory_allocated() / 1e6` | 判断尾延迟是否与显存分配/碎片相关 |

**门控**：`--enable_timing_detail`（默认关闭），仅在 `--enable_render_breakdown` 时可用；默认路径无开销。

---

## 2. 诊断 run 规格（单次 run，非配对）

Task-O3 是**归因任务**，不是优化消融，因此只需单次 run 采集数据，不需要配对基线对照。

| 参数 | 值 |
| --- | --- |
| bag | Dynamic01.bag + FAST-LIVO2 同机 |
| 时钟模式 | sim |
| 窗口 | `[T1, T1+60s]` 固定窗口（与阶段 3 一致） |
| 代码基准 | Arm D（`--use_epoch_dedup` 开启） |
| 插桩开关 | `--enable_render_breakdown --enable_timing_detail` |
| run 标识 | `rb_diag005`（归因 run 5） |

**产物清单**：
- `train_stdout.log`（含 `[TIMING_DETAIL]` 行）
- `fps_log.csv` / `loss_log.csv`（验证插桩无明显开销）
- `[TIMING]` / `[TIMING_SUB]` 行（与既有 breakdown 对照）

---

## 3. 分析方法

### 3.1 中位与 p90 对比

| 指标 | 分析目标 |
| --- | --- |
| `raster_gpu_event` 中位 vs p90 | 判断 raster 尾延迟幅度 |
| `backward_gpu_event` 中位 vs p90 | 判断 backward 是否也有尾延迟 |
| `optimizer_host` 中位 vs p90 | 判断 optimizer 是否有尾延迟 |
| `render_cpu_wall - raster_gpu_event` | CPU-GPU 同步开销（中位 vs p90） |

### 3.2 分箱相关性（p90 慢步）

选出 `raster_gpu_event` p90 以上的慢步样本（约 10% 样本），分析其与四个分箱维度的相关性：

| 分箱维度 | 分析方法 | 若高度相关，后续方向 |
| --- | --- | --- |
| `gaussian_count` | 慢步的高斯数中位 vs 全样本高斯数中位 | 考虑降低 densify 上限、提高 prune 阈值 |
| `visible_count` | 慢步的 visible 数中位 vs 全样本 visible 数中位 | 考虑降低 SH 阶数、提前剔除低可见性高斯 |
| `extend_epoch` | 慢步的 extend_epoch 变化率 vs 全样本 | 若慢步高度集中在 epoch 变化时刻，说明结构变化触发同步排队 |
| `gpu_mem_allocated_mb` | 慢步的显存使用 vs 全样本 | 若慢步显存接近上限，说明显存分配/碎片触发 CUDA 重分配 |

若上述四个维度均**不相关**（Pearson 相关系数 <0.3），转查 CUDA stream 同步、ROS/GIL 调度和显存碎片（需更深层 profiler，例如 `nvprof` 或 `py-spy`）。

---

## 4. 插桩开销验收

与 rb_diag004（阶段 3 phase3_r1 基线）对照（同规格、同代码基准 Arm D、仅插桩开关不同）：

| 指标 | rb_diag004（无 detail） | rb_diag005（有 detail） | 可接受范围 |
| --- | --- | --- | --- |
| 窗口 FPS 中位 | 17.1 Hz | ? | 差值 <0.5 Hz |
| `iter_ms_mean` 中位 | 42.3 ms | ? | 差值 <2 ms |
| 完整墙钟 | 133.6 s | ? | 差值 <5 s |

若超出可接受范围，说明 CUDA event 或 `.item()` 同步引入显著开销，需简化插桩（例如只记录 p10 采样）。

---

## 5. 完成条件与交付物

**完成条件**（诊断性任务，不设 FPS 通过线）：
1. `[TIMING_DETAIL]` 行覆盖窗口内全部完成迭代（≥800 条样本）。
2. raster / backward / optimizer 三项耗时拆分清晰，中位与 p90 均有数据。
3. 四个分箱维度（高斯数/visible 数/extend_epoch/显存）每迭代均记录。
4. 插桩开销在可接受范围内（FPS 差 <0.5 Hz、iter_ms_mean 差 <2 ms）。
5. 分析报告给出 p90 raster 尾延迟的主要来源（高斯数相关/visible 数相关/结构变化触发/显存分配相关/其他），并建议后续优化方向。

**交付物清单**：
| 文件 | 内容 |
| --- | --- |
| `train_slam.py` | 补充 `--enable_timing_detail` 门控 + optimizer host timer |
| `gaussian_renderer/__init__.py` | 补充 raster/backward CUDA event 锚点 |
| `scene/gaussian_model.py` | 补充 `_xyz_epoch` 字段（每次 `extend_xyz` 递增） |
| `scripts/s6_analyze_timing_detail.py` | 新分析脚本，读取 `[TIMING_DETAIL]` 行，输出中位/p90/分箱相关性 |
| `docs/stage6/s6_rb_diag005_raw_results/` | rb_diag005 原始产物 |
| `docs/stage6/e_s6_r2_task_o3_report.md` | 归因报告，含 p90 尾延迟来源分析与后续方向建议 |

---

## 6. 停止条件与下一轮触发逻辑

**Task-O3 本身无停止条件**（归因任务，必须完成）。

**后续 Task-O4（MaskedAdam 或其他优化）的启动条件**：
- Task-O3 归因报告已提交，且明确给出至少一个可操作的优化方向（例如：降低 densify 上限、使用 MaskedAdam、降低 SH 阶数）。
- 启动前须独立预注册 Task-O4（固定输入/固定 seed/质量守卫/完整墙钟/≥2 次配对 run）。

**整体优化轮的停止条件**（review §BH 要求，写入 plan.md §12.7.6）：
- 若某项优化消融（Task-O4 或后续）在两次配对 run 中**总吞吐提升幅度 <X%**（X 待用户确认，候选值：5%），或**质量守卫 PSNR 差 >1.0 dB**，停止堆叠优化，回到 §12.7 目标/收尾裁定。
- 若 Task-O3 归因显示无可操作的优化方向（四个分箱维度均不相关，且更深层 profiler 也无法定位瓶颈），立即停止，回到 §12.7 目标/收尾裁定。

**约束**：任何达到 18 FPS 的开发 run 仍不能解锁阶段 7（plan §12.7.2 item 5）；动态体素空清云和历史地图清理前置须独立解决；不得以 FPS 单一指标判定通过（§BF/§BG/§BH 延续约束）。

---

## 7. §8 固定模板前置登记

```text
步骤编号与状态：
  E-S6-R2 Task-O3（训练侧精细归因）：预注册冻结（本文件）；插桩与 run 待执行。
假设（可证伪）：
  H1：raster p90 尾延迟与高斯数量或 visible mask 数量高度相关。
  可证伪点：四个分箱维度（高斯数/visible 数/extend_epoch/显存）的 Pearson 相关系数均 <0.3，说明尾延迟由其他因素（CUDA stream 同步、ROS/GIL 调度、显存碎片）主导。
唯一变量与对照组：
  变量：Task-O3 插桩（CUDA event + host timer + 分箱维度）。对照：rb_diag004（阶段 3 基线，同代码基准 Arm D，无 detail 插桩）；仅验证插桩开销，不作为优化消融对照。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机，sim 时钟，T1+60s 窗口；Arm D 代码基准（`--use_epoch_dedup` 开启）。
实施任务：
  代码：补充 CUDA event（raster/backward）+ host timer（optimizer）+ `_xyz_epoch` 字段；新增 `--enable_timing_detail` 门控。
  实验：rb_diag005 全量 run（2026-09-29 待执行）。
产物路径：
  train_slam.py；gaussian_renderer/__init__.py；scene/gaussian_model.py；scripts/s6_analyze_timing_detail.py；
  docs/stage6/s6_rb_diag005_raw_results/；docs/stage6/e_s6_r2_task_o3_report.md。
通过/失败/无结论门槛：
  诊断性；完成条件=`[TIMING_DETAIL]` 覆盖窗口全部迭代 + 三项耗时拆分清晰 + 四个分箱维度记录完整 + 插桩开销可接受 + 分析报告给出 p90 尾延迟来源与后续方向建议。
边界条件与预期失败模式：
  预期失败：CUDA event 同步引入显著开销（FPS 差 >0.5 Hz）→ 简化插桩或改用采样；四个分箱维度均不相关 → 转查更深层 profiler（nvprof/py-spy）或停止优化轮。
实际结果：
  待执行（2026-09-29）。
阶段性结论（含反证和残余疑点）：
  待执行。
下一步决策：
  Task-O3 完成后，按归因结果决定是否启动 Task-O4（MaskedAdam 或其他优化消融）；若无可操作方向，停止优化轮，回到 §12.7 目标/收尾裁定。
论文证据更新：无（诊断性任务）。
```
