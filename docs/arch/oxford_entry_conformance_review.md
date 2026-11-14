# Oxford 入口第二次定点复核

结论：**暂不启动 global 8**。前轮 1–5 的主要修复已落实，但真实 consumer 首次 15 秒 probe 存在两个直接阻断，交原 Coder 最小修复；不追加 ROS/GPU 预跑或第九次派生。

`integration/tools/oxford_bridge_consume.py:219` 在 `out['probe_checks']` 处使用未赋值局部变量 `out`；到达 15 秒即抛异常，无法通过或正常写 probe。应先构造当前状态并将检查结果和 projected bytes 一起原子写入 `probe.json`，失败时如实写 incomplete、非零退出，并让 controller 清理本次私有组。当前 CPU 测试只调用 `probe_checks`，未覆盖实际分支；增加 CPU 对实际 probe 写入/成功继续与失败退出的回归。

同文件 `probe_checks` 用 `cloud_pending == 0` 判当前无待配对，但 bridge `_oxford_stats['cloud_pending']` 是累计入 pending 次数，成功匹配并不减；任何先云后侧车的正常交错都会导致该门永久失败。通过锁下的实际 pending 长度提供当前 gauge，累计计数保留独立名称；测试先云后侧车已配对后 gauge 为零、累计数非零，过期/冲突仍如实拒绝计数。两处修复后再进行本次定点复核。

已核：consumer 显式 `imu_fastlivo` 加载 YAML T_il；`cpu_verify_gs_env.log` 真实 reader 投影和合法非对称 SO(3) fixture 通过。controller 先等三订阅再播放、监测私有组 wall/memory 并清理；真实图像和 cloud 消费、首帧及输出配对留给同一次 10–15 秒验证。录制 cap 已从 14 GiB 同时扣 512 MiB checkpoint/eval 和 64 MiB log/temp 预留，检查 free≥4 GiB；容量不足如实中止。桥接 cloud meta 查询和 pending 配对现共享锁，A6 CPU 日志 60 对并发测试通过。有效完整 frontend build 与正确 workspace 来源证据沿用，不需重新构建未改 C++。

此前 static 接口决定不变：保留 S1、LatestK4 和 A6 Q_clean 核心，关闭动态 ROI/sourcefilter，不传 detection cache；真实 Oxford GPU 命令和治理文件由 Coder 在后续准备，不阻 CPU 派生，但不是现成可执行方案。运行时必须按既定唯一 source140/wall210 限制，首段通过不中断继续；失败保留记录，不自动第九次。

## 首段 probe 恢复原验收合同

现 `probe_checks` 将 unknown、expiry、duplicate 和瞬时 pending 都要求为零，收紧了原合同。修复时以真实 RGB+odom 配对消费、合格 cloud 消费及源进度为必需；每个被接受/记录的身份、几何和采色来源须正确，heldout/unknown 不得进入记录。incomplete、预算失败及真实来源冲突/错配阻断。无采色云、heldout、unknown 的安全拒绝和 pending 到期/重复拒绝应分别量化并证明未进入记录；短暂在途 pending 本身不构成失败。不得仅因一次合法拒绝或瞬时 pending 中止唯一运行，也不能以拒绝计数充当已证明无泄漏。保留预算和进度条件，不增加阈值或新实验。

## 第三次定点关闭：可执行唯一 global 8

前述两项已修复：consumer 正确构造并写 probe 状态，bridge 在锁内提供当前 pending gauge；安全拒绝和短暂 pending 不再作为零计数硬门。实际 consumer 控制循环 CPU 回归覆盖成功继续、瞬时 pending、安全拒绝和真实冲突导致 incomplete，日志实际路径为 `integration/verification/consumer_control.log`（报告所述 `consumer_control_test.log` 文件名不符）。这是模拟 ROS/bridge 边界的 CPU 证据，不是现场运行结果。

输入架构符合性允许执行唯一 global 8：使用已准备 controller，实际三流订阅消费、身份/几何/颜色与预算在同一次前 10–15 秒核实；通过后不中断继续，失败保留记录、不自动第九次。此前有效 build/CPU 证据沿用。GPU static 命令及治理文件仍由后续阶段生成，科学门见 `oxford_scientific_eval_handoff.md`。
