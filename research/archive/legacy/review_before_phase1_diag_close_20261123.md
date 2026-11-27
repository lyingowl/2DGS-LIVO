# Review.md snapshot before PHASE1-DIAG closure (2026-11-23 UTC)

## 最近一轮 (OXF-FULL-B1-SUPP CPU 几何补充评测)

OXF-FULL-B1-SUPP closed / measured。经独立只读审查，正式裁定 **`ACCEPT_SUPPLEMENTAL_MEASUREMENT`**。 [正式审稿](../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md)。

- **输入与资源闭环**：用户明确批准；纯 CPU 运行 333.34s，未超 ≤20min（1200s）预算；严格只读复用 R4 真实 248 份深度与名册，原 180s exit124 超时与 PARTIAL 裁定永久保持，独立目录落盘不覆盖。
- **几何基线确立**：
  - 360s 全窗：`F1@0.10m = 0.5699`，中位数精度 `0.0637 m`，完成度中位数 `0.1025 m`；
  - 140s 历史窗：`F1@0.10m = 0.5981`（较历史 0.3587 显著跃升 +0.2394，精度中位 `0.0631 m`）；
- **超时物理瓶颈**：分段耗时实测证实反投影与体素降采样 <13s，核心瓶颈为 cKDTree 双向查询净耗时 **320.80 秒**（360s 窗 211.41s + 140s 窗 109.39s），原 180s 看门狗必然超时。
- **状态**：0 GPU、无运行中任务。下一步：可选推进 G8（Seeds 2 & 3 挂机）或论文结果对账撰写。

[此前索引](review_oxf_full_b1_supp_before_close_20261123.md)。
