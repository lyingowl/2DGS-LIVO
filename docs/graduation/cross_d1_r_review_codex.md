# CROSS-D1-R 独立审查：真实失败成立，Rate死锁因果链不成立

审查者：Codex，替代未恢复认证的Gemini/Antigravity，未参与本轮设计/编码，不记为Gemini已审。范围仅当前plan §9、AUDIT-20及用户改批的FE6/FE7和CPU准备产物；不重审已关闭的TB1/R0/前轮D1。

**裁定：REQUEST CHANGES。** FE6/FE7真实失败、host OOM、局部单例可窄引用；“FE7证明sim-time Rate死锁”必须撤回，且有官方ROS实现反证其通用解释。两个新增前端额度均已花完，没有第8次。文书/审计返修可支持失败收口，不能等于系统科学PASS，也不授权新运行。

## 1. P1：/clock有独立内部队列，不能由单线程spinOnce推出时钟死锁

报告`:12,49–57,98`和status.gates仍把“主loop不再spin→/clock不能消费→Rate死锁”当已支持甚至已证明的原因。**Noetic roscpp并非把/clock仅交给用户spinOnce**：官方init.cpp的clockCallback调用Time::setNow（:244–247），/clock订阅明确指定internal callback queue（:382–387），独立internal queue线程以WallDuration驱动该队列（:264–273,393）。这直接否定“主线程是唯一/clock消费路径”的前提。[ROS官方Noetic源码](https://raw.githubusercontent.com/ros/ros_comm/noetic-devel/clients/roscpp/src/libros/init.cpp)。FE6实际关闭栈`:41–49`也出现`ros::internalCallbackQueueThreadFunc()`，不是单凭理论猜测该线程存在。

因此，不只是将“唯一根因”加免责声明：必须撤回该因果链与表格“证明死锁”，改为 **主loop未观察到第二次推进；本地Time::now采样未推进；原因未定位**。Rate依赖ROS时间可以解释时钟停住时的等待，但不能解释时钟为何停住，更不能证明VIO死锁。FE6关闭时Thread1在Rate::sleep（stacks.log:77–84），只能定位抓栈当时等待位置；FE7没有存活期全线程bt，不能把FE6栈移植成FE7已取栈。

FE7 frozen/source_snapshot中的run():548–574确为`ros::Rate(5000)`；stage=3写在sync_packages返回false之后、Rate::sleep之前。独立monitor线程直接读`ros::Time::now()`并原子计数（cross_d1_monitor.h:75–110），因此 **不是仅抄main留下的last_source**，可支持进程仍写监测时本地ROS时间采样停滞。heartbeat=1、sync_calls=1、sync_empty_lidar=1及全部LIO/VIO入口0定位到首次无LiDAR同步后的未推进区间；它们不支持“第一次spinOnce消费了/clock”的断言，初次stage3甚至早于非零clock。

工作树rev3的WallRate/启动guard未构建、未运行，必须与执行过的Rate binary分开。当前源码`:550–553`及fe7_wallrate_fix.patch中“proven…fix/only place /clock callbacks are drained”也是错误事实陈述，应在WIP说明中改为未验证候选（或仅以勘误明确撤回），不得进入验收证据。无需为它追加构建/第8次验证。

## 2. P1：外部clock不是“持续健康、只有C++不消费”，watchdog时间轴须补全

独立读取CSV得到：FE6 monitor **1695行**，ROS时间全0、heartbeat全1、stage全3；watchdog181行。FE7 monitor **1204行**，先0、后1710256665254470438，此后不变，heartbeat全1、stage全3，最后12:26:22。计数入口定义可读：LiDAR在回调门后立即加enter、真实预处理返回才加done、入队才加queued；Getimage在去重后、首LiDAR检查/入队前，不等于排队/处理完成。此次这些计数全0，不存在“已运行VIO但挂在内部”的正证据。

**决定性时间细节**：FE7 watchdog164行中，外部source_sec在12:24:32首次1710256665.254470后，一直保持同值，直到 **12:26:50才跳到1710256803.357533（advance=138.103s）**，随后12:26:51/52到139.042/139.723s。其记录首次advance≥15恰是12:26:50，而非早先已经观测到15s却迟迟不执行。因此监测没有兑现“及时存活取栈”，但不能把迟到全部解释成取栈代码延迟：**被它消费/观测的外部clock本身长期无推进，随后跳变**。发布端、连接/传输、观察进程之间哪层失去推进，现有记录未区分。

clock_probe.json只有callback总数81、首末时刻/墙钟和get_time摘要，没有完整81条时间序列。它证明首末累计覆盖约139.723源秒，不证明140s期间持续健康或C++是唯一未消费的进程。报告`:44,52–57`应区分累计推进与连续推进；“clock未建立”应限缩到“至少取得过非零首clock”，不能据两个synthetic小例排除真实运行的clock供给/消费异常。

watchdog冻结代码`:99–112`的`clock_pubs`试图把`rostopic info`的Publishers标题直接转成整数，实测全为 **−1**；它未取得发布者数量，不能把−1当无发布者。graph查询在主循环中同步运行并各有5s timeout，采样并非注释所谓“每个推进源秒一行”。`:114–142`取栈时把candidate_utc写入局部summary，却未更新state；退出`:212–217`又用state中的None覆盖，故watchdog.json的null是记录缺陷，实际12:26:50须从stacks.log/CSV恢复，写勘误而不篡改原记录。

现存kernel_oom记录与stacks.log支持先OOM/SIGKILL、后取栈请求，gdb父PID667508与inferior667510必须分开。无候选时刻存活栈、无有效前端状态，T_valid不能填140s或推导完成水位139.5s；140s只是请求源窗，1392 RGB不是有效LIO覆盖。

## 3. 输入、真实单例与坐标/隔离：局部成功不替代整机

FE6 frozen adapter及adapter.log证明`rospy.Time.toNSec()`在发布前抛AttributeError；received2784、raw/virtual0，与181.669s、派生0、odom/cloud/state0一致。这个bug足以解释RGB支路全零，**不能单独解释LiDAR/IMU回调也全0及C++本地clock0**。修为to_nsec后真实callback小例5→raw5/virtual3及纳秒header通过；FE7实测received/raw2784、virtual1392、decode_fail0，支持adapter发布支路修复，不代表frontend收到/处理了2784张图。

FE7 170.599s、286840225B派生bag只含/rgb_img1392，odom/cloud/state均0；source header首末跨度约139.948s，数量可描述为约19.9/9.9Hz的源图通道发布，不是前端吞吐/同步率/全流程FPS。第7 frozen config为img_en=1、官方鱼眼/IMU/LiDAR配置，purpose为用户改批official LIVO，不应假装满足旧VIO→LIO-only触发，也不能用当前工作树改成其它模式解释它。

真实C++单scan fixture调用Preprocess路径返回，61802→60389、curvature 0…100.361ms、wall .00399388s，可引用为 **该输入与参数的预处理返回**；不证明同步、IMU传播、状态估计或全前端成功。当前无真实state，base/IMU/camera、COLMAP参考及frontend世界→TLS的真实链未测；9解析射线/renderer约定未验收。此前已交相机资产和纯数学fixture不替代本轮门。

颜色UID从实际图header沿img_uid_buffer/MeasureGroup到handleVIO及发布sidecar的代码路径可见；两次cloud ledger均仅header，**无真实着色/发布发生项**，不能称provenance已经闭合。消费端test/unknown整cloud拒绝、bootstrap/extend/缓存/replay负例仍NOT_IMPLEMENTED/UNVERIFIED；前端允许test定位不是允许test RGB学习。不开GPU是正确停止，不因失败报告需要“完成”而标PASS。

## 4. P1/P2：OOM数值、时钟单例与协议/冻结账

内核明确global host OOM选中inferior667510：anon-rss **11919792 KiB =11.36759949GiB**，total-vm **12582404 KiB=11.99951553GiB=12.884381696十进制GB**。报告`:12`“total-vm12.58GB”把kB当十进制误换，需改；保留内核原kB文本并标Linux此字段按KiB换算。虚拟地址总量不是RSS，也不是GPU显存。本轮没有CUDA OOM证据，不据此判6GB GPU可行/不可行。

2784张完整1440×1080×3 RGB裸payload的算术为12.09697723GiB；**2784是adapter整次发布总数，不是OOM时测得订阅队列深度**，还有node死后继续发布的帧。订阅队列配置200000和内存占用支持积压假设，却没有队列占用/分配剖析证明所有内存由这2784张导致。报告`:12,54`及fe7_closeout_evidence.root_cause应改为“内核host OOM已证，具体分配构成及因果路径未测”，不把合理量级解释写成实测占用。

两个clock-only单例确实只用synthetic Header、真实rosbag --clock及rospy Clock观察，无FASTLIVO/地图，故不算第8前端。两次play wall5.208/5.008s，status起末各约13s，符合单例≤20wall；**198/196是callback累计计数，samples数组各只保存首10条**（clock_only_test.py:62–74）。首末与get_time支持这两个小环境中的累计推进，不证明无丢clock、全序列完整或C++ runtime路径通过；不要称198/196条完整逐条样本均已落盘。

原R-3只允许一次clock小例，**有证修正才可一次复验**。第一次已通过，第二次只是加-u2与record、无发现错误或修复，报告`:72`已承认这一点。因此应明确记 **一次普通额外复验/条件未满足的协议偏差**，不能按“都通过/仍≤20s”豁免，也不能硬改名为有证修复。两次真实调用都入账，不追加试验追认。FE6真实adapter/parser错误所做的CPU修复例与此第二次clock调用是不同对象，不能借前者给后者补触发证据。

FE6/FE7 ledger保留前置start及end，分别181.669/170.599s≤210；本轮2个新增前端未超用户改批的总7上限，**7个额度耗尽**，旧5次越门FAIL继续保留。第7改批发生在12:17授权后、12:24:15启动，img_en=1与frozen目的/配置相符；不能把旧LIO-only条件未触发变成本轮未经允许的第7。

冻结强度需分开：build日志、二进制路径/已记录SHA、FE6关闭bt源码行及FE7 frozen/source_snapshot中的Rate实现支持执行候选身份；只读消费已有binary完整性值，不重算。**archive不是构建前完成的证据**：source_snapshot.tar.gz mtime12:02:29，binary/build日志mtime11:59:41，build_completed_utc记12:02:28，均晚于实际link结果；protocol的“taken before build”不成立。可以保留“构建后、FE6启动前归档”及缺乏严格pre-build冻结的限制，不追认早于构建。FE7复用同binary、另冻adapter/watchdog/config；rev3补丁12:29以后才出现、未构建，不能与6/7候选混合。

报告`:88–90,99`“未给fixture/普通文件新增hash/仅最终hash”与protocol及protocol_rev1_erratum已记录的fixture binary、source snapshot额外SHA矛盾；status.r0.binary_binding.extra_hash_note已有更准确披露。应保留immutable原protocol、用显式勘误区分唯一授权binary完整性与已发生的额外普通hash，删除当前文书的绝对否认；不重新hash。`fe7_closeout_evidence.root_cause`、ledger最后一行`failed_oom_rate_deadlock`及status.gates/clock_only.note等残留确定性归因都须一起勘误，不能只修报告末段。

CPU准备11:51:04起、原截止12:36:04未重置；现存12:32:56 artifacts_manifest仍在45min内。报告“精确收口12:32:00”应注明状态记录时间、后有12:32:56保存产物，不当所有动作结束的精确事实。45min不能通过status初写11:54:30重新起算。Oxford输出12.8GiB/free7.8GiB为估计且无历史测量来源，不能据此证明全过程≤14/≥4；如需当前盘点可一次CPU读取并带时点，仅证明当前，不回填历史峰值。本审查不为 reassurance 再做du。

## 必须返修与受限引用

P1：撤回Rate死锁充分因果链及所有已证明残句，加入官方internal clock queue反证；补全外部watchdog时间轴、区分累计clock与连续健康、标无运行时bt/无有效LIO水位；量级估算与OOM实际分配分开；普通第二clock复验按真实条件偏差入账。P2：修total-vm单位、samples保存范围、publisher计数字段无效与candidate_utc覆盖缺陷、额外hash否认/构建前冻结/收口与资源时点；明确rev3是未验证WIP。采用勘误保持原attempt/日志，不改历史数据、门或科学参数，不要求新单例/回放/构建/GPU。

可引用：两次真实前端失败且无odom/cloud/state；FE6有明确adapter API bug、FE7发布支路修好但前端监测不推进并遭host OOM；单scan返回60389；两个小clock环境均有累计推进。不可引用：官方VIO已定位死锁、WallRate已修复、真实RGB/颜色隔离或几何坐标已通过、本方法NVS/TLS/FPS/跨数据集效果。

失败报告本身可独审并在字段返修后受限结案；剩余物理根因、消费隔离、相机/世界门与全部本方法学习/评测责任不因文书结案关闭。主Planner负责入账，任何新第8次或GPU均不在本审查授权内。本审查未运行候选、ROS/回放/GPU/下载或hash；仅从现存CSV/JSON与小标量计算读取的证据在 `docs/graduation/cross_d1_r_review_evidence/cpu_readback.json`。

## 定点关闭：文书/字段返修已接受，失败与科学限制保留

消费 `cross_d1_r_repair_response.md`、修订报告/status/显式勘误、FE7派生closeout说明、ledger追加项与WIP注释后，**本次P1/P2文书及字段返修已关闭，无剩余返修项**。这是失败报告的受限收口，不是前端/后端系统科学PASS；原独审REQUEST CHANGES保留为历史裁定。

现行结论已撤回“spinOnce是唯一/clock路径→Rate死锁”的错误因果链，并加入Noetic内部队列反证。main/monitor采样、外部watchdog停值后12:26:50跳变、probe仅81累计摘要、FE7无存活期bt各自解释，未再把外部时钟写成全程健康。host OOM与内存分配未知分开，KiB/GiB/十进制GB换算已修；2784帧裸payload仅作量级算术，不作OOM队列占用测量。198/196累计回调及仅首10样本分列，第二次clock调用明确记普通额外复验/条件偏差，未用adapter修复补触发。

冻结/hash/时点已以勘误限缩：source archive是构建后、FE6前归档；旧protocol不可变原文与当前status.freeze_erratum分开；fixture/source snapshot额外hash如实登记，不否认、不复算。12:32状态/12:32:56产物/后续文书阶段分列，当前一次磁盘盘点不冒充历史峰值。原ledger确定性`failed_oom_rate_deadlock`行保留，后追加result_erratum撤回，不抹真实start/end。

首轮定点发现的两处漏项现已消费：status.fix_rev3_ready_not_run.change已写未构建/未验证候选、不能解释clock停滞或定位失败层，built/run/validated均false；ledger保留原12:37手写标签并追加 `time_erratum`，新event_utc=12:59:31为运行时记录，旧标签未证、原精确append时刻unknown、12:50:37文件mtime仅证据边界，且返修不归入45min实验准备窗口。WIP源码/patch不冒充FE6/FE7冻结binary或已验证修复。

本次未重复已有效CSV算术、单scan/Clock/adapter/GDB测试，也未执行ROS、回放、构建、GPU、下载、hash或重复du。前述数值证据继续适用。**FE6/FE7均FAIL，7个前端额度耗尽，无第8次；失败层/物理根因仍未知，执行级test/unknown消费隔离、真实相机/世界坐标门仍未完成，无本方法checkpoint/NVS/TLS表面/FPS。** Planner可按此范围登记受限结案，不能把WallRate视为默认已定位修复或由本次审查取得任何新执行权限。
