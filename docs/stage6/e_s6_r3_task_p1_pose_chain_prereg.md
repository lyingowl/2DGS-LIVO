# E-S6-R3 Task-P1 预注册：训练相机位姿链是否缺 IMU←LiDAR 外参

状态：**已冻结（2026-10-11，用户裁定"冻结"，见 §9）**。起草 2026-10-11。
证据报告：`docs/stage6/e_s6_r3_pose_chain_p1_evidence.md`；前序核查：`docs/stage6/e_s6_r3_pose_chain_audit.md`。

## 1. 问题与实验定位

`ros_bridge.py` 默认把 FAST-LIVO2 `/aft_mapped_to_init`（IMU 位姿）当 LiDAR 位姿，相机位姿链为 `w2c = T_cl·inv(T_wi)`，缺 `T_li`（|t|=0.051088 m，R=I）。

第 1 步已找到**决定性文献证据**：M3DGR 官方 `calibration.md` 定义 `p_target = R·p_source + T`，其 `mid360 → camera` 行逐位等于本项目 `T_lidar_camera`（=FAST-LIVO2 `Rcl/Pcl`），且与 `camera→camera_imu`、`mid360→camera_imu` 两行闭环一致（残差 4.5e-7 m）。即 `Rcl/Pcl` 是 camera←LiDAR(MID-360)，同表 `mid360 → mid360_imu` 为 `[-0.011,-0.02329,0.04412]`、R=I，与 FAST-LIVO2 `extrinsic_T/R` 一致。

因此本实验作用是**验证**（确认修正链在训练效果上的方向与量级），不是"经验判别哪条链对"。哪条链几何正确由文献证据决定；实验无论结果如何都**不得**推翻该几何结论，只能回答"0.051 m 偏移对在线训练 held-out 质量的影响是否可测"。

## 2. 假设

- H-P1-0（零假设）：在 S1 配置下，`imu_fastlivo` 与 `lidar_legacy` 的 held-out PSNR 差不可与 run 间离散区分（优化器吸收/偏移对 320x240 渲染影响低于噪声）。
- H-P1-1：`imu_fastlivo` 的 held-out PSNR 在两对中均高于 `lidar_legacy`，且均值差超出离散判据（§5）。

## 3. 自变量与固定配置

唯一自变量：`scripts/s6_run_online.py --pose-chain {lidar_legacy, imu_fastlivo}`。
- A = `lidar_legacy`（默认，不向 train_slam 追加任何参数，命令与 rb_diag026 逐字相同）。
- B = `imu_fastlivo`（追加 `--pose_chain imu_fastlivo --pose_chain_fastlivo_config /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml`）。

其余与 S1 的 rb_diag026 一致（`docs/stage6/s6_rb_diag026_raw_results/s6_run_meta.json`、`scripts/s6_run_s1_pairs.sh`）：

```
conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
  --run-id <ID> --mode full --clock-mode sim --verbose-logs --render-breakdown \
  --epoch-dedup --seed 0 [--pose-chain imu_fastlivo]
```

- bag：Dynamic01.bag（sha256 `a32001be…7f0`），with_livo=true（FAST-LIVO2 在线运行），measure 120 s / stabilize 10 s / hz 45 s；calib `config/pinhole_m3dgr.yaml`；train_slam 默认 test_every=8、window 32、test_iterations 1000/5000/10000。
- 不开插桩：不加 `--timing-detail`、`--prep-call-detail`、`--frame-identity-probe`、`--prequential-eval`、`--record-replay`、`--use-masked-adam`。（`--verbose-logs --render-breakdown` 保留，与 026 一致；冻结时可裁定去掉，但须两臂同时去掉。）
- 仅在线路径：`--offline_replay_dir` 下 replay 位姿为录制时已算好的 w2c，`imu_fastlivo` 在 replay 下会被 train_slam 拒绝启动（见证据报告 §3）。

## 4. 顺序与样本

P 组 B-A-B-A 交错 2 对，同会话串行，GPU 独占（沿用 s6_run_s1_pairs.sh 的 nvidia-smi 与 6009 端口检查）：
`rb_p1_001(B) → rb_p1_002(A) → rb_p1_003(B) → rb_p1_004(A)`；对 0 = (001,002)，对 1 = (003,004)。
run ID 冻结时可改，但须事先登记。

## 5. 指标与判据

主要指标（`eval_log_full.csv` 实有列 `iteration,split,partition,l1,psnr,ssim,lpips,n_cameras,n_pixels`）：
- 固定检查点 iter1000，`split=test, partition=all` 的 PSNR / SSIM / LPIPS，逐对差 Δ = B − A。
- iter5000/10000 在 120 s 窗口内不可达（S1 各 run 完成 1770–1810 迭代），不作检查点。
- 次要登记：`partition=low/high` 的 PSNR 差；train/all 差（只描述）。
- 前置检查：两臂 test/all 的 `n_cameras` 须相等（S1 为 22）；不等时该对的配对差标为"帧集合不同"，仍登记但降级。

辅助指标：live 路径**无现成**深度/LiDAR 投影一致性度量（`lidar_depth_diagnostic_dir` 仅 replay 生效，train_slam.py:2103-2104）。本任务不新增度量，辅助项写"未做"。

离散度参考：S1 同臂两次基线 rb_diag026 vs rb_diag028 test/all PSNR 13.218 vs 13.047，差 0.171 dB；S1 两对差 −0.299 / +0.094 dB。

判据（预声明，冻结后不改）：
1. **可区分且支持 H-P1-1**：两对 ΔPSNR 均 > 0，且 min(ΔPSNR) > |ΔPSNR_对0 − ΔPSNR_对1| 且 mean(ΔPSNR) > 0.171 dB（S1 同臂基线差）。
2. **可区分但方向相反**：两对 ΔPSNR 均 < 0 且满足同样的量级条件 → 登记为"修正链在当前训练配置下质量更低"，**不得**据此宣称 legacy 链几何正确（几何正确性由 §1 文献证据决定）；触发反事实 R2。
3. **无法区分**：其余情形（方向不一致，或 |mean Δ| ≤ 两对差的离散度，或 ≤ 0.171 dB）。结论只写"0.051 m 偏移在此配置下对 iter1000 held-out PSNR 的影响低于 run 间噪声"，不得称某条链更好。
SSIM/LPIPS 只按方向登记，不单独作判据。

## 6. 反事实与停止条件

- R1：若结果"无法区分"，不得据此认为已归档 run 不受影响；只能说"在 iter1000 / 120 s 窗口下未测出"。
- R2：若 B 显著更差，候选解释（未验证，不写成原因）：LiDAR 深度监督/点云与另一误差（时间偏移 `img_time_offset`、去畸变）恰好部分抵消；评测相机与训练相机同链，不能用 train/test 差检验。须另立项，不在本任务内调参。
- R3：任一 run 启动失败、`train rc` 异常导致 eval_log_full 缺 iter1000 行，或 B 臂 `train_stdout.log` 未出现 `[pose_chain] imu_fastlivo: T_imu_lidar from fastlivo_config:` 一行，或 B 臂 `slam_cfg.json` 缺 `pose_chain=imu_fastlivo` 与 `pose_chain_T_imu_lidar` → 该 run 作废，按原 ID 加 `_retry` 重跑一次；第二次仍失败则停止并上报，不扩大样本。
- R4：A 臂 `slam_cfg.json` 须 `pose_chain=lidar_legacy` 且 train 命令不含 `--pose_chain`；否则作废。
- 停止：4 个 run 完成即停；不得因结果"无法区分"追加 run（追加须用户重新冻结）。

## 7. 边界

不改 loss/densify/采样/test_every/相机内参；不改 config/ 已有 yaml；不改 FAST-LIVO2；不改判 H6、不重开阶段 6、不入 `paper_evidence.md`。已归档 71 个 run 是否需要重跑或重新解读，不在本任务内裁定。

## 8. GPU 时长估算

S1 每 run 完整墙钟约 133.5 s（含 runner 启停约 2.5–3 min/run）。4 run ≈ 10–12 min；含一次可能的 retry ≈ 15 min。单块 RTX 3060，串行。

## 9. 冻结记录

- 冻结日期：2026-10-11，用户原话"1.冻结"。
- run ID：按 §4 原样，`rb_p1_001(B) → rb_p1_002(A) → rb_p1_003(B) → rb_p1_004(A)`；串行脚本 `scripts/s6_run_p1_pairs.sh`（dry-run 输出的四条命令与 §3 一致，A 臂不含 `--pose-chain`）。
- `--verbose-logs --render-breakdown`：两臂都保留，与 rb_diag026 一致。
- 门控代码：`ros_bridge.py`、`train_slam.py`、`scripts/s6_run_online.py` 的位姿链改动，`scripts/test_pose_chain.py` 12/12 通过（2026-10-11 重跑）；随冻结一起提交，提交号见 plan.md §12.8.20.7。
- 已知局限：门控代码此前未在真实 ROS run 中跑过，R3 的日志行与 slam_cfg 键检查即为首次实跑核验。
