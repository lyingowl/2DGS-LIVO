# Architect checkpoint — OXF-FULL-B1-R5 — 2026-11-22 UTC

**Verdict：refactor-needed / CPU 收口未完成，不放行 GPU。** Coder 在 850 s 超时，落下实际 `r4_entry_gate.py` 修订与 `verify_b1_r5_entry_cpu.py`；现有临时 fixture 日志覆盖 128 图（LPIPS 替身）、150 roster 与 360 ROI 的 150 相机、约 288 万重建点，但未到第二 ROI 或最终 JSON，不能作为完整端到端/正常退出通过。独立 Neon 审查进行中；不重跑测试。

当前门已采用结构化 guard 检查：要求 child_exit / exit 0、无 termination reason、group_reaped、READY 与 terminal watermark 一致，并通过 CPU `torch.load` 检查 checkpoint 基本 tuple 结构；实际模型能否恢复仍须运行期验证。R4 closure 解析 JSON 并识别 `run_end/flow_closed`，本次只读检查不代替完整反例与独审。完整的真实 shell 正负例、两个 ROI 最终汇总和 guard 正常/异常后代回收证据仍须交付，缺失保持阻断。

**建议修 fixture 的成本，而非改评测合同。** 现有 CPU 渲染替身对每张相机填满 320×240 的有效 depth/alpha，stride 2 下每张约 19,200 点、150 张共 288 万点，使几何评估远超轻量目的。可在仅测试替身中稀疏设置有效 alpha/depth（例如每张保留少量分布明确的有效像素），保证每张非空、150 相机逐项核验及两 ROI 均被覆盖；保留 128 官方身份、150 roster、真实几何消费接口、阈值与断言，不能改生产 renderer、真实 ROI/TLS、科学分母或实际评测阈值。复用已有真实 128 图 CPU LPIPS 日志作为独立分项，不把替身 LPIPS 当真实数值。该建议不自行扩大已授权时间；由 Planner 决定继续及预算。

root `code_metrics.py` 为 `train_slam.py` 7339 / training 3109 / 241 flags、scene 2201 / 404，和基线一致；本 checkpoint 只读源码与现有证据，未启动 ROS/GPU或重跑测试。完成 JSON、可追溯命令与独审前不签收。
