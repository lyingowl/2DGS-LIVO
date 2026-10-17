# R4F4 真实参数变化与优化完成记账修复（2026-10-18）

Reviewer原反例证明：真实Adam全参数组lr=0、有限非零梯度，六参数逐元素不变且R3 epoch不变，原R4 observer仍推进rgb_update_seq。该P1已做局部修复和CPU自测，交独立复验；真实ROS/CUDA训练负载与R4整体准备度仍partial，不升级实时性、R3或R5。

本轮在已冻结R4交付之后新建 `output/s6/tmr_r4_zero_change_fix/`，保存四个修改文件开工副本/hash/dirty状态；只改 `scene/gaussian_model.py`、`utils/tmr_flow.py`、`train_slam.py`、`scripts/test_tmr_r4.py`，新增 `scripts/test_tmr_r4_zero_change.py`和本报告。旧R4报告、A2、patch及309个原artifact全部hash未变，核对见 `original_delivery_unchanged.json`。未改plan/review/Reviewer反例；没有GPU、训练、A2重渲染、opencode或提交。

R3 `GaussianModel.optimizer_step`已持锁计算before/after六类渲染参数摘要，本轮直接复用这两个摘要，不重复计算或增加GPU地图副本。带R4上下文的调用产生冻结 `OptimizerStepReceipt`：真实changed、摘要、run唯一前缀+逐次step token、参与身份、selection父事件和iteration。新调用执行前即使随后失败也使上次receipt失效。optimizer_step原返回值保持原样，训练从该次模型内部结果取得receipt；默认OFF无R3锁路径直接原optimizer.step，不生成token/receipt/digest。R3诊断ON的摘要成本仍原样存在，本轮不宣称≤5%。

R4 observer先调用真实模型 `claim_optimizer_receipt`，要求receipt对象本身就是当前调用产生的冻结对象、未消费，身份/selection/iteration完全一致；仅复制token文本、复制整个receipt对象、复用前次结果、重复消费或将单帧结果换标签都拒绝。claim成功后记录并同步CUDA event，落独立 `optimizer_step_verified` 保存真实changed与摘要/父链；只有changed=true、有限loss、有效有限非零梯度同时成立才产生optimizer_completed并推进rgb_update_seq。changed=false记skip/no_parameter_change且不推进seq。不同拓扑/点云引起map_epoch增长不替代optimizer变化。前向选择与有效梯度仍沿用现有单相机训练入口；多身份receipt不能通过单相机observer静默记给一帧，离线schema支持逐参与身份父join，真正多梯度batch若未来加入须明确传完整上下文，当前不假称已支持。

离线完整性新增完成事件→独立optimizer_step_verified父join，核对changed=true、不同before/after摘要、唯一step token、身份/selection列表、事件顺序及一次完成token。没有新receipt的旧R4事件只能作为缺新契约的旧证据，不补造本次验证。原17项合成服务fixture新增明确标为fixture的独立receipt行，真实GPU observer CPU次序测试明确仍是stand-in；真正参数变化证据来自新增真实GaussianModel/Adam测试。

新增 `final_verified/test_results.json` 6项全部通过，主体0.430s。实际CPU Adam覆盖全lr=0；float32参数1e20、lr=1e-10可表示舍入零变；正常0.01更新正例；changed→lr0连续不同token；前次/复制/重复receipt；selection/参与身份错配；故意optimizer异常前次失效；无R3锁默认OFF原返回值与不生成receipt。零变测试还人为增大map_epoch，仍不计更新。离线删verification并重编号、复用完成token和changed=false也不能服务通过。只替换CUDA Event/current_stream以验证record→synchronize→credit次序，真实Adam/参数摘要/receipt/observer/ledger实际执行；本轮没有真实GPU完成时间结论。

受影响R4 17项回归通过，输出在 `r4_regression/`。R3b首次沙箱导入既有network_gui创建socket失败；获批回归12过/1失败，原双Provider测试等待cloud_ingest_seq达到2后立即断言pending已清空，观察到pending尚在。该seq在Provider offer中先更新，pending随后清空，存在测试可观测时序窗口；本轮未改Provider/旧测试，不将其伪称已确证的新生产缺陷或完全解决。仅复跑一次后13/13通过（`r3b_regression_retry`，0.653s）；首次失败完整保留，独立Reviewer可据此判断竞态。新增脚本两次因socket导入受沙箱限制退出1，均按权限获批重跑，不将环境失败算测试通过。

实际命令与退出码见 `commands.json`。最终新增检查为 `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r4_zero_change.py --out output/s6/tmr_r4_zero_change_fix/final_verified`，获批沙箱外CPU执行退出0；R4回归17项退出0；R3b受影响回归最终13项退出0，保留前述12+1失败与环境失败。本轮差异、语法、dirty基线实际补丁应用及hash见 `checks.json`，增量补丁 `tmr_r4_zero_change_fix.patch`与逐文件/产物hash见 `delivery_manifest.json`。

本轮只关闭“非零梯度被误算实际参数变化”的局部路径，待独立复验。source/ATS真实去向、R3初始信息与完整支持域、真实CUDA/ROS负载、整卡生产资源和OFF/ON成本原不足全部保留。原A2新sidecar往返证据沿用，本轮未重跑或重写。在此停止，不启动R5。
