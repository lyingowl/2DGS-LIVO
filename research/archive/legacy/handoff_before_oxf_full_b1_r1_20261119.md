# Session handoff — OXF-B1-CPU-FIX closed (`B1-R1` awaiting GPU budget sign-off)

2026-11-19 UTC。[dossier](../../experiments/closed/OXF-B1-CPU-FIX/meta.md) · [报告](../../../docs/graduation/oxf_b1_cpu_fix_report.md) · [独审](../../../docs/graduation/oxf_b1_cpu_fix_review.md) · [Architect landing](../../../docs/arch/oxf_b1_cpu_fix_landing.md) · [Architect checkpoint](../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md) (`ok`)。

## In flight / roles

- 当前会话（`afee8435-edc5-46d5-beef-4b2676d7bc6a`）同时承担 Planner / Coder / Architect，严格使用 `CUDA_VISIBLE_DEVICES=""` 完成全部 CPU 核验（`0 CUDA`，未重录/重跑 ROS）。
- 独立只读 `research` 子代理（`0c6f4c0c-695e-4be9-86fc-3ad23315178c`）完成交叉审稿并裁定 **`ACCEPT WITH ERRATA`**；4 项非阻断勘误已同轮闭环修复并重跑验证。
- 后台任务：**无 running / in-flight 任务**；**`0 CUDA`**，所有 GPU 门禁保持关闭等待用户决策。

## Accepted scope and next action

1. **FIX replay 可继续作为冻结输入**：全量 `6,725/6,725` 关键帧（含 `001789.npz` 先发图后发 sidecar 竞态）与 `3,743/3,743` 点云（含 `pc[340]`/`pc[1021]` 及全部 `1,385` 帧 Pre/Post-VIO 步进尾差）100% 通过 `bag0.bag` 来源认证与零泄漏检查，无需重录或重跑；上游 VIO 消费全 bag 帧边界维持真实声明。
2. **B1 工作副本前置防护闭合**：[`build_b1_workcopy.py`](../../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 以 opt-in（默认 OFF、零新增 CLI flag、主仓与冻结产物零修改）闭合 `CameraProvider` 与 `PointCloudProvider`（单帧 + A5 批处理双路径）直连旁路，`verify_b1_cpu_fix.py` 全项通过（含 `10,468` 真实事件路由、分模态反例、旁路拒收及 B1 `OXF_GATE_WORKCOPY` `28+24` 回归）。
3. **下一步唯一决策（待 Planner/用户审批 `B1-R1` GPU 预算，本轮未放行）**：保持 `speed=1.0`、`360 s` 源窗口、`work_sec = 419.0 s`（`C = READY + 418.5 s`）与 `<= 2` 触 CUDA 阶段不变，择一审批：
   - **方案 A**：`450 + 180 = 630 s`（热缓存余量仅 `7.29–15.94 s`，偏紧）；
   - **方案 B（报告推荐）**：`480 + 180 = 660 s`（仅放宽外部 guard 硬截断，提供 `37.29–45.94 s` 安全缓冲）。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](../../protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
