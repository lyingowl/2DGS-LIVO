# OXF-ENTRY — reported：初审request_changes，待一次CPU/账本返修

2026-11-17 UTC。补偿Coder job `job_1794901476992_bmq6yx`已交全阶段产物；MCP stateok、exitnull、返回NDJSON截断，不编exit0。[执行报告](../../../docs/graduation/oxford_user_entry_run_report.md#10-2026-11-17-o-2-execution-real-training-evaluation-and-tls-results)、[plan](../../../plan.md#oxf-entry)、[dossier](../../experiments/closed/OXF-ENTRY/meta.md)为入口。此前已核无遗留guard/train/ROS；当前同owner付费Code CPU返修中，无新CUDA/前端/global9。

## 报告值与运行结果（待独审）

ATT=`output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1`。checkpoint004450/N423142已产，源水位137.6984055s partial，87实际admitted深度导出；checkpoint后flow_integrity TypeError及hard终止保留，不称正常成功。train guard真实monotonic169.93316556s≤170，wrapper粗整171s单列；evalguard13.237s正常、CPU TLS61s。

完整128/in23/out105：all PSNR9.5082246dB、strictSSIM.2847086、LPIPS.6262178；in12.4953/out8.8539dB。CUDA event renderFPS177.638、同步host175.361仅render，不是全流程。TLS accuracy均值.379762m、completeness1.538752m、Chamfer.959257m，F1@.05=.156734/@.10=.358736。均为当前virtual320/单seed/partial读数，尚待独立复核，不宣22dB、SOTA或法向因果。

## 独审与待返修

实际Go Gemini4 Argon独立session `ses_e1763352fffeeKVSYgDDtPEg3U`初审已交；首Go job `job_1794903952006_3yhvwj`读34+shell1后TPM429无终稿，唯一有限续接 `job_1794904494377_9c33j2` exit0完成。[初审正文](../../../docs/graduation/oxf_entry_review_gemini.md)逐字转录，单独前注两处解释待澄清；当前request_changes，CPU/账本返修后待实际独立Codex替代定点关闭（Go月额度耗尽，不能冒称Gemini复审），当前尚未关闭。NVS/render-FPS/TLS可作受限seed1测量，不是正常训练PASS。主Planner采纳completed4435/skip14/cancel1与旧2139/skip6、guard169.933与wrapper171分列、保守预算界/旧exit未知、历史null不回填、去报告not-a-bug排他断言，按Arch修future producer/collector并CPU验证。同owner付费直连`deepseek/deepseek-flash`核心CPU job `job_1794911581681_ungiuh` exit0已交；最新小补齐 `job_1794912689009_d7acy1`运行中（停用非必要SHA256路径、test stub补String后跑原ProductionTests），无GPU、点闭未完成；先前FreeDS返修job_1794905801351_939dsg26shell后quota无完成稿，GLMfree job_1794911191955_i5lu9t0tools同quota，Go月额不重试/充值，无新CUDA。初审关于时间未见⇒全部空间未建图、NVS任意gauge bbox⇒米制覆盖两处解释不得当已证结论，随后由实际独立Codex替代澄清/点闭。

## 账本与历史限制

CUDA真实阶段3＝旧partial＋补偿train＋唯一eval；旧pre-CUDA2train＋1eval环境失败保留。旧精确exit未知，Coder把76s称upperbound不足，**不能说精确累计260s已证**；主Planner已在旧hard前观测无train，按旧170保守界＋169.933＋13.237≈353.170s<430，精度/账本待返修与独审。原Planner误取消的责任及[DEC-008](../../decisions.md#dec-008-oxf-entry主planner误中断与一次补偿例外)用户授权保留，不归因算法/guard、不事后改prereg指标。

global8 final2582KF+1461cloud=4043/source140.098s原件保留，strict cloud入口mono未知、官方processed色彩链未知、无前后端并发速度结论。当前仅reported，不是封板或科学通过。[前progress](progress_before_oxf_entry_resume_20261116.md)、[前plan](../plan_history/plan_history_oxf_entry_before_compensation_20261117.md)、[实验索引](../../experiments/INDEX.md)保留原状态与旧FAIL；G4/G9/G10/G13其余标准/TBD不变。

最近全局链接check实际new_broken5，均旧归档指向缺失output资产。Planner查repo/Git相关路径无对应原件/权威迁移映射（通用B6 haiku JSON不充B3/B4轮）；未改归档/knownbroken或补占位。此历史可追溯缺口不阻本轮O-2独审及CPU修复。

## 独立猜想与待整合事实（非新计划许可）

[Sonnet稿](../../../docs/graduation/oxf_entry_hypotheses_sonnet.md)已原样转录：job_1794905963594_sdfd7g exit0，CLI别名sonnet/精确后端未确认；test-GT oracle与填白数字仅未预注册探索，不作成绩/已证提升，不纳入下一计划，绿色一致不排除建图缺陷。[Codex备选稿](../../../docs/graduation/oxf_entry_hypotheses_codex.md)来自已completed的隔离/root/oxf_hypothesis_backup。Gemini猜想job_1794906005960_5xyoa7读5项后Go monthly limit/exit1无稿，未完成、不重试不充值；初审Gemini成功不被该缺席抹去。

主Planner/Architect确认：2582KF原始相邻world camera center steps median.061669m/p99.132837/max.429115m，无>1m；maxjump2m取pose/identity/rate gates后last admitted为参考，时间后缀6791.027396后1.75s连续移动2.20015m被拒，参考冻结，末段累计14.72098m持续拒。不是T_cw平移列算错或前端相邻大跳，尚未证画质根因。后续待审稿拟CPU修状态耦合＋原生raw/processed域诊断；当前不改gate/参数、不执行新轮，付费Code只修当前独审R4等，点闭待完成；[Planner synthesis初稿](../../../docs/graduation/oxf_entry_planner_synthesis.md)已写、待点闭后定稿，不登记/执行新轮。
