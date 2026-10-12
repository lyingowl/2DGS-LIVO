# T-S6-3 run notes（rb_g4_003）

- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；
  原始可视化（rviz 截图）仍建议人工复核。
- 日期：2026-10-12 19:56:14
- 时钟模式：sim（/use_sim_time=true + rosbag --clock）
- FAST-LIVO2 同机：是（已启动 /laserMapping）
- 回放 bag：/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
- bag sha256：a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0
- T0（Data flowing，epoch）：1791806191.7293532
- T1（稳态起点，epoch）：1791806201.7397454
- 结束（epoch）：1791806335.257704
- 测量配置：stabilize=10s, measure=120s, hz=45s, stamps=45.0s（并行同窗）
- FAST-LIVO2 provenance：fastlivo2_git.txt（HEAD+status+完整 diff）、fastlivo2_untracked.txt（未跟踪配置内容+sha256）
- GS provenance：gs_git.txt；参数快照（训练节点启动后）：ros_params.yaml
- 标定：config/pinhole_m3dgr.yaml（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）
- 命令：`cd /home/zcyf/Project/2d-gaussian-splatting && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m /home/zcyf/Project/2d-gaussian-splatting/output/s6/rb_g4_003 --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5 --verbose_slam_logs --enable_render_breakdown --use_exact_vectorized_dedup --eval_wall_sec 90 --test_iterations 999999999 --eval_wall_fast --use_epoch_dedup --enable_timing_detail --timing_detail_sample_every 4 --seed 0`
