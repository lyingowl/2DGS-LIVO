# R4 流量、计时与 PLY 补交（Coder，2026-10-18）

本轮完成局部测量工具与反例验证，**整体准备度为 partial，真实 realtime_pass=null**。R4 CPU 最终17项通过，受影响R3b 13项回归通过；现存T-M1 PLY/checkpoint 488张同MD5图像只读重渲染的统一PSNR差与RGB逐像素差全部0。没有训练、live/pilot、候选实验、opencode、commit/push，也没有修改plan/review/论文证据或旧报告。待独立Reviewer裁定，本报告不升级R3、H6/Q1或阶段状态。

开工基准commit为 `630f0f9ca334084647d4ec5207d41896f2e9f18a`。四个生产文件开工版本、hash和dirty状态保存在 `output/s6/tmr_r4_delivery/baseline/`、`baseline_manifest.json`、`git_status_before.txt`；本轮补丁从该dirty基线生成，旧R0–R3F代码作为依赖，不将全工作树改动归到R4。本轮新增 `utils/tmr_flow.py`、`scripts/test_tmr_r4.py`、`scripts/tmr_r4_a2.py`和本报告，修改 `ros_bridge.py`、`scene/__init__.py`、`train_slam.py`、`utils/tmr_boundary.py`。

## 实现、分母和时钟

新增默认OFF的 `--tmr_r4_dir`。启用时必须同时提供R3 manifest（继承公共地图锁和真实map_epoch）；eager replay和lockfree-dedup的全层流量尚未接齐，明确拒绝这些组合。默认OFF不产生新ledger、tap历史、CUDA event、采样或窗口行为。ledger以SQLite落盘，逐消息occurrence与逐事件ID独立于RGB MD5/重复header；tap最多保存64个ID，不持有图像/Camera。启用诊断后的SQLite逐事件commit、资源查询、GPU同步开销真实存在，没有宣称≤5%成本或长期磁盘有界。

真实bridge接收tap注册在ATS之前，记录RGB/odom各自接收、配对、入队/满丢；Provider记录flush、取出、stale/low_motion/outlier等策略拒绝和train/test接受。点云单列receive/enqueue/dequeue、原点数/采样后点数、tiny/空采样/extend关闭/loss-gate/pending聚合及源时戳；聚合内容来源仍依赖R3 provenance，不拿header冒充组成水位，也不把消息丢弃比例说成空间覆盖。

message_filters没有在当前接口暴露真实ATS timeout。tap索引淘汰或对象ID复用记录 `sync_observation_lost`，去向保持in_flight且完整性为unknown/partial；晚到sync若tap已经丢失不能重造receive join。source齐全的受控反例也不能因此通过。当前真实bridge缺bag/source发布账本，字段显式null，所以局部层间守恒残差0不代表全输入守恒成立。schema及完整性缺口见 `flow_latency_schema.json`、`completeness_summary.json`。

优化完成观察器仅在实际optimizer_step之后、zero_grad之前调用；对有限loss和有限非零有效梯度，记录CUDA event、同步完成后才写 `optimizer_completed`。仅选择、skip、全零/非有限梯度或CPU enqueue不计。完成事件保存实际参与身份列表和每个身份的先行selection父事件；本训练入口一次一个相机，审计schema也验证多参与身份父join。CPU event替身只验证调用次序，未冒充真实CUDA优化负载证据。

状态在公共写锁内、绑定forward前产生独立 `state_captured`，含capture ID、map_epoch、rgb_update_seq和monotonic时刻；渲染RGB完成GPU→CPU后产生独立 `preview_render_completed`，publish调用返回后再写引用两者的发布事件。分析器核对独立父行、字段、事件顺序和捕获时最新已完成RGB更新，拒绝重复状态、孤立seq、伪造epoch和缺capture/render。点云/拓扑可使capture epoch高于optimizer epoch；不会错误强制两者相等。发布只截止本机调用完成，没有消费者ack。

R3原construction起算的150s与R4 ready起算不同，本轮显式切换：R4启用时先保持独立有界启动等待，订阅/Provider/训练初始化完成后记ready，R3 `bind_r4_ready`登记原语义、启动耗时和新原点，预算必须恰为150s，其他值拒绝。测量为ready+5s到ready+150s的145s，质量120/150 bag进度仍独立，提前遇R3终止/缺输入均报告不足，不延长优化。每次optimizer前检查deadline；已入队GPU操作无法抢占，实际完成若跨截止会另判optimization_budget失败，不被隐藏或算及时。measurement_stop与后来run_end分离，终评不补测量窗口。

服务验收器实现计划v1的三值合取：全部成熟接受train作分母，receive≤end−1s，不因未选/skip/未完成缩分母；最后1秒单列右删失。及时训练≥95%且≤1s，预览29×5s保留零段、linear p10≥2Hz、首尾最大gap≤2s、≥95%发布年龄≤1s；唯一queue-full/flush≤5%、候选接受数≥ctl95%且交集单列。资源/上游未知保持insufficient，已知OOM/资源失败仍false，空集不通过。合成通过标 `measured_realtime=false`。频率/计数从精确事件边界统计，截断140s就报140s，不外推29段。报告同时给完成覆盖率、完成p50/p95、接收→接受/完成与接受→完成延迟、发布年龄和更新→发布、最长零更新gap、观测积压、RSS/allocator峰和高斯数。真实整卡资源/缓存证明未提供时不自动判资源通过。

## 控制反例与预审返工

最终 `final_verification/test_results.json` 为17/17，`unittest.log`保存逐项输出。服务反例包括1秒含边界、CPU enqueue、未完成、最后1秒截断、空集、重复/陈旧预览、缺上游、删/重复事件、异时钟、丢输入缩分母、29样本linear p10和零段。真实方法控制流包含bridge满队列、CameraProvider线程flush两帧/接受train与test/低运动拒绝、PointCloudProvider采样和loss-gate；同期receive tap 65张相同header仍独立occurrence、索引淘汰后晚sync保留unknown。受控RGB局部层间残差0，source仍unknown，实际ROS ATS调度没有执行。

预审指出早期实现删除全部selected并连续重编号可假通过、publish自报epoch可伪造，以及tap淘汰误作同步终态。已补selection显式父join、capture/render独立事件链及tap unknown。新增删selected/capture/render后重编号、capture重复/字段篡改、publish epoch加100000、source齐全tap失联与混合参与身份缺父join反例。原Reviewer反例保留在其目录，本轮未覆盖。早期checkpoint_4的14项出现两个测试构造错误（旧source缺失fixture未同步修parent ID、量化fixture捕获/完成同时间排序），对应退出1保留；修正受信fixture构造后最终通过，没有通过修改阈值或掩盖生产缺口过测。

受影响R3b首次回归12过/1错：旧partial fixture没有gaussians属性，R4 OFF新检查意外读取了它；已改为安全getattr。第二次重跑导入既有network_gui创建socket被沙箱拒绝，按权限获批后 `r3b_regression_approved` 13/13通过。没有重跑无关R0/R1/R2、旧长压力或质量训练。

## A2 新sidecar协议的只读往返

实际使用 `output/s6/tm1_meas_s0/chkpnt5000.pth` 和同run的 `point_cloud/iteration_5000/point_cloud.ply`，291094点，active/max SH=3，黑背景，scaling_modifier=1、screenspace=off，renderer配置和编译扩展hash、模型/config/replay manifest/逐相机NPZ hash完整存入 `a2_gpu_approved/render_sidecar.json`。CPU先验证六类原始渲染参数逐元素完全相等，原final图像集合与488张replay MD5逐一一致；GPU仅加载渲染参数，未restore/setup/加载Adam到模型，未训练。CPU反序列化checkpoint暂时读到optimizer磁盘内容的成本在进程内存中，不能把它说成未读checkpoint。

两端均重新clamp RGB/GT并按R0充分统计计算，不拼旧dB。实际488帧（427 train_history、61 test）逐帧 `abs_psnr_diff=0`、`rgb_max_abs=0`，满足每帧<1e-4dB；表见 `a2_gpu_approved/a2_per_frame.csv`。原GPU汇总将literal train计数写成0，因为原final标签是train_history；raw与逐帧表未改，CPU `--verify-existing`另存 `a2_verified_summary.json`将此派生计数明确更正为427，核对原sidecar hash/488身份/容差。不重复GPU渲染。

本补交是 `tmr-r4-ply-render-sidecar-v1` 新协议通过：PLY本身不保存active SH、背景/renderer等全部配置，sidecar从对应checkpoint/config明确补足。原T-M1 A2历史“实际仅checkpoint往返、PLY未验”裁定不被回改，本轮交新增PLY证据供Reviewer裁定。

获批GPU渲染约5.55s（资源阶段边界，含双模型装载），CUDA allocated峰256421888字节、reserved峰278921216字节、RSS 5ms观测峰805785600字节；整卡50ms采样峰751/6144MiB、110样本，是采样下界。没有optimizer/梯度/前端/ROS负载，不能据此证明生产6GB或探针成本。首次沙箱CUDA不可见退出1，获批沙箱外串行运行退出0，失败保留登记。

## 命令、交付和保留不足

命令、实际退出码、权限及失败见 `commands.json`；最终CPU为 `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r4.py --out output/s6/tmr_r4_delivery/final_verification`，R3b为同环境运行 `scripts/test_tmr_r3b.py --out output/s6/tmr_r4_delivery/r3b_regression_approved`。A2 GPU命令为 `scripts/tmr_r4_a2.py --gpu --out output/s6/tmr_r4_delivery/a2_gpu_approved`，随后仅 `--verify-existing`。独立CLI可用 `python -m utils.tmr_flow --events ... --context ... --out ...`，缺context资源事实仍不足。

增量补丁、逐文件/产物hash在 `tmr_r4.patch`、`delivery_manifest.json`；`checks.json`记录语法、差异whitespace、临时目录基线实际应用及hash一致。原始SQLite/JSONL、service逐ID结果、边界计数快照、schema、A2逐帧/资源采样和完整性摘要均在delivery目录。

剩余不足为真实source→receive和ATS超时去向、R3初始历史/完整支持域、真实训练CUDA与ROS发布负载、OFF/ON≤5%成本、全组件整卡资源及R1长程有界。生产ready是已有首云/首相机之后，未证明外部发布器在ready前等待；缺外部ready握手及源映射会保持partial。异常进程终止/OOM若未能写run_end则window不足，完整资源OOM捕获尚未生产验证。点云聚合loss-gate与采样记可观察水位，组成域没有补造。R4完成的是可审查的局部工具和A2补证，整体保持partial，在此停止，不启动R5。
