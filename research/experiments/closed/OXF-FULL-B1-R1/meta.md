# Experiment dossier: OXF-FULL-B1-R1

## Current addendum — 2026-11-20 host attempt

B1-R1唯一宿主尝试启动失败、未到READY：guard child_exit/exit0、315.487717s、group_reaped=true，但iteration0、0有效梯度、无checkpoint/R4 close，评测未启动。首RGB/云因bag run id mismatch被R3拒收，无点云bootstrap。训练run ID被混作FIX采集身份，不能放宽来源校验；相机构造实际.cuda路径已走，计1触CUDA阶段/315.487717s，唯一训练机会已使用，不能用剩余额度补跑。

独审MCP pw1hwo exit0但空稿；有限续接69bduk exit0交正式审查，Hydrogen会话0bfd0aa6-70cd-4277-bd6a-3cdde96c630c，输入为已核记录。Architect最终checkpoint已交，撤销本次可启动条件签收。无后台，私有master loopback54095/PGID16592已清理；无评测或自动补跑。

[Host report](../../../../docs/graduation/oxf_full_b1_r1_host_attempt_report.md) · [Host independent review](../../../../docs/graduation/oxf_full_b1_r1_host_attempt_review.md) · [Final Architect](../../../../docs/arch/oxf_full_b1_r2_checkpoint.md) · [Pending CPU card](../../../../docs/graduation/oxf_full_b1_startup_intake.md)。下文0CUDA/预算未耗均是原CPU准备时点历史，不能覆盖本次1阶段消耗。Status仍closed_limited。

## Original CPU closure record (retained)

- Goal: G7。Question: FIX全窗seed1/GATE-on TB-1静态单臂的in23距22dB与out105质量如何？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_r1_prereg.md)。原B1全合同，正常退出/可恢复、真实梯度终点与源时/隔离对账，in23主/out105泛化/all128参考，单seed不判22dB目标通过。
- Architect: [landing](../../../../docs/arch/oxf_full_b1_r1_landing.md)已交；[轮末checkpoint](../../../../docs/arch/oxf_full_b1_r1_checkpoint.md)为refactor-needed/CPU preparation stopped；实际评测闭环未完成。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-19 / 2026-11-20 (host-attempt addendum; CPU closure 2026-11-19 retained)
- Plan: [R1](../../../../plan.md#oxf-full-b1-r1)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r1_before_20261119.md)。
- Resource: GPU训练≤480墙秒＋评测≤180墙秒，合计≤660s/≤2触CUDA阶段，含失败、不补跑。

## Roles and actual tools

实际独立Hydrogen Coder85313约16min、25271约9min均限时exit3；原CPU准备窗口约12:00→12:26 UTC。独立Hydrogen80921 exit0完成审查；审查时未包含后到的梯度名册候选/参数声明，Architect随后已补记这些实物。当前无后台、0 CUDA，未训练，480＋180=660s/≤2阶段GPU预算未消耗。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_r1_prereg.md)
- [CPU-FIX independent review](../../../../docs/graduation/oxf_b1_cpu_fix_review.md)
- [Planner report](../../../../docs/graduation/oxf_full_b1_r1_report.md) · [Review](../../../../docs/graduation/oxf_full_b1_r1_review.md) · [Checkpoint](../../../../docs/arch/oxf_full_b1_r1_checkpoint.md)
- Frozen input: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`
- Working copy builder: `cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py`
- Raw: new independent B1-R1 run under `output/cross_dataset/oxford_spires/runs/`.

## Facts / interpretation / unknowns

OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。 已批GPU额度未消耗，下一CPU卡待审；不自动新工作。

## Launch ledger

2026-11-19 UTC：Architect landing已交；独立Hydrogen Coder通道85313运行，仅CPU接线准备，0CUDA，Reviewer未派发。

2026-11-19 UTC final: 实际独立Hydrogen Coder85313约16min、25271约9min均限时exit3；原CPU准备窗口约12:00→12:26 UTC。独立Hydrogen80921 exit0完成审查；审查时未包含后到的梯度名册候选/参数声明，Architect随后已补记这些实物。当前无后台、0 CUDA，未训练，480＋180=660s/≤2阶段GPU预算未消耗。

2026-11-20 UTC host ledger: 02:22:47唯一训练release，guard315.487717s/exit0、未READY；1CUDA，优化0/评测0，无补跑，master已清。独审MCP pw1hwo exit0但空稿；有限续接69bduk exit0交正式审查，Hydrogen会话0bfd0aa6-70cd-4277-bd6a-3cdde96c630c，输入为已核记录。Architect最终checkpoint已交，撤销本次可启动条件签收。无后台，私有master loopback54095/PGID16592已清理；无评测或自动补跑。
