# R3b 真实 exit / 信息水位 / 快照局部集成交付（2026-10-18）

本轮状态为 **局部实现与可控接口验证通过，生产信息完整性仍 partial，待独立复审**。同运行120→150显式调度现已实现并以真实双Provider线程的小型同流反例验证，不能由此宣布真实bag严格水位、6GB在线成本、H6、Q1或任何质量候选通过。没有启动livepilot、重新训练、R4/R5、opencode、commit或push；本轮只改下述代码、测试、新报告及output证据，不改plan/review/paper和旧报告。

生产接入为 `--tmr_r3_manifest <JSON>`，默认空字符串关闭。`train_slam`仅启用时改为公共RLock，首次选择/first在首个优化前进入同一个地图临界区；实际optimizer、必要CUDA完成同步、RGB更新序号与FrameLifecycle完成计数在该锁内。原OFF路径继续使用原Lock和原优化顺序，`optimizer_step`直接委托原optimizer。Provider采用map→camera→lifecycle统一锁序，真实逐出和exit捕获没有地图写入插入间隙；旧栈继续训练保留原语义。

Gaussian公共渲染状态写方法共锁，使用同一个原有map_epoch。append/bootstrap/prune/densify/merge/reset/restore/load/SH度变化均纳入；无效SH提升不造epoch。诊断optimizer在操作前后逐参数流式复制CPU并计算摘要，兼容MaskedAdam的.data写入；真实零变化不推进epoch，有效变化推进。此路径有显著同步/复制成本，`optimizer_verification_ms`逐optimized事件登记，**不声称低开销**，OFF不执行摘要。终止后公共写方法和优化入口拒绝进一步变更；任意外部直接写原始tensor不属于该受控入口保证。

全进程RenderSnapshotSlot共享一只非阻塞租约，重建renderer、消费所有相机、关闭消费者和释放CPU/GPU引用后才释放。冲突/重建错误/无效数据显式snapshot_missing，不排队。批内重用同一独立CPU状态，并逐行写epoch、张量/配置摘要、点数、RGB/cloud序号、bag映射/输入索引摘要及时间水位；R0的RGB SSE/n_elements/metric_version充分统计保留。采用同步持锁串行GPU重渲染诊断，不宣称异步低成本。`scaling_modifier`仅接受1.0，capture/validate/Probe拒绝其他值，生产render还显式传入保存值；没有静默丢失renderer配置。

两目标调度要求两路真实越界输入都已到Provider消费边界。每个liveProvider各保留一份原输入，等待期间不清传输队列、不会把未来组成并入bootstrap或pending聚合。训练边界在锁内捕获120批，随后把目标推进150，再处理原pending输入；150批后停止进一步地图变更。若一侧滞后不提前拍照，缺通道/unknown/预算耗尽标insufficient，不无限等待。当前诊断预算默认150秒，从Probe构造monotonic开始，**并非R4 ready+5/145测量区间**；初始化等待也受剩余预算约束，不能为凑bag终点延长预算。两个bag目标只有在该预算内实际到达才记录捕获。

所有cloud组成逐项检查publication_time，缺组成来源或冻结原点/话题映射均unknown并拒绝。曝光源时间为空只声称发布进度边界；source时间不从header/包尾/均值伪造。异步cloud在实际处理、bootstrap及replay聚合前门控。replay增量RGB保留原cursor，未来cloud保留原始组成，下一目标后才重试，仍保留原prequential frame-ts约束。静态eager replay仅能作有明确来源的离线冻结输入检查；其全量预读不等于真实在线发布进度，不能冒充同流实时验收。辅助LiDAR深度无合法组成水位时实际优化显式skip，避免RGB合法但未来depth进入损失。

FrameLifecycle仍写原 `lifecycle_events_v1`，新增R3事件另流式写 `events.jsonl`，不破坏首批run_integrity。R3全局事件序号和monotonic区分同迭代entry/first/optimizer/exit/final，冻结at_exit与after_exit/total。first_after_exit、未选择即逐出、选中但skip、右删失分别记录，不能以wall回填exit。G定义exit-first，D按R0冻结口径定义exit-final，正D表示回退，负D表示继续改善；采纳仍沿用median(delta_D)<0，不改变阈值；120的中间CSV显式watermark_is_final=false，统一final只在150。快照不足/非法序列不给G/D。重复测量MD5跨occurrence标歧义并排除，内存仅保留冻结集合的紧凑索引；RGB相机载荷交由R1有64帧/256MiB双限的CPU archive，不持有CUDA历史。

`sampling_manifest.json`从现有427个冻结train MD5按SHA256('tmr-probe-v1:'+MD5)升序取40，保留原HIST60，CAL21由固定pack原PNG的raw RGB uint8独立计算MD5；抽样没有读取质量。新运行只按实际train/test身份和MD5决定支持，缺失不替补。train40/CAL21/近期10s冻结RGB留出/累计冻结RGB留出/HIST60分别CSV和覆盖manifest；同图同snapshot只渲染一次。当前近期/累计冻结留出清单仅CAL21，**这是相对原R3支持域的缩窄，明确为partial，完整近期/累计留出支持域尚未交付；不能判全原R3通过**。未来未到相机不混入在线近期/累计，CAL train身份不符也不给留出评分。空集合或不足40/21/60均insufficient。

原始入口与schema在 `output/s6/tmr_r3b_delivery/schema.json`、`manifest_template_unknown.json`、`sampling_manifest.json`、`commands.json`。模板冻结发布原点仍为null、话题映射为空：这是当前证据缺项，不能直接拿源header作为发布原点填入。现有ROS bridge没有组成级发布来源，旧replay缺少组成metadata，因此真实生产严格信息水位仍不能判通过。本轮控制fixture显式声明其合成来源，仅证明接口拒绝/调度/原子性。

最终R3b测试日志 `test_r3b.log`、结果 `test_results.json`：**13/13通过**。真实Provider窗口1逐出后旧栈继续优化，at_exit=1、after_exit=1、total=2；同迭代first_after_exit、never_selected、right_censored、selected_without_update均分别验证，skip不增加RGB更新。实际reset/prune/SH/Adam验证公共锁与epoch，零有效更新无新epoch，OFF摘要调用被禁止的反例通过。并发真实prune被批锁阻塞，批内epoch/digest/点数一致；全局多实例slot冲突、非1 scaling、消费者失败后释放及不写出半批通过。

最终逐出原始证据为 `output/s6/tmr_r3b_delivery/provider_fixture_6ne1809i`；同流双Provider原始证据为 `output/s6/tmr_r3b_delivery/dual_provider_5jgca0p1`，两个checkpoint各有逐域CSV、inputs.sqlite3、事件、充分统计行和manifest。`artifact_index.json`精确定位本次最终成功fixture，`provider_inputs.json`/`dual_inputs.json`导出原始索引。双目标实测控制流119.9→120.1→150.1：120和150捕获时cloud_ingest_seq分别1和2，各有RGB/cloud一条pending且未消费，consumed_progress_max未越界，批内digest/epoch一致；150后optimizer/prune拒绝，地图epoch不变。一侧滞后与缺通道预算截止也有反例。

受影响回归实跑：R0 12过/1GPU跳过；R1 focused全部检查；R2 11/11（含两门OFF逐tensor及optimizer精确baseline对拍）；首批集成9/9（包含真实training启动/恢复/冻结及lifecycle生产写出）；R3a CPU4/4。R1 20000步长期压力未重跑。R3a既有单地图GPU重载零差证据沿用原限定结论，**R3b未重跑CUDA重渲染，更未跑真实训练负载**。CPU测试仅重定向device分配/传输和KNN距离fixture，真实Camera、Provider线程、GaussianModel、Adam、FrameLifecycle、archive和R0指标执行；测试用图像评测是从冻结opacity构造的合成RGB，因此其PSNR不能当实际rasterizer精度或场景质量。

还需Reviewer明确核对的缺口：真实bag发布原点与各话题映射、cloud组成来源/其RGB颜色来源、辅助深度来源、起始checkpoint的信息历史仍unknown；只有Provider观测的消费/拒绝/pending及索引摘要完整，队列内目标前输入和上游丢弃仍unknown，不能把仅包级观测当端到端输入相等；静态eager来源还未证明流式双目标语义；完整train_slam CUDA迭代与ROS frontend并行时的锁阻塞、CPU摘要成本、6GB整卡峰值、吞吐影响及长期磁盘增长未验证。当前两路barrier依赖观测越界输入，恰好在120/150终止而无下一条消息会按预算/流结束不足，未伪造边界到达。固定共同帧跨时刻曲线/跨运行配对仍须从逐行MD5取合法交集，不能用不同支持域均值直接宣称遗忘。

首轮调试确实发现事件函数phase参数名冲突导致3项错误，已修复；切换实际observed publication进度后，观察121与目标120相差1秒的旧断言被修为真实insufficient，保留超0.5秒不通过口径。所有最终测试通过后才交付。增量patch严格相对开工时dirty文件副本，依赖前轮改动，不用整个工作树diff归因；baseline/hash、最终hash、patch可应用/whitespace/语法检查另存manifest/checks。

Planner交付前复核发现初版D的实现与文档曾误写为final-exit，方向与R0冻结口径相反。现已把生产CSV计算、schema和本报告统一改为D=exit-final，并补实际checkpoint CSV数值对拍：first10/exit20/final15给G=10、D=+5；first18/exit20/final22给G=2、D=-2。初版补丁与旧fixture已在delivery_manifest标为superseded，最终索引仅指向本次重跑；没有倒写旧原始CSV来掩盖修正。
