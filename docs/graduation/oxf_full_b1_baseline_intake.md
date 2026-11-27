# Oxford 全窗 replay 交接与 B1 基线步卡（待审批）

**Planner 裁定，2026-11-19。** 对照 [FIX 报告](oxf_ram_fix_report.md)、[独审](oxf_ram_fix_review.md) 与实际运行账本、replay 文件和双臂 JSON：本 Oxford 配置上，内存保护停机阻塞已解除；采用 `20261119T_oxf_ram_fix/replay/` 为下一轮冻结输入，不重复 OBS、前端派生或 RAM 扫参。复核结果为 6,725 KF、3,743 clouds、361.195892 源秒、控制器正常完成；GATE 249 候选的末次准入比最后 out 晚 6.400 s。修复包的实测不拆为单因素效果；7.42 mm 是两次独立运行在重叠段的对齐差，不是对 GT 的定位精度。FIX 报告最低可用内存 9,069.645 MiB，与 1 GiB 门的差为 **7.857 GiB**。旧 Sparse Map Size 在该调用中计 LIO 桶，不能作为 VIO 驻留桶数。

## OXF-FULL/B1 · G7 · 单臂回到固定 TB-1 静态配置

**问题与参照。** 以同一 6 GB 设备、seed1、virtual320、原 TB-1 训练参数与因果 provider/Latest-K4，在新冻结 replay 上显式启用 OXF-GATE，延长至 360 源秒，in23 距 22 dB 多远、out105 的近黑和外推质量是否改善？唯一新训练臂不扫参。历史参照 OXF-ENTRY 同 UID、seed1、旧前端、legacy、部分轨迹：in23 平均 PSNR 12.495 dB，out105 中位 7.823 dB，近黑面积 in/out 11.29%/30.90%。相对成绩包含前端修复、时间预算与准入变化，仅作组合比较。

**开 GPU 前的条件（在获批后执行）。** Architect 核实实际入口指向 FIX replay、新 run 目录及已验收 GATE 工作副本，原 global8 的 140/160/170 时限不得残留为有效参数；不改冻结 A6。以实际 provider/cacher/replay 入口做 CPU 隔离检查：官方128 UID 与训练、采色 UID、窗口、历史缓存的记录核对；以 held-out/unknown 反例证明拒绝发生在写缓存前，并核 source UID 到实际图像/点云颜色来源的链路。复用有效记录；仅有 manifest 零交集不能声称全链通过。若必要链路缺证或接口需改，停在 CPU，先过相应 landing/独审再提请放行。明确保留上一轮 b0_isolation_audit=PARTIAL_METADATA_ONLY，不能把旧卡“B0 全门通过”解释成自动授权。真实训练期只能验证的事件在 B1 持续记录，出现泄漏立即停止，不接受该跑成绩。

**评测与成功读法。** 用本次实际梯度相机身份与 FIX 运行坐标，按既有 train-only 流程冻结 official→online Sim3 和 online→TLS 刚体变换；不得套用旧 global8 变换、用留出帧拟合或把249候选当实际梯度相机。若配准不足，受影响指标不出结论。正常退出、checkpoint 可恢复、实际末梯度与最后 out 源时对账；报全图 PSNR/SSIM/LPIPS 逐帧均值及中位数，in23 为主、out105 单列、all128 参考。单 seed 只报距 22 dB 差，三 seed 方可判数据集通过。报真实同一训练相机 10 m/30° 联合支持、近黑面积、TLS F1@0.10 m、render-only FPS 及峰值显存；旧 out 支持 0/105，时间可达不是几何支持。

**预算、产物、独审。** 申请 CPU 准备≤30分钟，GPU 训练≤420墙秒、评测≤180墙秒，合计≤600秒/≤2个触 CUDA 阶段；含失败，不自动补跑。新 run 保留逐帧/逐事件记录、配置、日志、checkpoint、渲染与上述对账；依协议登记预注册、报告和独审。Coder 与 Reviewer 分别用独立 Antigravity Gemini 4 Hydrogen 会话。未批准前不登记、不启动 GPU。
