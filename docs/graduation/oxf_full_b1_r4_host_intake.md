# OXF-FULL-B1-R4 · 宿主入口接线与条件性单次运行（待审批）

**G7，承接 [R3 CPU 修复](oxf_full_b1_r3_report.md)。** 科学合同不变：同一 6 GiB 设备、seed1、TB-1 静态配置、GATE-on、冻结 FIX replay、1×、360 源秒，内部 work 419 s。保留原失败 run 和既有评测证据；不重录、不补跑、不使用失败目录。

**先交真实入口，CPU 上限 20 分钟。** 以新 run 为唯一训练/产物身份（建议 `20261120T_oxf_full_b1_r4`，启动前确保未使用），冻结采集身份仍是 `20261119T_oxf_ram_fix`。准备、训练、评测入口统一使用同一新目录，明确调用 R3 builder 和 `config_and_gate_r3.py` 的实际校验。用实际入口无 CUDA 验证生成配置、两 ID 在 READY / R3 输入中的语义与拒绝旧目录、错 source、旧工作副本；训练出口若无 READY、存在 measurement_stopped、无闭合 R4 或无终端 checkpoint，即使退出 0 也禁止评测。复用 R2/R3 已有效证据，不重跑无关测试。只改本轮宿主编排；如需改核心另过 landing。Architect验收、同一R3身份修复的正式独立Hydrogen审查以及最终新入口独立Hydrogen签收完成后才放行；当前R3独审缺失。指定模型不可用须请求用户批准替代，不自动代签。

**条件性宿主预算申请。** 使用私有 ROS master/同一 loopback URI，退出只清理本轮进程，不运行 bag。训练硬限 480 秒，训练正常且无泄漏、真实 checkpoint/账本/梯度及 train-only 配准检查成立后才进入独立 180 秒评测；合计 ≤660 秒、≤2 个触 CUDA 阶段，失败计入，不自动补跑。in23 为主口径（单 seed 报距 22 dB、非三 seed 达标）；out105 报泛化及近黑，all128 汇总。按冻结合同报 LPIPS、双 ROI/TLS、有效梯度端点、render-only FPS 与显存，缺证记 not_measured。新 run 保留实际命令、状态、时间与输出；Coder / 独立 Reviewer 使用 MCP 的独立 Hydrogen 会话。任何前门失败只交证据，不触 CUDA。不在本稿审批前登记或执行。
