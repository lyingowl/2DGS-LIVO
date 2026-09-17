# T-S6-3 在线 ROS 闭环实验运行手册（用户执行）

**来源**：plan.md §12（E-S6，`8a9df88` 冻结；**2026-09-16 按 review.md §AV 修订**，门槛②口径冻结见 plan.md §12.1）；**执行者：用户**（需真实 FAST-LIVO2/ROS 环境）
**目的**：产出 H6 四项独立验收的原始数据（主循环 FPS / 动态更新频率 / 四发布者可消费性 / 显存峰值），
供 agent 在 `docs/stage6/s6_analysis.md` 判定。
**前置**：T-S6-0/T-S6-1 代码已交付（`docs/stage6/s6_full_protocol_history.md`）；ROS Noetic + 已编译的
FAST-LIVO2 工作区；`gs_env`；RTX 3060 6 GB。

## 0. 协议修订已由 Planner 确认（2026-09-16）

plan §12 的 T-S6-3 三终端命令有两处执行缺口（详见 `s6_full_protocol_history.md` §5）：

1. **缺动态门控开关**：不传 `--dynamic_mask_from_residual --dynamic_mask_from_depth` 时
   `dynamic_voxel_map.update()` 从不被调用（离线 smoke 实测 `voxel_cells=0`），门槛②必为 0。
   本手册的命令**已补上**这两个开关。**Planner 已同意该修订**（`s6_full_protocol_history.md` §6A.2 第 1 项）。
2. **缺 FAST-LIVO2 节点**：`train_slam.py` 订阅的是 FAST-LIVO2 派生话题，必须同时运行 FAST-LIVO2。
   本手册用 5 终端流程。**Planner 已同意该修订**（§6A.2 第 3 项）。

**请按本手册执行，不要再使用 plan §12 早期草稿的三终端命令**（其 bag 文件名 `dynamic01_2026.bag` 不存在）。

**门槛②的计数口径已冻结为 `voxel_source_hz`**（`voxel_update_hz` 不得用于门槛②判定，只作主循环吞吐的
交叉检查）。目标区间 8–12 Hz 本身标为**「待定依据」**——`docs/metrics_protocol.md §4` 未给出 10 Hz 的
推导依据，因此本轮数据的用途是判定该区间能否被本平台达成。**请勿事后挑选窗口使中位数落进区间**：
窗口必须在稳态段连续取 ≥60 秒。

**其他须知**：
- 显存不再有硬性上限，但**必须回传 `gpu_mem.csv` 实测峰值**（原 plan 的 5.8 GB 阈值无依据，已作废）。
- 请同时记录 FAST-LIVO2 的 HEAD commit 与 `git status` dirty 摘要（S0.1 记录其为 dirty 树，
  `LIVMapper.cpp` 净增约 139 行；仅有 HEAD commit 不足以复现运行时状态）。
- `calib_yaml` 路径存疑：本手册用 `config/pinhole_m3dgr.yaml`，S0.1 记录为
  `config/camera_pinhole_m3dgr.yaml`。请以实际启动为准，并把落盘的 `slam_cfg.json` 一并回传。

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

**校定路径已核对（2026-09-16，agent）**：本仓库 `config/pinhole_m3dgr.yaml` 与 FAST-LIVO2
`config/camera_pinhole_m3dgr.yaml` 的内参值一致（fx=607.79772949218、fy=607.83526613281、
cx=328.79772949218、cy=245.53321838378，640×480；FAST-LIVO2 侧含 `scale: 0.5`），是同一相机的
两种文件写法。仍请以 `slam_cfg.json` 落盘的有效内参为准并随 run 回传。

### 终端 A/B 附加：provenance 采集（在终端 B 起来后、开始回放前执行一次）

```bash
source /opt/ros/noetic/setup.bash
RAW=docs/stage6/s6_run001_raw_results          # run002 改为 s6_run002_raw_results
mkdir -p "$RAW"

# 1) FAST-LIVO2 运行时代码状态（HEAD 不足，必须带 dirty 摘要）
FL=/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2
{ echo "== git rev-parse HEAD =="; git -C "$FL" rev-parse HEAD; \
  echo "== git status --short (head -30) =="; git -C "$FL" status --short | head -30; } > "$RAW/fastlivo2_git.txt"

# 2) ROS 参数快照（含 /use_sim_time 与各节点命名空间参数）
rosparam dump "$RAW/ros_params.yaml"

# 3) 时钟与话题清单
{ echo "== /use_sim_time =="; rosparam get /use_sim_time; \
  echo "== rosnode list =="; rosnode list; \
  echo "== rostopic list =="; rostopic list; } > "$RAW/ros_graph.txt"
```

> `/use_sim_time` 是节点启动时读取的；若中途修改不会生效。请对 FAST-LIVO2 节点与 `train_slam.py`
> 节点分别确认其实际取值（`rosnode list` 找到节点名后 `rosparam get /<node>/use_sim_time`，
> 全局值见 `ros_graph.txt`）。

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

等待日志出现 `Waiting for first point cloud...`（**只等这一步**，随后立即启动终端 C；若照字面等到
`Data flowing` 再播 bag 会互相等待）。
（`--dynamic_mask_from_residual/from_depth` 为 §0 修订项；`--fps_*` 为 T-S6-0 参数。）

### 终端 C：回放 D-01 bag（在 D 出现 "Waiting for first point cloud" 后立即开始）

```bash
source /opt/ros/noetic/setup.bash
# 变体 1（sim，plan §12 要求；需先 rosparam set /use_sim_time true）：
rosbag play --clock -d 3 /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
# 变体 2（wall-clock，S0.1 模式）：去掉 --clock，且不设置 /use_sim_time
```

> plan §12 写的是 `dynamic01_2026.bag`；磁盘实际文件为
> `datasets/Dynamic01.bag`（S0.1 provenance 一致），本手册按实际路径执行并登记该差异。
> 2026-09-17 起 sim 变体可用（CameraProvider stale 门控已随 `/use_sim_time` 切换时钟，见
> `s6_full_protocol_history.md` §6D）；两种变体不得在同一轮混用。

### 终端 E：监控与记录（T1 起**同窗并行**，review §AW P1）

```bash
source /opt/ros/noetic/setup.bash
RAW=docs/stage6/s6_run001_raw_results   # run002 改目录名
mkdir -p "$RAW" && cd "$RAW"
T1=$(date +%s); echo "T1=$T1" | tee monitor_status.txt

# 四话题 hz：并行启动（每话题 ≥30 s，超时返回码 124 属预期）
for t in render render_gt lidar_overlay dynamic_voxels; do
  ( echo "=== /slam_2dgs/$t ===" > _hz_$t.log; \
    timeout 45 rostopic hz /slam_2dgs/$t >> _hz_$t.log 2>&1; \
    echo "rc=$? end=$(date +%s)" >> _hz_$t.log ) &
done

# 四话题 header（每话题 10 条，≥3 条才有判定效力；图像话题约 3 s/条）
for t in render render_gt lidar_overlay dynamic_voxels; do
  ( echo "=== /slam_2dgs/$t ===" > _stamp_$t.log; \
    timeout 45 rostopic echo -n 10 /slam_2dgs/$t/header >> _stamp_$t.log 2>&1; \
    echo "rc=$? end=$(date +%s)" >> _stamp_$t.log ) &
done

# TF 片段
( timeout 15 rostopic echo -n 40 /tf | grep -E "frame_id|child_frame_id" > _tf.log 2>&1 ) &

# 显存 1 Hz 采样（限时覆盖整个窗口，避免阻塞后续命令）
timeout 150 nvidia-smi --query-gpu=timestamp,memory.used --format=csv -l 1 > gpu_mem.csv &

# rviz（另开窗口）：订阅四个话题 + TF
rviz
wait          # 等并行监控全部结束（约 45 s）
cat _hz_*.log > rostopic_hz.txt; cat _stamp_*.log > stamp_check.txt
cp _tf.log tf_check.txt; rosrun tf view_frames >> tf_check.txt 2>&1
```

> 所有监控从 T1 起在同一固定窗口内并行，`monitor_status.json` 记录每项命令/起止/返回码；
> **不要**串行跑四次 hz（约 140 s）后再采显存，否则显存覆盖不到早先窗口。

**测量窗口（预注册，不得事后挑选）**：

1. 以终端 D 日志出现 `Data flowing. Starting training loop.` 的时刻为 T0；
2. T0 后先稳定 ≥10 s（丢弃启动瞬态），用 `date +%s` 记录稳态窗口起点 **T1（Unix epoch 秒）**，
   写入 `run_notes.md`；
3. 从 T1 起连续采集 **≥90 s**（`gpu_mem.csv`、`rostopic hz`、FPS/voxel 日志持续写入）；
4. 分析窗口 = T1 起第一个 ≥60 s 的连续片段（固定起点、固定长度，**不得回看挑选**）；
5. run001 与 run002 的窗口长度、时钟变体、命令必须一致，并在 `run_notes.md` 记录两轮的 T0/T1/结束时间。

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
| `fastlivo2_git.txt` | FAST-LIVO2 HEAD + dirty 摘要（plan §12 要求） | 终端 A/B 附加 |
| `ros_params.yaml` | `rosparam dump`（含 `/use_sim_time` 与节点参数） | 终端 A/B 附加 |
| `ros_graph.txt` | `/use_sim_time`、`rosnode list`、`rostopic list` | 终端 A/B 附加 |
| `tf_check.txt` | `/tf` frame_id/child_frame_id 片段 + `view_frames` 输出 | 终端 E |

（前九项为 plan §12 的必交清单；后四项为 provenance 附加，缺失时对应结论只能记"无结论/不可归因"。）

## 3. 停止顺序与重复实验

1. 停止终端 C（bag 播放结束或 Ctrl-C）→ 2. 终端 D Ctrl-C（触发 `[FPS] final` 与文件收尾）→
3. 终端 B Ctrl-C → 4. 终端 A Ctrl-C。
5. **重复第二轮**：同一 bag、同一命令，输出改为 `output/s6/run002`、原始数据存
   `docs/stage6/s6_run002_raw_results/`（门槛要求两次四项指标波动 <10%）。

## 4. agent 将如何判定（供用户自查）

| 门槛 | 判定数据源 |
|------|------------|
| ① 主循环 FPS ≥30（≥60 s） | `fps_log.csv` 的 `fps` 列（≥60 s 稳态窗口内中位数） |
| ② 动态更新频率 | **口径已冻结 = `fps_log.csv` 的 `voxel_source_hz` 列**（plan §12.1；`loss_log.csv` 同名字段作交叉核对）。目标区间 8–12 Hz 标「待定依据」，本轮数据用于判定该区间能否被本平台达成。`voxel_update_hz` 只作主循环吞吐的交叉检查，**不用于门槛②** |
| ③ 四发布者可消费 | `rostopic_hz.txt`（>0）、`stamp_check.txt`（stamp 单调、`dynamic_voxels.frame_id=camera_init`）、rviz 截图 |
| ④ 显存 | `gpu_mem.csv` 的 `memory.used` 峰值 —— **只要不 OOM 即不判失败**；峰值须与离线基线（1159–1373 MiB）比较并在 `s6_analysis.md` 中归因 |
| 删除频率 | `loss_log.csv` 的 `voxel_expired_total` 相邻差分 —— **本阶段只报告，不设阈值** |
| 可重复性 | run001 vs run002 四项波动 <10%（`voxel_source_hz` 按两次 run 同窗口长度的中位数比较） |

**不要**在测量期间运行训练/评估等其他 GPU 任务，避免污染 FPS 与显存。

**窗口纪律**：分析窗口必须在稳态段连续取值 ≥60 秒，**不得**为了凑进 8–12 Hz 而回看挑选片段。

## 5. 异常记录要求

- 若出现 NaN/崩溃/OOM/发布者异常，请把终端输出原样保存并在 `run_notes.md` 标注发生时间。
- 若 TF 链路在本次运行缺失或与 S0.1（`camera_init`→`aft_mapped`）不同，记录
  `rostopic list | grep tf`、`rosrun tf view_frames`（若可用）与 `rostopic echo /tf` 片段。
- 若 `--clock`/`use_sim_time` 引发时间跳变或节点异常，立即记录并切到变体 2 重跑。
- 若 `voxel_source_hz` 长时间贴近 ~20 Hz 上界而非落入目标区间，**照常记录，不要调参或改窗口**。
  该上界与在线 `lidar_cloud_ts` 未赋值有关（见 `s6_full_protocol_history.md` §6A.3），
  需实测数据来判断是口径问题还是性能问题，事后调参会破坏判定。
- 请同时记录 FAST-LIVO2 的 `git rev-parse HEAD` 与 `git status --short` 输出前 30 行。
