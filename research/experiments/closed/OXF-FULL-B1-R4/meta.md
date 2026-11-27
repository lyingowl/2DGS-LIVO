# Experiment dossier: OXF-FULL-B1-R4

- Goal: G7。Question: R3身份修复接入真实新宿主入口并获独审后，能否完成固定单臂训练评测？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_r4_prereg.md)。R3补审＋最终新入口独审/Architect验收先行；入口真实使用R3 builder/config门、新训练ID与FIX源ID；READY/measurement_stopped/闭合R4/checkpoint门不随exit0放行；原B1评测合同保持。
- Architect: 宿主编排落点/实际命令验收及轮末checkpoint必需，核心变更另过landing。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-22 / 2026-11-22
- Plan: [R4](../../../../plan.md#oxf-full-b1-r4)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r4_before_20261122.md)。
- Resource: CPU≤20min；条件性GPU480+180≤660s/≤2阶段，失败计入不补跑；旧宿主失败账本保留。

## Roles and actual tools

R3补审cmamn2 exit0正式签收有限CPU接口；R4最终独审2z32cz exit0正式意见已落盘。AGY MCP2.1本次启动及审查交付成功，不需另修工具；Coder问题为CPU预算超时。无后台，本轮无ROS/CUDA，条件性480+180/≤2阶段额度未用；旧R1失败run/1CUDA/315.487717s账本保留。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_r4_prereg.md)
- [Original intake](../../../../docs/graduation/oxf_full_b1_r4_host_intake.md)
- [R3 repair](../../../../docs/graduation/oxf_full_b1_r3_report.md)
- [Planner report](../../../../docs/graduation/oxf_full_b1_r4_report.md) · [Independent review](../../../../docs/graduation/oxf_full_b1_r4_review.md) · [Architect](../../../../docs/arch/oxf_full_b1_r4_checkpoint.md)
- Suggested new run: `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/`; verify unused before creation/execution.

## Facts / interpretation / unknowns

OXF-FULL-B1-R4 closed_limited / CPU_NO_GO。Coder e2he7u在1120s CPU预算超时，无最终汇总/报告；实际入口候选已落盘。临时fixture日志记录150梯度roster、128图CPU LPIPS 34.426s，但无双几何、guard终态/最终汇总，不能称全套或端到端通过。评测门尚缺release_plan/guard必存在、guard正常终态/回收/watermark校验；Architect及最终独审NO-GO。 R5待审，未实施；本轮条件性GPU额度未用。

## Launch ledger

2026-11-22 UTC：R3独立补审job_1795335423299_cmamn2 running；R4 Coder/宿主训练未启动。

2026-11-22 UTC：R4 Coder MCP Hydrogen e2he7u running，限1120s（CPU≤20min）；R3独立补审cmamn2 running，正式结果未交。宿主尚未启动，本轮0CUDA；旧失败run保护。

2026-11-22 UTC：2026-11-22 UTC：R3独立MCP Hydrogen补审cmamn2已正式交付（MCP2.1 delivery_contract、只读）。签收限CPU身份分离、配置与Bridge→R3→Provider/READY状态逻辑（CPU-FIX PASS），不是宿主launch-ready或真实CUDA/墙钟通过；R4最终入口与治理文件必存在门仍待交付/独审。历史43ppi2空稿、fgt9fx EOF保留。 R4 Coder e2he7u仍运行。

2026-11-22 UTC final: R3补审cmamn2 exit0正式签收有限CPU接口；R4最终独审2z32cz exit0正式意见已落盘。AGY MCP2.1本次启动及审查交付成功，不需另修工具；Coder问题为CPU预算超时。无后台，本轮无ROS/CUDA，条件性480+180/≤2阶段额度未用；旧R1失败run/1CUDA/315.487717s账本保留。

## 2026-11-22 approved host attempt — historical launch ledger

2026-11-22 UTC，用户已明确批准GPU关键停点。CPU prepare实际success且无CUDA，R3装配/FIX身份及写入argv已核，Architect条件签收。真实目录20261122T_oxf_full_b1_r4的宿主wrapper session61104正在运行：先验证私有master，再唯一480/419s训练；180s评测等待实际运行门。宿主CUDA是否已触及、实际消耗和最终成功均待运行证据，不预填。

保持原科学参数与480+180≤660s/≤2触CUDA阶段合同，失败不补跑；实际评测前须满足READY、正常收尾/回收、无泄漏、有效checkpoint/roster和配准门。继续核私有master归属/清理及B1_EVAL_RUN_SCRIPT、B1_TLS_360、B1_TLS_140无fixture继承；使用真实评测与完整核准资产。

以上追加实际宿主尝试，不覆盖本轮原CPU_NO_GO审结记录；R6 CPU入口已独立签收。

2026-11-22 UTC运行更新：2026-11-22 UTC，用户已批准的20261122T_oxf_full_b1_r4唯一训练已exit0，467.669669s、group_reaped；已READY，consumed359.995905源秒，terminal_009657，R4闭合clean/0泄漏，私有master已清理。评测实际入口门已过，独立180s评测session94137正在运行；评测结果与总消耗待定，不提前记画质或科学通过。

2026-11-22 UTC结果更新：2026-11-22 UTC，R4宿主结果reported：唯一训练467.669669s/exit0；评测179.959578s/exit124，两触CUDA阶段共647.629247s。真实NVS128、248唯一梯度相机与9624有效优化事件已交；双ROI均未出几何指标，完整合同未通过，原run不重试。训练/评测/私有master均已退出。独立Neon rur6lf正在审查，并裁定额外CPU补评属于托管范围还是预算关键停点；意见未交，不预记审查通过。

宿主报告：`docs/graduation/oxf_full_b1_r4_host_result.md`。等待Neon正式独审及额外CPU补评范围裁决，当前不启动补评、不重训或重渲染。原180s评测未完成裁定保留，后续补评如获准也须分列，不改变ROI/F1口径或原run预算。

## Final host closure — closed_limited / PARTIAL

R4真实宿主 closed_limited / PARTIAL。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；单seed组合效果，不判数据集达标或单因素收益。双ROI几何not_measured (timeout)，原180s未过、不重裁、不补跑。

Neon首次rur6lf 300s超时无稿；定点54qc6a exit0/91s，会话a9d40f3b-fe3e-4213-a1a6-dedf67546e41，基于提供的已核实物摘录正式接受受限NVS与PARTIAL裁定，未独立重查仓库/主机。训练/评测/私有master均已退出，无运行中代理或后端进程，不再动GPU。watchdog零泄漏限其监控范围。

[Host report](../../../../docs/graduation/oxf_full_b1_r4_host_result.md) · [Host review](../../../../docs/graduation/oxf_full_b1_r4_host_result_review.md)。

额外20min CPU几何补评由Neon裁定为预算关键节点，必须等待用户批准。仅提待审草案，不登记新实验或执行；原run与180s失败裁定保持。
