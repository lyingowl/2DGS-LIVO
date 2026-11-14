# AUDIT-18 / R0 独立审查：数值可保留，原协议未通过

审查者：Codex（独立 Reviewer，未参与本轮设计或编码）。本审查替代无文件、无裁定的 Gemini 超时任务 `d-9cebc7c9`（420 s；conversation `7dee0f8f-0345-43a0-9bdb-464f4aee4e3b`），不记为 Gemini 已审。合同采用当前 `plan.md:104–149` 与两份架构接口；只审本轮，不重开旧阶段。

**裁定：REQUEST CHANGES；R0-F 原“一次 GPU 会话”协议 FAIL。** 现存逐帧记录支持吞吐算术和限定条件下的诊断轨迹，但不能把两次 CUDA 尝试合并成一次。文书返修可以恢复可信账本，不能消除执行偏差。正式 ATE NA、27.3 dB UNRESOLVED、Gaussian-LIC NOT READY 均应保留；它们不要求本轮补跑。

| 项目 | 数值有效 | 原合同符合 | 可引用范围 |
|---|---|---|---|
| R0-T | 2800/2798/2793 与 0.145756939 m 可复算 | 物理旁路与单次重放支持；运行前 CPU 门和冻结时序未证，不能判全符合 | 本轮源时间 LIO 发布轨迹的异原点 SE(3) 诊断；正式 ATE NA |
| R0-F | 120 行统计成立；事件流覆盖与并行负载有限制 | **FAIL：两次触 CUDA；协议文件事后重建** | 第二次尝试的 320×240、305129 点、SH3、固定40纯 render 观测；不能作为原单会话协议通过结果 |
| R0-P | 来源负结论成立；服务统计大体成立，observation 分母和 batch_extended 查询有误 | 只读盘点符合方向；须修正计量含义 | 27.3 dB 不能当实验结果；约20 Hz仅输入计数和服务/队列证据 |
| R0-B | NOT READY 与 6 GB UNKNOWN 有源码依据 | 只读盘点落点符合；一条“可行路径”与构造链矛盾，另有额外 hash | 本地依赖/接口阻断，不能给外部对比或显存可行性结论 |

## R0-T：状态时间成立，外参缺口仍阻断正式 ATE

独立副本下 `src/LIVMapper.cpp:919–921,1025–1064` 把 image header 加配置的 0.1 s，再以 exposure 修正时刻形成 `m.lio_time`；`src/IMU_Processing.cpp:253,435,441–444` 将传播终点写回状态和 `last_lio_update_time`。`LIVMapper.cpp:261–290,383–422` 先传播、后 LIO 更新并发布，下一 VIO 分支才处理视觉。因此当前记录是 LIVO 流程的 **LIO 发布相位**，非原始图像时间、最新扫描 header 或当帧 VIO 更新后状态，也不能称 ONLY_LIO 实验。

初始化分支 `IMU_Processing.cpp:556–583`（含空 IMU）早退且不推进终点；`LIVMapper.cpp:356–360` 的空点云门解释了实际日志的初始化无发布（`attempts/replay_attempt1/launch.log:26–55`）。旁路有效标志核 `!imu_need_init`、非空 IMU、终点差；本轮2800条全部满足。该标志是发布处的推断，不是新增的 Process2 成功回执；足以结合本轮单调递增、零终点差证明这些行，不应扩写成所有早退场景均已动态覆盖。

`patch_r0t.diff:18–35,61–92` 与副本 `LIVMapper.cpp:1466–1544` 保留原 odom 的发布墙钟和同一 TF stamp、frame IDs、原位姿；旁路一行一个 state_id，不覆盖原话题。记录在实际 `publish()` 前写入并 flush，因此 publication_stamp 应称“发布调用路径采样且用于 odom/TF 的墙钟”，不能当订阅者接收时刻。副本 `IMU_Processing.cpp`、标定与当前生产文件直接文本比较一致，构建 `flags.make:5` 的 ROOT_DIR 指向副本，支持旧 Log 输出隔离。

独立 CPU 从原 `Dynamic01.txt` 和 `states.csv` 复算：总2800、窗内有效2798、唯一 ID2800、重复源时间/冲突/非单调均0；GT窗内41767。完整容差邻域最近一对一匹配得到2793，未匹配 state_id 为328/653/750/1959/2595；覆盖0.9982130093，最大 |dt|=0.017354965 s≤0.02。无尺度 SVD 刚体对齐 det(R)≈1，RMSE=0.1457569392 m，mean=0.1307305486 m，p95=0.2276886932 m，与候选一致。5个缺配在 GT 间隙，不靠改窗口、扫τ或静默去重消除。

原 GT 与实际后处理使用的旧 `D01_GT.tum` 全52134行解析数值相同；GT全局时间间隔 median=18.1198 µs、max=89.9291 ms，不能按均匀300 Hz假设覆盖。`clock_audit.json` 的起中末采样（LiDAR各10、image各30、IMU/GT各60）支持 IMU/GT 相对 bag record 亚毫秒、稳定；图像 header 延迟中位起末差约−5.435 ms，也已记录。它是抽样时钟证据，不能表述为全包逐条无漂移。GT文件/话题核对是180个采样、≤1 µs时间邻域、位置最大差约5e−7 m（后处理 `:649–669`），不是全部52134条与bag逐条严格相等。

**正式 ATE 保持 NA。** `_state` 是IMU原点；UGV marker/body→IMU 的旋转与杠杆臂未证，LiDAR→IMU标定不能替代。固定SE(3)也消不掉随姿态变化的错原点误差。0.145757 m只能引用为异原点轨迹对齐诊断，不能写定位精度、旧P2 NA修复或反馈收益。报告这一限制正确。

## R0-F：统计可复算，事件与 host 各自解释

`benchmark_terminal_render.py:360–419` 优先导入冻结A6 Python源码，用SH3恢复4462 checkpoint、黑背景、完整K相机预加载；恢复链创建optimizer在计时外，实际闭包只调用render。冻结 `utils/terminal_eval.py:316–349` 传入fx/fy/cx/cy和w2c，未居中K；冻结 renderer `:219–280` 同时计算RGB与辅助深度/法向，这是完整render调用的吞吐，不是仅RGB raster kernel吞吐。源码未见测速闭包调用step、zero_grad或backward。

`run_measurement:84–109` 有5次预热后同步，再3×40；frames.csv 的120行每遍ordinal恰0…39，image_md5与summary相符。CPU直接重算如下；CSV仅保留6位小数ms，与summary的末位差来自序列化舍入。

| 口径 | 总秒 | 120/总秒 FPS | p50 ms | p95 ms |
|---|---:|---:|---:|---:|
| CUDA event | 0.450337504 | 266.46681419 | 3.336112 | 5.3846528 |
| host同步调用 | 0.456959862 | 262.60512132 | 3.3733945 | 5.59376075 |

CUDA event记录在调用前后当前流，随后device synchronize（`:256–270`）。这不是所有CUDA内核耗时之和，也可能含CPU提交空隙对应的流空闲。冻结Python源码可读，但该快照无submodules，实际扩展来自gs_env已安装包；运行时扩展的跨流关系无本轮证明，不能将事件值升级为经核实的全设备GPU-only时间。host区间包含Python调度、event记录/读取和完成同步；每帧没有独立前同步调用，前帧的完成同步（首帧由预热同步）形成串行起点。在这一串行循环里可解释为同步调用耗时。

预加载2.724644465 s排除于FPS，但计入3.378996123 s会话；预热排除于120统计。没有调用方图像D2H或写图，二者应写“图像导出未测”，勿将“无D2H”扩大到无法核实的扩展内部任何标量传输。两套耗时不得相加，不能用p50倒数代替总体FPS，更不能外推端到端20 Hz、训练更新率或其他N/SH/分辨率。

349227520 B = **333.049316 MiB**，是预加载结束reset之后的PyTorch allocator峰值，包含预热/测量阶段现存分配；不代表CUDA上下文、所有库或整卡峰值。整卡1934 MiB是0.2 s配置周期的3个采样最大值，采样首末跨0.522879 s，monitor在预加载之后才启动。它是该区间真峰值的采样下界，**`parallel_load_note.json:13` 写upper bound错误**。运行内compute-apps查询失败，事后空列表不证明运行中无其他进程；保留并行负载unknown。

**必须删改报告`:79`的单位解释。** torch得到5913.25 MiB，即6200492032 B；nvidia-smi报6144 MiB。6144十进制MB换算实际为5859.375 MiB，并非5913.25。现有证据不解释两API差额，分别原样记值、原因unknown即可；不据此判断硬件缩水，也不新跑GPU。

## 尝试账、冻结和隔离：未通过的协议必须保留

`plan.md:106,126–131`授权一次GPU会话。报告`:162–165`、`gpu_run_attempt1_failed.log`与`status.json:160–168`共同证明：两次导入前失败未触CUDA；随后一次完成120帧后monitor.stop崩溃；修复后又一次触CUDA并保留120帧。前一次已经测量，不能按“无有效输出”从会话次数剔除。**status.json:152 的 gpu_session_count=1必须改为2**，保留 valid=1、invalidated=1、pre-CUDA failures=2。约4 s首失败耗时为估计、精确测量unknown；~7.4 s累计小于60不满足“一次”的原门。不能补跑、追认放宽次数或回填首失败数值；无首次数值也无法独证“没有挑结果”，只能注明未见主动选优证据及Coder声明。

`protocol.json:5–6,18–19`明确事后重建，created_unix是05:37:18产物mtime上界，非运行前冻结时间。即便未被覆盖，工具`:527–550`也只在GPU返回后写protocol；当前修复保证preflight不再覆盖protocol，但未提供持久化的前置冻结证据。保留重建标签和确切来源，不能据此声明预冻结已证明。

R0-T `source_freeze.json:3`记录05:32:15，晚于真实重放05:21:23–05:24:06（`meta.txt:1,9`）。脚本mtime为05:21:13、命令与旧固定窗口相符，可支持当前执行的窗口身份，却不能单凭mtime追认完整源码/命令预冻结。候选12项CPU测试主要测试后处理数值/排除（`test_audit18_timebase_ate.py:53–259`），未覆盖蓝图要求的ONLY_LIO扫描末、LIVO修正及先后、原odom/TF保持的注入时钟源逻辑夹具；无运行前测试通过留存记录。报告`:178–179`应缩窄测试覆盖，前置门记未证，不再有状态补跑。

R0-T 143.432677 s是rosbag play墙钟（脚本`:71–79,94`），包含启动/排空/关闭的meta起末约163 s，仍小于210 s；报告`:21`应区分这两者。76 s是成功构建，不是三次构建诊断总时长。已有两次构建失败均在可发布程序运行前，单次有状态臂记录成立。GPU监测文件对PID557344逐次采样fd=0、compute-apps空，支持“未观察到GPU使用”；未留实际进程动态库映射，不能追溯证明完整加载链或采样间隙绝对零GPU。

根工作树已有大量其他未提交工作，git status不能用来把它们归罪于本轮或证明所有旧文件从未变过。当前本轮功能落点符合接口：根仅独立benchmark及测试，R0-T工具已迁入新output，编译/运行输出在独立副本；未见候选修改生产odom/TF、旧checkpoint/冻结A6实现的证据。历史保护按此证据强度记录，不新增hash补证。

额外hash已发生：`external_online_readiness.md:18–29,35`列8个新SHA-256前缀，普通只读盘点不需要这批hash，也不能说“无git只能用hash”；路径、文件版本/时间与直接内容足够。benchmark`:201–205`另算整份frozen manifest SHA；既有`load_manifest(...verify_images=True)`的固定身份/图片完整性校验属于原恢复链，须与这层新增校验区分。本审查未复算任何hash；移除文书对额外hash的必要性背书并如实记偏差，不通过重复计算修复历史。

## R0-P：来源结论保留，修正服务分母与查询条件

直接读取原docx的word/document.xml核实第207段8GB、第213段30000次图注、第214段27.3dB。第201段只写“PC平台（RTX3060）”，未写Laptop或6GB；图注不能证明该PSNR对应30000次，数据集、split、分辨率、checkpoint与度量定义均缺失。claim_27_3.json保留UNRESOLVED合理。原文8GB不能归属当前6144MiB机器，但这不足以认定原文硬件自相矛盾、原实验用了本机，或27.3dB无法复现。应把报告`:96`与claim JSON`:36`的“不能原样复现”收窄为“现有元数据不能关联本机，原实验硬件/协议未知”；不推测原机器或数据集。

既有A6 summary计2798 odom/2797 RGB、140s；配对2789=317 accepted+2468 rejected+4 flushed，accepted=82train+235test，reject=1653low_motion+815rate_limit。独立复算queue驻留cloud n=2489、p50=77.936139 ms/p95=127.756018 ms；RGB n=2785、p50=.278639 ms/p95=8.912578 ms；观测队深max=5/3，与候选舍入值一致。配置window32/cache4096与观测占用须继续分开，不能由输入计数声称每条合法帧都完成端到端处理。

**594.400536的数值成立，单位/分母错误。** 冻结`utils/tm_pair_live.py:441–445,696–699`定义observe_us_total/received_total，即3325671/5595=594.400536 **µs/received message**；不是µs/pair。`service_evidence.csv:10`写3325671/2789，实际得1192.424166。修正CSV的unit、scope、derivation、说明及报告`:113`，保留原数值与计时器含义。pair均值2530769/2789=907.410900 µs/pair正确。

`service_evidence.csv:16`数值2358正确，筛选应为 **stage=cloud_outcome AND reason=batch_extended**；stage=batch_extended实际0条。lifecycle复算 selections4462/updates4461成立；差1本身不能推出“一次optimizer提交未完成”，需已有提交/完成收据才能作此归因，否则标原因未独证（报告`:123`、CSV`:28`）。这是旁列记账，不授权把TB-1固定4462事件数/速率口径改成4461。render FPS、约20Hz输入服务和optimizer事件率仍三分。

## R0-B：NOT READY恰当，关闭深度补全不绕过构造阻断

只读源码核`/home/zcyf/Gaussian-LIC/CMakeLists.txt:27–39,65–91`、`src/mapping.h:59–72`、`src/gaussian.h:55–61`：依赖CUDA/LibTorch/TensorRT/OpenCV-CUDA，SPNet仅两种640宽engine路径，320×240路径空；ckpt目录无权重/ONNX/engine。`gaussian.cpp:116–150`与`camera.h:52–109`支持T_wc、世界点、完整K和正深度的要求；点先加入pointcloud再按帧分test，原test不足以保证fixed40完全held-out。当前只能判输入适配/固定身份排除与指定相机输出缺口，6GB峰值unknown，无外部比较数字。

**就绪性文档`:145–148`把 depth_completion:false 写成当前“可行路径”不成立。** `Dataset`无条件构造DepthCompleter，`depth_completer.cpp:38–44,74–79`无条件读取并反序列化engine，关闭布尔开关仍会在构造期失败。应删去配置开关可直接绕过的建议，明确需要代码路径改变与协议差异；本审查不实施该改变。外参乘法、正深度、像素中心未验证的限制应保留，不能把只读源码能力当真实接入成功。

## 最小返修与完成条件

Coder仅修账本/说明与已明确的CPU后处理字段缺陷：会话总数2及原协议FAIL、两类时间/前置冻结未证、observation分母和单位、batch_extended条件、无收据的差1归因、8GB与27.3归属的过强表述、显存API差值unknown/采样下界、错误的关闭补全路径、sim_time字段。后处理`audit18_timebase_ate.py:327–329`当前以source==publication推导sim_time，应读取CSV已存的真实sim_time；本轮原CSV全0，纠正不会改变ATE，但需一个有真实sim_time=1且两时钟不等的CPU定点例。

复用报告`:176–179`现有15项render/12项后处理测试结果，本审查未重跑全套。独立CPU复算代码与结果位于 `output/graduation/audit18/review_codex/{recompute.py,recompute.json}`，仅读CSV/原GT/既有服务日志，不导入候选、不启动ROS/训练/GPU、不安装、不新增hash。返修后只核变更字段及相关CPU例，不要求新GPU、补回放或扩充实验矩阵。

Planner入账时须分开：**数字可限定引用、文书返修待关闭、执行协议FAIL不可擦除**。正式ATE外参、27.3原实验来源、Gaussian-LIC依赖/320×240接入和6GB实测为仍未解决项，各自约束相应科学声明；不由本审查授权后续运行或设计下一轮。

## 定点关闭（2026-11-12 06:13–06:14 UTC）

**本次列出的文书及CPU字段返修已关闭，无剩余返修项；原R0-F单会话协议FAIL保留。** 直接核对 `audit18_repair_response.md`、修订主报告/就绪性文档、status、派生CSV、protocol/parallel_load说明和 `errata_20261112.json`；沿用前述CPU复算，不重测原实验，也不将受限结案改写为原实验全部PASS。

账本现为触CUDA总数2、valid=1、invalidated=1、pre-CUDA失败2，明确~7.4 s不能抵次数。报告`:12–15,23–25,38,51,83–90`与status分别保留前置CPU门/源码冻结未证、143.43 s play与163 s meta区间、成功构建76 s与诊断总时长未知、协议事后重建及运行内并行负载unknown。protocol明确 `pre_freeze_proven=false`，mtime上界不作运行前冻结证据；历史手写时间标签已限缩为未独核来源。

`service_evidence.csv`与报告`:120–135`已把594.400536保留为3325671/5595 µs/received message，2358筛选改为cloud_outcome/batch_extended；4462/4461仅旁列计数、差1不归因且不改TB-1固定4462。显存API差额记unknown，1934 MiB改为采样下界，事后空compute-apps不再证明运行中独占。原docx只写RTX3060、未写Laptop/6GB的身份限制已进入claim JSON与报告`:101–107`；27.3来源仍UNRESOLVED。

就绪性文档`:143–147`已删除关闭depth_completion可绕过构造失败的建议；`:18–29`将8个历史hash前缀记为额外且非必要动作，`:35`已改为按路径、文件版本/时间和直接源码内容标识。benchmark `load_frozen_manifest_checked()`已移除额外整份manifest SHA计算，保留原恢复链 `verify_images=True`；未要求或执行重新hash。status的 `current_command`已指向实际Codex定点确认，不再转交未裁定的Gemini。

CPU字段修复核对：`audit18_timebase_ate.py:102–118,328–329`读取CSV真实sim_time并直接汇总；新增 `StateAuditTest.test_publication_clock_reads_sim_time_not_equality` 令sim_time=1、source=100、publication=1234，独审仅执行该1例，**OK**。输出留在 `output/graduation/audit18/review_codex/sim_time_targeted_confirmation.log`。原数据全0的既有证据仍适用；未重跑15/12项全套、GPU、ROS或ATE后处理。

受限结案的继续责任不变：Planner保留单会话协议FAIL、完整前置冻结/测试时序未证及扩展流覆盖/并行负载unknown；正式ATE因UGV marker/body→IMU外参未证保持NA；原27.3实验来源、Gaussian-LIC依赖/320×240适配/固定40排除和6GB可行性仍未解决。这些限制约束对应科学声明，不是本次文书返修遗留，也不授权补跑或下一轮实验。
