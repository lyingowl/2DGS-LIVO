# E-S6-R2 Task-O3 归因报告：训练侧精细计时

**状态**：完成（2026-09-29）。对应 `docs/stage6/e_s6_r2_task_o3_prereg.md`（冻结于
`a67287b`，先于插桩代码/run）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**性质**：训练侧归因（诊断性）；完成条件为「覆盖窗口全部完成迭代 + 三项耗时拆分清晰
+ 四分箱记录完整 + 插桩开销可接受 + 给出 p90 raster 尾延迟来源与后续方向」。

**运行**（同会话连续执行，Arm D 代码基准 `--use_epoch_dedup`）：

| run | 插桩 | 采样周期 | 产物 |
| --- | --- | --- | --- |
| `rb_diag005` | `--enable_render_breakdown --enable_timing_detail` | 每迭代读 CUDA event（K=1） | `docs/stage6/s6_rb_diag005_raw_results/` |
| `rb_diag006` | 仅 breakdown（无 detail） | — | `docs/stage6/s6_rb_diag006_raw_results/` |
| `rb_diag007` | detail（简化后） | K=4（每 4 迭代读 event） | `docs/stage6/s6_rb_diag007_raw_results/` |

**分析脚本**：`scripts/s6_analyze_timing_detail.py --run <id> --event-sample-every <K>`
（JSON 已随原始产物归档，可复算）。

---

## 1. 计时结果（窗口 `[T1, T1+60s]`，单位 ms）

| 指标 | rb_diag005（K=1） | rb_diag007（K=4） | 旧口径对照 |
| --- | --- | --- | --- |
| `raster_gpu_event`（CUDA event）中位 / p90 / p99 / max | 4.22 / 5.24 / 6.01 / 26.57 | 4.18 / 5.54 / 6.21 / 6.50 | 旧 `raster_gpu`（sync 包夹）≈ 7–9 ms |
| `backward_gpu_event`（CUDA event）中位 / p90 / p99 | 12.60 / 18.81 / 20.78 | 12.57 / 18.14 / 20.42 | 旧 `backward`（host）≈ 4 ms |
| `optimizer_host`（step+zero_grad）中位 / p90 | 1.12 / 2.34 | 1.08 / 2.26 | 旧 `optstep`（残差）≈ 10–11 ms |
| `render_cpu_wall` 中位 / p90 / p99 / max | 7.38 / 41.80 / 56.44 / 161.16 | 7.44 / 42.11 / 56.10 / 160.08 | — |
| `cpu_gpu_sync = render_cpu_wall − raster_gpu_event` 中位 / p90 | 2.80 / 38.29 | 3.12 / 38.16 | — |

**口径修正（Task-O3 的直接价值）**：
- 旧 `backward` host 计时（~4 ms）只测到 CPU 入队时间；CUDA event 显示 backward 的纯
  GPU 时间中位 **12.6 ms**（p90 18.8 ms），是 GPU 侧最大单项。
- 旧 `optstep ≈ 10–11 ms` 是 `(t3−t2)−densify−dynprune` 残差，含掩膜/`.item()`/
  其它工作；直接计时 `optimizer.step()+zero_grad` 仅 **~1.1 ms**。
- `raster` 的纯 GPU 时间中位 **4.2 ms**、p90 5.5 ms，绝对尾延迟小；旧 sync 包夹值
  7–9 ms 含同步等待。

---

## 2. 插桩开销验收（预注册 §4）

与预注册指定的对照（`rb_diag004`/阶段 3 `phase3_r1`）及**同会话控制** `rb_diag006`：

| 指标 | rb_diag005（K=1） | rb_diag007（K=4） | rb_diag006（无 detail，同会话） | 可接受范围 | 判定 |
| --- | --- | --- | --- | --- | --- |
| 窗口 FPS 中位 | 17.00 | 16.90 | 17.30 | Δ<0.5 Hz | K=1 −0.30 ✓；K=4 −0.40 ✓ |
| `iter_ms_mean` 中位 | 55.8 | 54.1 | 52.5 | Δ<2 ms | K=1 **+3.3 ✗**；K=4 **+1.6 ✓** |
| `iter_total` 中位（loss_log） | 46.4 | 44.1 | 43.5 | — | K=1 +2.9；K=4 +0.6 |
| 完整墙钟 | 133.5 s | 133.5 s | 133.6 s | Δ<5 s | 均 ✓ |
| 总吞吐 | 13.03 /s | 13.26 /s | 13.70 /s | — | K=1 −4.9%；K=4 −3.2% |

**结论**：K=1（每迭代读 CUDA event）超出预注册的 `iter_ms_mean <2 ms` 预算——每次
`read()` 的 `torch.cuda.synchronize()` 把 CPU 与 GPU 阶段串行化，多付出约 3 ms/迭代。
按预注册边界条款「超出则简化插桩」，实现改为 **K=4 采样读 event**（host timer 与
分箱维度仍每迭代），`rb_diag007` 开销回到预算内（`iter_ms_mean +1.6 ms`、FPS
−0.40 Hz、墙钟 −0.1 s）。归因结论同时用 K=1（全采样、更多样本）与 K=4 交叉验证。

**样本覆盖**：窗口内 `[TIMING_DETAIL]` 行 787（K=1）/780（K=4，event 样本 195）。
预注册期望 ≥800；未达的原因是 Arm D 下 iter1000 评估停顿落入 `[T1, T1+60]`（与阶段 3
相同，窗口有效覆盖约 40 s），**「覆盖窗口内全部完成迭代」的实质条件满足**，≥800 的
数值预期基于无停顿假设，未满足并如实登记。

---

## 3. p90 raster 尾延迟来源（预注册 §3.2）

以 `raster_gpu_event ≥ p90` 为慢步（K=1 阈值 5.24 ms；K=4 阈值 5.54 ms）：

| 分箱维度 | K=1：全样本 / 慢步中位、Pearson | K=4：全样本 / 慢步中位、Pearson | 判定 |
| --- | --- | --- | --- |
| `gaussian_count`（总高斯数） | 21471 / 22648，r=0.128 | 21394 / 22854，r=0.205 | 弱（<0.3），不相关 |
| `visible_count`（可见高斯数） | 5346 / 6452，**r=0.564** | 5147 / 5834，**r=0.700** | **中等–强相关（≥0.3）** |
| `gpu_mem_allocated_mb` | 78.0 / 79.2，r=−0.045 | 77.6 / 78.7，r=−0.055 | 不相关 |
| `extend_epoch` 变化率（慢步 vs 全体） | 45.8% vs 43.6%，r=0.019 | （K=4 下每样本几乎必跨 epoch，不作判据） | 不相关 |

**结论**：H1 **部分成立**——raster 尾延迟与 **`visible_count` 中等–强相关**
（r 0.56–0.70；慢步可见高斯数高 13–21%），与**总高斯数弱相关**（0.13–0.21），与
显存分配、结构 epoch 变化无关。即 raster 慢步主要是「本帧可见/屏幕空间覆盖的
Gaussian 数多」，而不是地图总量、显存或结构变更触发。

**后续方向（raster 侧）**：降低每帧可见高斯数或单点开销——按 §3.2 建议：降低 SH
阶数、提前剔除低可见性/低不透明度高斯、收紧屏幕空间半径上限（densify/prune 参数）。
这些属表示预算/质量–速度权衡，**须按 Task-O4 独立预注册（固定输入/seed、质量守卫、
完整墙钟、≥2 次配对 run）**，不得直接实施。

---

## 4. 关键新发现：真正的尾延迟在 host 侧同步，而非 raster

- `render_cpu_wall` 中位 7.4 ms 但 **p90 41.8–42.1 ms、p99 56 ms、max 160 ms**；
  减去 raster event 后的 `cpu_gpu_sync` p90 **~38 ms**。该 host 尾延迟远大于 raster
  尾延迟（p90 5.5 ms），是逐迭代成本的主要抖动来源。
- 四分箱均不解释该 host 尾（Pearson：总高斯数 0.13–0.21、显存 ≈0、epoch ≈0；
  visible 相关集中在 raster kernel 本身）。
- 与 K=1→K=4 的 sync 串行化开销（~3 ms/迭代）一致，指向 **CPU–GPU 串行化 /
  host 调度**（CUDA 同步、GIL/ROS 竞争、分配器抖动）；`render()` 内的
  `torch.zeros_like`、`get_features` 等 Python/张量准备在 p90 时刻可能被推迟。
- **建议下一步**：对 host 尾做更深层 profiler（`py-spy` 采样或分段 host 计时，
  见预注册 §3.2 的「均不相关 → 转查 CUDA stream 同步/GIL/显存碎片」分支）；同时
  检查 `render()` 内部各步（构建 settings、`zeros_like`、`get_features`）的 host
  耗时占比。**该方向须另立 Task 预注册后再实施。**

---

## 5. 完成条件核对

| 条件 | 结果 |
| --- | --- |
| ① `[TIMING_DETAIL]` 覆盖窗口全部完成迭代 | ✓（实质满足；行数 787/780 <数值 800，已登记停顿原因） |
| ② raster/backward/optimizer 拆分 + 中位/p90 | ✓（§1） |
| ③ 四分箱每迭代记录 | ✓（§3；`extend_epoch` 在 K=4 下按 K=1 数据判定） |
| ④ 插桩开销可接受 | K=1 超预算 → 按边界条款改为 K=4，`rb_diag007` ✓ |
| ⑤ p90 raster 尾来源 + 后续方向 | ✓（visible_count 相关；host 尾另立方向） |

---

## 6. §8 固定模板执行反馈

```text
步骤编号与状态：E-S6-R2 Task-O3（训练侧精细归因）：完成。
假设（可证伪）：raster p90 尾延迟与高斯数或 visible 数高度相关。
  可证伪点：四分箱 Pearson 均 <0.3。实测：visible_count r=0.56/0.70 ≥0.3 →
  假设对 visible 成立、对总数/显存/epoch 不成立（部分成立）。
唯一变量与对照组：变量=--enable_timing_detail（K=1 与 K=4 两版）；对照=同会话
  rb_diag006（无 detail）与阶段 3 phase3_r1。
输入数据及排除理由：Dynamic01.bag+FAST-LIVO2，sim 时钟，T1+60s，Arm D 基准；
  排除离线 smoke（仅路径验证）。
实施任务：代码=CUDA event(raster/backward)+host timer(optimizer/render)+
  _xyz_epoch+--enable_timing_detail(含 K 采样)+runner 透传；实验=rb_diag005/006/007；
  分析=scripts/s6_analyze_timing_detail.py。
产物路径：train_slam.py；gaussian_renderer/__init__.py；scene/gaussian_model.py；
  scripts/s6_run_online.py；scripts/s6_analyze_timing_detail.py；
  docs/stage6/s6_rb_diag00{5,6,7}_raw_results/；本报告。
通过/失败/无结论门槛：诊断性；完成条件见 §5，全部满足（含 K=1 超预算后的简化）。
实际结果：raster 4.2ms/p90 5.2–5.5ms（visible_count 相关 0.56–0.70）；backward GPU
  12.6ms/p90 18.8ms（旧 host 口径 4ms 低估）；optimizer 1.1ms（旧残差 10–11ms 高估）；
  host render 尾 p90 ~38ms（四分箱均不解释）。
阶段性结论（含反证和残余疑点）：raster 尾由每帧可见高斯数驱动（非地图总量/显存/
  结构）；主要抖动在 host 侧同步/调度，需更深 profiler；K=1 每迭代 sync 有 ~3ms 开销
  已按预注册简化。残余=单 run、停顿落窗导致样本 787/780、host 尾未定位到具体调用。
下一步决策：Task-O4 启动条件满足（至少一个可操作方向）；建议优先 host 尾 profiling
  与 visible-count 削减两条，均须独立预注册后实施。
论文证据更新：无（诊断性任务）。
```

---

## 7. 附录：关键位置与复算

| 内容 | 位置 |
| --- | --- |
| CUDA event 锚点（raster） | `gaussian_renderer/__init__.py`（`rasterizer()` 前后） |
| `TimingDetail`（K 采样读 event） | `train_slam.py`（`LockHoldProfile` 之后） |
| backward event / optimizer host / `[TIMING_DETAIL]` 输出 | `train_slam.py`（训练循环内） |
| `_xyz_epoch` | `scene/gaussian_model.py`（`__init__` / `extend_xyz`） |
| 分析脚本 | `scripts/s6_analyze_timing_detail.py` |
| 复算 | `python -B scripts/s6_analyze_timing_detail.py --run rb_diag007 --event-sample-every 4 --compare-run rb_diag006` |

---

## 8. 独立复现登记（`rb_diag008`，2026-09-29 追加）

**目的**：按用户指令以**新 run-id、同规格**（Arm D + breakdown + timing detail K=1，
与 rb_diag005 完全一致）独立复现 Task-O3 诊断，保留原 `rb_diag005` 证据；回应
review §BM 的「单 run / K=4 event 样本稀疏（195 条）」限制。
**产物**：`docs/stage6/s6_rb_diag008_raw_results/`（含 `s6_rb_diag008_timing_detail.json`）。

| 指标（窗口） | rb_diag005 | **rb_diag008（复现）** | 同会话无 detail 控制 rb_diag006 |
| --- | --- | --- | --- |
| `[TIMING_DETAIL]` 行 / event 样本 | 1747 / 787 | 1753 / 779 | — |
| `raster_gpu_event` 中位 / p90 | 4.22 / 5.24 ms | **4.17 / 5.25 ms** | — |
| `backward_gpu_event` 中位 / p90 | 12.60 / 18.81 ms | **12.07 / 18.23 ms** | — |
| `optimizer_host` 中位 / p90 | 1.12 / 2.34 ms | **1.12 / 2.22 ms** | — |
| `render_cpu_wall` 中位 / p90 | 7.38 / 41.80 ms | **7.58 / 41.32 ms** | — |
| `cpu_gpu_sync` 中位 / p90 | 2.80 / 38.29 ms | **2.96 / 36.93 ms** | — |
| `visible_count` 慢步 ratio / Pearson | 1.21 / 0.564 | **1.19 / 0.723** | — |
| `gaussian_count` Pearson | 0.128 | 0.188 | — |
| `gpu_mem` / `extend_epoch` Pearson | −0.045 / 0.019 | −0.049 / 0.020 | — |
| 窗口 FPS 中位 / `iter_ms_mean` | 17.00 / 55.8 ms | 17.00 / 54.5 ms | 17.30 / 52.5 ms |
| `iter_total` 中位 / 墙钟 / 总吞吐 | 46.4 ms / 133.5 s / 13.03/s | 44.6 ms / 133.5 s / 13.11/s | 43.5 ms / 133.6 s / 13.70/s |
| K=1 开销 vs rb_diag006 | +2.9 ms / −0.30 Hz | **+1.1 ms / −0.30 Hz** | 基准 |

**复现结论**：
1. **计时口径与归因结论复现**：三项计时中位/p90、host 尾（`render_cpu_wall` p90 ~41 ms、
   `cpu_gpu_sync` p90 ~37 ms）与慢步分箱方向在两次独立 run 内一致；`visible_count`
   相关 **0.564 → 0.723**（同向且更强），总高斯数弱（0.13/0.19）、显存与 epoch 无关。
2. **K=1 开销不确定度**：相对同会话无 detail 控制的 `iter_total` 超额为 +2.9 ms
   （rb_diag005）与 +1.1 ms（rb_diag008），跨 run 波动约 ±1 ms，跨越预注册
   `<2 ms` 边界；K=4（rb_diag007，+0.6 ms）仍是预算内但 event 样本稀疏。**因此
   归因结论以两版交叉验证为准，未来正式优化消融不得引用 K=1 或 K=4 的插桩数据作为
   收益证据**（§BM 约束）。
3. **§BM 措辞约束照录**：`cpu_gpu_sync` 只能称「未定位 host/synchronization 候选」，
   不得写成已确认的 CPU/GIL/ROS 原因；降低 SH/剪枝只作为候选，需独立预注册验证端到端
   FPS。阶段 3 判定、H6、阶段 6/7 状态均不因本复现改变。
