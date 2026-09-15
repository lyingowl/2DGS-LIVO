# s6_run001_raw_results：T-S6-3 原始数据回传目录（run001）

请按 `docs/stage6/s6_runbook_t_s6_3.md` 执行 run001 后，把以下文件放入本目录（不要改名）。
run002 请放入 `docs/stage6/s6_run002_raw_results/`（同构）。

## 必交文件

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

## `run_notes.md` 模板（请复制填写）

```text
运行编号：run001
日期与本地时间（起/止）：
ROS 时钟模式：模拟时钟（/use_sim_time=true + rosbag --clock） / wall-clock（S0.1 模式）
bag 实际路径：
FAST-LIVO2 launch 与 commit（若可查）：
train_slam.py 命令（原样粘贴）：
稳定测量窗口（起/止，应 ≥90 s）：
异常现象（时间 + 现象；无则写"无"）：
其他说明：
```

## 分析前置条件

- agent 收到 run001 + run002 全部文件后才出 `docs/stage6/s6_analysis.md`；
- 缺任一必交文件或测量窗口 <60 s 时，对应指标记为"数据不足/无结论"，不强行判定；
- 若时钟模式为 wall-clock（偏离 plan §12 的模拟时钟要求），在分析中登记为范围限制。
