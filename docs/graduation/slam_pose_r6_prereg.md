# SLAM-POSE-R6 · D02 地图辅助旁路定位

G10。用户批准在同一轮完成定位、速度、画质、资源及因果隔离检查。固定 D02（`derived_dynamic02.bag`，11,196 条消息）、`seed=1`、140 秒 1×、冻结 BDG、500 点写入门槛、FAST-LIVO2 原始里程计（`pose_chain=imu_fastlivo`），保持 `--pose_refine_mode off` 与边缘加权关闭，硬件维持 `100 W / 1455 MHz` 与 `6144 MiB` 限制。

两组对照：`d02_baseline`（默认配置）对 `d02_sidecar`（仅新增 `--map_loc_sidecar`）。旁路线程在留出隔离确认后（`not is_test_frame`），利用 ~20 Hz 非留出帧跟踪二维特征，但仅在 ≥2 个历史已准入训练关键帧上同时满足因果激光深度一致与模块 D 静态可信度 `q_hat` 门控时才晋升为静态三维路标；每个已准入训练关键帧先使用历史路标（`max_landmark_source_ts < source_ts`）以原始位姿为初值执行 PnP-RANSAC 与 Trust-Region 有界精修，不满足门槛时完整回退原始 FAST-LIVO2 位姿，再将当前帧观测入库。修正只导出旁路轨迹与逐帧账本，绝不回写前端、`cam.R/T`、高斯地图、调度器或训练 RNG。

晋级须同时满足：（1）两组共同源时间戳（纳入全部回退帧）上，相对 `D02_GT.tum`（`max_dt=0.02 s`，尺度固定 SE(3) Umeyama 对齐）平移 ATE RMSE 相对降低 ≥5%（另附共用原始对齐矩阵敏感性核查）；鉴于 D02 关键帧间隔 ≥1.43 s 导致 `rpe_delta_sec=1.0 s` 仅匹配 3 对，主 RPE 口径采用 `rpe_delta_sec=2.0 s`（要求有效配对 ≥50 对），平移与旋转 RPE RMSE 均不增加（同步报告 `1.0 s` 参考）；（2）[ready, ready+140s) 经完成账本复核的训练更新率下降 ≤10%；（3）同一 fixed40 留出集全图平均 PSNR 下降 ≤0.10 dB；（4）整卡峰值显存 ≤6144 MiB（0 OOM）、留出隔离 clean（0 泄漏）、`max_landmark_source_ts < source_ts` 且 `trajectory_refined.tum` 与 `trajectory_raw_odom.tum` 完全一致（零回写）。`cred_d2` P95（上限 20 ms）作为运行诊断一并记录比较，不因单臂超限中断配对评测；所有失败或负结果原样留档。两组含训练与 fixed40 评测在单个 `systemd --user` 服务内完成，GPU 总预算 ≤18 分钟（1080 秒），并由独立只读复核与代码健康检查收口。
