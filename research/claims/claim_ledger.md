# 论文主张与证据分类账本（Claim Ledger — A / B / C 严格三分）

> 本文件供 `thesis-writer`、Planner 与 Reviewer 核对论文/报告措辞。任何写进正文的主张必须落入下表之一；**严禁把（B）假设/条件命题或（C）预设目标当成（A）已有实测结果引用**。  
> 来源：[thesis_innovation_and_targets_20261122.md](../../dissertation/thesis_innovation_and_targets_20261122.md)、[plan.md](../../plan.md)、[paper_evidence.md](../../docs/paper_evidence.md)、[decisions.md](../decisions.md)。

---

## Section A — 已验证实验事实账本（Category A: Established Empirical Results）

所有（A）类数值仅在**原报告限定条件**下成立，不可跨协议外推或改判历史裁定。

| 编号 | 主题 | 已核实结果（含口径/样本条件） | 来源依据 | 禁止外推的边界 |
|---|---|---|---|---|
| **A-01** | 中期动态候选（行人） | 15 帧人工标注样本（主要为运动行人）：语义框+残差交集像素级 **F1 = 0.725**（P = 0.654, R = 0.814）；同小规模样本纯光度残差 F1 = 0.228 | 中期报告 / [讨论汇总 §1.2](../../dissertation/thesis_innovation_and_targets_20261122.md#12-中期已实现的系统a已有结果) | 不证明未知运动类别泛化能力（样本仅 15 帧运动行人） |
| **A-02** | 中期动态误报失效模式 | 静止行人相关误报占当前语义框+残差方法误报约 **46%** | 同上 | — |
| **A-03** | 中期在线吞吐与显存 | RTX 3060 Laptop 6 GB, 320×240, ROS 1× 前后端同机：优化吞吐中位数 **21.6–24.4 iter/s**、P10 **13.4–20.3 iter/s**；整卡峰值显存 **~2 GB**；输入图像 **~20 Hz**；连续测试 **~145 s** | 同上 | `iter/s` 是训练迭代率，**不等同**于 20 Hz 逐帧收敛或全流程 FPS；145 s 不等同于 5–10 min 长时稳定性 |
| **A-04** | 中期防退化损失屏蔽 | 动态屏蔽对未触及静态区 PSNR **+0.34 dB**（特定对比）；鬼影人工评判 **18 视角中 11 个改善（~61.1%）**；同序列软衰减 -3.60 dB、硬删 -6.03 dB | 讨论汇总 §1.2 / [chapter_plan §Ch.5](../../dissertation/chapter_plan.md) | 仅限特定对比，非跨数据集统一提升；硬删/软衰减退化禁止用于重开硬删线 |
| **A-05** | 工程吞吐与重置恢复 | 向量化去重较逐点循环降迭代耗时 **23%–25%**；增量透明度重置 `0.01 → 0.10` 在配对测试中将剪枝保留率由 **0.257–0.275 → 0.886–0.887** | 讨论汇总 §1.2 / `docs/stage6/` | 不能当作开放自由扫参许可（`plan.md` §4–5 禁 OFF-Q3/reset 扫参） |
| **A-06** | 在线受限预算与遗忘现象 | 32 帧滑窗内每帧平均仅 **~7 次**有效更新；视角离窗至系统结束产生 **3.0–4.5 dB** PSNR 退化；静态片段留出视角约 **17–21 dB**（不同片段/协议） | 同上 | 构成创新点 II（模块 B）的核心问题动机 |
| **A-07** | `TB-1` 固定论文参照（D01） | `A6 Q_clean`（seed1, source140/ready160/hard170s）：D01 fixed40 框外 **19.068452 dB**、全图 **17.862165 dB**、**28.034768 有效事件/s** | [plan.md §2](../../plan.md#2-tb-1固定论文参照) | 30 dB/0.9 为开题 Replica 训练帧口径，不可直接与留出帧比较 |
| **A-08** | `TB-N1/N2` 法向初始化早期加速 | `TB-N1/N2` 早期收敛通过并复用（`TB-N2` 3-seed 早期加速，详见 `docs/stage_sota/tb_n2_*`） | [plan.md §4–5](../../plan.md#45-封板与阶段状态) / [goal_tree G2](../goal_tree.md) | **法向几何因果未测**；不可把早期加速升级为全流程终点或几何已证 |
| **A-09** | `P3` 组合改进包重复性 | 3-seed `TB1` 改进包较 `B11` 全图 **+0.701090 ± 0.021159 dB**（`completed_limited_repeatability`） | [plan.md §6](../../plan.md#6-p0p3历史证据) | 组合包结果，**不能升级为单因素因果**或全隔离通过 |
| **A-10** | `DYN-V1` 负收益证据 | `DYN-V1` 在 D02 上为负收益（保留作证据），`H6` 未达 30 FPS | [plan.md §4–5](../../plan.md#45-封板与阶段状态) | 保持负结论，不删改不追认 |
| **A-11** | `OXF-RAM-FIX` 前端内存修复 | `FAST-LIVO2` opt-in 帧龄淘汰（`400` 帧）+ 泄漏修复：`fast_livo` 峰值 `Pss` **11,210.132 → 1,279.691 MiB（-88.6%）**、晚段斜率 `+33.0117 → -0.0218 MiB/s`；361s 全窗派生（6,725 KF + 3,743 clouds），轨迹前 287s SE3 RMSE 7.42 mm | [DEC-025](../decisions.md#dec-025-oxf-ram-fix独审结案与361s全窗口b0基线交接) | 仅验证前端 RAM 有界与全窗派生闭环，不代表画质通过 |
| **A-12** | `OXF-FULL-B1-R4` & `SUPP`（Oxford 单 seed） | R4 真实宿主训练 467.67s exit0 / 评测 179.96s exit124 (`PARTIAL`)：NVS128 接受，**in23 均值 13.963 dB**（单 seed，距 22 dB 差 8.037 dB）；`SUPP` 纯 CPU 333.34s 闭合双 ROI TLS 表面几何：**140s F1@0.10m = 0.5981**（中位精度 0.0631 m）、**360s F1@0.10m = 0.5699**（中位精度 0.0637 m），定性原 180s 超时瓶颈为 cKDTree 查询 320.80s | [DEC-045](../decisions.md#dec-045-r4宿主受限结案与cpu几何预算停点) / [DEC-046](../decisions.md#dec-046-用户批准b1既有产物离线cpu几何补充评测结案) | R4 `PARTIAL` 与 exit124 永久保持；单 seed 不判数据集达标（需 3 seed）；Oxford 无运动标签，不可外推动态 SOTA |
| **A-13** | 前端动态体素反馈（定位状态） | `SVC-A1`（`dyn_cleanup.cpp`）30s 工程链路通过；`SVC-B1-R` OFF 失败、ON 未启动，0.066 m 轨迹指标已撤回；主流程**无反馈到 FAST-LIVO2** | [DEC-006](../decisions.md#dec-006-g9-comparison-basis-g10-dataset-scope-localization-claim-rule) | **定位收益为 `not_measured`**；严禁写“抑制历史地图因此不会恶化或改善了定位” |
| **A-14** | `DIAG-B`（`G14` 离线遗忘与回放分层，0.902 s CPU） | Oxford `OXF-FULL-B1-R4`（248 帧, 9,657 次迭代）：`32` 留窗内（最少仅 `1` 次更新），`216` 离窗帧中 `51.9%`（112 帧）零后续回放、`33.3%` 后替换；`out105` 遗忘斜率 **-2.663 dB / 100 s**（`r=-0.361`）；同离窗段池保留中位数较已淘汰帧高 **+1.559 dB**（`all128`, n=13 vs 68）/**+2.777 dB**（`out105`）。D01 `P3` 三种子均呈现近段领先远段 `+1.48..+1.84 dB` 且中段（10–60 s）下探 `16.21–16.53 dB` | [DIAG-B 报告](../../docs/graduation/diag_b_report.md) · [复核](../../docs/graduation/diag_b_review.md) · [DEC-048](../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案) | 仅属既定历史跑次的纯 CPU 事后分层诊断；逐帧真实离窗瞬时 $\Delta_{\mathrm{forget}}$ 与在线反事实增益 `not_measured` |
| **A-15** | `DIAG-G`（`G16` 几何分布与增密损耗，15.645 s CPU） | Oxford `terminal_009657.pth`（644,947 面元）：解耦固定半径（R=0.60 m）下实测密度–曲率对数斜率仅 **0.304215**（r=0.1939），不足理论目标 `2/3`（`0.6667`）的一半，高曲率三分位 `Q3` 密度反跌（`80.46 vs Q2 85.77 /m^2`）且 `k=16` 下 `e_geom > 0.05 m` 达 `27.53%`；全生命周期累计 **1.54M** birth clamp、**20.54M** step clamp、**1.353M** opacity prune 及 `98.30%` merge size 拒收。D01 动态框视锥 `dyn_cone_ge3_hits` 极端各向异性率 `>4` 翻倍（`11.35% vs 5.93%`）、局部密度减半（`628.9 vs 1,221.8 /m^2`），且 `3.80%`（11,607）视场外面元停留在初始尺度与 `<0.1` 透明度（`87.62%`） | [DIAG-G 报告](../../docs/graduation/diag_g_report.md) · [复核](../../docs/graduation/diag_g_review.md) · [DEC-048](../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案) | D01 二维框视锥含前景背后静态墙面稀释；自适应增密/门控的在线 PSNR 与几何增益 `not_measured` |
| **A-16** | `DIAG-D`（`G15` 无语义残差与 CPU 耗时，144.25 s CPU） | 冻结 D02 84 帧（`42 ready + 42 ready_empty`）：发现 `/aft_mapped_to_init` 双分支 `<=25 ms` 锯齿（原始 `d2=16.79 mm` → 单分支 `4.77 mm`），去除后静态中位流残差降至 `0.7280 px`（稀疏）/ `0.8696 px`（密实），`Arm3`（零语义先验）将全局/动态帧内像素 AUROC 从原始 `0.6134 / 0.5998`（`Arm1a`）与 `0.6413 / 0.6542`（`Arm1b`）提升至 **0.6917 / 0.7167**（稀疏 `385,754 px`）及 **0.6980 / 0.7344**（Voronoi 全图 `6.37M px`），`w=11, it=2` 预设 CPU 总耗时达 **mean 18.31 / P95 19.20 ms/帧**（`<= 20 ms` 达标，稀疏 AUROC `0.6811`）；同时发现 `dt >= 60 ms` 跳帧旋转致静态 P95 拖尾，且 `Arm2b` 畸变光度 L1 于 FPR=5% 处召回最高（`19.86%`） | [DIAG-D 报告](../../docs/graduation/diag_d_report.md) · [复核](../../docs/graduation/diag_d_review.md) · [DEC-048](../decisions.md#dec-048-phase-1-纯-cpu-诊断包diag-bgd独立审查结案) | D02 仅含行人 YOLO 框代理（含静止行人且框内含墙面缝隙），未知非行人类别召回与在线 SLAM 画质收益仍 `not_measured` |
| **A-17** | `SCHED-B1`（`G14` 模块 B 纯 CPU 调度器与 5 臂轨迹消融，15.468 s CPU） | 独立实现 [utils/sched_budget.py](../../utils/sched_budget.py)（0 CUDA/ROS、最长函数 `82 <= 150`、`code_metrics` 0 核心改动）：① 6/6 单测通过（IS 估计方差 `-65.6%`: `0.06807 -> 0.02342`、非冲突梯度投影 `<g', g_h> >= 0`、`min_updates=7`）；② `legacy_b5` 与生产 `RepresentativeReplayPool` 位级一致（Oxford `216/32/72/112`、`32/32`；D01 `50/32/7/11`、`32/32`）；③ Oxford `9,657` 步：`A4` 将拒绝 `112->1`、离窗零回放 `52.31%->2.31%`（`211/216` 覆盖）、窗尾最少更新 `2->6`（`100% >=6`）、留出空间 `tail_gap` 中位 `452.0->263.5`（`A5`: `191.5`, `-57.6%`, `2,996 = 31.02%` 冲突投影）；④ D01 `4,462` 步：`A4/A5` 零回放 `22.00%->0.00%`（`50/50` 覆盖）、`ho_sp_tail` `135.0->36.5`（`A5`: `976 = 21.87%` 冲突投影）；⑤ 调度步开销 `mean 155.19 / P95 176.44 us` | [SCHED-B1 报告](../../docs/graduation/sched_b1_report.md) · [复核](../../docs/graduation/sched_b1_review.md) · [DEC-049](../decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案) | `surrogate_model` 中的 PSNR/$\hat\Delta_{\mathrm{forget}}$（含 `A5` `0.55x` 代理衰减因子）属离线校准代理；真实 2DGS GPU 渲染 PSNR 与在线 $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 仍为 `not_measured`，须待 `SCHED-B2` 实测 |
| **A-18** | `CRED-D1`（`G15` 模块 D 纯 CPU 时空可信度与 D02 基准，14.987 s CPU） | 独立实现 [utils/cred_dynamic.py](../../utils/cred_dynamic.py)（0 `torch`/CUDA/ROS、最长函数 `105 <= 150`、`code_metrics` 0 核心改动）：① 6/6 单测通过（$J_d$ FD 误差 `5.94e-5`、50k MC $\chi^2_{95}$ `fpr=0.0493`、§4.2 上界 `0.00072 <= 0.15879`）；② `C1` 锚定 `DIAG-D` `Arm3a`（稀疏 `0.6917 / 0.1251`、`<= 1.71e-5`）；③ `C2` 自适应 `dt_prev` + 角速率协方差将静态 $\chi^2_{95}$ 误报降 **`-36.44%`**（`0.1251->0.0795` 稀疏）/ **`-36.29%`**（`0.1679->0.1070` 密实），`uid=128` 跳过帧大旋转误报降 `-85.1%`（`0.8508->0.1270`），`Rec@FPR5` 近翻倍（`0.1068->0.2112`）；④ `C4` 融合光度互补与三态因果滤波达稀疏 `AUROC=0.7231 / Rec@FPR5=0.2771 (2.59x) / F1=0.3311`；⑤ `C5`（`OMP=1/OPENBLAS=1/cv2=1`）端到端 CPU **mean `14.01 ms / P95 15.44 ms`**（独审 `13.72 / 15.16 ms <= 20 ms` PASS），静止行人 `STATE_DYNAMIC` 仅 `0.00%–14.45%`，输出标量 $C_i$（`0.7534 vs 0.7055`） | [CRED-D1 报告](../../docs/graduation/cred_d1_report.md) · [复核](../../docs/graduation/cred_d1_review.md) · [DEC-050](../decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案) | D02 仅含行人 YOLO 代理框（含静止行人与框内墙面）；未知非行人类别 macro-F1 与在线 2DGS GPU 建图收益仍 `not_measured`（待 `CRED-D2` 与自采 Track B） |
| **A-19** | `DENS-G1`（`G16` 模块 G 纯 CPU 自适应增密与 5 臂 OXF/D01 基准，47.893 s CPU） | 独立实现 [utils/dens_adaptive.py](../../utils/dens_adaptive.py)（0 `torch`/CUDA/ROS、最长函数 `61 <= 150`、`code_metrics` 0 核心改动）：① [dens_g1_test.py](../../scripts/dens_g1_test.py) `6/6` 单测通过；② `G1` 与 `DIAG-G` 锚点 `0.0` 浮点对齐（Oxford `N=644,947`、`R=0.60 m` 斜率 `0.304215`、`k16 e>0.05m = 27.53%`；D01 `N=305,129`、`15.0 m` 视野外 `11,607`）；③ `G2` 曲率自适应尺度将 `k16 e>0.05m` 降至 **`0.00%`**（Oxford/D01），`r>=0.1499m` `61.79%->27.49%` / `4.91%->2.38%`，`Q3 e>0.05m` `3.635%->0.024%` / `0.357%->0.0061%`；④ 严格等总数 `G3/G5`（`644,947` / `305,129` 守恒）使 Oxford 曲率–密度斜率 `0.304215 -> 0.575782`（$r$: `0.1939->0.3670`）、有界目标 $E_{\mathrm{bound}}$ 降 **`-12.09%`**（`65.0486->57.1813`；D01 `-9.14%`、`7.9989->7.2676`）、`Q3` 中位几何误差降至 `0.00665 m` / `0.000792 m`；⑤ `G4` 滤除 `11,607/11,607`（`100%`）出视域点，在 D01 checkpoint 真实梯度触发上实现 **`dyn_cone_triggers 1,624->0`（`-100%`）** 并保留 `57,819/61,802`（`93.56%`）高置信静态触发（20k 审计：无向 PCA 保护 Oxford `650` / D01 `1,278` 弯曲边；对齐法向 `613` / `1,154`）；CPU `init_scales_2k` P95 `15.013 ms`、`fov_filter` `2.06 ms`、`gated_clone_split` `3.94 ms` | [DENS-G1 报告](../../docs/graduation/dens_g1_report.md) · [复核](../../docs/graduation/dens_g1_review.md) · [DEC-051](../decisions.md#dec-051-phase-2-round-3-模块-g-纯-cpu-自适应增密模块与基准dens-g1独立审查结案) | 几何误差与合并审计为基于独立 kNN / frozen checkpoint 的 CPU 代理指标；真实 GPU 在线 2DGS 建图几何误差（`-10%`）与遮挡后鬼影消除（`-30%`）仍 `not_measured`，`DENS-G2` 接线前须先完成 `dens_g1_checkpoint.md` §4 四项硬化 |

---

## Section B — 待验证方法假设、理论命题与查新边界（Category B: Hypotheses & Conditional Propositions）

算法主线：**先判断观测是否可靠（I / D）→ 决定有限训练时间用在哪里（II / B）→ 决定有限高斯面元用在哪里（III / G）→ 输出低动态污染、长期稳定的静态地图。**

### B.1 三个核心创新点与扩展方向（尚未实现/未通过验证）

| 模块 | 名称 | 核心机制假设 | 当前状态 |
|---|---|---|---|
| **模块 D（创新点 I）** | 多模态时空一致性的类别无关动态可信度估计 | FAST-LIVO2 位姿 + 2DGS/稀疏 LiDAR 深度计算静态光流预测 $\mathbf f_s$，构造自运动补偿残差 $\mathbf r=\mathbf f_o-\mathbf f_s$ + LiDAR 跨帧一致性 + 不确定性，三态维护（可信静态/待确认/运动异常）；语义检测仅作可选辅助先验，无先验时独立验证 | `DIAG-D` & `CRED-D1` **closed/measured**（纯 CPU 独立模块 `utils/cred_dynamic.py`、6/6 单测、`P95=15.44 ms <= 20 ms` 及 D02 5 臂零语义消融通过，[DEC-050](../decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案)）；未知类别自采测试与 GPU 在线接线 `CRED-D2` 待立项实测 |
| **模块 B（创新点 II）** | 可信度与遗忘感知的固定预算关键帧调度 | 维护新关键帧 + 滑窗 + 小规模历史回放池；按有效静态可信度 $C_i$、遗忘度 $F_i$、静态误差 $E_i$、新颖度 $N_i$、耗时 $T_i$ 分配预算 $S_i = \frac{C_i(\alpha F_i+\beta E_i+\gamma N_i)}{T_i+\varepsilon}$（须归一化）；可选历史梯度冲突保护 | `DIAG-B` & `SCHED-B1` **closed/measured**（纯 CPU 独立调度器 `utils/sched_budget.py`、6/6 单测与 5 臂轨迹消融通过，[DEC-049](../decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)）；GPU 在线接线 `SCHED-B2` 与真实 $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 仍待立项实测 |
| **模块 G（创新点 III）** | 静态可信度约束的自适应二维高斯增密 | LiDAR 局部协方差/曲率自适应初始尺度；静态概率 + 跨视角可见性 + 可靠残差门控增密/拆分/合并；未知动态延迟融合 | `DIAG-G` & `DENS-G1` **closed/measured**（[utils/dens_adaptive.py](../../utils/dens_adaptive.py) 纯 CPU 独立实现 + 6/6 单测 + Oxford/D01 5 臂守恒增密基准：曲率尺度 `k16 e>0.05m=0.00%`、等总数斜率 `0.3042->0.5758` 与 $E_{\mathrm{bound}}$ `-12.09%`/`-9.14%`、`dyn_cone_triggers` `-100%`；[DEC-051](../decisions.md#dec-051-phase-2-round-3-模块-g-纯-cpu-自适应增密模块与基准dens-g1独立审查结案)）；GPU 在线建图几何精度与鬼影消除仍 `not_measured`（待 `DENS-G2`） |
| **扩展 E1** | 动态遮挡释放后的背景恢复 | 维护遮挡历史、释放事件与重观测，优先修复可信欠建模静态背景，不在无证据区猜测纹理 | 可选扩展（非 I/II/III 前置） |
| **扩展 E2** | 动态体素反馈 FAST-LIVO2 前端 | 将带时间戳/置信度的动态体素用于前端观测降权或历史地图保守清理 | 可选扩展（仅实际改前端且对照 GT 轨迹后才可报 ATE/RPE） |

### B.2 有条件数学性质 vs 不可自动推导的系统结果

| 理论章节 | 条件假设下可证明的性质 | **不能自动证明**的系统结果（必须实测） |
|---|---|---|
| **§4.1 自运动补偿假设检验** | 高斯独立线性化噪声与正定协方差 $\Sigma_r$ 下，$D^2=\mathbf r^\top\Sigma_r^{-1}\mathbf r\sim\chi^2(2)$ 可控制单点静态误报率 $\alpha$；非零运动均值对应非中心卡方，检测力依赖归一化运动强度而非语义类别 | 零投影运动、缺失深度、强遮挡、位姿漂移、相关非高斯噪声下的系统级 F1、未知类别召回与静态误报下降 |
| **§4.2 软静态后验风险一致性** | 准确条件后验 $q(X)=\Pr(S=1\mid X)$ 下 $\mathbb{E}[S\ell]=\mathbb{E}[q\ell]$；估计误差界 $|\mathbb{E}[\hat q\ell]-\mathbb{E}[S\ell]|\le M\,\mathbb{E}|\hat q-q|$ | 概率未校准、停梯度/反传交互下的真实收敛效果与 PSNR 变化 |
| **§4.3 重要性采样方差最小化** | 固定目标与单帧梯度下，无偏估计量最小二阶矩采样 $p_i^*\propto w_i\|\nabla L_i\|$；分层成本约束最优分配 $n_i^*\propto w_i\sigma_i/\sqrt{c_i}$ | Adam 动量 + 动态变更 Gaussian 拓扑下的全局收敛证明；启发式 $S_i$ 的实际抗遗忘收益 |
| **§4.4 一阶历史梯度保护** | 若 $\langle g_h,g_n\rangle<0$，投影 $g'=g_n-\frac{\min(0,\langle g_n,g_h\rangle)}{\|g_h\|^2}g_h$ 满足历史损失一阶不增加 | 二阶项增长、额外梯度计算耗时对在线预算的净得失 |
| **§4.5 局部曲面误差与密度分配** | 切平面 Hessian 谱范数 $\|H_f\|\le\kappa$ 下局部误差界 $e_{\mathrm{geom}}\le \kappa r^2/2$；变分法得出理想圆盘密度 $n^*(x)\propto[W(x)\kappa(x)^2]^{1/3}$ 且上界不劣于均匀密度 | Alpha 合成、遮挡可见性、高频纹理与最终 NVS PSNR/SSIM/LPIPS 提升 |

### B.3 文献查新与独创性表述护栏

- **禁止表述**：不得将“使用历史回放”“依据曲率调整密度”“光流检测动态”等通用原理写成首次提出；`FAST-LIVO2 + GS` 组合、CPU/GPU 解耦、LiDAR 初始化或常规动态掩膜本身不足以单独构成强创新论点。
- **对比核查清单**：投稿/定稿前须逐篇核查 [GS-LIVM (ICCV 2025)](https://openaccess.thecvf.com/content/ICCV2025/html/Xie_GS-LIVM_Real-Time_Photo-Realistic_LiDAR-Inertial-Visual_Mapping_with_Gaussian_Splatting_ICCV_2025_paper.html)、[GS-LIVO](https://arxiv.org/abs/2501.08672)、[WildGS-SLAM (CVPR 2025)](https://openaccess.thecvf.com/content/CVPR2025/html/Zheng_WildGS-SLAM_Monocular_Gaussian_Splatting_SLAM_in_Dynamic_Environments_CVPR_2025_paper.html)、Gaussian-LIC 与 [2DGS (SIGGRAPH 2024)](https://arxiv.org/abs/2403.17888)。
- **差异化落脚点**：非重复扫描 LiDAR 的稀疏观测、类无关运动可信度、长期地图遗忘与 6 GB 有限在线预算下的协同新机制。

---

## Section C — 建议研究目标与领先性表述边界（Category C: Proposed Targets & Claim Templates）

> **状态**：除用户已批准并登记在 [decisions.md](../decisions.md)（如 DEC-005 G4/G9、DEC-006 G9/G13、DEC-014 主口径 22 dB）的条款外，下述 2026-11-22 讨论目标（`§5` 四维三级表）均为**待冻结候选目标**，须在 Phase 3 正式评测前锁定，禁止看测试结果反选场景或阈值。

1. **五项原开题口径修订**：① 拆分“30 FPS”为状态/采集/迭代/预览/首次可用延迟五口径；② `30 iter/s` 不等于 20–30 Hz 逐帧独立收敛；③ PSNR 依赖场景/分辨率/留出集/曝光/时长，禁止跨论文直接横比 30 dB；④ SSIM 非几何误差，几何用深度误差/F1/Chamfer/Accuracy/Completeness；⑤ 无前端改动不宣称 ATE<5 cm 收益。
2. **四维三级候选目标摘要**（固定硬件协议：RTX 3060 Laptop 6 GB, 320×240, ROS 1× ~20 Hz）：
   - **A. 在线效率**：优化吞吐中位数 $\ge 20$（冲刺 $\ge 24$）`iter/s`；P10 $\ge 15$（冲刺 $\ge 20$）；整卡峰值 $\le 3$（冲刺 $\le 2.5$）GB；连续运行 $\ge 5$ min 无积压（冲刺 $\ge 10$ min）；预定 KF 完成率 $\ge 99\%$（冲刺 $\ge 99.9\%$）；固定阈值收敛耗时降 $\ge 20\%$（冲刺 $\ge 30\%$）；另测入队/首更/检测延迟 P50/P90/P99 与丢弃率。
   - **B. 动态泛化**：已知运动行人 F1 $\ge 0.75$（冲刺 $\ge 0.80$）；未见类别 macro-F1 $\ge 0.60$（冲刺 $\ge 0.70$）；相对最强类无关基线未见类别 F1 增 $\ge +0.08$（冲刺 $\ge +0.12$）；静止行人误报像素降 $\ge 30\%$（冲刺 $\ge 50\%$）；检测耗时 P95 $\le 20$ ms/帧（冲刺 $\le 12$ ms）。
   - **C. 静态质量与抗遗忘**：同协议相对当前系统留出静态 PSNR **+1.0 dB**（冲刺 +1.5–2.0）、SSIM $\ge +0.015$、LPIPS $\ge -0.02$；历史离窗退化 $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}} \le 1.5\text{ dB}$（冲刺 $\le 1.0\text{ dB}$）；同高斯数几何误差降 $\ge 10\%$；遮挡后鬼影降 $\ge 30\%$。**在线主结果严禁回放结束后追加训练。**
   - **D. 前端反馈（可选）**：仅实际接入前端且对照真值轨迹时报告动态 ATE/RPE 改善 $\ge 10\%$ 且静态 ATE 恶化 $\le 3\%$。
3. **三类合理领先性表述模板（仅当真实统计证据齐备时启用）**：
   - ① 受限协议下同输入可比强基线上的在线静态质量领先；
   - ② 质量–效率 Pareto 优势（明确多目标折中，非全面第一）；
   - ③ 特定困难条件领先（未见动态类别、抗遗忘、稀疏 LiDAR、6 GB 低资源）。
