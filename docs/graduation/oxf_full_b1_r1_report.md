# OXF-FULL-B1-R1 — Planner事实收口报告

2026-11-19 UTC。**编制角色：Planner事实归档，由Doc机械录入；不是Coder签收或完整实现交付。** [预注册](oxf_full_b1_r1_prereg.md) · [独审](oxf_full_b1_r1_review.md) · [Architect实物checkpoint](../arch/oxf_full_b1_r1_checkpoint.md)。

## 结果与预算

OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。

实际独立Hydrogen Coder85313约16min、25271约9min均限时exit3；原CPU准备窗口约12:00→12:26 UTC。独立Hydrogen80921 exit0完成审查；审查时未包含后到的梯度名册候选/参数声明，Architect随后已补记这些实物。当前无后台、0 CUDA，未训练，480＋180=660s/≤2阶段GPU预算未消耗。 已批训练480s/评测180s、work419/1x/360源秒保持，不重批时限或窗口；CPU缺口不由GPU探查。

## 已交工作树与未验证接口

`cross_dataset/oxford_spires/oxf_full_b1/`已有`prepare_b1_r1.py`、`train_b1_r1.sh`、`b1_leak_watchdog.py`、`b1_tls_prepare.py`。它们未获launch-ready验收，脚本存在或语法检查通过不能证明停止、隔离或评测可执行。

`oxford_eval_prepare.py`已有候选`b1_gradient_roster`、`b1-grad-roster`及`b1-fit`/全窗ROI接口；尚无对当前R4实际生产者的相容性、参与身份关联、重复/空/缺失/冲突反例验证。producer字段存在及旧run的None都不能单独证明新链通过或失败。

`oxford_eval_run.py`新增三个opt-in参数仅声明未完成消费接线；该脚本与`oxford_eval_geometry.py`仍拒绝>128训练深度相机。此128上限与官方NVS in23/out105/all128分母不同；249 CPU候选不代实际梯度名册。独立180s完整评测guard、全流程CPU dry-run和watchdog实际停止验证均未交。

## 已知下一验收范围

先确认当前R4 optimizer完成事件→完整真实梯度名册，再接FIX train-only配准、>128深度/几何同分母及固定140s/25m ROI与全窗ROI分列。保护旧global8入口、admission语义和128限制；不以新前置破坏旧调用。完成CPU证据和独审后才接受宿主运行，原预算未消耗。
