# R3F1/R3F2 独立复验（2026-10-18）

结论：**本轮两项P1关闭，允许按原计划进入R4的小型工具/指标补交。** R3完整交付仍partial，真实来源、上游账本、完整支持域和CUDA/ROS负载证据没有因此通过；不启动训练、GPU套件或pilot，也不改H6/Q1与阶段状态。

本轮只复验原R3F1/F2及直接受影响边界，读取当期报告、delta源码/测试、manifest/checks及必要产物。生产修改只在 `utils/tmr_boundary.py`，原R3b生产文件和旧报告保持原样。本Reviewer只新增本报告与 `output/s6/tmr_r3b_metric_fix_review/`，未改实现、plan/review/paper、旧反例或Coder交付，未委派。

## 原反例重跑与R3F1裁定

R3实际 `_evaluate()` 在metric_record前clamp预测及GT至[0,1]，与R0首评和training_report一致，没有改renderer、loss、PSNR公式或验收误差线。独立复制原Reviewer复算脚本到新目录执行，旧脚本/旧证据未改写；原RGB=2反例现在 **R3=R0=0.007591455527678673 dB，差0**，先前约6.02267dB偏差消失。

另独立重跑新测试的7组真实入口对拍：预测>1、<0、正常float32、完全一致、GT越界、预测NaN、GT NaN。实际执行 `_evaluate()`、PrequentialEvaluator首评CSV与training_report各既有CSV sink；只替换CUDA输入重建、render与设备传输。有限组的跨入口PSNR最大差全部0，NaN组各入口valid=false，完全一致按R0为120dB。GT NaN触发既有身份转换的numpy cast警告，指标未被当作有效；本任务不修改身份模块。R3F1关闭，仅为相同预测的CPU入口一致性，未做实际rasterizer质量验证。

## R3F2裁定与覆盖分母

原Reviewer三阶段NaN反例均由 `ordered/G或D=nan` 改为 **`insufficient_metric，G/D为空，train40 n_measured=0`**。无效first/exit时合法final仍单列n_valid_final=1、n_incomplete_triplets=1；无效final时n_valid_final=0、n_invalid_final=1。没有把合法final数量与完整G/D三元分子混用，也没有缩小40张要求。

新增校验实际覆盖schema/version、valid、RGB元素数、有限非负SSE/MSE/PSNR、SSE/n与MSE一致、PSNR与R0 floor一致及图像/评测标识。独立重跑三阶段×8类24组实际checkpoint反例：NaN、空域、valid=false、Inf SSE、Inf PSNR、负元素数、矛盾MSE及矛盾PSNR。全部G/D为空、状态不足、train40有效分子0。非法原始measurement/逐域CSV保留原因；机器JSON中的非有限诊断数值核实为null，未冒充0，严格JSON解析未见NaN/Infinity字面量。

批级反例也独立通过。两帧部分成功为observed=2/attempted=2/valid_final=1/invalid_final=1/n_measured=1；全无效为attempted=2/invalid_final=2/有效0。消费者已产生一行再抛异常时observed=2/attempted=1/failed_attempts=1/有效0，measurement无半批final行，独立attempt流仍保留已尝试身份、暂存指标和失败原因，第二帧未被伪称已尝试。冻结集合/required_for_contract仍40，整体不足。CAL21、近期/累计及HIST按其有效final测量分子统计；train40额外要求合法顺序和三阶段有效，计数语义明确。R3F2关闭。

原13项R3b控制回归本轮再独立执行13/13通过；合法CSV仍 **G=exit−first、D=exit−final**，G≈10/D≈+5与G≈2/D≈−2的正负例保留。锁/epoch、slot、真实exit、旧栈更新、双目标调度的既有控制证据没有被指标修复改写为真实生产负载证明。

## 复验账本及归因

| 本轮独立执行 | 结果与产物 |
|---|---|
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r3b_metric_fix.py --out output/s6/tmr_r3b_metric_fix_review` | 退出0，5/5；7组真实入口、24组非法阶段及批级反例；`test_results.json`、`test_metric_fix.log` |
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r3b.py --out output/s6/tmr_r3b_metric_fix_review/r3b_regression` | 退出0，13/13及合法G/D正负CSV |
| `conda run --no-capture-output -n gs_env python -B output/s6/tmr_r3b_metric_fix_review/recheck_original.py` | 退出0，原范围/三阶段NaN反例；`original_counterexamples_after_fix.json` |

新增脚本及原反例副本首轮导入既有network_gui socket被沙箱拒绝，按权限机制获批重跑；未运行网络服务、GPU或训练。上述命令本身的测试结果以获批后的执行为准，首次环境失败未隐藏。

独立hash核对保存于 `hash_checks.json`：当前delta patch SHA256 **ca1fe04601bbe9e8c17cfa86f8e56d696c0bc8ac70c47b3a9af044eef02531d3** 与manifest一致，3份交付文件及列明artifact全部匹配。Coder的语法、dirty基线应用/内容一致性、前轮依赖未变检查已读取；未把整个工作树改动归于本轮。

## 后续边界

此次没有发现阻止R4局部工具/指标补交的未关闭P1。可继续完成上游输入账本、计时/服务验收器与PLY等原计划小型验证，缺真实数据时明确不足，不为补证直接训练或启动pilot。R3的真实publication mapping、cloud/颜色/depth组成来源、起始checkpoint历史、完整近期/累计留出支持域仍未交齐；CAL21缩窄支持不能当原R3通过，Provider观测ledger不能当上游输入守恒。R1完整默认holdout/eager replay/长期磁盘资源不足、R3b无实际CUDA/ROS训练负载、6GB峰值与吞吐未测等边界继续保留。R4完成后仍须独立复审，R5不获本报告自动授权。
