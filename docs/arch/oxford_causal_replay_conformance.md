# OXF-ENTRY：因果训练与评测接口复核

**架构符合性允许执行原授权的唯一 O-2 训练和条件式独立评测。** 2026-11-16 定点复核的输入、预算及评测接口问题已修复并有 CPU 证据；真实训练、CUDA、PointCloudProvider 和科学结果仍待该次运行，不构成独立科学 PASS。使用已有 global8 派生，不重放前端或自动补跑。

## READY、工作截止和绝对硬上限

实际 A6 实验副本提供 R3 manifest，emitter 以原 provider 接收首个合格云和 train 相机后建立真实 READY，释放剩余事件；`first_remaining_progress_sec` 来自实际 prefix。轻量索引按需读 payload，保留实际 LatestK4、history、S1、live 队列满时 drop 和 heldout 隔离。记录处理壁钟用于已批准的因果释放；严格统一入口 monotonic 未保存，不声称逐包原序。真实 source140 仍是目标，按 1× 记录时序预算内未达则按实际水位报告 partial，不能压缩、延时或补跑。

`integration/tools/oxford_guard.py` 现将 READY+160 作为内部 R3/R4 stop gate 的工作截止记录，不在该时刻发终止信号；内部停优化后允许 terminal 封存与 checkpoint 正常收尾。独立 guard 以子进程 launch+170 为绝对硬上限，覆盖启动、READY 等待和整组退出；若更早耗尽则如实记 incomplete。组长先退出后的存活子进程依实际组状态回收，等待与 grace 不越硬限。`oxf_entry_cpu_guard_test.log` 的实际 CPU child 在工作截止后正常生成 checkpoint 替身、未收到 SIGTERM 并在 hard 前退出，同时保留硬截止、组长先退和忽略 TERM 的回归通过证据。评测进程另以 launch+180 为上限，两 CUDA 阶段累计≤350 秒。

## 评测准备与剩余运行证据

RGB 保留 CHW 三通道；官方 NVS→online 相机只对中心应用 Sim3 尺度，旋转保持 SO(3)；官方 processed 图按自身 K 映射到实际 bridge 的 virtual320 射线和有效域，评测入口会先创建日志目录。受影响 CPU 合同和 shell 测试通过。官方 in23/out105 均 heldout；实际 admitted 列表、checkpoint、train-only 参考拟合在训练后产生，不是训练前文件存在性门。官方色彩处理链未知作为光度可比性限制单列，TLS 几何独立。具体科学交接见 `oxford_scientific_eval_handoff.md`；正式运行后由独立 Reviewer 审查真实结果。

## Architect code-health checkpoint（CPU 修复后）

root `code_metrics.py` 基线与修后报告一致：`train_slam.py` 7339 行、`training()` 3109 行、241 flags；`scene/__init__.py` 2201 行；scripts 378、utils 40。root 与 `integration/source/repo` A6 实验副本是不同源码，以上数字不描述后者；冻结 A6 源不改。本轮 root `training()` 无增长；新 guard `--hard-sec`、`--work-sec`、`--startup-sec`、`--watermark-path` 标为 `[OXF-ENTRY, experimental]`。**waiver：** 3109 行 `training()` 是存量债务，本次修复在 guard/eval 薄层；最终实验关闭时再做 metrics 与 flag lifecycle checkpoint。
