# OXF-FULL-B1-R4 Architect checkpoint — 2026-11-22 UTC

**实际入口验收：暂不签收。** Coder 1120 s 超时，未交最终报告；Reviewer 正在审查。已有 `prepare_b1_r4.py`、`train_b1_r4.sh`、`eval_b1_r4.sh` 为薄 opt-in 包装，调用原 R1 入口的 `--r4`；`r4_entry_gate.py` 接 R3 构建器、配置校验及评测前真实训练产物门，`b1_r4_entry.json` 列新 run、FIX 源及 480/419/360/180/1x。源码可见 prepare 使用 R3 构建，eval 在 180 s guard 前调 `check-eval`；这建立候选接线，不等于完成实际命令验收或旧入口兼容验收。

临时 CPU fixture 有 128 图及 LPIPS 日志，但未交完整最终 JSON/退出状态，不能据此判完整 end-to-end、超时收尾、分母或 guard 测试通过。须由 Coder / 独立 Reviewer 补交可追溯的完整结果，核默认 R1 与 R4 参数、实际 import、错来源/READY 缺失/measurement_stopped/无 checkpoint/未闭合账本反例，以及同一进程组硬停和完整不截断评测；不以 GPU 填缺。现有 R3 gate 通过错误原因列表适配真实 `run_end`，应核只豁免该单项且异常 guard 状态无误放行。最终合成正例仍非真实 CUDA 训练或真实性能。

root `python research/tools/code_metrics.py` 当前 scripts 379、utils 40；root 四个核心文件 Git diff 为空，既有 root 基线 7339 / training 3109 / flags 241、scene 2201 / 404 不因 R4 接线增加核心 flag。下一步以 Reviewer 对同一候选的实际审查和完整 CPU 证据为前置；真实 GPU、私有 master、唯一预算须另按批准条件执行。本 checkpoint 未运行脚本、ROS 或 GPU，也未重跑测试。
