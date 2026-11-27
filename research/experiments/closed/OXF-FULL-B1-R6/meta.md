# Experiment dossier: OXF-FULL-B1-R6

- Goal: G7；问题/对照/分母/通过门见[完整预注册](../../../../docs/graduation/oxf_full_b1_r6_prereg.md)。
- Status: closed
- Opened / closed (UTC): 2026-11-22 / 2026-11-22
- Architect: fixture范围落点与最终checkpoint必需，不改真实评测。
- Plan: [R6](../../../../plan.md#oxf-full-b1-r6)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r6_before_20261122.md)。
- Resource: 单次CPU≤8min，无ROS/CUDA；再超时或超范围停用户。

## Roles and actual tools

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。当前无后台、无ROS、0 CUDA，本轮条件480+180额度未消耗。

## Facts / interpretation / unknowns

OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

下一节点等待用户明确批准物化真实新目录20261122T_oxf_full_b1_r4、私有ROS及单次480/419s训练＋过门后的180s评测。获批前不物化、不启动ROS/GPU；启动前清除继承的B1_EVAL_RUN_SCRIPT、B1_TLS_360、B1_TLS_140，使用真实评测与完整核准TLS/LPIPS。其余合同不变，失败不补跑，旧R1失败run/阶段账本保留。

## Links

[Report](../../../../docs/graduation/oxf_full_b1_r6_report.md) · [Review](../../../../docs/graduation/oxf_full_b1_r6_review.md) · [Architect](../../../../docs/arch/oxf_full_b1_r6_checkpoint.md)

## Launch ledger

2026-11-22 UTC：实际Hydrogen Coder d9r2zd running，限430s；Neon范围裁决ieqh7d exit0，会话53e089d0-4d31-4b61-a0ac-a88456056a0d。R6最终独审尚未交付；Architect门保留。当前无ROS/CUDA，首次宿主GPU仍HARD STOP待用户检查。

2026-11-22 UTC：R6 reported：Hydrogen Coder d9r2zd外层430s超时；报告及持久JSON已落盘，报告记录78/78、80.744s、双ROI各150、128 NVS及180s guard正常回收，待最终核定。独立Neon lwc0zh最终审查与Architect checkpoint正在运行，尚未签收通过。0 CUDA；首次宿主GPU仍HARD STOP待用户检查，不自动续跑。

2026-11-22 UTC：独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。当前无后台、无ROS、0 CUDA，本轮条件480+180额度未消耗。
