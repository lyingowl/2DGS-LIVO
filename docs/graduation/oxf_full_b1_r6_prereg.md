# OXF-FULL-B1-R6 — bounded sparse-depth CPU fixture closure

2026-11-22 UTC。OXF-FULL-B1-R6由Neon托管范围裁决批准：≤8min纯CPU一次，仅修改fixture的稀疏有效深度；真实入口、128官方UID/150梯度相机、双ROI、guard JSON及真实评测实现均保持。再超时、需改评测或动GPU即停并交用户。

## Goal / question / comparison

G7：仅降低CPU fixture有效深度密度，能否在同一真实入口保留完整128/150分母与双ROI并产生可审计终态？沿用[R5全部治理与验收门](oxf_full_b1_r5_prereg.md)，不修改真实评测、科学数据/指标或训练合同。对照为R5保留候选和原部分证据，不重做科学轮。

## Frozen pass criterion and stop

必须通过真实shell正反例的release_plan/guard必存在、run/source一致、正常退出/回收、合法watermark、READY/闭合R4/checkpoint门；保留128官方UID、150梯度相机、360及140双ROI与同一真实入口。仅fixture稀疏有效深度可改；正式评测实现与同分母不变。最终JSON、guard JSON、命令/退出与后代清理证据须完整落盘并由独立Neon审核、Architect检查。局部日志不算通过，CPU替身不证明GPU性能。

单次纯CPU≤8min；再超时或需改真实评测/触GPU即停用户，不自动续跑。无ROS/CUDA；既有条件480+180/≤2阶段未使用，但本卡不放行宿主，首次GPU关键节点仍须用户检查。保护旧失败run。

## Roles and artifacts

Neon `gemini-4-neon-high`独立托管；范围裁决ieqh7d exit0，会话`53e089d0-4d31-4b61-a0ac-a88456056a0d`。Hydrogen独立Coder；最终技术审查与实现隔离。Architect落点及checkpoint继续；Doc仅机械登记。报告/正式独审拟`docs/graduation/oxf_full_b1_r6_report.md`和`oxf_full_b1_r6_review.md`，完整CPU日志/JSON保存于本轮诊断目录，不覆盖旧轮。
