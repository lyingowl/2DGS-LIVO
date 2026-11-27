# Architect checkpoint — OXF-FULL-B1-SUPP (CPU 几何补充) — 2026-11-23 UTC

**工程结论：CPU 几何补充评测脚本与输出目录闭合，核心 SLAM 代码零改动。**
依据用户批准及 [intake卡](../graduation/oxf_full_b1_geometry_supplement_intake.md)，执行 [eval_b1_geometry_supplement.py](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_geometry_supplement.py)。

1. **接口与变更隔离**：
   - 核心 SLAM 目录（`train_slam.py`、`ros_bridge.py`、`replay_bridge.py`、`scene/`、`gaussian_renderer/`）**零修改**；
   - 既有 `oxford_eval_geometry.py`、`geometry_eval.py` **零修改**（通过 python 运行时函数计时包装，不改动已有代码字节）；
   - 新增评估调度脚本 `cross_dataset/oxford_spires/oxf_full_b1/eval_b1_geometry_supplement.py`；
   - 输出独立写入 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_geometry_supplement/`，未覆盖原宿主 R4 的 `eval_b1/` 目录；
   - 显卡隔离：`CUDA_VISIBLE_DEVICES=""`，0 GPU 消耗，0 ROS 节点。

2. **代码健康与度量**：
   - 运行 `python research/tools/code_metrics.py`：
     - `train_slam.py`: 7339 行, 241 flags, `training()` 3109 行
     - `ros_bridge.py`: 1319 行
     - `replay_bridge.py`: 967 行
     - `scene/__init__.py`: 2201 行
     - `scene/gaussian_model.py`: 1285 行
     - 全部核心文件与基线指标完全一致，净增长为 0。

3. **产物验证与闭环**：
   - 输入：`20261122T_oxf_full_b1_r4/eval_b1/nvs_and_depth/admitted_depth` 下 248 份 NPZ，`gradient_roster.json` 248 项，`references_360s.json`，`references_140s.json`；
   - 产物：`geometry_360s/geometry_metrics.json`、`geometry_360s/recon_surface_tls_voxel002.npy`、`geometry_140s/geometry_metrics.json`、`geometry_140s/recon_surface_tls_voxel002.npy`、`supplement_summary.json`；
   - 全部产物落盘完整，状态标记为 `measured`，未测项清零。
