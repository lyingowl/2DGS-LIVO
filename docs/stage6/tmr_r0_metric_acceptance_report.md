# T-MR R0 指标与验收链返工交付

本次为 2026-10-18 主模型 Coder 的 R0 实现交付，依据 `plan.md §12.8.24.2/.8/.9/.10/.11`、最新 `review.md` 和 10-17 的三个反例。代码、自测和证据分级已完成，等待独立 Reviewer；不据 Coder 自测更新阶段状态。没有进行训练、八臂 live、旧首评重建、checkpoint/PLY 重渲染，也未执行 R1/R2、调用 opencode 或 commit/push。生产 opacity 重置默认值 0.1、两个门控 OFF 及 H6/Q1 原裁定均沿用。

## 实现及其判断依据

通道先取 log 会把不变预测误算成收益。`utils/rgb_metrics.py` 现在统一定义 `rgb_sse_v1`：CHW 代表单图、NCHW 代表逐图 batch，先在有效像素的全部 RGB 元素累计 float64 SSE，除以元素数，再计算 `-10 log10(max(MSE,1e-12))`。完全一致预测为 120 dB；空有效域或非有限误差为 NaN、`valid=false`，不计作有效分数。float32 预测在相减前转 float64，入口不会再因通道归约或归约精度不同产生假增益。该精度策略改变测量成本，尚未做吞吐试验，不能由本次数值对拍推断探针开销达标。

每次生产图像评测保存 `metric_schema=2,metric_version,sse_rgb,n_elements,mse_rgb,valid,mask_id,mask_hash,image_md5,eval_event_id`。首评另存 static/dynamic 域各自充分统计，空 dynamic 域显式无效。均值、中位数和 pooled SSE PSNR 分列；聚合行的空 `image_md5` 表示多图支持域，不伪装为单图。新写入若遇旧表头或不同版本，显式拒绝并要求使用新文件，历史 CSV 的只读分析仍兼容旧 schema。

统一入口覆盖 `utils.image_utils.psnr()`（离线 `train.py` 及其调用者）、prequential 首评/窗口、`train_slam.training_report()` 的 train/test/固定集/wall/终评/reload/可传入 exit 标签入口，以及生产训练的静态域 PSNR 日志。`training_report()` 的逐帧、旧五样本、全窗口、wall 和 forgetting-strata CSV 均带版本；`metrics.py` 的逐图 JSON 保存充分统计和身份、汇总 JSON 区分平均 dB 与 pooled PSNR。DTU/E-B2 两处初次交付越出了当前阶段范围，现已逐字恢复到本轮开工备份，其原有 dirty 内容与模式均保留。研究/历史脚本的独立公式没有迁移，历史调用者若原本使用 `utils.image_utils.psnr()` 则只继承该公共函数的统一公式。训练 loss、渲染器及优化器的数学路径未改动；训练日志的空静态域现在不再得到假 120 dB。

本次只统一 exit 等入口的指标函数，没有新增生产 exit 事件、冻结整批地图、快照落盘或信息水位；这些仍由 R3 交付。测试中传入的 exit/reload 标签仅用于验证生产写盘路径，不能解释为真实离窗测量或序列化往返已经完成。

A3 原先先折叠 MD5 导致冲突行被覆盖。现在先验证原始生命周期、全部评测行、reload 及归档身份表，再建立映射；拒绝 split 冲突、同一事件重复、MD5/UID 歧义、缺身份、NaN 和 test 优化。不同 phase 的合法多次评测保留。旧 `train_history` 是训练支持域，按 train 检查；历史 prequential UID 表仅作另一次运行的身份参照，其旧 train 标签不覆盖当前运行的 split。最终身份集合、reload 和归档必须完整覆盖生命周期，实际逐优化事件还须与最终计数一致；缺文件/空集合/join 缺失返回 `insufficient`，明确冲突返回 `invalid`，均不通过。

T-M4 新验收使用同 seed 的 ctl/单候选共同合法三元 MD5 清单，逐图计算 `ΔD=(exit-final)_candidate-(exit-final)_ctl` 和 `ΔG=(exit-first)_candidate-(exit-first)_ctl`，再分别取中位数。每个 seed 要求 `median(ΔD)<0` 且 `median(ΔG)>=0`，并合取 p10 不劣、显存不劣、120/150 bag 秒同信息水位点数比不大于 1.00、完整性及 Planner v1 服务验收。完整性不足的数值不产生质量已知 false；独立有效的资源失败仍可拒绝。已知 false 优先于 unknown；无 false 但有 unknown 为 `adopt=null,status=insufficient`，全部为 true 才采纳。wall 不再代替 exit，final-first 不再替代 G/D，旧不采纳裁定单列保留。初次交付误将 29 段样本 p10 写为 nearest-rank，偏离 §12.8.24.6；现已按冻结契约改成 `numpy.quantile(samples,0.10,method='linear')`。0..28 的 29 样本对拍值为 2.8，处在第 3/4 小值 2/3 之间，零迭代样本保留。

R3/R4 将来需输出 `tmr_acceptance_inputs.json` 的同水位 `map_sizes` 和完整 `service_acceptance`，并补齐逐帧 event_seq/map_epoch/snapshot_mode 等证据；当前真实运行没有这些前置项，新验收不会自行宣称实时达标。该文件是后续测量器的显式接口，R0 只验证三值逻辑，不生成真实服务通过标记。

## 已执行验证

| 命令 | 退出码与观测 |
|---|---|
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r0.py --gpu --out output/s6/tmr_r0_delivery/test_results_gpu.json` | 0；初次交付时 13 项通过，真实 CUDA 指标对拍保留；其 p10 测例后来因口径错误被更正，不能据该旧测试证明 linear 分位数通过。日志 `test_r0.log` |
| `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r0.py --out output/s6/tmr_r0_delivery/test_results.json` | 0；更正后的 13 项执行，12 通过、1 个 GPU 项按 CPU 模式跳过；含 29 样本与 NumPy linear 对拍、真实 CLI 反例。日志 `test_r0_correction.log`；未重跑数值实现未变的 GPU 项 |
| `python -B scripts/test_prequential_order.py` | 0；旧顺序/唯一性/三类掩膜回归通过，完全一致域期望按新契约改为 120 dB |
| `python scripts/s6_verify_tm1_acceptance.py --out output/s6/tmr_r0_delivery/tm1_reanalysis.json` | 1；预期旧证据不足/原判据失败，不是本次测试故障；分项见下文，日志 `tm1_reanalysis.log` |
| `python scripts/s6_analyze_tm4_live.py --out output/s6/tmr_r0_delivery/tm4_reanalysis.json` | 0；8 个旧 run 可读，质量主指标均 unknown；3 个候选均不采纳，独立有效的资源失败保留 |
| `python scripts/s6_audit_tmr_r0_evidence.py` | 0；只读生成可恢复性分级 JSON，附输入 SHA256 与原始 CSV 字段清单 |
| `python -m py_compile`（本轮 11 个 Python 文件，含两个新验收/审计脚本与回归） | 0；最终检查清单见交付 manifest |
| 本轮文件 `git diff --check` 与增量补丁 `git apply --check` | 0；结果保存为 `output/s6/tmr_r0_delivery/checks.json` |

CPU 测试直接调用真实 `training_report()`，仅将其 CUDA 搬运替换为 CPU、提供确定性 render 输入，不复制评测实现。它实际写出并读取 41 条完整域行，覆盖 train/test/fixed_set、五样本/窗口、wall/strata、终评/reload/exit 标签和首评窗口。理论反例为 **13.309932190414244 dB**，float32 生产输入为 **13.309931922309577 dB**；所有入口相互差 0，理论差约 2.68e-7 dB，满足 1e-6 线。离线 `metrics.py.evaluate()` 的实际 JSON 入口也对拍了两张图，平均 PSNR 为 9.665265917794601 dB、pooled 为 8.28761239521354 dB，证实两个聚合量没有混列。

GPU 冒烟使用实际 Camera、GaussianModel 和 CUDA rasterizer，仅初始化 4 个 surfel、渲染 16×16 图像。RGB 分别使用 0.3/0.6/0.9 的颜色，预测有 600 个非零元素；将同一 float32 预测交给生产首评与 `training_report()`，PSNR 为 **24.25457840273801 dB**，跨入口及 CPU/CUDA 差均 **0 dB**。记录的 PyTorch 活跃峰值为 8,581,120 bytes，仅是该最小进程，不是整卡或长期资源验收。没有调用 optimizer 或进行模型恢复。

验收反例包括：原始 TM1 副本注入同 MD5 冲突 test 行必须 invalid；合法跨 phase 行保留；缺 MD5、重复事件、NaN、test 实际更新、优化计数不符、空集合和缺 join 均不能通过。20 张、两 seed、完整版本/快照/资源/服务合成原始 CSV 经真正分析器 CLI 运行，candidate 的回退严格改善 1 dB、gain 下降 9 dB，结果明确 rejected，且 unknown 为空。回退持平、仅一 seed 改善、地图扩大、缺 exit/版本、整批身份失效，以及 false 与 unknown 并存都测试。另有中位数差与配对差中位数相反的反例，确保实际使用后者。

首次实际导入生产模块时，`network_gui` 的本地 socket 创建被沙箱拒绝；依权限机制申请并获准在沙箱外运行上述真实入口测试。导入检查和 CPU 初版测试的失败均未包装为通过。旧顺序测试最初仍期待 inf；修订为已冻结的 120 dB 契约后通过。没有通过更改数值验收门槛消除失败。

## 旧证据分级与剩余边界

`docs/stage6/s6_tmr_r0_evidence_status.json` 是逐项可追溯登记。TM1 A1 仍未满足原始点数逐行等价，原 fallback 仅作描述；A2 原有 **488 帧 checkpoint 往返最大差 0** 保留，PLY 仍未验证，新版绝对指标可以在以后显式重渲染该 checkpoint，本轮没有重算。TM1 A3 原始 **427 train / 61 test、原始 split 交集 0、生命周期 test 更新 0** 保留，但没有 `prequential_outcomes.csv` 可逐次核对，故严格新验收为 insufficient。不能把该不足反写成已经发生泄漏。

TM2/TM3 的同入口旧比较继续按最新 Reviewer 的窄范围保留，绝对读数仍是旧版本；T-M3 默认 0.1 不受本次跨入口问题推翻。TM4 各 run 的首次/终评 CSV 没有 SSE 充分统计，也没有直接 exit 行。现有 scalar dB 不升级为新版事件证据，不代数换算，不用 replay 图像重新优化来伪造首评状态。wall 仅保留在线描述，真实 G/D 无法从现有产物恢复；端到端服务指标待 R3/R4。旧三候选 OFF/不采纳不等同于机制已被可靠证伪。

低纹理、遮挡、运动和曝光变化没有在本次合成数值/入口测试中模拟；本次证明的是指标与拒绝逻辑，不能支持质量或实时性结论。尚未运行完整 ROS 训练、已有大图重渲染、PLY 往返、长期内存压力或探针吞吐测量。这些缺项保留在计划后续任务中，不以最小 CUDA 冒烟替代。

## 增量补丁与基线

基准 commit 为 `630f0f9ca334084647d4ec5207d41896f2e9f18a`。开工时工作树已有大量 dirty/未跟踪文件，故没有把 `git diff HEAD` 当作本轮补丁。`output/s6/tmr_r0_delivery/status_before.txt` 保存开始状态，`baseline_manifest.json` 保存所有本轮修改文件的存在性、模式及开始 SHA256，`baseline/` 保存原文。后续纳入的既有测试文件也在修改前补存基线。

交给 Reviewer 的补丁为 `output/s6/tmr_r0_delivery/r0_increment.patch`，按开始文件内容与结束文件内容生成，含新文件；`delivery_manifest.json` 保存最终文件 SHA256、增量行数和补丁 SHA256。补丁不包含本来已有的内容/权限变化，也不包含 plan/review/paper_evidence 的改动。R0 到此停止，等待主代理安排后续串行任务及独立审查。
