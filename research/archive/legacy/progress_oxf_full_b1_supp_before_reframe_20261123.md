# OXF-FULL-B1-SUPP · CPU几何补充评测 — closed / measured

2026-11-23 UTC。用户明确批准关键停点预算，授权执行纯离线CPU几何补充评测（OXF-FULL-B1-SUPP）。

- **执行与资源**：纯CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34 秒，未超 ≤20 分钟预算（消耗 27.8%）；0 GPU、0 ROS、0 重新训练、0 重新渲染。
- **原R4判定保持**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 裁定永久保持，离线结果单列为补充测量。
- **双ROI几何实测闭合**：
  - `360s_full_window`：F1@0.10m = **0.5699**，中位数精度 **0.0637 m**，完成度中位数 **0.1025 m**；
  - `140s_frozen`：F1@0.10m = **0.5981**（较历史 0.3587 大幅跃升 +0.2394），中位数精度 **0.0631 m**，完成度中位数 **0.0912 m**。
- **超时物理瓶颈**：分段耗时证实反投影与体素降采样耗时 <13s，核心瓶颈为 cKDTree 双向查询净耗时 **320.80 秒**（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。
- **文书与闭环**：[报告](../../../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [独立审查](../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect检查点](../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md) · [dossier](../../experiments/closed/OXF-FULL-B1-SUPP/meta.md)。

无运行中后台进程，0 GPU。下一步：可选择推进 G8（Seeds 2 & 3 挂机均值）或进行论文结果分析与章节撰写。

[前状态及此前索引](progress_oxf_full_b1_r4_host_before_supp_20261123.md)。
