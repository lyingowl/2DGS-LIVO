# GS-B7 独立审查（Sonnet 5.5，四项）

- 审查对象：`docs/stage6/gs_host_b7_report.md`（勘误版）、`plan.md` §12.5–12.7 / §12.8.56–57、
  本轮实现源码与原始 profile/账本/等价 JSON。
- 审查者：Claude Sonnet 5.5（Claude Code，safe mode）；session 起于本次四项审查，
  接替 Haiku 超时任务；Haiku 无产物本身不构成任何正确/错误推断。
- 只读范围：`utils/b7_profile.py`、`train_slam.py`、`gaussian_renderer/__init__.py`、
  `scene/gaussian_model.py`、`scripts/gs_b6_runner.py`、`scripts/gs_b7_*.py` 与
  `baseline/` 改前副本；原始 CSV/JSON/SQLite。未运行 GPU、未联网、未安装、
  未改 plan/实现/原始数据、未提交。
- 审查时长：本轮在 15 分钟预算内完成；先落初判再补证据，未通读千行历史。

## 0. 总结论（先给裁定）

| 项 | 裁定 | 一句话 |
|---|---|---|
| 1 数值复算 | **通过（含 2 处口径澄清）** | 报告主要数字与原始 CSV/账本逐项吻合到报告精度；闭合恒等式成立 |
| 2 OFF 等价 | **默认 OFF 可接受；候选分支有未测且可复现的崩溃风险，不可接受为“已可评估”** | OFF 路径与原逻辑逐行等价；`--b7_defer_readbacks` ON 时训练主循环会抛异常 |
| 3 数据泄漏 | **B7 诊断不泄漏；formal 未跑只判配置** | profile 无任何 PSNR/质量产物；但 fixed40 中有 17 帧位于训练流内，是既有设计，不是本轮泄漏 |
| 4 分母检查 | **通过** | 200 有效与 GPU 完成一手关联，不是自报计数；但与“25% 吞吐”可比性需换口径 |

**采信判定**：
1. **B7 诊断结论可采信**（“覆盖不足 → 不选修复 → 不启动四跑”），强度维持报告口径。
2. **默认 OFF 源码可接受**（多一个 import 与若干 falsy 分支判断）。
3. **`b7_defer_readbacks` 候选不得进入任何验收**，除报告已列的等价失败外，
   另有确定性 AttributeError 阻断（见 §2.2）。这是**实际阻断**，不只是澄清。
4. 报告需澄清 2 处非阻断口径：`other_ms` 是构造残差（不可当独立测量）；
   select_lock 的 2.133 ms 拆分是相减派生值而非直接计时。二者都不改变结论。

## 1. 数值复算

从 `profile_attempts.csv`（200 行）独立重算，与报告/`profile_analysis.json` 对照：

| 量 | 报告 | 复算 | 判定 |
|---|---:|---:|---|
| cycle mean | 63.332393 | 63.332393 | 一致 |
| select_lock mean | 17.10032 | 17.100320 | 一致 |
| r4 exclusive mean | 11.498445 | 11.498445 | 一致 |
| optimizer full mean | 10.961088 | 10.961088 | 一致 |
| r4_digest mean | 10.463052 | 10.463052 | 一致 |
| render_prep mean | 7.553263 | 7.553263 | 一致 |
| loss / backward_host / tail / maintenance | 4.584/4.132/2.715/0.634 | 同 | 一致 |
| post_render mean | 0.44395 | 0.443954 | 一致 |
| other mean | 14.1725 | 14.172522 | 一致 |
| prep_zeros_alloc mean | 0.106473 | 0.106473 | 一致 |
| raster/backward GPU | 5.920/17.334 | 5.920433/17.334233 | 一致 |
| 点数首末 | 24016/28451 | 24016/28451 | 一致 |

**闭合恒等式（逐行验证）**：`cycle − Σ(9 类 + other) = r4_ms`（r4 已在 optimizer 内，
扣除一次），逐行差 0。即 CSV 的定义是：
`cycle = 8类 + optimizer_full + other`，而分析层把 `r4 = optimizer_full − digest + receipt`
重新归因。因此 `host_sum 49.159872 + other 14.172522 = 63.332393` 成立。
反过来说，**`other` 是按定义减出来的残差**（`utils/b7_profile.py:171`），
它必然吸收所有未打点时间，所以“other 大于第 2 名”只能推出“分类不完备”，
不能推出“other 内部存在某类可回收开销”；报告 §4 的措辞正确，结论方向成立。

**账本独立复算**（`r4/events.sqlite3`，按 iteration 与 CSV 一对一 join，200/200）：
`lock_request_to_acquire` = 14.9673（p50 15.878/p95 28.041），
`lock_request_to_submit` = 46.2339，`submit_to_completion` = 11.9654；与报告
14.967 / 46.234 / 11.965 一致。select_lock − 锁等待 = 2.133 ms 是**相减派生**，
不是独立打点，报告已如此标注，成立。全 996 次（窗口外也算）的对应量为
15.163 / 43.738 / 11.310，与窗口内差异不大，说明窗口不是靠挑异常段得到的。

**省时换算**：0.2×63.332393 = 12.666479 ms，0.2×78.125 = 15.625 ms，与报告一致；
报告未把 78.125 说成本轮实测，符合要求。

**两处口径澄清（非阻断）**：
- `optimizer` 行的 p50/p95（10.474/14.285）是**全跨度**，而 exclusive mean 是 0.498；
  同一行混排会造成误读，应在表内标注列口径（报告 §3 表已用 exclusive_mean 排序，
  但 `profile_categories.csv` 同名列混存两种语义）。
- `r4` 行的 p50/p95（0.758/2.412）是**纯收据**，不是 11.498 的分位数；
  报告文字已说明，表格仍建议分列。

## 2. OFF 等价

### 2.1 默认 OFF：逐行核对通过

- `train_slam.py` 与 `baseline/train_slam.py` 的 diff（195 行）中，OFF 路径行为不变：
  `_b7_prof=None` → `_b7_rec=False`，所有 `seg()/sub()` 不执行；
  `_b7_defer_on` 默认 `False`（`getattr(..., False)`）→ `_b7_defer=None`，
  EMA 仍在原位置 `loss.item()`，`visible_points/visible_count/visible_ratio`
  仍走 `int(...sum().item())` 原式；`dynamic_mask_abs_threshold` 仍是 tensor，
  `float(_abs_threshold_value)` 取其 `.item()`，与原式等值。
- `_b7_td = _b7_rt if _b7_rt is not None else _timing_detail`：OFF 时 `_b7_rt is None`，
  传进去的仍是 `_timing_detail` 本身，`gaussian_renderer.render` 的既有
  `TimingDetail` 路径（`time.time`）不受影响；`monotonic_clock` 只在
  `RenderTimer`（profiler 专用）上为 True。**通过**。
- `scene/gaussian_model.py`：`_b7_hook = getattr(self,'_b7_profile_hook',None)`，
  无 hook 时只多一次属性查询，`before/after` 摘要与 `map_epoch` 语义不变。**通过**。
- `scripts/gs_b6_runner.py`：`expected_source_name` 为可选参数，默认不触发断言。**通过**。
- 新增硬依赖：`from utils.b7_profile import B7Profile, DeferredScalars` 在 train_slam
  顶层，OFF 时也会 import `utils/b7_profile.py`（其顶层 import torch/pathlib）。
  只要该文件在 PYTHONPATH 中即无影响；这是**可接受的耦合**，但属于“默认路径新增
  失败模式”，若将来该文件被移走，OFF 也会 ImportError。**报告未列，建议补一行**。
- 未测风险（同一批改动）：`visible_points/visible_count/visible_ratio` 在 defer 分支
  被置 `None`，依赖 `5700/5829` 回填；`5700` 在 `if visible_count is None` 下回填，
  `5829` 在 skip 分支回填。默认 OFF 不进入这些分支，故 OFF 无风险。

### 2.2 候选分支（`--b7_defer_readbacks` ON）：有确定性崩溃，不是“未验证”

`train_slam.py:5963` 在每次 `iteration % loss_log_interval == 0`（默认 10）的记录块里：

```python
'dynamic_mask_abs_threshold': float(dynamic_mask_abs_threshold.item()),
```

该行**不在任何 `_b7_defer` 分支内**。而 ON 时 `5225` 把
`dynamic_mask_abs_threshold` 赋成 **Python float**，其上没有 `.item()` →
第一次满足 `iteration % 10 == 0` 的迭代即抛 `AttributeError`。
这条记录块在 `with torch.no_grad(): if iteration % loss_log_interval == 0:` 内，
正常训练步与 skip 步都会经过（5760 之后的公共日志段），因此**ON 在训练主循环中
无法跑满一个日志周期**。

这解释了为什么微测试“未覆盖 train_slam 主循环”不仅是覆盖不足，而是
**该开关在真实主循环中根本不可用**。它同时说明：
- 微测试的 11 项逐量失败是真实的（复算 `b7_defer_equiv_revised.json`：step1 1 项、
  step2 10 项，合计 11；`params._xyz` 16.2×、`params._features_dc` 4.78×、
  `grads._opacity` 4.11×、`image` 1.32×；可见点 900/900、960/960 完全一致），
  但这 11 项**不是唯一阻断**；即使全部修好，ON 仍会因 5963 崩溃。
- 报告 §5 的“不能称等价通过”成立，且**结论应更强**：该候选当前是
  “不可运行”，不是“等价未通过”。二者都支持“不采纳”，但影响不同——
  前者要求先修 5963 才能谈任何 ON 实验，后者只需继续验证。

**最小修法**（不属本轮权限，供 Planner 决定）：
```python
'dynamic_mask_abs_threshold': float(_abs_threshold_value),
```
即复用 5236–5238 已算好的标量，不改语义（tensor → `.item()`；float → 原值）。
修完后仍需补 `visible_ratio` 在 defer 路径的可用性（`visible_ratio=None` 时
5969 的 `float(visible_ratio)` 同样会崩），因此最小修法是两处，不是一处。

**OFF 分支是否“真保旧调用合同”**：是。除 5963 这类 ON 专属缺陷外，
OFF 下所有张量/标量/时序与原式一致；`_timing_detail is None and not verbose_slam_logs`
作为 defer 的前置条件，避免了 `verbose_slam_logs` 日志与 `_sub` 计数被绕过。

## 3. 数据泄漏

- **本轮 B7 诊断无质量读数**：profile run 无 PSNR/SSIM 产物（`find` 无命中），
  `train.log` 无评测行，`commands.json` 仅 `fixed40` 作为 manifest 引用出现。
  §12.8.56 的“不作正式 W 吞吐或质量读数”与实物一致。**不泄漏**。
- **fixed40 / 末段98 的身份与配置**：`frozen_eval_manifest.json` 的
  `fixed40` 40 条、`last_train` 98 条，配对键 `image_md5 + source_time`；
  `last_train` 的 `source_progress_sec` 全在 [105.11, 139.92]，profile 窗口源进度为
  [1793698142.28, 1793698171.37]（即 bag 内约 12.5–41.4 s），二者**不相交**。
  末段98 “包含本轮未准入帧”与 profile 窗口无关（profile 根本没到 105 s）。
- **一个既有事实（不是本轮泄漏，但影响未来引用）**：fixed40 中有 **17 帧**的
  `source_progress_sec < 60`，即位于训练流内；其 `split` 标为 eval。这是 Q4
  冻结口径的既有设计（B1 起的 fixed40 均如此），B7 未改也未用它算质量。
  建议报告在“fixed40 是留出身份”处补一句“fixed40 与训练流在源进度上重叠，
  不是时间留出集”，以免后续把 fixed40 读数当作无泄漏泛化指标。
- **训练来源**：`r3_manifest.json` 的 `frozen_holdout_md5s`/`frozen_train_md5s` 为空、
  `expected_train40=0`，`bag_sha256` 与 `release_plan.json` 一致
  （e2934eac…，与报告一致）。**未发现训练来源被替换或注入**的迹象。
- **正式未跑只判配置**：报告未把 formal 12.8 iter/s 当实测、未把四臂写成已执行，
  符合“配置/参照”区分。**通过**。

## 4. 分母检查

- **200 有效是一手关联，不是自报计数**：CSV 200 行 iteration 恰为 341–540 连续、
  无重复；与账本按 iteration join，200/200 同时具备
  `optimizer_submit_request`、`optimizer_lock_acquired`、`optimizer_step_submitted`、
  `optimizer_step_verified`（`completion_evidence=cuda_event_synchronize`）、
  `optimizer_sync_completed`（`torch_cuda_synchronize`）、`optimizer_completed`
  （`finite_loss=true`、`effective_gradient=true`），无缺失、无重复。
  窗口内 `in_window=true` 200/200。**计数可信**。
- **窗口配对的同一性**：CSV `cycle_mono_ns` 与账本 `request_monotonic_ns` 的差
  均值 −2.137 ms、最大 −27.101 ms，均为负（cycle 起点在提交请求之前），量级
  与一个周期相符，说明两者是**同一轮次、同一 clock**；账本锁字段与 CSV 的
  `select_lock` 同窗口配对成立。**通过**。
- **分母口径**：200 尝试 / (32.696−20.009 = 12.6878 s) = 15.76 尝试/s；
  但 200 次尝试只覆盖 **21 个不同相机 occurrence**（最多单相机 13 次），
  而整轮 `accept_train` 仅 37 次。因此这 200 不是“200 个不同帧”，
  不能与“有效 iter/s ≥25% 提升”直接比较；报告已声明不作正式 W 吞吐，
  但建议在 §2 明写“窗口内为重复取样，非帧吞吐”。这是**澄清**，不是阻断。
- **40/98 质量分母**：本轮无 40/98 读数，报告 §11 的分母声明（无 W、无每帧有效
  更新分布、无量纲门）与实物一致。**通过**。

## 5. 阻断、影响与最小修法（分开列）

**实际阻断（必须修才能继续）**
1. `b7_defer_readbacks` ON 在 `5963` 崩溃（`AttributeError`），且 `visible_ratio`
   在同段 `5969` 也会因 `None` 崩溃。影响：**候选验收**（无法进入任何 ON 实验），
   不影响 B7 诊断。修法：两处改用已有标量/回填值，不改语义。
2. 无。OFF 路径无阻断。

**只需报告澄清（不影响采信）**
1. `other_ms` 是残差、不可当独立测量（§1 已述）。
2. `select_lock` 的 2.133 ms 是相减派生，不是独立打点。
3. `profile_categories.csv` 的 `optimizer`/`r4` 行混存全跨度与 exclusive 分位数，
   建议加列说明或拆列。
4. 默认路径新增 `utils.b7_profile` 顶层 import（可接受，但应登记）。
5. fixed40 与训练流在源进度上重叠 17 帧（既有设计，建议标注）。

**影响归类**
- 影响 **B7 诊断完成度**：无。四项复算与证据链支持“覆盖不足、不选修复、不跑四跑”。
- 影响 **候选验收**：有。`b7_defer_readbacks` 当前不可运行，报告“未达等价”结论
  方向正确但强度偏弱，应升级为“不可运行 + 等价未通过”。
- 影响 **未来选型**：P3（C++ 工作缓冲）仍未被本轮证伪，B8 覆盖计划成立；
  但 B8 若沿用 defer 方案，须先修上述两处。

## 6. 未测与未知（不自行扩测试矩阵）

- `other=14.173` 的内部构成未测（报告已列）。
- C++ `RasterizeGaussiansCUDA` 内 workspace 未直接计时（报告已列）。
- 锁等待与 `extend` 持锁的逐次配对未测（仅累计 `ext_lock_ms`）。
- defer 分支的 `visible_ratio` 在 ON 下的正确回填路径未测（因 5963 先崩）。
- 正式规模（~140k 点）下各项行为未测。
- **未做**：新 profile、GPU 重跑、四臂、P1 复测。均不属本轮授权。

## 7. 证据路径（本次审查引用）

- `output/s6/gs_host_b7/runs/profile/profile_out/profile_attempts.csv`（200 行）
- `.../profile_summary.json`、`profile_analysis.json`、`profile_categories.csv`
- `.../attempts/attempt_20261103T092839Z_b7_profile/b7_profile/r4/events.sqlite3`
- `.../run_result.json`、`runtime_source_sha.json`、`r3_manifest.json`、`release_plan.json`
- `output/s6/gs_host_b7/analysis/b7_defer_equiv_revised.json`、`b7_profile_decomposition.json`
- 源码：`train_slam.py:5218–5243, 5515–5535, 5680–5710, 5908–5970`、
  `utils/b7_profile.py:54–90, 160–230`、`gaussian_renderer/__init__.py:103–135`、
  `scene/gaussian_model.py:202–212`
- 改前副本：`output/s6/gs_host_b7/baseline/`
