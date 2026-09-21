# T-S6-5 在线主循环耗时诊断报告（阶段 6 关闭后的路径选择前置）

**来源**：plan.md §12.3（T-S6-5，2026-09-17 预注册）；阶段 6 状态保持 §12.2 的「已关闭（未通过）」
**性质**：**纯诊断性运行，不重新判定 H6、不重开阶段 6、不解锁阶段 7、不设通过/失败阈值**；结果仅供
Planner 在路径 1/2/3 间选择，**不写入** `docs/paper_evidence.md`。
**执行**：agent 按用户指令用 `scripts/s6_run_online.py --verbose-logs` 执行 1 次诊断 run
（`run_diag001`，sim 时钟，120 s 窗口，与 `aa2557b` 同一 bag/同一命令，仅新增 `--verbose_slam_logs`）。
**分析**：`scripts/s6_analyze_timing.py` → `output/s6/s6_timing_diagnosis.json`。

## 1. 执行 provenance 与 verbose 开销检查

| 项 | 值 |
|----|----|
| run | `run_diag001`，2026-09-17 19:14--19:17，sim 时钟 |
| T1 / 窗口 | 1789643714.59 / [T1, T1+60 s]，窗口实际持续 >120 s，固定 [T1, T1+60] 内有 822 条 `[TIMING]` 样本 |
| 命令 | 与 run001/run002 完全一致 + `--verbose_slam_logs`（`run_notes.md` 记录） |
| bag | `Dynamic01.bag`，sha256 `a32001be…`（与 run001/002 相同） |
| **verbose 开销** | 诊断 FPS 中位 **14.1 Hz**，与 run001 基线 **14.1 Hz**、run002 **14.4 Hz** 同量级（≤2%）→ **未观察到明显吞吐下降**，本轮 14 Hz 不是 verbose 造成的 |

## 2. 逐段耗时分解（窗口内中位/p10/p90，`[TIMING]` 口径，**粗粒度主机侧区间**）

| 段 | 中位 (ms) | p10 | p90 | max | 中位占比说明 |
|----|-----------|-----|-----|-----|-------------|
| wait | 0 | 0 | 0 | 0 | 0% |
| **render** | **39.5** | 13 | 74 | 188 | **39.5/56 = 70.5%** |
| backward | 4 | 2 | 5 | 14 | 4/56 = 7.1% |
| densify | 0 | 0 | 0 | 36 | 0/56 = 0% |
| optstep | 11 | 6 | 19 | 30 | 11/56 = 19.6% |
| dynprune | 0 | 0 | 0 | 0 | 0/56 = 0% |
| **total** | **56** | 26 | 89 | 201 | — |
| （对照）`iter_ms` 滚动均值中位 | 69.0 | — | — | — | 差额 **13.0 ms** |

**口径说明（重要）**：
- **所有数值为粗粒度主机侧 Python 区间耗时**，无 CUDA 同步埋点，**不是** GPU profiler 数据。
- `render` 段是 `_t0→_t1`，实际覆盖 **rasterizer CUDA call + Python 端锁/动态掩膜/深度门控 + 
  全部 loss 项计算**（RGB L1/SSIM/PSNR、LiDAR depth Huber、normal/dist）**+ loss.backward() 前的
  torch 同步开销 + 收敛日志**；现有计时基础设施**无法再细分**（本轮按计划不新增计时器）。
  **70.5% = render 段中位除以 total 中位（两个中位数的比，非同次迭代累计耗时占比）**。
- `total` 为 `_t0→_t3`（render→optimizer.step），**不含** step 后处理：loss CSV/TensorBoard、ROS 发布、
  network_gui、FPS tracker；这部分体现为 `iter_ms 滚动均值的中位 69 ms - total 中位 56 ms ≈ 13 ms`
  （约占单次迭代时长的 19%），此 **13 ms 差额是不同统计量之差，不是配对的同次迭代差值**。
- `wait≈0` 说明主循环不是等数据受限；`densify/dynprune≈0` 说明它们**不是**瓶颈。

## 3. 系统事件与慢迭代的时间对齐（描述性，观察粒度受限）

**重要前置说明**：
- `[TIMING]` 日志有 **~52.24 秒的记录间隙**（从 T1+55.027s 到 T1+107.272s），此间隙对应
  iter1000 evaluation stoppage（`trainer_config.test_iterations`）；窗口 [T1, T1+60] 的最后 ~5 秒
  落入此停顿，但停顿结束（T1+107s）在窗口外，故 §1 采集统计的 **822 条样本仅为已记录的训练步骤**，
  **不代表在线完整循环的全部耗时**（evaluation cost 未计入 `[TIMING]` 也未计入周期 FPS 行）。
- 慢窗口 `align_events()` 的边界裁剪已由 **T-S6-5-R1（2026-09-21）修正**：每个慢迭代区间裁剪到
  `[max(T1,s−0.5), min(T2,s+0.5)]`，窗外慢迭代被丢弃，`near` 以裁剪合并后的区间判定；裁剪前后
  数值对照见 §3.1（**结论方向未因裁剪改变**）。5 s 分箱 `bin_correlation()` 已按 `t1≤t≤t2` 过滤、
  末桶为闭区间（索引 `min(nbins-1, int((t-t1)/bin_sec))`），该边界语义已写入函数 docstring。
- 系统事件计数来自 `logwarn_throttle` / `ROS_INFO_THROTTLE` 日志文本匹配，**日志计数 ≠ 实际事件计数**
  （throttle 压制了部分输出）；真实事件频率可能高于记录值。
- 慢窗口合并覆盖率 41.62/60 s（裁剪后），约 30% 未纳入事件对齐。

慢迭代定义：`total ≥ p90 = 89 ms`，窗口内 98 次（已记录训练步骤中）。

| 事件 | 窗口内计数 | 慢窗口内速率/s | 全局速率/s | enrichment |
|------|-----------|----------------|------------|------------|
| pointcloud_queue_full | 11 | 0.216 | 0.183 | 1.18 |
| low_motion_drop | 57 | 0.961 | 0.950 | 1.01 |
| pointcloud_extend | 602 | 9.68 | 10.03 | 0.97 |
| empty_clear_cloud | 53 | 0.961 | 0.883 | 1.09 |
| frame_flush | 5 | 0.072 | 0.083 | 0.87 |
| pointcloud_sample | 29 | 0.481 | 0.483 | 0.99 |

- **所有事件的 enrichment ≈ 0.87--1.18（接近 1）**：在 **当前日志粒度下，未观察到明显富集**；
  慢迭代附近的被记录事件发生率与全局一致。
- 5 s 分箱（n≥5 的箱）Pearson：`frame_flush` 0.30、`low_motion_drop` 0.25、`pointcloud_queue_full`
  −0.18、`pointcloud_extend` 0.12、其余 ≈0 → 相关均弱；最后 5 s 箱均值 106 ms 仅含 **1 个样本**，
  不构成持续尖峰（分箱均值：63.5/62.7/65.9/62.9/57.4/40.3/46.1/53.7/65.3/68.4/59.9/106.0）。
- 仍需真实事件计数验证（移除 throttle）才能排除"慢迭代与这些事件无关"；当前仅能说"在已记录样本与
  现有粒度下未见强关联"。

### 3.1 边界裁剪修正前后对照（T-S6-5-R1）

修正实现：`scripts/s6_analyze_timing.py` `align_events()`（区间裁剪 + 窗外慢迭代丢弃 + `near` 以
裁剪合并区间判定）；边界测试：`scripts/test_align_events_bounds.py`（窗内/跨 T1/跨 T2/完全窗外
四种情形 + 重叠合并，另演示旧实现可报出 coverage=80 s > 窗口 60 s）；对照 JSON：
`output/s6/s6_timing_alignment_before_after.json`。用 `run_diag001` 原日志重跑：

| 指标 | 裁剪前（旧） | 裁剪后（新） | 变化 |
|------|--------------|--------------|------|
| `slow_window_coverage_sec` | 41.98 | **41.62** | −0.36 s（−0.9%） |
| `n_near_slow`（queue_full / low_motion / extend / empty_clear / flush / sample） | 9 / 40 / 403 / 40 / 3 / 20 | **9 / 40 / 403 / 40 / 3 / 20** | 全部不变 |
| `rate_near_slow_per_sec`（同序） | 0.214 / 0.953 / 9.601 / 0.953 / 0.071 / 0.476 | **0.216 / 0.961 / 9.683 / 0.961 / 0.072 / 0.481** | +0.7%~+0.9%（分母变小） |
| enrichment（同序） | 1.17 / 1.00 / 0.96 / 1.08 / 0.86 / 0.99 | **1.18 / 1.01 / 0.97 / 1.09 / 0.87 / 0.99** | +0.01 量级 |

**结论未因裁剪改变**：`near` 计数完全不变、coverage 仅缩小 0.36 s（0.9%），enrichment 仍在 0.87--1.18
（≈1），"在当前日志粒度下未观察到明显富集"的方向不变。裁剪规则未被调整以迁就旧值。

## 4. 瓶颈读数（不设判定，可信结论受 §6 局限约束）

1. **主耗时在 `render` 段（中位 39.5 ms，占 total 中位的 70.5%）**，且该段为粗粒度主机侧区间，
   包含 rasterizer CUDA call + Python 端锁/动态掩膜/深度门控 + 全部 loss 项计算 + torch 同步开销；
   `optstep` 占 19.6%、`backward` 7.1%；`wait/densify/dynprune` 可忽略。
2. **在当前日志粒度下，未观察到被记录的系统事件与慢迭代之间的明显富集**（enrichment≈1、分箱相关弱）；
   更可能是 render+loss/掩膜块自身的 GPU/CPU 成本与外部竞争（FAST-LIVO2 同机、后台点云 extend 线程）
   叠加，现有事件计数器无法捕捉这种弥散性竞争。边界裁剪已修正（§3.1）；仍需真实事件计数验证
   （移除 throttle）才能排除"慢迭代与这些事件无关"。
3. **verbose 日志不是原因**（§1），14 Hz 量级与已冻结的 run001/run002 一致。
4. **`densify` 中位=0（max=36ms，稀疏触发）不代表无优化价值**；但当前瓶颈集中在 render 段，
   优化 densify/dynprune 对整体 FPS 提升有限。
5. 若要进一步区分"rasterizer vs loss/掩膜"或"GPU 竞争 vs 计算量"，需要**新增子计时器 + GPU 利用率
   采样 + FAST-LIVO2 隔离对照**（本轮未做，属方法局限）。
6. **可信结论限于**："已记录训练步骤的 render+loss 粗区间耗时最大，值得继续细分；尚未确定具体
   优化收益或平台上限"（与 review.md §AZ 裁定一致）。

## 5. 对路径 1/2/3 的输入（描述性，选择权在用户/Planner）

- **不支持**把优化目标放在 densify/dynprune（两者占比 ≈0）。
- 路径 1（隔离/优化）的可行方向是 **render+loss/掩膜块**：先补子计时（render、掩膜、各 loss 项）
  与 GPU 利用率/竞争采样，再决定是否有可向量化/精简空间；同时可用"无 FAST-LIVO2 同机负载"的
  对照 run 验证竞争占比（属新预注册，不在本轮）。
- 路径 2/3 的依据：本轮只证明"慢在 render 段且非事件驱动"，**不足以**判定 14 Hz 是平台硬上限；
  需上述细分证据后才能评估"是否值得先试路径 1"。
- 门槛②（`voxel_source_hz` ~1 Hz）的语义问题（随机历史采样 + ordered 单调前进）仍待 Planner 处置
  （见 `s6_analysis.md` §7 P2），与本次耗时诊断相互独立。

## 6. 局限

1. **单次 run**（plan §12.3 规定），不做可重复性判定；与 run001/002 的 FPS 量级一致可部分互证。
2. **[TIMING] 日志有 ~52.24 秒记录间隙**（iter1000 evaluation stoppage），窗口末段统计仅覆盖
   已记录训练步骤，**不代表在线完整循环的全部耗时**（evaluation cost 未计入）。
3. `[TIMING]` 的 `render` 段为粗粒度主机侧区间（含 loss/掩膜/同步），`total` 不含 step 后处理（13 ms 差额）；
   Python wall-clock 计时不构成 CUDA 同步 profiling。
4. 系统事件计数来自 `logwarn_throttle` 日志文本匹配，**日志计数 ≠ 实际事件计数**；
   `align_events()` 的边界裁剪已由 T-S6-5-R1 修正（裁剪后 coverage 41.62/60 s，≈30% 未纳入对齐，
   `near` 与结论方向不变，§3.1）；5 s 分箱已按 `t1≤t≤t2` 裁剪、末桶为闭区间。
5. `frame_flush` 仅 5 次，相关性不可靠；`densify` 中位=0 是稀疏触发结果，不代表无优化价值。
6. 未采集 GPU 利用率/CPU 占用，无法直接量化 FAST-LIVO2 同机竞争。
7. sim 时钟下时间戳为 bag 时间，与 wall-clock 运行的分段耗时未做跨模式比较。

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §12.3 T-S6-5（诊断性运行，阶段 6 关闭后路径选择前置）
代码修改：scripts/s6_run_online.py 新增 --verbose-logs（透传 --verbose_slam_logs，仅诊断用）；
  新增只读 scripts/s6_analyze_timing.py；未改训练数值路径
实验命令与输入：conda run ... scripts/s6_run_online.py --run-id run_diag001 --mode full
  --clock-mode sim --verbose-logs（同 bag/同命令，仅加 verbose）；1 次 run，120 s 窗口
产物路径：docs/stage6/s6_run_diag001_raw_results/（train_stdout.log、fps_log.csv、loss_log.csv、
  run_notes.md 等）；output/s6/s6_timing_diagnosis.json；本文件
实际结果（含失败样本）：
  verbose 开销可忽略（14.1 Hz vs 基线 14.1/14.4）；
  分段中位：render 39.5ms(70.5%) / optstep 11ms(19.6%) / backward 4ms(7.1%) / wait·densify·dynprune≈0；
  total 56ms vs iter_ms 69ms（13ms 为 step 后处理）；
  慢迭代（≥p90=89ms，98/822）与系统事件 enrichment 0.87–1.18、分箱相关 ≤0.30 → 无强关联
  （T-S6-5-R1 边界裁剪修正后复算：coverage 41.98→41.62 s、near 不变、结论方向不变）
验收门槛：不设通过/失败（纯诊断）；H6 与阶段 6 状态不变（§12.2）
边界条件与剩余风险：§6（单 run、render 段粒度粗、无 GPU 利用率采样）
阶段性结论：瓶颈集中在 render+loss/掩膜段且非被计数事件驱动；densify/dynprune 无优化价值；
  路径 1 需先补子计时与竞争对照
建议下一步：Planner/用户裁定路径 1/2/3；若选路径 1，需先预注册"子计时+无 FAST-LIVO2 对照"诊断
论文证据更新：无（诊断性运行，按 §12.3 不写入 paper_evidence）
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §12.3（2026-09-17 预注册）；review.md §AX 接受的 agent 执行先例 |
| 执行脚本 | `scripts/s6_run_online.py --verbose-logs`（本提交） |
| 分析脚本 | `scripts/s6_analyze_timing.py` → `output/s6/s6_timing_diagnosis.json`（本提交） |
| 原始数据 | `docs/stage6/s6_run_diag001_raw_results/`（含 `run_notes.md`、`s6_run_meta.json`、`gs_git.txt`、`bag_sha256.txt`） |
| 基线对照 | `output/s6/s6_analysis.json`（run001/run002 冻结结果） |
| 环境 | gs_env + ROS Noetic sim time + FAST-LIVO2 dirty `b145cbdd`；RTX 3060 Laptop 6 GB |
