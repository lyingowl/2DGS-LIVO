# OXF-B1-CPU-FIX 独立只读审查报告

- **审查对象**：`OXF-B1-CPU-FIX`（归属 `G7`，“FIX 来源全量核验、Opt-In Provider 旁路防护闭合与 B1 预算拆解”）
- **审查日期**：2026-11-19 UTC
- **独立审查会话**：`0c6f4c0c-695e-4be9-86fc-3ad23315178c`（`research` 独立只读子代理）
- **审查方式**：严格只读文件交叉核验（未执行任何命令、未修改任何文件、零 CUDA 初始化）
- **审查结论**：**`ACCEPT WITH ERRATA`（有勘误通过；CPU 前置门全部实质闭合，同意向 Planner/用户交接 `B1-R1` GPU 预算决策；未经用户明确批准预算前严禁启动 GPU）**

---

## 1. 逐项审查总表

| 审查维度 | 核对目标与关键依据 | 审查结果 | 关键核实事实 |
|---|---|---|---|
| **1. `001789.npz` 竞态与 100% 关键帧来源** | [`LIVMapper.cpp:1260-1281`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1260-L1281)、[`LIVMapper.cpp:1414-1416`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1414-L1416)、[`ros_bridge.py:741-745`](file:///home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/integration/source/repo/ros_bridge.py#L741-L745)、[`full_provenance_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/full_provenance_summary.json) | **PASS** | `publish_img_rgb` 先发 `/rgb_img` 后发 sidecar（点云则相反），导致 `1/6,725`（`keyframes/001789.npz`，`cam0:1710256759.177732495`）竞态 `publication_ns == 0`；UID 来自 `img_msg.header.stamp`。全量 **`6,725/6,725`（100%）** 关键帧与 `bag0.bag` 重建均 **`exact=true`、`md5_ok=true`、`max_u8_diff=0`、`heldout_uid_hits=0`**（含 `001789`）。 |
| **2. `pc[340]`/`pc[1021]` 与 100% 点云采色来源** | [`LIVMapper.cpp:439`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L439)、[`LIVMapper.cpp:329-358`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L329-L358)、[`LIVMapper.cpp:1310-1315`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1310-L1315)、[`vio.cpp:889`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/vio.cpp#L889)、[`vio.cpp:1888-1898`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/vio.cpp#L1888-L1898)、[`tail_clouds_6dof_audit.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/tail_clouds_6dof_audit.json) | **PASS（含勘误项 2/3）** | `handleLIO` 在 VIO 前发布 `/aft_mapped_to_init`（Pre-VIO），而 `publish_frame_world` 用 `vio_manager->new_frame_->T_f_w_`（Post-VIO）采色且不再重发 odom。邻帧 `dk=±1,±2` 比例 `92.4%–98.0% > 1.1 u8`（max `44.8–112.1 u8`）彻底否定错帧采色。全量 **`3,743/3,743`** 点云 `missing=0`、`heldout=0`，全局中位之中位 `0.4888 u8`；`1,385` 尾差点云经 6-DoF 微调（中位 `0.0084°/1.56 mm`，最大 `0.300°/15.40 mm`）后全部回落至 `post_median <= 0.519`、`post_p95 <= 0.985`、`post_max <= 1.597 u8`（`pc[340]`：`20.37%→0.199%`，max `6.365→1.156 u8` @ `0.00451°/0.808 mm`；`pc[1021]`：`15.99%→0.101%`，max `11.909→1.164 u8` @ `0.00829°/2.044 mm`）。上游 VIO 消费全量 bag 帧边界已诚实保留。 |
| **3. 隔离边界与工作副本合规性** | [`oxf_b1_cpu_fix_landing.md`](../arch/oxf_b1_cpu_fix_landing.md)、[`oxf_b1_cpu_fix_checkpoint.md`](../arch/oxf_b1_cpu_fix_checkpoint.md)、[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)、[`oxf_b1_workcopy.patch`](../../cross_dataset/oxford_spires/oxf_full_b1/oxf_b1_workcopy.patch) | **PASS** | 根仓库核心文件、`training()`、`gs_a6`、`integration/source/repo`、`OXF-GATE` 与 `20261119T_oxf_ram_fix/replay/` 均零修改；**零新增 CLI flag**；B1 补丁仅增 `scene/__init__.py` opt-in 入口检查（`default OFF`）与 `bypass_rejected` 计数；静态单入口锁确认 `--causal_replay_dir` 时 `CameraProvider`/`PointCloudProvider` 各唯一实例化且队列唯一绑定 `CausalReplayBridge`。 |
| **4. 真实 10,468 载荷全链路由隔离** | [`verify_b1_cpu_fix.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py)、[`b1_cpu_fix_isolation_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_cpu_fix_isolation_summary.json) | **PASS** | 真实 FIX 载荷经 `CausalReplayBridge(speed=60.0)` 驱动 B1 工作副本：`events=10,468`（`6,725` KF + `3,743` clouds），`skipped_test=0`、`skipped_unknown=0`、`dropped_full=0`；`admitted_total=249`（全 `train`）、`window_train_count=32`、`test_cameras_count=0`、`history_train_count=249`、`history_test_count=0`、`replay_pool_count=32`、`a3_obs offered=6,656`、`pc_color_uids_seen=1,882`（`bootstrap=1`, `extend=522`）；**全部 6 类输出容器与官方 128 留出 UID 交集均为 `0`**。已显式声明 `60x` 仅作 CPU 路由验证及 `_DummyGaussians` 仅作 CPU 路由桩（非 CUDA 锁/墙钟论证）。 |
| **5. 分模态反例、旁路闭合与 Default-OFF 回归** | [`verify_b1_cpu_fix.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py)、[`b1_cpu_fix_isolation_summary.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_cpu_fix_isolation_summary.json)、[`test_oxf_gate_continuity.py`](../../cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py)、[`test_legacy_equivalence.py`](../../cross_dataset/oxford_spires/oxf_gate/tests/test_legacy_equivalence.py) | **PASS（含勘误项 1）** | ① 混合 E2E 反例：`kf_skipped_test=2`、`kf_skipped_unknown=2`、`pc_skipped_test=2`、`pc_skipped_unknown=2`（总 `4/4`），入队/缓存前快照证实零写入，并明确 `Cam0SplitIndex` 稀疏黑名单语义（合法未列名 `cam0:<ts>`→`train`，`cam1`/非 9 位 ns/空 UID→`unknown`）；② 直连旁路 `CameraProvider`：`train_cameras_uids=['cam0:1710256665.100000000']`、`test_cameras_uids=[]`、`history_test_count=0`、`bypass_rejected=4`、`a3_obs` 仅 1 条 `train`；③ 直连旁路 `PointCloudProvider` 单帧路径（`_process_cloud`）与 A5 最新批处理路径（`_process_a4_batch`）均 **`4/4` 全拒收**（`bootstraps=0, extends=0, skipped_oxford_gate=4`）；④ `Default-OFF` 与 `OXF-GATE` 回归存在“文档描述测试目标偏差”勘误（见 §2 勘误 1，静态审查已确认安全）。 |
| **6. 预算拆解、候选配置与零 CUDA 约束** | [`analyze_b1_budget.py`](../../cross_dataset/oxford_spires/oxf_full_b1/analyze_b1_budget.py)、[`b1_budget_breakdown.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/b1_budget_breakdown.json)、[`release_plan_candidate.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/release_plan_candidate.json)、[`r3_manifest_candidate.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs/r3_manifest_candidate.json) | **PASS（含勘误项 4）** | `b1_budget_breakdown.json` 与报告数值逐项核对吻合：import 中位 `1.6152 s`、`FIX _load(10,468)` 热 `6.9484 s` / 较冷 `10.592 s`、360 s 首帧 `READY + 416.807294 s`、末帧 `READY + 418.038573 s`、`work_sec = 419.0 s`（`stop_margin = 0.5 s`）、预计端到端 **`434.064–442.707 s`**（`420 s` 不可行，缺口 `-14.064 s`；`450 s` 仅余 `7.293–15.936 s` 紧余量；`480 s` 提供 `37.293–45.936 s` 安全缓冲）。两份候选配置均标记 `DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU` 且 `stale 140/160/170 tokens == []`；全程 `cuda_initialized: false`。 |

---

## 2. 审查发现的勘误（Errata，非阻断性）

以下 4 项均不推翻“来源 100% 干净、旁路防护有效闭合、420 s 不可行”的核心技术结论，但须在结案记录或报告勘误中澄清（已在同轮返修中定点澄清并补跑 B1 `OXF_GATE_WORKCOPY` 回归复核）：

1. **Default-OFF 回归脚本实际测试对象与文档描述不符（`oxf_b1_cpu_fix_report.md` §3.2(4) & `oxf_b1_cpu_fix_checkpoint.md` 第 13 行）**：
   - 报告写“直接用装配后的 B1 工作副本运行 `test_oxf_gate_continuity.py`（`28 checks`）与 `test_legacy_equivalence.py`（`24 checks`）”，Architect checkpoint 亦写“verified ... directly on the assembled B1 workcopy”。
   - 实查 `verify_b1_cpu_fix.py:652-660` 与两份测试脚本（`test_oxf_gate_continuity.py:70-76`、`test_legacy_equivalence.py:48-51`）可知：脚本内部硬编码从 `oxf_gate/build_workcopy.py` 装配并导入测试对象，**实际测试的是未改动的 `OXF-GATE` 工作副本而非 B1 工作副本**。在 B1 工作副本上实测的 Default-OFF 仅覆盖了 `PointCloudProvider`（`pcp_off._oxford_split_index is None`）。
   - **风险评估**：按代码静态审查 [`oxf_b1_workcopy.patch:43-54,130-134`](../../cross_dataset/oxford_spires/oxf_full_b1/oxf_b1_workcopy.patch#L43-L54)，当 `oxf_gate_source_continuity=False` 时 `self._oxf_gate is None` 且 `self._oxford_split_index is None`，B1 新增的 `CameraProvider`/`PointCloudProvider` 分支均严格不可达（no-op）。建议修正上述两处文档口径为“B1 Default-OFF 经代码审查与 `pcp_off` 核实；`OXF-GATE` 既有 `28+24+15` 回归套件零退化”（若需实跑等价性，可将 `provider_trace_probe.py` 指向 B1 工作副本单独补跑一次）。

2. **`full_provenance_summary.json` 中 `unexplained_tail_clouds_after_6dof_vio_fit_count: 16` 的衔接说明缺失（`oxf_b1_cpu_fix_report.md` §2.2）**：
   - `verify_fix_full_provenance.py:286` 以固定启发式阈值（`post_frac_gt_1_1_u8 > 0.02 or trans_mm > 10.0 or rot_deg > 0.1`）在 `full_provenance_summary.json:48` 记录了 `"unexplained_tail_clouds_after_6dof_vio_fit_count": 16`。
   - 随附的 [`tail_clouds_6dof_audit.json`](../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/tail_clouds_6dof_audit.json) 已对该 `16` 帧逐一完成核查，证实其本质为：`7+1` 帧 `0.101°–0.300°` 早期/小角度旋转（`post_frac <= 0.11%`）、`4` 帧 `10.64–15.40 mm` 小平移（`post_frac <= 0.22%`）以及 `4` 帧有效点极少（`87–150` 点中仅 `2–4` 个点落于 `1.13–1.37 u8`，`post_frac = 2.02%–2.67%`、`post_median <= 0.438 u8`）。
   - 报告 §2.2 直接给出一句结论“无一异常”，但未说明为何主摘要 JSON 中该计数器为 `16` 及其已由 `tail_clouds_6dof_audit.json` 全部消解，易令复核机读摘要者产生困惑，建议补充一句话衔接。

3. **`pc[340]` 与 `pc[1021]` 在预注册 vs 报告间的微差来源说明（`20.41%` vs `20.37%`、`11.945` vs `11.909 u8`）**：
   - 预注册 (`oxf_b1_cpu_fix_prereg.md:11`) 引用的 `20.41%` / `11.945` 来自早期 `fix_provenance_summary.json`（[`verify_fix_provenance.py:132`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_provenance.py#L132) 直接传入 `float32` 的 `kf['pose']`）；报告 (`oxf_b1_cpu_fix_report.md:47-48`) 引用的 `20.37%` / `11.909` 来自全量 `full_provenance_summary.json`（[`verify_fix_full_provenance.py:179`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py#L179) 显式转为 `float64`），两者相差仅 `1` 个临界点（`1/2508 ≈ 0.04%`），均与各自 JSON 一致。

4. **预算分解表口径与脚本 docstring 小瑕疵（不影响结论）**：
   - `oxf_b1_cpu_fix_report.md` §4 第 5 行将 `compensation1` 的 `DRAIN 0.34 s` 列为 `D` 后阶段依据；实查 `compensation1/train_console.log:1567` 与 `b1_budget_breakdown.json:36`，`342.822 ms` 发生在 `[C, D]` 窗口内，真正落在 `D` 之后为 `0.0008 s`（多计 `0.34 s` 属偏保守冗余，不影响 `4.5–9.5 s` 区间）。另 §4 表格“小计 `launch→READY`”写 `10.1–16.3 s`（按 `1.5–2.5 s` bootstrap 与 `1.62–3.2 s` import），而总墙钟 `434.06–442.71 s` 直接取自 `b1_budget_breakdown.json`（固定 `imp_med=1.6152 s`、`bootstrap=2.0 s`），表内直接加和差 `~0.46 s`。
   - `verify_b1_cpu_fix.py:163` 函数 docstring 写 `speed=40x`，第 `181` 行实际运行及 JSON/报告均记录为 `60.0`。

---

## 3. `B1-R1` GPU 放行交接状态确认

1. **CPU 前置阻断项全部闭合**：
   - **来源净洁度**：`20261119T_oxf_ram_fix/replay/` 全量 `6,725/6,725` 关键帧与 `3,743/3,743` 点云采色来源已获 100% 物理级 bag 认证，无需重录或重跑 FIX replay；`FAST-LIVO2` 上游 VIO 消费全量 `bag0.bag` 帧的边界不变。
   - **代码与旁路防护**：B1 工作副本（[`build_b1_workcopy.py`](../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)）已闭合 `CameraProvider` 与 `PointCloudProvider`（单云 + A5 批处理双路径）直连旁路缺口；`compensation1` 曾暴露的 `tmr_flow.py:522` `NoneType` 崩溃亦在 `integration/source/repo/utils/tmr_flow.py` 中确认为已修复为 `str(oid)` + `replay_domain` 分支。
   - **启动强制条件**：实际 B1-R1 启动**必须**基于 B1 工作副本且同时传入 `--causal_replay_dir`、`--oxford_split_manifest`、`--oxf_gate_source_continuity`、`--tmr_release_plan`、`--tmr_r3_manifest` 与 `--tmr_r4_dir`，并按 [`oxf_full_b1_prereg.md`](oxf_full_b1_prereg.md) 执行 GPU 期持续事件账本及独立 `<= 180 s` 评测。
2. **待 Planner 决策与用户最终审批（GPU 尚未放行）**：
   - 在维持 `speed=1.0`、`360 s` 源窗口、`work_sec = 419.0 s`（`C = READY + 418.5 s`）与 `<= 2` 触 CUDA 阶段（失败不自动补跑）的前提下，由 Planner 与用户择一审批训练硬墙钟上限：
     - **方案 A（`450 + 180 = 630 s` 紧余量）**：热缓存预计余量仅 `7.29–15.94 s`，对冷启动或大地图写盘波动风险较高；
     - **方案 B（`480 + 180 = 660 s` 安全缓冲，预算报告推荐）**：提供 `37.29–45.94 s` 工程缓冲，仅放宽外部 guard 硬截断上限，不改变任何源数据或训练窗口语义。
