# run_003 录制协议（用户执行，plan.md §7.11.6 T0）

> 本实验需要真实 ROS 运行时（FAST-LIVO2 + rosbag play + GPU），按项目协议由用户执行。
> Coder 已完成录制链路修复与永久计数器；本文件给出可复现命令、监控要点与验收门槛。

## 0. 前置状态

- **（2026-08-24 新增）环境前置检查（两项都必须通过，否则录制必败）：**
  1. CUDA 可用：`python3 -c "import ctypes; print(ctypes.CDLL('libcuda.so.1').cuInit(0))"` 必须输出 `0`。
     若输出 999：`sudo rmmod nvidia_uvm && sudo modprobe nvidia_uvm`，仍失败则重启机器
     （2026-08-24 曾因此导致 5 次录制尝试全部失败，详见 output/record_run_v3/STATUS_FAILED_CUDA.md）。
  2. 所有 ROS 相关命令（roslaunch / train_slam / rosbag play / rostopic）统一使用：
     `export ROS_HOSTNAME=127.0.0.1 ROS_MASTER_URI=http://127.0.0.1:11311`
     主机名解析歧义会使 rospy 订阅者收不到任何消息而 roscpp 正常（当日实测 probe 计数 0→2597）。
  3. **每次重录前必须完全重启 FAST-LIVO2**：同一进程第二次播放同一 bag 会触发 IMU 时间回环保护，
     requestTopic 一律拒绝（实测返回 `[0,'imu loop back, offset: ...']`）。
- 修复代码已合入工作树（见 commit：`[T0]` 系列）：
  - `ros_bridge.py`：pc_callback 计数器 + 满队丢弃告警 + `[SLAMDataBridge][PC_STATS]` 心跳；
  - `scene/__init__.py`：录制先于 min_new_points 过滤；消费线程异常加固（不再静默死亡）；`[PointCloudProvider][PC_STATS]` 心跳；
  - `train_slam.py`：online 启动等待超时 60s→300s（torch 冷导入波动 + rosbag 起播延迟）；
  - 回归测试 `scripts/test_recording_counters.py` 已通过（CPU）。
- 输入 bag：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`（175.16 s）。
- 与 run_002 同 bag、同标定（`config/pinhole_m3dgr.yaml`），不设 `--replay_start_keyframe` 等回放参数。
- **路径注意**：`--record_replay_dir` 用相对路径时会拼接在 `-m` 目录下；为避免嵌套，
  建议直接传绝对路径（见 §1 命令）。

## 1. 命令（三个终端）

```bash
# 终端 1
export ROS_HOSTNAME=127.0.0.1 ROS_MASTER_URI=http://127.0.0.1:11311
roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false 2>&1 | tee /tmp/run003_fastlivo.log

# 终端 2（本项目录制；先启动等待数据，再播放 bag；record_replay_dir 用绝对路径避免嵌套）
export ROS_HOSTNAME=127.0.0.1 ROS_MASTER_URI=http://127.0.0.1:11311
conda activate gs_env
cd /home/zcyf/Project/2d-gaussian-splatting
python -u train_slam.py -s dummy -m output/record_run_v3 \
  --record_replay_dir /home/zcyf/Project/2d-gaussian-splatting/output/record_run_v3/recordings/run_003 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --window_size 64 --seed 0 \
  --disable_pointcloud_sampling --freeze_map_after_bootstrap \
  2>&1 | tee /tmp/run003_record.log
# 后两个开关只卸载录制会话的在线扩图负载，保存发生在训练逻辑之前。
# 2026-08-26 实测：不加则 drop_full=4146、点云跨度仅 127.8s；加上后 drop_full=0、跨度 174.82s。

# 终端 3：待终端 2 出现 "Waiting for first point cloud" 后，立刻播放（train_slam 等待窗口 300 s）
rosbag play /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
# bag 播完后（约 175 s），在终端 2 Ctrl-C 结束训练与录制
```

## 2. 录制中监控（人工观察即可）

1. 每 ≥15 s 应出现一行 `[PointCloudProvider][PC_STATS] dq=... saved=... qsize=N`；
2. 若出现 `[SLAMDataBridge] pointcloud_queue full ... drop_full=` 频繁增长 → 队列饱和（记录现象即可，不中断）；
3. 若 `recv=` 停止增长而 FAST-LIVO2 终端仍在输出 → 发布端停发嫌疑（保留 `/tmp/run003_fastlivo.log`）；
4. 若 `dq=/saved=` 停滞而 `qsize=` 持续增大 → 消费停滞（新计数器会指明层级）；
5. 若出现 `cloud processing raised (thread kept alive)` → 单云异常但线程存活（这正是本次加固目标）。

## 3. 录制后由 Coder/脚本生成的产物

```bash
conda run -n gs_env python scripts/t0_run_coverage.py \
  output/record_run_v3/recordings/run_003 \
  output/S1_1_static_baseline/run003_coverage.json
```

## 4. 验收门槛（plan.md §7.11.6 T0，冻结值）

| # | 门槛 | 判定方式 |
|---|---|---|
| 1 | 点云流时间跨度 ≥ 170 s | run003_coverage.json 中首末云 ts 差 |
| 2 | 末 30 s 内点云数 > 0 | 同上（末 30 s 窗口计数） |
| 3 | `dt<=0.3 s` 的关键帧比例 ≥ 95% | summary.gates.dt_le_0.3s_ratio ≥ 0.95 |
| 4 | 全程无消费停摆迹象 | 日志中 `[PC_STATS]` 心跳连续、`dq=` 与 `saved=` 同步增长至录制结束 |
| 5 | 若仍截断 | 如实标记 T0 失败；**不得**把 run_002 截断段包装为可用 |

## 5. 回传清单

- `output/record_run_v3/recordings/run_003/`（keyframes/pointclouds/manifest.jsonl）
- `/tmp/run003_fastlivo.log`、`/tmp/run003_record.log`
- 录制起止 wall 时间、是否出现 §2 各现象的备注
