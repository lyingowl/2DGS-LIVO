# EDGE-MAP-R1 工程检查

判定为 waiver：训练文件增加 4 行（7532→7536），主训练函数减少 2 行（3061→3059），增加一个默认关闭且带 [EDGE-MAP-R1, experimental] 标签的开关和一个独立工具模块。实验门槛在单种子上达到，开关保留 experimental。CPU 测试覆盖排序与并列、无可信图、关闭路径、归一化、梯度与训练接线，Phase A 的 B/D/G 检查通过。实际入参与训练配置差异独立复核通过。[工程落点](edge_map_r1_landing.md)
