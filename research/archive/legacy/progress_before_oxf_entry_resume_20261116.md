# 当前进度：global8保留，原online队列CPU返修READY/R3及eval准备中，GPU未开

更新：2026-11-13 UTC。global8正常三流派生完成与输入符合性保留；消费2595图、保存2581KF/1461cloud、505217809B。实际A6 offline分支绕开原online provider/LatestK4、拒history并预载未来，本轮不可用。唯一Coder Go新session正做CPU返修READY/R3及科学eval准备，GPU未开，无第9/前端重跑；未称已归一化/因果PASS/已训练，原NVS/TLS/FPS未测。[plan §10](../plan_history/plan_history_oxf_entry_before_resume_20261116.md#10-oxford用户入口适配原科学实验正常派生完成训练前cpu检查)科学预算不变。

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

历史进度（CROSS-C2 派发、GS-B11 收官、CROSS-C1 派发等）已于 2026-11-14 逐字移至 [progress_history_before_slim_20261114.md](progress_history_before_slim_20261114.md)（完整旧版：[progress_full_before_slim_20261114.md](progress_full_before_slim_20261114.md)）。本文件只保留最新一轮状态；新一轮开始时把当前顶部整体归档并改写。
