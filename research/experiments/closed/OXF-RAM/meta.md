# Experiment dossier: OXF-RAM

- Goal: G6。Question: 现有R1日志/前端配置/实现保留点/已有宿主时段记录能否归属RAM增长？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_ram_prereg.md)。仅现有证据离线对应；每项归属可追溯，缺采样明确unknown；不能将单MemAvailable触线或源码可能性当组件泄漏证明。
- Architect: 只读定位，不改代码/接口；[轮末checkpoint](../../../../docs/arch/oxf_ram_checkpoint.md) ok。
- Status: closed
- Opened / closed (UTC): 2026-11-18 / 2026-11-18
- Plan: [OXF-RAM](../../../../plan.md#oxf-ram)；[before snapshot](../../../archive/plan_history/plan_history_oxf_ram_before_20261118.md)。
- Resource: CPU只读≤20min；不读进程私有内容、不改系统、不启动ROS/前端、不重派生、不GPU/下载。超时交定位/unknown。

## Roles and actual tools

实际AGY gemini-4-hydrogen-high：Coder89254 read_file权限无稿、78973初稿、97711修订exit0；独审55095 read_file权限无稿、8919初审、41264点闭exit0。Architect ok；约12:43→12:54 UTC，20min内仅离线，Planner有只读检索，无新测量、无额外双猜想外发。全部任务结束，无后台。

## Links

- [Prereg](../../../../docs/graduation/oxf_ram_prereg.md)
- [Original card](../../../../docs/graduation/oxf_full_b0_r1_planner_synthesis.md)
- [Report](../../../../docs/graduation/oxf_ram_report.md) · [Review](../../../../docs/graduation/oxf_ram_review.md) · [Next proposal](../../../../docs/graduation/oxf_ram_planner_synthesis.md)
- Inputs: existing R1 logs, frontend config/retention implementation, existing host memory records for the same time window. No new samples/run.

## Facts / interpretation / unknowns

OXF-RAM closed：完成现有证据定位，组件物理RAM归属unknown。Sparse Map Size4733条、3638→95172为逻辑桶计数，不能折算物理RAM；MetaCache4096有界且驱逐14784、pending末值0不证明进程驻留或页缓存有界。缺起点/分进程PSS与匿名驻留/系统缓存脏页时序，单1GiB门命中不证明组件泄漏。 OXF-RAM-OBS仅待审批，B1禁止。

## Launch ledger

2026-11-18 UTC：独立Hydrogen新Coder只读通道89254运行，Reviewer未派发；无额外实验。

2026-11-18 UTC final: 实际AGY gemini-4-hydrogen-high：Coder89254 read_file权限无稿、78973初稿、97711修订exit0；独审55095 read_file权限无稿、8919初审、41264点闭exit0。Architect ok；约12:43→12:54 UTC，20min内仅离线，Planner有只读检索，无新测量、无额外双猜想外发。全部任务结束，无后台。
