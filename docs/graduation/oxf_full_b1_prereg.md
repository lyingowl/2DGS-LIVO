# OXF-FULL-B1 — approved preregistration

2026-11-19 UTC。用户批准[原步卡](oxf_full_b1_baseline_intake.md)，归属G7，别名OXF-FULL/B1。冻结输入为`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`；不重复前端派生/OBS/RAM扫参。以下原卡科学参数和门槛保持。

## OXF-FULL/B1 · G7 · 单臂回到固定 TB-1 静态配置

**问题与参照。** 以同一 6 GB 设备、seed1、virtual320、原 TB-1 训练参数与因果 provider/Latest-K4，在新冻结 replay 上显式启用 OXF-GATE，延长至 360 源秒，in23 距 22 dB 多远、out105 的近黑和外推质量是否改善？唯一新训练臂不扫参。历史参照 OXF-ENTRY 同 UID、seed1、旧前端、legacy、部分轨迹：in23 平均 PSNR 12.495 dB，out105 中位 7.823 dB，近黑面积 in/out 11.29%/30.90%。相对成绩包含前端修复、时间预算与准入变化，仅作组合比较。

**开 GPU 前的条件（在获批后执行）。** Architect 核实实际入口指向 FIX replay、新 run 目录及已验收 GATE 工作副本，原 global8 的 140/160/170 时限不得残留为有效参数；不改冻结 A6。以实际 provider/cacher/replay 入口做 CPU 隔离检查：官方128 UID 与训练、采色 UID、窗口、历史缓存的记录核对；以 held-out/unknown 反例证明拒绝发生在写缓存前，并核 source UID 到实际图像/点云颜色来源的链路。复用有效记录；仅有 manifest 零交集不能声称全链通过。若必要链路缺证或接口需改，停在 CPU，先过相应 landing/独审再提请放行。明确保留上一轮 b0_isolation_audit=PARTIAL_METADATA_ONLY，不能把旧卡“B0 全门通过”解释成自动授权。真实训练期只能验证的事件在 B1 持续记录，出现泄漏立即停止，不接受该跑成绩。

**评测与成功读法。** 用本次实际梯度相机身份与 FIX 运行坐标，按既有 train-only 流程冻结 official→online Sim3 和 online→TLS 刚体变换；不得套用旧 global8 变换、用留出帧拟合或把249候选当实际梯度相机。若配准不足，受影响指标不出结论。正常退出、checkpoint 可恢复、实际末梯度与最后 out 源时对账；报全图 PSNR/SSIM/LPIPS 逐帧均值及中位数，in23 为主、out105 单列、all128 参考。单 seed 只报距 22 dB 差，三 seed 方可判数据集通过。报真实同一训练相机 10 m/30° 联合支持、近黑面积、TLS F1@0.10 m、render-only FPS 及峰值显存；旧 out 支持 0/105，时间可达不是几何支持。

**预算、产物、独审。** 申请 CPU 准备≤30分钟，GPU 训练≤420墙秒、评测≤180墙秒，合计≤600秒/≤2个触 CUDA 阶段；含失败，不自动补跑。新 run 保留逐帧/逐事件记录、配置、日志、checkpoint、渲染与上述对账；依协议登记预注册、报告和独审。Coder 与 Reviewer 分别用独立 Antigravity Gemini 4 Hydrogen 会话。用户已批准本卡；完成上述CPU隔离/来源门和Architect条件之前不启动GPU。

## Roles and record paths

Architect准备中，landing拟`docs/arch/oxf_full_b1_landing.md`；核心/接口变动先过landing，冻结A6不改。Coder和独立Reviewer分别使用Antigravity `gemini-4-hydrogen-high`独立新会话，尚未派发；不可用须请求决定，不自动替换。报告`docs/graduation/oxf_full_b1_report.md`、独审`docs/graduation/oxf_full_b1_review.md`；新独立B1 run位于`output/cross_dataset/oxford_spires/runs/`，不覆盖FIX或历史测量。CPU准备≤30min；真实训练期事件仍需持续记账，出现泄漏立即停止且不接受该跑成绩。
