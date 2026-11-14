# Graduation：纠正接口草案

依据 plan §6 与 [独审](../graduation/execution_review_codex.md)。仅下一轮 CPU 接口草案，不授权实验；旧产物保留。

`AcceptedTrainObservation` 必含实际准入事件 ID、train 身份、source/receive/decision 时钟及各自来源、cloud/点 ID、K、图像尺寸、w2c、其逆、单帧 LiDAR 返回与有效域、候选拒绝原因及生成器版本。不得重抽0.7Hz帧冒充准入，不得用全部深度点冒充被拒候选。缺来源时停止真实科学评分，synthetic 仅验证工程。

统一列向量：`p_c=R_cw p_w+t_cw`，`p_w=R_cw.T(p_c-t_cw)`；禁止同一 pose 同时充当正反变换。0.10 m 体素仅作索引，桶内保留独立点簇与 candidate ID；归属还须欧氏距离≤0.10 m。独立票按准入帧去重，重复云不得增票；晋升须三帧及至少一对基线≥0.10 m或转角≥5°，无框不单独证明静态。

`observe(event)` 按单调 source 时间处理，先结算到期候选再消费当前证据。TTL=10 s，迟到/未来记录不得改过去决定；首次终态永久写入流式审计，后续同位置观测须明确新候选身份。`finalize` 只封存未决状态，不利用全段未来支持重新判决。

射线检验只用同一有效射线：`z_observed-z_candidate>max(0.15m,0.03*z_candidate)` 才是穿透证据，至少两独立观测；近处返回为遮挡，缺返回为 unknown。禁止邻域最小深度冒充该射线。不证明类别，不删既有地图点。

条目与字节门在分配前检查，50000 条或128 MiB任一先到即停止摄入或记 `expired_unknown`。字节账覆盖候选、簇索引、历史、seen 集与缓冲；日志流式落盘，不在内存无限积累终态。内存界不可证明则标未证；另报RSS基线/增量及分配器开销。

`score(frozen_decisions, labels)` 与观察 API 隔离：核验图像身份、时间、K/pose、可见性与遮挡；边界/多义对应记 unscorable。标签仅离线评分，不回流决策。

CPU 反例：非恒等 SE3 正反投影；同体素不同物体不合票；两帧不可晋升；TTL后/迟到支持不复活；前景遮挡不可 reject；远表面两射线才反证；容量与字节门强制触发；标签注入禁止。

P2另需独立 `source_stamp→pose_state_id` 及发布时间映射来源，当前不接前端、不拟合补戳，缺证保留 NA。P0-G 导出预测法向/深度通常需 GPU；导出不能生成独立表面真值，同源 LiDAR 只能检验一致性。
