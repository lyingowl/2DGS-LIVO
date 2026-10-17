# T-MR 第一批 R0–R2 独立复审（2026-10-18）

结论：**第一批暂不整体通过，不进入 R3/R4。** R0 的统一 RGB 指标、原行 A3 检查和三值合取，以及 R2 的完整体素组拒绝、正常周期清零与模型级序列化，已有可复核的局部修复。但独立反例证明，T-M4 采纳入口仍会对缺少真实优化事件且 test 已更新的数据判 `accepted`；训练入口的 Provider 重建会覆盖刚恢复的模型与周期。应先修这两处集成阻塞，再复审。R1 在已澄清范围内可保留为部分交付，完整默认资源有界仍不足。没有质量、实时性或阶段通过结论。

本轮只读审查 AGENTS、最新 T-M review、plan §12.8.24（含 .2/.3/.4/.9/.11）、三份本轮报告、增量补丁、manifest/checks 和必要生产入口。没有修改生产代码、plan、review、paper_evidence；本报告及 `output/s6/tmr_batch1_review/` 是唯一新增审查产物。未重审已接受 T-M3，未训练、未运行八臂、未运行 GPU，未委派其他代理。

## P1：T-M4 的完整性合取仍绕过实际优化与留出零更新审计

定位：`scripts/s6_analyze_tm4_live.py:168` 的 `frame_values()`、`:231` 的 `paired_seed_checks()`；相对照，`scripts/s6_verify_tm1_acceptance.py:223` 的 A3 才检查实际优化事件及 test 更新。前者只调用通用原行身份校验；该校验允许非负的 test `n_updates`。`frame_values()` 不读逐优化事件，不核对累计更新，不要求生命周期与评测支持域完整覆盖，也没有复用 A3 的 test 零更新检查。由20张合法三元帧就可以形成 `integrity=true`，多余的非法 test 行被质量循环忽略。

独立反例通过真实 `frame_values()` 和 `adoption_checks()`：每臂/seed 有20张 train 三元帧；ctl 的 first/exit/final=10/20/15 dB，candidate=10/21/17 dB，故配对 ΔD=−1、ΔG=+1；资源、同水位规模、服务接口字段按既有合成协议齐备。同时生命周期增加 UID999、MD5=`f`×32、`split=test,n_updates=7`，并且完全没有逐优化事件文件。结果两个 seed 均 `integrity.pass=true`，最终 **`adopt=true,status=accepted,unknown=[]`**。这些服务布尔字段是合成输入，绝非实际 R3/R4 完成证据；它们仅让本反例定位到完整性检查遗漏。

影响：R0 的三值计算本身正确，但分析器没有把缺测/非法优化转化为该合取的 unknown/无效状态。A3 原注入修复不能自动保证 T-M4 不再假通过。当前旧套件没有被据此采纳，此发现不反写成实际泄漏。

建议修法与复核：抽取两入口共用的运行完整性审计；T-M4 必须核对当前运行的原始 occurrence、split、实际优化事件与生命周期总计，test 更新必须为零，跨文件 MD5↔UID 双向稳定，必要支持域 join 完整。缺优化事件为 insufficient，test 实际/累计更新为 invalid；整批无效的质量数值不得再生成已知质量 true/false。保留独立有效硬失败优先于 unknown 的规则。用当前反例分别删除 test 违规行、补齐/删掉/篡改事件，确保无缺测假通过；从实际 CLI 走全链。

## P1：R2 的模型级恢复成立，真实训练恢复被 Provider 再初始化覆盖

定位：`train_slam.py:2597` 先执行 `gaussians.restore(model_params,opt)`；随后 `:2732` 构造 `ReplayPointCloudProvider`，其 `skip_bootstrap` 仅取决于 `eval_only`（`:2741`）。`replay_bridge.py:682`–`:687` 在普通训练恢复时仍执行 `create_from_pcd()` 和 `training_setup()`。在线分支同样在 `scene/__init__.py:750` 把 `_initialized=False`，首云在 `:976`/`:1125` 进入 bootstrap，未识别恢复模型。

独立 CPU 反例使用真实 GaussianModel、真实 torch.save/load、真实 ReplayPointCloudProvider 以及磁盘 manifest/NPZ；仅复用现有 R2 测试的设备转 CPU 与 KNN fixture。恢复后模型有4点，`merge_cycle_id=8`、`merge_densify_since_call=2`、专用梯度统计和约0.1。按真实训练传参构造 Provider（`skip_bootstrap=False`），两个新云点立即取代该模型，变为 **2点、cycle=0、余数=0、统计和0**。这已证明不需要到优化循环就丢失连续状态。在线分支按实际控制流定位，未在本轮另开 ROS 复现。

这条 Provider 覆盖行为早于本次 R2，不能归咎为 R2 新引入；但当前交付承诺恢复契约，且测试只覆盖 `restore()`/调度 helper，不足以验收训练 resume。报告中“优化器外 RNG/Provider 窗口不恢复”的范围说明也不能涵盖整个 Gaussian/Adam/本轮专用统计被重建。

建议修法与复核：恢复成功后为在线/replay Provider 明确传递“模型已初始化”，保留恢复模型、Adam 和本轮统计；新输入走既定 extend/freeze 策略，eval_only 继续禁止更新。不要仅为保统计跳过所有后续输入。新增真实训练启动顺序的 CPU 集成检查，覆盖普通 resume、eval_only、非恢复 bootstrap、gate ON 旧格式拒绝；实际进入 Provider 后及第一次到期合并时，与不中断对照核对参数、Adam、统计和调度余数。无需八臂或质量训练。

## P2：FOV 与增密的可见掩膜集成边界仍会终止显式 FOV 训练

定位：`train_slam.py:3824` 的 densify/prune 在 `:3837` 调度 merge 前改变点集，却仍传入本次 render 的旧 `visibility_filter`；`:253` 在 FOV 模式调用 `_merge_candidate_index()` 校验，异常按本轮新规则上抛。真实 CPU densify 把4点变6点，随后两个门控 OFF、FOV ON 的生产 helper 收到原4项掩膜，报 `merge visible_mask has 4 entries but the model holds 6 points`。

这不是全默认必现：`use_fov_merge` 默认 false，默认 global 分支不传掩膜。显式 FOV 开启、merge 到期且同次 densify/prune 改变点数即可触发，甚至低于 `min_visible_gaussians_for_merge` 前也先校验。旧入口会捕获异常并 warn 后继续，本轮按计划取消捕获，因此可达错误现在终止训练。只测独立方法的六类 OFF 对拍，不能外推整个训练调度 OFF 等价。

计划明确要求错误掩膜显式失败，本轮不要求恢复静默 catch；该失败保护本身正确。应在后续集成前选择并记录边界：实现 densify/prune 到新点集的可见域传播并对映射回归，或在启动时明确拒绝该不支持的配置。单凭点数相等不能证明同一索引映射，prune+append 后等长也需要检查。该项不是默认 global 的单独阻塞，但限制“OFF生产等价”和“FOV可用”声明。

## R1 范围裁定及已通过的局部机制

已逐项检查真实 Provider 的 `_append_accepted_camera()`、清理入口、历史读取与训练调用点。默认 `_history=None`、优先预算 OFF 的 `_selections=None` 确实门控；ON 的磁盘 UID 索引、NPZ 原子发布、numpy LRU、逐帧重建和弱键计数确有生产实现。FrameLifecycle 由 SQLite 保存累计状态，事件逐行写出，`flush()` 流式导出；同 occurrence 多 Camera 每次读取磁盘最新值，避免旧对象覆盖新更新。固定集迭代不把完整 Camera 留在 `frame_rows`。本轮 focused 实测再次通过旧栈离窗后更新、弱释放、同UID共享计数、固定集最多一个重建相机、双限淘汰、单构造在途、真实 queue 摄入及写失败/shutdown 显式报错。

现有20000次压力曲线仅作为 Coder 已有实测核对，本轮没有重跑20000次或 GPU。隔离 OFF/fixed/history 三条的暖机后 RSS 增0/811008/1638400 bytes、无外部持有 Camera 释放及缓存双限，支持“新增历史/辅助计数回归已修复”的限定结论。真实默认 `test_every=8` 仍保留2500个 holdout Camera，RSS增48660480 bytes=46.40625 MiB，超32 MiB线；replay `_all_cameras` 仍 eager 持有原源。两者是计划已显式澄清的既有边界，本轮不要求扩大为重写支持域，但 **R1不能标完整默认资源有界通过**。CPU LRU 上限也不等于磁盘长期有界。小型 CUDA Coder 证据未由本轮独立重跑，不外推实际长程质量、吞吐或OOM安全。

R0 数值入口的13项回归本轮执行12通过、1 GPU跳过；通道不均匀误差统一约13.309932 dB，完全一致预测120 dB，空域无效；生产报告/首评/离线入口、schema、分开 mean/median/pooled、A3原冲突行、gain−9 dB拒绝、三值规则和29样本linear p10=2.8均通过。R2 11项现有CPU回归本轮全过，完整组无观测拒绝、空/全拒绝/成功周期、传播映射、真实Adam、模型级恢复和直接调度CSV均有实际调用。上述通过与本轮新增集成反例并存，不据单元回归整体盖章。

## 复核账本与交接

| 本轮执行 | 结果 / 产物 |
|---|---|
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r0.py --out output/s6/tmr_batch1_review/r0_regression.json` | 退出0，12通过/1 GPU跳过 |
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r2.py --out output/s6/tmr_batch1_review/r2_regression.json` | 退出0，11通过 |
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r1.py --focused-only --out output/s6/tmr_batch1_review/r1_focused` | 退出0，真实Provider/磁盘/弱引用focused检查通过 |
| `conda run --no-capture-output -n gs_env python -B output/s6/tmr_batch1_review/recheck.py` | 首次因既有network_gui导入创建socket被沙箱拒绝；按权限机制获批后退出0，复现上述三项边界；`counterexamples.json` |
| 本轮补丁与后继基线 SHA256 检查 | 三份补丁hash均匹配manifest；R0→R1→R2的train_slam逐次基线链吻合，`hash_checks.json` |

R0/R1 manifest 中 train_slam 当前文件hash不同是后继串行任务的预期修改，已用下一任务的保存基线对齐；R2最终文件均匹配。未把整个dirty工作树误当本轮修改，也未把既有Provider恢复缺陷误标为新增补丁。原 checks 中语法、whitespace、基线应用检查已读取，本轮hash复核不替代其历史命令。

下一步只交回 Coder 修复两项 P1 集成阻塞并补必要生产入口反例，随后独立复审。R1登记“限定路径可保留/完整默认有界不足”；FOV边界明确保留。**本批不允许直接进入 R3a/R3b/R4，不启动 R5。** 候选默认OFF、T-M3默认0.1、H6/Q1及阶段状态保持原裁定；本报告不构成论文质量或实时证据。
