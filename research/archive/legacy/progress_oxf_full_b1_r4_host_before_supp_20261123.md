# OXF-FULL-B1-R4 host — closed_limited / PARTIAL (Snapshot before OXF-FULL-B1-SUPP)

R4真实宿主 closed_limited / PARTIAL。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；单seed组合效果，不判数据集达标或单因素收益。双ROI几何not_measured (timeout)，原180s未过、不重裁、不补跑。 [报告](../../../docs/graduation/oxf_full_b1_r4_host_result.md) · [独审](../../../docs/graduation/oxf_full_b1_r4_host_result_review.md)。

Neon首次rur6lf 300s超时无稿；定点54qc6a exit0/91s，会话a9d40f3b-fe3e-4213-a1a6-dedf67546e41，基于提供的已核实物摘录正式接受受限NVS与PARTIAL裁定，未独立重查仓库/主机。训练/评测/私有master均已退出，无运行中代理或后端进程，不再动GPU。watchdog零泄漏限其监控范围。

额外20min CPU几何补评由Neon裁定为预算关键节点，必须等待用户批准。仅提待审草案，不登记新实验或执行；原run与180s失败裁定保持。 [待审卡](../../../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)。

[前状态及此前索引](progress_oxf_full_b1_r4_host_before_close_20261122.md)。
