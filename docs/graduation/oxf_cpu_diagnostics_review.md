# OXF-GATE / OXF-DOMAIN 独立 CPU 审查

2026-11-17 UTC。实际 Reviewer：独立 Codex `/root/oxf_cpu_review`，替代 Gemini 503 无交付；未参与设计、实现或 Architect。依据 [批准卡](oxf_cpu_diagnostics_prereg.md)、revision 2 [报告](oxf_cpu_diagnostics_report.md)及当前源码/JSON。只读审查，未启动 GPU 或重复已有测试；仅写本审查。

## 裁定：当前候选需定点修复

GATE 的固定阈值和 source/train 双参考实现已恢复原合同，默认关闭的原版 provider 对照已补齐；当前交付仍有副本组装安全阻断。DOMAIN 保持 partial，输入检查失败可如实结案，但当前视角角度/联合支持表存在坐标错误，不能作为有效关联证据。以下四点修正或明确撤回受影响产物后再定点关闭。

### R1 — DOMAIN 光轴不在同一坐标系（阻断）

`oxf_domain_diagnostics.py` 将官方 test centers 通过 `official_to_online` 转至 online world，却直接用官方 `test_axes` 与 online `grad_axes` 求角度。已存 Sim3 的旋转角为 **154.63816195775505°**，绝非可忽略旋转。因此当前 min-angle bins、nearest-camera angle、PSNR–angle 关联及 **1/128** 同一 j 联合支持均无效；distance-only 表不受此错误影响。

最小修法：光轴只乘同一 Sim3 的 R（行向量 `test_axes @ R.T`），不乘尺度、不加平移；增加非恒等旋转下的同姿态零角与同一 j 联合条件 fixture，重算角度和联合表并更新报告。不得调整 10m/30° 阈值。

### R2 — 失败门之后仍暴露科学 verdict（阻断解释/机器接口）

raw 输入三 UID 全失败，processed 对应也有 3/128 超 0.01dB。代码仍调用 `domain_verdict` 输出 `weak`，报告保留 “Indicative band … weak”；`attributable` 仅检查 raw 门，未包含 processed 对应门。当前 0.771dB 数字不能用于已批准的弱/支持/未决裁定。

最小修法：任一对应门失败，机器 `verdict` 明确为 blocked/not_measured、attributable=false；保留既有数值仅作为失败诊断历史，撤去 weak 带宽解释。今后只有两门均过才能进行配对结论；配对 SSIM 本轮未产出，也不得记成配对诊断完整。近黑 SSE 使用 PNG 重算 SSE，应准确标为量化预测上的逐帧 SSE 份额均值，不能称原浮点 full SSE 的精确占比。

### R3 — DOMAIN 依赖 GATE 产物（独立性阻断）

消费 cutoff 从 `diagnostics/oxf_gate/trace_global8_summary.json` 读取；无该文件时为 None，随后 `not None` 被计入 after。这使获批的独立卡依赖另一卡执行，且缺证伪装成分类结果。最小修法：从本卡已有冻结输入/审定 cutoff 独立获得时间界，缺失显式 unknown，不计入 after；15/8 和 13/10 是 in23 内前后分组，当前修订此定义已正确。

### R4 — GATE 组装器可破坏已有目录、共享冻结 inode（交付安全阻断）

`build_workcopy.assemble(dst)` 对任何已有 dst 无条件 `shutil.rmtree`；其余源码 `os.link` 使工作副本和冻结源共享 inode。当前 patched 三文件先跳过链接、后独立写入，未见此次直接覆写冻结源的证据，但交付入口允许误删已有目录，且以后编辑副本其他文件会污染冻结源。

最小修法：目的目录存在即拒绝或只接受明确空的新目录；小型源码使用独立复制，不硬链接冻结源码，不复制 bag/模型。给目的地已有哨兵文件保留、修改副本不影响源文件的定点 fixture。此处不要求复制历史大产物。

## 已确认与保留边界

最终 helper 使用固定 2m/45°、0.1m/5°，无 pending 或时间扩张；source 在可信 train 帧通过后推进，rate/min-motion 拒绝不冻结 source，train 在 append 返回后推进。patch 默认 off 保持原分支，独立进程的原 provider/default-off 对照覆盖四种 trace、test/cache/拒因/末参考，测试代码确实加载两个不同源码根。真实 trace JSON 保留 2582 available、2529 cutoff 内，legacy 87 admit/181 outlier，新 95 admit/0 outlier；这只能支持 CPU 准入行为，不支持画质收益。

DOMAIN 精确 raw UID 为127/128、三输入对应失败和 processed 超差如实保留，不能用 partial 改原128成绩。副本 training +1 是未事先批准的流程偏差，是否限定 waiver 由 Planner/Architect决定；不追认为事前批准。报告时间仍写初版14:05→14:16，需补实际返修结束时间以证明45min预算，另免费GLM job ID有多余402前缀，应按真实记录更正。

首版阈值扩张/自动恢复及原 off-vs-on 等价不足已经在 revision record 保留并修复。独审不重开旧 OXF-ENTRY 科学裁定。

## 最终定点关闭 — revision 3，2026-11-17 UTC

复核当前源码、派生 JSON、定点 fixture 代码与 Coder 完成记录，R1–R4 已关闭。**GATE 接收 CPU 行为修复；DOMAIN 接收 partial 诊断，域贡献 `not_measured`。** 未重跑稳定套件。

R1：test 光轴使用 `official_to_online.R` 旋转，尺度和平移仅作用于中心。更新后同一 train j 的 10m/30° 联合支持为 **17/128**，最小角中位 **1.854575°**，角度 bins 为123/0/4/1；PSNR–最小角 Spearman 为0.023937（p=0.788549）。非恒等旋转 fixture 已加入。旧1/128及旧角度关联撤回，距离表保持原结果。

R2：JSON 两门均 false，`verdict=not_measured`、`status=blocked`、`attributable=false`；配对CSV明确 diagnostic_only，报告撤去weak解释。0.771489dB仅失败诊断历史，不构成域贡献结论。近黑66.2%已改为PNG重算的逐帧 SSE 份额均值。配对SSIM缺项继续由partial边界覆盖。

R3：cutoff不再依赖GATE产物，使用冻结 phase_ledger 的checkpoint watermark加首replay源时间；缺证计unknown。JSON得到边界 **1710256803.027256**，in23前后15/8，末gradient前后13/10。报告残留“6802.977”是旧trace末样本值，收口应改成上述watermark构建边界，避免称精确最后消费帧；分组结果不受影响。

R4：组装器拒绝已有目的路径、源树内/包含源的目的路径，改为独立 `copy2`，不再rmtree或hardlink。定点fixture检查已有哨兵保留、不同inode及编辑副本后源字节不变；冻结源保护达到交付要求。

Architect最终限定waiver已记录，副本training唯一接线+1可接受，事前未提请的流程偏差保留。报告列最终完成14:27 UTC，原任务时间约14:00起算，未超过45min。`trace_global8.py` 的 `source_max_rate_m_s=2/interval` 仅输出元数据，不参与新状态机判断；它是失效描述字段，不可解释成新增速度阈值。上述两处元数据/文书勘误不改变当前CPU验收结论，无需追加实验。
