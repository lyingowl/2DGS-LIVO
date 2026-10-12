# E-S6-R3 live 与 replay 每迭代耗时差距审计（约 4×）

日期：2026-10-11。只读分析：未跑 GPU、未启动 ROS、未改已有文件、未 commit。P1（`s6_run_p1_pairs.sh`）运行期间未启动任何进程；P1 结束后也没有跑任何实验。
临时脚本位于 `/tmp/gap_audit/`：`cfgdiff.py`（slam_cfg 逐键 diff）、`scan.py`（全部 run 的开关与 fps_log 中位数）、`seg.py`（loss_log 分段）、`sub.py`（`[TIMING]`/`[TIMING_SUB]`）、`td.py`/`tail.py`（`[TIMING_DETAIL]`）、`lockcorr.py`（`[LOCK_PROFILE]`）。
口径：除特别说明外，数值取 `iter>100` 的中位数。`iter_ms` 指 fps_log 的 `iter_ms_mean` 中位数，`iter_total` 指 loss_log 的 `iter_total_sec`。

## 0. 结论摘要

- **事实**：目前能锁定的单一差异，是 replay 路径**没有在线点云摄入线程**。`ReplayPointCloudProvider` 在 bootstrap 时把全部点云一次性拼接（`replay_bridge.py:547`），之后不再有 extend/dedup。live 路径的 `pc_provider_ingest` 线程则全程满载：点云队列始终 499/500，`drop_full` 约为接收量的 52%。在 rb_diag030 的 143.6 s 墙钟内，该线程花了 53.3 s 跑纯 Python 的 3×3×3 体素 dedup 循环（`scene/__init__.py:1150-1165`）。
- **最接近消融的已有数据（相关，不是严格单因素）**：`output/record_run_v3` 走 live 路径（FAST-LIVO2 + rosbag + ROS 回调），但加了 `--freeze_map_after_bootstrap --disable_pointcloud_sampling`，iter_total 中位为 **12.1 ms**（约 88K 高斯）。同一套训练配置、只是不冻结地图的 `output/ab_online/off`，iter_total 中位为 **62.8 ms**（约 43K 高斯）。两者 cfg 的逐键 diff 只有这两个开关和 commit（b98a5b7 vs 45767bd）。
- 已有数据**基本排除**以下几项作为主因：FAST-LIVO2 同机负载、rviz、诊断开关、动态掩膜/体素、高斯数、分辨率/窗口。证据见 §2。
- 4× 的形态是 **live 下所有 GPU/host 分段同比膨胀约 2–5×**（§2.2）。这种形态符合"训练线程被另一个 Python 线程抢 GIL、kernel 下发被拖慢"的机制，但**这一机制本身未验证**。

---

## 1. 差异清单

### (a) 训练配置

**事实**：同 commit 配对 `r3q1_live_run001`（live）对 `r3q1_replay_human_s0`（replay），均为 commit `2a62990`。`cfgdiff.py` 的差异键只有：

| 键 | live | replay |
|---|---|---|
| offline_replay_dir | '' | output/s6/r3q0_ctl001/replay |
| dynamic_mask_from_depth / _from_residual | True / True | False / False |
| publish_dynamic_voxels / dynamic_voxel_frame_id | True / camera_init | False / '' |
| frame_identity_probe_path | 有 | '' |
| test_every | 8 | 0 |
| replay_ingest_every_n_iters | 0 | 8 |
| iterations / save_iterations | 30000 | 5000 |
| prequential_mask_dir | '' | calibration masks |

- 两边相同：window_size=32、sh_degree=3、resolution=-1（实际 320×240）、use_lidar_depth_loss=True、lockfree/vectorized/epoch dedup 全为 False、masked adam=False。
- 代表性 S1 live `rb_diag026`（b238d19）与 `r3q1_live_run001` 相比，多开了 `verbose_slam_logs`、`enable_render_breakdown`、`lockfree_dedup`，iter_ms 为 59.3 vs 67.5。
- 代码版本：S1_1（33a9182）到 b238d19，训练关键路径 `git diff --stat` 为 5 文件 +2581/−163（train_slam.py 1423 行，replay_bridge.py 590 行）。同 commit 配对（2a62990）已经消除了版本差异；5cb6f4d 到 2a62990 只有 +184/−37（prequential/探针，门控）。
- **证据**：`output/s6/{r3q1_live_run001,r3q1_replay_human_s0,rb_diag026}/slam_cfg.json`；`git diff --stat 33a9182 b238d19 -- train_slam.py gaussian_renderer/__init__.py scene/ ros_bridge.py replay_bridge.py`。
- **未验证**：S1_1 那批 replay run（33a9182）与 live 的差距中，有多少来自代码版本。同 commit 配对中差距仍是 15.7 vs 67.5 ms，所以版本不是必要条件。

### (b) 每迭代工作量（日志实有字段）

| 字段 | live r3q1_live_run001 | replay r3q1_replay_human_s0 | live rb_diag013 | replay rb_o4b_smoke |
|---|---|---|---|---|
| points（高斯总数）中位 | 26.6K | 132K | 23.5K | 58.9K |
| visible_points 中位 | 7.2K | 10.5K | 7.6K | 15.6K |
| lidar_valid_pixels 中位 | 797 | 942 | – | – |
| 图像 | 240×320（`[gt] shape`） | 240×320（npz image 240×320×3） | 240×320 | 240×320 |
| 每迭代渲染视图 | 1（训练循环只调用一次 `render`，`train_slam.py:2821/2832`） | 1 | 1 | 1 |
| window_size | 32 | 32 | 32 | 32 |
| iter_ms | 67.5 | 15.7 | 59.4 | 15.3 |

- **事实**：replay 的高斯数和可见数都**更多**，却更快，所以工作量不能解释这个差距。
- prequential_eval 在两边都开（每帧首次被选中时多一次 render）。

### (c) 数据流与同步

| 项 | live | replay | 证据 |
|---|---|---|---|
| ROS 节点 | `rospy.init_node`；`ApproximateTimeSynchronizer`（img+odom）+ `/cloud_registered` 订阅，回调在 rospy 线程里用 numpy 解析 | `_install_offline_rospy_fallbacks()`，无回调线程 | `train_slam.py:1976-1980`，`ros_bridge.py:118-131,276+` |
| 相机摄入 | `cam_provider_ingest` 线程：建 Camera（`.cuda()` 位姿矩阵）+ `get_lidar_depth_with_metadata`（点云 `.cuda()` + 投影） | 启动时预构建；`advance()` 每 8 iter 往 deque 加一帧 | `scene/__init__.py:262,355-385`，`ros_bridge.py:466-474`，`replay_bridge.py:368-431` |
| **点云摄入/extend** | `pc_provider_ingest` 线程：采样 → **纯 Python 3×3×3 dedup**（`:1150-1165`）→ `extend_xyz`；dedup 前在锁内做一次 `get_xyz.cpu()` 快照（`:862`） | **无**。bootstrap 时一次性拼接全部点云（`replay_bridge.py:547`），之后不再 extend | 见左 |
| 锁 | `gaussians_lock` 覆盖整个迭代（`train_slam.py:2792`）；ingest 每次 extend 都要拿锁 | 同一把锁，但没有竞争者 | – |
| 训练线程同步点（两边相同） | `visibility_filter.sum().item()` ×2（`:2857,2867`）；`torch.quantile`（`:3021`）；动态掩膜开启时多一次 `.item()`（`:3055`）和 `_dynamic_mask_to_world_points` 的 `.cpu()`（`:376`）；`loss.item()` 等（EMA） | 同左，只是没有动态掩膜分支 | – |
| wait/sleep | 窗口为空时 `sleep(0.02)`，计入 data_wait | 同左 | `train_slam.py:2697` |
| 发布 | render/gt/overlay 每 50 iter 一次；dynamic_voxels **每 iter 一次** | 无发布器（`:2328` 只在 live 下创建） | `train_slam.py:3516,3690` |

**事实（摄入线程负载）**：
- rb_diag030 的 `[LOCK_PROFILE]` 末行：`extend_dedup_ms=53323`、`extend_ms=73749`、`extend_n=1301`、`ingest_hold_ms=22914`、`ingest_wait_ms=62012`、`train_hold_ms=86849`。run 墙钟为 143.6 s（s6_run_meta）。
- `[PointCloudProvider][PC_STATS]` 的 qsize 全程 499；`[SLAMDataBridge][PC_STATS]` 为 `recv=5400 enq=2536 drop_full=2801`。
- rb_diag004/005、r3q1_live_run001、iso_w2 的 drop_full 都在 2450–2800。
- 每次训练迭代之间，平均有 1.92 个点云完成处理（`lockcorr.py`）。

**事实（data_wait）**：所有 live 与 replay run 的 `data_wait_ms_mean` 都≈0。另外 `1000/iter_ms` 与 fps 一致（live 14.8 vs 14.6，replay 63.6 vs 59.6）。所以差距是"**每迭代更贵**"，不是"迭代之间有空等"。

**未验证**：GIL 竞争的实际份额。环境里没有 py-spy，也没有 GIL 统计。gs_env 为 Python 3.9.25，默认 switch interval 5 ms（未读 `sys.getswitchinterval()` 的运行时值）。

### (d) 外部负载

| run | FAST-LIVO2 | rviz | gpu_util 中位 / p90 | iter_ms |
|---|---|---|---|---|
| iso_w1 | 满载 | 有 | 29 / 41 % | 71.2 |
| iso_w2 | **不启动**（派生 bag） | 有 | 28 / 45 % | 70.6 |
| iso_w3 | 空转 | 有 | – | 70.9 |
| r3q0_ctl001 | **不启动**（派生 bag） | 无 | – | 61.5 |
| rb_diag016–025 | 满载 | **无** | – | 57.3–60.0 |
| rb_diag026–030 | 满载 | **有** | 34 / 47 %（026） | 59.3–61.2 |
| r3q1_live_run001 | 满载 | 无 | 26 / 41 % | 67.5 |

- **事实**：
  - 关掉 FAST-LIVO2 后 iter_ms 不变（w2 与 w1 差 0.6 ms；ctl001 为 61.5）。
  - 有无 rviz 差 ≤2 ms（016–025 对 026–030，跨 commit c1a5b1c/b238d19）。
  - live 下 GPU 利用率只有约 30%，说明 GPU 多数时间空闲，瓶颈在 host 侧。
  - rviz 的启动记录：rb_diag026 起 `_logs/rviz.log` 存在，016–025 没有（按 `ls _logs` 计数）。
- **证据**：`docs/stage6/s6_isolation_diagnosis.md:19-50`、各 `*_raw_results/gpu_util.csv`、`_logs/`。
- **未验证**：replay run 没有采过 gpu_util，所以不能对比两边的 GPU 利用率。各 run 的 CPU 占用没有记录。

### (e) 诊断开关

| 开关 | 热路径代价（读码） | 数据 |
|---|---|---|
| `--verbose_slam_logs` | 每迭代 new 一个 `IterSubProfile`，约 20 次 `time.time()`；每迭代 2 行 `rospy.logwarn`（`[TIMING]`/`[TIMING_SUB]`，`:3463`）；`[POINTS]` 每迭代 logwarn（`:2864`）；`[gt]` throttled 的 `.min()/.max()` 需要同步（`:2896`） | replay `rb_o4b_smoke`（vb=T, bd=T）iter_ms 15.3；live `r3q1_live_run001`（vb=F, bd=F）67.5 |
| `--enable_render_breakdown` | render 前后各一次 `torch.cuda.synchronize()`（`:2815,2824`） | 同上 |
| `--enable_timing_detail` | CUDA event 每 4 iter 读一次（隐式同步） | rb_o4b_smoke 开启，仍为 15 ms |
| `--use_epoch_dedup` / `--lockfree_dedup` | 不在训练线程，只影响 ingest 线程的锁持有方式 | – |

- **事实**：诊断开关全开的 replay 是 15 ms，全关的 live 是 67 ms。开关不是差距主因。
- **未验证**：开关在 live 下的边际代价（rb_diag026 开 vs r3q1_live_run001 关，差 −8 ms，但两者 commit 和 lockfree 也不同）。

---

## 2. 定量归因（只用已有数据）

### 2.1 同 commit、同数据源

- `r3q0_ctl001`：live 路径、无 FAST-LIVO2、派生 bag，并在运行中录出 replay 目录。iter_ms 61.5。
- `r3q1_replay_human_s0`：回放**同一份录制**（`output/s6/r3q0_ctl001/replay`）。iter_ms 15.7。
- 两者 commit 为 5cb6f4d 与 2a62990，训练路径差 184 行（门控）。
- loss_log 分段中位（live r3q1_live_run001 / replay human_s0）：iter_total 64.5 / 12.1；render_loss 46.4 / 4.3；backward(host) 4.0 / 3.2；optimizer_step 11.3 / 4.0 ms。

### 2.2 分段同比膨胀（`[TIMING_DETAIL]`，同 commit 7eaf867：live rb_diag013 对 replay rb_o4b_smoke）

| 分段 | live | replay | 倍数 |
|---|---|---|---|
| raster_gpu_event | 4.66 | 0.87 | 5.4× |
| backward_gpu_event | 12.65 | 5.45 | 2.3× |
| render_post_wall | 5.52 | 1.28 | 4.3× |
| render_prep_wall 中位 / p90 | 1.03 / 46.7 | 0.38 / 0.54 | – |
| prep_zeros_alloc mean（030 vs o4b） | 9.64 | 0.12 | – |
| [TIMING] total | 43 | 13 | 3.3× |

- **事实**：live 高斯数（23.5K）**少于** replay（58.9K）。按高斯数分箱后，live 的 backward 在 20–45K 区间都是 11–12 ms，与点数无关（`tail.py`）。
- live 有 29–31% 的迭代 render_prep>20 ms（均值 41 ms）；replay 为 0%。
- **读法（推断，未验证）**：CUDA event 记录的是 stream 上两个事件之间的时间，host 下发 kernel 慢的时候，这段时间也会被拉长。所以即使 GPU 计算量更少，"GPU 段"也会变长。这一现象，加上 gpu_util 约 30%，指向 host 侧受阻，而不是 GPU 计算变贵。
- 动态掩膜/体素在 live 上的直接成本：`S.mask` 2 ms、`S.lidarprep` 1 ms、`S.postgt` 2 ms，合计约 5 ms。另外 `eb2/arm1_loss_mask` 在 replay 下开着 dd/dr，iter_total 为 13.8 ms。**掩膜不足以解释 45 ms。**

### 2.3 冻结在线 extend（相关证据）

| run | 路径 | extend | 高斯数中位 | iter_total 中位 |
|---|---|---|---|---|
| record_run_v3（b98a5b7） | live（FAST-LIVO2 + rosbag，按 `docs/stage1/run003_recording_protocol.md:32-48`） | **冻结**（+ 关采样） | 88K | 12.1 ms |
| ab_online/off（45767bd） | live（`rep=N`） | 开 | 43K | 62.8 ms |
| optim_v001（91237f6） | live | 64 次 extend 全部 IndexError（`e_s6_r2_optimization_results.md:163-169`） | 13K | 21.8 ms（伪加速） |

- **事实**：`cfgdiff` 显示 record_run_v3 与 ab_online/off 只差 `freeze_map_after_bootstrap`、`disable_pointcloud_sampling` 和 commit。record_run_v3 的 iter_ms 按高斯数分箱都在 10.5–12.8 ms。
- **未验证**：
  - ab_online/off 是否同机运行了 FAST-LIVO2（目录里没有 runner meta/log）。
  - b98a5b7 到 45767bd 的训练路径改动（+469/−76）是否影响速度。
  - optim_v001 的变快也可能来自可见数极低（中位 332）。
- 以上是**相关**。它和"摄入线程是主因"的假设一致，但不构成单因素证明。

### 2.4 无法用已有数据回答

- 摄入线程的 45 ms 中，GIL 占多少、锁等待占多少、CUDA 上下文争用（ingest 线程里的 `.cuda()`/`.cpu()`）占多少。rb_diag030 的 `lock_wait` 中位 0.32 ms、均值 4.1 ms，说明直接锁等待只占小部分。
- `lockcorr.py` 显示：有 dedup 完成的迭代 total 中位 41 ms，没有的 59 ms。这是采样相位造成的伪相关，不作为证据。

---

## 3. 消融设计（不执行，需用户冻结预注册）

公共设置：sim 时钟，`--stabilize-sec 10 --measure-sec 120`，`--timing-detail --render-breakdown`（这样各臂分段可比；breakdown 的同步各臂一致），`--no-rviz`，seed 0。每个 live run 约 3.5 min（启动约 40 s + 等数据 + 130 s + 收尾）。

| # | 命令要点 | 隔离因素 | 时长 |
|---|---|---|---|
| A0 | `python -B scripts/s6_run_online.py --run-id gap_a0 --mode full --clock-mode sim --no-rviz --timing-detail --render-breakdown --seed 0` | live 基线 | 3.5 min |
| A1 | A0 + **`--freeze-map`（需新增）** | 去掉 ingest 线程的采样/dedup/extend，但保留 ROS 回调和点云解析 | 3.5 min |
| A2 | A0 + `--vectorized-dedup`（已有） | 只把 dedup 从 Python 循环换成 numpy（C 层），extend 照常 | 3.5 min |
| A3 | A0 + **`--no-dynamic`（需新增）** | 去掉 dd/dr/publish_dynamic_voxels，使配置与 replay 对齐 | 3.5 min |
| R1 | `conda run -n gs_env python -u train_slam.py -s dummy -m output/s6/gap_r1 --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 2000 --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and --verbose_slam_logs --enable_render_breakdown --enable_timing_detail --fps_log_interval_sec 5 --fps_window_sec 5 --seed 0` | replay 打开与 live 相同的掩膜和诊断，作为同日 replay 对照 | 1.5 min |
| R2 | R1 + **`--replay_online_extend`（需新增）** | 反向验证：在 replay 里加入与 live 同款的后台 ingest 线程（按 manifest 时间推送点云，走同一个 `PointCloudProvider._process_cloud`） | 2 min |

- 最少集合为 **A0、A1、R1**，3 run，约 9 min。如果 A1 接近 R1，就把主因锁定在在线摄入/extend；A2 再区分 "Python dedup 循环" 与 "extend 本身"。完整 6 run 约 18 min。若要看方差，A0/A1 各加 seed 1，再加约 7 min。
- 若 A1 降幅不足：
  - 用已安装的 `/usr/local/cuda-11.8/bin/nsys` 对 A0 做 30 s `nsys profile -t cuda,osrt,nvtx --sample=cpu`，直接看 kernel 下发间隙和线程占用（另 1 run，约 4 min）。
  - 或新增 `--gil_switch_interval`（train_slam.py 启动时 `sys.setswitchinterval`），检验 GIL convoy 假设。

**需新增的开关**：
1. `s6_run_online.py --freeze-map`：在 `ts_cmd`（`:539-570`）里透传 `--freeze_map_after_bootstrap`。train_slam 已有该参数（`:4195`，生效于 `:2306`）。
2. `s6_run_online.py --no-dynamic`：从 `:541-542` 的固定串中去掉 dd/dr/fuse/frame_id/publish。
3. `train_slam.py`/`replay_bridge.py --replay_online_extend`：让 `ReplayPointCloudProvider` 在 bootstrap 后起一个线程，复用 `PointCloudProvider` 的 extend 路径。
4. 可选：`train_slam.py --gil_switch_interval`。

**最可能贡献最大的一步**：A1（冻结在线 extend）。依据有三条：
- §1(c) ingest 线程满载，53 s 纯 Python dedup / 143 s 墙钟；
- §2.3 record_run_v3 冻结 extend 后，在 live 路径上跑到 12 ms；
- §2.2 分段的同比膨胀形态，加上 GPU 利用率约 30%。

注意：A1 会改变训练语义（地图不增长）。它只能用于速度归因，不能作为可交付配置。
