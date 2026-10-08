# T-S6-R3-Q1 M-detector 六项接口冻结（掩膜生成契约）

**状态**：冻结（2026-10-07，Coder 交付；plan §12.8.12.4 / §12.8.11.5）。
**上游**：`hku-mars/M-detector`，commit `0645dabe307a99f3b59a5a3d3007acfdcad1a39f`
（2025-06-01；GPLv2，学术免费）。**本项目尚未安装/运行 M-detector**；本文件冻结的是
「M-detector 输出 → 3 类像素掩膜」的后处理契约，实现见
`scripts/s6_mdetector_mask_pack.py`（可 CPU 运行、含 `--selftest`）。
**非循环性**：掩膜只来自 M-detector（+人工标注校准），**禁止**使用系统自产检测器
（residual / depth / E-A1 combined）。

学习要点：本冻结的直接依据是 review 对 Q0/决策 3 的要求——六项接口先冻结、缺失像素
不得默认静态；本文件为唯一接口定义，参数改动须新预注册。

---

## 0. 数据流与产物

```
M-detector (外部进程, 未安装)
   └─ 逐 LiDAR 帧输出: stamp, xyz(body), labels(moving/static)
        ↓  scripts/s6_mdetector_mask_pack.py  （本冻结版后处理）
3 类掩膜包: masks/kf{uid:06d}.png  (0=static, 1=dynamic, 2=unknown)
        ↓  train_slam.py --prequential_mask_dir
PSNR_static / PSNR_dynamic / PSNR_full + n_unknown 单列
```

产物目录（`--out-dir`）：

| 文件 | 内容 |
|---|---|
| `masks/kf{uid:06d}.png` | mode L，尺寸 = 渲染尺寸，值 ∈ {0,1,2} |
| `per_frame/kf{uid:06d}.json` | 时间匹配（dt、源 stamp）、投影计数、dynamic/unknown 像素数、遮挡歧义像素数、判定理由 |
| `mask_pack_meta.json` | 上游 commit、参数哈希、标定 SHA256、逐帧 SHA256、汇总占比 |

---

## 1. motion 定义（冻结）

- 采用 M-detector 点级输出 `labels ∈ {0=static, 1=moving}`（point-out 模式；
  config 使用仓库 MID-360 配置：`frame_dur=0.1`、`depth_map_dur=0.2`、
  `buffer_delay=0.1`、`occluded_map_thr1=3`、`map_cons_hor_thr1=0.05`、
  `map_cons_ver_thr1=0.05`、`fov_up=52`、`fov_down=-7`）。
- **不引入额外速度阈值**：运动判定完全由上游 M-detector 决定；本后处理只做坐标/时间/
  可见性映射，不改写标签。
- 冻结参数文件 SHA256 写入 `mask_pack_meta.json`；任何参数改动 = 新预注册。

## 2. 时间对齐（冻结）

- RGB 帧时间用 keyframe 的 `header_ts`（与 `uid→header_ts` 映射表同源）。
- 在 M-detector 输出帧中选择 `|stamp - header_ts - time_offset|` 最小者；
  接受条件 ≤ **0.05 s**（`--time-tol`，默认 0.05；冻结值）。
- 无满足条件的 LiDAR 帧 → 该 RGB 帧整幅标 **unknown（2）**，JSON 记
  `reason="no_lidar_frame"`。**不得**回退到最近帧或默认静态。
- `time_offset` 默认 0；若两传感器时钟不同源，须在运行时以 `--time-offset` 显式给出并
  登记（不得事后调参）。

## 3. 坐标变换（冻结）

- 输入点 `xyz` 为 **body frame**（LiDAR 系）。
- `p_cam = T_lidar_camera @ p_body`，`T_lidar_camera` 来自 `config/pinhole_m3dgr.yaml`
  （与 train_slam 深度绑定同一来源；SHA256 入 meta）。
- 投影：`u = fx * x/z + cx`、`v = fy * y/z + cy`；仅接受 `z > 0.3 m`
  （与 `_gaussians_in_dynamic_mask` 的 near 约定一致）。
- 内参取 keyframe npz 的 `fx/fy/cx/cy`（ReplayRecorder 落盘的有效内参）；缺失则硬错误。

## 4. z-buffer 处理（冻结）

- 每个像素收集全部有效投影点，按相机系 `z` 取最近点。
- 若同一像素存在两个标签不同、且 `|z1 - z2| ≤ z_margin`（`--z-margin`，默认 **0.10 m**，
  冻结值）的点 → 该像素 **unknown（2）**（遮挡歧义，不可判定）。
- 否则该像素 = 最近点的标签（moving→1，static→0）。
- **被遮挡的 dynamic 点不得转写为 static**：不可判定时一律 unknown。

## 5. 缺失像素有效域（冻结）

- 无任何有效投影的像素 → **unknown（2）**（未覆盖 / 无深度）。
- `PSNR_static` 分母 = 仅取值 0 的像素；`PSNR_dynamic` 仅取值 1；`PSNR_full` 全帧；
  `n_unknown_pixels / n_total_pixels` 单独输出，**绝不计入 static 分母**。
- 该规则是 review 的硬约束：否则 `PSNR_static` 会吸收漏检动态像素、系统性偏高。

## 6. body frame 对齐（冻结）

- 首选 FAST-LIVO2 `/cloud_registered_body`（body 系点云）；本工作树未发布该话题，
  故允许从 `/cloud_registered`（world 系）+ `/aft_mapped_to_init` 反变换派生
  body 点云；派生脚本与版本必须随掩膜包归档。
- 前端版本冻结：FAST-LIVO2 `b145cbdd5816176f2962036ce081d6c6cf2fcf9a`（与 Q0 run 一致）。
- 外参来源：`config/pinhole_m3dgr.yaml`（SHA256 入 meta）；与 `train_slam` 使用的
  `T_lidar_camera` 必须逐字节一致，否则硬错误退出。

---

## 变更控制

- 以上六项任一参数/来源变更（含 M-detector commit、config、外参、tol、z_margin）
  必须重跑 `s6_mdetector_mask_pack.py` 并生成新 `mask_pack_meta.json`；
  旧包不得与新包混用。
- 人工标注校准（W-4 calibration 子集）与 M-detector 的一致性统计须按
  `docs/stage6/e_s6_r3_q1_coder_delivery.md` 的输出契约分别报告，不得取平均。

---

## 附录：安装与运行状态更新（2026-10-08）

**本体已安装、已运行、已与 21 帧人工 calibration 对齐**（正式验收报告：
`docs/stage6/e_s6_r3_q1_report.md` §5）。

- 构建：commit `0645dabe` + 本地补丁 `docs/stage6/s6_r3q1_mdetector_local.patch`
  （CMake 3.5 / 系统 TBB / 去 livox_ros_driver 与 display 目标 / PSTL 串行回退）。
- 运行参数覆写（登记）：`cluster_Voxel_revolusion=0.3`（上游 0.1 会 bad_alloc）、
  `cluster_coupled=false`、`cluster_future=false`（仅用 point-out origin 标签；
  `cluster_coupled=false` 时逐点标签写入 frame 流 `labels_frame/`，配对由
  `scripts/s6_mdetector_convert_labels.py` 完成）；dense 数据生成时临时覆写
  `publish/dense_map_en=true`（不改 FAST-LIVO2 代码）。
- body frame：`scripts/mdetector_body_relay.py` 由 `/cloud_registered` + odom 反变换，
  并保证与 matched odom 1:1。
- 输入流对比：降采样 derived 流（中位 1327 点/帧、动态点中位 0）→ 掩膜 static 1.08%/
  unknown 98.92%；live dense 流（中位 3410 点/帧、动态点中位 0/p90 43/max 1118）→
  static 2.05%/unknown 97.95%。
- **限制**：原始逐点标签过稀，不能单独形成 dense 2D 动态标签；一致性统计见报告 §5.3
  （raw P=0.972/R=0.020/IoU=0.020；膨胀 r=15 P=0.937/R=0.715/IoU=0.682）。
  未覆盖/未知像素单列、不计入 `PSNR_static` 分母的规则在实现中保持不变。
