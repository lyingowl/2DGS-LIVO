# B1-R1唯一宿主尝试 — 启动失败，closed_limited

2026-11-20 UTC最新：OXF-FULL-B1-R3已获用户批准，CPU≤20min。实际独立Hydrogen Coder job `job_1795142517617_uob021`已启动，限1130s；Architect身份接口落点准备中，独立Reviewer未派发。本轮无ROS/GPU，第二次宿主训练未授权；旧尝试1CUDA/315.487717s保留，不重置。 [预注册](../../../docs/graduation/oxf_full_b1_r3_prereg.md)。以下宿主尝试为已结案历史。

2026-11-20 UTC。[宿主报告](../../../docs/graduation/oxf_full_b1_r1_host_attempt_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r1_host_attempt_review.md) · [Architect最终checkpoint](../../../docs/arch/oxf_full_b1_r2_checkpoint.md)。

B1-R1唯一宿主尝试启动失败、未到READY：guard child_exit/exit0、315.487717s、group_reaped=true，但iteration0、0有效梯度、无checkpoint/R4 close，评测未启动。首RGB/云因bag run id mismatch被R3拒收，无点云bootstrap。训练run ID被混作FIX采集身份，不能放宽来源校验；相机构造实际.cuda路径已走，计1触CUDA阶段/315.487717s，唯一训练机会已使用，不能用剩余额度补跑。

独审MCP pw1hwo exit0但空稿；有限续接69bduk exit0交正式审查，Hydrogen会话0bfd0aa6-70cd-4277-bd6a-3cdde96c630c，输入为已核记录。Architect最终checkpoint已交，撤销本次可启动条件签收。无后台，私有master loopback54095/PGID16592已清理；无评测或自动补跑。

[R3批准CPU卡](../../../docs/graduation/oxf_full_b1_r3_prereg.md)现已登记/派发；≤20min分离训练身份与FIX源身份，以真实首图/云正反例核bootstrap/READY并核深度绑定语义。即便CPU通过，也不授权再次宿主训练；重跑须另批完整单次480+180与新鲜run。

[R1原CPU报告](../../../docs/graduation/oxf_full_b1_r1_report.md)与[R2 CPU独审](../../../docs/graduation/oxf_full_b1_r2_review.md)原件不改；[上一progress](progress_before_oxf_full_b1_host_close_20261120.md)。
