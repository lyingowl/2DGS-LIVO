# E-S6-R3 附录 F1 报告：M-detector body-frame relay 变换链

日期：2026-10-09。范围：任务单 `docs/stage6/e_s6_r3_appendix_fix_tasklist.md` §2（F1）。
性质：附录，不改训练路径，不 commit，不跑 GPU 训练。F2/F3 未做。

改动文件：`scripts/mdetector_body_relay.py`（修改）、`scripts/test_mdetector_relay_transform.py`（新增）、本报告（新增）。

---

## 结论 1：里程计位姿是 IMU 位姿（源码 + 数据均支持）

**事实**
- `/aft_mapped_to_init` 的位姿是 FAST-LIVO2 的 IMU 位姿 `(rot_end, pos_end)`，不是 T_world_lidar。
- 旧 relay 把它当 T_world_lidar，再施加一次 IMU←LiDAR 外参，外参被施加两次。`extrinsic_R=I` 时偏差恒为 `|extrinsic_T| = 0.051088 m`。

**证据（源码，本人亲自读取，行号与任务单一致）**
- `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp`
  - 705 行：`V3D p_global(_state.rot_end * (extR * p_body + extT) + _state.pos_end);`（`pointBodyToWorld`）。
  - 732 行：同式，在 `RGBpointBodyToWorld`。`handleLIO` 里发布 `/cloud_registered` 用的就是它（约 437–492 行，`RGBpointBodyToWorld(...)` 后 `publish_frame_world`）。
  - 1426–1435 行：`set_posestamp` 写 `out.position = _state.pos_end`、`orientation = geoQuat`。
  - 1441 行：`odomAftMapped.header.stamp = ros::Time::now();`。
- `config/m3dgr_mid360.yaml:10-11`：`extrinsic_T: [-0.011, -0.02329, 0.04412]`，`extrinsic_R = I`，`|T| = 0.051088`（测试中已断言）。
- 旧 relay（`git HEAD` 版）：`xyz_lidar = (xyz_world - t) @ R`，然后 `R_imu_lidar @ xyz_lidar + t_imu_lidar`。

**证据（bag 数据，裁决）**
- 派生 bag `output/s6_iso/derived_w1.bag` 只有 `/cloud_registered`、`/aft_mapped_to_init`、`/rgb_img`，没有原始 LiDAR。
- 原始点取自 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag` 的 `/livox/mid360/lidar`（该 bag 是 live 臂的输入）。
- 做法：
  - 在派生 bag 中取 40 个与里程计同戳、字段含 `intensity/curvature` 的 `/cloud_registered` 帧（在 2431 个候选里等间隔取）。
  - 配对 bag 接收时间不晚于该戳的最近一帧原始 mid360 扫描（时间差 0.011–0.077 s，中位 0.029 s）。
  - 丢弃 `|p| < 0.8 m`（`blind`）的点。
  - 对原始点分别做两种假设变换：
    - H_imu：`R(extR p + extT) + t`
    - H_lidar：`R p + t`
  - 度量：registered 每点到变换后原始点集的最近邻距离（registered 是原始点的降采样子集，所以取这个方向）。
- 结果（`reg→raw` 逐帧中位残差，m）：

| 帧组 | 帧数 | H_imu | H_lidar | H_imu 更小的帧数 |
| --- | --- | --- | --- | --- |
| 全部 | 40 | 0.0320 | 0.0527 | 40/40 |
| registered 点数 < 5000 | 20 | 0.0078 | 0.0503（范围 0.046–0.051） | 20/20 |
| registered 点数 ≥ 5000 | 20 | 0.0571 | 0.0661 | 20/20 |

- 解读：
  - 点数 < 5000 的 20 帧里，H_lidar 的残差落在 0.046–0.051 m，恰好是 `|extrinsic_T|` 量级；H_imu 的 0.0078 m 小约 6.4 倍。这一组数据与源码一致，判别明确。
  - 点数 ≥ 5000 的 20 帧里，两者差只有 0.009 m，方向同为 H_imu 更小（20/20），但这一组受时间配对误差和运动影响，单独看不构成独立判别。
- 因此本结论由「源码 + 数据」共同支持，不是仅凭推断。

**未验证项**
- 数据只能判别平移部分：`extrinsic_R = I`，旋转外参无法由此数据检验，旋转部分只有单元测试（构造的非单位 R）覆盖。
- 原始扫描与 registered 帧的配对是按 bag 接收时间取「不晚于」的最近一帧，没有逐点去畸变（deskew），也没有按 `offset_time` 对齐；残差绝对值（0.0078 m 等）含这部分误差，只用于相对比较，不要当作定位精度。
- 点数 ≥ 5000 的帧组为何残差更大（0.057 m）未查明，没有验证是否对应不同的发布模式。
- 未做显著性检验，只有逐帧符号一致（40/40）和幅度对比。
- 数据脚本在 `/tmp/f1_work/`（`extract.py`、`analyze.py`、`archived_check.py`），不在仓库内，不保证长期保留。

---

## 结论 2：relay 已修，变换抽成纯函数，测试通过

**事实**
- `scripts/mdetector_body_relay.py` 新增无 ROS 依赖的纯函数 `world_to_imu_body(xyz_world, R_wi, t_wi)`，即 `p_body = R_wi^T (p_w - t_wi)`，不再施加外参。
- ROS 导入改为可选（`try/except ImportError`），模块可离线导入测试。
- 文件头、`cloud_cb` 注释已改成「位姿是 IMU 位姿」，变量名从 `R_world_lidar/t_world_lidar` 改为 `R_wi/t_wi`。
- `--fast-livo2-config` 由必填改为可选，仅写入 `extrinsic_provenance.json`，并新增 `extrinsic_applied: false`、`pose_convention`、`transform`、`relay_transform_version` 字段。
- 未改动其它文件。

**证据**：`/home/zcyf/anaconda3/envs/gs_env/bin/python -I scripts/test_mdetector_relay_transform.py` 的实际输出（EXIT=0）：

```
[R=I, T=m3dgr] new max|err| = 3.553e-14 (tol 1e-06); old-formula bias min/max = 0.051088/0.051088 m
[R=random, T=m3dgr] new max|err| = 3.553e-14 (tol 1e-06); old-formula bias min/max = 0.380506/96.348355 m
[R=random, T=large] new max|err| = 3.553e-14 (tol 1e-06); old-formula bias min/max = 0.457552/99.955134 m
[identity pose] OK
[offline import] rospy bound in module: False
ALL PASSED
```

- 三组用例：R=I+m3dgr 外参、非单位随机 R+m3dgr 平移、非单位随机 R+大平移；每组 20 个随机位姿 × 500 点，float64。
- 旧公式的 0.051088 m 反例被固化为断言（`atol=1e-9`，对每个点恒定）。

**未验证项**
- 未在真实 ROS 节点里运行修复后的 relay（需 roscore + rosbag play，且依赖 F2 的 runner 透传）。
- 修复后的 relay 只做了 `py_compile` 与离线导入，`cloud_cb` 整体路径未被执行。

---

## 结论 3（附带发现）：已归档的 body 云并没有施加外参

**事实**
- `output/s6/r3q1_mdetector/body_clouds/clouds/` 中已归档的 body 点云，与「不施加外参的 `R^T(p_w - t)`」逐点一致，与「再加 `extrinsic_T`」相差 0.04412 m。
- 因此这些旧产物不是由「外参重复」的代码版本生成的。

**证据**
- 取 idx 0、38、70（点数 1462、913、8556），用派生 bag 里同戳 `/cloud_registered` 与同戳里程计重算：
  - `max|archived - noExt| = 0.000000`
  - `max|archived - withExt| = 0.044120`（三帧一致）
- 旧产物 `clouds/*.npz` 不含 `odom_stamp` 键；`manifest.jsonl` 前几行也没有 `odom_stamp` 字段。`git HEAD` 版 relay 会写 `odom_stamp`。可见这批产物来自更早的 relay 版本。
- `git log` 显示 `scripts/mdetector_body_relay.py` 的 HEAD 版本来自提交 `7b5e6d3`（2026-10-08 22:46），而两个旧 `manifest.jsonl` 的修改时间是 2026-10-08 15:07 与 15:19，早于该提交；`git show HEAD:` 的版本含 `odom_stamp` 写出（第 211、213 行）和 `--fast-livo2-config` 的 `required=True`（第 234 行），与旧产物不一致。
- 当前 runner（`scripts/s6_run_mdetector_replay.py:152` 附近）调用 relay 时没有传 `--fast-livo2-config`，而 `git HEAD` 版把它设为必填（`required=True`）。这是 F2 的范围，这里只记录事实。

**未验证项**
- 只核了 `r3q1_mdetector` 的 3 帧，没有核 `r3q1_mdetector_dense`，也没有核全部帧。
- 不知道生成这批产物的确切 relay 版本（没有归档当时的脚本哈希）。
- 任务单把旧产物一律视为受污染；本发现表明旧产物的 body 点云可能本来就是正确的 IMU 系，是否仍要全部重生成由 Planner 裁定。重生成（验收 (e)）依赖 F2，**本次未做，待 F2 后执行**。

---

## 下游核查 A：`s6_mdetector_mask_pack.py` 的 `T_imu_lidar` 回退

**事实**
- 该脚本用 `T_lidar_camera @ inv(T_imu_lidar)` 做 body→camera；`T_imu_lidar` 缺失时回退为单位阵。
- 已归档的 mask 产物使用 `config/pinhole_m3dgr.yaml`（sha256 `a97e2b0a…`），该文件**不含** `T_imu_lidar`（grep 0 行）。所以归档的 mask 走的是回退，即把 IMU 系点当成 LiDAR 系点直接乘 `T_lidar_camera`。
- `config/pinhole_m3dgr_v2_imu.yaml`（sha256 `7c7763cf…`）含 `T_imu_lidar`（R=I，t=`[-0.011,-0.02329,0.04412]`），但归档的 mask_pack 没有使用它。
- 归档的 `mask_pack_meta.json` 只记录了 `calib_yaml` 与 `calib_sha256`，没有 `has_imu_lidar` 或 `body_to_camera_chain` 字段。

**证据**
- `scripts/s6_mdetector_mask_pack.py:45-83`（`load_calib`、`compose_body_to_camera`）。
- `output/s6/r3q1_maskpack/mask_pack_meta.json`、`output/s6/r3q1_maskpack_dense/mask_pack_meta.json`。
- 偏差量级：回退等价于把 body 点平移 `extrinsic_T`，在 3D 里是 0.051 m 的平移误差。

**未验证项**
- 没有量化这个 0.051 m 平移在图像上对应多少像素（取决于深度，没有逐像素计算）。
- 归档的 meta 没有 `has_imu_lidar`，说明产物生成时脚本版本可能比当前更旧；回退是由 calib 内容推断的，不是由 meta 直接读出。

---

## 下游核查 B：`ros_bridge.py` 位姿链（只报告，未改）

**事实**
- `ros_bridge.py:108-113`：把 `/aft_mapped_to_init` 当 `T_world_lidar`，`T_world_camera = T_lidar_camera @ inv(T_world_lidar)`。
- 按结论 1，这个位姿实际是 IMU 位姿。若 `T_lidar_camera` 是 LiDAR→Camera，这里缺一段 IMU←→LiDAR 外参（平移 `extrinsic_T`，|t| = 0.051 m）。

**证据**
- `ros_bridge.py:108-113`；`train_slam.py` 从 `config/pinhole_m3dgr.yaml` 加载 `T_lidar_camera`（该矩阵数值与 FAST-LIVO2 的 `Rcl/Pcl` 相同：`config/m3dgr_mid360.yaml:13-16`）。
- FAST-LIVO2 源码 `src/vio.cpp:29-58`：`Rci = Rcl * Rli`，`Pci = Rcl * Pli + Pcl`，其中 `Rli = extR^T`、`Pli = -extR^T * extT`。也就是 FAST-LIVO2 自己在相机投影里显式把 IMU→LiDAR 外参乘进去了，`Rcl/Pcl` 是 LiDAR→Camera。
- 因此从源码看，训练相机位姿链少了这一段，量级与 0.051 m 平移相当（在相机系下为 `Rcl * Pli`）。

**未验证项**
- 这是源码推断，**没有**做数值对比，也没有训练或渲染验证。
- 不知道 `Rcl/Pcl` 的实际标定参考系是否确为 LiDAR（按 FAST-LIVO2 源码是；标定文件本身没有注明）。
- 不知道这个 0.051 m 误差对渲染 PSNR 的影响。
- **没有改动 `ros_bridge.py`**，也没有改训练路径，交 Planner 裁定。

---

## 下游核查 C：`odom_dt`（relay 最近邻配对误差）

**事实**
- 从已归档的 `manifest.jsonl` 读到的 `odom_dt`（单位 s）：

| 产物 | n | 中位 | p90 | p99 | max | >0.05 s 占比 |
| --- | --- | --- | --- | --- | --- | --- |
| `output/s6/r3q1_mdetector/body_clouds/manifest.jsonl` | 4090 | 0.0000 | 0.0715 | 0.0905 | 0.0910 | 37.3% |
| `output/s6/r3q1_mdetector_dense/body_clouds/manifest.jsonl` | 5078 | 0.0000 | 0.0705 | 0.0805 | 0.0905 | 34.4% |

- 中位为 0 是因为约一半的云与里程计同戳；另一类云（RGB 着色那类）的戳不同，会取到最近的里程计，`odom_dt` 最大接近 `--max-dt=0.1`。
- 用派生 bag 的里程计估计 0.09 s 窗口内的平移速度：中位 0.296 m/s、p90 0.528 m/s、p99 0.690 m/s、max 1.078 m/s。对应 0.07 s / 0.09 s 窗口内的位移：中位速度 0.021 / 0.027 m，p90 速度 0.037 / 0.048 m，最大速度下 0.09 s 约 0.097 m。

**证据**
- 上述两个 `manifest.jsonl`；派生 bag 里程计（`/aft_mapped_to_init`，2930 条）。

**未验证项**
- 只估了平移，没有估旋转引起的偏差（旋转对远处点的影响更大）。
- 没有验证 `odom_dt > 0` 的帧是否正是 RGB 着色云那一类；这是从两类云点数/字段差异推断的，未逐帧核对。
- 没有验证配对误差对 M-detector 标签的实际影响。
- 速度是根据同一 bag 的里程计估计，live 运行的 `odom_dt` 分布由已归档 manifest 给出，两者不是同一实验。

---

## 验收对照（F1）

| 项 | 状态 |
| --- | --- |
| (a) 坐标系结论附实测残差 | 完成（见结论 1，旋转部分除外） |
| (b) 三组用例通过且 0.051088 m 反例固化 | 完成（见结论 2 的实际输出） |
| (c) 文件头、`cloud_cb` 注释与实现一致 | 完成（`grep` 中只剩说明性文字里的 `T_world_lidar`） |
| (d) 下游三项各有事实/证据/未验证项 | 完成（A/B/C） |
| (e) 用修复后的 relay 重新生成 body 云与 mask 产物 | **未做，待 F2 后执行**；新旧目录待那时写明，旧目录不删除 |

## 边界声明

- 不改判 H6，不重开阶段 6，不解锁阶段 7，不入 `paper_evidence`。
- 未触碰 `ros_bridge.py`、`scene/`、`train_slam.py`、`plan.md`、`review.md`，也未触碰 F2/F3 的三个脚本。
