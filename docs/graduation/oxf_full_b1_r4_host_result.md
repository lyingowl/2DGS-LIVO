# OXF-FULL-B1-R4 · 宿主实测：训练完成，评测受限

2026-11-22 UTC。沿用 [R4合同](oxf_full_b1_r4_prereg.md) 和 [R6 CPU 放行证据](oxf_full_b1_r6_review.md)，用户另行批准此次 GPU 关键停点。唯一新 run：[20261122T_oxf_full_b1_r4](../../output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/)；旧R1失败保留。CPU prepare 和真实 `--write-argv-only` 均 exit0；R3副本组装、FIX源ID、完整TLS和实际 argv 已验。私有 loopback master :34165 / PGID110714，未启bag，退出只清理本次进程。真实评测调用清除了 B1_EVAL_RUN_SCRIPT/B1_TLS_360/B1_TLS_140，不跳LPIPS。

## 训练证据

训练 guard 467.669669 s、child_exit/exit0/group_reaped，真实READY，私有master cleaned。实际 consumed watermark 359.995905源秒（离散末样本，不能宣称达到精确360.000）；终端 checkpoint `terminal_009657.pth`（456631962 B），CPU负载结构核验通过，CUDA评测已实际加载渲染。R4 run_end 与完整性检查闭合，**9624 个有效优化事件、248 个唯一梯度相机**（9657 是终端 iteration，不是有效优化数），归因无缺失或冲突。末梯度相机源戳 1710257024.6747625，比最后 out 测试源戳晚 4.949945 s；该数是 roster 中参加过完成优化的最晚源时，而非最后一次 optimizer 事件的参与源时。watchdog 扫描 123247 条 R4 事件、6699 probe、19810 lifecycle 等记录，0 泄漏。历史深度绑定告警仍在，不把训练当启用了辅助监督。没有有效逐阶段显存峰值证据时不报告峰值。

## 完整 NVS 子阶段，双 ROI 几何未完成

独立真实评测入口通过实际产物门；实际 NVS（非替身）128 图及 248 份实际梯度深度/alpha 导出均落盘。render-only CUDA 122.849 FPS（host 121.678），NVS/深度子进程总 12.435 s；不是全流程吞吐。

| Split（图数） | PSNR dB 均值 / 中位 | strict SSIM 均值 / 中位 | LPIPS VGG 均值 / 中位 | 近黑像素面积均值 |
|---|---:|---:|---:|---:|
| in23（主） | 13.963 / 15.018 | 0.5328 / 0.5470 | 0.5781 / 0.5811 | 2.03% |
| out105（泛化） | 12.410 / 12.480 | 0.5592 / 0.5752 | 0.5328 / 0.5240 | 5.33% |
| all128（汇总） | 12.689 / 12.528 | 0.5545 / 0.5605 | 0.5409 / 0.5278 | 4.74% |

均值取 `eval_b1/nvs_and_depth/summary.json`，中位数及近黑（保存PNG的maxRGB<8）由同一128帧逐行记录和实际PNG读回。用 train-only official→online Sim3（中心施加尺度/旋转/平移，光轴仅旋转）与实际 248 梯度相机复算同一 j 10m/30° 联合支持：in23 23/23、out105 105/105（旧 out 0/105）；这是相机几何代理，不是表面覆盖或TLS精度。相对历史 in23 均值 12.495 dB，组合差 +1.468 dB，距22 dB仍差8.037 dB；out中位数比旧7.823 dB高约4.657 dB，近黑 30.90%→5.33%。单seed，不能判3seed达标或GATE单因素收益。

**评测 guard 179.959578 s、exit124、group_reaped=true**，已保存完整 NVS/深度，但没有任一 ROI 的 `geometry_metrics.json` 或最终 `b1_eval_summary.json`。TLS双ROI未测；从日志只能把超时定位到 NVS/导出之后的评测尾部，尚未测得具体几何算子瓶颈。两触CUDA阶段共647.629247 s，未超660 s；完整合同不算通过，不补跑。训练/私有master/评测均已退出。

后续建议先用已落盘深度与两个固定参考资产做有界 CPU 定点诊断/几何补评；只在另行批准的 CPU 口径下进行，明确与原180s未完成裁定分列。不重训、重渲染、改ROI或F1口径。
