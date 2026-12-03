# Architect Landing Note — FRONT-BASE-R1

- **实验编号**：`FRONT-BASE-R1`（`G10`，零语义双向闭环路线 Round 1：多序列 `FAST-LIVO2` 基线定位与残差拆解）
- **核心 SLAM 代码影响**：**`0` 行改动**（严禁修改 `train_slam.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py` 及 `/home/zcyf/Project/FAST_LIVO2_ws`）。
- **新增仓库落点**：
  - `scripts/front_base_r1/diag.patch`：施加在隔离编译副本 `output/graduation/front_base_r1/ws` 的只读诊断与通用袋回放补丁（支持 `CustomMsg`/`PointCloud2` 与 `CompressedImage`/`Image`，仅记录每帧 LIO `ptpl_list_` 残差分布与 VIO patch 光度误差分布，**不改变任何状态估计数值**）。
  - `scripts/front_base_r1/run_base.sh`：环回 `roscore`（端口 `17353`）隔离执行脚本。
  - `scripts/front_base_r1/evaluate_base.py`：统一 10 Hz 共同状态时钟下的 SE(3) Umeyama `ATE`、世界对齐 1 秒 `RPE`、6-DoF 旋转 `1 s RPE`、LIO/VIO 帧计数与零语义残差分布统计脚本（单函数 `<= 120` 行）。
  - `scripts/front_base_r1/test_base.py`：合成轨迹与残差解析单元测试（覆盖 6-DoF GT 与 position-only RTK GT 口径、零语义残差统计与 `Dynamic02` 复算校验）。
  - `scripts/front_base_r1/README.md`：隔离复算说明。
- **CLI 标志预算**：`0` 个新核心 SLAM CLI 标志（`train_slam.py` 维持 `7544` 行、`training()=3059`、`flags=278`）。
- **资源与隔离边界**：纯 CPU 隔离回放（`output/graduation/front_base_r1/`，环回 `roscore` 端口 `17353`，退出清理进程为 `0`），`0` GPU 占用，不写入原始仓库与旧实验目录。
- **Architect 结论**：`approve`（无核心路径扩张风险）。
