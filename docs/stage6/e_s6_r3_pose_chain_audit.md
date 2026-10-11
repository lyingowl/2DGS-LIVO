# E-S6-R3 位姿链核查：ros_bridge.py 训练相机位姿是否缺 IMU←LiDAR 外参

只读核查。未修改任何已有文件，未 commit，未跑 GPU 训练。临时脚本在 `/tmp/pose_audit/`。
每个结论分「事实 / 证据 / 未验证项」。凡未亲自确认的写「未验证」。

## 0. 摘要

- 里程计 `/aft_mapped_to_init` 发布的是 FAST-LIVO2 的 **IMU 位姿** `(rot_end, pos_end)`，不是 LiDAR 位姿。
- `ros_bridge.py:108-113` 把它当 `T_world_lidar`，再左乘 `T_lidar_camera`，**没有 IMU←LiDAR 外参**。
- `T_lidar_camera` 数值上逐元素等于 FAST-LIVO2 相机配置里的 `Rcl/Pcl`（配置注释 "LidarToCamera"，FAST-LIVO2 代码里是 camera←lidar）。FAST-LIVO2 内部相机位姿链是 `Rci=Rcl*Rli`、`Pci=Rcl*Pli+Pcl`，含 IMU 外参。
- 两条链相机位姿的差：旋转 0（外参 R=I），平移恒为 0.051088 m。该差在相机系下为常量，在世界系下随姿态旋转。
- 「哪条链更对」：从代码语义看现有链缺一项；但 `Rcl/Pcl` 的原始标定参考系（camera←LiDAR 还是 camera←IMU）**未能从原始标定文件确认**。问题 5 的经验检验**无结论**。

## 1. 位姿语义：里程计是 IMU 位姿

**事实**：`/aft_mapped_to_init` 的位置是 `_state.pos_end`，姿态由 `_state.rot_end` 经欧拉角转四元数得到；`(rot_end, pos_end)` 是 IMU 位姿，LiDAR 点经 `extR/extT`（LiDAR→IMU）再经该位姿进入世界系。

**证据**（`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp`）：
- `:705`、`:715`、`:732`（`pointBodyToWorld` / `RGBpointBodyToWorld`）：
  `V3D p_global(_state.rot_end * (extR * p_body + extT) + _state.pos_end);`
- `/cloud_registered` 的世界点由 `:457` 的 `RGBpointBodyToWorld` 生成（handleLIO 路径），发布于 `:1288-1290`，frame_id `camera_init`。
- `:412-413`：`euler_cur = RotMtoEuler(_state.rot_end); geoQuat = tf::createQuaternionMsgFromRollPitchYaw(...)`。
- `:1426-1435` `set_posestamp`：`out.position.x = _state.pos_end(0)` 等，orientation 取 `geoQuat`。
- `:1437-1443` `publish_odometry`：frame_id `camera_init`，child `aft_mapped`，调用 `set_posestamp`。
- 实际 bag 中 `/aft_mapped_to_init`（`output/s6_iso/derived_w1.bag`）frame=`camera_init`、child=`aft_mapped`（脚本 `q3_pose_diff.py` 输出）。

**未验证项**：
- 四元数经 RPY 往返的数值保真度未测（对本节结论无影响，旋转差由外参 R=I 决定）。
- VIO 路径（`lio_vio_flg == VIO`，`pcl_wait_pub`）的彩色点云世界变换未逐行读，只确认了 LIO 路径。

## 2. T_lidar_camera 的来源与参考系

**事实**：
- 在线训练读取 `config/pinhole_m3dgr.yaml` 的 `T_lidar_camera`。`train_slam.py:101` 默认 `--calib_yaml` 即该文件；`output/s6/*/slam_cfg.json` 共 71 份全部记录 `config/pinhole_m3dgr.yaml`，没有任何一份使用 `pinhole_m3dgr_v2_imu.yaml`。
- `config/pinhole_m3dgr_v2_imu.yaml` 的 `T_lidar_camera` 与上者相同，另增 `T_imu_lidar`（R=I，t=[-0.011,-0.02329,0.04412]）。`train_slam.py / ros_bridge.py / scene/__init__.py / replay_bridge.py` 中**没有任何 `T_imu_lidar` 引用**；只有 `scripts/s6_mdetector_mask_pack.py` 与 `scripts/mdetector_body_relay.py` 使用。
- 该 4x4 矩阵的旋转和平移与 FAST-LIVO2 配置 `extrin_calib.Rcl / Pcl` 逐位相同：Rcl = [0.0722207,-0.997387,-0.0020542; 0.521005,0.039482,-0.85264; 0.850493,0.060508,0.522494]，Pcl = [-0.0442358,-0.411712,0.168568]。配置注释写 "# LidarToCamera"（`config/m3dgr_mid360.yaml:12`）。`/home/zcyf/M3DGR/baseline_systems/Fast_LIVO2_M3DGR/src/fast_livo2/config/m3dgr_mid360.yaml` 与之 diff 只有 `dense_map_en` 一行不同，`camera_pinhole_m3dgr.yaml` 完全相同。
- 推导链（FAST-LIVO2 内部，`vio.cpp`）：
  - `:30-33` `setImuToLidarExtrinsic`：`Pli = -rot.transpose()*transl; Rli = rot.transpose();`（`rot=extR, transl=extT`，p_imu = extR p_lidar + extT，故 p_lidar = Rli p_imu + Pli）
  - `:36-39` `setLidarToCameraExtrinsic`：`Rcl << R; Pcl << P;`
  - `:57-58`：`Rci = Rcl * Rli; Pci = Rcl * Pli + Pcl;`
  - `:1431-1432`、`:1542-1543`、`:1694-1695`：`Rcw = Rci*Rwi.transpose(); Pcw = -Rci*Rwi.transpose()*Pwi + Pci;`（Rwi/Pwi 即 `state->rot_end/pos_end`）
  - 即 FAST-LIVO2 内部 w2c = `T_cl · T_li · inv(T_wi)`，而 ros_bridge 是 `T_cl · inv(T_wi)`（`ros_bridge.py:108-113`，赋值于 `:113`）。
- 配置加载端：`train_slam.py:2144-2151` 读入后传给 `SLAMDataBridge(T_lidar_camera=...)`（`train_slam.py:2263`）。

**未验证项**：
- **原始标定参考系未确认**。`/home/zcyf/M3DGR` 下只有 `baseline_systems/Fast_LIVO2_M3DGR` 源码与 config，未找到 M3DGR 数据集自带的标定文件/README 说明 Rcl/Pcl 究竟是 camera←LiDAR 还是 camera←IMU。能确认的只有：FAST-LIVO2 代码按 camera←LiDAR 使用它（`Rci=Rcl*Rli`）、配置注释写 LidarToCamera。
- 若该标定实际是 camera←IMU，则 ros_bridge 的现有链才是对的、FAST-LIVO2 自己内部会多算 0.051 m。此情形我无法排除。
- 未核实 `extrinsic_T=[-0.011,-0.02329,0.04412]` 本身是 M3DGR 标定值还是占位；`m3dgr_avia.yaml` 里是另一组（[0.04165,0.02326,-0.0284]），属另一传感器，未采用。

## 3. 两种位姿链的数值差

**数据来源**：`/home/zcyf/Project/2d-gaussian-splatting/output/s6_iso/derived_w1.bag` 的 `/aft_mapped_to_init`（2930 条，约 146.5 s，约 20 Hz；轨迹范围 xyz = 5.30/2.94/2.91 m，路径长 63.5 m）。脚本 `/tmp/pose_audit/q3_pose_diff.py`。
链定义：
- (A) ros_bridge 现有链：`w2c = T_cl · inv(T_wi)`（`ros_bridge.py:113`）。
- (B) FAST-LIVO2 内部约定：`w2c = T_cl · T_li · inv(T_wi)`，`T_li` 为 `vio.cpp:30-33,57-58` 的 `(Rli, Pli)`，此处 extR=I，故 `T_li` 为纯平移 `-extT`。

**事实**（2930 个位姿全部）：

| 量 | median | p90 | max |
|---|---|---|---|
| w2c 平移差 \|tA−tB\|（相机系，m） | 0.051088 | 0.051088 | 0.051088 |
| 相机中心差 \|CA−CB\|（世界系，m） | 0.051088 | 0.051088 | 0.051088 |
| 旋转差（deg） | 0 | 0 | 0 |

- 差值模长是常量 0.051088 m（min = max），等于 `|Rcl·extT|`。在相机系下为常量向量 `Rcl·extT = [0.02234, -0.04427, 0.01229]`（相机系分量；横向分量约 0.0496 m，沿光轴约 0.0123 m）。
- 世界系下**不是**常量：相机中心差向量各轴标准差 [0.0149, 0.0186, 0.0081] m；该向量方向相对首帧的夹角 median 39.5 deg，p90 58.5 deg，max 59.5 deg。在 IMU body 系下它恒为 `-extT`（标准差约 1e-16），即「body 系中的常量偏置，随姿态在世界系中转动」。
- 交叉核对：`output/s6/r3q0_run001/replay/keyframes/*.npz` 共 489 个保存位姿（`replay_bridge.py:61-63` 由 `camera.R/T` 还原的 w2c），与由该 bag 里程计按链 A 算出的位姿相比，在 ±3 个相邻里程计条目中取最近者：相机中心差 median 9.3e-8 m、p90 2.3e-7 m、max 1.7e-5 m；与链 B 相比 median 0.0511 m。脚本 `/tmp/pose_audit/q3b_replay_crosscheck.py`。即已归档 run 用的是链 A。

**未验证项**：
- 该 bag 是 `derived_w1.bag`（派生 bag，含 `/cloud_registered`、`/aft_mapped_to_init`、`/rgb_img`），不是原始 Dynamic01.bag；原始 bag 只有 `/odom`（话题列表无 `/aft_mapped_to_init`），故未用原始 bag。
- 只对 r3q0_run001 的 replay 做了与链 A 的逐帧交叉核对；其余 70 份 slam_cfg 只确认了 `calib_yaml` 记录，未逐个核对关键帧位姿。
- 旋转差为 0 完全由 `extrinsic_R = I` 决定，不是测量结果。

## 4. 影响面

**事实**：
- 训练相机：`ros_bridge.py:113` 的 `T_world_camera` 经 `sync_callback` 放入关键帧 `'pose'`（`ros_bridge.py:172`），`scene/__init__.py:127` 把它当 w2c 构造 `Camera`（`:130-132`）。
- held-out 评测相机：与训练相机走同一个 `CameraProvider` 摄入分支，`scene/__init__.py:441-459` 仅按 `_total_ingested % test_every == 0` 分流，位姿同为 `kf['pose']`。即训练与评测相机共用链 A。
- LiDAR 深度投影：`scene/__init__.py:368-371` 把同一个 `kf['pose']` 传给 `ros_bridge.py:356` 的 `get_lidar_depth_with_metadata`，该函数把 `/cloud_registered` 的世界点（`ros_bridge.py:388`）用该 w2c 投影（`:390-391`、`project_lidar_to_depth` 在 `:430`）。因此 LiDAR 深度监督也用链 A。
- 初始点云/地图扩展：`PointCloudProvider`（`scene/__init__.py:503` 起）直接使用 `/cloud_registered` 世界系 `xyz`（`:732`），在 `scene/__init__.py:503` 起的 `PointCloudProvider` 类内 grep `pose|w2c|T_lidar|T_world` 无命中，即点云摄入路径不经过位姿链。点云来自 FAST-LIVO2 世界系（含 `extR/extT` 与 IMU 位姿，LIVMapper.cpp:732），不受链 A 影响。
- replay 路径：`replay_bridge.py:61-63` 记录、`:213` 读回的就是链 A 的 w2c，不重新计算。
- 数值换算（本人算术，非实测）：相机系偏移 `Rcl·extT = [0.0223,-0.0443,0.0123] m`，横向分量约 0.0496 m，光轴向约 0.0123 m。按训练内参 fx≈303.9（`slam_cfg.json` 的 renderer_intrinsics）估计，横向 0.0496 m 对应的像素位移约 15.1/d px（d 为场景深度，单位 m）。

**判断（基于以上事实，非测量）**：
- 若 `Rcl/Pcl` 是 camera←LiDAR（FAST-LIVO2 代码语义），则链 A 的相机位姿相对世界系点云存在一个「机体系固定、世界系随姿态转动」的 0.051088 m 系统偏移；点云（地图）没有同步偏移，所以它**不是**「自洽的整体平移」（整体平移指相机与地图一起平移，只是规范变化，不影响渲染一致性）。它是相机相对地图的相对偏移。
- 由于训练与评测相机共用同一条链，train/test 之间的 PSNR 差距**不能**暴露此偏差；它同时作用于两侧。
- 可能影响 PSNR 的情形：场景深度近（偏移的像素位移与 1/d 成正比）；LiDAR 深度监督与图像在深度边缘错位；优化器不能用高斯位置吸收一个随姿态旋转的偏移。
- 可能不影响或影响很小的情形：深度大；偏移在相机系内恒定，优化器可通过调整高斯位置/尺度部分吸收；若 `Rcl/Pcl` 实为 camera←IMU，则链 A 才是对的，本节的偏差不存在。
- 同一族内的 run 间相对比较（同为链 A）方向不受影响，但绝对水平与效应量是否受影响**未验证**。

**未验证项**：
- 偏移对 PSNR 的实际影响量级：未做任何训练或渲染，不下结论。
- 优化器吸收偏移的程度：未验证。
- M-detector 掩膜管线（`scripts/s6_mdetector_mask_pack.py`、`mdetector_body_relay.py`）已按 `T_lidar_camera @ inv(T_imu_lidar)` 处理 IMU 外参（plan.md:2673），而训练相机用链 A；二者相机几何是否因此相差 0.051 m，以及掩膜—图像对齐是否受影响：未验证。
- `output/s6` 以外的 run（Stage 1-5 目录）所用配置：未逐个核对。

## 5. 经验检验：做了，结论为无结论

**做法**（脚本 `/tmp/pose_audit/q5_extract.py`、`q5_edge_align.py`、`q5_lambda.py`，总耗时在 30 分钟内，CPU）：
- 数据：`output/s6_iso/derived_w1.bag`（320x240 图像，内参同 slam_cfg 的 renderer_intrinsics）。对每帧图像取时间戳 ≤ 图像时间、窗口 1.0 s 内的 `/cloud_registered` 世界点（每扫描中位 1327 点），里程计取时间最近且 ≤0.1 s 的条目。
- 分别按链 A、链 B 的 w2c 把点投影成稀疏深度图；取「近侧深度跳变」像素（7x7 邻域内最大深度比自身大 25% 以上）；度量为这些像素处图像梯度幅值均值 / 所有有投影像素的梯度幅值均值（越大表示深度边缘与图像边缘越对齐）。
- 另扫描 λ：`w2c = T_cl · T(-λ·extT) · inv(T_wi)`，λ=0 即链 A，λ=1 即链 B，用于判断指标能否分辨 0.05 m 量级。

**结果**（265 帧可用）：

| 链 | 指标均值 | 中位 |
|---|---|---|
| A（ros_bridge） | 1.4496 | 1.3423 |
| B（并入 IMU 外参） | 1.4150 | 1.2925 |

- 配对差 B−A：均值 −0.0345（标准误 0.0124），中位 −0.0286，B 优于 A 的帧占比 0.408。
- λ 扫描（均值）：−3: 1.274，−2: 1.402，−1: 1.496，−0.5: **1.506**，0: 1.450，0.5: 1.420，1: 1.415，1.5: 1.397，2: 1.377，3: 1.333。

**解读**：
- 指标对 A 略有偏好（B 低 0.035，约 2.8 个标准误），但最大值在 λ≈−0.5，既不在 A 也不在 B；曲线在 λ 从 0 到 1 的变化（0.035）与逐帧噪声同量级。该指标不能判定哪条链更对。
- 可能的混杂：点云为窗口累积、未去畸变；Livox 稀疏非重复扫描；图像与点云之间的时间偏移（配置 `img_time_offset: 0.1`）；指标本身是粗糙的梯度对齐。
- 因此**不把此结果作为任何一条链更对的证据**；也不支持把链 A 判定为正确。

**未验证项**：
- 未做去畸变、未做时间偏移扫描、未用 VIO 路径的彩色点云做光度一致性检验（光度残差对 0.05 m 更敏感，但成本更高，未做）。
- 未用 `/home/zcyf/M3DGR` 中任何原始标定文件做独立判断（见第 2 节，未找到）。


## 6. 对 Planner 的建议

仅列能由上文证据支持的内容。不建议具体改法，也未改任何已有文件。

**已确认的事实（可作为裁定输入）**
1. `/aft_mapped_to_init` 是 IMU 位姿（LIVMapper.cpp:705/715/732、:1426-1435）。
2. ros_bridge 链 A 缺 `T_li` 一项；相对 FAST-LIVO2 内部链 B，旋转差 0，相机中心差恒 0.051088 m，世界系方向随姿态转动（第 3 节）。
3. 已归档 run 实际用的是链 A：`output/s6/` 下 71 份 `slam_cfg.json` 全部记录 `config/pinhole_m3dgr.yaml`，无一使用 `pinhole_m3dgr_v2_imu.yaml`；`r3q0_run001` 的 489 个 replay 关键帧位姿与链 A 吻合到 1.7e-5 m。
4. 训练相机、held-out 评测相机、LiDAR 深度投影共用同一条链；点云摄入不经过该链（第 4 节）。

**决定性的未知量**
- `Rcl/Pcl` 的原始标定参考系（camera←LiDAR 还是 camera←IMU）。这决定链 A 是否真的错，当前**未验证**；我在 `/home/zcyf/M3DGR` 内未找到原始标定说明。我的边缘对齐检验（第 5 节）不能判定。
- 建议 Planner 先裁定如何取得该参考系的证据（例如查 M3DGR 数据集作者的标定说明/论文，或用更敏感的光度一致性检验），再决定是否有后续动作。这是对证据来源的建议，不是对代码的建议。

**若结论成立（即 Rcl/Pcl 为 camera←LiDAR，链 A 缺 IMU 外参），会影响**
- 已完成的 run：`output/s6/` 全部 71 个带 `slam_cfg.json` 的 run 均使用链 A，包括 `r3q0_*`、`r3q1_live_*`、`r3q1_replay_*`、`r3q1r_*`、`r3f_forgetting_strata_s0/s1`、`iso_w1-3`、`phase3_*`、`optim_*`、`rb_*`。它们之间的相对比较共享同一偏移；绝对水平与效应量是否受影响**未验证**。
- 预注册：`plan.md` 中依赖这些 run 的 PSNR/质量数字的条目，至少包括 §12.8（E-S6-R3）下的 §12.8.12（Q1 序贯评测）、§12.8.17（T-S6-R3-F 遗忘归因，冻结参数在 §12.8.17.3）。plan.md:2941-2943 已把「训练相机位姿链是否缺这一段」登记为潜在主线风险。我**没有逐条读**这些预注册，不能断言哪一条的冻结判据实际依赖绝对 PSNR，需 Planner 自行核对。
- Stage 1-5 及 `output/s6` 以外的 run：所用 calib 未核对，**未验证**。
- 与 M-detector 掩膜管线的几何一致性：该管线已按 `T_lidar_camera @ inv(T_imu_lidar)` 处理（plan.md:2673），与训练相机链 A 是否相差 0.051 m：**未验证**。

**若结论不成立（Rcl/Pcl 为 camera←IMU）**
- 链 A 才是对的；FAST-LIVO2 自身内部会多算一项，与本仓库训练无关。已完成 run 与预注册不受此问题影响。

## 附：复现

临时脚本均在 `/tmp/pose_audit/`：`q3_pose_diff.py`、`q3b_replay_crosscheck.py`、`q5_extract.py`、`q5_edge_align.py`、`q5_lambda.py`（q5 用 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，q3 用 `/usr/bin/python3` 因需 `rosbag`）。本核查未修改 `ros_bridge.py`、`train_slam.py`、`scene/`、`replay_bridge.py`、`config/`；`git diff -- ros_bridge.py scene/__init__.py replay_bridge.py config` 无输出（`train_slam.py` 在核查开始前已处于已修改状态，本次未触碰）。
