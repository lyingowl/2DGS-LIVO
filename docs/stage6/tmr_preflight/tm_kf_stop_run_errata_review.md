# KF-STOP-3 最小报告勘误独立复核

日期：2026-10-22  
范围：只核 `tm_kf_stop_run_errata.md` / 勘误 delivery / `errata_hashes.sha256` 对此前两处报告意见的修订及原始产物未变。未重开机制、准备或 source 审查；未运行 CPU 测试、ROS/GPU；未修改原报告、旧 review、delivery/hash、源码、计划、冻结包或 attempt。

## 裁决

- **`errata_closed = true`**：所要求的两处最小报告勘误均准确补入，并保留了不能从证据确定的原因，不扩大原结论。
- **`report_with_errata_usable = true`（限原报告与勘误合读）**：可用于记录本次受限机制和合法端点结果；不能用于实时/服务通过、质量收益或 AUX 采纳结论。
- **底层 `receipt_reconciliation` 仍未解决**：4个 sync-completed 缺少对应 R4 `optimizer_completed` stage 的原因保持 unknown。这不妨碍勘误文件的“如实标未知”已闭合，也不把账本差异伪称解决。

## 两处意见核对

1. **Handshake 分母/计数已准确更正。** 勘误明确 prefix=8；prefix 后 release=11,710/11,710；published indices 0–11,717 共11,718（含 prefix），并保留 phase complete、released=true、failure=null、train/publisher rc=0。它明确禁止将 release 与 published total 写成同一数量。与此前 attempt 原始证据及独立复核一致。
2. **Optimizer 完成计数及未知原因已准确限定。** 438=StopGate及真实 sync completion；434=R4 `optimizer_completed` stage；419=434−15个 ready 后5秒 warm-up 事件，不进入 service window。4个 window 内 `optimizer_sync_completed` 没有对应 stage 的迭代1000/1100/1300/1400，原因明确写为 unresolved，不猜测、不合并计数。勘误同时说明这不改变本次438个sync completion和terminal合法性，也不升级 R4 服务结论。
3. **负面/未闭合边界未被改判。** 953/2,656仍是R4 transport-drop cohort；1,801仍是 bridge queue-full 数，不混算。113条约60,242,617–60,242,629 s dynamic-voxel latency/empty-clear 警告仍未诊断，无正向动态体素发布证据。R4实时/服务失败或不足、单臂无质量对照、AUX无收益结论及 g=0.5 s 非未来上界均保持。

## 不变性与交付 hash

`errata_hashes.sha256` 的8项均通过 `sha256sum -c`。原报告、原 review Markdown/JSON、原 `delivery.md`、原 `hashes.sha256` 的当前 hash 与勘误清单一致；原 attempt inventory 仍是109项，实际109文件逐项 hash 匹配，无缺项或额外文件。9 named source、16 consumed source、6 input hash 清单均与当前文件匹配；`errata_no_source_diff.patch`为0 bytes。冻结 anchor 和R2任务 patch 未变化。

| 勘误交付对象 | SHA256 |
|---|---|
| 勘误文档 | `216042fa0d073d5af2d4f4a1b97a4804fbe1e2666633e68d7ed6fb70aaef40bf` |
| 原报告（未改） | `e113d9afb6c5ad07f0348bad2f7c1dd0089a9128eb83c3a042ef274ceeb981dd` |
| 原 review Markdown（未改） | `a3958816ceeac351e66a4053a90aab5d56bc7cbaab8ca56221a1c00da635868b` |
| 原 review JSON（未改） | `c53de39144cb6b40a1bbdd96eb601deefa5235495c9a06873bfa95755a73703c` |
| 原 delivery（未改） | `32ce4719bccce8108118f71ac5d00b16513d7d7f87e55c2b2e5ed747b501688d` |
| 原 hashes 文件（未改） | `a74fc1bcf5e7c31189ef0ff819c47bd6f13e93adca85d3b2fd2602a7e2dc3e4b` |
| 冻结 anchor（未改） | `e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4` |
| R2 总任务 patch（未改） | `1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e` |

**最终裁定：** 本轮报告勘误闭合；报告与勘误合读可用且仅支持原限定结论。Receipt stage 差异原因、服务/实时、动态体素异常及其余原边界仍按原状态未闭合。本 Reviewer 到此停止。
