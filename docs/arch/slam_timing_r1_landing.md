# SLAM-TIMING-R1 · 计时入口

独立 Architect（Codex 6.1 Terra）确认，当前训练逻辑已读取开始延时，但命令行没有对应参数，默认 20 秒。只在现有 b7_profile 旁暴露此参数，帮助标记 experimental，默认仍为 20。保留 B7 的默认 200 次和现有 release plan、R4 完成账本。允许核心文件增长两行；training() 维持 3059 行。CPU 验证参数与计时边界。增加 1 个诊断开关，不改变训练算法。
