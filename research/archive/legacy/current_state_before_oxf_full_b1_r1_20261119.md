# Current research state

2026-11-19 UTC。**`OXF-B1-CPU-FIX` 已完成并结案（`closed`，`ACCEPT WITH ERRATA`，4 项勘误已修毕重验，0 CUDA）**：FIX replay 全量 `6,725/6,725` 关键帧与 `3,743/3,743` 点云通过 `bag0.bag` 100% 来源与零泄漏验证（`001789.npz` 为先发图后发 sidecar 竞态，`pc[340]`/`pc[1021]` 及 `1,385` 帧尾差均归因于 `handleLIO` Pre-VIO odom 与 `publish_frame_world` Post-VIO 采色步进）；[B1 工作副本](../../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 闭合 `CameraProvider` 与 `PointCloudProvider` 双路径直连旁路并通过 `10,468` 真实载荷、分模态反例及 B1 `OXF_GATE_WORKCOPY` 回归；端到端预算分析（`434.06–442.71 s`）排除 `420 s` 并产出不含 `140/160/170` 的草稿候选配置。[解决报告](../../../docs/graduation/oxf_b1_cpu_fix_report.md) · [独审](../../../docs/graduation/oxf_b1_cpu_fix_review.md) · [Architect checkpoint](../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md)。

## In flight

当前无运行中后台任务；主会话 `afee8435-edc5-46d5-beef-4b2676d7bc6a`（Planner/Coder/Architect）与独立只读审查子代理 `0c6f4c0c-695e-4be9-86fc-3ad23315178c` 均已结束；**`0 CUDA`**，GPU 门禁仍关闭。

## Next action

待 Planner 与用户就 **`B1-R1` GPU 硬墙钟预算**拍板批准（未获批前严禁启动 GPU）：维持 `speed=1.0`、`360 s` 源窗口、`work_sec=419.0 s`（`C=READY+418.5 s`）、`<=2` 触 CUDA 阶段及强制工作副本与持续 R4 账本入参不变，在 **方案 A（`450+180=630 s`，紧余量 `7.29–15.94 s`）** 与 **方案 B（`480+180=660 s`，预算报告推荐安全缓冲 `37.29–45.94 s`）** 之间择一审批并正式登记 `B1-R1` 预注册后执行。[候选配置目录](../../../output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/candidate_configs)。

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。

Doc收口链接检查：links3196/broken23/new_broken0，exit0。
