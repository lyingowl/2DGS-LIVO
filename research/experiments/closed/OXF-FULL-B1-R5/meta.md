# Experiment dossier: OXF-FULL-B1-R5

- Goal: G7。Question: R4评测前治理门与完整CPU入口最终产物能否闭合？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_r5_prereg.md)。真实shell正反例核release_plan/guard必存在、run/source一致、正常退出/回收/合法watermark/READY/闭合R4/checkpoint；同入口CPU128NVS/150梯度/双ROI/180guard最终JSON，旧调用保护。
- Architect: scope接口/编排落点及轮末checkpoint必需。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-22 / 2026-11-22
- Plan: [R5](../../../../plan.md#oxf-full-b1-r5)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r5_before_20261122.md)。
- Resource: CPU≤15min，无ROS/CUDA；原条件480+180/2阶段未用，首次宿主GPU关键节点需用户检查。

## Roles and actual tools (以下保留运行时记录；最终状态见收口)

Hydrogen Coder job `job_1795338388821_8b9yra` 达850s限时停止，已留真实shell的128/150及360 ROI部分日志，无终端汇总，尚不能判定完整通过。Neon gemini-4-neon-high `xfe5c4` 正在独立终审并核预算/下一步intake；Architect checkpoint正在进行。此前intake c2ffn8 exit0/178s仅CONDITIONAL GO（CPU only）；GPU HARD STOP仍待用户检查。当前无ROS/CUDA，宿主未启动。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_r5_prereg.md)
- [Original card](../../../../docs/graduation/oxf_full_b1_r4_closure_intake.md)
- [Workflow](../../../workflow.md)
- Report/review planned: `docs/graduation/oxf_full_b1_r5_report.md`, `docs/graduation/oxf_full_b1_r5_review.md`

## Facts / interpretation / unknowns

结果not_measured；真实CPU LPIPS已有分项证据可复用，不作GPU性能；完整最终JSON/退出/后代清理为门，不接受仅日志完成。旧失败run保留，不补跑。

## Launch ledger

2026-11-22 UTC：Neon gemini-4-neon-high intake c2ffn8 exit0/178s，裁定CONDITIONAL GO（CPU only），GPU HARD STOP待用户检查。实际MCP Hydrogen Coder job `job_1795338388821_8b9yra` running，限850s（CPU≤15min内）；当前无ROS/CUDA，宿主未启动，正式结果待交。

2026-11-22 UTC：Hydrogen Coder job `job_1795338388821_8b9yra` 达850s限时停止，已留真实shell的128/150及360 ROI部分日志，无终端汇总，尚不能判定完整通过。Neon gemini-4-neon-high `xfe5c4` 正在独立终审并核预算/下一步intake；Architect checkpoint正在进行。此前intake c2ffn8 exit0/178s仅CONDITIONAL GO（CPU only）；GPU HARD STOP仍待用户检查。当前无ROS/CUDA，宿主未启动。

## Final closure

OXF-FULL-B1-R5 closed_limited：Coder 8b9yra在850s限时停止，留真实shell 128/150与360 ROI部分日志，无最终汇总、完整终态及最终技术独审，不能判通过；无ROS/CUDA。Neon ieqh7d exit0交正式范围裁决，接受受限结案，不构成技术PASS。

[Planner事实报告](../../../../docs/graduation/oxf_full_b1_r5_report.md)。Neon会话53e089d0-4d31-4b61-a0ac-a88456056a0d；无最终技术独审，计划review文件未创建。
