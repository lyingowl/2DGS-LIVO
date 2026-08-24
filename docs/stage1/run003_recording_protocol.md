# run_003 录制协议（用户执行，plan.md §7.11.6 T0）

> 本实验需要真实 ROS 运行时（FAST-LIVO2 + rosbag play + GPU），按项目协议由用户执行。
> Coder 已完成录制链路修复与永久计数器；本文件给出可复现命令、监控要点与验收门槛。

## 0. 前置状态

- 修复代码已合入工作树（见 commit：`[T0]` 系列）：
  - `ros_bridge.py`：pc_callback 计数器 + 满队丢弃告警 + `[SLAMDataBridge][PC_STATS]` 心跳；
  - `scene/__init__.py`：录制先于 min_new_points 过滤；消费线程异常加固（不再静默死亡）；`[PointCloudProvider][PC_STATS]` 心跳；
  - 回归测试 `scripts/test_recording_counters.py` 已通过（CPU）。
- 输入 bag：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`（175.16 s）。
- 与 run_002 同 bag、同标定（`config/pinhole_m3dgr.yaml`），不设 `--replay_start_keyframe` 等回放参数。

## 1. 命令（三个终端）

```bash
# 终端 1
roscore

# 终端 2（FAST-LIVO2，与 S0.1 相同的 dirty 工作树与 launch）
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false 2>&1 | tee /tmp/run003_fastlivo.log

# 终端 3（本项目录制；先启动等待数据，再播放 bag）
conda activate gs_env
cd /home/zcyf/Project/2d-gaussian-splatting
python train_slam.py -s dummy -m output/record_run_v3 \
  --record_replay_dir output/record_run_v3/recordings/run_003 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --window_size 64 --seed 0 --iterations 2000000000 \
  2>&1 | tee /tmp/run003_record.log
# 待日志出现 "Bridge Initialized" 后，另开终端 4 播放：
rosbag play /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
# bag 播完后（约 175 s），在终端 3 Ctrl-C 结束训练与录制
```

说明：`iterations` 给极大值仅为保持在线模式持续运行到手动停止；录制产物只依赖 `--record_replay_dir`。若你上次录制使用了其他窗口/迭代参数，可沿用原参数——录制完整性不受这些参数影响（本次修复点均在其之前/独立执行）。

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
