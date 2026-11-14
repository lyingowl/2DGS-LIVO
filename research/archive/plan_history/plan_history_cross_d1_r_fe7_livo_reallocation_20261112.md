# 第7次预算改批：LIO-only退路→官方LIVO修复验证（2026-11-12 UTC）

改批时序：用户先授权“第6次证据定位VIO缺陷后才第7次img_en0”；第6次已于12:03:06–12:06:07 UTC实际运行181.669s、零输出，adapter API/clock/monitor未闭合，未观察到VIO路径，旧退路门未触发。随后用户明确将现有第7预算重新分配为修复后官方LIVO一次：总次数仍≤7、源140s/wall≤210s、GPU不增，不再另跑LIO-only。主Planner消费真实CPU callback/Clock/monitor/GDB小例及新rev冻结证据后才明确派第7；原CPU准备截止12:36:04 UTC不重置。这里记录批准顺序，不凭文书生成时间捏造用户消息精确时刻。

下列原完整§9逐字保留；其中“第6未开始”和条件img_en0是此前派发/授权快照，不是当前运行状态或第7现行用途。原第6FAIL和更早五次停止门FAIL均不得回填为未启动/已通过。

## 9. CROSS-D1-R：主循环定位与消费隔离（AUDIT-20，用户已授权执行）

**状态/范围**：用户已批准本节修订后执行及有证据门控的第7次LIO-only退路，不再等第6/第7审批。Architect Terra已交[恢复接口](../../../docs/arch/cross_d1_recovery_interface.md)，主Planner已消费；唯一Go Coder已派CPU准备，FE6/FE7/GPU未开。runtime `output/cross_dataset/oxford_spires/recovery/status.json` 正在建立，未生成不视为已生成；Gemini auth未恢复，本文由Codex实际代写，不称服务恢复。

一次授权覆盖CPU准备→第6次→仅条件成立的第7次→选唯一成功数据源进入原未消耗GPU。旧5次停止门FAIL、每次源码缺冻结事实保留；不重置旧3次额度、无第8次、不增GPU臂。原官方NVS双split/TLS表面/FPS全部沿[完整§8](plan_history_cross_d1_cpu_close_20261112.md)，14GiB新增/4GiB余量不变，不换dataset/上游fork、不扫SH/normal/exposure、不用GT/COLMAP pose替在线状态。

### AUDIT-20四项回应

| 必答 | 采纳/边界 |
|---|---|
| 主线程停止/取栈 | 采纳主循环停止推进/阻塞定位优先。2LiDAR/3Getimage/3No point是截断/版本与缓冲未全核的日志证据，不是真累计或已证挂死；以真实计数/stage/栈区分供给、同步与主loop。旧持续空切片H1/H2降后备。 |
| 前端输入/隔离 | 采纳官方原鱼眼/外参且不默认剔test；当前raw/virtual共同stride2已核，本轮raw固定恢复约20Hz，virtual仍stride2约10Hz。真正test RGB/颜色/缓存/回放隔离放GS消费端，不从cloud header或最近图猜颜色。 |
| 拆门 | 采纳FE门只看实际官方参数/外参、真实单scan返回/输出、源/二进制绑定与存活取栈；9解析射线/消费拒绝/实际世界链留GPU前。删3帧边缘硬门与±1ms跨相机任务。 |
| 第7退路 | 采纳独立≤210s的条件LIO-only，须第6栈/等价明确路径定位VIO缺陷且LIO-only CPU输入输出检查过；不无条件换上游fork。第6成功不跑第7，证据不足不触发。 |

### R-0 CPU准备：主loop、真实预处理与版本（与R-1合计≤45min）

- **目标/输入**：现功能域最小正交落点及[接口](../../../docs/arch/cross_d1_recovery_interface.md)，既存第一scan；最多原bag首2源秒header/点时间，约20scan/40图/800IMU，按实际metadata核，不用bag_probe的76260伪频率。固定offset0/原IMU/LiDAR参数，不猜根因、不盲调阈值。
- **方法/唯一改动**：真实调用 `Preprocess::process/xt32_handler` 单scan，记录是否返回、raw/filter输出数及点时，60,389只是旧离线预计；核主循环/sync/handleLIO的while退出条件。预置每源秒LiDAR/image回调入口/完成、Getimage、image入队、sync/处理完成各自计数及loop heartbeat/stage/lastsource。Getimage在去重后、首LiDAR检查/入队前，不等于入队或sync计数；不用截断CDBG行替累计。只修已证缺陷，持续WAIT/空交接作为后备。
- **FE前验收/产物**：官方相机/外参/IMU/LiDAR实际加载值、原图raw约20Hz/virtual stride2、真实单scan返回/输出、构建对应、外部存活/取栈路由可核。新不可变源码/patch/配置/launch快照＋构建命令/完成UTC日志，绑定实际最终执行二进制路径及其**SHA-256**；本轮明确的binary完整性要求，仅该二进制，不给普通源码/输入批量hash，不追认旧冻结。
- **停止/边界**：R-0/R-1准备合计≤45min，未完成交已证部分/真阻断，不叠审批层，也不要求先唯一找到根因。固定小函数必要内部状态更新可做；整段同步＋状态估计循环无论headless/offline/unit都计前端次数，不能藏进CPU准备；不新ROS诊断回放。

### R-1 CPU准备与GPU前门：相机及真实颜色消费隔离

- **目标/输入**：FE保持官方原图/外参，允许test定位≠允许test RGB学习。单cam0真实header纳秒identity对官方test名单，全部相机名单作离线审计；删除跨相机±1ms匹配任务。raw分支移到stride判断前，virtual仍stride2；保留实际计数与header，不给已是官方20Hz的链额外改频。
- **颜色唯一改动/验证**：在真实 `publish_frame_world` 着色侧账，将 `source_rgb_uid` 随图追到cloud唯一发布发生项；不能靠cloud发布时间/最近virtual RGB配色。采用最小策略：GS最早消费入口（队列/缓存/bootstrap/extend前）拒绝test/unknown着色来源整条彩色cloud，spy/负例覆盖图像训练、首cloud/bootstrap、后续extend、缓存/replay；记拒绝来源、cloud/所弃点数与几何输入变化，不能未明来源直接放行。
- **GPU前相机/世界门**：原JPEG→virtual→renderer的9解析射线中心/边/角≤.5px，合法像素有效域与动态ROI分开；真实消费者拒绝例成立。官方COLMAP训练参考及米制base→IMU→camera链核方向，实际frontend世界→TLS scale1关系取得真实state后才核；不让这些与FE无关任务阻第6次，不设3帧边缘门。不用test拟K/颜色或未来BA pose送在线学习。
- **产物/停止**：增量calibration/input/阶段protocol、真实UID/拒绝账与未闭合字段；相机/颜色/坐标缺官方说明标需要调研。GPU任一门缺证不开训练；FE门已过可先按R-2取state，不因消费隔离尚未实现停FE。未着色几何可选已到达过去非test图＋对应真实state合规重着色，但未实现不得以默认灰色或unknown替代。

### R-2 第6次：带独立存活监测的有限前端验证

- **目标/输入/预算**：R-0的FE前门过即本轮第6次，源140s/wall≤210s，私有master无RViz，官方原图/参数和原odom/TF＋源状态旁路保留；独立attempt，启动前冻结binary绑定、源码/配置/命令/窗。GPU门不前置阻FE。不重置旧3次启动额度，无额外diag。
- **方法/早停候选**：外部monitor独立于卡住的主spinOnce，按源秒落真实callback/loop heartbeat/stage/lastsource、publisher/订阅/clock进度。源15s时累计LiDAR callback<50 **或** Getimage<100触发早停取栈候选。另以无进展5源秒为工程初值：publisher/clock推进且已有可处理输入，即使callback正常而sync/处理完成停滞也抓栈；按stage/队列区别正常init/WAIT，不将候选定为死锁。先区分发布/clock/订阅未到与loop停。记录ROS `/use_sim_time`、首有效clock及record实际收数起点、缺失源前缀，不补称完整140s。
- **取栈/停止**：取gdb全线程bt或受支持等价诊断后，仅停止本轮私有进程；工具/ptrace拒绝走权限允许的支持路径或如实缺栈，不绕拒绝、不因缺调试器永久阻该次验证。记录真实计数、stage、退出/超时、部分bag；任意失败有限停，不无界diag。若非VIO原因/证据不足，第7不触发。
- **预期/产物**：真实RGB/odom/cloud/source-state及坐标参考，或可区分的供给/阻塞路径证据；record有效源段T_valid与缺口明确，GPU完成水位用T_valid−.5s，不事后补足。第6成功不运行第7；成功也不自动打开尚缺证的GPU门。

### R-3 条件退路：唯一第7次LIO-only（已获本轮授权）

- **条件/目标**：仅第6次栈或等价明确路径证据定位VIO缺陷，且LIO-only实际输入/输出CPU检查通过，才额外一次 `img_en=0`；source140s/wall≤210s，其余官方OSD标定/IMU/LiDAR/参数不变，不偷偷换fork；第6成功或缺VIO证据不跑，失败无第8次。
- **方法/产物/验证**：单独attempt/binary绑定/源码配置/命令冻结，沿R-2外部看门狗/record起点/取栈规则。独立适配器可供RGB，不假设img_en0仍产彩云；若要入GPU，未着色cloud须以真实LIOstate与已到达过去合法train图配对、重着色、记录真实来源并经消费拒绝例，不用默认灰色。未实现时第7仅产前端证据、GPU仍关。
- **解释/停止**：所得地图是改前端的因果系统变体，ATE仅LIO-only背景，不能当官方LIVO或后端反馈可比收益。保留第6失败与第7独立预算，任意失败停止，不加前端次数/GPU臂。

### R-4 唯一成功数据源→原GPU任务→一次独审

- **条件/方法**：第6成功，或证据门控第7成功，二选一作为唯一后端输入；真实消费拒绝/9射线/世界→TLS和COLMAP训练参考链在GPU前闭合，才用原未消耗1训练（source140/ready160/hard170s）＋1独立评测≤180s，最多2个触CUDA阶段、累计≤350s，不两臂训练。实际T_valid/完成水位与原窗差异单列；不以GT/COLMAP pose替在线状态。
- **输出/验收**：原路径增量版本及[原NVS双split/TLS表面/FPS全合同](plan_history_cross_d1_cpu_close_20261112.md)不缩减，TB1-static（动态ROI关、源滤OFF，S1/其它优化准入SH回放不变），14GiB/4GiB及OOM/超时/实测后不重跑规则保留。每阶段前置冻结/真实尝试账、不覆盖旧FAIL；本轮字段/报告由Coder写，不由文书代造。
- **收口**：新独审一次后再主Planner/独立顾问猜想形成下轮待审；缺门只交具体未完成/owner，不把资产、fixture或启动算NVS/TLS/FPS完成。唯一Go Coder已派CPU准备，FE6/FE7/GPU未开；不再等待审批第6/条件第7。


## 后续核实与实际clock门（主Planner已消费）

第6关闭时已取到main `ros::Rate::sleep`、clock0栈，并非源15s候选时刻；先前“无栈”状态应按此更正，仍无VIO路径证据。真实CPU修复已交并消费：adapter回调5raw/3virtual/header纳秒、Clock对象读取、monitor完整行解析、自有短子进程父gdb bt（1103B/1.584s）通过，但不等于实ROS clock通过。主Planner已向同Coder明确派第7官方LIVO权限，先一个≤20wall秒私有clock-only单例（极小synthetic bag＋真实rosbag --clock＋Clock subscriber，无FASTLIVO/状态估计/地图/GPU/真场景全段）。仅有证修正后可一次复验；完整记账，不算第8前端。真实clock发布/消费推进过后第7一次，原准备截止12:36:04 UTC不重置；第7尚未开始。
