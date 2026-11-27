# OXF-FULL-B1-R6 — closed / PASS_CPU_ENTRY_ONLY

OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。 [报告](../../../docs/graduation/oxf_full_b1_r6_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r6_review.md)。

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。R6结案时无后台、无ROS、0 CUDA；后续宿主状态见下文。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

2026-11-22 UTC，R4宿主结果reported：唯一训练467.669669s/exit0；评测179.959578s/exit124，两触CUDA阶段共647.629247s。真实NVS128、248唯一梯度相机与9624有效优化事件已交；双ROI均未出几何指标，完整合同未通过，原run不重试。训练/评测/私有master均已退出。独立Neon rur6lf正在审查，并裁定额外CPU补评属于托管范围还是预算关键停点；意见未交，不预记审查通过。

等待Neon正式独审及额外CPU补评范围裁决，当前不启动补评、不重训或重渲染。原180s评测未完成裁定保留，后续补评如获准也须分列，不改变ROI/F1口径或原run预算。

[前状态及此前索引](progress_oxf_full_b1_r6_before_close_20261122.md)。
