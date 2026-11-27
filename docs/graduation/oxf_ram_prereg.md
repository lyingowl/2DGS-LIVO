# OXF-RAM — approved read-only CPU preregistration

2026-11-18 UTC。用户批准原OXF-RAM卡，归属G6；仅20min CPU离线定位，不批准任何新运行或实施修复。


**问题/输入。** 在不新增运行的前提下，现有R1日志、前端配置和实现中的内存保留点、宿主已存在的该时段内存记录，能否将RAM增长归属到具体组件或机制？只读这些授权材料；不得读取进程私有内容。

**方法/判据。** 离线对应现有时间线，分别列观察、可归属依据和不可归属项。检查既有实现保留结构与释放条件，源码可能性不升级为运行归因。完成条件为每个归属判断有可追溯证据、缺采样明确unknown；若现有采样不足，交下次一次受控运行的最小观测方案，仅草案，不启动该运行。不能用MemAvailable单阈值命中推断组件内存泄漏。

**资源/停止。** CPU只读定位≤20min；不得改系统、启动ROS/前端、重派生、GPU、下载，或读取进程私有内容。到时交定位/未知；不为补证自动执行任何观测方案。输出拟`docs/graduation/oxf_ram_{report,review}.md`与小型证据表，不创建空产物。

**角色。** Coder与独立Reviewer分别AGY gemini-4-hydrogen-high独立新会话；未派发，额外外发无授权不派。用户现已批准并登记plan/goal_tree/INDEX；B1仍禁止。

## 执行记录与交付

Coder与独立Reviewer均Antigravity `gemini-4-hydrogen-high`，分别独立新会话，尚未派发。模型不可用请求决定、不自动替换。只写本卡报告/小型证据表，源码与既有日志只读；后续观测方案只是建议，必须另批。科学结论由独立Reviewer审查，Planner验收；轮末按protocol完成Architect checkpoint。
