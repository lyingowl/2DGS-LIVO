# Experiment dossier: OXF-FULL-B0-R1

- Goal: G6 supports G7。Question: 合法宿主环境及有限新配额下，能否完成全窗派生与原四门？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b0_r1_prereg.md)。同trace/cutoff legacy/GATE；replay覆盖last out test、GATE最后真实train准入≥test，三路消费/身份可核，test入训练/颜色/缓存/回放0；探索支持表不改门。
- Architect: [最终checkpoint](../../../../docs/arch/oxf_full_b0_r1_checkpoint.md) ok。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-18 / 2026-11-18
- Plan: [R1](../../../../plan.md#oxf-full-b0-r1)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b0_r1_before_20261118.md)。
- Resource: CPU＋ROS/FAST-LIVO2一次派生含两臂≤45min，禁GPU/训练/下载/迁移/删除。

## Roles and actual tools

实际Coder为Antigravity gemini-4-hydrogen-high；64958/18889/42821限时exit3（脚本/修订分析有效产物保留），49325部分分析exit0，23892成稿exit0。独立Hydrogen新会话30773 exit0；Architect最终ok。全部任务结束，无后台。额外外发无授权，不派独立猜想稿；主Planner整合已有证据。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b0_r1_prereg.md)
- [Prior reviewed stop](../../../../docs/graduation/oxf_full_b0_review.md)
- [Report](../../../../docs/graduation/oxf_full_b0_r1_report.md) · [Review](../../../../docs/graduation/oxf_full_b0_r1_review.md) · [Planner synthesis](../../../../docs/graduation/oxf_full_b0_r1_planner_synthesis.md)
- Raw: new independent R1 run under `output/cross_dataset/oxford_spires/runs/`.

## Facts / interpretation / unknowns

批准参数：`--max-gib 1.8171 --total-cap-gib 16.3 --duration-sec 361 --wall-timeout-sec 600`。实际`int(1.8171*2**30)=1,951,096,268 B`，≤原卡上限1,951,143,081 B；用户括注与实际换算相差33 B，执行/账本使用实际值。原完整Oxford budget_root、512MiB＋64MiB reserves、4GiB启动余量不变。16.3GiB替代待审稿16.1GiB；361源秒/600s控制器墙钟不替代整轮一次派生与两臂共≤45min预算。

R1 closed_limited：唯一派生05:59:38→06:04:38 UTC、300s，MemAvailable<1GiB安全保护停止、exit1，非已证OOM。部分replay4658KF/2717cloud，跨度259.146994634s；派生及两臂终点failed。离线trace legacy146/GATE177、outlier782/0仅部分候选；元数据范围test/unknown违规0。完整训练/cache/物理图像来源隔离与跨run几何not_measured，54/105已撤回，B1禁止。

## Launch ledger

2026-11-18 UTC：Coder新会话64958准备宿主入口及分析，45分钟墙钟已开始，派生尚未启动；Reviewer未派发。

2026-11-18 UTC：R1唯一宿主派生通道17194于2026-11-18 05:59:38→06:04:38 UTC执行，因RAM保护MemAvailable<1GiB停止，exit1，无重派。部分分析49325 exit0；Coder64958定时exit3但脚本已交，18889报告会话exit3无报告。当前Coder42821正处理Architect返修并交报告；独审尚未派发。45分钟预算不重置，全窗未过，B1不放行。

2026-11-18 UTC final: 实际Coder为Antigravity gemini-4-hydrogen-high；64958/18889/42821限时exit3（脚本/修订分析有效产物保留），49325部分分析exit0，23892成稿exit0。独立Hydrogen新会话30773 exit0；Architect最终ok。全部任务结束，无后台。额外外发无授权，不派独立猜想稿；主Planner整合已有证据。 R1 closed_limited：唯一派生05:59:38→06:04:38 UTC、300s，MemAvailable<1GiB安全保护停止、exit1，非已证OOM。部分replay4658KF/2717cloud，跨度259.146994634s；派生及两臂终点failed。离线trace legacy146/GATE177、outlier782/0仅部分候选；元数据范围test/unknown违规0。完整训练/cache/物理图像来源隔离与跨run几何not_measured，54/105已撤回，B1禁止。
