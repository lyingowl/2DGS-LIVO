# s6_run001_raw_results：T-S6-3 原始数据回传目录（run001）

请按 `docs/stage6/s6_runbook_t_s6_3.md` 执行 run001 后，把以下文件放入本目录（不要改名）。
run002 请放入 `docs/stage6/s6_run002_raw_results/`（同构）。

## 必交文件（plan §12 九项）

| 文件 | 说明 |
|------|------|
| `train_stdout.log` | 终端 D 完整 stdout（含 `[FPS]` 周期行与 `[FPS] final`） |
| `fps_log.csv` | 从 `output/s6/run001/fps_log.csv` 拷贝（T-S6-0/T-S6-1 滚动指标） |
| `loss_log.csv` | 从 `output/s6/run001/loss_log.csv` 拷贝（含 `voxel_update_hz/voxel_source_hz/voxel_expired_total/voxel_cells`） |
| `slam_cfg.json` | 从 `output/s6/run001/slam_cfg.json` 拷贝 |
| `rostopic_hz.txt` | 四个 `/slam_2dgs/*` 发布者各自的 `rostopic hz` 输出（每话题 ≥30 s） |
| `stamp_check.txt` | 四个发布者 `header` 的 `rostopic echo -n 10` 输出（stamp/seq/frame_id） |
| `gpu_mem.csv` | `nvidia-smi --query-gpu=timestamp,memory.used --format=csv -l 1` 的输出 |
| `rviz_screenshot.png` | rviz 中四话题 + TF 的可视化截图 |
| `run_notes.md` | 手填记录，模板见下 |

## provenance 附加（缺失时相关结论只能记"无结论/不可归因"）

| 文件 | 说明 |
|------|------|
| `fastlivo2_git.txt` | FAST-LIVO2 工作区 `git rev-parse HEAD` + `git status --short` 前 30 行 |
| `ros_params.yaml` | `rosparam dump`（含 `/use_sim_time` 与各节点参数） |
| `ros_graph.txt` | `/use_sim_time`、`rosnode list`、`rostopic list` |
| `tf_check.txt` | `/tf` 的 frame_id/child_frame_id 片段 + `view_frames` 输出 |

## `run_notes.md` 模板（请复制填写）

```text
运行编号：run001
日期与本地时间（T0 出现 Data flowing / T1 稳态起点 / 结束）：

时钟模式（二选一，必须与 run002 一致）：
  [ ] 变体 1 模拟时钟：/use_sim_time=true + rosbag --clock
  [ ] 变体 2 wall-clock：/use_sim_time 未设置，rosbag 不加 --clock
/use_sim_time 实际取值（全局）：
/use_sim_time（FAST-LIVO2 节点，节点名：      ）：
/use_sim_time（train_slam 节点，节点名：      ）：

bag 实际路径：
FAST-LIVO2 HEAD commit：
FAST-LIVO2 dirty 文件摘要（见 fastlivo2_git.txt）：
train_slam.py 命令（原样粘贴）：
标定路径（train_slam 使用）：
标定路径（FAST-LIVO2 launch 使用）：
slam_cfg.json 落盘有效内参（fx/fy/cx/cy）与图像尺寸：

稳态测量窗口：T1 =            （Unix epoch 秒，`date +%s`）；结束 =            ；连续时长 =      s（须 ≥90 s）
run001 与 run002 窗口长度/时钟变体是否一致（执行 run002 后填写）：

异常现象（时间 + 现象；无则写"无"）：
其他说明：
```

## 分析前置条件

- agent 收到 run001 + run002 全部必交文件后才出 `docs/stage6/s6_analysis.md`；
- 缺任一必交文件或测量窗口 <60 s 时，对应指标记为"数据不足/无结论"，不强行判定；
- 若时钟模式为 wall-clock（偏离 plan §12 的模拟时钟要求），在分析中登记为范围限制；
- 门槛②口径已冻结为 `voxel_source_hz`（plan §12.1），从 `fps_log.csv` 的 `voxel_source_hz` 列按
  run_notes 的 T1（Unix epoch 秒）固定起点取 ≥60 s 窗口，不得事后挑选窗口；`loss_log.csv` 同名字段
  作交叉核对。
