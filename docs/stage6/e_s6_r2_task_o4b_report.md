# E-S6-R2 Task-O4b 报告：`render_prep_wall` 内调用级细分

**状态**：完成（2026-09-30）。对应 `docs/stage6/e_s6_r2_task_o4b_prereg.md`（冻结于
`7eaf867`，先于插桩代码/run）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**判定（预注册 §3）**：
- **主判定 A（尾部集合内分解）：已定位到调用项 —— `prep_zeros_alloc_ms`**
  （占尾部集合 `render_prep_wall` 中位数的 **69.2%（rb_diag013）/ 78.6%（rb_diag014）**，
  两次 run 同向同项）；
- **主判定 B（p90 口径）**：top 同为 `prep_zeros_alloc_ms`，与 A 一致（结论加强）；
- **`prep_gap ≥ 0` 占比 100%**（要求 ≥95%）；**O4 的 `render_prep_wall` 主导性独立复现**
  （prep p90 / render_cpu_wall p90 = **82.3%（013）/ 80.2%（014）**，≥0.50）。
**措辞约束（§BM/§BO 照录）**：只能定位到**调用** `torch.zeros_like(pc.get_xyz, …) + 0`
（含 `retain_grad()`）；该调用内包含**显存分配与可能的设备级等待**，因此**不得**写成
「已确认的 CPU/GIL/ROS 原因」，也**不得**据此宣称端到端 FPS 收益。

**运行**（同会话连续执行，Arm D `--use_epoch_dedup`，event K=4）：

| run | 插桩 | 产物 |
| --- | --- | --- |
| `rb_diag013` | breakdown + timing detail + `--enable_prep_call_detail` | `docs/stage6/s6_rb_diag013_raw_results/`（含 `s6_rb_diag013_prep_calls.csv`） |
| `rb_diag014` | 同上（独立复现） | `docs/stage6/s6_rb_diag014_raw_results/` |
| `rb_diag015` | 同会话无 detail 对照（开销） | `docs/stage6/s6_rb_diag015_raw_results/` |

**分析**：`scripts/s6_analyze_prep_calls.py --run <id>`（JSON 随原始产物归档）。

---

## 1. 插桩实现（§1，先于 run 冻结）

- `gaussian_renderer/__init__.py` prep 段插入 6 个 host `time.time()` 子计时器：
  `prep_zeros_alloc_ms`（①`zeros_like + retain_grad`）、`prep_settings_ctor_ms`
  （②`math.tan`+settings+rasterizer 构造）、`prep_attr_base_ms`（③`get_xyz`+`get_opacity`）、
  `prep_attr_geom_ms`（④`get_scaling`+`get_rotation`，默认路径）、`prep_features_ms`
  （⑤`get_features`/`torch.cat`）、`prep_gap_ms`（⑥恒等式余项）。
- **闭合（硬）**：`①+②+③+④+⑤+⑥ ≡ render_prep_wall`（按构造）；实测 `prep_gap ≥ 0`
  占比 **100%/100%**（无计时噪声导致负值）。
- `train_slam.py`：`TimingDetail` 扩展 + 独立 CSV 写出（`prep_calls.csv`，每
  `--prep_calls_flush_every`（默认 200）flush）；`[TIMING_DETAIL]` 行**列结构未变**
  （避免行变长扰动 rosout——O4 的教训）。
- 门控：`--enable_prep_call_detail`（需 `--enable_timing_detail` + breakdown）；
  默认路径无对象/无文件/无开销。不新增 CUDA event、不新增逐迭代 `synchronize`、
  不改训练语义。

---

## 2. 结果（窗口 `[T1, T1+60s]`，单位 ms）

| 子项 | rb_diag013 中位 / p90 | rb_diag014 中位 / p90 |
| --- | --- | --- |
| **`prep_zeros_alloc_ms`** | **0.25 / 27.85** | **0.25 / 26.85** |
| `prep_attr_geom_ms` | 0.36 / 3.77 | 0.33 / 3.48 |
| `prep_attr_base_ms` | 0.09 / 4.09 | 0.08 / 4.61 |
| `prep_settings_ctor_ms` | 0.05 / 0.08 | 0.05 / 0.08 |
| `prep_features_ms` | 0.06 / 0.20 | 0.06 / 0.17 |
| `prep_gap_ms`（未归属空隙） | 0.07 / 0.17 | 0.07 / 0.18 |
| `render_prep_wall_ms` | 1.04 / 35.79 | 0.96 / 33.51 |

**主判定 A（尾部集合：`render_prep_wall ≥ p90`，n=79/79）**：

| 子项占尾部集合 prep 中位 | rb_diag013 | rb_diag014 |
| --- | --- | --- |
| **`prep_zeros_alloc_ms`** | **69.2%** | **78.6%** |
| `prep_attr_geom_ms` | 14.2% | 10.1% |
| `prep_attr_base_ms` | 10.9% | 13.5% |
| `prep_settings_ctor_ms` | 0.2% | 0.2% |
| `prep_features_ms` | 0.2% | 0.2% |
| **`prep_gap_ms`（空隙）** | **0.2%** | **0.2%** |

- **不是空隙主导**：`prep_gap_ms` 在尾部仅 0.2%，未归属空隙不解释该尾（与 O4 的
  候选列表相比，直接排除了「抢占/GIL/分配器弥散」主导的解释，但**不排除**这些
  效应发生在上表某一调用内部）。
- **主判定 B（p90）**：`p90(zeros)/P90_PREP = 27.85/35.79 = 77.8%（013）、
  26.85/33.51 = 80.1%（014）`，top 与 A 相同 → 结论加强。
- **O4 独立复核**：prep p90 / render_cpu_wall p90 = 82.3%/80.2% ≥0.50 → O4 的
  `render_prep_wall` 主导性复现。
- 中位仅 0.25 ms 而 p90 ~27–28 ms：问题完全在**该调用的尾部**。
- `get_features` 的 `torch.cat`（⑤）在尾部仅 0.2%、p90 0.17–0.20 ms，**不是**主导项
  （排除了「每帧 SH 拼接主导」的候选）；三个属性访问合计约 25%/24%。

---

## 3. 插桩开销验收（§5）

| 指标 | rb_diag015（同会话无 detail） | rb_diag013 | rb_diag014 | 预算 | 判定 |
| --- | --- | --- | --- | --- | --- |
| 窗口 FPS 中位 | 17.1 | 16.8 | 16.7 | Δ<0.5 Hz | −0.30 / −0.40 ✓ |
| `iter_ms_mean` 中位 | 53.9 | 54.5 | 54.6 | Δ<2 ms | +0.6 / +0.7 ✓ |
| 完整墙钟 | 133.5 s | 133.5 s | 133.5 s | Δ<5 s | +0.0 ✓ |
| `iter_total` 中位（参考） | 43.9 | 46.5 | 48.2 | — | +2.6 / +4.3 |
| 完成迭代 | 1800 | 1780 | 1780 | — | −1.1% |

**新增可归因成本**：每迭代 12 次额外 `time.time()` + 1 行 CSV（每 200 行 flush）。
三项预算全部满足（`iter_ms_mean` +0.6/+0.7 ms）；独立 CSV 方案未复现 O4 的
`iter_ms_mean` 超线现象，支持「O4 的超额部分与加长 rosout 行相关」的猜测（仍属
跨 run 观察，不作因果断言）。

---

## 4. 判定分支与下一轮方向（按预注册 §4/§7）

**主导项 `prep_zeros_alloc_ms`**（`torch.zeros_like(pc.get_xyz, dtype=…,
requires_grad=True, device="cuda") + 0` 与 `retain_grad()`）：

- **机制解读（须以直接证据为限）**：该调用包含一次 `(N,3)` 设备分配（N≈21–26 K）、
  一次 `+ 0` 元素级 op 的入队、以及 `retain_grad()` 的 autograd 注册。p90 ~28 ms
  远大于中位 0.25 ms，指向**分配器路径的偶发设备级等待/回收/碎片整理或队列排空**
  （缓存分配器在需要 `cudaMalloc`/`cudaFree`/同步时会阻塞 host）；本任务只有 host
  计时，**不能**把它断言为纯 host Python 或 CPU/GIL/ROS 原因。
- **候选消融（须另立预注册，不得直接实施）**：复用/预分配 `screenspace_points`
  缓冲（或 `torch.zeros` 复用）以避免每帧新分配；**关键风险是梯度语义**——
  `retain_grad` + autograd 图对「每帧新叶子张量」的依赖必须逐项验证（缓冲复用可能
  改变 `viewspace_points.grad` 的累积/覆盖语义），须固定 seed/输入、质量守卫、
  完整墙钟、≥2 次配对 run，且**不得预设收益方向**。
- **次级候选**：`prep_attr_geom`（`get_scaling`/`get_rotation` 逐元素激活，
  尾占 ~10–14%）与 `prep_attr_base`（`get_opacity`，~11–14%）——量级较小，优先级低。
- **不建议方向**：`get_features` 缓存（尾占 0.2%）；`pre_sync`/`post_sync`
  减少同步点（O4 已测 p90 ≤0.5 ms）。
- **py-spy 非必需**：主判定已定位到实测调用项，未落入「空隙主导 → 转 py-spy」分支；
  若后续缓冲复用消融失败，可再评估 profiler 路径（须另立预注册）。
- **整体停止条件（§BM 照录）**：缓冲复用消融若两次配对 run 不能把总吞吐提高到
  接近目标，或质量回退超预注册范围，停止堆叠，回到 `plan.md §12.7` 裁定。

---

## 5. 完成条件核对（§6）

| 条件 | 结果 |
| --- | --- |
| ① 六项覆盖窗口全部完成迭代；`prep_gap ≥ 0` 占比 ≥95% | ✓（780/787 行；覆盖率 100%/100%） |
| ② 主判定 A 给出结论 | ✓ **已定位到调用项：`prep_zeros_alloc_ms`（69.2%/78.6%）** |
| ③ 主判定 B 同时给出并说明差异 | ✓ top 与 A 一致（77.8%/80.1%），无口径分歧 |
| ④ O4 `render_prep_wall` 主导性独立复现（≥0.50） | ✓ 82.3%/80.2% |
| ⑤ 两次 run 同向同项 | ✓（同为主导项） |
| ⑥ 插桩开销按 §5 判定登记 | ✓ 三项预算全部满足 |
| ⑦ 给出下一轮方向并注明性质 | ✓（§4：缓冲复用属语义/代码路径改动，须另立预注册） |

---

## 6. §8 固定模板执行反馈

```text
步骤编号与状态：E-S6-R2 Task-O4b（render_prep_wall 调用级细分，路线 A 第二阶段）：
  完成，判定「已定位到调用项 = prep_zeros_alloc_ms」。
假设（可证伪）：prep 尾部集中于单一实测调用项（占尾部中位 ≥50%）。
  可证伪点：无项 ≥0.50 或两项和 <0.70；或 prep_gap 主导；或 O4 主导性未复现。
  实测：zeros 69.2%/78.6%，A/B 同项，gap 尾部 0.2%，O4 主导性 82.3%/80.2% → H1 成立。
唯一变量与对照组：变量=六项 prep 子计时 + 独立 CSV（--enable_prep_call_detail）；
  对照=rb_diag009/010（O4 口径复现核对）+ 同会话 rb_diag015（开销）。
  rb_diag013/014 互为跨 run 复现；其余参数固定（Arm D，不改训练语义）。
输入数据及排除理由：Dynamic01.bag+FAST-LIVO2，sim 时钟，T1+60s；O3/O4 既有 run
  不作主数据（插桩不同），仅作口径复现。
实施任务：代码=render() 六项 host 子计时 + TimingDetail CSV 写出 + 门控与 runner
  透传 + scripts/s6_analyze_prep_calls.py；实验=rb_diag013/014 + rb_diag015。
产物路径：gaussian_renderer/__init__.py；train_slam.py；scripts/s6_run_online.py；
  scripts/s6_analyze_prep_calls.py；docs/stage6/s6_rb_diag013_raw_results/；
  s6_rb_diag014_raw_results/；s6_rb_diag015_raw_results/；本报告。
通过/失败/无结论门槛：见 §5，全部满足。
实际结果：zeros 尾占 69.2%/78.6%（p90 27.9/26.8 ms）；attr_geom 14.2%/10.1%；
  attr_base 10.9%/13.5%；features/settings/gap 尾部 ≤0.3%；闭合 100%；开销三项合规。
阶段性结论（含反证和残余疑点）：prep 尾由 `zeros_like` 分配调用主导；`get_features`
  与未归属空隙被排除；机制限于「分配/分配器/设备级等待候选」，未断言 CPU/GIL/ROS；
  残余=单机单 bag、host 计时无法区分分配器内部路径、缓冲复用需梯度语义验证。
下一步决策：另立预注册做「复用/预分配 screenspace_points」消融（首要验证梯度语义与
  质量守卫，不预设收益）；次级 attr 访问优化优先级低；py-spy 非必需。
论文证据更新：无（诊断性任务）。
```

---

## 7. 附录：关键位置与复算

| 内容 | 位置 |
| --- | --- |
| 六项 prep 子计时（①–⑤ + gap 计算） | `gaussian_renderer/__init__.py`（render() prep 段） |
| `TimingDetail` 六字段 + 独立 CSV 写出 | `train_slam.py`（`_ensure_prep_csv`/`write_prep_csv`/`close_prep_csv`） |
| 门控与 CLI | `train_slam.py`（`--enable_prep_call_detail`/`--prep_calls_csv`/`--prep_calls_flush_every`） |
| runner 透传与归档 | `scripts/s6_run_online.py`（`--prep-call-detail`；`s6_<run>_prep_calls.csv`） |
| 调用级分析 | `scripts/s6_analyze_prep_calls.py` |
| 复算 | `python -B scripts/s6_analyze_prep_calls.py --run rb_diag014` |
