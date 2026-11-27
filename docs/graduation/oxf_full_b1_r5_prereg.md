# OXF-FULL-B1-R5 — approved CPU entry closure

2026-11-22 UTC。用户批准[原收口卡](oxf_full_b1_r4_closure_intake.md)及立即生效的[Neon工作流](../../research/protocol.md#2a-current-approved-workflow-overlay--neon-stewardship)。科学/预算合同保持，仅审核托管按新规则生效。

**G7 · OXF-FULL-B1-R5，用户已批准，CPU≤15分钟。** 沿用已审 R3 身份分离和现有 R4 入口，验收[独审](oxf_full_b1_r4_review.md)所列放行缺口。不改科学配置、训练预算或冻结输入；不启动 ROS/CUDA。

先在评测 guard 前要求 release_plan 和 guard_status 存在、真实 run ID 与 FIX 来源一致、训练 guard 正常退出并回收进程组、终端 watermark 合法、READY/闭合 R4/终端 checkpoint 缺一拒收。按独审补上候选 replay 不一致与 source ID 混用拒绝；正例用新 run，负例分别缺一个控制文件或停止状态无效，均以实际 shell 的可观察结果裁定，不只检查源码。

将入口正反例与重型指标耗时分开：用 CPU 渲染替身和很小的 TLS 正例验证同一入口从 prepare 到最终汇总，仍保留 128 官方 UID、150 梯度相机、双 ROI、真实 180 s guard 退出记录；用已有 128 图真实 CPU LPIPS 日志作分项证据（不当 GPU 性能）。若重型原 fixture 能在上限内收尾，也可直接交完整结果。针对 scope 新增的停止路径必须实测；不放宽宿主 LPIPS/TLS 口径。验收需落盘 JSON、命令和正常退出/后代回收，另交 Architect 与按新工作流的独立Neon定点审核。未通过不触 GPU；本卡已获CPU批准；过门后既有条件480+180秒/两阶段额度仍须由Neon标记首次宿主GPU关键节点并提交用户检查，检查前不触GPU。R1 失败 run 不覆盖，不补跑。

## Roles and artifacts

Neon独立托管intake/审核/轮次放行，实际模型`gemini-4-neon-high`；Coder与Reviewer保持独立，Architect门保留，当前均未派发。CPU≤15min，不ROS/CUDA，不重跑旧失败run；实际首次宿主GPU为用户检查关键节点。报告`docs/graduation/oxf_full_b1_r5_report.md`、独审`docs/graduation/oxf_full_b1_r5_review.md`及完整CPU JSON/命令/退出记录；不将局部日志当最终通过。
