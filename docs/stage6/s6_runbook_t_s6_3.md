# T-S6-3 在线 ROS 闭环实验运行手册（用户执行）

**来源**：plan.md §12（E-S6，`8a9df88` 冻结）；**执行者：用户**（需真实 FAST-LIVO2/ROS 环境）
**目的**：产出 H6 四项独立验收的原始数据（主循环 FPS / 动态更新频率 / 四发布者可消费性 / 显存峰值），
供 agent 在 `docs/stage6/s6_analysis.md` 判定。
**前置**：T-S6-0/T-S6-1 代码已交付（`docs/stage6/s6_full_protocol_history.md`）；ROS Noetic + 已编译的
FAST-LIVO2 工作区；`gs_env`；RTX 3060 6 GB。

## 0. 协议修订待确认（Planner 注意）

plan §12 的 T-S6-3 三终端命令有两处执行缺口（详见 `s6_full_protocol_history.md` §5）：

1. **缺动态门控开关**：不传 `--dynamic_mask_from_residual --dynamic_mask_from_depth` 时
   `dynamic_voxel_map.update()` 从不被调用（离线 smoke 实测 `voxel_cells=0`），门槛②必为 0。
   本手册的命令**已补上**这两个开关，标注为"待 Planner 确认的修订"。
2. **缺 FAST-LIVO2 节点**：`train_slam.py` 订阅的是 FAST-LIVO2 派生话题，必须同时运行 FAST-LIVO2。
   本手册用 5 终端流程。

若 Planner 不同意修订 1，请按 plan 原命令执行并在记录中注明"动态体素路径未启用"。

## 1. 终端与启动顺序

### 终端 A：roscore

```bash
source /opt/ros/noetic/setup.bash
roscore
```

**时钟模式选择**（plan 要求模拟时钟；S0.1 实测 `--clock` 被忽略，因为所有节点未设
`/use_sim_time`）：

- **变体 1（模拟时钟，plan 字面要求）**：在 roscore 起来后、启动任何其他节点前执行
  `rosparam set /use_sim_time true`；终端 C 用 `rosbag play --clock`。
- **变体 2（wall-clock，S0.1 已验证）**：不设 `/use_sim_time`；`rosbag play` 不加 `--clock`。
- **记录实际使用的变体**；若变体 1 下 FAST-LIVO2 无法初始化，改用变体 2 并在记录中标为偏差。

### 终端 B：FAST-LIVO2（派生话题源）

```bash
source /opt/ros/noetic/setup.bash
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false
```

等其完成初始化（日志出现 `Initialize` / 等待数据），再进入终端 D。

### 终端 D：train_slam.py（在线闭环，先启动等待数据）

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
conda activate gs_env
export ROS_HOSTNAME=127.0.0.1
export ROS_MASTER_URI=http://127.0.0.1:11311
mkdir -p output/s6/run001
python -u train_slam.py -s dummy -m output/s6/run001 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and \
  --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels \
  --fps_log_interval_sec 5 --fps_window_sec 5 \
  2>&1 | tee output/s6/run001/train_stdout.log
```

等待日志出现 `Waiting for first point cloud...` → `Data flowing. Starting training loop.`。
（`--dynamic_mask_from_residual/from_depth` 为 §0 修订项；`--fps_*` 为 T-S6-0 参数。）

### 终端 C：回放 D-01 bag（在 D 启动后再开始）

```bash
source /opt/ros/noetic/setup.bash
# 变体 1：rosbag play --clock -d 3 <bag>
rosbag play -d 3 /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
```

> plan §12 写的是 `dynamic01_2026.bag`；磁盘实际文件为
> `datasets/Dynamic01.bag`（S0.1 provenance 一致），本手册按实际路径执行并登记该差异。

### 终端 E：监控与记录（与 C/D 并行）

```bash
source /opt/ros/noetic/setup.bash
mkdir -p docs/stage6/s6_run001_raw_results
cd docs/stage6/s6_run001_raw_results

# 1) 四发布者实测频率（每话题至少 30 s，可用 timeout）
for t in render render_gt lidar_overlay dynamic_voxels; do
  echo "=== /slam_2dgs/$t ===" >> rostopic_hz.txt
  timeout 35 rostopic hz /slam_2dgs/$t >> rostopic_hz.txt 2>&1
done

# 2) 时间戳单调性与 frame_id（每话题 10 条）
for t in render render_gt lidar_overlay dynamic_voxels; do
  echo "=== /slam_2dgs/$t ===" >> stamp_check.txt
  timeout 20 rostopic echo -n 10 /slam_2dgs/$t/header >> stamp_check.txt 2>&1
done

# 3) 显存 1 Hz 采样（跑完整测量窗口）
nvidia-smi --query-gpu=timestamp,memory.used --format=csv -l 1 > gpu_mem.csv

# 4) rviz（另开窗口）：订阅四个话题 + TF，确认无花屏/黑屏、点云与图像对齐
rviz
```

**测量窗口**：FAST-LIVO2 初始化 + GS bootstrap 完成后，稳定运行 **≥90 s**（分析取其中 ≥60 s
连续稳定窗），再停止记录。

## 2. 每轮需保存的原始文件（run001；run002 同构）

保存到 `docs/stage6/s6_run001_raw_results/`：

| 文件 | 内容 | 来源 |
|------|------|------|
| `train_stdout.log` | 完整 stdout（含 `[FPS]` 周期行） | 终端 D 的 tee |
| `fps_log.csv` | 滚动 FPS/voxel 指标（T-S6-0/T-S6-1） | `output/s6/run001/fps_log.csv` |
| `loss_log.csv` | 训练日志（含 voxel 四字段） | `output/s6/run001/loss_log.csv` |
| `slam_cfg.json` | 实际配置（供 agent 核对参数） | `output/s6/run001/slam_cfg.json` |
| `rostopic_hz.txt` | 四发布者 `rostopic hz` 输出 | 终端 E |
| `stamp_check.txt` | 四发布者 `header`（seq/stamp/frame_id） | 终端 E |
| `gpu_mem.csv` | 显存 1 Hz 采样 | 终端 E |
| `rviz_screenshot.png` | 四话题+TF 可视化截图 | 终端 E |
| `run_notes.md` | 起止时间、时钟变体、bag 路径、异常现象 | 用户手填 |

## 3. 停止顺序与重复实验

1. 停止终端 C（bag 播放结束或 Ctrl-C）→ 2. 终端 D Ctrl-C（触发 `[FPS] final` 与文件收尾）→
3. 终端 B Ctrl-C → 4. 终端 A Ctrl-C。
5. **重复第二轮**：同一 bag、同一命令，输出改为 `output/s6/run002`、原始数据存
   `docs/stage6/s6_run002_raw_results/`（门槛要求两次四项指标波动 <10%）。

## 4. agent 将如何判定（供用户自查）

| 门槛 | 判定数据源 |
|------|------------|
| ① 主循环 FPS ≥30（≥60 s） | `fps_log.csv` 的 `fps` 列（≥60 s 窗口内中位数） |
| ② 动态更新频率 8--12 Hz | `fps_log.csv`/`loss_log.csv` 的 `voxel_source_hz`（语义对应 LiDAR 源时间驱动；`voxel_update_hz` 为逐迭代调用率，需 Planner 确认口径，见 protocol history §3） |
| ③ 四发布者可消费 | `rostopic_hz.txt`（>0）、`stamp_check.txt`（stamp 单调、`dynamic_voxels.frame_id=camera_init`）、rviz 截图 |
| ④ 显存峰值 <5.8 GB | `gpu_mem.csv` 的 `memory.used` 峰值 |
| 可重复性 | run001 vs run002 四项波动 <10% |

**不要**在测量期间运行训练/评估等其他 GPU 任务，避免污染 FPS 与显存。

## 5. 异常记录要求

- 若出现 NaN/崩溃/OOM/发布者异常，请把终端输出原样保存并在 `run_notes.md` 标注发生时间。
- 若 TF 链路在本次运行缺失或与 S0.1（`camera_init`→`aft_mapped`）不同，记录
  `rostopic list | grep tf`、`rosrun tf view_frames`（若可用）与 `rostopic echo /tf` 片段。
- 若 `--clock`/`use_sim_time` 引发时间跳变或节点异常，立即记录并切到变体 2 重跑。
