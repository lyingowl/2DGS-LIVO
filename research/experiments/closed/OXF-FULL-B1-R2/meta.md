# Experiment dossier: OXF-FULL-B1-R2

- Goal: G7。Question: CPU补齐真实梯度身份与完整评测/停止链后能否满足原GPU前置门？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b1_r2_prereg.md)。交件A R4生产者→真实梯度名册相容性/反例；交件B FIX train-only、>128同分母深度/geometry、双ROI、独立180s guard dry-run与watchdog停止验证；保护旧调用。
- Architect: 所需接口/CLI落点先landing，轮末checkpoint必需。
- Status: closed (`ACCEPT WITH ERRATA` on preserved CPU candidate)
- Opened / closed (UTC): 2026-11-19 / 2026-11-20 (independent review completed)
- Plan: [R2](../../../../plan.md#oxf-full-b1-r2)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r2_before_20261119.md) · [close snapshot](../../../archive/plan_history/plan_history_oxf_full_b1_r2_close_20261119.md).
- Resource: CPU only，A≤18min、B≤20min；到时交已知结果，不自动延长、不GPU/新录制。

## Roles and actual tools

A job_1795092641061_yir14n、B job_1795093458097_snq2r2均exit0；返修job_1795094689400_pjjn0h限275s无最终报告。独审job_1795094334663_f07d3i资格EOF exit1；有限重试ovi06w虽exit0但MCP result空、无正式文件，独审缺失，不能视PASS。Architect最终追加段交接中，以checkpoint实际内容为准。无运行任务，0CUDA，480+180/≤2阶段额度未消耗。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b1_r2_prereg.md)
- [Original card](../../../../docs/graduation/oxf_full_b1_r1_planner_synthesis.md)
- [Planner summary](../../../../docs/graduation/oxf_full_b1_r2_report.md), [A report](../../../../docs/graduation/oxf_full_b1_r2_a_report.md), [B report](../../../../docs/graduation/oxf_full_b1_r2_b_report.md)
- Independent review: [oxf_full_b1_r2_review.md](../../../../docs/graduation/oxf_full_b1_r2_review.md) (`ACCEPT WITH ERRATA`, read-only `research` Hydrogen session `95672aa0-aed0-4fbd-89e3-e64e48bad2fa`)
- [Architect checkpoint](../../../../docs/arch/oxf_full_b1_r2_checkpoint.md)
- Existing inputs: FIX replay, CPU-FIX B1 workcopy, R1 candidate scripts; old defaults/frozen input preserved.

## Facts / interpretation / unknowns

OXF-FULL-B1-R2 CPU 候选闭环通过并获独立只读 Hydrogen Reviewer（`95672aa0-aed0-4fbd-89e3-e64e48bad2fa`）正式签收 **`ACCEPT WITH ERRATA`**（3 项非阻断文档/覆盖勘误见 `oxf_full_b1_r2_review.md`，无需重跑 CPU 检查）。A 807s/141 项、B 867s/40 项 CPU mock 通过；B 返修 275s 限时结束但产物落盘，Planner 定点实测 36/36 exit 0 约 5s（涵盖 `eval_b1_r1.sh` 去 `--skip-lpips`、本地 `LPIPS('vgg')` CPU 前向、结构化预算字段、guard 三层进程组清理、`geometry_b1_360s/` TLS 360 实物 `9,370` poses / `32,674,489` 点及独立 140 对照）。真实 CUDA 性能/末梯度仍未测。**`GPU NO-GO` 维持**，宿主启动 `480+180 s`（≤2 阶段，未消耗）前仍须完成：Architect launch-ready 最终签收、授权 `prepare_b1_r1.py` 物化运行目录、以及配置并启动带端口/清理责任的隔离私有 ROS master（不停止用户 master、不启 rosbag）。

## Launch ledger

2026-11-19 UTC：R2交件A实际MCP AGY gemini-4-hydrogen-high Coder job `job_1795092641061_yir14n` running，执行限1050s（在A≤18min内）；B和独立Reviewer尚未派发。宿主GPU可见性仅以nvidia-smi检查，未触CUDA，原480+180额度未消耗。

2026-11-19 UTC：R2交件A MCP AGY Hydrogen job `job_1795092641061_yir14n` exit0、807s，交CPU mock producer与141/141结果；该证据不当作真实GPU梯度记录。交件B由同Hydrogen Coder工作线程job `job_1795093458097_snq2r2`运行，限1130s（在B≤20min内）；独立Reviewer未派发。GPU未运行，原480+180额度未消耗。

2026-11-19 UTC：R2 A job `job_1795092641061_yir14n` exit0/807s、CPU mock producer141/141；B job `job_1795093458097_snq2r2` exit0/867s、CPU mock40/40。独立MCP AGY Hydrogen Reviewer job `job_1795094334663_f07d3i`运行，Architect `/root/oxf_cpu_architect` checkpoint运行。CPU mock证据不代真实GPU结果；0CUDA，原480+180额度未消耗。

2026-11-19 UTC：A exit0/807s、B初交exit0/867s的CPU mock证据保留。独审job_1795094334663_f07d3i资格EOF exit1；重试ovi06w exit0但无正式报告，不视PASS。Architect NO-GO。原Hydrogen Coder在B剩余333s内定点返修LPIPS、结构化时间与TLS，job `job_1795094689400_pjjn0h` running、限275s。GPU未运行，0CUDA，原480+180额度未消耗。

2026-11-19 UTC final: A job_1795092641061_yir14n、B job_1795093458097_snq2r2均exit0；返修job_1795094689400_pjjn0h限275s无最终报告。独审job_1795094334663_f07d3i资格EOF exit1；有限重试ovi06w虽exit0但MCP result空、无正式文件，独审缺失，不能视PASS。Architect最终追加段交接中，以checkpoint实际内容为准。无运行任务，0CUDA，480+180/≤2阶段额度未消耗。

2026-11-20 UTC review closure: 零改动保留同一 R2 候选、零重跑 CPU 检查、0 CUDA，分派独立只读 `research` Hydrogen 子代理（`95672aa0-aed0-4fbd-89e3-e64e48bad2fa`）完成逐文件交叉审计并签收 `ACCEPT WITH ERRATA`（已落盘 [`docs/graduation/oxf_full_b1_r2_review.md`](../../../../docs/graduation/oxf_full_b1_r2_review.md)）。480+180/≤2 阶段 GPU 额度未消耗，仍保持 `GPU NO-GO` 待启动前门控（Architect launch-ready、授权 `prepare_b1_r1.py`、私有 ROS master）。
