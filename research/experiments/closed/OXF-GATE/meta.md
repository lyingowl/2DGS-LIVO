# Experiment dossier: OXF-GATE

- Goal: G6（支撑G7）。Question: 分离source可信连续性与training-admitted参考能否消除假jump自锁？
- Arms / metric+denominator / pass criterion: [approved prereg](../../../../docs/graduation/oxf_cpu_diagnostics_prereg.md)。通过门：全部fixtures/legacy等价通过，真实平滑后缀不因冻结train参考持续拒，异常及隔离不变。
- Architect: `docs/arch/oxf_gate_landing.md`，已交付并获Planner接受；最终checkpoint waiver已交，事前未批准的偏差保留。
- Status: closed
- Opened / closed (UTC): 2026-11-17 / 2026-11-17
- Plan: [live contract](../../../../plan.md)；[before snapshot](../../../archive/plan_history/plan_history_oxf_cpu_before_20261117.md)。
- Resource: CPU。包实现＋验证≤45min，各卡单次≤20min，DOMAIN≤100MiB；超限partial，无GPU/ROS/前端/下载。

## Roles and actual tools

实际Coder为付费DeepSeek，同session `ses_e1630ee3affezjzqzTpP39zLHB`；首交/返修均exit0，末job `job_1794925537492_yg9fuc`完成。独审实际Codex `/root/oxf_cpu_review`替代Gemini503无稿，R1–R4已关闭；Architect Terra最终限定waiver已接受，副本training接线+1事前未提请的流程偏差保留。Doc实际Codex替代AGY参数解析exit2。

## Links

- Prereg: [approved cards](../../../../docs/graduation/oxf_cpu_diagnostics_prereg.md)
- Report: [CPU delivery](../../../../docs/graduation/oxf_cpu_diagnostics_report.md); [final independent review](../../../../docs/graduation/oxf_cpu_diagnostics_review.md)
- Original synthesis: [cards](../../../../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)
- Raw output: `output/cross_dataset/oxford_spires/diagnostics/oxf_gate/`

## Facts / interpretation / unknowns

GATE closed / CPU修复通过；DOMAIN closed_limited / partial，raw归因not_measured。 固定真实trace：2582 available、2529 cutoff内，准入87→95、异常拒绝181→0。原版与patched default-off等价已核，固定2m/45°不扩门、无自动恢复；新flag experimental/default off，未测画质收益。DOMAIN raw127/128，两对应门失败，不采纳域收益；修正光轴后同一j联合支持17/128。近黑66.2%为PNG逐帧SSE份额均值。DOMAIN独立ledger构建cutoff1710256803.027256，非精确last-consumed帧，in23分组15/8、末gradient13/10不变。

## Launch ledger (historical sequence; all tasks now complete)

2026-11-17 UTC: Free DS `job_1794924024180_udrcai`、Free GLM `job_1794924047020_ke4ptg` 均 free-limit429；Go DS `job_1794924059076_rlhab3` monthly-limit429，三次均零工具调用、无实验启动。按既定顺位付费 `deepseek/deepseek-flash` job `job_1794924068962_milgnv` completed/exit0，session `ses_e1630ee3affezjzqzTpP39zLHB`。包45min仍从原任务 `job_1794924024180_udrcai` 启动计，不重置。 No GPU authorized; at that stage Reviewer had been dispatched. Doc AGY launch failure recorded above.

2026-11-17 UTC: 当时CPU返修：付费 `deepseek/deepseek-flash` job `job_1794925068403_aeg23p` running，同session `ses_e1630ee3affezjzqzTpP39zLHB`；独立Reviewer `google/gemini-3.8-flash` job `job_1794925052852_8e0sqy` running。Architect已退回三项阻断：阈值放大/自动恢复、未使用真实legacy对照、运行副本不完整。预算仍从原任务 `job_1794924024180_udrcai` 起计，不重置；无GPU。

2026-11-17 UTC final: 实际Coder为付费DeepSeek，同session `ses_e1630ee3affezjzqzTpP39zLHB`；首交/返修均exit0，末job `job_1794925537492_yg9fuc`完成。独审实际Codex `/root/oxf_cpu_review`替代Gemini503无稿，R1–R4已关闭；Architect Terra最终限定waiver已接受，副本training接线+1事前未提请的流程偏差保留。Doc实际Codex替代AGY参数解析exit2。 当前无运行任务，无GPU，无自动下一轮。
