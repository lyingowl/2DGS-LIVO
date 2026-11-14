# CROSS-D1-R 独立猜想：先分开 clock 供给、观测与 C++ 进程

实际顾问为 Codex，非 Gemini；Antigravity 认证未恢复。本稿依据 plan §9、R 报告、最新 `cross_d1_r_review_codex.md` 及 FE7 frozen 的 watchdog/clock_probe/runner/gdb wrapper、少量既存日志，不读其它假说。独审优先于报告旧归因。以下全部是待审建议，未执行新诊断。

Noetic 的 `/clock` 使用独立 internal callback queue 和 WallDuration 驱动线程，FE6 栈也出现该线程。因此“主线程不 spinOnce，clock 就必然不消费”的通用解释已被反证。Rate 在源时钟停滞时可能等待，只解释等待位置；WallRate 尚未验证，不应先当修复。FE7 仅证明主循环第二次推进未被观察到、进程内采样时间停首值及最终 host OOM；无存活期全线程栈，不能命名为 VIO 死锁。

## H1：真实运行的 clock 发布/传输节奏异常，C++ 停滞是其下游

支持：外部 watchdog 也从 12:24:32 到 12:26:50 停在首个非零 clock，随后跳约 138 源秒；这与“只有 C++ 不消费”冲突。clock_probe 81 条仅有首末累计，没有中间时间序列，无法证明持续供给。反例：若发布端一直按墙钟发出 clock，而两个观察器都未实时收到，问题就在传输/观察层，不能归给源调度。

需要调研的是实际 Noetic rosbag player 的 clock 定时与消息发布调度、连接/背压行为，以及 frozen 启动环境；不能从 adapter 的 2784 次 publish 推出 clock 发送时序。先只读对应版本源码和既存 play/进程日志；缺发送侧时点就明确缺证，不靠 stdout 进度补造逐条记录。

最小获批实验的首段建议为同环境的无 bag 微程序：独立发布器用 monotonic/墙钟每 10 ms 发一个 clock，运行 5 s，预期约 500 条；每次发前后写单调时点及 clock 值。独立 Python 观察器逐条落接收单调时点，C++ 程序按 H2 观察；不启动 FASTLIVO。publisher 调用返回仅证明调用完成，不能当上网线证明。初始工程门为首 clock 后任一观察器最大接收间隔≤0.5 s、末值距源末值≤0.1 s，记录实际条数，不要求无丢包。门失败且发送侧同步停顿→调查发送调度；发送连续但两观察器停→调查共享连接/传输/观测。通过只排除该小环境的基础路径故障，不能排除真实 bag 特有行为。

只有首段通过，才值得另行批准一次现有极小 synthetic bag 的真实 `rosbag play --clock` 对照（相同 env、`-r 1 -u 2`，无真实场景载荷，wall≤15 s），同样保存完整 clock 时间线。该对照失败可把调查收敛到 player/启动链；通过仍不证明原 140 s bag clock 健康，不追加长 bag 验证。

## H2：C++ 运行环境或内部 clock 路径受阻，与 Python/外部观察不同

支持：FE7 C++ 独立 monitor 在写盘期间反复读 Time::now，仍停首值；heartbeat=1、stage=3、回调入口全0；尚无同环境 C++ clock 完整小复现。反例：外部 watchdog 同样停首值，所以进程局部机制不能单独解释全部现象，可能还存在共同上游原因。Python 198/196 小例也不能替代 roscpp 路径。

与 H1 共用一次实验，不另开完整矩阵。C++ 微程序只链接现环境 roscpp，保留 `ros::Rate(5000)` 主循环及与 FE7 相同的初始化/use_sim_time 配置，不含预处理、同步、IMU、状态估计或地图；独立 std::thread 每 100 ms 用墙钟记录 Time::now、主循环 heartbeat 与线程存活。不要改 WallRate。首 clock 前 Rate 等待属预期；首 clock 后按 H1 门持续推进且 heartbeat继续增长，才说明这个最小 roscpp 调度路径通过。

发送和 Python 连续而 C++ 时间停→在存活期取所有线程栈，优先看 internal queue thread/连接/锁，再查精确版本实现和实际进程环境。C++ 时间连续而 main heartbeat停→调查主线程 Rate/锁等待位置。两者皆停则先回 H1。若均正常，只否定“最小 roscpp＋Rate 必然停滞”，下一步需要核 FE frozen 加入了何种进程级干预，不能因此认定 FASTLIVO 正常或改用 WallRate。

## H3：输入积压与资源压力/诊断干预形成反馈，掩盖最初停滞

支持：内核杀 pid667510，anon-rss 11.37 GiB；图像订阅深度200000、回调入口0，使积压值得怀疑。gdb wrapper 从启动即介入，watchdog 主循环每次同步运行两个 graph CLI（各 timeout5 s），这些都可能改变采样/调度。反例：FE6 没有 raw 图仍出现 clock0/heartbeat1，故 raw 积压不能独自解释两次最初停滞；FE7 monitor 最后仍写盘也不支持笼统“所有线程完全冻结”。未测队列占用、分配构成，2784 是全程发布总数，不能当 OOM 时队列深度。

仅在 H1/H2 无载荷通过且确需区分时，才申请一个有界队列小例：无 FASTLIVO，synthetic Image 固定1440×1080×3、20Hz、恰16张（裸 payload总计约71.2MiB），不重放真bag；订阅深度保持200000但暂停用户队列消费，观测实际发送/接收和 RSS/PSS，随后恢复消费并检查保留量/内存变化。必须用匹配 Noetic 版本的入队/出队计数或等价可观测性；仅 RSS 增长不能证明队列深度。支持标准为实测待消费量增加并与内存增长同序，恢复消费后有相应释放/复用；没有队列证据则只报告内存现象，不能给 FE7 分配定因。

该小例只辨别“这种链可否形成积压”，不复现 FE7。不要同时开 record、全尺寸 remap、graph CLI、gdb 做大负载扫参。若 H1/H2 的最小程序停滞，才对该失败条件做一次有理由的诊断干预对照（保持程序/输入不变，仅加原 gdb wrapper）；若 wrapper 改变行为，记录干预效应，别归咎算法。graph 查询应移出关键 watchdog 路径，候选触发使用独立墙钟及直接 PID，不等源时间推进。

## 推荐的下一步与安全边界

最有区分力的一步是申请 H1/H2 共用的约5秒多端 clock 时间线：同一单调时间轴同时看发布调用、Python 接收、C++ Time::now 和 main heartbeat，保留 Rate。该步不需要图像，更不需要第8次前端；它先决定该查 source、共享观测还是 C++ 局部路径。CPU 编译/执行新程序和任何私有ROS都须用户批准，本稿没有启动；可申请 CPU 准备总≤10min、首段启动至清理 wall≤20s，后续对照单独说明条件与预算，不自动复验。

监督器必须不依赖 ROS 时间，首有效 clock 后墙钟2s无进展就落候选，先抓存活栈，取栈最多2s，失败立即记录并停本次私有进程；不因缺栈继续灌数据。授权执行前核可用主机RAM，对新诊断进程组设置受支持的1GiB内存上限/独立资源域，队列小例输入仍硬限16张；资源隔离若不可用就不上图像载荷，仅做 clock 小例。资源阈值触发立刻先停发布、留现存证据并清理本次进程，不等待主机 OOM。gdb parent 与 inferior PID分别记录；取栈引起的停止不能混入原始故障时间线。

七次前端额度已用尽，任何第8次仍须新批准。现无 state/map，本方法 NVS/TLS/FPS未测；局部小例通过不关闭真实相机/世界链和 GS 消费端 test/unknown 隔离门，也不据当前失败评判算法质量。
