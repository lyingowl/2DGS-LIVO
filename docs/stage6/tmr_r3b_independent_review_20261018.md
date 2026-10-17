# R3b 局部集成独立复审（2026-10-18）

结论：**R3b 暂不通过，先修两项 P1 指标/无效数据处理缺口，再复验。** 13项控制回归本轮独立重跑全过，支持局部事件、共锁、快照和双目标调度机制；新增反例仍证明真实R3评测入口与R0的输入归一化不一致，以及无效指标被写成ordered并计入测量覆盖。不能据13项通过整体接受R3或进入pilot。真实来源、水位和完整留出支持域仍partial，分别按下文边界补证；本轮不扩大到R4实现或GPU。

审查读取plan的R3契约、当期报告、当前增量patch、delivery_manifest/checks/schema/artifact_index及必要生产入口。本轮只新增本报告和 `output/s6/tmr_r3b_review/`，未修改代码、plan/review/paper、原报告或交付产物。未训练、未重跑GPU/旧阶段，未委派。

## P1：R3真实评测入口漏掉R0固定的RGB输入范围处理

定位 `utils/tmr_boundary.py:280` 的 `_evaluate()`。它直接把 `render(...)["render"]` 和GT交给 `metric_record()`；R0生产首评 `utils/prequential_eval.py::evaluate_render_metrics()`、训练 `training_report()` 则先clamp预测与GT至[0,1]。`metric_record()`统一SSE/MSE/PSNR公式，按约定接收已满足范围的float RGB，本身没有负责统一clamp。相同公式不能抵消不同输入预处理。

独立反例实际执行 `_evaluate()`，仅将GPU渲染输入重建与render替换为CPU fixture，给出同一预测RGB=2和同一真实Camera GT；同时调用实际R0首评入口。得到 **R3 PSNR=−6.015078120845212 dB，R0=+0.007591455527678673 dB，差−6.02266957637289 dB**，R3仍 `valid=true`。生产renderer直接返回rasterizer的raw rendered_image，没有输出max=1保证，因此这不是要求损失函数改算法的假设反例；SH/RGB超范围时可达。当前控制评测从sigmoid opacity构造RGB，恰好只覆盖[0,1]，故13项不会发现。

影响：新first/exit/final与R0既有首评、训练/终评入口可能再次产生跨入口数值偏差，也使R3a已验证的clamp往返口径没有完整传入R3b。此前R3b未运行真实CUDA场景，不能认定实际已有多少帧受影响。

建议修复与复验：在R3真实评测入口复用R0相同的预测/GT范围处理；保持renderer、训练loss和统一PSNR公式不变。通过实际 `_evaluate()`、实际首评与 `training_report()` 的同预测反例对拍，至少包含>1、<0、正常范围、完全一致和非有限元素。按R0数值误差线验证，不只给手写metric_record对拍。CPU即可，无需场景训练或GPU套件。

## P1：无效first/exit/final仍被记为合法三元并参与覆盖

定位 `utils/tmr_boundary.py:294` 的 `batch()`、`:398` 的 `checkpoint()`，尤其 `measurement_status`赋值、coverage选择和`:460`的G/D生成。batch对 `metrics.valid=false` 只写 `invalid_rgb`，仍将该row返回；checkpoint只检查first/exit列表非空及final key存在，不检查valid、有限SSE/PSNR或measurement_status，随后标ordered并计算G/D。coverage也只检查key是否有row，将无效final计为 `n_measured`。

独立反例使用真实R3Probe、FrameLifecycle、archive、快照与R0 metric_record；同Camera经历entry→first selection→真实exit→checkpoint，仅将某一个阶段的预测置NaN。三种情况都写出 **`status=ordered`**：无效first的G=nan；无效exit的G/D均nan；无效final的D=nan。无效final依然令train40的n_measured=1。本fixture只有1张，整体coverage因40张门槛仍不足；该事实不减轻“无效行占用有效分子”的缺陷，也不把本例描述成已经整体coverage通过。产物 `invalid_metric_counterexamples.json` 附实际CSV目录。

影响：违反计划“无效数据/快照不给G/D、缺测不凑覆盖”的机制验收。R0采纳器另有finite检查，本轮没有证明它因此误采纳；但R3自己输出ordered、NaN和有效测量分子已经不正确，后续分析不应依赖上游字段自行猜有效性。

建议修复与复验：保留无效原始行及失败原因，但在first/exit/final任一无效时输出明确不足状态、G/D留空，不允许ordered；覆盖分别报告观察/尝试/有效数，无效final不进入有效测量分子。不得删帧改冻结分母，也不得仅过滤NaN后仍声称完整。补三阶段独立无效、部分成功、全无效和消费者异常的实际CSV断言，确保既无半批冒充成功，也不把失败行静默丢失。JSON若仍保存NaN必须明确其诊断用途，不能将其作为合法机器接口数值。

## 本轮可保留的局部机制及D方向

本轮独立执行 `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r3b.py --out output/s6/tmr_r3b_review`，退出0、13/13。调用真实Camera/Provider线程、GaussianModel/Adam、FrameLifecycle与archive，设备分配/传输和KNN按已有CPU fixture重定向；未执行CUDA rasterizer。控制fixture显示旧栈离窗后继续更新满足at_exit=1、after_exit=1、total=2；first_after_exit、never_selected、right_censored和selected_without_update分开记录。批锁阻塞真实prune，批内epoch/digest/点数一致；进程共享slot与非1缩放拒绝、消费者失败后释放均有实际验证。

代码检查确认ON采用公共RLock，camera入窗/逐出按map→camera→lifecycle顺序，FrameLifecycle observer在真实事件锁内调用。first记录在训练锁内且在该帧optimizer之前；optimizer完成同步、RGB序号和生命周期更新在同锁内。公共Gaussian写方法与optimizer诊断共锁，内容摘要识别包括.data写入的有效变化；OFF直接委托旧optimizer而不做摘要。没有在本轮执行完整train_slam CUDA迭代，不能将这些接口反例升级为实际全负载锁时延/死锁压力证明。优化器完整CPU摘要和SQLite摘要的同步成本必须进入后续账本。

同流双Provider控制输入119.9→120.1→150.1验证一侧未到不拍、原pending精确保留、120后推进150并重试、150后拒绝继续模型变更、缺通道预算截止不足。publication mapping/组成metadata缺失实际拒绝，不从包尾/均值伪造；unknown辅助深度在优化入口skip。上述只针对Provider观测边界，不能证明上游队列目标前消息已清点或两个真实运行信息量相同。流结束恰无越界下一条消息时的不足行为已明确，不回填快照。

当前增量D已纠正为 **D=exit−final，G=exit−first**。独立重跑实际checkpoint CSV正负例分别为G≈10/D≈+5和G≈2/D≈−2，与R0冻结方向一致；没有改采纳阈值。当前patch/hash、schema、gd_contract_results和artifact_index核对一致；前版错误patch/fixture明确superseded并保留，未取其CSV参与本轮判断。

## 仍为partial的证据与下一步

真实bag发布原点/话题映射、cloud组成及颜色来源、辅助depth来源、起始checkpoint历史均未知，模板也明确null/空；本轮只能接受“unknown会拒绝/降级”的控制实现，不能接受真实严格水位完成。近期/累计留出目前仅CAL21，属于原R3支持域缩窄；它应继续记R3未交齐，不能靠已有小集合覆盖率替代。上游接收/同步/丢弃及目标前待处理账本、服务计时与PLY属于R4后续；真实来源证据可以在该阶段调查，但没有来源时继续不足，不自动填header时间或要求重训。

R1既有holdout/eager replay/长期磁盘边界不变；本轮没有20000次资源重验。source字段齐全只表明fixture有声明，`strict_sensor_boundary`仍unverified。R3a单图地图GPU往返零差可沿用原限定范围，不能替代R3b真实CUDA消费或6GB训练负载/吞吐测量。

下一步先让Coder仅修上述两P1并补实际入口CPU反例，再独立复验；当前不建议在未修指标正确性前推进R4生产集成。两P1关闭后可考虑R4局部测量实现，同时保持R3完整支持域/真实provenance未交齐的状态；这不等于整体R3通过，R5/pilot仍不执行。

## 复算与交付完整性

独立附加命令 `conda run --no-capture-output -n gs_env python -B output/s6/tmr_r3b_review/recheck.py`：首次因真实训练模块导入的既有SIBR socket被沙箱拒绝；按机制获批后退出0，保存上述范围偏差和三阶段无效指标反例。`manifest_checks.json`记录当前9个交付文件与列明artifact全部hash吻合；patch SHA256为 `9cc4764db21aa91b1b68348e1a0765284ec9c9695db6b72cac6eac53605b156e`。Coder基线应用/checks已读取，补丁按开工dirty快照生成，未把工作树全量diff归因于本轮。

本轮没有重复所有受影响回归：报告所列R0/R1/R2/首批/R3a结果是Coder已执行结果，未改写成此次独立执行。13项与新增反例并存，足够形成当前停止点。H6/Q1、候选默认OFF、reset0.1、阶段状态、质量和实时判定保持原裁定。
