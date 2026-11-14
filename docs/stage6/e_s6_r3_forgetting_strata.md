# E-S6-R3 T-S6-R3-F 报告：遗忘归因因果协议（时间跨度分层评测）

**状态**：协议已执行（2 seed × 2 检查点），分层表与 seed 波动已产出（2026-10-09）。
**结局**：**两个检查点均为「无结论」**——不是 F-1、不是 F-2、不是 F-3。见 §5。
**性质**：诊断性任务，**不设通过/失败阈值**。不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。
**协议依据**：`plan.md` §12.8.17（T-S6-R3-F，Planner 冻结，2026-10-09），本报告不新增也不修改任何判据。
**代码基准**：`3d0e1db1923421f20c3cb1f6e5cdf4023446fbbf`（`[E-S6-R3/Q1-F实现]`）——
`utils/forgetting_strata.py`、`train_slam.py` 门控挂点、`scripts/s6_analyze_forgetting_strata.py`、
`scripts/test_forgetting_strata.py`。本报告只消费这些已提交的代码，未改动任何训练或评测代码。
**结论边界**：本协议结论**只适用于固定 replay 口径**，**不外推到 live 在线闭环**（§12.8.17.6）。

---

## 0. 摘要

1. **两 seed × 两检查点全部完成**，每个检查点输出一张按时间距离分层的表；
   **同一检查点内两个 seed 的测试帧集合逐帧完全相同**（uid 序列 52/52 一致），
   因为分层是**事后切分同一批次**、不挑帧（§12.8.17.2）。
2. **结局：iter1000 = 「无结论」（近、远层样本不足）；iter2000 = 「无结论」（近层样本不足）。**
   冻结判据在**任一必需层低于最小样本（5 帧）**时**拒绝给出结局**，也不得择一登记（§12.8.17.5）。
   近层在两检查点均为 **4 帧 < 5**，故没有 F 标签被选中，也没有被替换。
3. **近层样本不足是本协议的确定性结果，不是偶发**：在 `test_every=8` × `replay_ingest_every_n_iters=8`
   下，iter1000 时回放仅推进约 41 s（远层为空），iter2000 时约 86 s，而**任何检查点落在窗口头 10 s
   内的测试帧都只有 4 个**。§12.8.17.3 已预见「iter1000 时窗口内 test 帧可能仅 1–2 个」并允许一次性
   放宽，但**本任务明确禁止为改变结论而移动阈值或检查点**，故未做任何调整。
4. **描述性观察（不是判定）**：iter2000 的两 seed 中位 PSNR 均呈 **近 > 中 > 远** 单调
   （s0 17.342 / 16.940 / 15.591；s1 17.022 / 16.740 / 14.895），近−远中位差
   **1.75 dB（s0）/ 2.13 dB（s1）**，均大于远层跨 seed 波动 **0.696 dB**。
   即 **F-1 的形态在数字中存在**，但近层 `insufficient_sample`，协议**不选 F-1**。
   §12.8.17.3 允许的一次性放宽（近层 ≤20 s）在 §7.3 给出敏感性数字，**属于 Planner 决策项，本报告不执行**。

---

## 1. 冻结协议与执行口径

### 1.1 从 `plan.md` §12.8.17.3 逐条取值

| 项 | 冻结值 | 本次实际 | 一致 |
|---|---|---|---|
| `test_every` | 8 | `8` | ✓ |
| 序贯评测门控（`prequential_eval`） | OFF | `False` | ✓ |
| 评测检查点 | iter1000 / iter2000（reset@3000 之前） | `test_iterations=[1000, 2000]` | ✓ |
| `opacity_reset_interval` | 默认 3000（两检查点均在其前） | `3000` | ✓ |
| 分层阈值 | 近 ≤10 s、中 10–60 s、远 >60 s | 默认 10 / 60 | ✓ |
| 最小样本 | 每层 ≥5 帧 | `MIN_STRATUM_FRAMES=5` | ✓ |
| seed | 多 run（≥2） | 2（seed 0 / seed 1） | ✓ |
| 统计量 | 每层同一统计量，中位与均值都报 | 中位 / 均值 / p10 / SSIM | ✓ |
| 帧集合 | 全部测试帧参与，事后分层，不挑选 | test split、未过滤 | ✓ |

`utils/forgetting_strata.py` 的冻结 13 列 schema
（`FORGETTING_FRAME_FIELDS`）为：
`schema, run_id, iteration, split, uid, header_ts, window_latest_ts, distance_sec, stratum, psnr, ssim, n_gaussians, map_epoch`。

分层定义（相对量，均为秒）：

```
distance_sec = window_latest_ts − frame.header_ts
near : 0 ≤ distance_sec ≤ 10      mid : 10 < distance_sec ≤ 60      far : distance_sec > 60
```

### 1.2 实际执行的命令（逐字）

两次**串行**单 GPU run（各自在上一个进程退出后才启动，启动前确认无残留 `train_slam` 进程）：

```bash
# Run 1 — seed 0，墙钟 104 s
cd /home/zcyf/Project/2d-gaussian-splatting && rm -rf output/s6/r3f_forgetting_strata_s0 && \
conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy \
  -m output/s6/r3f_forgetting_strata_s0 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_ingest_every_n_iters 8 \
  --iterations 2000 --test_every 8 --test_iterations 1000 2000 --seed 0 \
  --forgetting_strata_eval --forgetting_strata_run_id r3f_forgetting_strata_s0

# Run 2 — seed 1，墙钟 106 s（除 -m / --seed / run-id 外完全相同）
cd /home/zcyf/Project/2d-gaussian-splatting && rm -rf output/s6/r3f_forgetting_strata_s1 && \
conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy \
  -m output/s6/r3f_forgetting_strata_s1 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/s6/r3q0_ctl001/replay \
  --replay_ingest_every_n_iters 8 \
  --iterations 2000 --test_every 8 --test_iterations 1000 2000 --seed 1 \
  --forgetting_strata_eval --forgetting_strata_run_id r3f_forgetting_strata_s1

# 分析器（本文所有分层表/seed 波动/结局的来源）
cd /home/zcyf/Project/2d-gaussian-splatting && conda run -n gs_env python \
  scripts/s6_analyze_forgetting_strata.py \
  --csv output/s6/r3f_forgetting_strata_s0/forgetting_strata.csv \
  --csv output/s6/r3f_forgetting_strata_s1/forgetting_strata.csv \
  --out-dir docs/stage6/s6_r3f_forgetting_strata_raw_results --format text
```

从两次 run 的 `slam_cfg.json` 复核到的冻结参数（两 run 一致，除 `seed` 与 run-id）：

`test_every=8`、`test_iterations=[1000, 2000]`、`iterations=2000`、`prequential_eval=False`、
`opacity_reset_interval=3000`、`replay_ingest_every_n_iters=8`、`window_size=32`、
`calib_yaml=config/pinhole_m3dgr.yaml`（fx=303.9, 320×240）、`forgetting_strata_eval=True`、
`sh_degree=3`、`densify_until_iter=15000`。
**未改动阈值、未改测试帧采样器、未改 `test_every`。**

### 1.3 路径偏差登记（必须如实记录）

§12.8.17.3 把路径写作 `--derived-bag output/s6_iso/derived_w1.bag --no-livo`。这两个是
`scripts/s6_run_online.py` 的 flag，**不是 `train_slam.py` 的 flag**：

- `grep -c "derived-bag\|derived_bag\|no-livo\|no_livo" train_slam.py` = **0**；
- `scripts/s6_run_online.py` **没有** `--forgetting_strata_*` / `--test_iterations` 透传
  （`grep -c "forgetting_strata\|test_iterations" scripts/s6_run_online.py` = **0**），
  且其 120 s 窗口 runner 也**无法产出 iter1000/iter2000 检查点**。

因此以**字面 flag 串**无法启动本协议。本次采用与**全部同族 Q1 replay 臂**一致的路径：
`--offline_replay_dir output/s6/r3q0_ctl001/replay`。依据是：

- `r3q0_ctl001` 本身即以 `--derived-bag output/s6_iso/derived_w1.bag --no-livo` 运行并
  `--record_replay_dir replay` 落盘，故 `output/s6/r3q0_ctl001/replay` **就是**同一
  derived_w1.bag + no-FAST-LIVO2 流的离线回放；
- `human_s0/s1`、`mdet_s0/s1`、`holdout_s0`、`holdout_noreset_s0`（含 §12.8.17.1 明确引用的
  永久留出基线）**全部**登记 `offline_replay_dir=output/s6/r3q0_ctl001/replay`。

**保真性交叉校验**：本 run iter2000 `test/all` 聚合 PSNR = **16.303 dB**（s0）/ **16.348 dB**（s1），
与同族永久留出臂 iter2000 的 **16.33 dB** 一致，佐证路径重建忠实。

> **给 Planner 的提示（N1）**：任务文本引用的
> `docs/stage6/s6_r3q1_replay_raw_results/*/run_notes.md` **不存在**（只有 live/iso 臂有
> `run_notes.md`），命令由同族 `slam_cfg.json` + `e_s6_r3_q1_report.md` §7 复现块重建，非凭空构造。
> 若 Planner 意图的是真正另一条路径，本 run 应重新界定范围。

### 1.4 地图快照与窗口头（可复核量）

| 检查点 | `map_epoch`（两 seed 一致） | `n_gaussians` s0 / s1 | `window_latest_ts`（两 seed 一致） |
|---|---|---|---|
| iter1000 | 12 | 128753 / 127109 | 1732437272.9695415 |
| iter2000 | 34 | 187804 / 185548 | 1732437318.0811267 |

每个检查点内 `window_latest_ts` 逐帧恒定（一次性快照，非逐帧重算）；
`distance_sec` 与 `header_ts` 同属图像消息 header 戳时钟（仿真时钟），**无墙钟回退**。

**距离跨度（可解释近层为何不足）**：

| 检查点 | 近层距离范围 | 中层距离范围 | 远层距离范围 |
|---|---|---|---|
| iter1000 | 1.107 – 9.388 s（n=4） | 11.299 – 41.305 s（n=13） | 空（n=0） |
| iter2000 | 1.330 – 8.704 s（n=4） | 10.836 – 58.333 s（n=20） | 60.707 – 86.417 s（n=11） |

---

## 2. 分层表（§12.8.17.4 规定格式）

PSNR 单位 dB；SSIM 为层内均值。

### iter1000 — seed 0（`r3f_forgetting_strata_s0`）

| 层 | n_frames | PSNR 中位 | PSNR 均值 | p10 | SSIM | 标注 |
|---|---|---|---|---|---|---|
| 近 (≤10 s) | 4 | 18.149 | 17.224 | 14.680 | 0.5341 | **样本不足** |
| 中 (10–60 s) | 13 | 16.531 | 15.825 | 11.948 | 0.5144 | |
| 远 (>60 s) | 0 | — | — | — | — | **样本不足（空层）** |
| 全体 | 17 | 17.145 | 16.154 | 12.731 | 0.5191 | |

### iter1000 — seed 1（`r3f_forgetting_strata_s1`）

| 层 | n_frames | PSNR 中位 | PSNR 均值 | p10 | SSIM | 标注 |
|---|---|---|---|---|---|---|
| 近 (≤10 s) | 4 | 17.915 | 17.001 | 14.561 | 0.5351 | **样本不足** |
| 中 (10–60 s) | 13 | 16.511 | 15.984 | 11.898 | 0.5261 | |
| 远 (>60 s) | 0 | — | — | — | — | **样本不足（空层）** |
| 全体 | 17 | 17.169 | 16.223 | 12.612 | 0.5282 | |

### iter2000 — seed 0（`r3f_forgetting_strata_s0`）

| 层 | n_frames | PSNR 中位 | PSNR 均值 | p10 | SSIM | 标注 |
|---|---|---|---|---|---|---|
| 近 (≤10 s) | 4 | 17.342 | 17.509 | 15.405 | 0.5104 | **样本不足** |
| 中 (10–60 s) | 20 | 16.940 | 16.830 | 14.225 | 0.5413 | |
| 远 (>60 s) | 11 | 15.591 | 14.941 | 12.434 | 0.4947 | |
| 全体 | 35 | 16.569 | 16.314 | 12.606 | 0.5231 | |

### iter2000 — seed 1（`r3f_forgetting_strata_s1`）

| 层 | n_frames | PSNR 中位 | PSNR 均值 | p10 | SSIM | 标注 |
|---|---|---|---|---|---|---|
| 近 (≤10 s) | 4 | 17.022 | 17.619 | 14.986 | 0.5156 | **样本不足** |
| 中 (10–60 s) | 20 | 16.740 | 16.771 | 13.981 | 0.5374 | |
| 远 (>60 s) | 11 | 14.895 | 15.152 | 11.571 | 0.4965 | |
| 全体 | 35 | 16.273 | 16.359 | 12.962 | 0.5220 | |

### 各层帧的 `uid` 清单（供复核）

两个 seed 的 uid 序列**逐帧完全相同**（同一批次事后切分）。

| 检查点 | 近层 uid | 中层 uid | 远层 uid |
|---|---|---|---|
| iter1000 | 111, 119, 127, 135 | 7, 15, 23, 31, 39, 47, 55, 63, 71, 79, 87, 95, 103 | —（空） |
| iter2000 | 255, 263, 271, 279 | 95, 103, 111, 119, 127, 135, 143, 151, 159, 167, 175, 183, 191, 199, 207, 215, 223, 231, 239, 247 | 7, 15, 23, 31, 39, 47, 55, 63, 71, 79, 87 |

分析器审计：两 seed、两检查点的 `uids_match_aggregate` 均为 **True**，
`stratum_label_mismatches` 为空（分析器仅通过模块自身的 `assign_stratum` 复算标签，未重实现分层逻辑）。

---

## 3. 跨 seed 同层波动

定义为「同一层、同一检查点，各 run 中位的 max − min」（括号内为样本标准差）。

| 检查点 | 近层 | 中层 | 远层 | 全体 |
|---|---|---|---|---|
| iter1000 | **不可用**（0 run 达标） | 0.020 dB (0.014) | **不可用**（0 run 达标） | 0.025 dB (0.017) |
| iter2000 | **不可用**（0 run 达标） | **0.199 dB (0.141)** | **0.696 dB (0.492)** | 0.296 dB (0.209) |

**该怎么读这张表（关键）**：噪音地板**不是**单一数字。

- iter1000 的可比噪音地板只有 ~0.02 dB（仅中层可用），但这个检查点**不构成任何对照**——
  远层为空、近层不足，**不存在** near-vs-far 这对主对照。
- iter2000 的 seed 波动比 iter1000 大一个数量级（远层 0.696 dB vs 中层 0.020 dB），
  故**有效显著门槛由远层决定（0.696 dB）**。
- 近层——**主对照（近 vs 远）的一条腿**——在**两个检查点都无法进入比较**。

---

## 4. 样本不足层（作为发现上报）

`insufficient_sample`（`n_frames < MIN_STRATUM_FRAMES=5`）的层：**在表中保留真实帧数与统计、绝不
并入邻层、绝不被丢弃、也不进入结局判定**。

| 层 | 检查点 | 帧数 | 影响的 run | 性质 |
|---|---|---|---|---|
| 近 (≤10 s) | iter1000 | 4 | s0 **与** s1（两 run 均如此） | 样本不足 |
| 远 (>60 s) | iter1000 | 0 | s0 **与** s1（两 run 均如此） | **空层** |
| 近 (≤10 s) | iter2000 | 4 | s0 **与** s1（两 run 均如此） | 样本不足 |

**这是结构性发现，不是偶发**：在 `test_every=8` 且摄入节奏为「1 关键帧 / 8 iter」时，
iter1000 处回放仅推进约 41 s（故 >60 s 远层必然为空），iter2000 处约 86 s；
而**落在窗口头 10 s 内的测试帧在两检查点都恰好只有 4 个**。
`plan.md` §12.8.17.3 已预见近层可能稀疏，并**只允许一次**、且必须以「样本量不足」为理由登记的放宽；
本任务**明确禁止**为得到某个结论而移动阈值或检查点，**故未做任何调整**。

---

## 5. 结局判定（§12.8.17.5）

### 5.1 判定结果

分析器（冻结参数，近 ≤10 s / 中 10–60 s / 远 >60 s，最小样本 5）输出：

```
iter1000 : outcome = 「无结论」  reason = insufficient_sample:far,near
iter2000 : outcome = 「无结论」  reason = insufficient_sample:near
outcome_summary = {"1000": "no conclusion", "2000": "no conclusion"}
```

**不是 F-1、不是 F-2、不是 F-3；没有择一登记，也没有用近似替代。**

### 5.2 按 §12.8.17.5 的显式推理：层间差异是否超过同层 seed 噪音

§12.8.17.5 要求：**必须先确立「显著」判据——层间差异 > 多 run 的同层 seed 间波动；
若 seed 波动本身大于层间差异 → 记为「无结论」，不得择一登记。**

因此本报告必须**显式回答**这个问题，答案是**不能判定**，理由分两层：

1. **iter1000 — 对照根本不存在。** 远层为空（0 帧）、近层 4 帧。near-vs-far 这一对主对照
   缺腿，**无所谓「差异是否超过噪音」**，冻结判据直接拒绝给出结局。
2. **iter2000 — 可算但不得选。** 主对照的两条腿中，近层 4 帧 < 5，**被冻结判据排除在判定之外**，
   故分析器以 `insufficient_sample:near` 返回「无结论」，而不是「差异未超过噪音」。
   注意这与「F-2 遗忘不显著」**不同**：F-2 要求三层都进入比较后发现持平；
   本检查点是三层中**有一层无法进入比较**，属于**证据不足**，不是**阴性证据**。

**如实补充：若忽略样本规则、只看数字形态**，iter2000 的近−远中位差（1.75 dB s0 / 2.13 dB s1）
**确实大于** 远层跨 seed 波动 0.696 dB。也就是说 **F-1 的形态在数字中是可观察的**。
但近层 `insufficient_sample` 使得这个差值由 4 帧支撑，冻结协议**不允许**据此选择 F-1。
**两者都必须写下来**：观察到的形态 + 协议未选择任何结局。

### 5.3 三个结局的逐条对照

| 结局 | 判定 | 依据 |
|---|---|---|
| **F-1 遗忘显著** | **未选中** | 形态存在（近>中>远单调，近−远 > 远层 seed 波动），但近层 4 帧 < 5，冻结判据排除；不得择一 |
| **F-2 遗忘不显著** | **未选中** | 本结果不是「三层持平」；是「一层无法进入比较」。二者证据含义不同，不可混同 |
| **F-3 近层本身低** | **未选中** | 观察到的近层中位（17.0–17.3 dB）**高于**中层与远层，与该结局方向相反；且该结局需要层间持平的形态才谈得上 |
| **无结论** | **选中（iter1000 与 iter2000 均为）** | §12.8.17.5「若 seed 波动本身大于层间差异 → 记为无结论」+ 最小样本门槛 |

### 5.4 阈值与检查点未被调整

近层放宽（≤20 s）与检查点后移是 §12.8.17.3 允许的**一次性**动作，但**本任务显式禁止**为改变
结论而动参数。**本次未执行。** 相关敏感性数字见 §7.3，供 Planner 决策。

---

## 6. 与 §12.8.17.1 三个混淆的关系

| 混淆（§12.8.17.1） | 本协议如何消除 | 本次是否消除 |
|---|---|---|
| **地图时点**（427 个不同时点 vs 单一时刻） | 同一检查点、单次评测、单一地图快照 | ✓ `map_epoch` 在各检查点内逐帧恒定（iter1000=12，iter2000=34） |
| **帧集合**（序贯 427 帧 vs 留出 17–61 帧） | 同一批次全部测试帧，事后分层，不挑选 | ✓ 两 seed uid 序列逐帧相同（52/52） |
| **统计量**（逐帧中位 vs 聚合平均） | 各层用**同一**统计量，中位与均值都报 | ✓ |
| `noreset` 配置变量 | 取 reset@3000 之前（iter1000/2000） | ✓ 两检查点均早于 reset |
| human pilot 改 `test_every` | 门控 OFF，`test_every=8` 默认 | ✓ |

**因此**：本协议成功地在**同一张地图、同一批次、同一统计量**下测量了时间距离效应——
**方法上的混淆已消除**；**剩下的问题是样本量**，而非设计缺陷。

---

## 7. 局限与供 Planner 决策的数字

### 7.1 LIMITATIONS（必须并列陈述）

1. **口径边界**：本协议结论**只适用于固定 replay 口径**（derived_w1.bag + `--no-livo` +
   `test_every=8` 的离线回放），**不外推到 live 在线闭环**（§12.8.17.6）。
   在线闭环另有时钟、丢帧、位姿跳变与摄入乱序等因素，本表格未覆盖。
2. **阈值无外部依据**：10 s / 60 s 是 **Planner 工程判断**，不是从文献或原理推导的取值。
   §12.8.17.3 自述为「本协议唯一非外部依据的参数」；10 s ≈ 3× 训练窗口跨度
   （32 帧 ÷ ~3 帧/s），60 s ≈ `replay_holdout_cloud_margin_sec`(0.2 s) 的 300×。
   **本报告不为其背书。**
3. **最小样本规则**：每层 ≥ **5** 帧，否则标注 `insufficient_sample` 且不进入判定。
4. **本任务不设通过/失败阈值**。无任何数字构成 pass/fail，也不构成对 H6 的判定。
5. **seed 数**：仅 2 个 run。2 个样本的「波动」是极粗的噪音估计，本身不足以支撑强结论；
   §12.8.17.3 只要求 ≥2。
6. **采集密度依赖**：分层结果对 `test_every` 与 `replay_ingest_every_n_iters` 高度敏感
   （二者共同决定检查点处回放推进了多少秒）。本次组合下近层恒定 4 帧。

### 7.2 决定性限制（本报告最重要的结论）

**在冻结的 iter1000 / iter2000 两个检查点上，近层在两 seed 均为 4 帧 < 5，故协议在两个检查点
都只能给出「无结论」。** 这不是代码缺陷，也不是执行偏差，而是「检查点 × 摄入密度」与
「最小样本 5」共同作用的**确定性结果**。
要得到 F 标签，必须由 Planner 授权一次参数变更（放宽近层阈值 **或** 后移检查点），
并以理由「样本量不足」显式登记（§12.8.17.3 只允许一次）。**本次未做此类变更。**

### 7.3 一次性放宽的敏感性（**仅作决策参考，未写入冻结产物**）

仅作为「如果 Planner 放宽，会得到什么」的信息，用已提交的分析器以 `--near-max-sec 20` 试算
（**输出写到 `/tmp`，未入库、未替换 §2/§5 的冻结结果**）：

| 检查点 | 近层 (≤20 s) | 中层 (20–60 s) | 远层 (>60 s) | 分析器结局 |
|---|---|---|---|---|
| iter1000 | n=8，中位 17.423 | n=9，中位 16.340 | n=0 — | 仍「无结论」（**远层空层**） |
| iter2000 | n=7，中位 16.262 | n=17，中位 17.026 | n=11，中位 15.243 | **F-1**（近−远=1.019 dB，`noise_nf`=0.696 dB） |

两点必须并列说明：

- 放宽近层**不能**拯救 iter1000——远层空层是回放只推进了 41 s 的硬约束；
- iter2000 放宽后会给出 **F-1**，但此时中层中位（17.026）**高于**近层（16.262），
  三层不再单调，且近层与中层的差异（0.76 dB）量级接近噪音，**形态依赖阈值选取**。
  这正是 §12.8.17.3「不得为了得到某个结论而调阈值」所要防的情形。
- **本报告的冻结结论仍是「无结论」**，上表不构成结局。

---

## 8. 原始产物

全部归档于 `docs/stage6/s6_r3f_forgetting_strata_raw_results/`（已入库）：

| 文件 | 内容 |
|---|---|
| `forgetting_strata_table.csv` | 分析器分层表（per_run + cross_seed 行，含 `insufficient_sample`、`seed_spread`、`outcome`、`outcome_reason`） |
| `forgetting_strata_table.json` | 同上，含逐层 uid 清单、`window_latest_ts`/`n_gaussians`/`map_epoch` 回显、结局证据块 |
| `s0/forgetting_strata.csv` | seed 0 逐帧 13 列冻结 schema（52 行 = 17@iter1000 + 35@iter2000） |
| `s0/eval_log.csv`、`s0/eval_log_full.csv` | 既有聚合评测日志（**列未改动**） |
| `s0/slam_cfg.json` | 冻结参数全量快照 |
| `s0/train.log` | 训练日志（含两个检查点的 PSNR/SSIM/LPIPS 行） |
| `s1/*` | seed 1 同上 |

运行目录 `output/s6/r3f_forgetting_strata_s0/`、`output/s6/r3f_forgetting_strata_s1/` 保留在本地，不入 git。

**离线路径未改动**：`train_slam.py` 的默认 OFF 路径与 `eval_log.csv` / `eval_log_full.csv`
写入器**未在本轮修改**；本轮不产生任何代码改动（只新增报告与数据归档）。

---

## 9. 边界声明与结论的临时性

- 本协议**不改变**训练语义、loss、densify、相机几何、训练相机采样分布、`test_every` 机制；
- **不改判 H6**（维持 NOT PASSED）、**不重开阶段 6**（维持已关闭未通过）、**不解锁阶段 7**；
- **不入 `docs/paper_evidence.md`**；未修改 `plan.md` / `review.md` / `research/archive/legacy/review_history.md`；
- 未安装 SAM、未推进 acceptance 标注、未做参数扫描；
- **本报告所有结论均为临时性，须经 Planner 验收后方可视为生效。**
  在 Planner 验收前，本报告只陈述「冻结口径下两个检查点均为无结论」这一事实及其证据，
  不构成对遗忘效应的任何肯定或否定主张。
