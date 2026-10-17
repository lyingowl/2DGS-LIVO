# B1a–B1c 独立复验（2026-10-18）

结论：**本轮两项 P1 集成阻塞已关闭，B1c 的 FOV 启动边界保护可接受；允许按依赖进入 R3/R4 的小型诊断实现，先执行 R3a。** 这只是第一批测量与恢复机制的限定验收，不是 R0–R4 全部完成、完整默认资源有界、质量或服务通过。R1 维持“新增历史回归修复可保留，完整默认资源有界不足”。R5 不获本报告自动授权。

本轮依据 plan §12.8.24.12、前轮独立反例、本轮 Coder 报告与独立补丁审查当前实现。只新增本报告及 `output/s6/tmr_batch1_fix_review/`；未改生产、plan/review/paper_evidence、原审查产物或 Coder 交付。未做GPU、训练、八臂或20000次压力重跑，未审旧阶段或已接受T-M3，未委派代理。

## B1a：完整性入口修复成立

检查 `utils/run_integrity.py::audit_run_integrity()`、TM1 `check_a3()` 与 TM4 `frame_values()/paired_seed_checks()` 后，确认两个生产验收入口现在共用运行审计；TM4 不再仅凭合法三元帧直接通过完整性。审计先核原行身份、跨文件 MD5↔UID 双向映射、split、必要支持域，再检查版本化生命周期事件的连续序号、逐事件累计数、逐UID/迭代实际更新和最终累计。test 累计与事件更新都不能通过。缺事件/版本/必要join进入不足，身份或计数矛盾进入 invalid；无效整批 G/D 均为 unknown，独立有效资源失败仍可 rejected，符合三值契约。

本轮独立重新执行真实 TM4 CLI 的13个变体，结果如下。所有服务/资源通过字段均为合成接口输入，不是实际R3/R4证据。

| 输入 | 审计 / 采纳结果 |
|---|---|
| 原20张三元帧 + test累计7次 + 无优化事件 | invalid / adopt=null，原假采纳反例关闭 |
| 移除违规test但仍缺优化事件 | insufficient / null |
| 完整合法版本化事件 | pass / true，仅证明合成完整输入可通过 |
| 删除事件、重复事件、篡改累计、test实际更新 | invalid / null |
| 反向UID身份冲突、混合run | invalid / null |
| 缺final join、缺train first join、事件或指标版本不支持 | insufficient / null |

另加独立反例：交换两个UID的 optimized 事件归属，保持事件总数、连续序号及每UID最终更新总数不变，保留各事件中间累计值。真实 CLI 返回审计 invalid、adopt=null，说明它不只是对拍最终总数。产物 `balanced_event_tamper.json`。同批真实 FrameLifecycle 写出→共用审计→TM1 A3 测试通过，包含 test、离窗及离窗后更新；并确认有效资源硬失败在质量unknown时仍 rejected。

旧兼容边界保留：只有版本化 lifecycle events 文件不存在时才读取 legacy prequential outcomes；存在但不兼容的版本不会用另一日志掩盖。旧日志仍只能证明其实际保存的事件契约；本轮没有把旧缺测升级为通过。R3后续还要实现统一 first/exit/final 的真实状态、水位与事件顺序；本轮事件累计审计不能替代快照正确性或首次更新GPU完成测量。

## B1b：真实启动恢复修复成立

`train_slam.py::_restore_training_checkpoint()` 只有真实load/restore成功才返回 `model_initialized=True`；随后真实 training 分别将该标志传给两种点云Provider。在线在 ingest 线程启动前设置 `_initialized`，不会出现首云先bootstrap的启动竞态；replay区分恢复模型与新模型，恢复时初始输入走extend/freeze，eval_only禁初始和后续写入。并未通过禁止所有新增输入来保住统计。

独立复跑实际 `training()` 到真实Provider处理首云的集成检查，输送/日志/发布端使用CPU fixture，GaussianModel、torch.save/load、Adam、真实点云Provider、在线queue线程及NPZ manifest实际执行。原4点模型的cycle=8/余数=2/专用统计不再被首云bootstrap重置；replay/live、普通resume/eval_only、freeze和在线lockfree ON/OFF分支均核参数、Adam与统计一致。下一个merge_every=3的到期生产调用与不中断对照及CSV一致。允许输入追加时replay追加2点，在线走真实500点缓冲提交，并与不中断extend对照一致。

非恢复仍真实bootstrap为2点；旧12字段checkpoint在门控ON时拒绝。prequential replay的初始与未来云分别受extend/freeze/eval约束，周期和余数保持。上述检查关闭前轮“restore后被Provider覆盖”的实际入口缺口，不外推为完整ROS/bag源水位、窗口、RNG或不中断GPU训练轨迹已恢复。

## B1c：显式FOV危险配置已在启动前拒绝

审查确认 CLI 参数解析后、seed/network_gui init前，以及直接 `training()` 的第一条业务调用均执行配置保护。显式FOV且merge活动时，启用的densify/prune、未freeze点云append及dynamic prune都会保守拒绝；不以点数相等放行，不静默切换global，不恢复catch后继续。

真实CLI危险配置退出2并报告 `render visibility has no topology mapping`，未读取测试所指不存在的输入流；直接training的replay/live危险配置在peek/bridge/Provider构造前失败。default global、禁用merge、eval_only及显式关闭拓扑源路径获保留。保护存在有意的保守性：已过增密期的resume等仍可能被配置级拒绝；当前无拓扑允许路径也不代表已实现活跃FOV+densify训练。旧4→6掩膜问题没有被偷偷改成可用算法，已通过明确支持边界关闭本批P2动作。

## 独立执行、基线与后续边界

独立复验入口为 `conda run --no-capture-output -n gs_env python -B output/s6/tmr_batch1_fix_review/reverify.py`。harness将测试模块的输出根显式改为独立审查目录，未覆盖Coder的audit_cli结果。最终9项全部通过，含13种真实CLI变体和上文Provider分支；额外平衡事件篡改反例也通过拒绝检查。原始结果见 `independent_results.json`。首轮3项audit已通过，但Provider导入因既有network_gui socket被沙箱拒绝；按权限机制获批重跑后9项通过，不把首次错误计为实现失败或省略。

另独立执行 `scripts/test_tmr_r0.py --out output/s6/tmr_batch1_fix_review/r0_regression.json`，退出0，12通过、1 GPU显式跳过。R1focused/R2 11项本轮未再次重复执行，沿用本批Coder自测与前轮独立复跑；本轮受影响的生命周期生产写出与恢复/下一合并已在上述集成中实际复核，不把沿用结果写为新独立执行。

补丁SHA256核对为 `9f9e45090f483bcd63a143b5b3e142bfd995375406181516fcdba645dc715041`，与manifest一致；10项修改及2项未改测试依赖的当前hash全部匹配。修改前hash与原R0–R2交付链吻合，使用任务开始时dirty文件副本作为基线；没有用整个工作树diff归因。Coder的语法、whitespace和基线应用检查已读取。独立hash检查也保存于 `independent_results.json`。

后续允许范围是R3a现有地图的单快照小检，满足可行性/成本停止条件后，再依计划实现R3b/R4测量。必须保留单在途快照、64帧/256MiB缓存双限、CUDA allocated/reserved及RSS分列、6GB下复制失败停止/持锁诊断后备等边界。默认test_every=8仍有既有holdout保留，前轮20000次RSS增46.40625MiB超32MiB线；replay eager源和长期磁盘增长仍未解决，不能为进入小检改写为完整默认有界通过。R3/R4还需自己的交付及独立复审，不能以本轮CPU通过跳过快照、exit、信息水位、服务计时或PLY验证。

本轮未发现尚未关闭、阻止上述小型诊断实现的新P1。候选默认OFF、reset0.1、H6/Q1和阶段状态不变；质量、服务实时性、探针吞吐、整卡峰值和长期资源均没有因此通过。
