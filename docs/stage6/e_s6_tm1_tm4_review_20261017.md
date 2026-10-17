# T-M1～T-M4 最新交付独立审查（2026-10-17）

审查对象为 `7caadbc..630f0f9` 的交付，重点是 `c9a5efa`（T-M1）、`de2f66b`（T-M2）、`b544f64`（T-M3）、`f0a189d/44f4d51`（T-M4）及两个补充提交。依据为 `plan.md` §12.8.23.0–7、四份 Coder 报告、生产代码、`output/s6/tm*` 原始产物和8份已归档 live 原始记录。10月16日研究报告属于较早证据，不能用其中“生产默认仍为0.01”的描述覆盖现在的0.1实现。

本轮独立执行四个CPU复算器、11文件语法检查、录制/点云/关键帧计数测试，以及使用生产方法的CPU反例；未重跑ROS/GPU，未修改算法、计划或既有实验原始产物。审查脚本、反例和复算JSON放在 [tm_review_20261017](tm_review_20261017/)。

## 交付结果与裁定

| 任务 | 可以复核的交付 | 本轮裁定 |
|---|---|---|
| T-M1 | 完整/逐帧评测、生命周期、MD5身份；488帧checkpoint恢复重评最大差0；旧replay 427 train/61 test，实际留出零更新 | 测量工程进展可保留；A1仅事后替代口径，A2尚无PLY往返，A3验证器存在假通过，不能写原冻结A1–A3全部通过 |
| T-M2 | 屏幕剪枝由0变为32549/31833；mergegate/radiigate相对ctl中位数差为−0.265/+0.322、−0.348/+0.049dB | 保留两个开关默认OFF及不采纳决定；机制实现尚有契约偏差，未完成指定离窗回退指标 |
| T-M3 | 同21张CAL图像的post-prune配对收益+3.970/+4.146dB，recovery +6.239/+5.982dB；留出侧同向 | 接受当前Dynamic01 replay范围内把在线入口默认值提高到0.1的窄结论；长程与跨场景仍未验证 |
| T-M4 | 8次真实live、三元交集1帧、二元交集24帧；三个候选均未满足当前统计采纳规则 | 维持暂不采纳；撤回充分实时、FIFO退化及离窗预算的过强解释，主质量读数在统一指标后重算/重测 |

T-M3使用相同PSNR公式比较两臂，未受到下面T-M4跨入口公式混用的直接影响。CAL21的21张固定帧在本套件里全是后端RGB留出帧，“CAL21全窗口”应改为“CAL21固定留出审查集”；它不代表当前窗口训练拟合。整个test集合在2999/3101/3400/5000步为53/55/60/61帧，跨阶段曲线需固定交集53帧；同一阶段两臂配对是可比的。CAL21仍是开发选择集；辅助点云未来信息和ACC40独立性边界沿用现行计划，不把本轮提升写成正式Q1通过。

## P1：T-M4首次评测与终评使用不同PSNR公式

`utils/prequential_eval.py:180–192` 的 `subset_psnr()` 对RGB全部有效元素先求一个MSE，再取log；`train_slam.py:2045`附近的逐帧评测调用 `utils/image_utils.py:18` 的 `psnr(image, gt).mean()`，输入是CHW，因此先分别计算三个通道PSNR再平均。`scripts/s6_analyze_tm4_live.py:163–183` 将前者作为 `v_first`，后者作为 `v_exit/v_final`，直接相减形成 `gain/retention_proxy`。这两个定义在RGB通道误差不等时不相同。

CPU反例使用完全相同预测，三个通道MSE分别为0.01/0.04/0.09，首次入口得到13.309932dB，终评入口得到14.812325dB，**不发生任何更新也会出现+1.502393dB的假增益**。证据见 [metric_counterexample.json](tm_review_20261017/metric_counterexample.json)。该差值随图像/模型变化，不能假设在臂间相减自动抵消。

所以当前T-M4的±0.x～1.x dB主统计量不能直接解释成拟合或保持收益。应先冻结一种PSNR公式，并让所有首评、窗口、固定集、最终重评入口一致。已有CSV未保存通道MSE或首评渲染，无法从单个dB值精确逆推出另一个定义；应保存首评误差充分统计或首评地图快照，再复测受影响读数。T-M3同入口臂差、T-M2同入口臂差可保留，本项不推翻它们。

## P1：零队列满丢帧不证明端到端实时

`ros_bridge.py` 的新计数只覆盖同步后的入队与queue-full丢弃；`scene/__init__.py:350–371`仍主动flush至最新帧。8组在各自 `[T1,T1+145s]` 的身份日志中，flush分别为：ctl 59/68、prio5 75/52、hr10 91/84、wrefresh 61/65帧；同时有2294–2334个low_motion过滤事件。低运动过滤是策略行为，不能全部算作性能损失，但必须与超载丢弃和flush区分。

`1-dropped_queue_full/offered=1`只能证明同步后的队列交接没有因满而拒收，不能证明每张输入得到及时处理、后端优化质量跟得上，或不存在上游同步丢失/端到端延迟。即使加上本轮flush，丢弃率也未必超过10%，本审查不据此反判所有臂“不实时”；要求把现结论收紧为“queue-full交接门槛满足，端到端实时性未验证”。

分析器实际上用第一和最后一个窗内周期样本相减，覆盖约140s，报告却把约2790的offered数除以145称19.2Hz；原JSON `offered_hz` 应按实际elapsed计算。首尾未覆盖的区间也须登记。§12.8.23.7的丢帧门槛替代了§12.8.23.4的p10门槛，改变了衡量对象，即使先于数据登记也应明确为协议修订，不能称完全没有改变判据含义。

p10的实现还有下标错误：29个样本时 `int(0.1*n)-1`取第2小值，nearest-rank应取第3小值，NumPy线性分位数是第3与第4之间。本轮Coder八组p10为0～0.2；独立复算nearest-rank为0～0.6，线性分位数为0～1.08。详见 [raw_counts.json](tm_review_20261017/raw_counts.json)。修正后尾部仍非常低，不会由此形成通过证据。wall评测占用的是实际在线预算，包含它的p10有效描述了观测到的停滞；不能因为不利或区分度低就只保留中位数。需另报探针成本、延迟和无探针对照，再设计低开销测量。

## P1：在线wall评测没有冻结同一地图快照

`training_report()`逐个相机取得/释放 `gaussians_lock`（`train_slam.py:1927`附近），PointCloudProvider可在相机之间扩图。同一 `wall30`/同一iteration的 `n_gaussians` 在ctl s0从25899变化到27021、s1从17878变化到20583；其余臂也变化。`eval_frames.csv`没有逐帧map epoch、逐云摄入水位及实际评测时刻，行内读出的点数也不保证与锁内render瞬间完全一致。

因此当前wall组不是同一冻结模型对固定集合的评测，期间还持续到达新观测。分析器把最后一个窗内wall分数命名为 `v_exit`，实际可能早于逐出若干秒，甚至早于该帧首次选中；只筛 `entry<=iteration<=exit`，没有要求 `first_selection<=wall`。单个周期内窗口和模型的变化也无法仅用iteration排序区分。

保留本轮wall日志作在线观测，勿称同一时刻同一模型的离窗快照。需要直接在逐出事件取分，或冻结地图/复制只读快照并登记其时间、epoch与摄入边界。提高wall评测密度会增加停滞，不能自动解决这一问题。原协议的约120s共同发布进度、近期与累计留出、HIST-FROZEN固定历史集也未在T-M4正式分析器中成为完整可审查输出；不能仅以替换后的二元总变化交付这些独立指标。

## P1：预算和FIFO机制解释与实际记录不符

报告表4称 `frame_lifecycle.csv.n_updates` 是“离窗时”更新数，但这列在每次后续优化仍继续累加。8组已逐出帧中有210–350张的 `last_iter_seen > exit_iter`。用 `prequential_outcomes.csv` 的每个 `optimized` 事件按 `iteration<=exit_iter`重算：

| 臂 | 真正离窗前更新均值 s0/s1 | 报告使用的最终更新均值 s0/s1 |
|---|---|---|
| ctl | 3.602 / 4.069 | 4.267 / 4.735 |
| prio5 | 3.725 / 3.829 | 4.476 / 4.570 |
| hr10 | 3.019 / 3.026 | 4.004 / 4.032 |
| wrefresh | 3.877 / 3.863 | 4.338 / 4.390 |

这会改变对预算转移的描述，尤其prio5 s1相对ctl的离窗前更新均值实际上下降。应在exit事件冻结独立计数，同时保留最终总计和离窗后计数。`exit_iter-entry_iter`是优化迭代数，不是墙钟驻留时间；不同臂吞吐不同，不能直接按比例写“窗内停留延长/缩短百分之几”。

`wrefresh`按exit_iter排序的相邻frame_uid发生84/79次倒序，ctl两组均为0，证明live逐出策略确实偏离FIFO。少数早期UID顺序和最终更新均值接近不足以判定“近似退化成FIFO”。可以保留“该策略未满足质量/开销采纳规则”，需删去已证实FIFO退化的机制结论，或先预定义顺序距离和驻留分布指标。

`prio5`实现也只在旧 `viewpoint_stack` 内找最新欠选择相机（`BudgetAllocator.forced_index()`，`train_slam.py:175–181`），取出后立即pop；当前Provider新到帧未进缓存栈时，它无法立即获得优先级，也不能保证连续/累计5次选择才让出预算。CPU原方法反例在当前窗口含uid0/1、缓存只含uid0时仍选uid0。该臂可以称“缓存栈内新帧偏好”，但不足以否定原设想的入窗前5次强制优先策略。

## P1：默认关闭测量仍无界保存历史相机

`scene/__init__.py:527`在每次接受训练帧时无条件 `_train_history.append(cam)`，与 `--final_reeval`、`--history_replay_every`、`--frame_lifecycle_csv` 都无关。列表持有完整Camera强引用，deque逐出后不能释放其RGB、深度和设备变换。`train_slam.py:3170`的预算选择计数字典也默认不断增长。

所以“门控全OFF行为不变”目前只覆盖采样与点数轨迹，没有覆盖资源生命周期。在320×240下单张float32 RGB约0.879MiB，有float32深度时另约0.293MiB；长期在线会随接受帧数线性增长，而非保持32帧滑窗资源边界。具体GPU/CPU归属依相机与depth tensor设备而定，本轮未做长程显存/RSS实验，不能声称已经发生OOM。

应只在历史功能开启时维护受控历史，采用有上限的CPU缓存或从replay读取图像，逐出后释放非必要深度/设备状态，并对默认OFF做长时内存回归。该项是实际生产默认路径的资源回归，不能由“不生成新CSV”证明没有新路径。T-M1 A1的事后替代通过不能替代这项检查。

## P1/P2：T-M2统计门控尚未完整满足冻结契约

计划要求denom=0点所在体素组整组拒绝合并。实际 `_merge_close_points_impl()`在分组前删去无观测候选（`scene/gaussian_model.py:838–843`），剩余已观测点仍可能合并。CPU直接执行生产方法，在同一体素内两点有观测且低梯度、一点无观测，仍生成1个合并点并删除前两点；证据见 [code_counterexamples.json](tm_review_20261017/code_counterexamples.json)。当前U2仅测整个组都无观测，漏了混合组。

专用梯度统计只在成功append合并点时经 `reset_merge_stats=True`清零；候选为空、全部高梯度拒绝或数量不足时直接return，没有按“合并执行后清零”的固定窗口语义重置。其统计可能长期累计，历史高梯度持续阻止合并；“几乎不再合并”不能全部归因于当前有效梯度阈值。`capture()/restore()`还没有保存/恢复新统计，开门控断点恢复不延续同一统计状态。应明确每个统计周期、整组拒绝规则和resume契约，再补对应反例。

已有屏幕剪枝触发和不采纳结果保留；不能据此写两门控实现完整通过，或把radiigate仅同图3000→5000差值当作计划要求的离窗→终评。T-M4没有开radiigate，也不能替它补交该指标。合并量没有直接计数，“合并几乎不再发生”目前只受模型规模的间接支持；“新增剪枝源是净损失”也超出两个seed质量差异可支持的范围。

## P1/P2：验证器存在可执行假通过，A1–A3需分级登记

T-M1 A2实际从 `chkpnt5000.pth`恢复，488帧PSNR差0可以接受为checkpoint往返；冻结判据要求最终PLY重载，当前没有执行，不能用此取代PLY序列化验证。A1原points逐行等价不成立，事后替代条件和GPU非确定性已经披露，应保留为描述性等价性证据，未经独立裁定不写原判据通过。

A3先把生命周期行折成 `MD5 -> 最后一行`字典，再从同一字典分别取train/test交集；这种交集按构造永远为空。独立向临时副本加一条与train帧同MD5、split=test且updates=0的冲突行，`check_a3()`仍返回 `pass=true`、intersection=0，见 [a3_counterexample.json](tm_review_20261017/a3_counterexample.json)。原始旧replay本轮未发现实际泄漏，本反例证明的是验收器不能捕获它。应先在原始行上检查重复与split冲突，再比较映射覆盖率、优化事件与最终预算计数。

T-M4 `adopt`表达式只检查主统计量不劣、p10、显存和实时门槛（`scripts/s6_analyze_tm4_live.py:336–340`），虽然上文计算 `gain_not_below_ctl`，在triple模式却没有将它纳入最终合取，严格回退改善条件也未原样执行。合成20帧triple反例：ctl gain=10/regression=−5，候选gain=1/regression=−4，两个seed均让入窗增益下降9dB，其余门槛相同，分析器却给 `adopt=true`。见 [adoption_counterexample.json](tm_review_20261017/adoption_counterexample.json)。本次真实数据走pair替代分支且全部不采纳，这个缺陷没有造成已观测候选被错误采纳；修复前不能复用该脚本作下一轮验收。脚本也没有把禁止扩图的硬约束纳入adopt，hr10当前是靠其他失败项被淘汰，二者应区分。

## 建议的收口顺序与剩余边界

先修测量公式、默认无界历史、验证器及采纳逻辑，补混合观测组和统计重置/resume契约；这些低成本问题解决前不追加同规格8次GPU实验。随后冻结地图评测与信息水位、真正exit时点分数/预算、输入接收/同步/flush/过滤/优化各层计数和延迟，重新裁定实时门槛的对象。再讨论固定派生bag、历史重放与新帧优先的独立在线对照。固定派生bag有助于控制前端位姿和输入，但后端取帧仍受flush/过滤/调度影响，不能保证自然产生相同接受集；“必须使用派生bag才可配对”过强。

T-M3支持的默认0.1保留，不恢复已证实的重置冲突。T-M2和T-M4都保持候选默认OFF，当前不采纳不等于策略已被可靠证伪。已有人工静态/动态分层与10月16日续训结果仍是探索诊断；T-M1～4没有补齐独立纯静态序列、充足近期留出或跨场景验证。

本轮不改 `plan.md`、H6、阶段6/7/8状态，不写入 `paper_evidence.md`。依据是当前计划对这轮诊断的边界；本审查仅将可保留数值、实现问题和下一次验收前置条件提交Planner。

## 复核命令与产物

```bash
python scripts/s6_verify_tm1_acceptance.py --out /tmp/tm_review_tm1.json
python scripts/s6_analyze_tm2_ablation.py --out /tmp/tm_review_tm2.json
python scripts/s6_analyze_tm3_reset_check.py --out /tmp/tm_review_tm3.json
python scripts/s6_analyze_tm4_live.py --out /tmp/tm_review_tm4.json
python docs/stage6/tm_review_20261017/recompute.py
python docs/stage6/tm_review_20261017/adoption_counterexample.py
conda run --no-capture-output -n gs_env python docs/stage6/tm_review_20261017/code_counterexamples.py
PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub conda run --no-capture-output -n gs_env python scripts/test_recording_counters.py
```

四个原复算器的JSON另存 `recomputed_tm1..4.json`；它们复现的是Coder统计，不能作为消除上述测量问题的证明。自定义CPU复核保存 `raw_counts.json`、三个验证/公式反例与 `code_counterexamples.json`，没有改动原始数据。语法检查通过、三项recording counter测试通过；未复跑依赖CUDA的身份/合并完整单测，也未宣称本轮重新测得PSNR或实时性能。
