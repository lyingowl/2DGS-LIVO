# Experiment dossier: OXF-FULL-B1

- Alias: OXF-FULL/B1
- Goal: G7。Question: FIX全窗replay上seed1 TB-1静态配置+GATE-on，in23距22dB及out105近黑/外推质量如何变化？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_prereg.md)。唯一新训练臂；CPU实际provider/cacher/replay隔离与物理来源链通过方可GPU，缺证停CPU。正常退出/恢复、实际梯度末时与last out对账；in23主/out105泛化/all128参考，单seed不判22dB目标通过。
- Architect: [landing](../../../../docs/arch/oxf_full_b1_landing.md)已接收；轮末checkpoint必需。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-19 / 2026-11-19
- Plan: [B1](../../../../plan.md#oxf-full-b1)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_before_20261119.md)。
- Resource: CPU准备≤30min；GPU训练≤420墙秒＋评测≤180墙秒，合计≤600s/≤2触CUDA阶段，含失败，不自动补跑。

## Roles and actual tools

实际Coder独立Hydrogen：12485权限无产出exit0，10185重试exit0并交CPU脚本/报告。独审66320 exit0初审；10296资格校验EOF exit1无稿；87069补审exit0。Architect landing早已交付，初审随附输入未含landing及来源抽样，补审已覆盖；不将初审材料缺失写成未做landing。额外猜想未外派，Planner依据Architect与独审取舍。无后台、0 CUDA。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_prereg.md)
- [Approved intake](../../../../docs/graduation/oxf_full_b1_baseline_intake.md)
- [Report](../../../../docs/graduation/oxf_full_b1_report.md) · [Review](../../../../docs/graduation/oxf_full_b1_review.md) · [Next CPU proposal](../../../../docs/graduation/oxf_full_b1_planner_synthesis.md)
- Frozen input: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`
- Raw artifacts: new independent B1 run under `output/cross_dataset/oxford_spires/runs/`.

## Facts / interpretation / unknowns

OXF-FULL-B1 closed_limited / CPU_NO_GO，未启动训练，不是训练失败。1x/360源秒计划释放READY+416.807294s，原420s仅余3.192706s，缺可靠初始化/收尾余量；10.592s为CPU索引实测参考，非物理下界。正式420+180≤600s/2阶段不改，候选450+180未批且不保证完成。 隔离证据仅真实bridge全量加载10,468事件与官方128 UID零交集＋合成provider/cache反例，不是全链PASS。来源27/27精确像素匹配为分层抽样；14云中2个尾部偏差未归因，1帧publication stamp缺失未闭环；这些异常不直接证明泄漏，unknown不得升级PASS。

## Launch ledger

2026-11-19 UTC：Architect landing已接收；独立Hydrogen Coder通道12485进入CPU准备，30min起算。GPU尚未启动，CPU隔离/来源门结果待交；Reviewer未派发。

2026-11-19 UTC final: 实际Coder独立Hydrogen：12485权限无产出exit0，10185重试exit0并交CPU脚本/报告。独审66320 exit0初审；10296资格校验EOF exit1无稿；87069补审exit0。Architect landing早已交付，初审随附输入未含landing及来源抽样，补审已覆盖；不将初审材料缺失写成未做landing。额外猜想未外派，Planner依据Architect与独审取舍。无后台、0 CUDA。 正式420/180原合同保留，0CUDA，CPU_NO_GO。
