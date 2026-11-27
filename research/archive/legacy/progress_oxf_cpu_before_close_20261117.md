# OXF-ENTRY — closed_limited / accept_with_limits

2026-11-17 UTC 当前调度：[OXF-GATE＋OXF-DOMAIN已批准预注册](../../../docs/graduation/oxf_cpu_diagnostics_prereg.md)。两卡planned，Architect `/root/oxf_cpu_architect`准备中，Doc `/root/oxf_cpu_docs`登记已交付；Coder/Reviewer尚未派发，无GPU。AGY MCP `job_1794923886267_vghjcs`参数解析exit2、无修改，实际Doc由Codex替代。此前结案与回归证据保留。

2026-11-17 UTC。[Gemini初审](../../../docs/graduation/oxf_entry_review_gemini.md)＋[独立Codex点闭](../../../docs/graduation/oxf_entry_review_codex_close.md)已关闭CPU/账本与两处解释返修，接收本轮受限测量；不等于正常训练、全系统/原目标PASS。[报告](../../../docs/graduation/oxford_user_entry_run_report.md)、[完整合同含DEC-008](../plan_history/plan_history_oxf_entry_close_20261117.md#oxf-entry)、[closed dossier](../../experiments/closed/OXF-ENTRY/meta.md)、[Architect waiver](../../../docs/arch/oxf_entry_landing.md)为全文链。无运行任务；付费Code核心/小补齐均exit0，无新CUDA。

## 可引用测量与必须同列的限制

seed1、virtual320、raw训练→official processed GT、源137.6984055/140s partial：checkpoint004450/N423142，87实际准入深度相机；NVS完整128（in23/out105），allPSNR9.5082246dB/strictSSIM.2847086/LPIPS.6262178，in12.4953/out8.8539dB；render-only CUDA177.638/host175.361FPS，非全流程。TLS accuracy.379762m/completeness1.538752m/Chamfer.959257m，F1@.05 .156734/@.10 .358736，原ROI/过滤/分母见报告。

真实completed补偿4435/skip14/cancel1、旧2139/skip6，不能用checkpoint4450/raw2145替代；历史participantNULL仍unknown/insufficient，不回填。checkpoint后TypeError/exit124保留，未来CPU producer修复不追认新成功训练。guard169.93316556s/wrapper171s分列；旧精确exit未知，观测活动259.019525s非精确累计，保守353.170320234s<430。原Planner误中断责任、一次用户补偿和3前CUDA失败/350原合同保留。

NVS bbox原native gauge不能当米，时间out不证空间全未见；in按消费cutoff15/8与末gradient13/10区分。posegate参考自锁风险已定位但本轮未改、画质贡献未测。无SOTA、多seed、normal因果或全流程FPS主张。G5/G7为受限实测，G6适配可用有风险；G8 Oxford多seed未做、G13仅2来源，22dB×约5datasets精确口径仍TBD。

## 下一步已获批准：Architect准备中

[定稿synthesis与OXF-GATE/OXF-DOMAIN两张独立CPU待审卡](../../../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)：同次审批/一次报告独审、不互相阻塞，包≤45min，各卡单次≤20min、DOMAIN输出≤100MiB，无GPU/ROS/前端/新下载。2026-11-17用户已批准，两卡登记active/INDEX planned；新Architect landing准备中，Coder/Reviewer未派发，未来GPU另批。

实际分工：Gemini成功初审，Go月额耗尽后实际独立Codex点闭；主Planner＋Sonnet＋隔离Codex猜想，Gemini猜想无稿；Doc实际Codex替代，架构Terra。Sonnet oracle/填白仅未注册探索，不作成绩/可达提升。旧各模型失败/完整原稿见closed dossier，不改原文。

## 历史与可追溯缺口

[结案前progress全文](progress_oxf_entry_before_close_20261117.md)保留旧状态/过程，[更早历史](progress_history_before_slim_20261114.md)继续有效。2026-11-17已依真实外接归档清单恢复5处原引用；[确认映射/逐项路径](../../handoff.md#archive-map)可查，new_broken=0，未改knownbroken/旧引用或换不相干原件。审查当时5缺口保留历史，不改本轮科学裁定。

## Git审查与可移植CPU回归

2026-11-17 UTC，用户授权审核/提交范围内的打包检查，非科学新轮。原owner付费DeepSeek job `job_1794922279946_0k0gcx` stateok/exit0，用109s仅新增220行`scripts/oxf_entry/test_oxf_entry_cpu_regressions.py`，主Planner已完整审脚本及生产diff并接受；生产代码未改。合成fixtures不依赖ignored output、外接盘、Git HEAD或ROS，覆盖NULL归属/有效live链、replay未知ATS与supersede、gauge extent/固定fit、Sim3刚体pose/CHW RGB/virtual320射线。

实际验证命令（由Coder执行，文书未重跑）：

```bash
CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/oxf_entry/test_oxf_entry_cpu_regressions.py
```

结果9tests/0.891s/OK、未初始化CUDA，无生产变更；已有有效证据未重跑，现无科学/外部Code任务运行。用户明确“先恢复外接盘引用，再提交”，不接受断链例外；Planner按真实manifest恢复38个原本不存在的output顶层软链接（含s6），无覆盖/复制/搬移/删除大产物或写外接盘，5原件皆可读。Planner检查links1023/broken23/new_broken0、exit0，cached --check0。提交前暂存审查快照36files（6代码＋文书），排除原external_baselines、third_party/LRRU、dirty子模块及output大产物。Git审查、常驻CPU回归和原件重连已完成；本轮提交范围/实际提交记录以`git log`为准，不预写提交ID。科学闭案不变；两CPU卡现已批准，旧路径问答已无需再等。

确认归档根：`/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`，`MOVE_MANIFEST_2026-11-17.txt`证明来自本仓库output、cutoff2026-11-10、38moved entries且排除cross_dataset/更新entry；不是早先发现的旧项目output。B3/B4 schema和PNG/Q4diff/Q5note由Planner逐项核可读。此次仅引用恢复；原科学原件/审查当时状态保留，无新实验或GPU。
