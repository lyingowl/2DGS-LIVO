# FRONT-MOTION-R3 · closed_limited

2026-12-03 UTC，G10，CPU。保持原相机位姿估计、LR-ASPP 人体轮廓、运动阈值与遮挡保护不变，仅将背景深度参照改为局部深度平滑（最小 P90−P10）、`20×20` 空间分散且跨帧对应可靠（双向 LK + PnP 重投影 `≤2.0 px`）的表面采样。`D03-diag` 与 `D02-diag` `old` 分支逐点 100% 复现 `FRONT-MOTION-R2`；独立编译副本回放 `Dynamic03.1jirJw`（190 s, exit 0）与 `Dynamic01.bCMrvh`（65 s, exit 0），`D03-new`（距 R1 >2.0 s, 0 重叠）与 `D01-new`（距 MASK-R2 >1.1 s, 0 重叠）分别抽取 48 点盲判后评分。

结果：背景参照显著改善（`D03-diag` 中位 `22→70` 对、`F14` 补回 9 个运动点并保留 `F15` 区域 3；`D03-new` 中位 `35.5→66` 对、轴向检出 `6/41→16/41`），但未通过独立验收：`D03-new` 联合门 `32/41`（`13/19` 区域）少于 `old` 的 `33/41`（`14/19` 区域，因 `F42-R1 P46` 在 `new_bg_pairs=9<15` 时触发 R2 回退阻断了 `two=True`），`D01-new` 轴向 `0/29`（联合 `19/29 = 65.5% < 2/3`），`D02-diag P25` 伪位移未消（`|dz|=0.259 > 0.109 m`）。Codex 只读复核（`medium`）前两次 170/180 s 超时，第三次精简复核 62 s 完成并确认计数与暂缓试跑结论。不晋级定位试跑。[报告](../../../../docs/graduation/front_motion_r3_report.md) · [复核](../../../../docs/graduation/front_motion_r3_review.md)
