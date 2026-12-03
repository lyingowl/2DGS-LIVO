# FRONT-MOTION-R3 落点

本轮只新增纯 CPU 离线诊断与评测脚本（`scripts/front_motion_r3/`），不改动 2DGS 核心源码（`train_slam.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py` 均保持 0 修改，0 新增 CLI 参数）。

独立前端工作副本沿用 `FRONT-MOTION-R2` 的测量版源码、编译参数及 `epochs.patch`，仅提取新冻结时间窗的 `front_replay`（`Dboth`）投影与状态日志，不改变任何前端滤波参数或向后端回写候选结果。

开题核对：`code_metrics.py` 基线将在结案时复核；`scripts/front_motion_r3/` 仅存放本轮复算与对照脚本。
