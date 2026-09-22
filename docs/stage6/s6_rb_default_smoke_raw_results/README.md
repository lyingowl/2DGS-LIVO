# R-1a 默认路径回归证据（s6_rb_default_smoke_raw_results）

**目的**（plan §12.6.2 R-1a）：验证三处热路径日志求值语义修复（`[gt]`/`[depth]`/
`[depth_source=multiframe]` 由 f-string 改为 `%` 惰性求值，**默认路径生效**）不改变
默认训练路径行为。

**运行**（2026-09-22 21:46，离线 replay，不传 `--enable_render_breakdown`）：

```bash
source /opt/ros/noetic/setup.bash
conda run --no-capture-output -n gs_env python -u train_slam.py \
    -s dummy -m output/s6/rb_default_smoke \
    --calib_yaml config/pinhole_m3dgr.yaml \
    --offline_replay_dir output/record_run_v3/recordings/run_003 \
    --replay_start_keyframe 0 --replay_max_keyframes 32 \
    --img_width 320 --img_height 240 --seed 0 \
    --iterations 300 --replay_ingest_every_n_iters 0 \
    --test_iterations 1000000 --save_iterations 1000000 --checkpoint_iterations 1000000 \
    --loss_log_interval 10 --verbose_slam_logs
```

**验证结果**：

| 检查项 | 结果 |
| --- | --- |
| 退出码 | 0（`Training complete.`） |
| `[gt]` 日志 | 2 条，例：`[gt] shape=torch.Size([3, 240, 320]) min=0.000 max=1.000 mean=0.447 dtype=torch.float32` |
| `[depth]` 日志 | 3 条，例：`[depth] surf_depth: min=0.871 max=5.826 lidar_depth: min=1.003 max=8.221 valid_ratio=0.015 occluded_ratio=0.002` |
| 异常/回溯/CUDA error | 0 处 |
| 训练迭代 | 300（`[TIMING_SUB]` 300 条） |
| `[TIMING_SUB]` 字段 | 仅 9 个基础子项 + `other` + `of_render`，无任何 breakdown 字段（例：`raster=5ms unpack=0ms lidarprep=12ms mask=61ms rgbloss=0ms psnr=17ms ssim=2ms reg=0ms depthloss=11ms other=1ms of_render=109ms`） |
| `loss_log.csv` 表头 | 9 个 `sub_*_sec` + `sub_other_sec`，无 `sub_sched_sec`…`sub_raster_gpu_sec`/`sub_sync_count`（`_SUB_SEGMENTS` 9 字段不变） |

**未验证项登记**：`[depth_source=multiframe]` 日志无法在本回归中触发——
`--depth_source multiframe_integrated` 在离线 replay 下于 `train_slam.py:2700`
触发预存在的设备不匹配（多帧积分器返回 CPU `lidar_depth`，与 CUDA
`render_pkg['rend_alpha']` 做 `&`），该行代码不在 T-S6-7b 的 diff 内，与本轮日志
求值修复无关。该单条日志的默认路径触发记为**未验证**，不默认通过。

**产物**：`train_stdout.log`（完整运行日志）、`loss_log.csv`（31 行）、`cfg_args`、
`convergence_report.json`；训练模型目录 `output/s6/rb_default_smoke/`（gitignored）。
