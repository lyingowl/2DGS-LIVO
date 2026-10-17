# R4F4 零参数变化修复独立复验（2026-10-18）

结论：**R4F4 的P1已关闭，R4局部工具可以保留；整体准备度仍partial，不进入R5。** 原R4审查的其余裁定、sidecar A2往返证据、R1/R3与真实负载不足保持，不因此次CPU复验升级。没有GPU、训练、live或候选实验。

本轮只读审查R4F4的6文件delta、报告、manifest/checks及直接受影响的生产调用；独立输出仅本报告和 `output/s6/tmr_r4_zero_change_review/`。未修改实现、plan/review/paper、旧报告、原反例或Coder交付，未委派。原R4报告保留“当时新P1待修”的历史结论，本报告单独关闭它。

## 真实参数变化与本次调用绑定

`GaussianModel.optimizer_step()` 在公共R3锁内复用已存在的六类渲染参数before/after摘要。新调用开始即清除前次结果，异常也不会留下可复用的旧receipt；带R4上下文的成功调用生成冻结OptimizerStepReceipt，包含changed、两个摘要、run前缀+逐步唯一token、参与身份、selection父ID及iteration，保持optimizer原返回值。

真实训练在本次optimizer调用前传入当前selection/occurrence/iteration，之后把模型刚生成的receipt交观察器。claim在模型锁内要求对象身份即当前调用的原对象、尚未consume、上下文逐项相等；复制receipt/仅复制token、旧结果、重复消费和错身份/父事件均不能记更新。claim成功后CUDA event同步完成，再落独立optimizer_step_verified；changed=false写skip/no_parameter_change，不推进rgb_update_seq，其他map_epoch增长不能替代此证据。只有changed=true且原finite/effective条件成立才credit。默认OFF无R3锁路径直接委托原optimizer，不创建receipt/token/digest。

独立重跑新增6项，均通过。真实GaussianModel/Adam覆盖与原反例相同的全组lr=0、有限非零grad、六参数逐元素不变；即便随后人为令map_epoch+100，观察器仍 **0次optimizer_completed、no_parameter_change**。float32参数1e20/lr1e−10的舍入零变也为0次credit；正常lr0.01有1次credit，紧随其后的lr0新token不credit，前次/复制/重复receipt全部拒绝。optimizer异常使前次receipt失效，错误selection/参与身份不能重标签，多身份receipt不能经当前单相机观察器偷记给一帧。

本轮只把CUDA Event/current_stream替换为明确CPU顺序fixture，真实参数变化、Adam、摘要、receipt、claim和SQLite事件实际执行；不是GPU完成延迟或负载验证。独立写出的事件中changed=false对应before_digest=after_digest，changed=true正例摘要不同，核对结果见 `receipt_evidence_summary.json`。

离线完成记录必须join独立verification：changed=true、before/after不同、相同唯一token/参与身份/selection列表、先行事件时序；删除verification再重编号、复用完成token或篡改changed都不能通过。此为保留事件证据的一致性审计，沿用原报告对无独立证据/一致重写的检测边界，不声称防任意伪造。

## 受影响回归与竞态登记

本轮独立执行 `scripts/test_tmr_r4_zero_change.py --out output/s6/tmr_r4_zero_change_review`（6/6）和 `scripts/test_tmr_r4.py --out output/s6/tmr_r4_zero_change_review/r4_regression`（17/17），均在gs_env通过。原三项selection/capture/ATS修复及成熟分母/时钟/分位数控制回归仍成立；没有将synthetic realtime_pass当作实测服务通过。

Coder的R3b受影响回归首轮12过1失败、仅一次retry13/13均读取并保留，本轮没有再多次重跑求通过。失败在旧双Provider fixture：只等cloud_ingest_seq=2后立即断言pending=None，实际尚保留原pending cloud。源码确实在offer/ledger.admit先推进seq，再在同一Provider临界区清pending；测试在锁外读seq和pending，存在可见时序窗口。该解释有代码与失败位置支持，但一次retry不能证明长期并发稳定，也不将其写成已完全解决。此次delta没有修改旧R3b测试/Provider或放松assert，与局部receipt修复的归因分开。

## 基线、完整性和后续

独立核对最终delta patch SHA256 **beccbc049724c6eb350b8278226ec9e4ba8d90e8de16ff458270f164d6c6a040**、6个交付文件和所有列明artifact均匹配，见 `hash_checks.json`。四个修改文件的开工副本保留，原R4 patch及309项artifact重新核hash全部未变；没有覆盖原A2、原零变化反例或当时审查记录。Coder的语法、whitespace和dirty基线实际应用检查已读取。

当前没有待关闭的R4F4机制P1，可继续按既定范围整理局部测量准备度与缺口。真正运行前仍需外部发布前ready握手、冻结source/bag映射及完整source→receive账本；ATS无法观察的去向继续unknown。R3初始信息历史、cloud/颜色/depth来源及完整留出支持域仍partial，R1完整默认长程资源仍不足。真实CUDA/ROS优化发布负载、全组件6GB资源和OFF/ON成本尚未测，后续须按原授权边界另行验证，不能为补证自动启动pilot。

此复验只关闭“非零梯度误作真实参数变化”的局部问题；不升级实时性、质量、H6/Q1、R3/R4整体通过或阶段状态。
