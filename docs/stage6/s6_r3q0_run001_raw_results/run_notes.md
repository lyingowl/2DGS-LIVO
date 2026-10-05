# T-S6-3 run notes（r3q0_run001）

- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；
  原始可视化（rviz 截图）仍建议人工复核。
- 日期：2026-10-05 16:48:40
- 时钟模式：sim（/use_sim_time=true + rosbag --clock）
- FAST-LIVO2 同机：是（已启动 /laserMapping）
- 回放 bag：/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag
- bag sha256：a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0
- T-S6-R3-Q0 帧标识探针：`frame_identity_probe.jsonl`（诊断专用，默认 OFF；记录每关键帧 uid/ts/header_ts/recv_ts/lidar_cloud_ts/图像 MD5 及 drop/flush 事件）
- T-S6-R3-Q0 keyframe 录制：`--record_replay_dir replay`（`replay_manifest.jsonl` 已归档；原始 npz 在 output/ 下，未入 git）
- T0（Data flowing，epoch）：1791190139.4581513
- T1（稳态起点，epoch）：1791190149.4666934
- 结束（epoch）：1791190283.0104556
- 测量配置：stabilize=10s, measure=120s, hz=45s, stamps=45.0s（并行同窗）
- FAST-LIVO2 provenance：fastlivo2_git.txt（HEAD+status+完整 diff）、fastlivo2_untracked.txt（未跟踪配置内容+sha256）
- GS provenance：gs_git.txt；参数快照（训练节点启动后）：ros_params.yaml
- 标定：config/pinhole_m3dgr.yaml（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）
- 命令：`cd /home/zcyf/Project/2d-gaussian-splatting && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m /home/zcyf/Project/2d-gaussian-splatting/output/s6/r3q0_run001 --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5 --frame_identity_probe_path frame_identity_probe.jsonl --frame_identity_probe_run_id r3q0_run001 --record_replay_dir replay`
