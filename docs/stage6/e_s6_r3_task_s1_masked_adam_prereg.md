# E-S6-R3 Task-S1 预注册（草案）：`use_masked_adam` 单项消融（速度轴，T-S6-R3-S 第一项）

日期：2026-10-09。状态：**已冻结（2026-10-09，依据用户"多余修改若为任务前修改则冻结并运行"的条件裁定，见 §9）；代码已就绪，GPU run 未执行。**
来源：`plan.md §12.8.7`（T-S6-R3-S）、`§12.8.19.3`、`research/archive/legacy/review_history.md §BL/§BM`。

## 0. 范围与用户裁定

- **本任务只改一个变量**：`--use_masked_adam`（默认 False）。
- **用户裁定（2026-10-09）**：表示预算方向**先不考虑 SH 阶数**。本任务照此处理：SH 阶数不动，`§12.8.8` 的"不改 SH 阶数"边界保持有效。用户未就"高斯数上限 / densify 阈值"表态，本文**不替用户假设**，也不触碰。
- **不叠加**：Arm D（`--use_epoch_dedup`）保持，不与任何其他优化叠加；backward 路径方向尚无定义的干预，不在本任务内。
- **本任务不设 FPS 通过线**（`plan §12.6`、`§12.8.9` 裁定 3：18 FPS 仅指导排期，不作判定依据）。
- 不改 H6（NOT PASSED）、不解锁阶段 7、不入 `paper_evidence.md`。

## 1. 代码勘察（只列已读到的事实）

| 事实 | 位置 |
| --- | --- |
| 开关默认 False | `train_slam.py:4191-4192` |
| 优化器构建：开启时 `MaskedAdam(l, lr=0.0, eps=1e-15)`，否则 `torch.optim.Adam(l, lr=0.0, eps=1e-15)` | `scene/gaussian_model.py:313-318` |
| 关闭路径：`param.grad[~visibility_filter] = 0.0` 后标准 `Adam.step()`；动量对不可见点仍更新（梯度为 0 时 `exp_avg` 衰减、参数继续被动量推动） | `train_slam.py` optimizer step 段（约 3357–3394 行） |
| 开启路径：`optimizer.step(visible_mask=visibility_filter)`，只更新可见行及其 `exp_avg/exp_avg_sq`，不可见行参数与状态冻结 | 同上；`scene/masked_adam.py:22-90` |
| 可见行选择用 `visible_mask.nonzero(...)`，随后对 6 个参数张量逐个做花式索引读写 | `scene/masked_adam.py:61` 起 |
| `state['step']` 按**参数张量**计步，与掩膜无关；`idx.numel()==0` 时跳过该张量（步数已加） | `scene/masked_adam.py` |
| **静默回退**：`p.shape[0] != visible_mask.numel()` 时走整张量 Adam，不报错、不计数 | `scene/masked_adam.py` else 分支 |
| 启动时会打印 `MaskedAdam 已启用` 或 `!! MaskedAdam 未生效 !!` | `train_slam.py:2370-2384` |
| extend 保留 MaskedAdam 与旧行 `exp_avg`（T9 修复已在位） | `scene/gaussian_model.py:253-258`；`scripts/test_extend_optimizer_state.py`、`test_extend_optimizer_lifecycle.py` |
| `s6_run_online.py` 当前**没有** `use_masked_adam` 透传（`grep -ci masked` 为 0） | `scripts/s6_run_online.py` |
| 既有 S6 run（rb_diag016、024、025）`use_masked_adam` 均为 False；S6 在线路径**没有任何开启状态的实测** | 各 run 的 `slam_cfg.json` |
| 既有单测 `test_masked_adam.py` 只断言"恰好 3 行变化"，不对拍标准 Adam，不覆盖回退分支 | `scripts/test_masked_adam.py` |
| O3 测得 `optimizer_host`（step+zero_grad）中位约 1.1 ms，p90 约 2.2–2.3 ms | `e_s6_r2_task_o3_report.md` §1 |

**未验证项（预注册不据此下结论）**：
1. 标准 Adam 是否同样按参数张量计步（凭常识，未读本机 torch 源码；由 §3 M1 的全可见对拍间接检验）。
2. 旧路径布尔索引 `grad[~mask]=0` 与新路径 `nonzero` 是否各自引入 host-device 同步、开销孰大。由 M 组 `optimizer_host_ms` 实测，不预设。
3. `visibility_filter` 长度在 densify/extend 前后是否总等于 N（决定回退分支是否被触发）。由 §3 审计计数器实测。

## 2. 语义声明（防止误称"等价"）

`use_masked_adam` **有意改变训练语义**：不可见高斯不再被动量推动，其 `exp_avg/exp_avg_sq` 不再衰减。因此：
- **不存在 bitwise 等价要求**，也**不得**写"语义等价"。
- 实现正确性只通过 §3 M1 的**全可见对拍**证明（掩膜全真时必须与标准 Adam 一致）。
- 训练质量是否受影响只能由 §4 质量守卫回答，且为单 seed 配对，**不是**多 seed 质量验证。

## 3. 阶段 1：实现正确性（硬门槛 M1，先于任何性能主张）

驱动：单进程、无 ROS、固定 seed 的合成参数（形状取 `(N,3)`、`(N,1,3)`、`(N,15,3)`、`(N,1)`、`(N,2)`、`(N,4)`，N 取含 N 变化的序列），`lr`、`eps=1e-15` 与生产构建一致，另加 `lr` 随迭代变化的用例。新增 `scripts/test_masked_adam_parity.py`。

| 用例 | 判据 |
| --- | --- |
| 全可见对拍：掩膜全真，连续 K≥50 步，对比 `torch.optim.Adam` | 参数、`exp_avg`、`exp_avg_sq` 的最大绝对差登记；`float32` 下阈值 `≤1e-6`（相对尺度）。这里**不预设 bitwise**，因两实现的算子顺序不同 |
| 部分可见：随机掩膜每步变化 | 不可见行的参数、`exp_avg`、`exp_avg_sq` 与上一步**逐位相同**；可见行与按行手算的 Adam 参考一致（同阈值） |
| 空掩膜 | 无变化、不报错 |
| 回退分支 | 构造 `mask.numel()!=N`，断言走整张量更新**且**审计计数器 `fallback_full_tensor_steps` 递增（该计数器是本任务新增，见 §7） |
| prune / extend 后 | 复用 `test_extend_optimizer_state.py` 的形态：N 变化后掩膜长度等于新 N，计数器不递增 |

**判据**：全部通过为 M1 ✓。**M1 失败则不得进入 §4，不得报告任何 FPS 对比。**

**真实 run 内的启用核验（M1 的另一半）**：每个 masked 臂的 `train_stdout.log` 必须含 `MaskedAdam 已启用`，且不含 `MaskedAdam 未生效`；`masked_adam_stats.json` 中 `fallback_full_tensor_steps == 0`。非零则该 run 的 M2/M3 结果不具解释力，须显式降级（反事实 ⑥）。

## 4. 阶段 2：配对性能与质量（仅 M1 通过后）

### 4.1 run 规格

| 组 | run | 臂 | 插桩 | 用途 |
| --- | --- | --- | --- | --- |
| P（主） | `rb_diag026` | 基线 | breakdown 开 / detail 关 | 配对基线① |
| | `rb_diag027` | masked | 同上 + `--use_masked_adam` | 消融臂① |
| | `rb_diag028` | 基线 | 同上 | 配对基线② |
| | `rb_diag029` | masked | 同上 | 消融臂② |
| M（机制） | `rb_diag030` | 基线 | breakdown + `--timing-detail --prep-call-detail` | 机制基线 |
| | `rb_diag031` | masked | 同上 | 机制对照（`optimizer_host_ms`、backward、`iter_total` 差分） |

- 编号核查：`output/s6` 下 `rb_diag02[6-9]` 数量为 0，026–031 当前未被占用（我只查了该目录与 `plan.md`/`docs/stage6/*.md` 的文本引用）。
- **顺序 B-A-B-A**，同会话连续。单块 RTX 3060 6 GB，run **只能串行**（`§12.8.19.3`，并发污染的判断是工程推断，未做并发实测）。
- 其余完全固定，**沿用 O4c 的 P/M 组口径以便跨任务比较**：`Dynamic01.bag` + FAST-LIVO2 同机、sim 时钟、窗口 `[T1, T1+60s]`、Arm D（`--epoch-dedup`）、event K=4、`--seed 0` 两臂相同并显式传入（rb_diag016 的 runner `seed=None`，靠 `train_slam` 默认值 0，本任务改为显式）。
- 与 O4c 的同卡对照：O4c 基线 rb_diag016/018 不作主对照（跨会话），只做口径参照。
- P 组不开 `timing_detail`/`prep_call_detail`：性能主张只来自无插桩 run（§BM）；M 组数据不得作收益证据。

### 4.2 质量守卫（口径沿用 `e_s6_r2_phase3_prereg.md §3`，不另造）

> **【2026-10-09 更正】** 本草案最初写的"检查点 300/600/900/1200"沿用自 phase3 预注册，**未经核实，对 S6 在线 run 不成立**。已核实：rb_diag016、rb_diag024 的 `eval_log_full.csv` 都**只有 iter1000 一个评测点**（`--test_iterations` 默认 `[1000,5000,10000]`，`s6_run_online.py` 不透传，而 run 只跑到约 1782–1794 次迭代）。iter1000 的 test/all 为 22 个相机，PSNR 分别为 13.32 dB（rb_diag016）和 13.24 dB（rb_diag024），两个同配置基线相差约 0.08 dB。这是**仅有的一个**质量点，且绝对值很低，守卫的分辨力有限，必须在报告里如实写明。

1. 地图点数轨迹：用 `fps_log.csv` 的 `points` 列（2026-10-09 已核实该列存在，30 行／5 s 采样）。**已知现象**：rb_diag016 有 7 行、rb_diag024 有 8 行 `points==0`，位于中段连续区间，**原因未查**。分析时排除 0 值行，并在输出里报告排除行数；不得把 0 值当作真实点数。点数差异只作说明，不设判据；
2. 固定 held-out 的 PSNR/SSIM：**仅 iter1000** 的 `eval_log_full.csv` test/all 行（与 O4c 口径一致）；不新增评测点，因为改 `--test_iterations` 会改变评测时点的 GPU 负载，污染 FPS 对比；
3. 摄入工作量（摄入事件数、接受点数、丢弃/队列满、`_extend` 次数），排除"优化改变了工作量"的替代解释。

**通过条件**：masked 臂 PSNR 与基线臂差值 `≤1.0 dB`（P 组两对均值），点数轨迹差异附说明。
**强度声明**：单 seed 配对，不是多 seed 质量验证。`use_masked_adam` 是有意的语义改变，故该守卫必须过，且**不得**用"训练损失同量级"代替。
**轴二守卫**：`§12.8.8` 反事实 3 要求速度类消融同步过轴二守卫。现有 human 数据只有 21 帧 calibration pilot（`§12.8.19.2`，非 acceptance），故轴二守卫在本任务内**只作描述性登记**，样本量不足以作门槛；若 pilot 掩膜与 prequential 评测链路可用则附带，不可用则写明未做，不阻塞。

### 4.3 每个 run 必报

完整墙钟与完成迭代数与总吞吐；稳态窗口 FPS 中位/p10；`iter_total` 中位/p90/p99/max；摄入工作量；显存中位/峰值与 OOM；`fallback_full_tensor_steps`；M 组另报 `optimizer_host_ms` 中位/p90 与 backward event 中位（O3 口径）。

## 5. 判定门槛（三层，冻结）

| 门槛 | 内容 | 判据 | 失败后果 |
| --- | --- | --- | --- |
| **M1 实现正确**（硬） | §3 全部用例 + 真实 run 启用核验 | 见 §3 | 停止，不跑 §4 |
| **M2 机制**（硬） | 两个 masked 臂 `fallback_full_tensor_steps==0` 且 M 组 `optimizer_host_ms` 中位**已测并登记** | 登记差值与方向，**不设下降百分比线** | 计数非零 → 结果降级 |
| **M3 端到端**（只登记） | P 组 ΔFPS、Δ完整墙钟、Δ总吞吐、Δ`iter_total` p90/p99 | 不设 FPS 线 | 由用户在 §12.7 裁定 |
| **质量守卫**（硬） | §4.2 | PSNR 差 ≤1.0 dB | 超出 → 该消融不得作净收益登记（`§12.8.8` 反事实 3） |

**M2 不设下降线的理由**：O3 已测 `optimizer_host` 中位约 1.1 ms，占 `iter_total` 的小部分，可望获得的绝对量很小，且 `nonzero` 与索引读写可能反而更慢（§BM 明示不得预设方向）。若由本次实测反推一个"应降多少"的线，违反 `plan §12.6`。

**期望量级的诚实预估（不作判据）**：按 O3 的 1.1 ms 上界，单看优化器这一项，端到端收益上限约为 1.1 ms/迭代，远小于 O4c 里已被证明"不转化为吞吐"的 15 ms 级尾部。masked 路径的潜在额外效应来自"不可见点不再被动量推动"，这是**质量**效应而非速度效应。因此本任务预期速度结果为中性或轻微变差，价值主要在**量化质量代价与 6 GB 下的显存/稳定性**。这是预期，不是结论。

## 6. 反事实、停止条件与边界

| # | 预期失败 | 应得结论（不得改口） |
| --- | --- | --- |
| ① | M1 全可见对拍失败 | 实现有缺陷，方向停止；不得报 FPS |
| ② | 真实 run `fallback_full_tensor_steps>0` | masked 臂部分步骤实为整张量 Adam，M2/M3 结果降级，须先找出长度失配原因 |
| ③ | masked 臂更慢 | 如实登记，不得以"预期中"略过；`nonzero`/索引开销是候选机制，但**未经 M 组验证前不得写成原因** |
| ④ | 速度中性、质量差在 1 dB 内 | 只报"速度中性、质量守卫通过"，不得称优化成功，也不得称 masked adam 更优 |
| ⑤ | 速度变好但质量差 >1 dB | 不得作净收益；停止叠加 |
| ⑥ | 吞吐提升但 `iter_total` p99 变差 | 两者并列报告，不择优 |

- **停止条件**（§BM 照录）：两次配对 run 不能把总吞吐提高到接近目标，或质量回退超 1.0 dB → 停止堆叠，回 `§12.7`。
- **边界**：不改 SH 阶数（用户 2026-10-09 裁定先不考虑）、densify 阈值、锁外去重、`render_post_wall`、`add_densification_stats` 读取语义与时点；不新增逐迭代 `synchronize`（本任务新增的审计计数器必须是纯 Python 整数自增，不触碰 GPU 张量）。
- **不叠加** backward 方向与表示预算方向；两者各缺前置裁定（`§12.8.19.3`）。

## 7. 交付物

| 文件 | 内容 |
| --- | --- |
| `scene/masked_adam.py` | 仅加审计计数器（`fallback_full_tensor_steps`、`empty_mask_steps`、`masked_steps`），**不改数学** |
| `train_slam.py` | 训练结束写 `masked_adam_stats.json`（仅当优化器为 MaskedAdam）；不改默认路径 |
| `scripts/s6_run_online.py` | 新增 `--use-masked-adam` 透传 `--use_masked_adam`，并写入 `run_notes` |
| `scripts/test_masked_adam_parity.py` | §3 全部用例 |
| `scripts/s6_run_s1_pairs.sh` | 按 B-A-B-A + M 组顺序串行跑 6 个 run 的脚本（本文起草时**不执行**） |
| `scripts/s6_analyze_s1.py` | P/M 组对比，复用 `s6_analyze_o4c.py` 的统计函数口径 |
| `docs/stage6/s6_rb_diag02[6-9]_raw_results/`、`s6_rb_diag03[01]_raw_results/` | 原始产物 |
| `docs/stage6/e_s6_r3_task_s1_masked_adam_report.md` | 报告 |

## 8. §8 固定模板前置登记

```text
步骤编号与状态：
  E-S6-R3 Task-S1（use_masked_adam 单项消融，速度轴第一项）：预注册草案；代码与 run 待执行。
  性质：有意改变训练语义（不可见点动量冻结），非纯归因。
假设（可证伪）：
  H1（实现）：全可见掩膜下 MaskedAdam 与 torch Adam 数值一致（≤1e-6），部分可见时不可见行与其状态逐位不变。
  H2（机制）：真实 run 中 fallback_full_tensor_steps==0；optimizer_host_ms 差值已测（不设线）。
  H3（端到端，仅登记）：ΔFPS/Δ墙钟/Δ吞吐/Δ尾延迟，方向不预设。
  H4（质量）：held-out PSNR 差 ≤1.0 dB。
  可证伪点：H1 失败；fallback 计数非零；PSNR 差 >1.0 dB。
唯一变量与对照组：
  变量：--use_masked_adam。对照：同会话 B-A-B-A 配对基线 rb_diag026/028（P），rb_diag030（M）。
  Arm D、bag、窗口、sim 时钟、event K=4、seed=0 固定。SH 阶数不动。
输入数据及排除理由：
  Dynamic01.bag + FAST-LIVO2 同机；M1 用无 ROS 合成数据以排除时序随机性。
通过/失败/无结论门槛：见 §5。M3 不设线；18 FPS 仅指导排期，不作判据。
边界条件与预期失败模式：见 §6。
实际结果：待执行。
阶段性结论（含反证和残余疑点）：待执行。
下一步决策：M1 失败 → 停；质量超 1 dB → 不入净收益；其余按 §12.7 由用户裁定。
论文证据更新：无。
```

## 9. 冻结记录（2026-10-09 21:3x）

**冻结依据**：用户裁定"检查多余修改；若为当前任务前的修改，再冻结草案运行"。审计 `docs/stage6/e_s6_r3_workspace_audit.md` 结论：
- 本会话窗口（边界 17:08）内被改动的非忽略文件，均在本会话已知清单内，清单外为 0；`.gitmodules`/`LICENSE.md`/`README.md`/`assets/*` 仅为 mode 644→755 噪声（numstat 0/0）。
- 有内容改动但不在清单内的 `docs/paper_evidence.md`、`docs/stage0/ros_topic_tf_contract.json`、`review.md`、`research/archive/legacy/review_history.md`，mtime 均早于窗口边界（我复查了 mtime）。

**冻结时代码指纹**（sha256，改动任何一项须重新登记）：
- `scene/masked_adam.py` f7c764c8…4267c4f4ac2
- `train_slam.py` 6236840e…565798
- `scene/gaussian_model.py` 42d1e39f…ce15
- `scene/__init__.py` c0a77483…bee
- `scripts/s6_run_online.py` 1a3df980…8cd4
- `scripts/s6_run_s1_pairs.sh` 7be76ecf…ea1e
- `scripts/s6_analyze_s1.py` c5fcbdf7…6d66f
- 基线 HEAD `b238d19`；M1 对拍（`scripts/test_masked_adam_parity.py`）用上述代码重跑 ALL PASS：全可见最大差 1.788e-07，部分可见 9.637e-07（阈值 1e-6）。

**已登记的局限（不改判据）**：
1. 基线 run（rb_diag016/018/024）之后，`scene/__init__.py` 与 `train_slam.py` 有已提交的关键路径变更；其 `gs_git.txt` 只存了 diff 统计，**无法还原当时精确代码**。因此本任务**只在 026–031 内部做配对比较**，与 O4c 的跨任务数值仅作口径参照，不作主对照（§4 已写）。
2. 基线 run 的 runner `seed=None`（靠 train_slam 默认 0），本任务显式 `--seed 0`。
3. `fps_log.csv` 的 `points` 列有连续中段 0 值（rb_diag016 7 行、rb_diag024 8 行），原因未查；分析脚本排除 0 值并报告排除行数。
4. 位姿链是否缺 IMU 外参（`e_s6_r3_pose_chain_audit.md`）未裁定。两臂共享同一位姿链，配对相对差不受其影响（推理，未验证），**绝对 PSNR 不得作质量结论**。
