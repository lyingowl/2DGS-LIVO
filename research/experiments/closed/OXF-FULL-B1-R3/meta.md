# Experiment dossier: OXF-FULL-B1-R3

## Current supplemental acceptance — 2026-11-22

2026-11-22 UTC：R3独立MCP Hydrogen补审cmamn2已正式交付（MCP2.1 delivery_contract、只读）。签收限CPU身份分离、配置与Bridge→R3→Provider/READY状态逻辑（CPU-FIX PASS），不是宿主launch-ready或真实CUDA/墙钟通过；R4最终入口与治理文件必存在门仍待交付/独审。历史43ppi2空稿、fgt9fx EOF保留。 状态保持closed_limited，结果更新CPU_FIX_ACCEPTED_WITH_LIMITS。下文review_missing是此前收口时点历史。

- Goal: G7。Question: 分离训练身份与FIX冻结采集身份后，实际bootstrap来源契约能否闭合？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_r3_prereg.md)。真实首图/云causal→R3→Provider，标明CPU替身；正例通过来源到bootstrap/READY，错源/错replay/heldout/unknown拒收不写训练缓存；调用者按READY/停止/checkpoint判断失败，不按exit0放评测。
- Architect: [工程限定checkpoint](../../../../docs/arch/oxf_full_b1_r3_checkpoint.md) ok；2026-11-22独立补审有限CPU签收，宿主入口接线属R4。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-20 / 2026-11-20
- Plan: [R3](../../../../plan.md#oxf-full-b1-r3)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r3_before_20261120.md)。
- Resource: CPU≤20min；无ROS/GPU/重录/宿主重跑，不改FIX/seed1/1x/360源秒。

## Roles and actual tools

实际MCP Hydrogen Coder job_1795142517617_uob021 exit0；Reviewer job_1795143580315_43ppi2 exit0空稿，有限重试fgt9fx exit1资格EOF，无正式审查文件。无后台，本轮0CUDA/ROS，旧宿主1CUDA/315.487717s失败账本保留。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_r3_prereg.md)
- [Original card](../../../../docs/graduation/oxf_full_b1_startup_intake.md)
- [Prior host attempt](../../../../docs/graduation/oxf_full_b1_r1_host_attempt_report.md)
- [Report](../../../../docs/graduation/oxf_full_b1_r3_report.md) · [Architect](../../../../docs/arch/oxf_full_b1_r3_checkpoint.md)
- [Independent supplemental review](../../../../docs/graduation/oxf_full_b1_r3_review.md) (2026-11-22; prior missing-review history retained).

## Facts / interpretation / unknowns

OXF-FULL-B1-R3 closed_limited / CPU_FIX_VERIFIED_REVIEW_MISSING。Coder1052s exit0、51/51 CPU替身检查；Architect工程限定ok，身份分离与bootstrap/READY接口已有CPU证据。正式独立审查缺失，不能记科学PASS。旧宿主入口尚未调用R3 builder/config/评测放行门，不是launch-ready；第二次运行未授权。

## Launch ledger

2026-11-20 UTC：用户批准后实际派发独立Hydrogen Coder job `job_1795142517617_uob021`，执行限1130s，当前running；Reviewer未派发，无本轮CUDA。

2026-11-20 UTC：Coder uob021 exit0/1052s、51项CPU checks已交；独审job_1795143580315_43ppi2与Architect checkpoint运行，不预写PASS。本轮无CUDA/ROS，旧1阶段消耗保留。

2026-11-20 UTC final: 实际MCP Hydrogen Coder job_1795142517617_uob021 exit0；Reviewer job_1795143580315_43ppi2 exit0空稿，有限重试fgt9fx exit1资格EOF，无正式审查文件。无后台，本轮0CUDA/ROS，旧宿主1CUDA/315.487717s失败账本保留。 R4仅待审批，不能启动新工作。

2026-11-22 UTC review delivery: 2026-11-22 UTC：R3独立MCP Hydrogen补审cmamn2已正式交付（MCP2.1 delivery_contract、只读）。签收限CPU身份分离、配置与Bridge→R3→Provider/READY状态逻辑（CPU-FIX PASS），不是宿主launch-ready或真实CUDA/墙钟通过；R4最终入口与治理文件必存在门仍待交付/独审。历史43ppi2空稿、fgt9fx EOF保留。
