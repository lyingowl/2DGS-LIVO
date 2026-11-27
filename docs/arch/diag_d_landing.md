# Architect landing note — DIAG-D — 2026-11-23 UTC

**工程落点结论：批准纯只读 CPU 诊断落点，核心 SLAM 源码零改动、零新增 CLI flag。**

1. **变更范围与隔离**：
   - 样本抽取与三臂离线评测脚本及产出全部置于 `output/graduation/diag_d/`；
   - 严禁修改核心 SLAM 文件及 `output/stage_sota/dyn_v1/` 既有冻结数据；
   - 评测参考 `detections.jsonl` 仅可在评价阶段读取，严禁流入检测器输入端。
2. **代码健康基线（`python3 research/tools/code_metrics.py`）**：
   - `train_slam.py`: 7339 行, 241 flags, `training()` 3109 行；其余核心文件保持不变。
   - 目标：轮末净增长严格为 `0`。
3. **运行约束**：纯 CPU（`rosbag` 抽取用系统 `/usr/bin/python3`，评测主脚本用 `CUDA_VISIBLE_DEVICES=""` + `gs_env`），0 GPU、0 ROS master。
