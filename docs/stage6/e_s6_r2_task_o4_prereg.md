# E-S6-R2 Task-O4 预注册：host 尾延迟分量归因（路线 A）

**状态**：预注册冻结（2026-09-29），实施前冻结；本文件先于任何 Task-O4 插桩代码或 run 提交。  
**性质**：E-S6-R2 优化轮路线 A（host 尾延迟归因，**不改训练语义**）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。  
**依据**：`review.md §BM`（Task-O3 复审，2026-09-29）、`docs/stage6/e_s6_r2_task_o3_prereg.md`（Task-O3 预注册）、`docs/stage6/e_s6_r2_task_o3_report.md`（Task-O3 归因报告）。

---

## 0. 背景与 Task-O3 留下的缺口

Task-O3 修正了训练侧计时口径（backward GPU 中位 12.6 ms、optimizer 仅 1.1 ms、raster event 中位 4.2 ms），并发现**当前最重要的尾延迟在 host 侧**：`render_cpu_wall` 中位 7.4 ms 但 p90 ~41–42 ms，减去 raster event 后约 37–38 ms 未定位。§BM 明确要求该量只能称「**未定位 host/synchronization 候选**」，不得写成已确认的 CPU/GIL/ROS 原因。

**本设计首先指出一个口径问题**：`render_cpu_wall`（train_slam.py:2506 包夹）在 breakdown 分支下包含**四段性质不同的时间**，而 Task-O3 报告的 `render_cpu_wall − raster_gpu_event` 把它全部归入「同步」：

| 段 | 内容 | 性质 | 代码位置 |
| --- | --- | --- | --- |
| ① `pre_sync_wall` | breakdown 分支首个 `torch.cuda.synchronize()`，排空**前一轮遗留**全部 GPU 工作（backward / densify / optimizer kernel） | GPU 排队效应，非 render 自身成本 | train_slam.py:2502 |
| ② `render_prep_wall` | `synchronize()` 返回 → `evt_raster_start.record()`：`zeros_like`、`GaussianRasterizationSettings` 构造、`get_xyz`/`get_scaling`/`get_rotation`/`get_opacity`/`get_features` 属性访问 | Python/GIL | gaussian_renderer/__init__.py:31–100 |
| ③ raster kernel | 已由 CUDA event 单独测得（中位 4.2 ms、p90 5.2–5.5 ms） | 已知，不作本轮对象 | — |
| ④ `render_post_wall` | `evt_raster_end` → `render()` 返回：`allmap` 切片、`depth_to_normal` → `depths_to_points`（**每次调用重建 W×H `meshgrid` 与 `(H·W,3)` 张量**，utils/point_utils.py:17–24）、`surf_depth`/`surf_normal` 计算 | 未测；含每帧重复的 host 构造 | gaussian_renderer/__init__.py:140–171 |
| ⑤ `post_sync_wall` | breakdown 分支第二个 `torch.cuda.synchronize()`，等待 raster 完成 | 同步 | train_slam.py:2509 |

**四段（①、②、④、⑤）的 p90 拆分即本任务目标**，不引入任何训练语义改动。

---

## 1. 插桩设计（代码先于 run 冻结）

### 1.1 新增 host timer（扩展已交付的 `TimingDetail`）

在 `train_slam.py` 的 forward 分支（现有 2500–2510）内补充四个 host timer，全部写入现有 `[TIMING_DETAIL]` 行（扩列，不新增日志类型）：

| 字段 | 定义 |
| --- | --- |
| `pre_sync_wall` | breakdown 首个 `synchronize()` 前后 wall-clock |
| `render_prep_wall` | 首个 `synchronize()` 之后 → raster event start 之前；**由 `render()` 内部上报**（见 §1.2） |
| `render_post_wall` | raster event end 之后 → `render()` 返回前；**由 `render()` 内部上报** |
| `post_sync_wall` | breakdown 第二个 `synchronize()` 前后 wall-clock |

**取值约束**：非 breakdown 路径下 `pre_sync_wall`/`post_sync_wall` 记为 `-1`（不存在该同步）；四个分量在 breakdown 下应满足
`pre_sync_wall + render_prep_wall + raster_gpu_event + render_post_wall + post_sync_wall ≈ render_cpu_wall`
（残差为 `render()` 调用开销与计时器自身开销，须单列报告残差，不得默认归零）。

### 1.2 `render()` 内部上报

`gaussian_renderer/__init__.py` 的 `render()` 在 `timing_detail is not None` 时，于函数入口、`evt_raster_start.record()` 之后、`evt_raster_end.record()` 之后、函数返回前各记一次 host 时间戳，写回 `timing_detail` 的 `render_prep_wall_ms` / `render_post_wall_ms`。

**计时器开销约束**：仅 host `time.time()` 调用（4 次/迭代），不使用额外 CUDA event，**不新增 per-iteration `synchronize()`**（Task-O3 已证明 K=1 event 读取带来 ~3 ms/iter 串行化开销）。因此本插桩的 event 采样保持 K=4（与 rb_diag007 一致），host timer 每迭代。

```text
[TIMING_DETAIL] iter=<N> raster_gpu_event=<ms> backward_gpu_event=<ms> optimizer_host=<ms>
  render_cpu_wall=<ms> pre_sync_wall=<ms> render_prep_wall=<ms> render_post_wall=<ms>
  post_sync_wall=<ms> residual=<ms> gaussian_count=<N> visible_count=<N>
  extend_epoch=<N> gpu_mem_allocated_mb=<MB>
```

### 1.3 分箱维度（沿用 Task-O3，不新增）

`gaussian_count` / `visible_count` / `extend_epoch` / `gpu_mem_allocated_mb` 沿用 Task-O3 已交付字段，用于交叉核对（例如 `render_post_wall` 是否随高斯数增长）。

---

## 2. run 规格

| 参数 | 值 |
| --- | --- |
| bag / 时钟 / 窗口 | Dynamic01.bag + FAST-LIVO2 同机；sim；`[T1, T1+60s]` |
| 代码基准 | Arm D（`--use_epoch_dedup` 开启，与阶段 3 一致） |
| 插桩 | `--enable_render_breakdown --enable_timing_detail`，event 采样 K=4 |
| run 标识（主） | `rb_diag009` |
| run 标识（独立复现） | `rb_diag010`（新进程、同规格，用于跨 run 稳定性判定） |
| 对照 | `rb_diag006`（同会话无 detail 控制，用于插桩开销核对） |

**两次 run**：本任务是归因任务，但四分量拆分的稳定性直接影响后续方向选择，故要求**两次独立 run**（§BM 对单 run 的既有约束）。两 run 不共享进程/GPU 状态。

---

## 3. 判定门槛（**冻结：50%**）

以 `render_cpu_wall` 的 **p90** 为分母（记 `P90_TOTAL`），四个分量各自的 p90 记 `p90(pre_sync)`、`p90(prep)`、`p90(post)`、`p90(post_sync)`。

**主判定**：

| 条件 | 判定 | 后续方向 |
| --- | --- | --- |
| 存在某分量 `p90(·) / P90_TOTAL ≥ 0.50` | **已定位**（单一主导分量） | 按该分量性质定方向（见 §4） |
| 无分量 ≥0.50，但两分量之和 ≥0.70 | **部分定位** | 需在报告中说明两者性质，方向可合并申报 |
| 全部条件不满足 | **未能定位** | 转 py-spy 或更深层 profiler；若该路径成本过高，按停止条件回到 §12.7 |

**次判定（量级核对）**：四分量之和与 `P90_TOTAL` 的残差（`residual`）在两次 run 中的 p90 均须 `<10% P90_TOTAL`；若超出，说明口径仍有未覆盖区间，主判定结论须降级登记。

**稳定性要求**：主判定结论须在 `rb_diag009` 与 `rb_diag010` 两次独立 run 中**同向且同分量**；若两次 run 的主导分量不同，结论须降级为「分量间量级接近，未形成单一主导」。

---

## 4. 判定分支与后续方向

| 主导分量 | 机制解读（须在报告中以证据区分，不得直接断言） | 后续候选方向 |
| --- | --- | --- |
| `pre_sync_wall` | 前一迭代 GPU 工作（backward 12.6 ms 中位 + densify/optimizer kernel）在第一处 `synchronize()` 处排空；p90 由 GPU 队列深度驱动 | 减少同步点、backward/densify kernel 归因；**属 GPU 侧方向，与 host 无关** |
| `render_prep_wall` | `zeros_like` / settings 构造 / 属性访问中的 Python-GIL 开销（含 `get_features` 的 `torch.cat`） | 缓存 `get_features` 结果、预构造 settings 静态字段；须独立预注册（改代码路径） |
| `render_post_wall` | `depths_to_points` 每帧重建 `meshgrid`/`(H·W,3)` 张量 + `depth_to_normal` 的 `zeros_like`/`cross`/`normalize` | 缓存 `intrins`/`rays`（仅随相机内参变化）、避免每帧 `zeros_like`；**属确定性 host+GPU 开销削减，低风险，但仍须质量守卫** |
| `post_sync_wall` | 等待 raster kernel 完成本身（raster event 中位仅 4.2 ms，若此项为大则说明队列前有积压） | 与 `pre_sync_wall` 合并解读为 GPU 排队问题 |

**措辞约束（照录 §BM）**：在给出直接证据前，不得把任何分量写成「已确认的 CPU/GIL/ROS 原因」；`render_post_wall` 含 `depth_to_normal` 的 GPU kernel，不能仅凭 host timer 断言其为纯 host 开销——须以 CUDA event 或逐项计时佐证。

---

## 5. 插桩开销验收

与 `rb_diag006`（同会话、无 detail）对照，**沿用 Task-O3 预算**：

| 指标 | 可接受范围 |
| --- | --- |
| 窗口 FPS 中位 | Δ <0.5 Hz |
| `iter_ms_mean` 中位 | Δ <2 ms |
| 完整墙钟 | Δ <5 s |

四分量插桩仅增加 4 次 `time.time()`/迭代，预期远低于 Task-O3 的 K=1 event 读取开销；若仍超预算，按边界条款降为每 K 迭代采样 host timer 并如实登记。

**证据使用约束（照录 §BM）**：本任务的插桩数据**不得作为优化收益证据**；它只用于定位分量归属。

---

## 6. 完成条件与交付物

**完成条件**：
1. `[TIMING_DETAIL]` 四分量在窗口内覆盖全部完成迭代，残差 p90 `<10% P90_TOTAL`。
2. 主判定按 §3 的 50% 门槛给出结论（已定位 / 部分定位 / 未能定位）。
3. 结论在 `rb_diag009`/`rb_diag010` 两次独立 run 中同向同分量。
4. 插桩开销在 §5 预算内。
5. 报告给出**下一轮方向**，并明确该方向是**归因**还是**语义改动消融**（后者须另立预注册）。

**交付物**：
| 文件 | 内容 |
| --- | --- |
| `train_slam.py` | 四 host timer 扩展 |
| `gaussian_renderer/__init__.py` | `render()` 内 prep/post 时间戳上报 |
| `scripts/s6_analyze_timing_detail.py` | 扩展四分量 p90 拆分与残差核对 |
| `docs/stage6/s6_rb_diag009_raw_results/`、`s6_rb_diag010_raw_results/` | 两次 run 原始产物 |
| `docs/stage6/e_s6_r2_task_o4_report.md` | 分量归因报告 + 下一轮方向 |

---

## 7. 停止条件

- 若主判定为**未能定位**（无分量 ≥0.50、两分量和 <0.70），或残差 p90 ≥10% 无法收敛：转 py-spy（需安装并确认对 GPU 进程采样权限）或更深层 profiler；**该转进须另立预注册**。若该路径成本不可接受，按 review §BM 停止条件回到 `plan.md §12.7` 目标/收尾裁定。
- 若主判定为**已定位**且方向属语义改动（如缓存 `get_features`、削减 visible-count）：须另立预注册，固定输入/seed/质量守卫/完整墙钟/≥2 次配对 run；不得与锁外去重或其它改动合并。
- **整体优化轮停止条件（§BM 照录）**：某项消融若在两次配对 run 中不能把总吞吐提高到接近目标，或质量回退超过预注册范围，停止堆叠优化，回到 §12.7 目标/收尾裁定。

---

## 8. §8 固定模板前置登记

```text
步骤编号与状态：
  E-S6-R2 Task-O4（host 尾延迟分量归因，路线 A）：预注册冻结（本文件）；插桩与 run 待执行。
假设（可证伪）：
  H1：Task-O3 报告的 ~38 ms host 尾（render_cpu_wall − raster_gpu_event）存在单一主导分量，
      其 p90 占 render_cpu_wall p90 的 ≥50%。
  可证伪点：四个分量（pre_sync / render_prep / render_post / post_sync）中无一 ≥0.50，
      且任意两分量之和 <0.70 → H1 不成立，判定「未能定位」。
唯一变量与对照组：
  变量：四分量 host timer 插桩（扩展 TimingDetail）。
  对照：rb_diag006（同会话无 detail）；rb_diag009 与 rb_diag010 互为跨 run 复现。
  两 run 其余参数完全固定（Arm D 代码基准，不改训练语义）。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机，sim 时钟，T1+60s 固定窗口；Arm D 基准。
  Task-O3 的 rb_diag005/006/007/008 不作为本任务数据（插桩不同）。
通过/失败/无结论门槛：
  已定位：存在分量 p90/P90_TOTAL ≥0.50，且两次 run 同向同分量。
  部分定位：无分量 ≥0.50，但两分量和 ≥0.70。
  未能定位：以上均不满足 → 转 py-spy 或停止优化轮。
  附加：残差 p90 <10% P90_TOTAL；插桩开销 ΔFPS <0.5 Hz 且 Δiter_ms_mean <2 ms。
边界条件与预期失败模式：
  预期失败：四分量量级接近（例如大量步同时受 GPU 排队与 host 准备影响）→ 降级为
    「分量间量级接近，未形成单一主导」，转更深层 profiler。
  若 render_post_wall 主导但其中含 GPU kernel → 须以 CUDA event 佐证，不得仅凭 host timer 断言。
实际结果：
  待执行（2026-09-29）。
阶段性结论（含反证和残余疑点）：
  待执行。
下一步决策：
  按分量归属决定下一轮：GPU 排队方向 / host 准备方向 / raster 后处理方向；
  若属语义改动消融，另立预注册后实施。
论文证据更新：无（诊断性任务）。
```
