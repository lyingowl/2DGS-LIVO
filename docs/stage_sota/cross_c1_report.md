# CROSS-C1：Occlusion01 上的 TB-1 单配置跨序列迁移

**状态**：CPU 门通过；唯一在线 GPU attempt 已完成（rc=0）；fixed40 完整可评；GS 零 test RGB 泄露；守恒与完成事件闭合；无非有限数值。本文只交付实测读数与边界，不宣称算法优越性、动态改善、正式定位 ATE 或 SOTA。

**授权**：AUDIT-11 已 PASS 并直接批准执行 plan.md §26；本轮未修改科学合同，未新增质量/吞吐采纳门。报告路径：`docs/stage_sota/cross_c1_report.md`；产物根：`output/stage_sota/cross_c1/`。

---

## 1. 结论摘要

| 项目 | 本轮实测 |
|---|---|
| 原始序列 | `Occlusion01.bag`，142.465640 s，RGB 4270（640×480）、MID-360 LiDAR 1425、IMU 28492、VRPN UGV 42832 |
| 因果派生回放 | 同版 FAST-LIVO2 一次回放，wall 153.33 s；派生 `11,362` 条记录（`/rgb_img` 2840、`/aft_mapped_to_init` 2841、`/cloud_registered` 5681） |
| 源映射 | 2840/2840 精确匹配（逐像素 L2 最大值 0.0），源序严格递增，无重复源序号 |
| 有效窗口 | 首合法源时刻起 140 s（T_valid=140.0）；实际释放源跨度 **139.898685 s**；可用连续派生源流 141.909103 s；冷启动损失 0.235657 s |
| 身份冻结 | 2790 个有效 RGB = **2441 train + 349 test**；fixed40 = test 上事前 linspace 40 个唯一身份 |
| CPU 门 | 输入/投影/身份/无框/评分 **24/24**；真实入口排 test **8/8** |
| 在线 runs | 1 次零优化 launch_failure（`/use_sim_time` 未显式 false，已修复并 CPU 复验），随后 **唯一 attempt rc=0** |
| 完成事件 | raw iteration 5072；submitted/verified 5071；**optimizer_completed 5054**；首末完成跨度 **158.915492 s**；事件率 **31.803067 /s**（不是 FPS） |
| 终点 | terminal checkpoint `terminal_005072.pth`；N = **33,288** 个 Gaussian |
| 显存 | `resources.csv` 采样峰值 **1505 MiB**（6 GB 卡）；训练进程 RSS 峰值 2019 MiB |
| fixed40 全图 | **PSNR 27.643978 dB**（逐图均值；pooled 26.684660 dB），**SSIM 0.837094** |
| 零 test RGB | lifecycle test updates = **0**；selected/completed test uid = **0**；observation test = **349 skipped_test / 0 stored**；fixed40 全部 `skipped_test` |
| ATE（附加、非门） | 异原点轨迹对齐误差代理（外参未核实）：匹配 2836/2841，RMSE **14.933 cm**；不是正式定位 ATE，不作 <5 cm 承诺 |

> fixed40 全图 PSNR 高于本项目 Dynamic01 上已测的 OFF-Q1 19.4415 dB / EXT-G1 20.2259 dB（不同序列、不同协议），主要因为 Occlusion01 的评测帧大面积低纹理：40 张 GT 的逐图空间标准差均值 0.03053、平均相邻梯度 0.00986。**跨序列 PSNR 不可直接比较**；本章不据此推断优越性，也不把 19.4–20.2 dB 说成普适质量上限。

---

## 2. 授权、边界与角色

- 本轮只做 §26 C1-0..C1-3：CPU 输入派生、一次在线 GPU 运行、必要终点评测、报告。
- 未新建 `gs_a9` 等轮次补丁；新增代码只在 `cross_sequence/` 薄适配层与 `output/stage_sota/cross_c1/source/repo` 的独立 TB-1 副本。
- 未改外部 FAST-LIVO2 源码或配置；回放 launch、参数副本与输出都在本项目 `output/stage_sota/cross_c1/`。
- 未复用 Dynamic01 mask / Person16；未运行 Varying-illu01；未加臂、seed 或调参；未运行新 GPU 探针；未将 EXT-G1 的 OOM 重跑授权挪用到本轮。
- 未使用 `utils.rgb_metrics.metric_record`（其内部隐式 mask SHA）；评分桥只复用 PSNR/SSIM 数值公式。身份不使用新 hash。
- 未编辑 `plan.md`、`plan_history_*.md`、`progress.md`、`docs/paper_evidence.md`、历史报告/独审。

---

## 3. C1-0：原始输入核实与一次因果派生回放

### 3.1 原始 bag 元数据

来源：`output/stage_sota/cross_c1/input/raw_bag_probe.json`；核对命令见 `cross_sequence/probe_bag.py`。

| 话题 | 类型 | 条数 | 速率 | 首/末 header |
|---|---|---:|---:|---|
| `/camera/color/image_raw/compressed` | CompressedImage | 4270 | 29.972 Hz | 1732436778.730144 / 1732436921.140994 |
| `/livox/mid360/lidar` | livox CustomMsg | 1425 | 10.002 Hz | 1732436778.641809 / 1732436921.041287 |
| `/livox/mid360/imu` | Imu | 28492 | 199.992 Hz | 1732436778.724757 / 1732436921.183598 |
| `/odom` | Odometry | 2849 | 19.998 Hz | — |
| `/vrpn_client_node/UGV/pose` | PoseStamped | 42832 | 300.648 Hz | 1732436778.726557 / 1732436921.186647 |

- bag：1,565,727,389 bytes；duration 142.465640 s；start 1732436778.72。
- RGB：实际解码 640×480，`rgb8; jpeg compressed bgr8`，frame `camera_color_optical_frame`。
- VRPN：`world` 帧；四元数范数 0.99999991–1.00000015；位置有限；步长中位 0.001419 m、p99 0.004839 m、max 0.013851 m。用户观测“142.47 s / 42,832 条 GT”已核实。
- 未发现同任务既有运行或已完成 CROSS-C1 产物；未终止其他用户进程。

### 3.2 回放

- 命令与日志：`output/stage_sota/cross_c1/replay/run/commands.json`、`run_meta.json`、`roslaunch.log`、`play.log`、`record.log`。
- 本地 launch：`output/stage_sota/cross_c1/config/cross_c1_replay.launch`；参数文件是 `m3dgr_mid360.yaml` / `camera_pinhole_m3dgr.yaml` 的逐字节副本（`diff -q` 一致）。未写外部 FAST-LIVO2 源码/配置。
- 私有 master `127.0.0.1:11571`；FAST-LIVO2 发布 `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`；回放只播 RGB/LiDAR/IMU 三路；`/clock` 由 `rosbag play --clock` 提供。
- 一次回放 wall **153.33 s**（30 min 上限内）；play/record/roslaunch/roscore 均 rc=0。
- 失败留档：`replay/attempts/20261110T083919Z_failed_play_argv/` 是首次 `rosbag play --topics` 参数顺序错误的 CPU 回放失败；已保留、未重跑科学运行。

### 3.3 派生 bag 与源映射

`rosbag info`（`output/stage_sota/cross_c1/input/derived_bag_manifest.json`）：

| 话题 | 类型 | 条数 |
|---|---|---:|
| `/rgb_img` | sensor_msgs/Image（320×240 bgr8） | 2840 |
| `/aft_mapped_to_init` | nav_msgs/Odometry | 2841 |
| `/cloud_registered` | sensor_msgs/PointCloud2 | 5681 |

- 派生 bag：1,476,715,562 bytes；record 时间跨度 141.992 s；publication origin 1732436779.1696155。
- `/rgb_img` 的 header 是 FAST-LIVO2 发布时的仿真时钟，不是源相机时间；因此另做逐帧内容映射：`cross_sequence/build_source_map.py`。
- 映射结果（`input/source_map_summary.json`）：2840/2840；逐像素 L2 最大值 **0.0**；余弦最小值 0.996516；源序号无重复且严格递增；源序号范围 7–4261。**无新 hash**；匹配使用像素内容。
- 冷启动：原始首张 RGB header 1732436778.730144；派生首张有效源 header 1732436778.965802；损失 **0.235657 s**。派生流可用连续源跨度 **141.909103 s**。

---

## 4. C1-1：身份、K、holdout 与冻结

### 4.1 身份与切分

- 身份元组：`(topic, source_ns, frame_index)`；运行时通过 publisher provenance 的派生 bag record index 绑定到冻结行。
- 有效 RGB：派生 `/rgb_img` 中具有真实 ATS odom 配对、具有源映射、且 bag progress ≤ 140.0 s 的记录；按 `source_ns` 升序。
- 规则：`frame_index % 8 == 0 → test`，其余 → train。规则事前写入 `input/identity_split.json`，GPU 启动前冻结。
- 计数：**2790 = 2441 train + 349 test**。剔除：41 条在 target 之后；9 条无 ATS odom 配对；0 条缺源映射。
- 源跨度：首 1732436778.965802 → 末 1732436918.864487，**139.898685 s ≤ T_valid=140.0**。可用连续派生源流 141.909103 s，因此 T_valid 取上限 140.0，未触发短段 `T_valid-0.5` 特例。
- 身份清单不含 `image_md5`，`bag_sha256` 为空；运行时只按派生 record index 解析，header/seq 由真实 publisher provenance 先做精确匹配。

### 4.2 fixed40

- 规则：在 test 列表上 `np.linspace(0, n_test-1, 40)`，round-half-up，取 40 个唯一索引；无事后挑图。
- frame_index：`0, 72, 144, 216, 288, 360, 432, 496, 568, 640, 712, 784, 856, 928, 1000, 1072, 1144, 1216, 1288, 1360, 1424, 1496, 1568, 1640, 1712, 1784, 1856, 1928, 2000, 2072, 2144, 2216, 2288, 2352, 2424, 2496, 2568, 2640, 2712, 2784`。
- 清单：`input/fixed40_eval_manifest.json`；逐帧：`input/valid_rgb.csv`。
- w2c：`T_lidar_camera @ inv(T_world_body)`（TB-1 默认 `lidar_legacy`，未改）；odom 用离线复现的真实 `ApproximateTimeSynchronizer(queue_size=10, slop=0.05)` 绑定。该复现已在 A6 `pair_live` 上核验：2785 个运行期 pair 全部复现，选择 odom header 0 不匹配。
- 运行时核验：33 个进入 provider 的 fixed40，其 `frame_identity_probe.jsonl` 平移与清单 w2c 平移最大差 **1.78e-15 m**；其余 7 个（ordinal 5/8/10/12/13/26/31）未进入 lifecycle，使用同一事前冻结的离线 ATS pose，未参与训练。

### 4.3 K

来源 `config/pinhole_m3dgr.yaml`，按实际 320×240 / 标定 640×480 缩放 `sx=sy=0.5`：

| | 值 |
|---|---:|
| fx | 303.89886474609 |
| fy | 303.917633066405 |
| cx | 164.39886474609 |
| cy | 122.76660919189 |
| width × height | 320 × 240 |

`T_lidar_camera` 正交性最大误差 <1e-6，det=1.0；证据 `input/calibration.json`、`cpu/check_inputs_cpu.json`。

### 4.4 无 ROI / 无 mask

- 本轮没有 Occlusion01 的冻结检测缓存；按合同使用原生无框分支，不借用 Dynamic01/Person16 框。
- 写入 `input/empty_detection_cache.json`（`detections={}`），保留 `--gs_a3_mask_enabled` 代码路径。
- 实测：`model/gs_a3_mask_frames.csv` 共 5072 条训练 mask 记录，全部 `mode=no_box`、`cache_status=missing`；`pixels=0`、`roi_pixels=0`、`box_pixels=0`，总像素 389,529,600；**unmasked 比例 = 1.0**。数据差异明确：本序列没有可用框，全部训练帧走全图 loss。
- 因此只报全图 PSNR/SSIM；没有合法的框外/背景指标。

---

## 5. CPU 门（GPU 启动前）

### 5.1 输入/标定/投影/无框/评分

`cpu/check_inputs_cpu.json`：**24/24 通过**。关键项：

| 检查 | 结果 |
|---|---|
| 身份唯一 / frame_index 稠密 / train-test 互斥 | PASS |
| test 规则 `%8==0`、train 规则非 `%8==0` | PASS |
| source_ns 严格递增 | PASS |
| fixed40 = 40 唯一、⊂ test、与清单一致 | PASS |
| K 与 plan 320×240 值一致（max abs diff <1e-6） | PASS |
| `T_lidar_camera` 正交、det=1 | PASS |
| 40 个 fixed40 w2c 为 SE(3)（旋转/det 误差 8.77e-7） | PASS |
| 40 个相机投影与 pinhole 公式最大像素误差 **6.10e-5 px** | PASS |
| 无框分支 `mode=no_box, pixels=0, unmasked=1.0` | PASS |
| PSNR 公式、SSIM 与项目 `utils.loss_utils.ssim` 一致 | PASS |

### 5.2 真实入口排 test

`cpu/check_exclusion_entry.json`：**8/8 通过**。使用真实派生 bag、真实 `BagRecordProvenanceWriter`/`BagRecordProvenanceReader`、冻结 `SourceSplitIndex`：

| 检查 | 结果 |
|---|---|
| 冻结行全部解析 | unresolved = 0 |
| 解析计数 | train 2441 / test 349，与清单一致 |
| 错误 split | 0 |
| 错误 header 失败关闭 | 1/1 |
| 错误 wire seq 失败关闭 | 1/1 |
| 未知 record 失败关闭 | 1/1 |
| 解析与 image_md5 无关 | 2790/2790 |
| 清单无 image_md5 | PASS |

> 评分等价没有调用 `metric_record`；PSNR 用 clamp[0,1] + 每图全元素 MSE；SSIM 直接复用项目 `utils.loss_utils.ssim`。

---

## 6. C1-2：唯一在线 GPU attempt

### 6.1 启动失败与修复（零优化）

- 首次启动 `runs/Q_clean/attempts/20261110T090700Z_cross_c1` 在 recv-clock 预检失败：`/use_sim_time is not explicitly false: None`。失败发生在任何优化步之前（无 loss 行、无 terminal checkpoint）；按 §0 记为 **launch_failure 1/3**，不占 attempt。
- 修复：runner 在 roscore 后显式 `rosparam set /use_sim_time false`。修复后 CPU 门重新跑 **24/24 + 8/8**，freeze 重新写入 `freeze/pre_gpu_freeze.json`。
- 失败证据：`runs/Q_clean/launch_failures.json`、失败 attempt 的 `run_result.json` / `guard/exit.json` / `supervisor.log`。

### 6.2 唯一 attempt

- 路径：`output/stage_sota/cross_c1/runs/Q_clean/attempts/20261110T090900Z_cross_c1/`。
- `run_result.json`：status=ok，train_rc=0，publisher_rc=0；状态与 command 见 `actual_commands.txt`、`commands.json`、`environment.json`。
- 配置严格沿 TB-1：seed 1；`train_accept_min_interval_sec=1.4285714286`；window 32；history replay capacity 32 / probability 0.3；Latest-K4；S1；densify 280；reset 4800 / 0.10；SH3；ROI 开关保留（实际无框）；`lockfree_dedup`、`b8_unlock_lockfree_r4`、`b8_light_r4_audit`；`mixed_batch=False`。
- 预算：source/target progress 140.0；ready 160.0；hard 170.0；stop margin 0.5。**未延长**。
- 首真实云 bootstrap：训练日志 `Bootstrapped from 1042 points`；未预用全段点云。后续 extend 正常。
- ready startup **0.481972 s**；stop 在 ready+**159.580219 s**，在 160 s deadline 与 170 s hard limit 内；`measurement_stop` 与 `deadline_bound` 已写入 R4。
- 无 OOM、无重启、无第二 attempt、无调参。

---

## 7. 服务、资源与守恒

### 7.1 完成事件与服务读数

| 指标 | 值 |
|---|---:|
| raw iteration | 5072 |
| optimizer_step_submitted | 5071 |
| optimizer_step_verified | 5071 |
| **optimizer_completed** | **5054** |
| loss_log 行 | 507 |
| 首/末 completed 跨度 | **158.915492 s** |
| 有效事件率 | **31.803067 /s**（optimizer_completed/s，不是 FPS） |
| ready→stop | 159.580219 s |
| terminal N | **33,288** |

> 31.803 /s 只是完成事件率；本轮没有把它写成渲染 FPS，也不宣称实时 30 FPS。raw iteration 与 completed 的差已如实分列。

### 7.2 资源

`resources.csv` 84 个采样：

| 指标 | 值 |
|---|---:|
| GPU 显存采样峰值 | **1505 MiB** / 6144 MiB |
| 训练进程 RSS 峰值 | 2019 MiB |
| 终点评测 `torch.cuda.max_memory_allocated` | 62.5 MiB |
| NVML 采样数 | 84 |

### 7.3 输入与点云账本

- Handshake：`published_total=11198`，`window_expected_published_total=11198`；prefix 10 + released 11188 = 11198；`remaining_count=11352`；派生 bag 总记录 11362，target 之后 164 条未发布；`short_window=true`。
- 点云（`model/gs_a5_runtime_summary.json`）：
  - bridge received 5599 = invalid 79 + enqueued 5520；
  - queue accepted 5520 = superseded 2643 + taken 2877；
  - taken 2877 = selected 2877 = cloud_outcome 2877；pending/inflight = 0；
  - 消费匹配 2852/2877（99.13%）。
- 相机：rgb_received 2799；accept_train 86；accept_test 260；policy_reject 2443；未同步/尾部差 10。
- 源 lag：最终 max arrived cloud source − last committed = **0.0 s**；全程最大 **0.242 s**，p90 0.101 s。云 arrival→outcome 中位 245.6 ms、p90 296.8 ms、max 465.3 ms（处理延迟，不是源 lag）。
- 守恒检查（`results/conservation.json`）全部为 true：published=expected、prefix+released=published、identity train+test=valid、cloud superseded+taken=accepted、pending=0、test updates=0。

---

## 8. 零 test RGB 泄露证据

清单：`results/leakage.json`、`results/fixed40_exclusion.csv`、`model/frame_lifecycle.csv`、`model/gs_a6_observations.csv`、`model/frame_identity_probe.jsonl`、`history_replay_log.csv`、`model/gs_a3_mask_frames.csv`。

| 证据 | 读数 |
|---|---|
| lifecycle split | 86 train / 260 test |
| lifecycle train updates | 5071 |
| **lifecycle test updates** | **0** |
| selected uid 数 | 86；test uid = **[]** |
| completed uid 数 | 86；test uid = **[]** |
| observation test | **349 skipped_test / 0 stored** |
| observation train | 2440 stored |
| fixed40（40 个）observation | **40/40 `test → skipped_test`** |
| fixed40 lifecycle | 33 个 test、updates=0；7 个未进入 lifecycle（5/8/10/12/13/26/31） |
| fixed40 updates 总和 | **0** |
| history replay | 1019 hits；非 train header = **0** |
| 训练 mask 行映射到非 train 身份 | **0** |

> 结论：test RGB 没有进入训练窗口、优化器采样、loss 或 replay。test 帧只以 `skipped_test` 元数据出现在观测队列（不含 RGB 张量），用于显式拒绝和审计。fixed40 的 7 个未进入 lifecycle 的帧同样没有训练暴露，只用于事后固定评测。

---

## 9. 终点评测（fixed40，全图、无 mask）

- 输入：`terminal_checkpoint/terminal_005072.pth`；40 个事前冻结 test 相机；GT 从派生 bag 按 record_index 导出（`final_eval/gt/`）。
- 渲染：black background、`scaling_modifier=1.0`、SH3；无 ROI/mask；不调用 `metric_record`。
- 评分：RGB clamp[0,1]；每图全元素 MSE→PSNR；40 图算术均值；SSIM 用项目 Gaussian-window SSIM。
- 产物：`final_eval/summary.json`、`final_eval/per_image.csv`、`final_eval/renders/*.npy`（float）、`*.png`、`final_eval/panels/`（8 个均匀代表 GT/render/diff）。
- GPU 预算：elapsed **3.22 s**（10 min 内）。

| 指标 | 值 |
|---|---:|
| n | 40 |
| PSNR mean | **27.643978 dB** |
| PSNR median | 27.871520 dB |
| PSNR p10 | 24.598008 dB |
| PSNR min | 20.346071 dB（fixed 23 / frame 1640） |
| PSNR max | 34.565517 dB（fixed 36 / frame 2568） |
| PSNR pooled | 26.684660 dB |
| SSIM mean | **0.837094** |
| SSIM median | 0.842652 |
| SSIM p10 | 0.802808 |
| SSIM min | 0.761700 |
| SSIM max | 0.889611 |
| N | 33,288 |

**解释边界**：Occlusion01 的 fixed40 GT 大面积低纹理（逐图空间 std 均值 0.03053、平均相邻梯度 0.00986，见 `results/gt_texture.json`）。因此全图 PSNR 高于 Dynamic01 上已测的 OFF-Q1 19.4415 dB / EXT-G1 20.2259 dB（不同序列、不同协议）并不表示算法优越；19.4–20.2 dB 是配置参照，不是普适质量上限。跨序列不比较 PSNR，不计算“92% PSNR”这类对数量比例。

---

## 10. 附加 ATE（非通过门）

产物：`output/stage_sota/cross_c1/ate/ate_summary.json`、`ate_matches.csv`、`raw/trajectory_estimate.csv`、`raw/trajectory_gt.csv`；可复算脚本 `cross_sequence/ate_eval.py`。

- 估计：实际派生 bag 的 `/aft_mapped_to_init`，2841 条，`camera_init` / IMU 原点，m/rad。
- GT：原 bag 的 `/vrpn_client_node/UGV/pose`，42832 条，`world` / UGV 刚体原点，m/xyzw。
- 匹配：最近时间，|dt| ≤ 0.020 s；不搜时延、不分段；匹配 2836/2841（99.82%），匹配跨度 141.992 s（占估计跨度 100%）。时间残差中位 −0.018 ms，p90 绝对 4.51 ms，max 19.23 ms。
- 对齐：单一全局 SE(3) Umeyama 刚体对齐，scale 固定为 1；det(R)=1。无逐段对齐、无时延搜索。
- 读数：RMSE **14.933 cm**；mean 13.432 cm；median 12.302 cm；p90 24.123 cm；max 31.981 cm。
- **口径**：UGV 动捕刚体原点与估计 IMU/camera 原点不是同一物理点，杆臂/外参未核实；本轮不猜填外参。因此该数标记为 **“异原点轨迹对齐误差代理（外参未核实）”**，不是正式定位 ATE，也不构成 <5 cm 承诺。该结果不阻塞 C1。

---

## 11. 论文口径表（在线与离线严格分栏）

| 列 | Online budgeted run（本轮） | Offline post-processing（历史参照） |
|---|---|---|
| 序列 | **Occlusion01** | Dynamic01（EXT-G1 外部参照；**不同序列**） |
| 协议 | FAST-LIVO2 因果回放 + TB-1 在线 budgeted 2DGS | 官方 3DGS 30k loop（post-processing） |
| 更新 | raw 5072；submitted/verified 5071；**completed 5054** | 30k 循环；EXT-G1 实际 **29,999** 次更新 |
| 时间 | ready→stop **159.580 s**；completed 首末跨度 **158.915 s** | 离线训练墙钟（历史记录，非本轮） |
| 事件率 | **31.803 optimizer_completed/s**（不是 FPS） | 不适用（离线 post-processing） |
| N | **33,288** | 历史参照 |
| fixed40 全图 | **27.643978 dB / SSIM 0.837094** | 20.2259 dB / strict SSIM 0.69389 |
| fixed40 背景 | 无合法 ROI/mask，不报 | 21.0411 dB（Dynamic01 冻结 mask） |

说明：
- 两列序列、输入、评测域不同；只用于区分在线 budgeted 与离线 post-processing，**不作优劣比较**。
- “约 4.3k”只是 TB-1 历史 raw iteration；本轮以实际 5072 raw / 5054 completed 记录。
- 不把 step/s 写成 FPS，不预宣实时 30 FPS；不新增未经测量的 VRAM 比例。
- 19.4–20.2 dB 是既有配置参照，不是普适质量上限；如需比较，只列同序列 dB 差，必要时按 MSE 换算，不用 dB 的对数比例。

---

## 12. 偏离、问题与限制

1. **首次零优化启动失败**：`/use_sim_time` 未显式 false；已计入 launch_failure 1/3，修复后 CPU 复验并重冻结。它不是 attempt，也没有优化步。
2. **fixed40 有 7 帧未进入 lifecycle**：ordinal 5/8/10/12/13/26/31 因低运动/离群/未同步未进入 CameraProvider lifecycle；它们仍在事前冻结的 fixed40 清单内，用离线 ATS pose 完成评测，未参与训练。fixed40 仍 40/40 可评。
3. **无 ROI/mask**：Occlusion01 没有冻结检测缓存；空 cache 使所有训练帧走 `no_box` 全图分支。未复用 Dynamic01 mask/Person16，未新增检测 GPU。unmasked 比例 1.0；不报背景指标。
4. **pair_live 未开启**：pair_live 的 source-record 映射依赖新的 bag index/hash，与本轮“无新 hash”冲突；因此用离线真实 ATS 复现绑定 eval pose。该复现已在 A6 pair_live 上 0 不匹配；33 个进入 provider 的 fixed40 运行时平移与清单最大差 1.8e-15 m。
5. **ATE 是异原点代理**：外参/杆臂未核实；不猜填、不作为正式 ATE 或 <5 cm 承诺。
6. **单序列、单 seed、单 attempt**：只证明第二序列协议可迁移与读数可交付；不证明泛化、动态改善或 SOTA。
7. **跨序列 PSNR 不可比**：Occlusion01 低纹理导致全图 PSNR 偏高；本轮不据此推断优越性。
8. **派生 `/rgb_img` header 不是源时间**：已用逐像素内容映射到 source_ns；运行时身份用 record index + source_ns/frame_index；未未来回填。
9. **估计器约定**：TB-1 默认 `lidar_legacy` 把 odom 当 LiDAR pose；本轮沿用未改。FAST-LIVO2 实际 odom 是 IMU pose，因此存在已知的杆臂近似；这是 TB-1 历史约定，不是本轮调参。

---

## 13. 证据索引与复现

根：`output/stage_sota/cross_c1/`

| 目录/文件 | 内容 |
|---|---|
| `input/raw_bag_probe.json` | 原始 bag 话题/计数/解码尺寸/VRPN 统计 |
| `input/derived_bag_manifest.json`、`derived_record_coverage.csv` | 派生 bag 三 topic 清单与逐记录覆盖 |
| `input/source_map.jsonl`、`source_map_summary.json` | 2840 帧派生→源映射（精确 L2=0） |
| `input/identity_split.json`、`valid_rgb.csv` | 2790 身份、split、source_ns、record index |
| `input/fixed40_eval_manifest.json` | 40 个事前冻结 test 相机、K、w2c |
| `input/segment.json`、`calibration.json` | T_valid/源跨度/K/外参/pose 约定 |
| `input/empty_detection_cache.json` | 本序列空 ROI cache（原生无框） |
| `config/` | 本地 replay launch 与参数副本 |
| `replay/run/` | 回放 commands、日志、派生 bag、run_meta |
| `cpu/check_inputs_cpu.json` | 24 项 CPU 门 |
| `cpu/check_exclusion_entry.json` | 8 项真实入口排 test |
| `freeze/pre_gpu_freeze.json` | 启动前路径/大小/mtime 冻结（无新 hash） |
| `source/repo/` | 独立 TB-1 源码副本 |
| `source/diff_vs_gs_a6.patch` | 相对 A6 的最小 diff（仅 `utils/source_identity.py`） |
| `runs/Q_clean/launch_failures.json` | 零优化启动失败计数 1/3 |
| `runs/Q_clean/attempts/20261110T090700Z_cross_c1/` | 失败留档（无优化） |
| `runs/Q_clean/attempts/20261110T090900Z_cross_c1/` | 唯一 attempt 全部证据（commands/logs/guard/r4/model/checkpoint） |
| `results/cross_c1_summary.json` | 汇总 |
| `results/conservation.json`、`leakage.json` | 守恒与零 test RGB |
| `results/fixed40_exclusion.csv` | 逐 fixed40 的 observation/lifecycle/probe |
| `results/fixed40_metrics.json`、`online_budgeted_run.json`、`offline_reference.json` | 论文表输入 |
| `results/gt_texture.json` | GT 低纹理上下文 |
| `results/evidence_index.json` | 全部证据路径/大小/mtime |
| `final_eval/summary.json`、`per_image.csv`、`renders/*.npy`、`panels/` | 终点 float 渲染、逐图 CSV、代表图 |
| `ate/` | ATE 代理 summary、匹配 CSV、原始轨迹 |

复现入口（只列本轮实际使用；唯一 attempt 的权威完整 argv 见 `runs/Q_clean/attempts/20261110T090900Z_cross_c1/actual_commands.txt`，下面占位符需替换为同一路径）：

```bash
# CPU: raw bag metadata
source /opt/ros/noetic/setup.bash
/usr/bin/python3 cross_sequence/probe_bag.py \
  --bag /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag \
  --out output/stage_sota/cross_c1/input/raw_bag_probe.json

# CPU: source map / identity / K / fixed40
/usr/bin/python3 cross_sequence/build_source_map.py --source-bag <raw> --derived-bag <derived> \
  --out-jsonl output/stage_sota/cross_c1/input/source_map.jsonl \
  --summary output/stage_sota/cross_c1/input/source_map_summary.json
/usr/bin/python3 cross_sequence/prepare_inputs.py --derived-bag <derived> \
  --source-map output/stage_sota/cross_c1/input/source_map.jsonl \
  --bag-manifest output/stage_sota/cross_c1/input/derived_bag_manifest.json \
  --calib-yaml config/pinhole_m3dgr.yaml \
  --out-dir output/stage_sota/cross_c1/input \
  --raw-bag /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag

# CPU gates
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_sequence/check_inputs_cpu.py ...
/usr/bin/python3 cross_sequence/check_exclusion_entry.py ...

# GPU: single attempt (detached; exact command in attempt/actual_commands.txt)
source /opt/ros/noetic/setup.bash
setsid nohup /home/zcyf/anaconda3/envs/gs_env/bin/python cross_sequence/run_attempt.py \
  --attempt-root <attempt> --port 11581 > <attempt>/supervisor.log 2>&1 &

# GPU: endpoint eval (3.22 s)
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_sequence/eval_fixed40.py ...

# CPU: ledgers / ATE
/home/zcyf/anaconda3/envs/gs_env/bin/python cross_sequence/analyze_run.py ...
/usr/bin/python3 cross_sequence/ate_eval.py ...
```

> 注：publisher 使用 `/usr/bin/python3` + ROS Noetic；train 使用 `gs_env` 且需先 source ROS（`PYTHONPATH` 提供 `rospy`）。`rosbag` 只在 `/usr/bin/python3` 下使用，避免 gs_env 的 `Cryptodome` 缺失。

---

## 14. 待 Reviewer 核验清单

1. `input/identity_split.json` 的 2790 条身份、`frame_index%8` 规则、40 个 fixed40 是否在 GPU 前冻结（`freeze/pre_gpu_freeze.json` mtime 早于 attempt）。
2. `cpu/check_inputs_cpu.json` 24/24 与 `cpu/check_exclusion_entry.json` 8/8；真实 bag/provenance/resolver，不是伪夹具。
3. `run_result.json` rc=0、`launch_failures.json` 1/3、失败 attempt 无优化证据；唯一成功 attempt 无重跑。
4. `results/leakage.json` 与 `results/fixed40_exclusion.csv`：test updates=0、selected/completed test uid=[]、40/40 fixed40 skipped_test、history replay 非 train=0。
5. `results/conservation.json` 六项检查全 true；`handshake_report.json` published=expected。
6. `final_eval/summary.json`、`per_image.csv`、`renders/*.npy`：40/40、无非有限值、float 渲染保留。
7. `source/diff_vs_gs_a6.patch` 仅身份解析薄适配；无外部 FAST-LIVO2 修改；无 Dynamic01 mask/Person16。
8. `ate/ate_summary.json` 的“异原点代理”标签、单全局 SE(3)、不估尺度、不搜时延；不作正式 ATE。
9. 论文表只分栏，不跨序列比较；31.803/s 不被写成 FPS；无 PSNR 百分比、无新 VRAM 比例。

---

**最终交接**：本轮实际完成 §26 C1-0..C1-3；唯一在线 attempt 成功；fixed40 完整可评；零 test RGB 泄露；守恒闭合；报告与全部可追溯产物已落盘。待 Reviewer 独立核验上述证据。
