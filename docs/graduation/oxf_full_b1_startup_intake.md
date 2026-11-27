# B1 启动故障后续 CPU 步卡（待审批）

**G7 · 拟 OXF-FULL-B1-R3。** 基于[宿主真实尝试](oxf_full_b1_r1_host_attempt_report.md)，用 ≤20 分钟 CPU 验证 R3 与 replay 的源运行身份契约。不重录，不更换 FIX、训练参数、1× 或 360 源秒目标。保留失败 run，只用独立 CPU 临时目录，无 ROS/GPU，未登记新轮。

**最小改法。** Architect 首先确认训练/产物身份和冻结采集身份的两个字段分别在哪一层传递。优先保持输出 run ID 不变，以单独的显式字段将同一个 FIX 采集 ID 传给 causal bridge 和 R3 来源校验；严禁把 R3 期望置空、把 unknown 视作 train，或绕过 bootstrap 的过滤。若需改核心接口，仅在 Architect 批准的工作副本落地。核对深度绑定告警是否属于原基线已接受的 `skip`，如有真实行为差异先报告。

**通过门。** 使用实际生成配置、冻结首图/首云、真实 causal bridge→R3→Provider 的交接（只在 CUDA 写入点用标记清楚的 CPU 替身），正例应通过来源校验并走到 bootstrap/READY；错采集 ID、错 replay、held-out/unknown 仍拒收且不写训练缓存。明确错误不能只返回成功退出；验收至少要求调用者以 READY、测量停止状态和 checkpoint 判失败，不按退出码放行评测。保留现有评测/梯度证据，无关套件不重跑。交实际命令、正反例账本、Architect checkpoint 与独立 Hydrogen 审查。即便通过，本卡也不授权第二次宿主训练；如需再跑，另批完整的单次 480+180 s 额度与新鲜 run。
