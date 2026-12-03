# FRONT-BASE-R1 · 核验与复核记录

## 外部独立复核额度状态说明

- `codex_ask`（Codex CLI）于 2026-12-03 UTC 触发账户额度上限（需至 2026-12-08 恢复）；备选只读 `research` 子智能体（`flash` 模型，会话 `1fdb0461-b16b-45b9-9284-04983d8f0c7d`）亦返回 `RESOURCE_EXHAUSTED (429)`。因此本轮**如实记录缺少外部模型独立二审签字**，待外部配额恢复后可随时按只读脚本与归档 `summary.json` 补审。

## 已执行确定性自检与一致性核验

1. **`Dynamic02` 零估计器扰动校验**：`evaluate_base.py` 与 `test_base.py` 实测 `A_raw = 14.1393 vs 14.1473 cm`（差 `0.0080 cm`）、`B_lio = 13.7367 vs 13.7367 cm`（差 `0.00002 cm`）、`C_th150 = 13.8878 vs 13.8820 cm`（差 `0.0058 cm`），全部满足 `<= 0.05 cm` 预注册校验；`diag.patch` 仅记录 `ptpl_list_` 残差与 `error/patch_size_total` 统计并扩展 `front_replay.cpp` 袋读取格式，未改动 `voxel_map.cpp` 或 `vio.cpp` 任何更新公式与门控判定。
2. **报告全表与 `summary.json` 程序化交叉核验**：逐行核验 `front_base_r1_report.md` 中 18 组实验的 `ate_cm`、`delta_vs_raw_pct`、`ate_lever_cm`、`rpe_world_1s_cm`、`rpe_1s_deg`、`LIO/VIO` 帧数及延迟分位数、空帧数与残差尾部分布与 `research/experiments/closed/FRONT-BASE-R1/summary.json` 完全一致；`Dynamic03` 自由 3D 拟合非物理 `l_z = −87.07 cm` 与 `Oxford` 小偏置均已显式标明不作外参口径。
3. **单元与工程健康门**：`test_base.py`（`5/5 OK`）、`code_metrics.py`（`train_slam.py=7544`, `training()=3059`, `flags=278`, `0` 核心改动）、`check_links.py`（`0` 新增库内断链）及 `pgrep`（`0` 残留 ROS/回放进程）全部通过。
