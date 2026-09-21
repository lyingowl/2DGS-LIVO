# T-S6-3 run notes（iso_w2）

- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；
  原始可视化（rviz 截图）仍建议人工复核。
- 日期：2026-09-21 09:49:57
- 时钟模式：sim（/use_sim_time=true + rosbag --clock）
- FAST-LIVO2 同机：否（T-S6-6 w2 无同机租户对照，未启动）
- 回放 bag：output/s6_iso/derived_w1.bag
- bag sha256：e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1
- 派生 bag（录制自 w1 同窗）：时长 146.0s，与 w3 的唯一差别是 FAST-LIVO2 是否在跑
- T0（Data flowing，epoch）：1789955414.1491659
- T1（稳态起点，epoch）：1789955424.1606321
- 结束（epoch）：1789955557.7550333
- 测量配置：stabilize=10s, measure=120s, hz=45s, stamps=45.0s（并行同窗）
- FAST-LIVO2 provenance：fastlivo2_git.txt（HEAD+status+完整 diff）、fastlivo2_untracked.txt（未跟踪配置内容+sha256）
- GS provenance：gs_git.txt；参数快照（训练节点启动后）：ros_params.yaml
- 标定：config/pinhole_m3dgr.yaml（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）
- 命令：`cd /home/zcyf/Project/2d-gaussian-splatting && conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m /home/zcyf/Project/2d-gaussian-splatting/output/s6/iso_w2 --calib_yaml config/pinhole_m3dgr.yaml --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --dynamic_voxel_frame_id camera_init --publish_dynamic_voxels --fps_log_interval_sec 5 --fps_window_sec 5 --verbose_slam_logs`
