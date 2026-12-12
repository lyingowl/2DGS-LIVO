# 基于外部基线实测校准的最终实验目标方案（**`FROZEN — DEC-063`（2026-12-10 UTC 用户批准冻结，路径 A 已启动）**）

- **文档状态**：**`FROZEN — DEC-063`（2026-12-10 UTC 用户批准正式生效）**。正式替代 [`DEC-014`](../../research/decisions.md#dec-014-批准oxf-hole与六条主口径) 的跨场景单一 `22.0 dB` 硬门，并保留其核心公正条款；历史实验数值、既定审查裁定与 `DEC-062` 勘误边界维持不变，未篡改任何核心 SLAM 源码或外部对比仓。
- **依据外部基线报告**：[`stage3_batch2_master_comparison_20261210.md`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_master_comparison_20261210.md)（`28` 行 CSV 总表 [`stage3_batch2_master_comparison_20261210.csv`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_master_comparison_20261210.csv)）、独立纯 CPU 核验 [`stage3_batch2_verification_20261210.md`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_verification_20261210.md) 及冻结协议 [`comparison_protocol_v1_frozen.md`](file:///home/zcyf/Project/external_baselines/reports/comparison_protocol_v1_frozen.md)。
- **关联登记与路径 A 落地**：[`DEC-063`](../../research/decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) · [`oxf_geom_r1_landing.md`](../arch/oxf_geom_r1_landing.md) · [`oxf_geom_r1_prereg.md`](oxf_geom_r1_prereg.md) · [audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md) · [next_round_upgrade_proposal_draft.md](next_round_upgrade_proposal_draft.md) · [metrics_protocol.md](../metrics_protocol.md) · [claim_ledger.md](../../research/claims/claim_ledger.md)。
- **目标分级用语约定**：本文采用 **“拟设最低实验目标（Candidate Minimum）”** 与 **“冲刺目标（Stretch）”** 表述研究验收目标，严格区分“已证实基线事实”“Phase 0 前置配对门禁”与“试飞依赖的暂定目标”；Track B 未知类别在未安排实采前严格保持 **`conditional / not_measured`**，不得宣称已实测未知类别泛化。

---

## 一、待批核心决策与相对 `DEC-014` 的拟议修订

1. **为什么需要修订 `DEC-014` 的跨场景单一 `22.0 dB` 硬门？**
   - 在完全相同的资源受限约束下（`100.00 W`、`210–1455 MHz` 锁频、`MPS 6144 MiB`、低分辨率在线回放与零泄漏留出切分），外部最相关竞品 `GS-LIVM` 实测仅取得：Oxford `360 s` `official_v320 in23 = 16.07–16.12 dB`（同域 `raw_virtual in23 = 19.40–20.13 dB`）、M3DGR `Dynamic02` `30 s` `16.42 ± 1.02 dB`（伴随 `5.53 ± 5.88 m` 严重漂移）、M2DGR `walk_01`（被迫降速至 `0.25x`）`13.58 ± 0.32 dB`、`street_01`（`0.5x` 且 4 次运行中 2 次崩）`12.93 ± 0.49 dB`、`UrbanNav-Medium-1` `8.03 dB`。`GS-LIVO` 则在 `D02` 30 s 收尾析构崩（`rc=139`）且在 `street_01` 运行中 `SIGFPE` 崩溃（`rc=1`）。
   - 同时主仓 `DEC-062` 与纯 CPU 拆解（[next_round_upgrade_proposal_draft.md](next_round_upgrade_proposal_draft.md)）已证实，Oxford 官方 `~17.5 dB` 与 `D02` `~17 dB` 主因分别是官方处理图全局 ISP 色域偏置（两套真值彼此仅 `18.03 dB`）与 `320×240` 降采样 + 未遮罩动态行人真实占用（`35%–37%` SSE）。因此跨场景/跨域套用单一 `22.0 dB` 线脱离物理与同协议基准：`DEC-063` 正式冻结本方案的协议框架、7 类对比对齐锁、`G0-1..G0-8` 阻塞门与 6.1 表核心拟设最低/冲刺基准门槛（其中跨系统正式优胜判定须在完成对应 Phase 0 配对审计后方得生效），而 6.2 表扩展项维持“暂定/试飞依赖”状态，待试飞过关后另行冻结。
2. **拟议 `DEC-063` 保留的 `DEC-014` / `claim_ledger.md` 铁律（不变）**：
   - 全图 `PSNR / SSIM / LPIPS` 逐帧均值并报中位数；`Oxford` 保留**未校正 `official_v320 in23` 为主口径**，`out105` 单列泛化、`all128` 仅汇总参考（禁止消耗 `in23` 作校准）；动态数据集人物框外仅作辅助诊断列，不作主通过门；
   - 严禁在 `1.0x` 在线回放结束后追加任何离线训练或精修迭代；保留所有失败与超时运行分母；`3` 种子均值 + 标准差（`ddof=1`）汇报；
   - 新引入的独立视角/域拆解（`raw_virtual`、`outside_box`）严格标记为 **诊断口径**。

---

## 二、外部基线实测全景与协议对齐锁（Comparison Locks）

> 数据直引自 [`stage3_batch2_master_comparison_20261210.md`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_master_comparison_20261210.md) 与 [`stage3_batch2_master_comparison_20261210.csv`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_master_comparison_20261210.csv)。**下表中跨速率、跨时长、跨功耗、单种子（`n=1`）与未渲染项严禁直接用于“全面领先”排序。**

### 2.1 外部与主仓已有实测基线总览

| 数据集 / 切片 | 系统与批次 | 样本数 / 速率 / 功耗 | Col A 无杆臂 ATE (m) | Col B 杆臂+对称 `dt` ATE (m) | 留出渲染 PSNR (dB) / 口径 | TLS Chamfer / F1@0.10 | 显存 Client / Card (MiB) | 状态与核心限制 |
|---|---|---|---:|---:|---|---:|---|---|
| **Oxford `keble_04` (360 s)** | `GS-LIVM Option A` (`oxf360c`) | `n=1` / `1.0x` 建图+离线快照 | `0.04580` | — | `off in23=16.1158 \| all=16.4624`；`raw in23=20.1259 \| all=19.0666` | `0.6910 m / 0.4229` | train `5106 / 5828` | 非独占 GPU（外加 `1615 MiB`）；废弃 `+2.7 px` 鱼眼映射；近似位姿离线快照 |
| **Oxford `keble_04` (360 s)** | `GS-LIVM Option B` (`oxf360d`) | `n=1` / `1.0x` 独占 `100 W` | `0.04612` | — | `off in23=16.0706 \| all=16.4151`；`raw in23=19.4038 \| all=18.5927` | **`NOT MEASURED`** | train `4980 / 5623` | 已修 `pinhole320` 映射（PSNR 无提升）；未导几何深度故缺 TLS |
| **Oxford `keble_04` (360 s)** | `Ours` (`SEED-OXF-R1`, `B0 / BDG`) | `n=3` / `1.0x` `100 W` | `0.03663` | — | `off B0 16.9679\|17.4667` / `BDG 16.8546\|17.2883`；`raw B0 21.1630\|21.0800` | `B0 0.4698 / 0.4389`；`BDG 0.5092 / 0.3381` | `2072–2272` (`PID_VRAM`) | `BDG` `Δ_forget 1.6015` 弱于 `B0 1.5442`；缺因果深度 + `7000 > 5547` 法向未触发 |
| **M3DGR `Dynamic02` (30 s)** | `F_zero` / `FAST-LIVO2` / `FAST-LIO2` | `n=3` lockstep / `n=1` CPU | `0.12790` / `0.13642` / `0.12936` | `0.00591` / `0.01546` / `0.00695` | 深度先验 `not_measured` / 里程计 `N/A` | — | `273 / 854` (`F_zero`) | 锁定 D01 杆臂；`F_zero` 在 `3` 种子间完全确定性重复 |
| **M3DGR `Dynamic02` (30 s)** | `GS-LIVM` (`d02_allow_s2..s4`) | `n=3` / `1.0x` `100 W` | `5.53241 ± 5.88499` | `5.47480 ± 5.83087` | `native (n=38)`: `16.4165 ± 1.0177` | — | `466.7 / 1102.7` | 严重种子间漂移（`0.571 / 3.991 / 12.035 m`）；原生位姿渲染 |
| **M3DGR `Dynamic02` (30 s)** | `GS-LIVO` (`gslivo_d02_allow_s1`) | `n=1` / `1.0x` `100 W` | `0.12650` | `0.00554` | `not_measured`（存 `36` splats） | — | `134 / 681` | 跑满 `30 s` 后析构 `SIGSEGV (rc=139)` |
| **M3DGR `Dynamic02` (140 s 参考)** | `Ours` (`BACKEND-ZERO-R1`, `F_zero+B0/BDG`) | `n=3` / `1.0x` **`170 W` 桌面** | `0.16189` | `0.00596` (`sym +0.110s`) | `fixed40`: `16.9886 / 16.8421`；框外 `18.5053 / 18.3757` | — | `PID: B0 1151 / BDG 1127`（`Card: None`） | **`170 W` 非 `100 W`**；`SEED-D02-R1` (`100 W, F0`) 为 `16.853 / 16.573 dB` |
| **M2DGR `walk_01` (30 s)** | `FAST-LIVO2` / `F_zero` / `Ours_2DGS` | `n=1` / `n=3` / `n=1` (两阶段) | `0.02941` / `0.02949` / `0.02697` | `0.02248` / `0.02252` / `0.02193` | `Ours_2DGS`: **`not_measured`**（待渲染） | — | `Ours`: **`6116 / 6695`** (`5.97 / 6.54 GiB`) | `Ours` 两阶段运行且贴近 `6144 MiB` MPS 上限，独立渲染器尚未运行 |
| **M2DGR `walk_01` (30 s)** | `GS-LIVM` (`m2w_allow_s5..s7`) | `n=3` / **`0.25x`** | `0.81080 ± 0.08436` | `0.78980 ± 0.09084` | `com 13.5819 ± 0.3186` / `nat 13.6420 ± 0.2330` | — | `3455.3 / 3932.3` | 含 `14` 帧 `11.97 m` 初始跳变（去跳约 `0.039–0.040 m`）；`1.0x` 失败 |
| **M2DGR `street_01` (30 s)** | `FAST-LIVO2` / `F_zero` / `Ours_2DGS` | `n=1` / `n=3` / `n=1` (两阶段) | `0.04921` / `0.04914` / `0.04677` | `0.02257` / `0.02254` / `0.02250` | `Ours_2DGS`: **`not_measured`**（待渲染） | — | `Ours`: **`6026 / 6620`** (`5.88 / 6.46 GiB`) | `GS-LIVO` VIO `SIGFPE (rc=1)` 于 `136` 位姿中断；`Ours` 两阶段且客户端 `~5.88 GiB` |
| **M2DGR `street_01` (30 s)** | `GS-LIVM` (`m2street_allow_s2,s4`) | `n=2/4` 完成 / **`0.5x`** | `0.05331 ± 0.00058` | `0.03089 ± 0.00050` | `native`: `12.9317 ± 0.4856` | — | `2839.0 / 1850.5` | `0.5x` `4` 次尝试崩 `2` 次（栅格化 `SIGABRT`）；`1.0x` 失败 |
| **M2DGR `door_01` (30 s)** | `FAST-LIVO2` / `GS-LIVM (0.25x)` | `n=1` / `n=1` | `0.24912` / `0.52124` | `0.01548` / `0.37539` (`l_z` 过拟合) | `GS-LIVM nat`: `12.3704`；共同渲染 `N/A` | — | `GS-LIVM 912 / 1421` | GT 四元数全零（`RPE=N/A`）；仅作定位/退化参考 |
| **UrbanNav-Medium-1 (30 s)** | 4 系统冒烟 (`1 Hz` GT) | `n=1` (`<=0.5s` 插值) | `20 ms` NN `0–5.2%` | `FAST-LIO2 0.0823` / `GS-LIVM 0.0902` / `FAST-LIVO2 0.1563` | `GS-LIVM nat (36/40)`: `8.0345` | — | `GS-LIVM 1090 / 1644` | 需 CPU 校准外参 `z=-0.2 m`；仅 `1 Hz` GT，协议限定仅作 30 s 冒烟 |

### 2.2 必须锁定的七类协议不可比项（Comparison Locks）

| 对比维度 | 当前存在的不配对 / 错位 | 正式目标表中的强制约束 |
|---|---|---|
| **D02 `Ours` vs `GS-LIVM`** | `Ours` 为 `140 s` 且 `BACKEND-ZERO-R1` 跑在 `170 W`；`GS-LIVM` 为 `30 s 100 W` 原生位姿渲染 | 将内部 `140 s (100 W 重测)` 与跨系统 **`30 s 100 W` 同帧共同位姿** 严格拆分为两张对照 |
| **M2DGR `Ours` vs `GS-LIVM`** | `Ours` 尚无渲染且为两阶段；`GS-LIVM` 为 `0.25x/0.5x` 且含崩溃 | 必须使用完全相同的 `fixed40` 身份与 `T_gt_cam` 共同位姿；降速 `0.25x/0.5x` 仅可单列为诊断参考；`1.0x` 稳定性以**全部尝试作分母**报告完成率 |
| **Oxford `Ours` vs `GS-LIVM`** | `Ours (n=3)` 在线渲染 vs `GS-LIVM (n=1)` patched 离线快照+近似位姿+前处理差异 | 核实位姿链、内参、域一致参考图与重跑 `n=3`；保留 `patched 离线快照` 标签（虽非额外优化，但不能直接等同全在线部署） |
| **Oxford 360 s TLS** | `0.691 m / 0.423` 来自有映射缺陷与非独占 GPU 的 `Option A`，`Option B` 缺失 TLS | 须开启 `GSLIVM_EXPORT_GEOMETRY=1` 补齐 `Option B` TLS（同一 ROI、反投影与体素参数），否则保留 `Option A` 为非配对历史参考 |
| **SSIM / LPIPS 横比** | Oxford `all128` vs `raw_virtual all127` 帧集不同；`GS-LIVM` D02 用原生位姿 | 仅允许在完全配对的**同图像、同掩膜、同位姿与同指标实现**上比较；不得在存在缺失数据时宣称“全数据集全面更优” |
| **定位 ATE / RPE** | `n=1` vs `n=3`、单次拟合杆臂/时移（如 `door_01` `l_z=37.1 m` 过拟合）、缺覆盖率 | 同时报 Col A & Col B 与 1 s / 2 s RPE 及关联覆盖率；冻结共享或跨序列标定策略；`n=1` 对照仅作描述性参考 |
| **CPU 线程环境** | 冻结协议规定 `OMP_NUM_THREADS=1`，但 `run_fzero_m2dgr_smoke.sh` 与 `GS-LIVM` 硬编码 `4` 线程 | 在 Phase 0 审计实际线程数，统一改为 `1` 线程或通过正式协议修订重跑受影响性能对照 |

---

## 三、论文主张层级划分（Claim Hierarchy）

| 层级 | 主张范围 | 严格边界与失败降级策略 |
|---|---|---|
| **Tier 1：核心主主张** | **受限算力（`100 W / 210–1455 MHz / 6144 MiB`）下同协议在线建图的质量–效率 Pareto 优势** + **Oxford 360 s 表面几何改善** + **可控抗遗忘与静态安全保底** | **核心前提**：升级版 `BDG_v2` 必须先在同一协议下真正反超内部基线 `Ours B0`（纠正当前 Oxford `-0.178 dB` / `TLS +3.9 cm` 与 `leave_PSNR -1.06..-1.36 dB`），并在同配对 30 s/360 s 切片上超越 `GS-LIVM`。 |
| **Tier 2：条件/可选扩展主张** | ① **Track B 未见动态类别泛化**（`claim_ledger.md` Section C）；② **双向后端→前端闭环增益**（以 `Dynamic03` 为主战场、`D01/D02/Oxford` 作零退化护栏） | **不暗渡陈仓规则**：① 若最终未采集自采 Track B 多类别序列，则 Track B 严格保留 `not_measured`，**论文全文收缩“已实测未知类别泛化”表述**；② `D03` 反向闭环明确设三种可接受结果：**显著改善 / 无定论 / 无实际意义改善**——**若实测为“无定论”或“无实际意义改善”，则严禁宣称“地图已改善前端定位精度”，必须相应收缩为“已界定反哺有限/零退化护栏”边界**。 |
| **Tier 3：仅作诊断分解** | Oxford `raw_virtual` 同域分解、D02 框外静态 `outside_box`、降速 `0.25x/0.5x` 外部基线画质、`in23`-CCM 分解 | 明确标注 `[Diagnostic Only]`，绝不替换主表通过门槛。 |
| **Tier 4：阻断/不兼容对照** | `GS-LIVO`（运行崩溃）、`Gaussian-LIC`（TensorRT/硬编码阻断）、`R3LIVE`（未就绪）、`WildGS-SLAM`（无 LiDAR-惯性紧耦合） | 如实记录工程就绪状态与失败退出码/日志（例如 `D02 rc=139`、`street_01 rc=1`），不计入渲染平均分母，也不填 `0`。 |

---

## 四、Phase 0 配对就绪前置门禁表（Blocking Prerequisites）

> **执行原则**：按相关主张分别阻塞（缺失配对统一标记为 `NOT MEASURED`），不必等待全部可选数据集完成才启动首要 `P1` 消融。

| 门禁编号 | 前置检查与动作 | 证据产物与通过条件 | 阻塞影响的范围 | 当前状态 |
|---|---|---|---|---|
| **G0-1** | **证据清单与 CPU 线程一致性审计** | 冻结代码/补丁哈希、数据集切片哈希、seed 列表与线程数（排查并统一 `OMP=1` vs `F_zero`/`GS-LIVM` 硬编码 `4` 线程） | 全跨系统主表 | `pending` |
| **G0-2** | **零泄漏与因果时序核验** | 验证 held-out/未分类图像在入口零进入跟踪/着色/优化/标定；显式标注 Oxford 因果深度采用 `cloud_ts <= cam_ts` 源时间因果而非原包到达序 | 全 NVS 主表与 Oxford 深度线 | `pending` |
| **G0-3** | **M2DGR 独立渲染与显存/`1.0x` 诊断** | 零改主仓写出 `external_baselines` 独立渲染脚本；查明 `Ours_2DGS` 客户端/整卡 `6,026–6,116 / 6,620–6,695 MiB`（`5.88–5.97 / 6.46–6.54 GiB`）占用根因并做不间断 `1.0x` 单臂试飞 | M2DGR 正式建图主表 | `pending` |
| **G0-4** | **`D02` 同协议配对与 `100 W` 重标定** | 同 `100 W / 1455 MHz` 跑通 `D02 30 s` 共同位姿对照，并在 **`100 W`** 下重测 `F_zero+B0/BDG` `140 s` 对照 | D02 跨系统表 & `140 s` 门槛 | `pending` |
| **G0-5** | **Oxford 官方口径保护与 `Option B` TLS** | 锁定未校正 `official_v320 in23` 主口径；修正或独立验证 `GS-LIVM` 位姿链；补跑 `Option B` `360 s` TLS（或明确保留 `Option A` 作非配对参考） | Oxford 跨系统画质与几何优胜宣称 | `pending` |
| **G0-6** | **定位外参、杆臂与覆盖率策略冻结** | 统一冻结杆臂策略（禁单次无约束自拟合）；规定 Col A/B + RPE 1s/2s + 覆盖率必报；保持 `UrbanNav` 为 30 s 冒烟 | 所有 ATE/RPE 主表 | `pending` |
| **G0-7** | **多种子统计与失败处理规则锁定** | 明确 `mean ± SD (ddof=1)`、逐种子差、确定性重复轨迹不可充当 `3` 个独立场景样本、外部基线以全部尝试分母统计 | 全部多种子比较 | `pending` |
| **G0-8** | **`DEC-062` 代码缺陷前置清零** | **后端**：Oxford 因果深度 vs 提前法向**单因子独立消融**；**前端**：先修 `causal_2dgs_server.py` 裁剪死锁/`normals=0`/`ERRATA-R2-1` 并补 `D03`/`Oxford R2_z1_fix` 对照 | `BDG_v2` 几何宣称 & `D03` 反向闭环 | `pending` |

---

## 五、冻结共享实验协议概要（正式评测必遵）

- **硬件与电源口径**：独占 GPU 0（`nvidia-smi --query-compute-apps` 清空），功耗上限 **`100.00 W`**，GPU 核心锁频区间 **`210–1455 MHz`**（探针实测通过），`MPS 6144 MiB` 客户端限额；**三列并报显存**：`MPS 客户端`、`MPS 服务端`、`整卡 1 Hz 采样峰值`（明示瞬时峰值采样局限）。
- **时间与在线约束**：主结果采用 **不间断 `1.0x` ROS 因果输入**，回放结束后**严格禁止任何离线追加迭代**；两阶段 lockstep 回放须明确标注其调度假设，不能等同全在线并发实测。
- **渲染与几何口径**：主表采用共同 GT 相机位姿（`T_gt_cam`），原生里程计位姿单列自洽性诊断；主仓 `utils.rgb_metrics` / `ssim` / 本地 `lpipsPyTorch (vgg)`；Oxford `360 s` TLS 沿用 25 m ROI、`2 cm` 体素下采样、expected depth（`alpha >= 0.5, 0.3–60 m`）反投影表面口径。
- **定位口径**：**Col A**（固定尺度 SE(3) Umeyama 对齐，无杆臂、`dt = 0`、`max_dt = 0.02 s`）与 **Col B**（固定/冻结杆臂 + 对称 `dt ∈ [-0.30, +0.30] s` 扫描，另附 `dt=0` 加杆臂值与最优 `dt`），均报告 `ATE RMSE`、`1 s / 2 s RPE` 及匹配覆盖率。

---

## 六、拟设最终实验目标总表（Target Tables）

### 6.1 核心候选目标表（`320×240`、`100.00 W / 210–1455 MHz`、`MPS 6144 MiB`、`1.0x`、`n=3` 均值）

| 维度 | 数据集 / 切片 | 指标与口径定位 | 已有参考基线（已核实） | 拟设最低目标 (Candidate Min) | 冲刺目标 (Stretch) | 配对比较与通过准则 | 协议与生效前提 |
|---|---|---|---|---|---|---|---|
| **渲染质量** | Oxford `keble_04` (`360 s`) | `official_v320 in23` **【主口径】**（`out105` 单列，`all128` 参考） | `Ours B0 16.968` / `BDG 16.855`；`GS-LIVM 16.071–16.116` | **`>= 17.5 dB`** | **`>= 18.0 dB`** | `3` 种子 `BDG_v2` 均超配对 `B0`（`>= +0.5 dB`）且超配对 `GS-LIVM`（`>= +1.3 dB`） | `G0-2, G0-5`；未校准官方图 |
| **渲染诊断** | Oxford `keble_04` (`360 s`) | `raw_virtual in23 \| all127` **【仅诊断】** | `Ours B0 21.163 \| 21.080`；`GS-LIVM 19.404 \| 18.593` | `>= 21.8 \| 21.5 dB` *(参考)* | `>= 22.5 \| 22.0 dB` | 不作主通过门；须注明缺 1 帧及 `1.0–1.5 px` 错位 | 见 `DEC-062` E3 |
| **渲染质量** | M3DGR `Dynamic02` (`140 s`, 内部) | `fixed40 PSNR` **【主口径】**（`outside_box` 辅助） | `SEED-D02 B0 16.853` (`100 W`)；`170 W F_zero+B0 16.989` | **`>= 17.5 dB`**（框外 `>= 19.0`） | **`>= 18.0 dB`**（框外 `>= 19.5`） | **`100 W` 重测下** `BDG_v2` 在静态帧及框外反超 `B0`，全图明显清除行人鬼影 | `G0-4`（先重测 `100 W` 基线） |
| **渲染质量** | M3DGR `Dynamic02` (`30 s`, 跨系统) | 同帧共同位姿 `fixed40 PSNR` **【跨系统主口径】** | `GS-LIVM nat 16.417 ± 1.018`（伴 `5.53 m` 漂移） | `3/3` 配对显著优于 `GS-LIVM`（`>= +1.0 dB`） | 优于配对 `GS-LIVM >= +1.5 dB` | 同一 30 s 切片、同 `T_gt_cam`、同 `100 W` 下对比 | `G0-4` |
| **渲染质量** | 全核心数据集 | `SSIM` / `LPIPS-VGG` **【配对辅助主指标】** | Oxford `all128 B0 0.6346 / 0.5053`；D02 `170 W 0.5800 / 0.5209` | 相对 `B0`：`SSIM >= +0.015`, `LPIPS <= -0.02` | `SSIM >= +0.025`, `LPIPS <= -0.04` | **仅允许完全配对的同帧同掩膜同位姿对比**；同切片优于 `GS-LIVM` | `G0-1..G0-5` |
| **表面几何** | Oxford `keble_04` (`360 s TLS`) | 表面 `Chamfer mean` / `F1@0.10` **【主口径】** | `Ours B0 0.4698 m / 0.4389`；`GS-LIVM Opt-A 0.6910 / 0.4229` | **`Chamfer <= 0.44 m`**（`-6.3%` vs `B0`）, **`F1 >= 0.46`** | **`Chamfer <= 0.4228 m`**（严格对齐 Sec C `-10.0%` vs `0.4698`）, **`F1 >= 0.50`** | `N_BDG <= N_B0`（等高斯数），扭转当前 `0.5092 m` 退步并超越 `B0` 与配对 `GS-LIVM` | `G0-5, G0-8`（需单因子深度/法向消融 + `Opt-B` TLS） |
| **抗遗忘** | Oxford `360 s` / D02 `140 s` | `Δ_forget`, `leave_PSNR`, `zero_replay` **【Track C】** | Oxf `BDG 1.602 dB (leave -1.356)`; D02 `170 W -0.140 dB (leave -1.061)` | Oxf `Δ <= 1.2 dB`；D02 `<= 0.3 dB`；`zero_replay <= 5% / <= 1%` | Oxf `<= 0.8 dB`；D02 `<= 0.1 dB` | **强制护栏**：`leave_PSNR_BDG >= leave_PSNR_B0 - 0.3 dB`；并报中位数、P90、严重退化尾部比例与有效重放次数的实际分布 | `G0-4, G0-8` |
| **定位精度** | Oxford / D02 (`30 s` & `140 s`) | Col A / Col B (`ATE RMSE`, `1s/2s RPE`, 覆盖率) | D02 30 s `F_zero Col B 0.59 cm` vs `FAST-LIVO2 1.55 cm`；Oxf `Col A 3.66 cm` | 静态退化 `<= +3%` vs 配对 `FAST-LIVO2`；动态无崩漂；D02 30 s 与 140 s **分表独立配对**保持稳健 | 动态相对 `FAST-LIVO2` 同切片 `-55%` 以上 | 禁用 `n=1` vs `n=3` 显著性排名；固定杆臂并同时报 `dt=0` 加杆臂 | `G0-6, G0-7` |
| **效率与稳定** | Oxford `360 s` / D02 `140 s` | 完成率、优化 `iter/s`、`CRED P95`、显存三列、队列延迟 | Oxf `BDG` 360 s 区间平均更新率 `14.24 iter/s`、`PID 2072–2272 MiB`（`2.02–2.22 GiB`）、`P95 15.07 ms` | `3/3` 完成 `0` 崩 `0` OOM；Oxf 步频中位 `>= 18` / P10 `>= 15`；D02 中位 `>= 22` / P10 `>= 18`；`CRED P95 <= 15 ms`；**`PID <= 3.0 GiB`** | Oxf `>= 20 / 18`；D02 `>= 24 / 20`；**整卡峰值 `<= 3.0 GB`**（对齐 Sec C）；`P95 <= 12 ms` | 须实测入队到首更延迟 P50/P90/P99 与队列丢弃率；`1.0x` 不间断跑满时域无积压（区间均值与步级中位数分列，不混同） | `G0-3, G0-4` |

### 6.2 暂定 / 试飞依赖目标表（Provisional, Pilot-Dependent — 未过 Phase 0 前记 `NOT MEASURED`）

| 扩展方向 | 序列 / 条件 | 暂定目标（仅讨论基线，试飞后方得冻结） | 前置解锁门禁 |
|---|---|---|---|
| **M2DGR 外部配对** | `walk_01`, `street_01` (`30 s allowlist`, `1.0x`) | 共同位姿 `fixed40`: `walk_01 >= 15.5 dB`（冲刺 `>= 16.5`, vs `GS-LIVM 0.25x 13.58`）、`street_01 >= 15.0 dB`（冲刺 `>= 16.0`, vs `GS-LIVM 0.5x 12.93`）；`3/3` 完成 `0` 崩；定位相对配对 `FAST-LIVO2 <= +3%` | `G0-3`（先完成独立零改动渲染、客户端 `5.88–5.97 GiB` [整卡 `6.46–6.54 GiB`] 显存根因排查及压降至 `<= 3.5 GiB` 可行性试飞，与不间断 `1.0x` 验证）；`street_01` 若扩至全段须另立协议修订 |
| **`640×480` 升级线** | `D02`（冻结同 `F_zero` 轨迹）及可选 `Oxford` | `D02 fixed40 >= 18.5 dB`（冲刺 `>= 19.5`）、框外 `>= 20.0 dB`；保持不间断 `1.0x` 无积压 | `P3` 资源试飞：`PID_VRAM <= 5,400 MiB`、`exceeds_4608_diag=False`、队列零持续积压（详见 [next_round_upgrade_proposal_draft.md](next_round_upgrade_proposal_draft.md)） |
| **前端双向反馈** | `Dynamic03` 主战场（`D01/D02/Oxford` 护栏） | 定义最小有意义效应（暂定 `>= 0.5 cm` 或 preset %）及三态裁定：**改善 / 无定论 / 无实际意义改善** | `G0-8`（先修 `causal_2dgs_server.py` 裁剪/法向/UB + 补 `D03`/`Oxf R2_z1_fix` 对照 + 过 Stage R-A `c_α >= 10%`） |
| **Track B 动态泛化** | 自采多类别动态序列（`TB-S1..S6`） | 沿用 `claim_ledger.md` Sec C：已知行人 `F1 >= 0.75`、未见类别 `macro-F1 >= 0.60`（相对最强类无关基线 `>= +0.08`）、静止误报降 `>= 30%`、`P95 <= 20 ms` | 执行 [track_b_capture_protocol.md](track_b_capture_protocol.md)；**若不采该数据，则正式标 `not_measured` 并相应收缩论文主张** |

---

## 七、消融矩阵、护栏与统计汇报规范

1. **必须先做的因果解耦消融**：
   - **Oxford 单因子消融**：`B0` vs `B0+depth` vs `BDG_base` vs `BDG+causal_depth` vs `BDG+normal@2500` vs `BDG+depth+normal`（先确认 `normal_loss` 在 `normal_from_iter=2500` 及静态帧下真实非零且对齐 `causal_replay` 时序）。
   - **B / G 静态参数消融**（基于 `next_round_upgrade_proposal_draft.md` `P2`）：每帧 `compute_ego_warp_photo_l1` 哨兵滞回门控、`sched_b2_anchor_slots`（`24 -> 12`）与 `e_tol_m / split_grad_ratio` 分步消融。
   - **$2^3$ 全因子矩阵**：当上述组件定型后，在冻结序列与同时间预算下补全 `Baseline / D / B / G / D+B / D+G / B+G / Full`（`n=3`）。
2. **统计汇总纪律**：
   - 统一报告 `mean ± SD (ddof=1)`、每个独立种子原始值与配对差（`BDG − B0` / `Ours − GS-LIVM`）；明确 `n=3` 用于刻画系统级种子波动与一致性，不将其过度解读为广义显著性检验；确定性重复输出（如 `F_zero`）只计 `1` 份确定性轨，不虚增样本量。
   - **严禁测试后挑参或删帧**：冻结 `manifest` 与阈值后再评测；任何超时、OOM、SIGABRT/SIGSEGV 均计入完成率与尝试分母。

---

## 八、`DEC-063` 用户审批冻结结果与路径 A 启动记录

> **2026-12-10 UTC 用户已正式批准**：冻结本方案第 1–7 节为 [`DEC-063`](../../research/decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1)，并按**路径 A**启动 Phase 0 前置配对门禁与 **`OXF-GEOM-R1`**（`P1`：Oxford 因果深度绑定与提前法向单因子消融，先于多数据集评测）。

1. **主口径与目标体系裁决（已冻结 [`DEC-063`](../../research/decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1)）**：以第 1–7 节的分层候选目标、7 类协议对齐锁与 `G0-1..G0-8` 阻塞门正式替代 `DEC-014` 单一跨场景 `22.0 dB` 线，同时保留 `official_v320 in23` 主口径、`out105` 单列、禁回放后离线训练与 3 种子汇报纪律。
2. **Track B 与 `D03` 收缩规则（`conditional / not_measured`）**：在未另行安排真机多类别自采前，Track B 保持 **`conditional / not_measured`**（[track_b_capture_protocol.md](track_b_capture_protocol.md) 维持 SOP 备用），论文全文不得宣称已实测未见动态类别泛化；`D03` 双向闭环保持三态结局与失败收缩红线。
3. **当前启动步卡（`planned`）**：[`oxf_geom_r1_landing.md`](../arch/oxf_geom_r1_landing.md) · [`oxf_geom_r1_prereg.md`](oxf_geom_r1_prereg.md)（Stage 0 纯 CPU 单测与 `G0-1/G0-2/G0-5` 准备 → Stage 1 单种子 4 组单因子消融 + 2 组冻结基线 → Stage 2 优胜臂 `3` 种子晋级门）。
