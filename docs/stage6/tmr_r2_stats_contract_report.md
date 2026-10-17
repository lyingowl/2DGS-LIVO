# R2 统计周期、整组拒绝与恢复契约交付（2026-10-18）

本轮实现 plan.md §12.8.24.4 的局部统计契约。真实 GaussianModel、真实 Adam 和生产合并调度入口的 11 项 CPU 回归通过；两个门控 OFF 时，6 类固定输入的参数、增密统计、Adam 状态与任务开始前源码精确一致，增密 RNG 状态也一致。本交付是 Coder 自测，尚未经过独立 Reviewer，不据此登记质量收益或阶段通过。

仅修改 `scene/gaussian_model.py` 和 `train_slam.py`，新增 `scripts/test_tmr_r2.py`、本报告。R0/R1 开始前已有改动属于基线依赖，没有在本轮补丁中重复提交。基准 commit 为 `630f0f9ca334084647d4ec5207d41896f2e9f18a`；任务前 dirty 清单、两份原文件及 SHA256 位于 `output/s6/tmr_r2_delivery/git_status_before.txt`、`baseline/`、`baseline_manifest.json`。未改 plan/review/paper_evidence、候选默认 OFF、在线 reset0.1、R1资源策略、H6/Q1或阶段状态；没有 opencode、训练、八臂实验、commit/push。

## 生产行为与恢复格式

体素分组覆盖完整 candidate index。合并门控 ON 时，任何成员专用观测分母不大于零，整个体素组拒绝；不先移除无观测成员，因而“两低梯度已观测点+一无观测点”不能再被缩成可合并二元组。已观测组按现有组平均梯度、数量、空间分散和可选法向一致性判据筛选。拒绝计数逐项输出，`n_reject_union` 是实际拒绝组并集；数量/分散/无观测可重叠，不能把各列相加当总组数。无观测组不再记为梯度证据，法向只检查已通过前置条件的组，因此法向列是条件拒绝数。

公开 global/FOV 合并均经过统一正常返回边界，包含空候选、FOV None、数量不足、全拒绝和成功合并。每次正常返回将专用 merge accum/denom 清零、cycle_id 加一，并记录本次边界迭代。densification 原有独立统计的清零、append 补零、prune切片、clone/split继承及屏幕半径子点补零规则不改。合并异常传播到训练调用者，不再被原 `logwarn` 捕获后继续训练；异常路径不提交周期，也不保证回滚已发生的结构写入，调用者必须终止。

调度余数从训练局部变量移入模型 `merge_densify_since_call` 并随 checkpoint 保存。`merge_every`、densification_interval、梯度阈值和其他筛选阈值均不调整。原 FOV 计数不足时，门控 ON 将本次已到期调度落实为空合并周期，记录 `skip_reason=insufficient_visible` 并清零，防止统计跨过多个计划边界；门控 OFF 保留原不足时延后调用行为。两种路径的阈值相同；上述 ON 空周期处理是生命周期修复的显式行为变化，不能把旧质量结果用于验证它。到期 FOV 在任何替换为空掩膜前校验原输入长度、维数和 bool 类型，错误掩膜直接失败。增密后传入旧长度掩膜仍会显式失败，本轮没有重建其可见域或静默纠正索引。

`capture()` 保留旧 tuple 前 12 字段并附第 13 个 `stats_version=tmr-r2-v1` 字典。字典保存两个门控、`merge_grad_accum/merge_grad_denom/prune_radii`、周期号、上次边界、调度余数。既有 `max_radii2D` 仍位于原字段。restore 检查版本与张量行数；保存时没有对应连续统计、恢复时却启用任一门控则 ValueError。旧 12 字段 checkpoint 仅在两个门控 OFF 时兼容，不存在静默“从零开始仍称连续恢复”。新格式恢复克隆专用张量，避免共享存储污染。未实现旧 checkpoint 显式批准重启统计周期的额外入口。

`merge_log.csv` 每次实际正常调度调用写一行，生产字段由 `_MERGE_LOG_FIELDS` 定义，含 `merge_call,cycle_id,n_groups,n_reject_unobserved,n_reject_grad,n_merged_groups,n_removed,n_appended`、各拒绝类别/并集、前后边界、模式、可见数与跳过原因。每行同时写有效 `merge_every,densification_interval,voxel_size,grad_threshold,min_group_points,radius_scale,max_spread_ratio,normal_consistency_threshold,avg_attributes,reset_momentum` 及门控状态。默认值仍是 merge_every=5、voxel=0.02、grad=1e-6、min_group=2、radius_scale=1.5、max_spread_ratio=0.75、normal_threshold=0；运行中实际值以逐调用落盘值为准。不以地图净点数推测删除/合并次数。

## 验证与证据

回归调用真实生产方法；CPU 测试仅把既有硬编码 CUDA 创建/转移重定向到 CPU，扩图用固定距离 KNN fixture，未模拟 Adam、结构 mutation、merge、capture/restore 或调度/CSV入口。真实 ROS 输入、CUDA rasterizer、动态线程、CUDA scatter_reduce 与 live 实时性没有在本轮执行。测试阈值采用固定构造值以隔离机制，不是修改生产配置或扫参。

| 检查 | 实测结果 |
|---|---|
| 混合无观测组 | 完整体素域为2组；混合组无观测拒绝1，另一单点数量拒绝；合并0，xyz不变 |
| 空/高梯度拒绝/数量不足/成功/FOV None | 每条正常调用均推进一周期；专用统计全零；仅成功例合并1组、移除3点、append1点 |
| 周期污染反例 | 前周期高梯度拒绝后清零；真实 add_densification_stats 注入新低梯度，下一周期成功，前边界10、本边界30 |
| extend/prune/clone/split | 真扩图补零，prune统一切片，clone继承，split两个子点按父统计继承；最后6点各统计长度及映射逐元素正确 |
| 屏幕半径 | 原半径30点按20阈值被屏幕源剪掉；存活统计映射正确，快照清空；子点半径为零 |
| checkpoint连续性 | 成功合并前半周期、合并后及下一周期均执行内存 torch.save/load；参数、两套梯度统计、半径快照、周期/余数、Adam逐元素完全一致，恢复专用张量独立存储 |
| 旧格式与损坏格式 | 旧ON拒绝、旧OFF可恢复；未知版本及错误专用张量形状拒绝 |
| 可见掩膜与失败 | 错长度、二维、非bool均拒绝；注入append异常和生产调度异常上抛，未提交新周期 |
| 直接日志与调度恢复 | 周期余数在中断后延续；第3次densify tick于iteration300执行，CSV记移除3/append1；不足FOV空周期单列 |
| 重叠拒绝 | 两组数量拒绝，其中一组另有无观测；union=2，分类和为3，无伪造总数 |
| 两门控OFF对拍 | merge/densify/prune/empty/FOV None/NaN centroid 六类与任务前源码的参数和Adam完全一致，增密RNG一致 |

最终 R2 原始机器结果与完整 unittest 输出为 `output/s6/tmr_r2_delivery/test_results.json`、`test_results.log`；CSV实测行包含在 JSON 的 `schedule_log`，测试临时目录退出后清理。R0共享训练模块回归为 `r0_regression.json`：13项中12通过，1个本轮未请求的GPU数值测试跳过，不冒称重跑GPU。最终命令/退出码、失败记录见 `commands.json`，语法、补丁whitespace、在原文件副本上的补丁应用检查见 `checks.json`。

首次CPU测试在导入既有SIBR socket时被沙箱拒绝，获命令审批后运行；首个获批运行10过/1错误，原因是测试误用了不存在的 append_xyz，已改成实际 `extend_xyz(pcd,spatial_lr_scale,training_args)`，再运行11过。随后补强成功合并前恢复与NaN边界OFF对拍；审查发现 `~(x<=threshold)` 不能替换为 `x>threshold`，否则NaN语义会改变，最终保留原有NaN拒绝逻辑并复跑。没有放宽验收阈值掩盖错误。

## 未验证与交接边界

radiigate **真实 Provider 离窗→final 质量回退仍待补**。本轮只证明屏幕统计映射/剪枝源实际工作；旧checkpoint差值不能替代离窗回退，T-M4未开radiigate也不能替代它。整组拒绝可能降低压缩率，周期清零可能使下一周期合并增加，旧T-M2质量/规模结论均不能为本次修复后的质量背书。

屏幕半径在clone/split继承规则、空周期和resume的CPU机制成立不等于高运动/遮挡/低纹理等实际输入下质量安全。专用统计与CSV计数新增的常数级设备同步/写盘成本未测，没有声明实时性无回归。新格式是版本化协议，新checkpoint给旧代码加载未保证兼容；断点仍需训练配置一致，优化器外RNG、provider窗口和bag完整恢复不在本轮模型统计契约内。

R1既有holdout/eager replay和磁盘长期资源缺口保持。R2完成后停止，R0–R2交第一批独立Reviewer；不自行进入R3/R4/R5，不登记论文方法收益。可审查仅本轮增量为 `output/s6/tmr_r2_delivery/r2_increment.patch`，文件hash、基线依赖和检查结果由 `delivery_manifest.json` 关联。
