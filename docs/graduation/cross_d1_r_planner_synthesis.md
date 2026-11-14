# CROSS-D1-R：Planner取舍与CLK-1待审依据

状态：2026-11-12 UTC。主Planner科学决定由临时Codex Doc Editor录入；未执行新实验。Codex独审REQUEST CHANGES后的[返修](cross_d1_r_repair_response.md)已由原Reviewer[定点关闭](cross_d1_r_review_codex.md#定点关闭文书字段返修已接受失败与科学限制保留)，无剩余文书/字段返修；失败报告受限收口，不是科学PASS，也不授权新执行。

## 有效输入与实际身份

[报告](cross_d1_r_report.md)、[独审](cross_d1_r_review_codex.md)与[独立Codex备选](cross_d1_r_hypotheses_codex.md)为本轮输入。实际Coder是Go DeepSeek，Reviewer是Codex替代认证未恢复的Gemini。Sonnet新job `d-a67a1c7d` 120s超时/exit143无稿；Gemini认证未恢复。主Planner与独立Codex形成当前取舍，不声称三模型均完成。

## 观测修正了什么

FE6 181.669s全零，有adapter Time API错误；FE7 170.599s发布raw2784/virtual1392、派生仅1392 RGB，无odom/cloud/state。七次前端额度耗尽，没有本方法地图或NVS/TLS/FPS，不能从接入失败推断VIO或GS质量差。

Noetic `/clock`通过独立internal callback queue/thread消费，见[官方实现](https://raw.githubusercontent.com/ros/ros_comm/noetic-devel/clients/roscpp/src/libros/init.cpp)。撤回“主线程不spin，所以clock必停”及“FE7证明Rate死锁”；FE6关闭栈只定位抓栈当时的Rate等待。rev3 WallRate/guard未构建运行，不默认采纳。

外部watchdog也由12:24:32首值停至12:26:50，随后跳138.103源秒。probe81只有累计首末，不能证明持续供给或只有C++失效。共享供给、传输、观察进程与C++特有路径仍需区分。

kernel host OOM的anon11919792KiB=11.36759949GiB已证，非CUDA。2784张raw全程payload约12.09698GiB非队列深度/分配实测。慢graph查询、candidate覆盖和OOM后取栈缺陷保留；第二clock普通复验不满足有证修正条件，记协议偏差。构建后FE6前archive不追认为构建前冻结，额外普通hash已发生不重做，当前资源盘点不回填峰值。

## 采用的假设与验证次序

H1采用：先区分真实player的clock供给/运输/观测。已有两次synthetic rosbag累计推进正例，优先一次原player真实首10s多端时间线，不再先手写Clock publisher复测基础路径。既有bag_probe首6帧camera/LiDAR记录已跨约.5s，IMU burst或伪频率不能推出整个bag录制时刻塌缩；查索引/对应header事实。

H2采用：同编译/ROS库最小C++ Rate路径与Python同场观测，并加同binary的gdb-wrapper节点，区分CPP局部路径及诊断干预。共同短段全部正常仅排除小程序路径故障，应用特有问题仍需要条件第8次的存活期internal queue/主线程/连接栈。官方rosbag调度/传输实现不明处标“需要调研”。

H3保留为待证：资源压力及诊断干预可能形成反馈。拒绝把raw队列分配写成已证，也不另做16张fullimage内存小例；它只能证这种队列可积压，不能定位初始clock停滞。关键监督器改用monotonic、去同步graph查询、先抓自有存活目标栈再停止，不能等source clock跳变或主机OOM。

## 不采用的路线与条件合同

不盲改WallRate、换fork、扫offset/IMU/曝光/SH/normal或再长跑。下一轮[plan §10 CLK-1](../../plan.md#10-clk-1多端时钟与监督器定位待用户批准未派发)待用户一次条件式批准：CPU总45min，真实prefix一次≤10源秒/总30wall（含私有master、多观察器启动及清理），仅有证修正可复测一次；Clock链/监督器门过才额外唯一第8次，失败无第9。CPU门失败就报告，不另加CPU独审后二次审批。已测2源秒单例总体约13s，故新10s不能可靠承诺总20s；新30s仍计CPU45min，不改旧20s历史。末值差>.1s以C-0统一record-time基准的实际最后选中消息为source末值，不混header或请求末端。

原未消耗GPU须有有效流和真实消费隔离/9射线/世界→TLS/训练参考链才可使用：1train140/160/170＋1eval≤180，2CUDA阶段共≤350。NVS双集合/TLS表面/FPS完整任务不缩，不以clock通过抵质量研究。无新执行已派发，付费DeepSeek仅为拟选Coder，provider可用性待派发时核。
