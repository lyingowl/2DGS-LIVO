# E-S6-R2 Task-O4b 预注册：`render_prep_wall` 内调用级细分（路线 A 第二阶段）

**状态**：预注册冻结（2026-09-29），**先于任何 Task-O4b 插桩代码或 run 提交**。  
**性质**：E-S6-R2 优化轮**路线 A 第二阶段**（host 尾调用级归因，**仍是归因，不改训练语义**）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。  
**依据**：`review.md §BO`（Task-O4 复审，2026-09-29）、`docs/stage6/e_s6_r2_task_o4_prereg.md`（Task-O4 预注册，冻结于 `b122970`）、`docs/stage6/e_s6_r2_task_o4_report.md`（Task-O4 结果报告）。

---

## 0. 背景与 O4 留下的缺口

Task-O4 已在两次独立 run 中把 O3 的 ~38 ms 未定位 host 尾**稳定分解到单一主导分量 `render_prep_wall`**（p90 34.18/36.10 ms，占 `render_cpu_wall` p90 的 84.4%/82.3%；残差 p90 −4.9%/−4.0%；`pre_sync_wall`/`post_sync_wall` p90 ≤0.5 ms）。**该区间的中位仅约 1.0 ms，问题在其尾部。**

review §BO 明确：当前实际约束只能定位到「**`render()` 入口 → raster event start 的准备区间**」，「**但还不能定位到具体调用或断言是 CPU/GIL/ROS**」，并列出候选内容：`zeros_like`、settings/rasterizer 构造、属性访问、`get_features` 的 `torch.cat`、显存分配、隐式 GPU 排队。下一步为「**预注册 prep 内调用级细分，再单独消融缓存/预构造**；不能把 O4 的归因结果直接当作优化收益」。

**本任务即该调用级细分**，仍属归因，不引入任何训练语义改动。

### 0.1 代码勘察（决定分段边界，2026-09-29）

`gaussian_renderer/__init__.py` 的 prep 段（`_t_entry` → `evt_raster_start.record()`）实际调用序列：

| 序号 | 代码 | 说明 |
| --- | --- | --- |
| ① | `torch.zeros_like(pc.get_xyz, …, requires_grad=True, device="cuda") + 0` 与 `retain_grad()` | `pc.get_xyz` 是**属性直返** `self._xyz`；本项包含一次全量 `(N,3)` 设备分配 |
| ② | `math.tan(...)` ×2 ＋ `GaussianRasterizationSettings(...)` ＋ `GaussianRasterizer(raster_settings=...)` | 纯 Python 数据组装：`GaussianRasterizer.__init__` 仅 `self.raster_settings = raster_settings`（`nn.Module` 属性赋值），**不含 CUDA 工作** |
| ③ | `means3D = pc.get_xyz`、`means2D = screenspace_points`、`opacity = pc.get_opacity` | `get_opacity` 为**直接返回** `self.opacity_activation(self._opacity)` |
| ④ | `scales = pc.get_scaling`、`rotations = pc.get_rotation`；`pipe.compute_cov3D_python` 分支（**默认 False**，实测路径不经此处） | `get_scaling`/`get_rotation` 各含**逐元素激活** |
| ⑤ | `pipe.convert_SHs_python = False`（**本仓库被强制**，分支不进入）＋ `shs = pc.get_features` | `get_features` **每帧执行一次 `torch.cat((_features_dc, _features_rest), dim=1)`**，按当前 ~44–45 K 点估算为 ~22 MB 每帧分配 |

**相机矩阵不是候选**：`viewpoint_camera.world_view_transform` / `full_proj_transform` / `camera_center` 在 `scene/cameras.py:56–59, 69–72` 于构造时已预计算为普通属性（**非 property**），构造时的 `inverse()` 不在此路径内。此项须在报告中显式排除，以免后续误优化。

**对分段的一个关键修正**：上述 ①–⑤ 是**实测调用**；两次调用之间的 Python 空隙（属性查找、字节码、以及**可能被抢占/GIL/分配器/隐式 GPU 排队占用的时间**）**不归属于任何单项**。因此本细分**必须显式测量未归属空隙**，否则会人为把它摊入相邻调用，得出错误的「主导调用」。

---

## 1. 插桩设计（代码先于 run 冻结）

### 1.1 六项逐迭代划分（扩展 `render()` 内 prep 计时）

在 `gaussian_renderer/__init__.py` 的 prep 段内插入 6 个子计时器，**全部使用 `time.time()`**（单调性由 `time.time_ns` 差异的浮点精度保证；不引入 `perf_counter` 与既有 host timer 的口径混用）：

| 字段 | 覆盖区间 |
| --- | --- |
| `prep_zeros_alloc_ms` | ① `torch.zeros_like(...) + 0` ＋ `retain_grad()` |
| `prep_settings_ctor_ms` | ② `math.tan` ×2 ＋ `GaussianRasterizationSettings(...)` ＋ `GaussianRasterizer(...)` |
| `prep_attr_base_ms` | ③ `get_xyz`（取两处中的 render 内赋值）＋ `get_opacity` |
| `prep_attr_geom_ms` | ④ `get_scaling` ＋ `get_rotation`（默认路径，`compute_cov3D_python` 分支不计） |
| `prep_features_ms` | ⑤ `pc.get_features`（含 `torch.cat`） |
| `prep_gap_ms` | **`render_prep_wall` − (①+②+③+④+⑤)**，即未归属空隙（含属性查找、字节码、抢占/GIL/分配器/隐式排队效应） |

**闭合约束（硬）**：每一迭代须满足
`prep_zeros + prep_settings + prep_attr_base + prep_attr_geom + prep_features + prep_gap = render_prep_wall`（按构造恒等）；`prep_gap ≥ 0` 的正常步占比须在报告中给出，若 `prep_gap < 0` 的步数占比 >5%，须登记为计时器自身开销不可忽略并降级结论。

### 1.2 输出方式：独立 CSV，`[TIMING_DETAIL]` 行结构不变（照录 O4 教训）

Task-O4 的插桩开销为**部分满足**（`rb_diag010` `iter_ms_mean` +4.1 ms > 预注册 +2 ms），报告已指出可归因成本（4 次 `time.time()`/迭代、K=4 event 读约 0.6 ms、1 条 rosout 日志）**不足以解释全部超额**，疑与 **rosout 调用**及 run 间环境差有关。

因此本任务：

- 六项子计时**写入独立 CSV**（`docs/stage6/s6_<run>_raw_results/s6_<run>_prep_calls.csv`），**不加入 `[TIMING_DETAIL]` 行**；
- `[TIMING_DETAIL]` 的**列名、列序、列数、字段格式与 O4 逐字节一致**，使同一分析脚本与同一 `host_components_ms` 口径可直接复算，并消除「行变长本身扰动 rosout」这一混淆；
- 独立 CSV 的写入沿用仓库既有门控：**仅当 `--enable_timing_detail` 与 `--enable_render_breakdown` 同时开启**时才写，默认路径无对象、无开销、无文件；
- CSV 写盘按 **每 N 迭代 flush**（`--prep_calls_flush_every`，默认 200），避免每迭代 `write+flush` 引入新成本。

### 1.3 不做的事（边界）

- **不新增 per-iteration `torch.cuda.synchronize()`**（Task-O3 已证明 K=1 event 读取有 ~3 ms/迭代串行化开销）；event 采样维持 **K=4**（与 O4 一致）。
- **不新增 CUDA event**；六项全部为 host `time.time()`。
- **不改变任何训练语义**：不缓存、不预构造、不改 SH 阶数、不改 densify/prune、不动锁外去重（Arm D 保持）。
- 不修改 `train_slam.py` 的 forward 计时结构（`pre_sync_wall`/`render_cpu_wall`/`post_sync_wall` 保持 O4 实现），只扩展 `render()` 内部 prep 段与 `TimingDetail` 的字段与 CSV 输出。

---

## 2. run 规格

| 参数 | 值 |
| --- | --- |
| bag / 时钟 / 窗口 | `Dynamic01.bag` + FAST-LIVO2 同机；sim 时钟；固定窗口 `[T1, T1+60s]`（与 O3/O4 同口径，不由结果事后挑选） |
| 代码基准 | Arm D（`--use_epoch_dedup` 开启，与阶段 3 / O3 / O4 一致） |
| 插桩 | `--enable_render_breakdown --enable_timing_detail`，event 采样 **K=4**，新开关 `--enable_prep_call_detail` |
| run 标识（主） | `rb_diag013` |
| run 标识（独立复现） | `rb_diag014`（新进程、同规格） |
| 对照 | `rb_diag009` / `rb_diag010`（O4 同规格；用于核对 prep 四分量口径复现）+ 同会话无 detail 对照（新增 1 次，用于开销核对） |

**两次独立 run 为硬要求**：主判定须在两次 run 中**同向同调用项**（沿用 O4 §3 稳定性要求）。

---

## 3. 判定门槛（**沿用 O4 已冻的 50% 口径；仅改分母与统计集合，此处冻结**）

### 3.1 主判定 A — 尾部迭代集合内的分解（**主判据**）

对 `render_prep_wall ≥ p90(render_prep_wall)` 的迭代（记该集合为「尾部集合」），统计六项在该集合内的**中位数**，并计算各项占**该集合内 `render_prep_wall` 中位数**的比例：

| 条件 | 判定 | 后续方向 |
| --- | --- | --- |
| 存在某项 `t_i / t_prep_tail ≥ 0.50` | **已定位到调用项** | 该项进入 §4 对应候选；消融须**另立预注册** |
| 无单一项 ≥0.50，但两项之和 ≥0.70 | **部分定位** | 报告须说明两项性质；消融须分别预注册或合并申报并说明 |
| 全部不满足 | **未定位到调用项** | 转 §3.3 分支（py-spy 须另立预注册） |

**「空隙主导」的强制分支**：若主导项为 `prep_gap`（或 `prep_gap` 占尾部集合 ≥0.50），则判定为**「未定位到具体调用」**——即 prep 段的尾部**不由任一实测调用解释**，机理解读限定为「调用间空隙／抢占／GIL／分配器／隐式 GPU 排队候选」，**不得**写成已确认的 CPU/GIL/ROS 原因（§BO 措辞约束），也**不得**据以直接进入缓存/预构造消融；下一步须另立预注册转 py-spy。

### 3.2 主判定 B — p90 口径对齐（**交叉核对**）

以 `p90(render_prep_wall)` 为分母 `P90_PREP`，六项各自的 p90 记 `p90_i`：

| 条件 | 判定 |
| --- | --- |
| 存在 `p90_i / P90_PREP ≥ 0.50` | 与 A 一致 → 结论加强 |
| 与 A 的最主导项**不同** | 结论**降级**为「A/B 口径不一致，须在报告中说明（尾部集合与 p90 不重合时的必然差异）」，不得只报其中之一 |

**A 与 B 给出不同主导项时的处理（预冻结）**：以 **A 为正式判定**（B 仅作口径对齐），但结论文本须同时给出两项结果并说明差异来源；若差异源于「尾部集合」与「p90 分位点」不是同一统计对象，须以尾部集合内中位数为主并明确标注。

### 3.3 残差/闭合与稳定性

- **闭合**：按 §1.1 恒等式，`prep_gap ≥ 0` 步数占比 ≥95%，否则降级。
- **性能复核**：本任务须**独立复核** O4 的 prep 主导性（沿用 `s6_analyze_timing_detail.py --event-sample-every 4`，输出 `host_components_ms`）。若 `render_prep_wall` 的主导性（≥0.50）在 `rb_diag013`/`rb_diag014` 中**未复现**，则本任务判定为**未能定位**，并须在报告中登记 O4 结论未复现（不得只保留 O4 结论）。
- **稳定性**：主判定 A 的结论须在两次独立 run 中同向同调用项。

---

## 4. 判定分支与后续候选（消融均须另立预注册）

| 主导项 | 机制解读（须以直接计时证据区分，不得直接断言） | 后续候选（**另立预注册**） |
| --- | --- | --- |
| `prep_zeros_alloc_ms` | `(N,3)` 逐帧分配 ＋ `requires_grad` 张量创建；可能与分配器缓存行为相关 | 复用/预分配 `screenspace_points` 缓冲（**须验证梯度语义等价**，`retain_grad` 的梯度累积语义是关键风险）；或改用 `torch.zeros` 复用 |
| `prep_settings_ctor_ms` | 纯 Python 数据组装（`NamedTuple` + `nn.Module` 属性赋值），常数级工作量；若主导则更可能说明**构造期间的抢占/字节码/属性查找**而非组装本身 | 预构造 settings 的静态字段（须逐帧替换 `viewmatrix`/`projmatrix`/`campos`）；**须证明语义等价** |
| `prep_attr_base_ms` | `get_xyz`（直返）＋ `get_opacity`（逐元素激活） | 低收益预期；若主导须复核 `opacity_activation` 实现 |
| `prep_attr_geom_ms` | `get_scaling`/`get_rotation` 的逐元素激活（`exp`/归一化） | 同上 |
| `prep_features_ms` | `get_features` 的 `torch.cat`：每帧 ~22 MB 分配（当前 ~44–45 K 点） | 缓存 SH 拼接结果（须在**每次 `_features_*` 被修改后失效**，densify/SH 升阶都会改；缓存正确性是主要风险）；或按 `active_sh_degree` 只拼接被使用的系数（**改变传给 rasterizer 的张量内容，属语义改动**） |
| **`prep_gap_ms`** | **未归属空隙**：属性查找/字节码/线程抢占/GIL/分配器/隐式 GPU 排队候选 | **不得直接进入缓存消融**；须另立预注册转 py-spy（当前环境 `py-spy` **未安装**，需先确认安装与对 GPU 进程的采样权限）或更深层 profiler；若该路径成本不可接受，按 §5 停止条件回到 `plan.md §12.7` |

**措辞约束（照录 §BM/§BO）**：在给出**调用级直接证据**前，不得把任何分量或空隙写成「已确认的 CPU/GIL/ROS 原因」；本任务的最终产物只能定位到**调用项**或**空隙**，不能据以宣称端到端 FPS 收益。

---

## 5. 插桩开销验收

与**同会话无 detail 对照**比对（沿用 O4 §5 预算）：

| 指标 | 可接受范围 |
| --- | --- |
| 窗口 FPS 中位 | Δ <0.5 Hz |
| `iter_ms_mean` 中位 | Δ <2 ms |
| 完整墙钟 | Δ <5 s |

**新增可归因成本（须在报告中逐项列出）**：每迭代 12 次额外 `time.time()`（六项各 2 次）＋ 1 行 CSV（按 §1.2 每 200 迭代 flush）。若 `iter_ms_mean` 超预算，按 O4 方式**如实登记为部分满足**，并说明超额是否可由上述成本解释；**不得**以「O4 也超了」为由免于登记，也不得据此把超预算 run 的数据当作收益证据。

**证据使用约束（照录 §BM）**：本任务插桩数据**不得作为优化收益证据**，仅用于调用级归属。

---

## 6. 完成条件与交付物

**完成条件**：
1. 六项子计时在窗口内覆盖全部完成迭代；`prep_gap ≥ 0` 步数占比 ≥95%。
2. 主判定 A 按 §3.1 给出结论（已定位到调用项 / 部分定位 / 未定位到调用项 / 空隙主导）。
3. 主判定 B（p90 口径）同时给出，差异须说明。
4. O4 的 `render_prep_wall` 主导性在本任务两次 run 中**独立复现**（≥0.50）。
5. 结论在 `rb_diag013`/`rb_diag014` 两次独立 run 中同向同项。
6. 插桩开销按 §5 判定并如实登记。
7. 报告给出下一轮方向，并明确其为**归因**（py-spy 转进）还是**语义改动消融**（后者须另立预注册）。

**交付物**：
| 文件 | 内容 |
| --- | --- |
| `gaussian_renderer/__init__.py` | prep 段六项子计时（门控） |
| `train_slam.py` | `TimingDetail` 字段与 CSV 写出；`--enable_prep_call_detail` |
| `scripts/s6_run_online.py` | 新开关透传 |
| `scripts/s6_analyze_prep_calls.py` | 六项分解、尾部集合中位数、p90 口径、gap 占比 |
| `docs/stage6/s6_rb_diag013_raw_results/`、`s6_rb_diag014_raw_results/` | 两次 run 原始产物（含 `*_prep_calls.csv`） |
| `docs/stage6/e_s6_r2_task_o4b_report.md` | 调用级归因报告 + 下一轮方向 |

---

## 7. 停止条件

- 若主判定为**空隙主导**或**未定位到调用项**：转 py-spy/更深层 profiler，**须另立预注册**；若该路径成本不可接受，按 review §BM 停止条件回到 `plan.md §12.7` 目标/收尾裁定。
- 若主判定为**已定位到调用项**且候选属代码路径改动（缓存 `get_features`、预构造 settings、复用 `screenspace_points`）：**须另立预注册**，固定输入/seed/质量守卫/完整墙钟/≥2 次配对 run；不得与锁外去重或其它改动合并；**不得预设收益方向**。
- **整体优化轮停止条件（§BM 照录）**：某项消融若在两次配对 run 中不能把总吞吐提高到接近目标，或质量回退超过预注册范围，停止堆叠优化，回到 §12.7 目标/收尾裁定。
- 本任务**不设**「达到某 FPS 即通过」的条件：它是归因任务，任何达标 run 都不解锁阶段 7（§12.7.2 item 5）。

---

## 8. §8 固定模板前置登记

```text
步骤编号与状态：
  E-S6-R2 Task-O4b（render_prep_wall 内调用级细分，路线 A 第二阶段）：预注册冻结（本文件）；
  插桩与 run 待执行。
假设（可证伪）：
  H1：O4 定位的 render_prep_wall 尾部（p90 34–36 ms）在调用级上集中于单一实测调用项
      （zeros_like / settings 构造 / 属性访问 / get_features），其占 prep 尾部中位数 ≥50%。
  可证伪点：① 无任一调用项 ≥0.50 且两项和 <0.70 → 未定位到调用项；
           ② prep_gap（未归属空隙）主导 → 判定为「未定位到具体调用」；
           ③ O4 的 render_prep_wall 主导性（≥0.50）在本任务两次 run 中未复现 → 未能定位。
唯一变量与对照组：
  变量：prep 段六项 host 子计时 ＋ 独立 CSV 输出（门控 --enable_prep_call_detail）。
  对照：rb_diag009/rb_diag010（O4 同规格，核对 prep 四分量口径）+ 同会话无 detail 对照（开销）。
  rb_diag013 与 rb_diag014 互为跨 run 复现；其余参数完全固定（Arm D，不改训练语义）。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机，sim 时钟，T1+60s 固定窗口；Arm D 基准。
  Task-O3/O4 的既有 run 不作为本任务的主数据（插桩不同），仅用于口径复现核对。
通过/失败/无结论门槛：
  已定位到调用项：A 口径下存在调用项占比 ≥0.50，且两次 run 同向同项。
  部分定位：无单项 ≥0.50，但两项和 ≥0.70。
  未定位到调用项：全不满足；或 prep_gap 主导（→ 转 py-spy，须另立预注册）。
  附加：prep_gap ≥0 步数占比 ≥95%；O4 主导性须独立复现；开销 ΔFPS <0.5 Hz、Δiter_ms_mean <2 ms。
边界条件与预期失败模式：
  预期失败①：六项量级接近 → 降级为「未定位到调用项」，转更深层 profiler。
  预期失败②：prep_gap 主导 → 说明尾部由抢占/GIL/分配器/隐式排队支配，
    不得直接进入缓存消融（这是本预注册最主要的边界设计）。
  预期失败③：O4 结论未在本任务复现 → 必须登记，不得只保留 O4 结论。
  计时器自身开销：六项各 2 次 time.time()；若 prep_gap 系统性为负，登记为计时噪声并降级。
实际结果：
  待执行（2026-09-29）。
阶段性结论（含反证和残余疑点）：
  待执行。
下一步决策：
  按主导项决定：调用项 → 另立预注册做对应消融（不得预设收益）；空隙主导 → 另立预注册转 py-spy。
论文证据更新：无（诊断性任务）。
```
