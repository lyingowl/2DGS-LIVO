# E-S6-R3 Task-P1 证据与门控代码报告

日期 2026-10-11。未跑 GPU，未 commit。网页原文快照存于 `/tmp/p1_web/`（临时，未入库）。

## 1. 结论

**找到决定性证据：`Rcl/Pcl`（= 本项目 `T_lidar_camera`）是 camera←LiDAR(MID-360)，不是 camera←IMU。** 因此 `ros_bridge.py` 的历史链 `T_cl·inv(T_wi)` 缺少 `T_li`，FAST-LIVO2 内部链 `Rci=Rcl·Rli, Pci=Rcl·Pli+Pcl` 才是几何正确的链。实验（预注册草案）的作用降为"验证影响量级"。

## 2. 证据

### E1 M3DGR 官方标定约定与数值
- 事实：M3DGR `calibration.md` 写明："All extrinsic transforms … defining the transform from the **source** frame to the **target** frame: `p_target = R · p_source + T`"。§1.4 `mid360 → camera`：T=`[-0.0442358, -0.411712, 0.168568]`，R=`[0.0722207, -0.997387, -0.0020542, 0.521005, 0.039482, -0.85264, 0.850493, 0.060508, 0.522494]`，**与 `config/pinhole_m3dgr.yaml` 的 `T_lidar_camera` 及 FAST-LIVO2 `Rcl/Pcl` 逐位相同**。§1.6 `mid360 → mid360_imu`：T=`[-0.011, -0.02329, 0.04412]`，R=Identity，与 FAST-LIVO2 `extrinsic_T/R` 相同（FAST-LIVO2 语义 p_imu = extR·p_lidar + extT，方向一致）。
- 来源：https://github.com/sjtuyinjie/M3DGR/blob/main/calibration.md （raw 取自 `raw.githubusercontent.com/sjtuyinjie/M3DGR/main/calibration.md`；README §4.3 "Sensor extrinsics … are provided in calibration.md"）。GitHub API 显示该文件最近提交 2026-07-03、2026-06-24。
- 未验证项：本地 `/home/zcyf/M3DGR` 只含 `baseline_systems/`，无 `calibration.md`；未核对该文件与数据集采集时的原始标定工具输出。

### E2 交叉闭环（独立于命名）
- 事实：用同表 `camera → camera_imu`（D435i）与 `mid360 → camera_imu` 推算 `mid360 → camera = inv(T_cam→camimu)·T_mid360→camimu`，与表中 `mid360 → camera` 比较：旋转最大差 9.6e-7，平移差 4.5e-7 m。`mid360→camera · camera→mid360` 与单位阵差 4.8e-7。若该矩阵实为 camera←mid360_imu，则闭环会差约 0.05 m（MID-360 IMU 偏移量级），实际为亚微米。注意 `camera_imu` 是 D435i 的 IMU，非 MID-360 IMU。
- 来源：上述 calibration.md §1.1/§1.4/§1.5；脚本 `/tmp/p1_check.py`（`/usr/bin/python3`）。
- 未验证项：闭环证明三张表一致，但若三表都以"MID-360 IMU 系"冒充 LiDAR 系则闭环仍成立；该情形与 §1.6 单独列出 mid360→mid360_imu 的做法矛盾，判为不成立，但非数学排除。

### E3 FAST-LIVO2 官方约定
- 事实：配置注释 `# LidarToCamera`（`FAST-LIVO2/config/m3dgr_mid360.yaml:12`，官方 `config/avia.yaml` 同结构）；代码 `vio.cpp:30-33,36-39,57-58` 按 camera←LiDAR 使用 `Rcl/Pcl`。官方 README §1.5："The FAST-Calib toolkit is recommended. Its output extrinsic parameters can be directly filled into the YAML file"；FAST-Calib README："extrinsic calibration tool for LiDAR-camera systems (eg., FAST-LIVO2)"。
- 来源：https://github.com/hku-mars/FAST-LIVO2 （README）、https://github.com/hku-mars/FAST-Calib （README）。
- 未验证项：未在 FAST-LIVO2 issue 区检索（github.com 页面被 WebFetch 拒绝，仅能取 raw 文件）；FAST-Calib 输出矩阵的方向（Tcl 还是 Tlc）未逐行读其源码。M3DGR 的数值不依赖此项（E1 已直接给出方向）。

### E4 本地配置一致性
- 事实：`/home/zcyf/M3DGR/baseline_systems/Fast_LIVO2_M3DGR/src/fast_livo2/config/m3dgr_mid360.yaml` 的 `extrinsic_T/R`、`Rcl/Pcl` 与本项目 FAST-LIVO2 工作区 config 及 `config/pinhole_m3dgr*.yaml` 数值一致（前一轮核查已 diff；本轮 grep 复核 `extrinsic_T: [ -0.011, -0.02329, 0.04412 ]`）。`m3dgr_avia.yaml` 的 `Rcl` 首行 `0.0210767, -0.999397, -0.0275965` 与 calibration.md §1.3 `avia → camera` 首行相同，说明 M3DGR 作者给 FAST-LIVO2 填的是"LiDAR→camera"行，对 Avia 也成立。

## 3. 代码改动

| 文件 | 行（改后） | 内容 |
|---|---|---|
| `ros_bridge.py` | 11-78 | `POSE_CHAIN_CHOICES`、`_as_imu_lidar_4x4`、`load_imu_lidar_extrinsic`（优先级 FAST-LIVO2 config > calib yaml `T_imu_lidar`，两者都在则须一致 ≤1e-9，否则报错；读不到报错，无单位阵回退；正交性检查）、`compose_w2c` |
| `ros_bridge.py` | 80-90 | `SLAMDataBridge.__init__` 新增 `pose_chain='lidar_legacy', T_imu_lidar=None`；`imu_fastlivo` 无外参则 `ValueError` |
| `ros_bridge.py` | 189-194 | `odom_to_matrix`：`imu_fastlivo` 时 `T_cl @ inv(T_il) @ inv(T_wi)`；else 分支为原式原文 |
| `train_slam.py` | 85 | import 增加 `load_imu_lidar_extrinsic, POSE_CHAIN_CHOICES` |
| `train_slam.py` | 2051-2069 | 在写 slam_cfg.json 前解析外参；`imu_fastlivo`+`--offline_replay_dir` 直接 `SystemExit`；外参与来源写入 `slam_args.pose_chain_T_imu_lidar(_source)` → 进入 slam_cfg.json |
| `train_slam.py` | 2282-2283 | `SLAMDataBridge(..., pose_chain=_pose_chain, T_imu_lidar=_T_imu_lidar)` |
| `train_slam.py` | 3951-3959 | `--pose_chain {lidar_legacy,imu_fastlivo}`（默认 lidar_legacy）、`--pose_chain_fastlivo_config`（默认空） |
| `scripts/s6_run_online.py` | 409-414 | `--pose-chain`（默认 lidar_legacy）、`--pose-chain-fastlivo-config`（默认 `$LIVO_SRC/config/m3dgr_mid360.yaml`） |
| `scripts/s6_run_online.py` | 468-470 | `s6_run_meta.json` 记录 `pose_chain` / `pose_chain_fastlivo_config` |
| `scripts/s6_run_online.py` | 569-570 | 仅 `imu_fastlivo` 时向 train_slam 追加参数；默认命令字符串不变 |
| `scripts/test_pose_chain.py` | 新文件 | 见 §4 |

未动 `stop()` / 端口检查部分（该文件 104-170 行的 diff 为此前已有的未提交改动）。

默认路径的可见差异：`slam_cfg.json` 多两个 argparse 键 `pose_chain="lidar_legacy"`、`pose_chain_fastlivo_config=""`；`s6_run_meta.json` 多两个键。位姿数值与 train_slam 命令不变。

**replay 路径**：`replay_bridge.py:61-63` 录制 `camera.R/T`（已算好的 w2c），`:213` 读回，不重算位姿链，故未改。后果：已有 replay 目录（如 `output/s6/r3q0_ctl001/replay`）全部是 legacy 链位姿；要在 replay 下用修正链须用 `imu_fastlivo` 重新录制。train_slam 对 `imu_fastlivo + --offline_replay_dir` 拒绝启动，避免静默无效。

## 4. 测试

`/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_pose_chain.py`（CPU，2000 组随机四元数/位置，|p|≤50 m）：

```
[PASS] T_lidar_camera(yaml) == FAST-LIVO2 Rcl/Pcl
[PASS] default lidar_legacy == HEAD odom_to_matrix (np.array_equal) 2000/2000
[PASS] imu_fastlivo == hand Rci=Rcl*Rli,Pci=Rcl*Pli+Pcl chain max_abs_err=9.948e-14
[PASS] | |C_legacy-C_imu| - |extT| | small (scaled tol) |extT|=0.051088 dev=9.685e-09 tol=8.8e-08
[PASS] compose_w2c(lidar_legacy) == T_cl@inv(T)
[PASS] loader calib_yaml T_imu_lidar == fastlivo extrinsic
[PASS] loader priority fastlivo_config > calib_yaml
[PASS] loader raises: no source ValueError
[PASS] loader raises: v1 yaml lacks T_imu_lidar ValueError
[PASS] loader raises: missing file FileNotFoundError
[PASS] loader raises on fastlivo/calib mismatch
[PASS] bridge refuses imu_fastlivo without T_imu_lidar

12/12 passed   EXIT=0
```

"改动前函数"取自 `git show HEAD:ros_bridge.py`（HEAD 中 ros_bridge.py 与改动前工作区一致：改动前 `git diff --stat -- ros_bridge.py` 为空）。第 4 项相机中心差为健全性检查，误差由 `-Rᵀt` 在 |p|≈87 m 下的舍入主导，容差按 |p| 缩放；链一致性判据（<1e-9）由第 3 项承担。
`py_compile`：ros_bridge.py、train_slam.py、scripts/s6_run_online.py、scripts/test_pose_chain.py 全部通过。`s6_run_online.py --help` 显示新参数。

未验证：未起 ROS/train_slam 实跑，因此 slam_cfg.json 实际写入新键、`[pose_chain]` 日志行出现均未在真实 run 中确认（预注册 R3/R4 在首个 run 检查）。

## 5. 预注册草案

`docs/stage6/e_s6_r3_task_p1_pose_chain_prereg.md`（草案，待用户冻结）：B-A-B-A 2 对，iter1000 test/all PSNR/SSIM/LPIPS 配对差，约 10–15 min GPU。
