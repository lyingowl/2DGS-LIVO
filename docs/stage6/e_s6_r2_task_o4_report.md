# E-S6-R2 Task-O4 报告：host 尾延迟分量归因（路线 A）

**状态**：完成（2026-09-29）。对应 `docs/stage6/e_s6_r2_task_o4_prereg.md`（冻结于
`b122970`，先于插桩代码/run）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**判定（预注册 §3）**：**已定位——单一主导分量 `render_prep_wall`**
（p90 占 `render_cpu_wall` p90 的 **84.4%（rb_diag009）/ 82.3%（rb_diag010）**，
两次独立 run 同向同分量；残差 p90 绝对值 4.9%/4.0% <10%）。
**措辞约束（§BM 照录）**：`render_prep_wall` 是「`render()` 入口 → raster event start」
的 host 区间，含 `zeros_like`、`GaussianRasterizationSettings`/`GaussianRasterizer`
构造、属性访问与 `get_features` 的 `torch.cat` 等；**在给出调用级直接证据前，不得写成
「已确认的 CPU/GIL/ROS 原因」**。该区间的 p90 也可能包含 GPU 排队/分配效应。

**运行**（同会话连续执行，Arm D 代码基准 `--use_epoch_dedup`，event 采样 K=4）：

| run | 用途 | 产物 |
| --- | --- | --- |
| `rb_diag009` | 主 run | `docs/stage6/s6_rb_diag009_raw_results/` |
| `rb_diag010` | 独立复现 | `docs/stage6/s6_rb_diag010_raw_results/` |
| `rb_diag011` / `rb_diag012` | 同会话无 detail 对照（各 1 次） | `docs/stage6/s6_rb_diag01{1,2}_raw_results/` |

**分析**：`scripts/s6_analyze_timing_detail.py --run <id> --event-sample-every 4`
（JSON 已随原始产物归档，可复算）。

---

## 1. 四分量拆分结果（窗口 `[T1, T1+60s]`，单位 ms）

| 分量 | rb_diag009 中位 / p90 | 占比 p90 | rb_diag010 中位 / p90 | 占比 p90 |
| --- | --- | --- | --- | --- |
| `pre_sync_wall`（首个 sync，排空前一轮 GPU 队列） | 0.08 / 0.42 | 1.0% | 0.07 / 0.48 | 1.1% |
| **`render_prep_wall`（入口 → raster event start）** | **1.02 / 34.18** | **84.4%** | **0.96 / 36.10** | **82.3%** |
| `raster_gpu_event`（CUDA event，K=4 采样） | 4.16 / 5.37 | 13.3% | 3.99 / 5.20 | 11.9% |
| `render_post_wall`（raster event end → 返回） | 4.96 / 6.56 | 16.2% | 5.01 / 6.71 | 15.3% |
| `post_sync_wall`（第二个 sync，等 raster 完成） | 0.04 / 0.07 | 0.2% | 0.05 / 0.08 | 0.2% |
| `render_cpu_wall`（分母 `P90_TOTAL`） | 7.38 / **40.49** | 100% | 7.37 / **43.85** | 100% |
| 残差（闭合项，仅 fresh event 行，n=195/197） | −3.41 / −2.00 | **−4.9%** | −3.53 / −1.75 | **−4.0%** |

- **主判定**：`render_prep_wall` ≥0.50（84.4%/82.3%）→ **已定位（单一主导）**；
  两次 run 同分量。
- **次判定**：|残差 p90| / P90_TOTAL = 4.9%/4.0%，满足 <10% 口径约束。残差为负说明在
  部分步中 CUDA event 的 GPU 用时 ≥ host 计时窗口（host 入队领先 GPU 执行），与
  Task-O3 观察一致；残差已单列，不默认归零。
- `raster_gpu_event` 中位 4.0–4.2 ms / p90 5.2–5.4 ms，与 Task-O3/008 一致；
  `pre_sync_wall`/`post_sync_wall` 都很小（p90 <0.5 ms），**GPU 排队与 raster 等待
  不是当前 host 尾的主要来源**。
- `render_post_wall` p90 6.6–6.7 ms（15–16%），**含 `depth_to_normal` 的 GPU kernel**，
  不能仅凭 host timer 断言为纯 host 开销（§BM）。

---

## 2. 插桩开销验收（预注册 §5）

| 指标 | rb_diag006（预注册对照，上午） | rb_diag011/012（同会话无 detail） | rb_diag009 | rb_diag010 |
| --- | --- | --- | --- | --- |
| 窗口 FPS 中位 | 17.3 | 17.1 / 17.1 | 16.9 | 16.9 |
| `iter_ms_mean` 中位 | 52.5 | 52.2 / 52.2 | 53.8 | 56.3 |
| `iter_total` 中位（loss_log） | 43.5 | 42.3 / 42.4 | 45.0 | 44.9 |
| 完整墙钟 | 133.6 s | 133.6 / 133.5 | 133.5 | 133.5 |
| 完成迭代 | 1830 | 1780 / 1790 | 1760 | 1780 |

- 对比同会话对照：ΔFPS 均 **−0.20 Hz ✓（<0.5）**；Δ墙钟 **−0.1 s ✓**；
  `iter_ms_mean` rb_diag009 **+1.6 ms ✓**、rb_diag010 **+4.1 ms ✗（>2）**；
  `iter_total` 中位 +2.6/+2.5 ms。
- **如实登记（§5 边界条款）**：两次无 detail 对照高度一致（42.3/42.4 ms、
  52.2/52.2 ms），detail 两 run 的 FPS/墙钟/FPS 中位均在预算内，`iter_ms_mean`
  在 009 内、在 010 超线 2.1 ms。本插桩每迭代仅新增 4 次 `time.time()`、每 4 迭代
  1 次 event 读（含 1 次 `synchronize`，Task-O3 测得 K=4 约 +0.6 ms）以及 1 条
  `[TIMING_DETAIL]` 日志；观察到的超额（~2.5 ms/迭代）大于这些可归因成本之和，
  无法在本任务内完全拆分（疑与第 4 条 rosout 日志调用及 run 间环境差有关）。
  **结论：开销验收为「部分满足，已登记」**，不据此宣称插桩无开销；分量归因结论
  由 009/010 互相一致支持，且与对照臂无组件可比性冲突。
- **证据使用约束（§BM 照录）**：本任务插桩数据不得作为优化收益证据，仅用于分量归属。

---

## 3. 完成条件核对

| 条件 | 结果 |
| --- | --- |
| ① 四分量覆盖窗口全部完成迭代；残差 p90 <10% P90_TOTAL | ✓（窗口 780/787 行；残差 −4.9%/−4.0%） |
| ② 主判定按 50% 门槛给出结论 | ✓ **已定位：`render_prep_wall`（84.4%/82.3%）** |
| ③ 两次 run 同向同分量 | ✓（同为主导分量） |
| ④ 插桩开销在预算内 | **部分满足**：FPS/墙钟 ✓；`iter_ms_mean` 009 ✓、010 ✗（已登记） |
| ⑤ 给出下一轮方向并注明性质 | ✓（§4） |

---

## 4. 下一轮方向（按分量归属）

**主导分量 `render_prep_wall`（p90 84%）**——该段由 `render()` 入口到 raster event
start，候选内容：
1. `screenspace_points = torch.zeros_like(pc.get_xyz, requires_grad=True) + 0`；
2. `GaussianRasterizationSettings(...)` 与 `GaussianRasterizer(...)` 构造（Python）；
3. 属性访问 `get_xyz/get_opacity/get_scaling/get_rotation` 与 `get_features`
   （后者每帧执行 `torch.cat`）及 `compute_cov3D_python` 分支。

**定性**：以上均**只读地构造 render 输入**，不改变训练语义；但「缓存/预构造」属于
**代码路径改动**，按预注册 §7 必须**另立预注册**（固定输入/seed/质量守卫/完整墙钟/
≥2 次配对 run），不得直接实施或与锁外去重等已交付改动合并。

**建议顺序（交 Planner/用户裁定）**：
1. **先做调用级细分（仍是归因）**：在 prep 段内加 3–4 个 host 子计时器
   （zeros_like / settings 构造 / 属性与 `get_features`），或用 py-spy 对训练进程
   采样；确认 p90 是否集中在单一调用（尤其 `get_features` 的 `torch.cat` 与
   `zeros_like` 的分配/排队）。若该细分需要新插桩，仍建议先预注册。
2. **再做语义改动消融（须预注册）**：若细分确认 `get_features`/settings 构造为主，
   候选为缓存 SH 拼接结果、预构造 settings 静态字段；`render_post_wall`（15%，
   含 `depths_to_points` 每帧重建 `meshgrid`）可评估缓存 `intrins/rays`。
3. `pre_sync_wall`/`post_sync_wall` 很小（p90 ≤0.5 ms），**不建议**先做「减少同步点」
   方向；GPU 排队不是本窗口 host 尾的主项。
4. **停止条件（§BM 照录）**：任一消融若两次配对 run 不能把总吞吐提高到接近目标，
   或质量回退超预注册范围，停止堆叠，回到 `plan.md §12.7` 目标/收尾裁定。

---

## 5. §8 固定模板执行反馈

```text
步骤编号与状态：E-S6-R2 Task-O4（host 尾延迟分量归因，路线 A）：完成，
  判定「已定位 = render_prep_wall」。
假设（可证伪）：~38ms host 尾存在单一主导分量，p90 占 render_cpu_wall p90 ≥50%。
  可证伪点：无分量 ≥0.50 或两次 run 不同分量。实测：84.4%/82.3% 同分量 → H1 成立。
唯一变量与对照组：变量=四 host timer 插桩（扩展 TimingDetail，host time.time 仅）；
  对照=rb_diag006（预注册）+ 同会话 rb_diag011/012；009/010 互为跨 run 复现。
输入数据及排除理由：Dynamic01.bag+FAST-LIVO2，sim 时钟，T1+60s，Arm D 基准；
  Task-O3 runs 不作为本任务数据（插桩不同）。
实施任务：代码=四 host timer(pre/post sync + render prep/post 上报)+[TIMING_DETAIL]
  扩列；实验=rb_diag009/010 + 011/012 对照；分析=四分量 p90 拆分与残差。
产物路径：train_slam.py；gaussian_renderer/__init__.py；
  scripts/s6_analyze_timing_detail.py；docs/stage6/s6_rb_diag009_raw_results/；
  s6_rb_diag010_raw_results/；s6_rb_diag011_raw_results/；s6_rb_diag012_raw_results/；
  本报告。
通过/失败/无结论门槛：见 §3；主判定「已定位」，残差 <10%，跨 run 同分量；
  开销部分满足（FPS/墙钟 ✓，iter_ms_mean 010 超线已登记）。
实际结果：prep p90 34.2/36.1ms（84.4%/82.3%）；pre/post sync ≤0.5ms；
  post 6.6/6.7ms（含 GPU kernel）；raster event 5.2/5.4ms；残差 −2.0/−1.75ms。
阶段性结论（含反证和残余疑点）：host 尾已定位到 render() 入口→raster start 的
  准备段；具体调用未定（不得断言 CPU/GIL/ROS）；开销部分超预算已登记；
  残余=单机单 bag、K=4 event 采样、prep 内调用级归因未做。
下一步决策：先做 prep 调用级细分（可预注册）；语义改动消融（缓存
  get_features/settings）须独立预注册；pre/post sync 方向不建议优先。
论文证据更新：无（诊断性任务）。
```

---

## 6. 附录：关键位置与复算

| 内容 | 位置 |
| --- | --- |
| 四 host timer（pre/post sync、render_cpu_wall） | `train_slam.py` 训练循环 forward 分支 |
| prep/post 上报（`render()` 入口/event 锚点） | `gaussian_renderer/__init__.py`（`import time`；`_t_entry`/`_t_raster_end`） |
| `[TIMING_DETAIL]` 扩列（prep/post/residual） | `train_slam.py`（`TimingDetail.log_line`） |
| 四分量分析 | `scripts/s6_analyze_timing_detail.py`（`host_components_ms`/`determination`/`residual`） |
| 复算 | `python -B scripts/s6_analyze_timing_detail.py --run rb_diag010 --event-sample-every 4` |
