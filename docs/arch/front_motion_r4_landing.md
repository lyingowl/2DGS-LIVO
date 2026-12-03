# FRONT-MOTION-R4 落点

本轮只新增纯 CPU 离线诊断、盲判抽样与评测脚本（`scripts/front_motion_r4/`），严格保持 `0` 改动核心 SLAM 代码（`train_slam.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py` 及 `/home/zcyf/Project/FAST_LIVO2_ws` 与冻结 `A6` 均 `0` 修改，0 新增 CLI 参数）。

独立前端工作副本在 `output/graduation/front_motion_r4/ws` 编译 `front_replay`（沿用 `FRONT-MOTION-R2` 测量版源码与 `epochs.patch`），仅离线提取全新互斥验收时间窗 `D03-val4`、`D01-val4`、`D02-val4` 的 `Dboth` 投影与状态日志，不改变任何前端滤波参数或向后端回写候选结果。

函数复杂度约束：`scripts/front_motion_r4/*.py` 单函数行数严格 `<= 120` 行；结案前复核 `python3 research/tools/code_metrics.py` 与 `python3 research/tools/check_links.py`。
