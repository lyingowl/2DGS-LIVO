# CROSS-D1-R：第六次前端定位与消费隔离接口

## 决策和证据

第六次已于 12:03:06–12:06:07 执行，wall 181.669 s，odom/cloud/state/derived 均为 0；adapter 使用 Python `toNSec` 报错导致图像为 0，ROS clock 无有效推进。关闭时全线程栈的主线程位于 `ros::Rate::sleep`，不能据此判为原 VIO 缺陷。用户将既有第七次改为修复后的官方 LIVO 验证，`img_en=1`，源 140 s、wall ≤210 s；不新增次数或 GPU 预算，不再执行 LIO-only，无第八次。原训练 140/160/170 s 与独立评测 ≤180 s 的两个 CUDA 进程预算尚未使用，只有 GPU 门通过才运行。

复核 `runs/frontend/attempts/20261112T081000Z_frontend/logs/roslaunch.log`：`Get image` 3、`No point` 3，该版本没有 `CDBG msg`，不能称有 2 次 LiDAR 回调；`diagnostics/20261112T081800Z_diag20/logs/roslaunch.log` 同项为 3、3、`CDBG msg` 2。后者入口打印上限 5，`out_pts` 上限 8；日志缓冲和旧二进制与现 diff 对应关系未冻结，不能把打印数当真实累计数。两次日志显示早期以后缺少处理进展，支持定位主循环不推进；具体阻塞、死循环或输入/发布不足尚待区分，不把死锁写成已证结论。

`LIVMapper::run` 顺序为 `spinOnce → sync_packages → handleFirstFrame → processImu → stateEstimationAndMapping`；`handleLIO` 的空点分支直接 return。最值得优先观测的区域是下一次 `spinOnce` 中 `standard_pcl_cbk → Preprocess::process → xt32_handler`：第二个 `msg` 出现在 handler 入口，而没有 `out_pts`；但第一 scan 已进第二 handler 仅证明前一次 handler 返回，不能证明两条打印来自相同源码版本。若 stage 已离开该 handler，则反证这个候选；如果 `spinOnce` 返回、heartbeat 持续而 sync WAIT，则是供给/同步问题，不是主循环卡住。`sync_packages` 两个消费 while 每次 pop 或 break；`sig_buffer` 在所查代码只有 notify，没有 wait，不能据此声称条件变量死锁。`xt32_handler` 非 feature 分支遍历有界点数；feature 分支的 `give_feature` 有 `while (types[head].range < blind_sqr)`，须结合实际 `feature_enabled` 与栈判断，不能预判该分支运行。

## 最小 CPU 准备与版本冻结

在 `cross_dataset/oxford_spires/` 放一个独立 C++ fixture 源，以既存 `frames_probe/lidar_first.bin` 和原提取输出中的 width、point_step、fields、header 重建单条 `sensor_msgs::PointCloud2`；缺元数据时从原 bag 离线读取同一条消息的头与字段核对，不发布、不运行前端循环。用同一工作区 catkin 构建 fixture，链接实际 `src/preprocess.cpp` 及其现有 catkin/PCL 依赖，按 `oxford_keble04.yaml` 的实际 lidar type、scan、blind、filter、feature 参数初始化 `Preprocess`，调用 `process(msg, out)`，由其分派真实 `xt32_handler`。记录输入字段/点数、参数、是否返回、输出点数及首末 curvature；60,389 只是已有离线估计，差异需解释，不能预设通过。此 fixture 不调用同步/估计循环。

在独立 `output/cross_dataset/oxford_spires/source/ws` 源副本内做最小观测修改并保存实际源码快照、diff、配置、launch 和完整 copy/build 命令及完成时间；沿现有 catkin 工作区构建，冻结实际 launch 可执行文件的绝对路径，编译完成后对**该唯一二进制**记录 `sha256sum`，启动命令必须引用同一文件。记录配置和实际加载值的来源、对官方相机和外参的逐项对照；旧运行的 binary/source 关系保持未知，不追认。此处二进制 SHA-256 是本轮明确完整性要求。

前端保持官方 cam0 原始鱼眼图、官方相机和外参，test 图允许定位。现 `adapter/virtual_camera_node.py` 在发布 raw 和 virtual 之前共同按 stride=2 抽帧，前端实际约 10 Hz 而非官方完整约 20 Hz。第六次方案将 raw 分支移到 stride 判断之前，恢复全部约 20 Hz 原始 cam0 帧供前端；virtual 分支仍 stride=2，约 10 Hz 供 2DGS。记录两路实际计数、原 header 和命令；这是一次固定输入修正，不做参数扫描。官方其他相机 test 名单保留离线审计，不作跨相机 ±1 ms 输入过滤。

## 看门狗与前端运行

在真实回调入口累计 LiDAR、image 次数，并分别记录入口/完成计数，image 另记通过去重和入队数；`Get image` 打印位于 image callback 去重之后、检查首 LiDAR 和入队之前，既非入队也非 sync 消费。另累计 sync 的 LIO 切片成功次数、VIO 取图次数、handleVIO/processFrame 完成次数；主循环在 `spinOnce` 前后、sync 结果、IMU、LIO/VIO 前后设置 stage 与 heartbeat。让独立观察线程/进程按每个已推进的源秒写 `source_clock, wall_monotonic, heartbeat, stage, lidar_enter/done, image_enter/queued, producer/play/adapter counts`，立即 flush；若主线程卡住，观察者仍能写出最后 stage。独立来源采集 `/clock`、bag play 进度、adapter 发布数及订阅连接数，不将 source-clock 不推进误判为前端挂死；另以 wall 上限兜底。起点是实际首个有效 `/clock` 和 record 已连接后实际收到的首条消息，记录两者源时刻及缺口，不能把 record 启动时刻当有效起点。

源时钟距有效起点 15 s 时，LiDAR callback <50 或 image callback <100 是早停**候选**（前端 raw 约 20 Hz，100 是保守下限；virtual 约 10 Hz）；先记录发布进度与连接、冻结当前计数/日志并抓全线程栈。发布和 source clock 持续推进、已有可处理输入且已越过初始化首个空帧时，若回调正常但 sync 取图或处理完成数连续 5 源秒无进展，则标候选并抓栈，以 stage 和覆盖/队列状态分类，不凭计数判死锁。发布/连接不足、主循环阻塞和时钟停滞分别记因；阈值本身不证明死锁。预先检查 `gdb`、符号和 ptrace 能力：当前有 `/usr/bin/gdb`、`ptrace_scope=1`；启动前用自有短命普通子进程做一次实际 attach 测试，无需启动 ROS/回放。若普通 attach 被拒，可在启动时由 gdb 作为父进程运行唯一前端并通过独立 watchdog 请求中断取栈，须先用自有短命子进程验证此路及自动继续/退出；不改变系统 ptrace 策略、不绕过真实权限拒绝。两路均不可用则记录缺栈及拒绝原因，仍可执行已授权运行，依 stage/计数保留证据。抓栈用有时限的 `thread apply all bt`，然后只终止本次私有进程组；日志、PID、命令、退出原因与部分 record 原样保留。完整前端重启即新 attempt，不自动重试。

## 颜色来源与 2DGS 消费接口

真实链：`sync_packages` 将 `img_buffer.front()` 放进 measure；`handleVIO → processFrame` 中 `vio.cpp` 将该图 clone 为 `vio_manager->img_rgb`；`publish_frame_world` 将累计 `pcl_wait_pub` 投影到当前 `new_frame_` 并从该 `img_rgb` 采色，cloud header 却用 `ros::Time::now()`。因此 cloud header 或最近 virtual RGB 无法证明颜色来源，累计几何也不等于颜色的源帧。

在独立前端仅增加观察侧账：让精确 cam0 原始 header 纳秒身份与图像一起经过 `img_buffer/measure/processFrame`，在实际 `publish_frame_world` 着色和发布处记录 `cloud_occurrence_id`、唯一可配对的发布序号、`source_rgb_uid=(cam0, header_ns)`、`source_time`、着色状态和点数；若路径不能保证一对一，标 unknown。消费适配器按此显式关联，不能以最近时间推断。图像身份按官方 cam0 test 清单精确查表，test 和 unknown 禁入训练、bootstrap、点颜色、缓存和 replay；过滤必须先于 `ros_bridge.py` 的队列/缓存及 `PointCloudProvider` 的 recorder、bootstrap 和 extend。测试帧可继续输入前端定位。

推荐本轮最小安全策略：test/unknown 着色来源的整条 cloud 在消费入口拒绝并计数，连几何一并丢弃，明确记录训练输入减少；不将默认灰色或未知颜色作为合法 bootstrap。若 Planner 选择保留几何，则必须实现按合法的**过去 train 图**和对应位姿重着色并追踪来源，未实现前不能放行。`ros_bridge.py` 无 RGB 时默认 0.5 灰色，不能把它当合法颜色来源。CPU 用真实消费者入口及受控消息/侧账验证 train 接受、test 和 unknown 拒绝，覆盖首 cloud bootstrap、后续 extend、图像训练、缓存及 replay，证明拒绝发生在持久化之前；缺失映射/来源一律不可宣称隔离通过。

## 分门及退路

前端门仅要求官方参数/外参实际加载、源码与二进制绑定、活性及取栈方案就绪、源 clock 和 record 有效起点可记账；射线、世界链及消费端隔离不阻止该 CPU 前端。GPU 门另核真实 JPEG→virtual→renderer 的九条解析射线 ≤0.5 px、真实消费拒绝负例、官方 COLMAP 与米制 GT 的 base→IMU→camera→TLS 链及前端世界到 TLS 的独立 scale 1 关系；三帧边缘检查和 GPS ATE 不作为前端门。GPU 任一缺证则不启动训练。

历史退路：曾批准在第六次线程栈明确指向 VIO 缺陷时执行第七次 LIO-only；实际关闭栈未支持该条件，用户现已将第七次改为官方 LIVO，撤回该 active 分支。静态代码中的 `img_en=0` 会发布未着色几何、需要独立 RGB 和合法重着色，保留为历史判断，本轮不运行。

第七次由同一 Coder 在原准备截止 12:36:04 前完成必要准备，不重置截止时间。adapter 真实回调例已通过（5 raw、3 virtual、header 纳秒）；还须通过 Clock/monitor/GDB CPU 例，以及一个 ≤20 s 的私有 clock-only 集成单例：最小 synthetic bag、`rosbag --clock` 与 Clock subscriber，证明真实 `/clock` 推进；不启动 FAST-LIVO、状态估计、地图或 GPU。允许对该单例有证复验一次。缺 clock 证据即停止；通过后才启动唯一第七次官方 LIVO，仍无第八次。前端门与 GPU 门保持分开。当前 Coder 正在定点修复和 clock 验证，第七次尚未启动。
