# OXF-HOLE — closed / coverage-dominated

2026-11-18 UTC。[报告](../../../docs/graduation/oxf_hole_report.md) · [独审ACCEPT](../../../docs/graduation/oxf_hole_review.md) · [Architect ok](../../../docs/arch/oxf_hole_checkpoint.md)。

Gate1近黑掩码125/128达标；首/中/末三训练相机alpha掩码IoU均1。全部128帧2,690,940近黑像素中a无有效投影77.75%、b低累计不透明度22.18%、c高不透明度近黑0.07%，a+b99.93%；全体和达标帧敏感性均coverage-dominated。结论限冻结checkpoint近黑区域，不识别截断、准入或局部几何等上游原因；DOMAIN域归因仍not_measured。

Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。

Planner优先建议B0验证全窗可达，并探索新增准入相机对原out105支持0/105的几何变化；此探索不增加或替换B0原通过门。2026-11-18用户已批准独立B0，planned，CPU＋ROS一次派生含两臂共≤45min；Coder/独审分别独立AGY gemini-4-hydrogen-high，尚未派发。B1无GPU权限，A暂缓。 [B0待审草案](../../../docs/graduation/oxf_hole_planner_synthesis.md)。

[上一轮完整记录](progress_oxf_hole_before_close_20261118.md)；GATE/DOMAIN/OXF-ENTRY历史裁定和DEC-014主口径不变。
