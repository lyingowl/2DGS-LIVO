# E-S6-R3 dense map 审计：`publish/dense_map_en` 与训练速度

日期：2026-10-11。只读分析，未跑 GPU 训练、未 commit、未改已有文件。临时脚本在 `/tmp/dense_audit/`（`fps_scan.py` 扫 `fps_log.csv`，`tqdm_scan.py` 扫 `train_stdout.log`/`train.log` 的 tqdm `iter/s`）。

速度口径：
- `tqdm`：train_stdout 里 tqdm 显示的 `iter/s`，是瞬时的平滑值。下文统一用**后半程中位数**。
- `fps_log`：`fps_log.csv` 的 `fps` 列，即 5 s 窗口里的训练迭代数/秒，也是**训练迭代速度**，不是渲染或发布 FPS。

## 1. 「>20 iter/s」的出处

### 事实
- **证实了，但只出现在离线 replay（`--offline_replay_dir`）的 run 里。这类 run 不同机跑 FAST-LIVO2，没有 ROS 实时数据流。** live 路径（同机运行 FAST-LIVO2 + rosbag，sim clock）的稳态从未超过 20 iter/s。live 下有效 run 的 tqdm 后半程中位数是 16.1–16.9，`fps_log` 中位数约 16；`train_stdout` 里能看到 22–27 iter/s 的瞬时峰值（例如 `s6_r3q1_live_run002_raw_results/train_stdout.log:1138-1244`），属于短时波动。
- 有一个 live 例外：`optim_v001`，33 it/s。这个 run 被判为伪加速，不能当性能样本：`e_s6_r2_optimization_results.md:163-169`，64 次 extend 全部 IndexError。
- `r3q0_smoke` 是 live 的 1000 iter 冒烟，18.8 it/s。

| run_id | 日期 | 口径与数值（后半程中位） | 点云来源 / 点数 | 末高斯数 | commit | 主要配置 |
|---|---|---|---|---|---|---|
| `output/S1_1_static_baseline/W-{C,D}_seed*` | 2026-08-31 | tqdm 35.4–37.8；全程中位 42–43 | replay `record_run_v3/recordings/run_003`（6913 帧点云，每帧中位约 984 点） | 约 65K–88K | `33a9182` | 1000 iter；`replay_start_keyframe=201`；`replay_max_keyframes=32`；window 32；SH3；res −1；`dynamic_mask_from_depth/residual=False` |
| `output/S2_1_sliding_window/W-*` | 2026-08-31 | tqdm 43.8–44.8 | 同上，`replay_ingest_every_n_iters=34` | 约 80K | `860507d` | 970 iter；其余同上 |
| `output/eb2/arm{1,2,3}_*` | 2026-09-14 | tqdm 51–62 | 同上，从 kf150 起，window 150 | 90K–132K | `bb79011` | 1000 iter |
| `output/s6/rb_{default,o1,o2a,o3,o4,o4b}_smoke` | 2026-09-22 前后 | tqdm 70–74；fps_log 63–66 | 同上 | 58,857 | 各不相同 | 只有 300 iter，冒烟用 |
| `output/s6/r3q1_replay_human_s{0,1}`、`r3q1r_human_s{0,1}_iso` | 2026-10-08 | fps_log 中位 59.6 / 62.2；iter_ms 中位 15.7 / 14.6 | replay `r3q0_ctl001/replay`（2689 帧，每帧中位约 1147 点） | 峰值约 250K | `2a62990` / `78dc9c6` | 5000 iter；`test_every=0`；ingest 每 8 iter 一次 |
| live 基线 `output/s6/rb_diag026`（S1） | 2026-10-10 | tqdm 16.3；fps_log 16.6；iter_ms 中位 59.3；总吞吐 13.47 it/s | 同机 FAST-LIVO2 `/cloud_registered` | 约 44.7K | `b238d19` | 30000 iter（墙钟截断约 1800）；`test_every=8`；window 32；SH3；res −1 |

- 上表各 run 记录的 `dense_map_en`：live 的 `rb_diag*` / `phase3*` 的 `ros_params.yaml:94` 都是 `false`。replay 源 `run_003` 是用 `roslaunch fast_livo mapping_m3dgr_mid360.launch` 录的（`docs/stage1/run003_recording_protocol.md:32`），这个 launch 加载 `config/m3dgr_mid360.yaml:70 dense_map_en: false`。`r3q0_ctl001` 是 live run 顺带录的，同样是这条 launch。
- **全部历史数据里，没有任何一个训练 run 用 `dense_map_en=true`。**

### 与 S1 基线的差异（只列有证据的，不做因果断言）
1. **数据通路**：replay 直接从 npz 读数据，不同机跑 FAST-LIVO2/rosbag/roscore；live 走 ROS 回调和 sim clock。按 `slam_cfg.json` 的 `offline_replay_dir` 区分。
2. **单次迭代耗时**：live 的 iter_ms 中位 59.3 ms，replay 是 14.6–15.7 ms（`fps_log.csv` 的 `iter_ms_mean`）。live 的 `data_wait_ms_mean` 约等于 0，说明差距不在等数据。
3. **配置开关**：S1 基线（以 `rb_diag026` 为代表）对比 replay run，以下开关不同（replay run 一侧为 False 或缺省）：`dynamic_mask_from_depth=True`、`dynamic_mask_from_residual=True`、`publish_dynamic_voxels=True`、`enable_render_breakdown=True`、`verbose_slam_logs=True`、`lockfree_dedup=True`。由 `/tmp/dense_audit` 对 `slam_cfg.json` 做 diff 得到。
4. **迭代总数与 densify 阶段**：S1_1、eb2、smoke 的 run 只跑 300–1000 iter，densify 从 500 才开始；live 基线跑到约 1800 iter。
5. **高斯数不是 replay 更快的原因**：replay run 的高斯数（58K–250K）**高于** live（约 45K），replay 反而更快。

### 未验证项
- 上述哪一项是 live 变慢的主因，没有做单项消融。
- `m3dgr_mid360.yaml` 在 FAST-LIVO2 仓里是 untracked 文件（`git status`），2026-08 录 `run_003` 时它的内容无法从 git 追溯。

## 2. dense map 影响速度的机制

### 事实：`/cloud_registered` 在训练中的用途
- `ros_bridge.py:23,54` 订阅 `/cloud_registered`；`pc_callback` 在 Python 里逐条消息解析 xyz/rgb/normal，算统计量，然后入队（`pointcloud_queue` maxsize 500，`:95`），同时写入 `_pc_cache`（最多 30 条，`:28,309`）。这一步的 CPU 和 GIL 开销与点数 N 成正比。
- **初始化与新增高斯**：`PointCloudProvider`（`scene/__init__.py:503+`）。第一帧点云用于 bootstrap。之后每帧点云依次经过：
  1. `min_new_points` 过滤（`:726`）
  2. `_sample_pointcloud`：0.05 m 体素去重，再按距离设 keep 概率（默认 1.0 / 0.6 / 0.3，灰色点再乘 0.5）（`:1197-1240`；`train_slam.py:4170-4180`）
  3. 与现有地图去重（`:876`）
  4. `extend_xyz`

  这条路径决定高斯数的增长。
- **深度监督**：相机绑定 LiDAR 深度时，`get_lidar_depth_with_metadata` 从 `_pc_cache` 里取时间最近的**一帧**点云投影成深度图（`ros_bridge.py:357-402`），单帧开销是 O(N)。
- **动态体素**：`dynamic_voxel_map.update` 的输入是深度残差掩膜反投影出来的点（`train_slam.py:3082-3085`），**不直接**使用 `/cloud_registered`。

### 点数增加影响 it/s 的路径（推理，未测）
- (a) 回调解析和统计开销随 N 线性增长，在 GIL 上与训练线程竞争。
- (b) dedup/extend 开销与 N 相关，而且它和训练共用 `gaussians_lock`（lockfree 模式下锁外执行，但提交时仍需拿锁）。
- (c) 高斯数增长会抬高 raster 和 optimizer 的耗时。FAST-LIVO2 降采样用的是 `filter_size_surf=0.1`（`m3dgr_mid360.yaml:25`），比训练端 0.05 m 体素粗。dense 点云里间距在 0.05–0.1 m 的点能通过训练端体素去重，所以每帧新增点**可能**变多。
- (d) 深度投影开销随 N 增长。
- 参照点：`optim_v002` 的地图膨胀到 274K 点，稳态 FPS 回落到 11.8（`e_s6_r2_optimization_results.md:170-173`）。这说明高斯数增长对 it/s 影响显著，但那个 run 与 dense 无关。

### 可比数据
- **训练速度：无可比数据**，没有任何训练 run 用过 dense。
- **点数（离线读已有 manifest，没有读 bag、没有启动训练）**：M-detector 两次 run 的 body cloud 来自同一套 FAST-LIVO2 节点，区别只在 `dense_map_en`。
  - `output/s6/r3q1_mdetector`（derived 降采样流）：每条消息中位 1663 点，总计 14.56M 点 / 4090 条。
  - `output/s6/r3q1_mdetector_dense`：每条中位 2622 点，总计 32.71M 点 / 5078 条。
  - 按 stamp 精确匹配上的 2828 条里，dense/非 dense 的点数比中位 **1.83×**（p10 0.77，p90 5.85）。
  - 大帧（>4000 点）中位 8125 → 15016。
  - 报告口径给的是 1327 → 3410（`e_s6_r3_q1_report.md:177-178`），统计子集不同，所以数值和上面不一致。

### 未验证项
- 点数增加约 1.8× 之后，体素采样和 dedup 后的新增高斯数、以及 it/s 实际变化多少，没有测量。

## 3. dense map 是否必需

### 主线训练：**不需要**
- 事实与证据：
  - 主线 runner 固定用 `mapping_m3dgr_mid360.launch`（`scripts/s6_run_online.py:532`），对应 yaml 是 `dense_map_en: false`。
  - 主线全部有效 run 的 `ros_params.yaml` 都记录 `false`。
  - Stage 1 的 20 dB 结论和 S1/O4c 的速度基线都在非 dense 条件下得到。
  - plan.md:2881 定为「轴二以 human pilot 为唯一口径，M-detector 降为附录」，所以主线不依赖 M-detector 的输入密度。
- 未验证项：dense 是否会提升主线训练质量，没有数据。

### M-detector 附录：**复现 `--live` 臂需要**
- 事实与证据：
  - `scripts/s6_run_mdetector_replay.py:155-157`：`--live` 的定义是「Run FAST-LIVO2 (dense_map_en override) live on the raw bag」。默认 launch `/tmp/opencode/mdet_dense_mapping.launch`（`:36`）已经不存在（plan.md:2951）。
  - 设计意图：`s6_r3q1_mdetector_interface.md:113`「dense 数据生成时临时覆写 `publish/dense_map_en=true`」；`e_s6_r3_q1_report.md:174-183` 把 dense 作为两条输入流之一，用来记录「稀疏性根因」。
  - 当时的 dense run 的 `fastlivo.log` 里有 `/publish/dense_map_en: True`。
  - 结果对比：dense 流的动态像素比降采样流多（1156 vs 449），已知像素也多（769K vs 406K），见 `s6_r3q1_mdetector_raw_results/mask_pack_meta_{live_dense,derived_downsampled}.json`。附录 M-detector 口径 replay 用的是 dense mask 包：`r3q1_replay_mdet_s*` 的 `prequential_mask_dir=output/s6/r3q1_maskpack_dense/masks`。
  - M-detector 上游：README（`mdetector_ws/src/M-detector/README.md:92-101,142-148`）要求输入 `/cloud_registered_body`，配合 FAST-LIO 使用；`config/mid360/mid360.yaml` 设 `points_num_perframe: 30000`，`max_pixel_points: 20`。**它没有对输入密度写出明文要求**，但这些参数是按每帧完整扫描设计的。
- 未验证项：
  - 只用非 dense 流的话，附录结论会怎样变化，没有评估。
  - dense 流本身仍然很稀疏（unknown 约 98%）。dense 改善了覆盖率，但不足以形成 dense 2D 标签（`e_s6_r3_q1_report.md:181-183`）。

### 新建的 launch
- 文件：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_m3dgr_mid360_dense.launch`。它是现有 launch 的复制，只有两处差别：
  - 第 2 行的注释改了。
  - 在顶层 `<rosparam command="load" .../m3dgr_mid360.yaml>` 之后加了 `<param name="publish/dense_map_en" type="bool" value="true"/>`。放在顶层的原因：`main.cpp:6` 用全局 `ros::NodeHandle nh`，`LIVMapper.cpp:119` 读到的参数名是 `/publish/dense_map_en`；yaml 也是在顶层加载，不在节点内。
- 验证（只解析，没有启动节点）：
  - `xmllint --noout` 通过。
  - `roslaunch --dump-params` 输出：新 launch 为 `/publish/dense_map_en: true`，原 launch 为 `false`。
  - `roslaunch --nodes` 的节点集合与原 launch 一致（image_transport_1 / laserMapping / rviz / republish）。
- 建议用法（runner 默认路径未改）：
  ```bash
  python scripts/s6_run_mdetector_replay.py --live \
    --livo-launch /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_m3dgr_mid360_dense.launch \
    --fast-livo2-config /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml \
    --out-dir output/s6/<新目录>
  ```
  这样 launch 与 relay 都加载同一份 `m3dgr_mid360.yaml`，`launch_config_consistency` 预期为 `same`。
- 未验证项：
  - 这份 launch 没有真正启动过，与旧 `/tmp` launch 是否完全等价也无法确认。旧日志只能证明节点名和外参数值相同。
  - `--live` 端到端没有跑。

## 4. 结论
- 用户记得的「>20 iter/s」**被证实，但只出现在离线 replay 配置下**：S1_1 static baseline 等 run，replay `run_003`，35–44 it/s，2026-08-31。这些 run 同样是 `dense_map_en=false`，**与 dense 开关无关**。live 非 dense 的稳态从未超过 20。
- 「选非稠密就能超过 20」这个说法没有证据支持。数据显示，速度差和 replay/live 通路、迭代耗时以及一组诊断开关同时出现，因为没有做消融，归不到哪一项。
- dense 会让每帧点数增加约 1.8×（中位）。它影响训练速度的路径有：回调解析、extend/dedup、高斯数增长、深度投影。**训练速度方面没有可比数据。**
