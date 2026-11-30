# Current workflow — Neon独立托管

本说明服务当前执行，规范以[protocol](protocol.md#2a-current-approved-workflow-overlay--neon-stewardship)和用户批准的plan为准。

2026-11-22用户批准，立即生效：Antigravity Neon（实际模型`gemini-4-neon-high`）独立托管intake、审核与轮次放行；仅在已授权范围内自动推进低风险步骤。Neon标记关键节点并提交用户检查，至少包括首次宿主GPU、科学合同/指标/对照变化、预算变化及重大架构变化；用户检查放行前不得触GPU或执行相应关键动作。角色分离继续：Coder不得自审，科学Reviewer须独立于实现；Architect landing/code-health门、预注册、独审原稿和失败账本/历史留档全部保留。工具故障修复不能代替科学签收，实际模型/会话/缺席如实记录。

## 使用方式

每轮按[实验流程](protocol.md#3-round-lifecycle-closed-loop)向用户一次说明目标、改动、对照和预算。获批后推进到实验和结果审查，再用结果决定下一轮提案。面向用户的汇报用简明语言，先说明对项目目标的影响。

新请求先由Neon读取目标节点、已有授权与证据，完成intake或审核；授权范围内的低风险实施/文档步骤在既有门禁成立后可推进。首次宿主GPU、科学/预算/重大架构变化等关键节点须交用户检查，不能先执行再补签。Coder负责实现及证据，独立Reviewer负责科学审查，Architect负责落点和代码健康；Neon按实际独立角色接收证据并作轮次放行判断。

外部调用全部走subagents MCP，Neon精确模型ID为`gemini-4-neon-high`；只读审核设置read_only，需完整交付可用delivery_contract。不可将工具恢复/exit0当科学签收。

## 与只读技能的差异

`.agents/skills/research-workflow/SKILL.md`未改。该技能继续提供目标优先、Architect门、收口和链接检查步骤；当前独立托管者和低风险续行/关键节点检查规则由protocol新增覆盖层决定。旧版本协议已归档，不改历史模型或审查身份。
