# R3F1/R3F2 指标返工交付（2026-10-18）

本轮仅修 `docs/stage6/tmr_r3b_independent_review_20261018.md` 的两项P1，交独立Reviewer复验；没有推进额外R3/R4实现、live、训练、GPU套件或opencode，没有委派、commit或push。生产代码只修改 `utils/tmr_boundary.py`，原R3b报告、交付原始数据、review、plan和paper保持原样。本轮delta基于开工时当前dirty源码，不把原R3b改动重复归因。

R3F1：实际 `R3Probe._evaluate` 在调用R0 `metric_record` 前，对同一预测及GT分别clamp至[0,1]，与实际首评 `evaluate_render_metrics` 和 `training_report` 处理一致。renderer、训练loss、PSNR公式和阈值未改，NaN经clamp仍无效。真实入口CPU对拍使用实际Camera、实际_evaluate、实际PrequentialEvaluator首评CSV与training_report所有既有CSV sink，仅把CUDA输入重建/render与设备传输替换为控制输入。覆盖预测>1、<0、正常float32、完全相等、GT越界、预测NaN、GT NaN七组；有限组跨入口PSNR最大差均0 dB（要求≤1e-6），NaN组全部valid=false。原预测2反例现在R3与R0均为0.007591455527678673 dB，原约6.02267 dB偏差消失。GT NaN fixture触发既有图像身份转换的numpy cast警告，相关指标仍invalid；本轮未更改身份模块。

R3F2：新测量行在成为有效分子前，必须满足R0 schema/version、valid=true、正整数RGB元素数、有限且非负SSE/MSE、有限PSNR及SSE/n=MSE、R0 MSE floor下PSNR一致；同Camera MD5、mask hash与评测事件标识也要齐全。空域、valid=false、非有限充分统计或数值不一致均保留原始测量行，标invalid_rgb及原因，不能因列表非空而放行。

first/exit/final任一无效时三元状态为insufficient_metric，G/D字段留空；缺快照仍明确insufficient_snapshot，事件合法性及原first_after_exit/右删失等分层保留。合法三元仍用G=exit-first、D=exit-final（正D为回退），采纳median(delta_D)<0不变。原13项里的G≈10/D≈+5及G≈2/D≈−2实际CSV对拍再次通过。

逐域CSV保留无效final行；coverage将n_observed、n_attempted、n_valid_final、n_invalid_final、n_failed_attempts和n_measured分列。train40的n_measured要求合法有序、三个阶段指标都有效；单张合法final不足以占用G/D三元有效分子，另用n_valid_final如实报告。CAL21、近期/累计留出及HIST60只做该批final质量测量，因此按有效final计其分子。冻结分母及40/21/60要求均未缩小。

新增 `measurement_attempts.jsonl` 流式记录每次实际消费相机的尝试及valid/invalid/batch_failed结果。消费者在已产出一行后异常时，半批不给有效measurement输出；已尝试输入及其暂存原始指标仍在attempt文件中，失败原因和未尝试数量可复算。新机器JSON将非有限诊断数值写null并保留invalid原因，使用allow_nan=false；它们不代表0 dB。原始诊断CSV仍可见nan/inf及明确invalid状态，G/D汇总CSV不会输出NaN作为合法结果。没有删除失败帧或改变冻结清单。

新测试 `scripts/test_tmr_r3b_metric_fix.py` 首轮5/5通过，内含上述七组真实入口对拍、三阶段×八类无效输入的24组真实checkpoint CSV反例，以及部分成功、全无效、消费者异常三组批级反例。八类为NaN、空域、valid=false、Inf SSE、Inf PSNR、负元素数、不一致MSE和不一致PSNR。24组全部status不足、G/D为空，train40有效分子0；无效final也不进入n_valid_final。每组均保留events、measurements、attempts、逐域CSV和manifest，测试严格拒绝JSON中的NaN/Infinity字面量。

两帧部分成功反例：n_observed=2、n_attempted=2、n_valid_final=1、n_invalid_final=1、n_measured=1，required_for_contract仍40，整体insufficient。全无效反例为尝试2、无效final2、有效0。消费者异常反例为观察2、实际尝试1、失败尝试1、有效0；measurements没有半批final行，attempt保留该暂存指标及异常。这些数值来自实际Probe/checkpoint输出，不是预填采纳布尔值。

原 `scripts/test_tmr_r3b.py --out output/s6/tmr_r3b_metric_fix/r3b_regression` 13/13再次通过，包括公共锁/epoch、Provider真实exit、同流120→150、单slot/缩放拒绝、旧栈更新、正负D对拍及默认OFF路径。新增两P1修复不改Gaussian、Provider、FrameLifecycle、R0模块或训练脚本；没有重复无关长期资源压力或GPU。测试运行使用获批的单脚本权限，因为导入既有network_gui会创建socket；不是新网络功能。

交付目录 `output/s6/tmr_r3b_metric_fix/`：`test_results.json` 精确列出每个新fixture路径，`test_metric_fix.log`、`r3b_regression/test_results.json`、`r3b_regression/gd_contract_results.json` 保存结果；`schema.json`/`commands.json` 给出计数和复现口径，`baseline_manifest.json`/`delivery_manifest.json`/`checks.json`及独立delta patch提供源码归因和应用检查。旧review反例与旧交付文件没有倒写。本轮自测通过待原Reviewer独立复验，不自动关闭审查状态。

真实发布原点/话题映射、cloud组成及颜色来源、辅助depth和起始checkpoint信息历史仍未知；近期/累计留出仅CAL21仍属原支持域缩窄、partial，完整R3未交齐。上游队列账本、真实CUDA/ROS负载成本、6GB整卡峰值、吞吐、H6/Q1和质量候选结论均未因此通过。两P1修复仅恢复指标与无效数据处理正确性，不升级这些边界。
