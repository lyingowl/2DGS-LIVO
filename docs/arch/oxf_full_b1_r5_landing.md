# OXF-FULL-B1-R5 Architect landing — 2026-11-22

**范围。** 按已批准 `docs/graduation/oxf_full_b1_r4_closure_intake.md`，CPU ≤15 min，R4 实际评测入口门和轻量端到端收口；不启动 ROS/CUDA，不改变科学参数、480+180、冻结输入或历史 R1。优先在 `cross_dataset/oxford_spires/oxf_full_b1/r4_entry_gate.py` 修评测前门，以 `eval_b1_r4.sh → eval_b1_r1.sh --r4` 真实入口消费；在该目录新增本卡命名的轻量 CPU fixture/测试和输出记录。保留旧 R1 默认调用、旧评测契约与 R3 旧接口，不改核心 SLAM 或增加核心 CLI。

**门的真实对象。** 在评测 guard 启动前，R4 门必须要求可解析的本次 `release_plan.json`、`guard_status.json`，调用既有 R3 配置/来源校验以确保新训练 run ID、真实 FIX replay 与 source_bag_run_id / R3 mapping 一致；核 guard 明确成功结束、exit 0、进程组已回收和有效 terminal watermark。READY、非停止/非 insufficient 的 R3 与 terminal、可恢复 checkpoint、闭合 R4、clean watchdog 和无泄漏均为必要条件；缺失或不一致 fail closed，不能把 `None` exit、单纯非空文件或 exit 0 当成功。使用实际 guard 和 terminal schema 核实 watermark 与其来源、截止关系，不自行合成值。真实 `run_end` 仅可替代 R3 helper 所需的 closure 标识，不能通过解析异常字符串扩大豁免其他失败；优先结构化判定。未知或格式损坏记录不静默通过。未实证的真实 checkpoint 可恢复性需明确可核方法，不能把 size>0 写成已恢复。

**轻量验收。** 实际 shell 正例为新 run；分别构造缺 release/guard/READY/terminal/checkpoint/R4 closure、guard 未正常退出/未回收、错误 run/FIX replay/source、invalid watermark 和停止状态反例，断言均在任何评测/CUDA 子进程前拒绝。正例通过真实 prepare→eval shell→180 s guard→汇总，固定 128 官方 UID、150 实际 roster fixture、双 ROI；CPU 渲染替身与小 TLS 清晰标示，核完整 JSON、正常退出及后代回收。复用已有 128 图真实 CPU LPIPS 日志仅作分项，不能冒充完整 run 或 GPU 性能；重型原 fixture 已有有效证据则不重跑。受本轮改变的 guard / 停止路径做实际反例；默认 R1 入口/≤128 行为保持原合同，针对相邻影响做等价检查。输出可追溯命令、计数、JSON、失败和剩余缺口，超时交 partial。

**交接。** 以同一候选交独立 Neon 审查和 Architect checkpoint；真实 GPU、私有 master、实际训练末梯度和 180 s 性能归后续获批运行期。该 landing 不放行或启动 GPU；GPU 节点由用户决定。
