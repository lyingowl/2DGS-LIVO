# Experiment dossier: OXF-FULL-B1-SUPP

- Goal: G5（支持 G7）；几何基线测量与超时分段耗时归因。
- Status: closed
- Opened / closed (UTC): 2026-11-23 / 2026-11-23
- Architect: [checkpoint](../../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md)（核心 SLAM 文件零改动，纯独立 CPU 脚本调度）。
- Plan: [plan.md](../../../../plan.md#oxf-full-b1-supp)；[intake](../../../../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)。
- Resource: 纯 CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34s，未超 ≤20min（1200s）预算；0 GPU、0 ROS。

## Roles and actual tools

- 计划与用户授权：用户于 2026-11-22 本地（2026-11-23 UTC）书面批准关键节点启动（`"确认，开始执行"`）；
- Coder：执行 `cross_dataset/oxford_spires/oxf_full_b1/eval_b1_geometry_supplement.py` 采集耗时与指标；
- Reviewer：独立审查并出具 `docs/graduation/oxf_full_b1_geometry_supplement_review.md`，裁定 `ACCEPT_SUPPLEMENTAL_MEASUREMENT`；
- Architect：落盘检查点 `docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md`，证实核心文件 0 净增长。

## Facts / interpretation / unknowns

1. **原 R4 判定不推翻**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 裁定永久保留；本补充测量单列为独立离线基线。
2. **双 ROI 几何指标完全闭合**：
   - `360s_full_window`: F1@0.10m = 0.5699，精度中位数 0.0637m，完成度中位数 0.1025m；
   - `140s_frozen`: F1@0.10m = 0.5981（较历史 0.3587 大幅跃升 +0.2394），精度中位数 0.0631m，完成度中位数 0.0912m。
3. **物理瓶颈归因确立**：cKDTree 双向查询耗时达 320.80 秒（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。

## Links

[Report](../../../../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [Review](../../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect](../../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md) · [Intake](../../../../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)
