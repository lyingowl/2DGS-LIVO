# R3a 单快照小检独立复审（2026-10-18）

结论：**R3a 的限定可行性检查可接受，允许下一步 R3b 局部测量集成。** CPU所有权/共享锁反例独立通过；现有291094点地图的两轮GPU三相机往返零差、输入hash及成本记录可保留为Coder实测。本轮未发现阻止该局部集成的P1。该结论不证明训练负载下6GB复制可行、长期资源有界、探针开销可接受或服务实时达标，也不解锁R4验收或R5实验。

审查读取plan的R3a/R3边界、R3a报告、两个新增Python文件、增量补丁/基线/manifest/checks，以及两轮GPU输入和资源产物。只新增本报告及 `output/s6/tmr_r3a_review/`，未修改实现、plan/review/paper、原报告或实验；没有重跑GPU、训练、旧阶段或R4，也未委派。

## 所有权、一致性与失败路径

`RenderSnapshotSlot.capture()` 对同一实例的租约锁非阻塞获取；第二个在途请求真实报错，并非通过列表长度模拟限流。地图锁内先同步源张量涉及的CUDA设备，再读metadata与所有渲染参数；复制使用detach和CPU copy=True，即CPU来源也拥有独立storage。源张量引用、active/max SH、背景、compute_cov3D_python/depth_ratio和scaling_modifier都在同一锁持有期读取，CUDA源直接阻塞D2H，不先占一份GPU clone，复制完成后同步再释放公共锁。只要写方在同一锁内提交CUDA写操作，这一顺序可以排除先前未完成kernel与捕获的竞争。

四项原CPU测试本轮独立运行，全部通过：六类参数无grad_fn/共享storage；源参数、背景、配置及metadata变化不改变摘要；受控writer扩4→8点并推进epoch后，捕获8点/epoch1一致状态，锁外后续写入不污染快照；真实保存重载一致、落盘张量篡改拒绝；第二请求和异常释放检查通过。并发测试使用真实Python线程/公共锁，尚不是生产Provider/GPU optimizer并发，后者按计划交R3b验证。

独立补充反例使用真实helper：错误version、xyz形状、NaN、background形状、active SH范围均拒绝；向不存在目录保存真实失败，租约退出后可再capture；捕获本身因参数长度不一致在校验阶段失败，随后槽也能重新使用。结果保存于 `independent_checks.json`。未注入CUDA OOM或设备失败，不宣称验证CUDA故障恢复；生产复制失败仍应停止并保留证据。

## 配置与单槽的集成边界（R3b必须遵守）

当前helper提供的是**每实例租约**：生产集成应由一个共享manager实例管理全部first/exit/checkpoint/final请求，租约覆盖捕获、保存、重载和实际渲染，禁止每次新建slot绕开限流。Python调用方可以在退出with后继续持有state，helper本身无法强制释放；R3b须明确清理所有消费者引用，并用重叠请求/失败/慢消费者反例核对真实单在途及内存。当前单作业保留capture+reload两个CPU表示已计为135067640 bytes，不能把一个逻辑租约等同一份物理内存。

渲染器当前强制convert_SHs_python=false、debug=false，helper保存相应有效值，当前screen-space off和renderer源码hash在GPU小检metadata登记。`render_inputs()`恢复六类参数、active/max SH、pipe和背景，不恢复optimizer或训练统计，符合只读职责。相机标定/姿态属于本次独立相机输入，三NPZ身份已有hash；R3b仍需绑定具体事件及冻结相机支持域。

**P2接口限制：scaling_modifier保存但未自动透传。** `capture(...,scaling_modifier=2)`会正确保存2；`render_inputs()`仅返回(model,pipe,background)，renderer的scaling_modifier是额外函数参数，简单 `render(camera,*render_inputs(state))`会回到默认1。当前小检两端明确为1，故不影响已测零差，也不阻止局部集成。R3b调用方必须显式从state传该参数，或在入口明确限制为1并拒绝其他值，补非默认配置反例。类似地，renderer全局screen-space模式与源码hash不能仅记录而任意换实现重载；生产重评应核对有效配置，禁止默认为当前全局值就声称跨配置一致。此处没有要求本轮重跑GPU。

## 已有GPU证据及成本范围

本轮独立重新计算checkpoint、slam_cfg、replay manifest、renderer、三相机NPZ的SHA256，与两轮input_manifest一致；补丁、三新增文件、manifest所列全部artifact hash也一致。两份落盘snapshot均真实load/validate，内容摘要与对应results_gpu一致，每份CPU张量67533820 bytes、291094点。两轮逐帧RGB最大差及统一PSNR差均记0，输入选首/中/末0/244/487无按分数挑选；源参数/activeSH/背景/pipe被实际修改后源RGB变化0.9667，非空的独立存储验证可保留。

这些GPU数值由Coder执行，本轮未独立重渲染，避免无必要重复。它们只验证该checkpoint/配置/三相机的往返，不支持质量收益。旧12字段checkpoint仅读取渲染字段，没有给训练restore绕过门控契约。

最终复核运行实测持锁35.088ms，其中D2H34.884ms；另校验82.198ms、摘要54.034ms、保存192.456ms、重载157.913ms、恢复GPU83.017ms。锁等待50.138ms来自受控50ms占锁，不能当作真实训练分布。保存无fsync，仅关闭文件墙钟，不称持久化时延。两轮都是单次小检，不能据两次估计稳定吞吐或分位数。

资源原始采样与summary对应：最终RSS观测峰918728704 bytes、CUDA allocated峰257221120、reserved峰270532608；整卡23个50ms请求间隔样本最大750/6144MiB。整卡采样是观测下界，可能漏瞬时峰。源渲染字段与重载渲染字段同时留GPU，但无optimizer、梯度、训练中间张量、FAST-LIVO2或ROS/live负载；CPU反序列化旧checkpoint会暂读optimizer内容，已纳入RSS，不能把整个小检RSS归于快照。释放重载GPU字段后allocated回到其渲染前水平仍不是完整作业长程释放验收，当前state/source等还存活。

## 执行与交接

本轮独立执行 `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r3a.py --out output/s6/tmr_r3a_review`，退出0、4项CPU通过；独立 `output/s6/tmr_r3a_review/recheck.py` 退出0，完成附加失败反例、文件/输入hash和两份snapshot摘要核对。结果见 `results_cpu.json`、`independent_checks.json`，未发起GPU权限请求。

本轮增量仅三新文件，patch SHA256为 `3a01974e5880e7f82a3c1ddb53057d60f83ad6ec37d6d69fac1f0445d7e7d278`。读取了Coder对新文件的no-index whitespace、独立临时目录应用及源码依赖hash检查，没有将未跟踪文件的空git diff视为通过。本轮hash复核确认产物未变。

允许R3b按既定范围实现真实地图epoch、统一事件顺序、Provider逐出原子捕获和信息水位，并补所有写方共用锁/异步CUDA完成、重叠请求和超载缺测反例。缺epoch或源水位的旧checkpoint metadata为null/local label，不能用本小检epoch0冒充生产因果边界。任何复制失败立即停止/交失败证据，持锁后备只作为低速正确性诊断；不得扩大快照队列、用延后状态冒充exit或直接启动live/候选实验。R1完整默认holdout/eager replay/长期磁盘不足、H6/Q1和阶段状态保持原裁定。
