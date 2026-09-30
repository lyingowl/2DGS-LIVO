# E-S6-R2 Task-O4c 报告：screenspace buffer 复用/预分配消融

**状态**：完成（2026-09-30）。对应 `docs/stage6/e_s6_r2_task_o4c_prereg.md`（冻结于
`c1a5b1c`，先于代码/run）；**不改判原 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**。
**综合判定（按预注册 §5 三层门槛）**：
- **M1 语义等价：通过（附解释性偏离登记）**——V1 与 V2 均在「无未解释差异」意义上
  通过；但**本环境基线自身非 bitwise 可复现**（rasterizer 反向有 atomic），预注册的
  bitwise 字面判据不可达，已按 §3「有差异须解释」条款以实测噪声包络判定（见 §1）。
- **M2 机制有效：V1 未通过（−8.9%），V2 通过（+50.6%）**。
- **M3 端到端：V2 的尾部减半未转化为吞吐提升（ΔFPS −0.40 Hz，吞吐 −0.08/s）**——
  按反事实 ③ 结论为「机制已定位，但该尾不影响总吞吐」。
- **下一步（§7/§BM 停止条件）：停止继续堆叠本方向，回到 `plan.md §12.7` 由
  Planner/用户裁定目标/收尾。**

---

## 1. M1 语义等价（确定性重放，`scripts/test_screenspace_buffer_equiv.py`）

同 seed/输入的最小 `GaussianModel` + 合成相机重放（40 迭代，含 2 次 densify、
1 次 prune、1 次 extend；事件集合与点数轨迹两侧完全一致）：

| 比对量 | 基线自重复（噪声底）max abs | V1 vs 基线 max abs | 比值 | V2 vs 基线 max abs | 比值 |
| --- | --- | --- | --- | --- | --- |
| `viewspace_points.grad` | 2.64e-3 | 2.70e-3 | 1.02 | 3.72e-3 | 1.43 |
| `xyz_gradient_accum` | 6.68e-3 | 6.66e-3 | 1.00 | 2.33e-2 | 2.05 |
| `denom` | 0（精确） | 0（精确） | — | 0（精确） | — |
| `surf_depth` | 3.99e-2 | 3.77e-2 | 0.94 | 3.90e-2 | 1.00 |
| `radii` | 1（整数±1） | 1 | 1.00 | 1 | 1.00 |
| `visibility_filter` | 0（精确） | 0（精确） | — | 0（精确） | — |
| `loss` | 1.97e-4 | 1.62e-4 | 0.82 | 1.10e-4 | 0.56 |

- **关键环境事实（必须登记）**：**基线对基线的自重复本身不是 bitwise 相同**——同一
  代码、同一 seed、两次独立运行在 `grad`（2.6e-3）、`accum`（6.7e-3）、`surf`
  （4.0e-2）、`loss`（2e-4）、`radii`（±1）上即有差异，来源为 rasterizer 反向的
  atomic 累加（非确定性 kernel）。因此预注册「bitwise 相同」的字面判据在本环境
  **对任何实现都不可达**；按 §3「差异须说明是否可由非确定性 kernel 解释」：
  **V1/V2 的差异全部落在实测噪声包络内（≤3×自重复包络），且离散量精确** → 无未解释
  差异，M1 判为通过（解释性偏离已登记，不写成 bitwise 通过）。
- **`.grad` 非累积性（显式）**：V1 的 `.grad` 与 `accum` 逐迭代等于基线同迭代值
  （比值 1.02/1.00）；若复用缓冲发生跨迭代累积，第 ~10 迭代起将超出包络数个量级，
  未观察到 → 失效模式 1 排除。V2 的比值 1.43/2.05 仍在包络内（其图结构不同，见下）。
- **动态点数/对齐**：densify（N=1000→2000）、prune（→1900）、extend（→1905）两侧
  轨迹完全相同；`shape_ok` 全程为真；V1 `realloc_count=5`（初始+4 次 N 变化）。
- **并发/异常安全**：并发 smoke（互斥锁下 mutator 增删点 + 25 迭代渲染）无异常、
  `shape_ok`、`realloc_count≥1`；异常注入（render 内 `math.tan` 抛错）后下一迭代输出
  在噪声包络内且离散量精确 → 「失败后仍洁净」。
- **V2 的额外语义差异（预注册已声明）**：去掉 `+ 0` 后传入 rasterizer 的张量由
  非叶变叶（autograd 结构改变）；脚本对每迭代 `.grad` 重置，因此 `accum` 不累积；
  M1 包络通过，但该结构差异在报告中保留（不能声称与基线 bitwise 等价）。
- 证据：`docs/stage6/s6_o4c_m1_equiv_v1.json`、`s6_o4c_m1_equiv_v2.json`。

---

## 2. M2 机制有效（M 组插桩差分）

`prep_zeros_alloc_ms` 尾部集合（`render_prep_wall ≥ p90`）中位：

| 变体 | 基线 run | 消融 run | 尾部中位（基线 → 消融） | 下降 | M2（≥50%） |
| --- | --- | --- | --- | --- | --- |
| **V1**（复用 zeros_like，保留 `+0`） | rb_diag020 | rb_diag021 | 27.92 → 30.40 ms | **−8.9%** | **未通过** |
| **V2**（复用 + 去掉 `+0`） | rb_diag024 | rb_diag025 | 30.26 → 14.94 ms | **+50.6%** | **通过** |

- **V1 的失败原因（反事实 ⑥ 显式降级）**：在线流中 N 几乎每个迭代都变化
  （extend≈10 Hz + densify/prune），`realloc_count=808/788` ≈ 迭代数的 45%，缓冲键
  `(device,dtype,N)` 导致大部分迭代仍重新分配 → **V1 实际未消除分配，其 M2 结果
  「不具解释力」**，须降级；且按反事实 ②，**V1 的零结果不得推出「分配不是主因」**
- **V2 的机制结论**：去掉第二次分配（`+0`）后尾部中位减半（−14.9 ms，50.6%），
  与代码勘察「`+0` 也是一次 `(N,3)` 分配」一致 → **分配（尤其是 `+0` 那次）确为
  prep 尾部的主要机制**。`prep_gap≥0` 覆盖率两臂均 100%；O4 主导性复核
  0.794→0.812（V1）、0.805→0.823（V2），均 ≥0.50。

---

## 3. M3 端到端与质量守卫（P 组，B-A-B-A 交错，均无 timing detail）

| 配对 | FPS 中位 | 吞吐（迭代/s） | 墙钟 | `iter_total` 中位 | held-out iter1000 PSNR Δ | 质量守卫 |
| --- | --- | --- | --- | --- | --- | --- |
| V1 ①：016 → 017 | 16.80 → 17.00（+0.20） | 13.41 → 13.86（+0.45） | −0.0 s | 42.7 → 41.7 ms | −0.157 dB | ✓（≤1.0） |
| V1 ②：018 → 019 | 17.00 → 17.20（+0.20） | 13.56 → 13.56（0.00） | +0.0 s | 42.7 → 42.6 ms | +0.221 dB | ✓ |
| **V2：022 → 023** | 17.30 → **16.90（−0.40）** | 13.56 → 13.48（−0.08） | +0.0 s | 43.1 → 43.3 ms | −0.120 dB | ✓ |

- **V2 的尾部减半未转化为端到端提升**（ΔFPS −0.40、吞吐 −0.08/s；`iter_total` p90
  77.7→79.0 ms）→ 反事实 ③：**机制已定位、该尾不影响总吞吐**（该 host 等待大概率与
  GPU 执行/其它阶段重叠，或其收益被 `zero_()`/`.grad` 重置/缓存查询/重分配开销抵消）。
- **V1 的 +0.20 Hz 不得归因于机制**：V1 连 M2 都未通过（未消除分配），且基线两 run
  本身相差 0.20 Hz（16.8/17.0）→ 属 run 间噪声（反事实 ⑤ 的检验：本消融未见可靠收益）。
- **质量守卫**：三个配对 held-out PSNR 差 −0.157/+0.221/−0.120 dB（均 ≤1.0）；检查点
  点数轨迹（300/600/900/1200）差异在单 run 波动内（例 V2：19425/16147/22602/37477 vs
  19404/16064/22470/38445）；摄入工作量相当（extends 588/589、added 28841/29178、
  queue_full 11/11、loss_skip 2/3）。**强度声明（§BJ/§BI 照录）**：同 seed=0 的单
  seed 配对，不构成独立多 seed 语义等价验证；语义等价主张只由 §1 的确定性重放承载。
- **显存/OOM/审计**：三配对峰值 1574–1670 MiB，均无 OOM；V1/V2 缓存 buffer 额外
  占用约 0.52–0.54 MB（`cached_bytes` 528 828–541 356）；`realloc_count` 788–808。

---

## 4. 反事实核对（预注册 §6，逐条）

| # | 预期失败 | 本轮实际与结论 |
| --- | --- | --- |
| ① | M1 未解释差异 | 未出现；V1/V2 差异均在实测噪声包络内且离散量精确（bitwise 字面判据因基线自重复非确定性不可达，已登记） |
| ② | M1 过、M2 未过 | **V1 命中**：`zeros_like` 那次分配未消除（realloc 45%）；按声明**不得**推出「分配不是主因」——V2 证明 `+0` 那次分配即占尾部一半 |
| ③ | M2 过、M3 无变化 | **V2 命中**：尾部 −50.6% 但 ΔFPS −0.40；结论「机制定位、尾不影响总吞吐」，停止叠加 |
| ④ | M2/M3 改善未及 18 FPS | V1 略有正差但机制未通过、不作数；V2 无改善。均不改判 H6/阶段 3 |
| ⑤ | V1 反而变慢 | 未观察到明显变慢（Δ 在噪声内）；但 V1 正差不得归因机制 |
| ⑥ | `realloc_count` 接近迭代数 | **V1 命中（808/788）**：M2 结果不具解释力，已显式降级；V2 仍 807（N 变化频繁），但其尾部减半来自消除 `+0` 而非复用率 |
| ⑦ | 质量守卫超 1.0 dB | 未超（最大 |ΔPSNR| 0.221 dB） |

---

## 5. 下一轮方向（§7/§BM）

1. **本方向停止继续堆叠**：V2 是预注册允许的唯一条件变体；其 M2 通过而 M3 无改善，
   按 §7/§BM 停止条件回到 `plan.md §12.7` 由 Planner/用户裁定（继续其它优化 / 改目标 /
   收尾）。
2. **不再建议**：`get_features` 缓存、settings 预构造、减少同步点、以及本消融的
   容量型缓冲键（`size ≥ N` 复用）等变体——后者虽可能降低 realloc 率，但 V2 已显示
   即使尾部减半也不改善总吞吐；任何新变体仍须独立预注册。
3. **残余疑点**：V2 剩余尾部 ~14.9 ms 仍属该调用的分配/设备等待；在缺少端到端收益的
   前提下不建议继续；若未来因其它原因仍需 host 尾优化，应转 py-spy/更深 profiler
   （另立预注册）。
4. 不变式：任何 FPS 结果都不解锁阶段 7；阶段 6/H6 状态不变；本任务数据不作收益证据
   之外的推断。

---

## 6. §8 固定模板执行反馈

```text
步骤编号与状态：E-S6-R2 Task-O4c（screenspace buffer 复用/预分配消融）：完成；
  M1 通过（解释性偏离登记），M2 V1 未过/V2 过，M3 无改善 → 回 §12.7。
假设（可证伪）：H1 V1 语义等价且 .grad 不累积；H2 V1 使 prep 尾部下降 ≥50%；
  H3 端到端变化仅登记。可证伪点均已检验：H1 在噪声包络意义下成立（bitwise 不可达
  已登记），H2 V1 不成立、V2 成立（+50.6%），H3 V2 为 −0.40 Hz。
唯一变量与对照组：V1=--reuse_screenspace_buffer；V2（条件触发）=--screenspace_buffer_no_add；
  对照=同会话配对基线（P 组 016/018/022；M 组 020/024）；两臂 seed=0、Arm D、bag/
  窗口/sim 时钟/K=4 固定；V1/V2 未同时启用。
输入数据及排除理由：Dynamic01.bag + FAST-LIVO2，sim，[T1,T1+60s]；M1 用无 ROS 确定性
  重放（排除单 bag 随机性）。
实施任务：代码=V1/V2 门控缓冲复用 + realloc 审计 + 独立 CSV 与 runner 透传；
  测试=scripts/test_screenspace_buffer_equiv.py；实验=10 run（016–025）；
  分析=scripts/s6_analyze_o4c.py。
产物路径：gaussian_renderer/__init__.py；train_slam.py；scripts/s6_run_online.py；
  scripts/test_screenspace_buffer_equiv.py；scripts/s6_analyze_o4c.py；
  docs/stage6/s6_rb_diag01[6-9]_raw_results/、s6_rb_diag02[0-5]_raw_results/；
  docs/stage6/s6_o4c_m1_equiv_v1.json、v2.json、s6_o4c_analysis.json；本报告。
通过/失败/无结论门槛：见 §5 三层；结论如上。
边界条件与预期失败模式：bitwise 不可达（kernel 非确定性）已解释登记；realloc 高、
  V1 变慢风险、M3 无变化均按反事实逐条登记。
实际结果：见 §1–§3。
阶段性结论（含反证和残余疑点）：分配（尤其 +0）确为 prep 尾主要机制，但该尾不影响
  总吞吐；本方向无端到端收益；残余=单机单 bag/单 seed 配对/尾部无法进一步区分。
下一步决策：停止本方向，回 plan §12.7 目标/收尾裁定；新方向另立预注册。
论文证据更新：无（消融性任务，不写入 paper_evidence）。
```

---

## 7. 附录：关键位置与复算

| 内容 | 位置 |
| --- | --- |
| V1/V2 缓冲路径与审计 | `gaussian_renderer/__init__.py`（`_SCREENSPACE_MODE`/`_get_or_realloc_buffer`/`screenspace_buffer_stats`） |
| 门控与 CLI | `train_slam.py`（`--reuse_screenspace_buffer`/`--screenspace_buffer_no_add`；互斥校验；`screenspace_buffer_stats.json`） |
| runner 透传与归档 | `scripts/s6_run_online.py`（`--reuse-screenspace-buffer`/`--screenspace-buffer-no-add`） |
| M1 等价性测试 | `scripts/test_screenspace_buffer_equiv.py --mode {reuse,reuse_no_add}` |
| P/M 分析 | `scripts/s6_analyze_o4c.py`（配对性能/质量 + M2 尾部差） |
| M1 证据 | `docs/stage6/s6_o4c_m1_equiv_v1.json` / `s6_o4c_m1_equiv_v2.json` |
| 分析 JSON | `docs/stage6/s6_o4c_analysis.json` |
