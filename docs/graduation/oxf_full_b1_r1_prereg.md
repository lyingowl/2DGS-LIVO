# OXF-FULL-B1-R1 — approved GPU preregistration

2026-11-19 UTC。用户已批准OXF-FULL-B1-R1：训练launch→exit≤480墙秒、独立评测≤180墙秒，合计≤660s/≤2触CUDA阶段，含失败且不自动补跑。固定seed1/GATE-on/FIX replay/1x/360源秒、work_sec=419.0（C=READY+418.5s）；使用已审CPU-FIX B1副本，真实事件隔离及新train-only坐标合同不变。Architect须确认实际命令，Coder/Reviewer分别独立Hydrogen，尚未派发。

## 已审输入与执行前门禁

冻结输入`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`；复用[CPU-FIX独审](oxf_b1_cpu_fix_review.md)、[报告](oxf_b1_cpu_fix_report.md)及[checkpoint](../arch/oxf_b1_cpu_fix_checkpoint.md)。执行副本由`cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py`装配，不能回退为未加固OXF-GATE副本。CPU60x/_DummyGaussians只证明路由，不作为本轮1x CUDA时序或真实训练隔离证据；真实事件持续记录，泄漏立即停止且不接受成绩。

Architect在启动前确认实际训练/评测命令、新run/model、480s launch硬guard、180s评测guard、419s work与R3 deadline/stopgate一致，去除旧140/160/170及420有效残留。必须显式同时传入`--causal_replay_dir`、`--oxford_split_manifest`、`--oxf_gate_source_continuity`、`--tmr_release_plan`、`--tmr_r3_manifest`、`--tmr_r4_dir`。候选配置目前仍为草稿，须由执行owner生成与实际新run对应的批准配置，不把文档批准当已核命令。冻结A6、FIX和历史产物不改、不重派前端。

## 沿用原B1科学合同

**问题与参照。** 以同一 6 GB 设备、seed1、virtual320、原 TB-1 训练参数与因果 provider/Latest-K4，在新冻结 replay 上显式启用 OXF-GATE，延长至 360 源秒，in23 距 22 dB 多远、out105 的近黑和外推质量是否改善？唯一新训练臂不扫参。历史参照 OXF-ENTRY 同 UID、seed1、旧前端、legacy、部分轨迹：in23 平均 PSNR 12.495 dB，out105 中位 7.823 dB，近黑面积 in/out 11.29%/30.90%。相对成绩包含前端修复、时间预算与准入变化，仅作组合比较。

**开 GPU 前的条件（在获批后执行）。** Architect 核实实际入口指向 FIX replay、新 run 目录及已验收 GATE 工作副本，原 global8 的 140/160/170 时限不得残留为有效参数；不改冻结 A6。以实际 provider/cacher/replay 入口做 CPU 隔离检查：官方128 UID 与训练、采色 UID、窗口、历史缓存的记录核对；以 held-out/unknown 反例证明拒绝发生在写缓存前，并核 source UID 到实际图像/点云颜色来源的链路。复用有效记录；仅有 manifest 零交集不能声称全链通过。若必要链路缺证或接口需改，停在 CPU，先过相应 landing/独审再提请放行。明确保留上一轮 b0_isolation_audit=PARTIAL_METADATA_ONLY，不能把旧卡“B0 全门通过”解释成自动授权。真实训练期只能验证的事件在 B1 持续记录，出现泄漏立即停止，不接受该跑成绩。

**评测与成功读法。** 用本次实际梯度相机身份与 FIX 运行坐标，按既有 train-only 流程冻结 official→online Sim3 和 online→TLS 刚体变换；不得套用旧 global8 变换、用留出帧拟合或把249候选当实际梯度相机。若配准不足，受影响指标不出结论。正常退出、checkpoint 可恢复、实际末梯度与最后 out 源时对账；报全图 PSNR/SSIM/LPIPS 逐帧均值及中位数，in23 为主、out105 单列、all128 参考。单 seed 只报距 22 dB 差，三 seed 方可判数据集通过。报真实同一训练相机 10 m/30° 联合支持、近黑面积、TLS F1@0.10 m、render-only FPS 及峰值显存；旧 out 支持 0/105，时间可达不是几何支持。


## 本轮预算、产物与角色

本轮用户明确选择480＋180=660s，不再沿用历史420＋180=600s或未选450＋180。上限覆盖各阶段从launch到退出、初始化、排空与保存；失败触CUDA也占阶段与累计时间，不自动补跑、不因剩余预算另加阶段。work_sec419不是额外419s预算，不能与硬guard混用。预计434.06–442.71s只是工程估计，不保证完成。

新独立R1 run保留actual_commands、release/R3配置、逐帧/逐事件R4账本、READY/退出/checkpoint/实际consumed与gradient watermark、渲染及评测记录。报告`docs/graduation/oxf_full_b1_r1_report.md`，独审`docs/graduation/oxf_full_b1_r1_review.md`。Architect准备并确认实际命令；Coder与独立Reviewer分别Antigravity `gemini-4-hydrogen-high`独立新会话，未派发。模型不可用请求决定、不自动替换。历史B1 CPU_NO_GO及CPU-FIX审结不追改；新GPU结果not_measured。
