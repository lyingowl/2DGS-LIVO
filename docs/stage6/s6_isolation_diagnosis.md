# T-S6-6d FAST-LIVO2 竞争隔离对照诊断报告（阶段 6 关闭后的路径选择前置）

**来源**：plan.md §12.4（T-S6-6，2026-09-18 事后追认登记）；设计 `docs/stage6/s6_isolation_design.md`
**性质**：与 T-S6-5 同级——**纯诊断性，不重新判定 H6、不重开阶段 6、不解锁阶段 7、不设通过/失败阈值、
不写入 `docs/paper_evidence.md`**。阶段 6 状态保持 §12.2 的「已关闭（未通过）」。
**执行**：w1（`iso_w1`，livo-on + 实时 `Dynamic01.bag` + 录制派生 bag）已由前序会话完成并登记；
本轮按 plan §12.4 执行 **w2**（`iso_w2`，`--no-livo` + 回放派生 bag）与 **w3**（`iso_w3`，
livo-on + 回放派生 bag），均为 sim 时钟、`--verbose-logs`、measure 120 s / stabilize 10 s。
**分析**：`scripts/s6_analyze_isolation.py` → `output/s6/s6_isolation.json`。

## 0. 程序瑕疵登记（引自 plan §12.4）

设计文档、`IterSubProfile` 子计时器、`--no-livo/--derived-bag/--record-derived/gpu_util` 代码改动
与 w1 执行均发生在本条目写入 `plan.md` 之前，违反"先冻结口径、再采数据"，**登记为一次程序违规**；
经 Planner 审查设计成立、w1 数据采信。本报告不掩盖该瑕疵。

## 1. 三臂窗口结果（`[T1, T1+60s]`，复用 `s6_analyze_runs.py` 窗口逻辑）

| 指标 | w1（livo-on，实时 bag） | w2（livo-off，派生 bag） | w3（livo-on，派生 bag） |
|------|--------------------------|---------------------------|--------------------------|
| FPS 中位 | **13.90** | **14.50** | **14.10** |
| FPS p10 | 11.00 | 12.20 | 10.80 |
| 窗口覆盖 | 0.922（12 行） | 0.918（12 行） | 0.918（12 行） |
| `[TIMING]` render 中位 | 46 ms | 44 ms | 46 ms |
| optstep / backward 中位 | 12 / 4 ms | 11 / 4 ms | 12 / 4 ms |
| total 中位 | 60 ms | 58 ms | 61.5 ms |
| GPU 利用率中位（全局） | 29% | 28% | 31% |
| 显存中位 / 峰值 | 1712 / **1956 MiB** | 1247 / **1474 MiB** | 1286 / **1509 MiB** |
| `tf_check` 含 `camera_init` | 是 | 否 | 否 |
| 点云首/末（`loss_log`） | 6318 / 40711 | 7980 / 42438 | 3706 / 42416 |
| 系统事件（queue_full/low_motion/extend/empty_clear/flush/sample） | 11/57/596/53/4/30 | 11/57/629/51/6/29 | 11/57/613/52/6/29 |

## 2. 三个臂间差值（plan §12.4 要求）

| 差值 | 含义 | FPS 中位差 | render 差 | 显存峰值差 |
|------|------|------------|-----------|------------|
| **w3 − w2** | 同机租户净效应（输入固定） | **−0.40 Hz**（约 −2.8%） | +2 ms | +35 MiB |
| **w1 − w3** | 输入通路效应（实时 vs 回放） | **−0.20 Hz**（约 −1.4%） | 0 ms | +447 MiB |
| **w1 − w2** | 合计 | **−0.60 Hz**（约 −4.1%） | +2 ms | +482 MiB |

**解读（遵守 §7 纪律）**：

- `w3 − w2 = −0.40 Hz`，在当前分辨率下**未观察到同机租户对主循环吞吐的显著净效应**。按设计纪律，
  这是一条与"竞争已归因"相反的、同样有价值的结论，如实报告，**不重跑、不调整口径**。
- **必须登记的关键限定（本轮新观测，设计 §4.2 未涵盖）**：w3 的 FAST-LIVO2 虽然启动，但派生 bag
  不含原始传感器话题（livox/IMU/compressed image），FAST-LIVO2 **全程空转**
  （`_logs/fastlivo.log` 中 `[ LIO ]` 行数 **0**，对比 w1 的 **17189**）。因此：
  - `w3 − w2` 度量的是"**空转的** FAST-LIVO2 进程"的净效应，**不是**"满负载同机租户"的效应；
  - `w1 − w3` 同时混入"输入通路"与"租户负载（满载 vs 空转）"两个变化，不是单一变量；
  - 满负载租户的效应只能由 `w1 − w2 = −0.60 Hz` 给出上界。
- **综合**：即使把满负载租户 + 输入通路的效应全部算上，也只有 **−0.60 Hz（~4%）**，远不足以解释
  14 Hz 与 30 FPS 目标之间的差距 → **在当前三臂与现有子计时分辨率下未观察到明显租户差异，后续应
  优先审视 render/loss 与未归因 `other`**。该判断**不声称**可以把 FAST-LIVO2 竞争因素从瓶颈中剔除，
  也不声称瓶颈已确定由自身计算造成（§BA 明文不支持该强度的结论）。
- **显存**：w1 比 w2 高 **482 MiB**，其中 w3（空转租户）比 w2 高 35 MiB、w1（满载）比 w3 高 447 MiB
  → 租户的静态模型/缓冲约占几十 MiB，其余 ~0.45 GB 与其实时处理状态相关。

## 3. `[TIMING_SUB]` 子段分解（三臂一致）

| 子段 | w1 中位/p90/max | w2 中位/p90/max | w3 中位/p90/max |
|------|-----------------|-----------------|-----------------|
| raster | 7 / 9 / 12 | 7 / 9 / 12 | 7 / 9 / 13 |
| unpack | 7 / 9 / 13 | 7 / 9 / 13 | 7 / 9 / 13 |
| lidarprep | 1 / 2 / 5 | 1 / 1 / 7 | 1 / 1 / 4 |
| mask | 2 / 4 / 9 | 2 / 4 / 17 | 2 / 4 / 11 |
| rgbloss / psnr / ssim | ≈0 / ≤1 / ≤3 | 同 | 同 |
| depthloss | 1 / 2 / 5 | 1 / 2 / 6 | 1 / 2 / 7 |
| **other（未归因余项）** | **26 / 53 / 161** | **25 / 50 / 164** | **26.5 / 50 / 171** |

- 三臂子段分布相近，**在当前分辨率下未见租户/输入来源带来的分位差异**。
- **最大项是 `other`（中位 25--26.5 ms，p90 50--53 ms）**，即 `_t0→_t1` 内未被现有子计时覆盖的
  余项；命名子段中 raster+unpack 各 7 ms 已是最大者，其余 ≤2 ms。
- 口径提醒（`IterSubProfile` 注释）：子计时器包含 `.item()` 触发的 CUDA 同步，`other` 是闭合差，
  单个迭代可为负；因此这里只作**粗粒度主机侧分解**，不能当作 GPU kernel 级归因。
- 对路径 1 的含义：**没有单一热子段可优化**；若要继续，需要更细的计时（如把 `other` 拆成
  tensor 搬运/同步/收敛日志等）与 GPU 侧证据，而不是直接"精简 mask/densify"。

## 4. GPU 利用率对比（全局，不可逐进程归因）

| 臂 | `utilization.gpu` 中位 | `utilization.memory` 中位 | `memory.used` 中位/峰值 |
|----|------------------------|---------------------------|--------------------------|
| w1 | 29% | 5% | 1712 / 1956 MiB |
| w2 | 28% | 5% | 1247 / 1474 MiB |
| w3 | 31% | 5% | 1286 / 1509 MiB |

- 三臂全局 GPU 利用率都在 **~30%**，远未饱和；`utilization.memory` 恒为 5%。
- 按设计 §4.2 第 4 项：本机 `--query-accounted-apps` 无数据行，**不能做逐进程 GPU 周期归因**；
  该表只能刻画本轮新采集的三臂，不能追溯 run001/002/diag001。
- ~30% 的利用率与"主机侧 render/loss 区间中大量同步/拷贝"一致，但本数据不足以进一步归因。

## 5. 已知混淆因素在本次结果中的表现（plan §12.4 第 4 项）

| 设计 §4.2 项 | 本次表现 |
|--------------|----------|
| 1. bootstrap 首帧不同 | 首条 `loss_log` 点数 w1/w2/w3 = 6318/7980/3706（差异真实存在）；稳态末值 40711/42438/42416 接近，窗口内统计由每迭代成本主导。**解释边界**：**未证明首帧点数差异在稳态窗口已消除**（原文只登记未证明），仍列为残余差异 |
| 2. TF 链路 | w2 无 TF（预期）；**w3 也无 TF**——因其 FAST-LIVO2 空转不发布 TF；训练节点未因缺 TF 退出，b/c 的失败样本未触发。**解释边界**：这只说明训练节点未因缺 TF 退出，**不能证明阶段 6 真实闭环中 TF 链路正确** |
| 3. `rosbag record` I/O | **与设计声明不符**：w1 录制派生 bag（~9.8 MB/s 写 I/O），w2/w3 按 plan §12.4 的命令**未传 `--record-derived`**，未录制 → w1 比 w2/w3 多一项对称性之外的 I/O 负载，登记为臂间残余差异 |
| 4. 逐进程 GPU 不可得 | 已按 §4 处理（仅全局利用率） |
| **5.（本轮新增）w3 租户空转** | w3 的 FAST-LIVO2 无原始输入，`[ LIO ]`=0 vs w1 17189 → `w3−w2` 不代表满载租户效应（§2） |

## 6. 对路径 1/2/3 的输入（描述性，选择权在用户/Planner）

- `w3 − w2 ≈ 0`（−0.40 Hz，且在空转租户下测得）与 `w1 − w2 = −0.60 Hz` 的上界共同表明：
  在现有证据下，隔离/优化 FAST-LIVO2 同机竞争**不像**是把 14 Hz 提升到 30 FPS 的充分路径；
  该判断受 §5 限定约束，**不声称**竞争因素可以从瓶颈中剔除。
- 现有子计时证据**未显示**租户/输入来源带来的分位差异，后续应优先审视 render/loss 与未归因
  `other`，且无单一热子段；继续路径 1 需要先做"更细子计时 + GPU 侧证据"的第三轮诊断，
  而非直接优化 densify/dynprune。
- 若 Planner 认为 14 Hz 级吞吐与 ~1 Hz 级动态更新是本平台现实上限，则应走路径 2（给出新阈值的
  可追溯依据后重新注册 E-S6-R2）或路径 3（接受停止）。**本报告不代为选择。**

## 7. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §12.4 T-S6-6b/T-S6-6c（w2/w3 隔离臂）+ T-S6-6d（诊断报告）
代码修改：沿用前序会话的 T-S6-6 改动（train_slam.py IterSubProfile 子计时；s6_run_online.py
  --no-livo/--derived-bag/--record-derived/gpu_util 采样）；本轮仅修 --derived-bag 时长解析
  （rosbag info 的 H:MM:SSs (NNNs) 格式导致误报"bag 太短"）；新增只读 s6_analyze_isolation.py
实验命令与输入：s6_run_online.py --run-id iso_w2 --mode full --clock-mode sim --verbose-logs
  --no-livo --derived-bag output/s6_iso/derived_w1.bag；iso_w3 同命令去掉 --no-livo；
  输入派生 bag 146 s（w1 窗口内录制，sha256 与源 bag 不同）
产物路径：docs/stage6/s6_iso_w2_raw_results/、s6_iso_w3_raw_results/（含 gpu_util.csv、
  train_stdout.log[TIMING/TIMING_SUB]、fps_log.csv、loss_log.csv 等）；
  output/s6/s6_isolation.json；本文件
实际结果（含失败样本）：
  w1/w2/w3 FPS 中位 13.90/14.50/14.10（p10 11.0/12.2/10.8，覆盖 0.92）；
  w3−w2=−0.40 Hz、w1−w3=−0.20 Hz、w1−w2=−0.60 Hz；显存峰值 1956/1474/1509 MiB；
  子段三臂一致，最大项为未归因 other（中位 25–26.5 ms）；
  关键限定：w3 的 FAST-LIVO2 空转（[ LIO ]=0 vs w1 17189），w3−w2 非满载租户效应；
  w2/w3 未录制派生 bag（与设计 §4.2 第 3 项的"三臂都录"不符，按 plan 命令执行）；
  b/c 运行完成、无失败样本：训练节点在无/有租户下均消费派生 bag 并跑满窗口
  （该任务不设正式通过门槛，本行不构成验收结论）
验收门槛：不设通过/失败（纯诊断）；H6 与阶段 6 状态不变
边界条件与剩余风险：§5（bootstrap 首帧点数差异未证明在稳态窗口已消除；w2/w3 无 TF 只说明训练节点
  未因缺 TF 退出，不能证明阶段 6 真实闭环中 TF 链路正确；录制 I/O 不对称；GPU 不可逐进程；
  w3 租户空转）
阶段性结论：在当前三臂与现有子计时分辨率下未观察到明显租户差异，后续应优先审视 render/loss 与
  未归因 other；w1−w2=−0.60 Hz 只能作为包含实时输入、满载 FAST-LIVO2 与录制 I/O 的总差异上界，
  不能拆分为租户效应
建议下一步：Planner/用户裁定路径 1（需第三轮细粒度诊断）/2（重新注册门槛）/3（接受停止）
论文证据更新：无（诊断性运行）
```

## 8. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §12.4（2026-09-18 事后追认登记）；设计 `docs/stage6/s6_isolation_design.md` |
| 执行脚本 | `scripts/s6_run_online.py`（`--no-livo/--derived-bag/--record-derived/gpu_util`，前序会话改动 + 本轮时长解析修复） |
| 分析脚本 | `scripts/s6_analyze_isolation.py`（复用 `s6_analyze_timing.parse_log`）→ `output/s6/s6_isolation.json` |
| 原始数据 | `docs/stage6/s6_iso_w1_raw_results/`、`s6_iso_w2_raw_results/`、`s6_iso_w3_raw_results/`；派生 bag `output/s6_iso/derived_w1.bag`（1.5 GB，不入 git） |
| 环境 | gs_env + ROS Noetic sim time + FAST-LIVO2 dirty `b145cbdd`；RTX 3060 Laptop 6 GB |
