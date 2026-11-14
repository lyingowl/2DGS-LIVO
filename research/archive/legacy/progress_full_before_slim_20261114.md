# 当前进度：global8保留，原online队列CPU返修READY/R3及eval准备中，GPU未开

更新：2026-11-13 UTC。global8正常三流派生完成与输入符合性保留；消费2595图、保存2581KF/1461cloud、505217809B。实际A6 offline分支绕开原online provider/LatestK4、拒history并预载未来，本轮不可用。唯一Coder Go新session正做CPU返修READY/R3及科学eval准备，GPU未开，无第9/前端重跑；未称已归一化/因果PASS/已训练，原NVS/TLS/FPS未测。[plan §10](../../../plan.md#10-oxford用户入口适配原科学实验正常派生完成训练前cpu检查)科学预算不变。

## 当前入口、边界与单次执行合同

外部用户入口 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch`，同包`config/{oxford_spires,camera_fisheye_oxford}.yaml`；root用户`config/pinhole_oxford.yaml`、`ros_bridge.py/train_slam.py`。launch解压原鱼眼图，use_sim_time默认false，按用户正常入口，不强制旧--clock。初审三个输出publication now的缺口已交必要适配；global8训练前仍核源图header、状态时刻、扫描范围与真实采色UID，cloud publication/source基准见当前缺口，不能靠最近图/同now冒充同步。

实验以`output/stage_sota/gs_a6/source/repo`新副本为TB1核心，只移植用户dataset薄层，保留冻结bridge `pointcloud_queue`注入与LatestK4/A3/A6行为。root长期用户版缺相应flags，不直接充TB1；全部root/external用户改动与旧冻结保护，不大重构。指定root/external修改已有实际exec require_escalated批准；仍不越真实拒绝、不扩大写区，不经子代理绕权限。

CPU准备目标≤45min，核实际launch/include/namespace/pkg/binary构建来源、raw→FE输出→backend最终订阅及真消息参数/单位/编码/坐标/source/time；640×480/fx320不是错误证据，需与实验320×240的remap或一致缩放K/像素中心闭合、避免重复去畸变。IMU/LiDAR/camera pose和T_ab方向、world点不重复T_wl，source/header/record/publication/monotonic分列，UID/颜色/test隔离落实真实消费；官方划分按manifest核实，名称/producer声明不替身份判定，in23/out105均为heldout，已令Coder修正误把in当train。存储域为bridge后320无损RGB/world cloud入A6原生replay、pose=T_cw，live warp一次/replay不再warp，不重录1440RGB。Architect复核仅必要适配；超时交真实缺口，不新Clock/GDB矩阵。

唯一正常派生source140s/wall≤210s，全球编号如实为第8（用户新入口授权，非旧CLK第8专题）。在**同一次前10–15源秒**以CPU bridge-only核三流订阅/转换/入队消费，不建GaussianModel/不触CUDA，合格不中断继续同次140；不再另开smoke。失败即保留错误和输入合同、不盲重试、无自动第9。MemAvailable<1GiB只停本次私有组保护，非GPU科学门；新增≤14GiB/free≥4GiB。记录实际record起点/有效T_valid/水位T_valid−.5s，不假称完整140s。

有效派生与真实学习前隔离/9射线≤.5px/世界→TLS及训练参考链闭合后，原TB1-static seed1源滤OFF/动态ROIoff，S1及其他优化/准入/SH/回放不变；原1train140/160/170＋1eval≤180、2CUDA累计≤350，无新GPU臂/触CUDA后重跑。官方cam0 in23/out105 NVS、TLS深度表面/FPS全任务保留，不GT/COLMAP pose送online、不test拟K/颜色、不扫参。数据接入不抵科学通过；独审与猜想沿原分工。

未变profile复用有效证据，只重验变更影响项；文件/节点存在不算适配成功。Oxford显式profile、缓存有界，M3DGR原入口/默认/允许条件不变，不另建通用平台。派生回放必须核实际执行分支，保留online provider/Latest/history及按可用时间释放、未来不可见，未变接口证据复用。历史实施session `ses_e2c5a1fb1ffeUTw5C1jgd71WZ4`（已停）自06:51:55 UTC实施/CPU；DSfree先READY、实施中429，GLMfree探针亦429，07:22左右同session按顺位Go继续。日志 `/tmp/oxford_entry_implementation*.jsonl`。[候选报告](../../../docs/graduation/oxford_entry_implementation.md)于08:02 UTC交P1修复：完整T_cw、stamp云key与16/.25s配对、同锁队列、真实A6 reader/Latest队列CPU验证及bridge-only工具；外部实际catkin compile/link RC0。[输入符合性](../../../docs/arch/oxford_entry_conformance_review.md)随后已过。初准备06:51:55、45min目标07:36:55未重置，真实已超目标；Free额度中断→Go切换与返修交付分列。global8已实际完成，GPU未开。

## global8实际交付与训练前缺口

run `output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8`；ledger started08:25:07Z/finished08:27:58Z，bridge source_elapsed140.098384857。消费2595 images/1461 clouds，记录2581KF+1461cloud/505217809B，14heldout图不记录、1heldout色云整拒；missing_color安全拒绝2596次/8290347点，conflict/expiry/duplicate均0、incomplete=false。仅证正常三流派生和该账本范围，不代表科学质量/严格因果回放全部通过。

[Architect实际接手接口](../../../docs/arch/oxford_scientific_eval_handoff.md)已交；Planner选用已录recv_ts的回调/处理壁钟近似调度，原记录只读＋轻量overlay/事件索引，有界逐项释放入原online CameraProvider/PointCloudProvider、LatestK4及history，未来不可见；CPU需测实际分支/队列/容量/水位，不以flags存在判通过。image源时取真实header、cloud取actualreference_ns，publication不得冒充source。cloud recv_mono未落NPZ、严格入口序未知及混合采样位置如实报告，不称逐包复现或前后端并发速度。仅本次新生成可再生的完整replay_training副本获准移除以留512MiB科学预留，不全量复制、不泛化清旧资产。主Planner在安全模型边界中断原CLI，exit130为Coder委托中断非第9/前端失败；唯一新Coder Go session `ses_e2be8a37bffey19GrSafMf4395`已续接CPU返修READY/R3与科学eval准备，旧ses_e2c…已停、无并行writer；未称归一化/因果PASS/已训练。无前端重跑/GPU，原预算不变。`docs/graduation/oxford_user_entry_run_report.md`准备中，未交。

## 已关闭失败与被撤回专题（历史，不追认）

plan旧§8/§9详细诊断已[无损归档](../plan_history/plan_history_oxford_entry_before_rollup_20261113.md)，正文只留3条历史摘要。

原5次前端全零、wall366.393s，≤3门超2次FAIL及源码/构建冻结缺证保留。[原报告与独审](../../../docs/graduation/cross_d1_review_codex.md)文书/小CPU修复受限关闭，不抵方法质量。FE6 181.669s全零、有toNSec API错误；FE7 official img_en1 170.599s，raw2784/virtual1392、derived286840225B仅1392RGB，均无odom/cloud/state；7次旧额度全部实际消耗。

[本轮报告](../../../docs/graduation/cross_d1_r_report.md)/[返修](../../../docs/graduation/cross_d1_r_repair_response.md)/[Codex定点关闭](../../../docs/graduation/cross_d1_r_review_codex.md)无剩余文书字段返修，但失败层未知，host RAM OOM anon11919792KiB=11.36759949GiB非CUDA，raw payload量级不等于实测队列分配。错误Rate死锁充分归因已撤回；外部Clock连续性未知、rev3未构建验证、第二clock普通复验偏差、构建后归档与额外hash等历史限制完整保留于[§9原文](../plan_history/plan_history_cross_d1_r_close_20261112.md)。

[旧CLK-1完整合同](../plan_history/plan_history_clk1_withdrawn_20261113.md)已无损归档并撤出active plan，未执行、不再等批准，也不作为用户新入口前置。[当时Planner整合](../../../docs/graduation/cross_d1_r_planner_synthesis.md)及[猜想](../../../docs/graduation/cross_d1_r_hypotheses_codex.md)只是历史选择，当前不做Clock/GDB/Rate假设矩阵。

原本方法checkpoint/NVS/TLS表面/FPS尚无结果，真实消费隔离/9射线/世界链仍需新合同闭合；官方保存面板、TLS预处理和数学fixture不替本方法质量。CCF-B/专利不跟踪；旧GRAD-R1暂停、M3DGR外验证/原研究目标与正负结论不变。paper_evidence未追加未跑结果。

## 实际文书与运行身份

本轮Gemini Doc实际job `d-28bff737` 120s timeout/exit1无结果，日志为API stream unexpected EOF、finished_reason interrupted，非已证旧认证故障；临时文书实际Codex替代，无代码/实验修改。历史Go session `ses_e30673229ffeAF0UvL68VMGvNR`及`/tmp/cross_d1_r_coder_dispatch.jsonl`仅旧轮指针，`output/cross_dataset/oxford_spires/recovery/status.json`不代表新入口已运行。历史Reviewer实际Codex、Sonnet120s无稿/Gemini当时缺席照原记录，不改成新轮身份。

---

# 以下为历史进度（保留当时状态，以顶部为当前状态）

## CROSS-C2 执行派发与 CPU 预检启动（2026-11-10 历史记录）

更新：2026-11-10。AUDIT-12已批准 `plan.md` §27；§0集中Agent纪律与轮转流程，§0.5为新会话交接卡。实验合同未变，新增C2结案后M3DGR跨序列硬封板规则。旧正文完整存于 `research/archive/plan_history/plan_history_cross_c2_launch_20261110.md`，§21–26已压表。
（注：旧派发指针中的后台任务 `d-56a1dd21` 实际系 CLI 参数失败，0.08s 退出，非活任务；实际执行会话为 `ses_e3abc7ff3ffekBBN95ZqYr7K81`，已于 2026-11-10 按用户范围撤回停机。）

AUDIT-12回应：采纳压表、交接卡与封板；沿用主Planner/Claude Code Sonnet/独立Gemini三路猜想，不恢复网页流程。终点均值±SD不写成等效性，离线配置参照不写成普适上限，完成事件率不写FPS；未宣告论文实验全部齐备。

文书接续：Gemini文书job d-9aca3649、d-f8df7d38已超时结束；用户仅本轮临时授权Planner代写 `plan.md`、`progress.md`，后续恢复Gemini分工。C2已按AUDIT-12派发，当前仅登记CPU预检启动，不预判是否执行GPU。本次临时文书代写完成，后续恢复Gemini文书分工。

执行交接（历史）：OpenCode Go / DeepSeek v4.1 Flash，后台任务 `d-56a1dd21`（已确认为 CLI 参数失败，0.08s 退出）。实际会话为 `ses_e3abc7ff3ffekBBN95ZqYr7K81`。

---

# 项目进度：GS-B11 后端高速工作基线收官

更新时间：2026-11-04。执行者：Coder（本会话只做文档/配置归档；未训练、未渲染、
未剖析、未新增实验；未改 `plan.md`、`review.md`、Haiku 审查、训练源码或生产默认）。

## 当前选择

- **GS-B11 已被 Planner 选为阶段 6 后端最终高速工作基线。**
- B11 = B10 快配置（B8 双开关 + lockfree + densify 160 + reset/size 4800）
  + K32 历史回放 p=0.3。
- 依据：Haiku 四项独立核实通过、无硬阻断；两 seed 速度均过 35% 门
  （+50.53%/+50.44% vs B8 OFF），两项 PSNR 主门均过；fixed40 方向有正收益，
  仅 seed1 fixed40 PSNR/SSIM 超正门。
- 保留限制：末段98 未获益，seed0 末段 PSNR −0.307766（门内）；末段19帧每帧
  更新从 B10 的 19.526 降至 14.316/13.947；不是双集合突破，不是 30 FPS。
- B10 保留为同冻结源、回放关的独立新 run 备选/历史对照；B10 旧严格
  seed1 fixed40 SSIM −0.016456 超负门与“未晋级”历史裁定不改。

## 本轮归档文件

- `docs/stage6/gs_host_b11_report.md`：勘误 §1.7 的“均在 2s 门内”为 3 个
  fixed40 正门单元；§8 “同轮”改“跨轮增量参照”；补充 densify 边界共同完成
  排除（B11 16/15、B10 15/15、OFF 15/15）；更新审查/最终选择状态。
- `docs/paper_evidence.md`：新增 §21 收口链 S4/Q4 → B1 → B8 → B9 → B10 → B11；
  更新 §2 主张、§6 矩阵、§7 更新记录；保留旧负结果与 B10 旧裁定；
  B7 仅作诊断背景，未采纳 defer。
- `config/stage6_backend_final.json`：新增可读的最终配置/来源/argv 指针清单；
  明确训练入口不读该 JSON，真实配置以 attempt 的 `commands.json` /
  `actual_commands.txt` / `slam_cfg.json` 为准。
- `output/s6/gs_host_b11/final_baseline.md`：新增 prepare/run/eval/analyze 的
  现有入口、ROS/conda/publisher 解释器、派生 bag、冻结 manifest、新 attempt
  不覆盖/不重跑已优化历史与失败停机规则。
- `progress.md`：本文件。

## 关键证据

- B11 最终表：seed0 19.0315 iter/s、fixed40 PSNR/SSIM 16.562678/0.567837
  （Δ +0.316712/+0.003966）、末段98 15.583496/0.529122
  （Δ −0.307766/−0.008839）、167,521 GS/2791 MiB；seed1 18.9501 iter/s、
  17.402811/0.598354（Δ +0.975696/+0.032864）、16.123561/0.548842
  （Δ +0.298224/+0.012318）、150,234 GS/2717 MiB。
- 回放：实际选择 573/607，有效更新 569/604；占全部 iter 18.78%/20.00%，
  W 内有效占比 19.33%/20.61%，全程有效占比 18.75%/20.01%；
  `[105,140)` 回放 0 次；K32 只限候选池。
- 共同完成口径排除 densify 边界无 `optimizer_completed` 的 submitted/
  GPU-synced 步；light 不证明逐步 byte 变化。
- Planner 已查看 worst5（06/18/21/32/33）：细节/边缘仍模糊失真，未据图确认
  漂浮物；没有盲评，不称高质量重建。

## 边界与未完成依赖

- 仅 `Dynamic01` 前 140 s、RTX 3060 6 GB、两 seed；跨轮非交错，主机热/负载
  未受控；W 约 154.6 s，`window_complete=false`，率不外推 160 s 或系统 FPS。
- H6 30 FPS 仍未通过；阶段 7/8 未解锁；SVC/B2 不因本轮复活。
- B11 自身无未完成证据依赖。B5→B6 同 seed 漂移与 KF-P 准入/训练机会的机制
  仍未解释，但整条后端吞吐/准入/选帧/回放研究线已随 B11 **行政收口**：不再
  追因、不重启、不开 B12，也不继续迭代 p/K/间隔/选帧；未知不改成已证实。
- 主点/0.5 px 问题已由 **GS-P1** 完成（`plan.md` §6、§12.8.40，47 项 CPU + 一次
  GPU 单点验收）；B11 基线包含该几何修复，但不是 B11 新修复，旧数据限制保留。
- 未来另开新轮整体需用户批准；不得重跑已优化 B11/B10/B8 attempt，不得覆盖旧产物。

---

# 项目进度更新：CROSS-C1 跨序列迁移执行派发（AUDIT-11 已批准）

更新时间：2026-11-10。执行者：Doc Editor（记录 AUDIT-11 审批与派发状态；Coder 在 call85 OpenCode Go 执行中）。

## 当前状态与任务派发

- **CROSS-C1 已获用户 AUDIT-11 批准并派发执行**：基于 `plan.md` §26 合同，检验 TB-1 协议向第二序列（Occlusion01）的无调参迁移。
- **执行责任与边界**：Coder 在新会话中执行（call85，OpenCode Go），负责 `cross_sequence/` 薄适配层实现、独立 `source` 副本、`output/stage_sota/cross_c1/` 产物及实验报告交付；Doc Editor 不触碰这些区域。
- **已结案阶段封板**：TB-N1/N2 法向初始化、OFF-Q1/Q2 离线内部参照维持硬封板；EXT-G1 报告勘误及原始记录恢复完成（见 `output/stage_sota/ext_g1/report_errata.json`）。

## 派发执行说明（用户提醒记录）

1. **实际连续源流不足 140 s 时的水位共用**：
   - 若实际连续有效源流 $T_{\text{valid}} < 140\text{ s}$（如前端冷启动损失数秒），训练完成水位和 publisher 必须共用该实际段 $T_{\text{valid}}$，完成水位严格设为 $T_{\text{valid}} - 0.5\text{ s}$，不得出现 publisher 停止而训练继续盲等的失配；
   - 明确记录该数据差异，真实物理缺口（无有效位姿、不足 40 留出身份、无配准云）仍严格停机报告。
2. **动捕真值与估计轨迹导出核验**：
   - 顺带通过 CPU 导出 UGV 动捕与估计轨迹，做 SE(3) 不估尺度、不调时延的 ATE 计算；
   - 必须先核查同一物理原点与外参；未知外参只能记为对齐误差代理，不设为本次实验的验收门；
   - 用户观测“142.47 s / 42,832 条 GT”标明为“用户提供待 Coder 核实”，不提前当作新实验事实采信。

## 外部审核回应 AUDIT-11（Planner 科学取舍）

- 在线与离线表格必须分列陈述，使用 Online budgeted run（本轮实测在线更新步数）与 Offline post-processing（30k 循环，G1 实际 29,999 次更新），严禁将事件率冒充为 30 FPS。
- PSNR 为对数度量，不采纳“92% PSNR”等非线性比例表述；已测得的 19.4–20.2 dB 为特定配置工程参照，不是普适质量天花板。不扩大合同范围，不修改历史数值。

---

## CROSS-C1 结案与 §27 CROSS-C2 方案拟定（2026-11-10）

- **CROSS-C1 结案**：Gemini 独立审查完成（会话 `92d7f4c7-7b22-4938-af21-395a0681e5cf`，[`docs/stage_sota/cross_c1_review.md`](../../../docs/stage_sota/cross_c1_review.md)），裁定为 `ACCEPT_WITH_CITATIONAL_CONSTRAINTS`（接受交付，履约合规，附带严格引用强度限制）；不补跑，不改 Coder 报告。原合同已无损归档至 [`research/archive/plan_history/plan_history_cross_c1_close_20261110.md`](../plan_history/plan_history_cross_c1_close_20261110.md)。
- **核心核验与边界**：
  - 140s 源流释放 139.90s，2441 train + 349 test；1 次零优化启动失败修复后唯一 attempt `20261110T090900Z` 成功，5,054 completed / 158.92s = 31.803 /s 事件率（非渲染 FPS），N=33,288，显存采样峰值 1505 MiB。
  - 事前冻结 fixed40 full PSNR 27.643978 dB、Full SSIM 0.837094，零 test RGB 泄露，守恒闭合。
  - Reviewer 从原 bag 解码 JPEG 原图核实通道均值与缩放，排除了 RGB/BGR 错配或 GT 导出错误；确认原相机流客观为低空间方差、极低平均梯度的蓝青平滑色面。高分系低复杂度外观下的平滑均值预测表现，不等于场景细节重建，不替代 Dynamic01 全图 21+ dB 目标；未记录的物理遮挡猜想未获证实；SE(3) 刚体对齐 ATE 14.933 cm 维持异原点误差代理，非正式定位 ATE。
- **三路科学取舍与 §27 CROSS-C2 待审批**：
  - Planner 综合主智能体独立假设、Sonnet（[`docs/stage_sota/cross_c1_hypotheses_sonnet.md`](../../../docs/stage_sota/cross_c1_hypotheses_sonnet.md)）、Gemini（[`docs/stage_sota/cross_c1_hypotheses_gemini.md`](../../../docs/stage_sota/cross_c1_hypotheses_gemini.md)）及 Architect（[`docs/arch/next_evidence_interfaces.md`](../../../docs/arch/next_evidence_interfaces.md)）完成科学取舍；
  - 采纳 `Varying-illu01` 先经 CPU 9 图 contactsheet 验证可辨外观场景，再条件门控单臂在线 GPU 运行，复用已审 `cross_sequence/`；
  - 不采纳未经验证的 17–20 dB/显存 2GB/std 0.08 阈值、杆臂相关性/拟合定因及 test 逐图均值 oracle 前置；不重审 C1；Gaussian-LIC 另批后置；
  - §27 CROSS-C2 完整合同已录入 `plan.md`，状态为**待审批，尚不执行**。各阶段硬封板（法向、离线内部参照）维持。
