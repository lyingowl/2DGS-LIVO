# T-S6-3 run notes（tm4_wrefresh_s0）

- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；
  原始可视化（rviz 截图）仍建议人工复核。
- 日期：2026-10-17 01:34:24
- 时钟模式：sim（/use_sim_time=true + rosbag --clock）
- FAST-LIVO2 同机：是（已启动 /laserMapping）
- 回放 bag：/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
- bag sha256：a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0
- T-S6-R3-Q0 帧标识探针：`frame_identity_probe.jsonl`（诊断专用，默认 OFF；记录每关键帧 uid/ts/header_ts/recv_ts/lidar_cloud_ts/图像 MD5 及 drop/flush 事件）
- T-S6-R3-Q0 keyframe 录制：`--record_replay_dir replay`（`replay_manifest.jsonl` 已归档；原始 npz 在 output/ 下，未入 git）
- T-S6-R3-Q1 序贯评测：`--prequential_eval`（window=32，mask_dir=<none: full-only>）；`prequential_eval.csv` / `prequential_uid_map.csv` / `prequential_window_summary.csv` 已归档
- T0（Data flowing，epoch）：1792172082.7702713
- T1（稳态起点，epoch）：1792172087.7736495
- 结束（epoch）：1792172246.3264048
- 测量配置：stabilize=5.0s, measure=145.0s, hz=60.0s, stamps=45.0s（并行同窗）
- FAST-LIVO2 provenance：fastlivo2_git.txt（HEAD+status+完整 diff）、fastlivo2_untracked.txt（未跟踪配置内容+sha256）
- GS provenance：gs_git.txt；参数快照（训练节点启动后）：ros_params.yaml
- 标定：config/pinhole_m3dgr.yaml（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）
- 命令：`cd /home/zcyf/Project/2d-gaussian-splatting && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m /home/zcyf/Project/2d-gaussian-splatting/output/s6/tm4_wrefresh_s0 --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id tm4_wrefresh_s0 --prequential_eval --prequential_window_size 32 --prequential_run_id tm4_wrefresh_s0 --record_replay_dir replay --loop_dedup --eval_wall_sec 30 60 90 120 --test_iterations 999999999 --seed 0 --opacity_reset_value 0.1 --eval_frames_csv --eval_full_window --eval_skip_lpips --final_reeval --frame_lifecycle_csv --window_evict_by_updates --frame_lifecycle_run_id tm4_wrefresh_s0`
