# Experiment dossier: OXF-HOLE

- Goal: G7。Question: 此checkpoint近黑像素有多少由低累计不透明度解释？
- Arms / metric+denominator / pass criterion: [批准预注册](../../../../docs/graduation/oxf_hole_prereg.md)，固定128张PNG近黑像素；RGB近黑IoU≥0.80至少120/128帧，首/中/末三训练cam同checkpoint alpha掩码IoU每张≥0.90；任一门失败则机制not_measured。
- Architect: 只读既有接口；新数据路径/核心修改前须landing；[轮末checkpoint](../../../../docs/arch/oxf_hole_checkpoint.md) ok。
- Status: closed
- Opened / closed (UTC): 2026-11-17 / 2026-11-18
- Plan: [OXF-HOLE](../../../../plan.md#oxf-hole)；[before snapshot](../../../archive/plan_history/plan_history_oxf_hole_before_20261117.md)。
- Resource: CPU。Coder实现＋验证≤45min，新增输出≤100MiB；无CUDA/ROS/下载；超限/对应失败partial，不降分辨率/放宽门槛。

## Roles and actual tools

Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。

## Links

- Prereg: [冻结C卡](../../../../docs/graduation/oxf_hole_prereg.md)
- [Report](../../../../docs/graduation/oxf_hole_report.md) · [Review](../../../../docs/graduation/oxf_hole_review.md) · [Planner synthesis/B0 draft](../../../../docs/graduation/oxf_hole_planner_synthesis.md)
- Intake: [C/B0/B1](../../../../docs/graduation/oxf_hole_full_intake.md)
- Raw output: `output/cross_dataset/oxford_spires/diagnostics/oxf_hole/`

## Facts / interpretation / unknowns

Gate1近黑掩码125/128达标；首/中/末三训练相机alpha掩码IoU均1。全部128帧2,690,940近黑像素中a无有效投影77.75%、b低累计不透明度22.18%、c高不透明度近黑0.07%，a+b99.93%；全体和达标帧敏感性均coverage-dominated。结论限冻结checkpoint近黑区域，不识别截断、准入或局部几何等上游原因；DOMAIN域归因仍not_measured。 Planner优先建议B0验证全窗可达，并探索新增准入相机对原out105支持0/105的几何变化；此探索不增加或替换B0原通过门。B0仅待审草案，未登记/未执行；B1另批，A暂缓。

## Launch ledger

2026-11-17 UTC：Antigravity gemini-4-hydrogen-high独立新Coder会话已启动，执行通道55990；CPU-only预算从启动计，Reviewer未派发。预注册链接检查new_broken0。

2026-11-18 UTC closure: Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。 无运行任务，无新GPU/实验权限。
