# CROSS-D1-R 报告：第 6/7 次前端真实失败、clock 单测与未定根因

- 轮次：CROSS-D1-R（AUDIT-20 + 用户重新分配第 7 次）
- Coder：OpenCode Go DeepSeek v4.1 Flash；实际 session `ses_e30673229ffeAF0UvL68VMGvNR`
- CPU 准备起点 `2026-11-12T11:51:04Z`，原截止 `12:36:04Z` 未重置。`12:32:00Z` 是状态记录时点，`12:32:56Z` 仍保存了 artifact；最终回复更晚，分阶段记录，不把文书返修时间伪归入 45 min。
- 第 6 次：`attempts/20261112T120306Z_fe6`，**已花，FAIL 全零**
- 第 7 次：`attempts/20261112T122415Z_fe7`，**已花，FAIL OOM**；purpose 为用户重新分配的 **official LIVO**（`img_en=1`），不是 LIO-only
- 第 8 次：**禁止**；GPU/训练/评测：**未启动**

## 1. 结论

第 6 次和第 7 次都实际启动了前端，但都未产出 odom/cloud/source-state。第 6 次有明确 adapter API bug（`rospy.Time.toNSec()`）；第 7 次 adapter 发布支路已修复（raw 2784、virtual 1392），但前端监测未推进，随后内核 **host RAM OOM** 杀掉 `fastlivo_mappin`（anon-rss 11,919,792 KiB = 11.36759949 GiB；total-vm 12,582,404 KiB = 11.99951553 GiB = 12.884381696 十进制 GB）。这是内核已证的 host RAM OOM，**不是 6 GB CUDA OOM**；total-vm 不是 RSS。

**必须撤回“主线程不 spin → /clock 不消费 → Rate 死锁”的因果链。** Noetic roscpp 的 `/clock` 订阅使用独立 internal callback queue，并由独立 internal queue 线程消费（官方 init.cpp 的 `clockCallback` → `Time::setNow`、internal queue 订阅和线程，见文末链接）；FE6 关闭栈也实际出现 `ros::internalCallbackQueueThreadFunc()`。因此不能把用户 `spinOnce` 当唯一 clock 路径。可保留的观测仅是：主循环只观察到一轮、monitor 线程直接采样本进程 `Time::now()` 停在同一值、内核 host OOM。哪一层/哪个进程先失去推进仍未知；`ros::Rate::sleep()` 只解释“若时钟停住时在等”，不解释时钟为何停，更不证明 VIO 死锁。FE7 没有存活期全线程 bt；只有 FE6 关闭时 Thread1 在 `Rate::sleep` 的栈，不能移植成 FE7 已取栈。

2784 张 × 1440×1080×3 的裸 payload 算术为 12.09697723 GiB，只是整次发布量级，**不是 OOM 时订阅队列深度/实测占用**；具体内存分配构成未测，raw 队列致 OOM 只是待验证积压解释。

## 2. 第 6 次（历史，保留）

| 项 | 值 |
|---|---|
| wall | 181.669 s |
| play_rc | 0（不构成成功） |
| derived bag / RGB / odom / cloud / state | 0 B / 0 / 0 / 0 / 0 |
| adapter received | 2784 |
| adapter raw / virtual | 0 / 0 |
| 错误 | `AttributeError: 'Time' object has no attribute 'toNSec'`，每个图像回调在发布前抛出 |
| monitor | `ros_now_ns=0`, `heartbeat=1`, `stage=3`, `sync_empty_lidar=1` |
| 栈 | 关闭时 `ros::Rate::sleep`；无候选时刻栈 |

第 6 次全零记录、181.669 s 和原 5 次 FAIL 均保留，未擦除、未重编号。

## 3. 第 7 次（用户重新分配，official LIVO）

### 3.1 运行事实

| 项 | 值 |
|---|---|
| attempt | `20261112T122415Z_fe7` |
| 授权 | 用户重新分配已有第 7 次；official LIVO repair validation，`img_en=1`；旧 VIO 证据→LIO-only 条件被取代 |
| wall | 170.599 s |
| 源窗 / wall 上限 | 140 s / 210 s |
| play_rc | 0 |
| derived bag | 286,840,225 B（约 0.267 GiB），仅 `/rgb_img` 1392 条 |
| RGB / odom / cloud / state | 1392 / 0 / 0 / 0 |
| adapter received | 2784 |
| adapter raw / virtual | **2784 / 1392**，decode_fail 0，header ns 精确 |
| clock_probe | 81 条，first 1710256665.2544703，last 1710256804.9774122，`get_time` 同步推进 |
| monitor | `ros_now_ns=1710256665254470438`（冻结在第一条 clock），`heartbeat=1`, `stage=3`, `sync_empty_lidar=1`，LiDAR/image/LIO/VIO 计数全 0 |
| watchdog | 164 行，candidate `early_15s lidar_enter=0 image_enter=0`，12:26:50 才触发；gdb pid 已不存在，未取到候选栈 |
| OOM | `fastlivo_mappin` pid 667510，total-vm 12,582,404 KiB = 11.99951553 GiB = 12.884381696 十进制 GB，anon-rss 11,919,792 KiB = 11.36759949 GiB；内核 host OOM；gdb 记录 `SIGKILL`。不是 CUDA OOM。 |

### 3.2 观测与未定项

- 前端 stage=3 写于 `sync_packages` 返回 false 之后、`Rate::sleep` 之前；monitor 是独立线程直接采样本地 `ros::Time::now()`，不是只抄 main 的 last_source。它支持“进程仍在写监测时本地 ROS 时间采样停滞”，不支持“第一次 spinOnce 消费了 /clock”的断言；初次 stage=3 甚至早于非零 clock。
- heartbeat=1、sync_calls=1、sync_empty_lidar=1、全部 LIO/VIO 入口 0，只能把未推进区间定位到首次无 LiDAR 同步之后；LiDAR enter/done/queued 与 image enter/dedup/queued 全 0，没有“已运行 VIO 但挂在内部”的正证据。
- 外部 clock 不是持续健康：FE7 watchdog 的 source_sec 在 12:24:32 首次为 1710256665.254470 后一直同值，直到 **12:26:50 才跳到 1710256803.357533（advance 138.103 s）**，随后 12:26:51/52 到 139.042/139.723 s。它的首次 advance≥15 正是 12:26:50，不是早先已观测 15 s 而延迟执行。
- `clock_probe.json` 只有累计 81 次 callback、首末/墙钟/get_time 摘要，**没有完整 81 条逐条序列**；只能证明首末累计覆盖约 139.723 源秒，不证明 140 s 期间持续连续或无丢 clock。
- 内核 OOM 在约 12:26:22；具体分配构成和“raw 队列致 OOM”的因果路径未测。发布端、连接/传输、观察进程之间哪一层失去推进，现有记录未区分。

**结论：** 不是已证的 VIO 死锁，也不是“clock 从未建立”。FE6 与 FE7 的差别必须保留：FE6 前端看到 0/不推进的 clock 和关闭时 `Rate::sleep` 栈；FE7 外部 probe 有累计推进，但 watchdog 外部 clock 也长期停值后跳变，且前端本地 clock 停在首值。**真实根因仍未证。**

### 3.3 监测与记录缺陷

- monitor 最后写于 **12:26:22**；watchdog 的 15 源秒 candidate 到 **12:26:50** 才请求，晚于 OOM。此时 gdb 父 PID **667508** 与 inferior **667510** 必须分开；667508 已消失，667510 被内核 OOM SIGKILL，**没有运行时全线程 bt**。不能把 roslaunch 的 “finished cleanly” 当成功，也不能说已精准定位官方 VIO 死锁。
- 迟到不能全归取栈代码：外部 clock 本身长期不推进、12:26:50 才跳变是主因之一；同时 graph 查询同步执行、`clock_pubs` 解析失败（见下）也影响监测。
- `clock_pubs=-1` 是 `rostopic info` 标题解析失败，不是“无发布者”。
- `candidate_utc` 被局部 summary 写入后又被 state 的 None 覆盖；实际 12:26:50 从原 CSV/stacks 恢复，写勘误，不篡改原文件。
- 用户在第 7 次已 spawn 后才补充的启动 wall guard 未生效；本次没有该 guard。

## 4. Clock-only 单例（非 SLAM）

两个有界单例均通过，未启动 FAST-LIVO/估计/地图/GPU/真场景完整回放：

| 单例 | 结果 |
|---|---|
| `attempts/20261112T121808Z_clock_only` | 真实 `rosbag play --clock`；**累计 callback 198**，1710256665.0001 → 1710256666.9913，`get_time` 推进；samples 只保存首 10 条 |
| `attempts/20261112T121946Z_clock_only_retest` | 加 `-u 2.0` + `rosbag record`；**累计 callback 196**，1710256665.0001 → 1710256666.9948，`get_time` 推进；samples 只保存首 10 条 |

条件入账：第一次 synthetic clock 单例（私有 master + 原 3 话题名的少量 `std_msgs/Header` + 真实 `rosbag play --clock` + 真实 Clock 订阅/`rospy.get_time`，≤20 wall s，无 FAST-LIVO/估计/地图/GPU/真场景完整回放）已通过，未发现问题。**第二次不是“有证修正后的复验”**，而是加 `-u 2.0` + `rosbag record` 的**普通额外复验/条件偏差**；它没有发现错误或修复，不能借 FE6 adapter bug 给这次 clock 调用补触发，也不能用“两次都通过/≤20 s”豁免。两次真实调用都入账，不追加测试。synthetic 通过不等于真实 bag clock 一定健康；累计 198/196 不等于连续健康。

## 5. 已完成的 CPU 修复与测试

1. **adapter rev2**：`toNSec()` → `to_nsec()`；真实 JPEG/CompressedImage/rospy.Time/记录型 publisher 调用真实 callback：5 帧 → raw 5、virtual 3、header ns 精确、尺寸正确。FE7 实测 raw 2784/virtual 1392，证明修复有效。
2. **watchdog rev2**：`read_last_complete_csv()` 拒绝 partial 尾行；真实 `rosgraph_msgs/Clock` 可读；FE6 错位大值不再冒充计数。
3. **gdb 路由**：父 gdb + SIGINT 对自有非 ROS `/bin/sleep 30` 在 1.584 s 内落全线程 bt、rc 0；未改 ptrace。
4. **rev3 WIP（未构建、未运行、未验证）**：
   - `LIVMapper::run()`：`ros::Rate(5000)` → `ros::WallRate(5000)` 仅是未验证候选，不能写成“已定位修复”；patch 在 `protocol/fe7_wallrate_fix.patch`，注释同步改为 candidate。
   - watchdog 启动 wall guard 也是未验证 WIP。
   - 因第 7 次已花且无第 8 次，**未构建、未运行**；不得冒充 6/7 版本或验收证据。

## 6. 产物与冻结

- FE6 frozen snapshot/日志原样保留。
- FE7 独立 attempt、命令、monitor/watchdog/clock probe、OOM 证据保留。
- 前端最终 binary 未变，复用已记录 binary SHA-256：`ec431b1b64dfeb910aeca1d2dac3a0c51264ee7452c0da0fae70fdf51bedf2cb`。**不再否认** R0 已发生 fixture binary 与 source snapshot 的额外普通 hash；只有最终 binary 是本轮所需完整性绑定，本轮返修不新增任何 hash。
- `record --lz4` 已写入 FE7 runner/命令；FE7 派生 bag 0.267 GiB（磁盘 274M），无损。
- FE7 的 commands、clock probe、monitor、watchdog、adapter stats、ledger 快照、kernel OOM 文本、派生 bag、frozen 配置均已保存；清单见 `attempts/20261112T122415Z_fe7/artifacts_manifest.json`。本轮返修未新增 hash。
- 状态：`recovery/status.json`；协议勘误：`protocol/protocol_rev1_erratum.json`；FE7 证据：`attempts/fe7_closeout_evidence.json`（如存在）。

## 7. 门与未完成项

| 门/任务 | 状态 |
|---|---|
| R0 单 scan 真实 C++ | done：61802→60389，returned，0.0040 s |
| R0 主循环复核 | done 仅到“主 loop 未观察第二次推进/本地 Time 采样停滞”；具体层未定位 |
| R0 binary/source 冻结 | done：仅最终 binary hash，FE7 复用 |
| R1 raw 20 Hz / virtual 10 Hz | done on FE7：2784 / 1392 |
| R1 颜色 UID sidecar | 代码就绪；FE6/FE7 无 cloud，未观察到真实发生项 |
| R1 test/unknown 消费拒绝 | not implemented，GPU 门 gap |
| 第 6 次 | FAIL 全零 181.669 s |
| 第 7 次 official LIVO | FAIL OOM 170.599 s；无第 8 次 |
| clock-only 真实来源 | 两个小环境累计推进；198/196 为累计 callback，非连续全序列；第二次为条件偏差的普通复验 |
| rev3 WallRate + 启动 guard | 已写，未构建/未运行；不作为本轮证据 |
| GPU 相机/坐标门 | notrun |
| 训练 / NVS / TLS 表面 / FPS | notrun |

## 8. 资源与下一步

- FE7 派生 bag 0.267 GiB。旧 `12.8 GiB/free 7.8 GiB` 只是估计、无历史测量来源，不能证明全过程 ≤14/≥4；本轮仅做一次当前 `du -sb/df` 盘点（2026-11-12T12:50:42Z）：Oxford output 13,632,986,896 B = 12.696708 GiB，free 7,943,302,592 B = 7.398708 GiB；仅证明当前，不回填历史峰值，也不证明全过程 ≤14/≥4。未删除旧/唯一资产。
- 收口核查：无残余私有 ROS/frontend/rosbag 进程（仅本 opencode session）；GPU compute apps NONE（仅查询）。CPU 起点 11:51:04Z、deadline 12:36:04Z 未重置；12:32:00Z 状态时点、12:32:56Z artifact 保存、最终回复更晚，分列不混。
- 当前是**真实失败/次数阻断**：5 次历史 + FE6 + FE7 共 7 次前端额度已用尽，无第 8 次、无 LIO-only。主 Planner 交独立 Reviewer；本报告不设计下轮、不等待科学方向批准，也不把 rev3 未运行的修复当已通过。
- 不声称独审 PASS；GPU/NVS/TLS/FPS 全部仍为 **notrun**；consumer 执行隔离、真实 9 射线、frontend 世界→TLS/COLMAP 参考链仍缺，未编为通过，不能以资产或 clock 单例充完成。

ROS Noetic 反证链接：https://raw.githubusercontent.com/ros/ros_comm/noetic-devel/clients/roscpp/src/libros/init.cpp（`clockCallback`→`Time::setNow`、`/clock` internal callback queue、独立 internal queue 线程）。
