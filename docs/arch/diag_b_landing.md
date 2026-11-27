# Architect landing note — DIAG-B (`DIAG-B0`) — 2026-11-23 UTC

**工程落点结论：批准纯只读 CPU 诊断落点，核心 SLAM 源码零改动、零新增 CLI flag。**

1. **变更范围与隔离**：
   - 脚本与结果仅允许写入独立输出目录 `output/graduation/diag_b/`；
   - 严禁修改 `train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、`replay_bridge.py`、`scene/gaussian_model.py`、`gaussian_renderer/__init__.py` 及 `output/stage_sota/gs_a6/source/repo`；
   - 允许以只读方式 import `utils.forgetting_strata` 计算统一口径的 `distance_sec` 与 `aggregate_strata`。
2. **代码健康基线（`python3 research/tools/code_metrics.py`）**：
   - `train_slam.py`: 7339 行, 241 flags, `training()` 3109 行
   - `ros_bridge.py`: 1319 行
   - `replay_bridge.py`: 967 行
   - `scene/__init__.py`: 2201 行
   - `scene/gaussian_model.py`: 1285 行
   - 目标：轮末净增长严格为 `0`。
3. **运行约束**：`CUDA_VISIBLE_DEVICES=""`，0 GPU、0 ROS、0 数据重写。
