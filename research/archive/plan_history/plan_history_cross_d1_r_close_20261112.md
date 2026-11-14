# CROSS-D1-R 原合同与运行状态归档（2026-11-12 UTC）

正文压缩前§9全文逐字保留；归档不追认通过，不新增运行许可。改批历史见[第7次用途调整](plan_history_cross_d1_r_fe7_livo_reallocation_20261112.md)。后续勘误以[独审](../../../docs/graduation/cross_d1_r_review_codex.md)及[返修](../../../docs/graduation/cross_d1_r_repair_response.md)为准；旧表述保留为当时记录。

## 9. CROSS-D1-R：主循环定位与消费隔离（AUDIT-20，用户已授权执行）

**当前状态**：第6/7失败、次数耗尽；第7主机RAM OOM非CUDA门失败。Coder[报告](../../../docs/graduation/cross_d1_r_report.md)/status已交、无活动运行，Codex独审中（Gemini auth未恢复），未审结；禁第8/LIO-only/新ROS/GPU，NVS/TLS/FPS及世界/射线/消费隔离未测。rev3 WallRate/guard未构建运行，不算通过；6/7冻结产物及[改批时序](plan_history_cross_d1_r_fe7_livo_reallocation_20261112.md)保留。

旧FAIL保留；原[NVS双split/TLS/FPS](plan_history_cross_d1_cpu_close_20261112.md)、14GiB/4GiB、TB1-static不变，不换fork/数据、不用GT/COLMAP pose替在线。

### AUDIT-20四项回应

| 必答 | 采纳/边界 |
|---|---|
| 主线程停止/取栈 | 采纳主循环停止推进/阻塞定位优先。2LiDAR/3Getimage/3No point是截断/版本与缓冲未全核的日志证据，不是真累计或已证挂死；以真实计数/stage/栈区分供给、同步与主loop。旧持续空切片H1/H2降后备。 |
| 前端输入/隔离 | 采纳官方原鱼眼/外参且不默认剔test；当前raw/virtual共同stride2已核，本轮raw固定恢复约20Hz，virtual仍stride2约10Hz。真正test RGB/颜色/缓存/回放隔离放GS消费端，不从cloud header或最近图猜颜色。 |
| 拆门 | 采纳FE门只看实际官方参数/外参、真实单scan返回/输出、源/二进制绑定与存活取栈；9解析射线/消费拒绝/实际世界链留GPU前。删3帧边缘硬门与±1ms跨相机任务。 |
| 第7用途（用户改批） | 第6无VIO证据、旧LIO-only门未触发；现同一第7预算改为修复后官方LIVO一次，不造触发证据，不用img_en0/不另LIO-only，总≤7、不增GPU。 |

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

### R-2 第6次原合同及实际失败（已消耗，不重跑）

- **原目标/预算**：第6次源140s/wall≤210s，私有master无RViz，官方原图/参数和原odom/TF＋源状态旁路保留；独立attempt，启动前冻结binary绑定、源码/配置/命令/窗。GPU门不前置阻FE。不重置旧3次启动额度，无额外diag。
- **方法/早停候选**：外部monitor独立于卡住的主spinOnce，按源秒落真实callback/loop heartbeat/stage/lastsource、publisher/订阅/clock进度。源15s时累计LiDAR callback<50 **或** Getimage<100触发早停取栈候选。另以无进展5源秒为工程初值：publisher/clock推进且已有可处理输入，即使callback正常而sync/处理完成停滞也抓栈；按stage/队列区别正常init/WAIT，不将候选定为死锁。先区分发布/clock/订阅未到与loop停。记录ROS `/use_sim_time`、首有效clock及record实际收数起点、缺失源前缀，不补称完整140s。
- **取栈/停止**：取gdb全线程bt或受支持等价诊断后，仅停止本轮私有进程；工具/ptrace拒绝走权限允许的支持路径或如实缺栈，不绕拒绝、不因缺调试器永久阻该次验证。记录真实计数、stage、退出/超时、部分bag；任意失败有限停，不无界diag。旧LIO-only门未触发，第7现按用户改批R-3，不造VIO证据。
- **实际/产物**：12:03:06–12:06:07 UTC，`recovery/attempts/20261112T120306Z_fe6`，181.669s，derived/RGB/odom/cloud/state全0。真scan fixture61802→60389/.004s过，但adapter `toNSec`（应 `to_nsec`）逐图错、raw/virtual0；clock无效，monitor heartbeat1/ros_now0。关闭时已取main ros::Rate::sleep/clock0栈，非15s候选时刻，非VIO死锁证据；不追认未启动。T_valid缺口须如实记录。

### R-3 第7原改批合同（已实际执行失败，不重跑）

- **原条件/状态**：以下为第7执行前批准与准备门，现第7已失败、次数耗尽，不作为再启动许可；小例通过不抵真实前端存活/处理通过。官方参数及新rev冻结要求保留。
- **实际clock门**：同Coder先一个≤20wall秒私有clock-only小例，极小synthetic bag＋真实rosbag --clock＋Clock subscriber，核发布/消费推进，不以Time对象读数代替。无FASTLIVO/状态估计/地图/GPU/真场景全段；仅有证修正可一次复验，完整计数、不算第8前端、仍不越准备截止。
- **预算/验证/停止**：真clock过后按已派权限第7官方OSD LIVO，源140s/wall≤210s，独立attempt/新rev冻结，沿原15s/5源秒存活候选及record有效起点规则；不用img_en0、不换fork、无第8/另LIO-only。真实RGB/odom/cloud/source-state与GPU前门成立才进后端，任意失败有限停、保留部分，不把CPU例当运行成功。Coder独占r_report，旧第6/前5FAIL不回填。

### R-4 唯一第7数据源→原GPU任务→一次独审

- **条件/方法**：仅改批第7官方LIVO成功数据作为唯一后端输入；第6无有效数据；真实消费拒绝/9射线/世界→TLS和COLMAP训练参考链在GPU前闭合，才用原未消耗1训练（source140/ready160/hard170s）＋1独立评测≤180s，最多2个触CUDA阶段、累计≤350s，不两臂训练。实际T_valid/完成水位T_valid−.5s与原窗差异单列；不以GT/COLMAP pose替在线状态。
- **输出/验收**：原路径增量版本及[原NVS双split/TLS表面/FPS全合同](plan_history_cross_d1_cpu_close_20261112.md)不缩减，TB1-static（动态ROI关、源滤OFF，S1/其它优化准入SH回放不变），14GiB/4GiB及OOM/超时/实测后不重跑规则保留。每阶段前置冻结/真实尝试账、不覆盖旧FAIL；本轮字段/报告由Coder写，不由文书代造。
- **收口**：新独审一次后再主Planner/独立顾问猜想形成下轮待审；缺门只交具体未完成/owner，不把资产、fixture或启动算NVS/TLS/FPS完成。第6/7均失败，Coder证据已交、Codex独审中；无第8/LIO-only/新ROS/GPU，机制未唯一证实，不称已审结案。
