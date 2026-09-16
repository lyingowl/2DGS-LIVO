# T-S6-3 run notes（run001）

- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；
  原始可视化（rviz 截图）仍建议人工复核。
- 日期：2026-09-16 21:39:05
- 时钟模式：wall-clock
- bag 路径：/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
- T0（Data flowing，epoch）：1789565962.1422625
- T1（稳态起点，epoch）：1789565972.1538398
- 结束（epoch）：1789566092.4863381
- 测量配置：stabilize=10s, measure=120s, hz=40s
- FAST-LIVO2 provenance：见 fastlivo2_git.txt
- `/use_sim_time`/节点/话题：见 ros_graph.txt；参数快照见 ros_params.yaml
- 标定：config/pinhole_m3dgr.yaml（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）
- 命令：`cd /home/zcyf/Project/2d-gaussian-splatting && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m /home/zcyf/Project/2d-gaussian-splatting/output/s6/run001 --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5`
