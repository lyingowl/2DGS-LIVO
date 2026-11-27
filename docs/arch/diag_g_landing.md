# Architect landing note — DIAG-G — 2026-11-23 UTC

**工程落点结论：批准纯只读 CPU 诊断落点，核心 SLAM 源码零改动、零新增 CLI flag。**

1. **变更范围与隔离**：
   - 脚本与结果仅允许写入独立输出目录 `output/graduation/diag_g/`；
   - 严禁修改核心 SLAM 文件或既有冻结 checkpoint；
   - Checkpoint 仅在 CPU 上以 `torch.load(..., map_location="cpu", weights_only=False)` 只读反序列化。
2. **代码健康基线（`python3 research/tools/code_metrics.py`）**：
   - `train_slam.py`: 7339 行, 241 flags, `training()` 3109 行；其余核心文件与 `diag_b_landing.md` 一致。
   - 目标：轮末净增长严格为 `0`。
3. **运行约束**：`CUDA_VISIBLE_DEVICES=""`，0 GPU、0 ROS。
