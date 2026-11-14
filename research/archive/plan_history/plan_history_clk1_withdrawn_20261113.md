# CLK-1撤回归档（2026-11-13 UTC）

用户已新增Oxford专用launch/config，改为先架构核验与必要适配，再同一次正常数据派生接原科学实验；旧CLK-1未执行，以下为撤回前§10全文，不再作为当前前置或执行许可。历史7次失败与独审结论保留。

## 10. CLK-1：多端时钟与监督器定位（待用户批准，未派发）

**一次条件式审批**：CPU准备C-0～C-2合计≤45min；一次真实player短段过门后可直通唯一额外第8次及原未耗GPU，不再逐级审批。当前无新执行许可；源问题未区分且clock门未过即CPU停，不自动CLK-2/扫参。Architect Terra给现功能域最小接口，不新平台；Coder拟按顺位用付费DeepSeek，派发时核provider可用、不读密钥、不预称就绪。Doc/独审分工不变。

### C-0 源索引与时间基准（CPU）

- **目标/输入/方法**：区分clock供给/运输/观测，使用原bag、当前Noetic/CPP环境；只读首10源秒索引及少量header_ns，列各topic record-time间隔/重复/回跳/长gap，分清record/header/runtime monotonic。不解码全9GB、不把伪frequency作频率，不改bag/GT/在线位姿。
- **预期/判据/输出/停**：得到可复核的源时序表和缺证字段，不能由IMU burst推断整bag塌缩（既有首6帧camera/LiDAR已跨约.5s）。输出`output/clock_diagnostics/`索引/协议；缺调度说明标“需要调研”，不造clock绕过。C-0～2总45min到期交已证部分/真阻断。

### C-1 同一次原player多端观测（非SLAM）

- **目标/输入/方法**：原bag固定首10源秒、rate1、原topics/use_sim_time，总wall≤30秒（含私有master/多观察器启动及清理）；不启动FASTLIVO/预处理/同步/状态估计/地图/GPU。仅Clock/源header轻量旁路、有界接收，无完整RGB/PCD记录；诊断接收queue=1，不改官方FE输入。协议/源码/配置/命令在开始前冻结。旧2源秒例总体约13s，故本轮含启动/清理改30s，仍计CPU45min，不追改旧20s单例预算。
- **唯一对照**：同一次player挂被动Python Clock逐条monotonic+clock_ns；同编译/ROS库最小C++ `Rate(5000)`＋独立墙钟线程记Time::now/heartbeat；同一CPP binary另以既有gdb父wrapper运行、独立node名，仅诊断干预不同。保留短段所有实际接收Clock事件/条数/丢失口径，不仅首末/首10，不要求100Hz零丢包。
- **预期/判据**：sourceheader/producer已推进时Clock>0.5wall秒未更新为候选，末值距source末值>.1s列异常，source末值按C-0统一record-time基准的实际最后选中消息定义，不混header或请求末端；均为工程初值非物理界。时间线区分共享player/接收停、Python动CPP停、GDB特有停或全正常；全正常只证小程序链，不称整机修复，应用路径留第8存活栈。版本rosbag调度/传输不明标需要调研。
- **输出/停止**：完整clock/heartbeat时间线、环境/实际条数/间隔/丢失与判断写同目录。只在已定位且修正后允许一次有证复测，无普通重复；不先手写Clock publisher，也不另做大图内存小例。clock问题仍未区分/门未过则停CPU报告。

### C-2 监督器定点修复（同CPU预算）

- **目标/方法**：不再等源clock推进才检测失活。关键路径独立monotonic100ms轮询＋既有计数/被动Clock；同步graph CLI移出，可选后台查询有界超时，解析无效记unknown，不能把−1当无发布者。真实输入后5wall秒无主处理进展或clock启动迟滞5wall秒，立即durable候选，不被null覆盖。
- **验证/预期**：已有fake计数/停clock输入＋自有sleep子进程只测一次，核触发→先向自有存活目标抓栈≤2s→停发布/本组的实际上限；不等待source时钟，不操作他人进程。诊断组RSS初值1GiB保护、host MemAvailable≤1GiB即停本组；用受支持cgroup或本组PID观测，不改系统策略，不因无硬隔离权限阻Clock小例，不分配12GB模拟OOM。
- **输出/停止**：同目录留计数/时距/阈值来源/有效期/抓栈与清理结果。微程序payload/queue有界；权限拒绝不绕过，未取得存活诊断能力则不得声称监督器门过，也不开第8。

### C-3 条件第8次与原NVS/TLS/FPS主线

- **目标/条件/唯一改动**：整份§10获用户批准且Clock链/监督器实证过，才额外唯一第8次，官方LIVO、raw20/virtual10及原源窗source140s/wall≤210s，独立ledger/版本；默认恢复执行过的FE7冻结源码，不偷带rev3 WallRate。等候/调度改动须CPU证据、单列唯一改动及回归，不默认已修复。
- **验证/停止**：5wall无进展时取internal queue/主线程/连接存活栈，不等OOM；得有效状态或可定位存活证据为本次收益，失败即停、无第9。完整前端执行均计第8，不能藏unit/offline/diag。保留源/配置/最终binary绑定、构建时序/新命令冻结、实际输入/record起点和尝试账；只对明确完整性binary校验，不重复普通hash。原失败不追认。
- **GPU条件/预算**：有效流成功后，消费者对真实UID的test/unknown整cloud拒绝及bootstrap/extend/cache/replay负例、9射线≤.5px、真实世界→TLS/训练参考链闭合，才1训练source140/ready160/hard170＋1独立评测≤180，最多2CUDA阶段累计≤350s；单阶段触CUDA后失败不重跑，无新GPU臂。不用GT/COLMAP pose替在线，不换fork/数据、不扫SH/normal/exposure。
- **预期/输出/验收**：完整[NVS in23/out105、TLS表面/FPS原合同](plan_history_cross_d1_cpu_close_20261112.md)不缩；TB1-static（动态ROI关、源滤OFF，S1/其它优化准入SH回放不变），新增≤14GiB/free≥4GiB。标实际T_valid及完成水位T_valid−.5s、颜色有效域/阶段计时；原方法资源OOM/超时规则保留。产物为`output/clock_diagnostics/`、Oxford增量attempt/eval及本轮报告；一次独审后猜想整合下轮待审。缺GPU门交明确未完成，不以clock或接入通过抵质量/定位/动态命题。

**边界/失败模式**：record与header非同基准、连接背压/共享接收延迟、gdb干预、正常初始化等待与真停滞、资源保护提前中止均需分列；现无状态/地图，原VIO与GS质量未被检验。原目标、heldout及表面评测责任保留。
