# OXF-B1-CPU-FIX — 预注册方案（来源全量核验、Provider 旁路闭合与 B1 预算拆解）

- **实验 ID**：`OXF-B1-CPU-FIX`（归属 `G7`；响应 [`docs/graduation/oxf_full_b1_planner_synthesis.md`](oxf_full_b1_planner_synthesis.md) 与用户核查解决要求）
- **日期**：2026-11-19 UTC
- **资源与预算限制**：纯 CPU（`CUDA_VISIBLE_DEVICES=""`、`torch.cuda.is_initialized() == False`），总包上限 `<= 30 min`；零 ROS 录制、零 GPU 训练/评测、零主仓库核心源码修改、零删改 FIX replay 或历史产物。

## 1. 核心科学/工程问题（均须以实测数据与独立审查闭环）

1. **FIX Replay 物理来源与两大异常定点闭环**：
   - `keyframes/001789.npz`（`cam0:1710256759.177732495`）为何 `oxford_publication_ns == 0`？其压缩像素、MD5 与 `bag0.bag` 精确 UID 重建是否逐字节一致（`max_uint8_diff == 0`）？
   - `pc[340]` 与 `pc[1021]` 抽样点云为何出现 `20.41%`/`15.99%` 点 `> 1.1` u8（`max = 6.365`/`11.945` u8）？是否来自 C++ `handleLIO` 发布 `/aft_mapped_to_init` 早于 `handleVIO` EKF 更新 `new_frame_->T_f_w_` 所致毫米级/百毫度级位姿差，还是错帧采色？
   - 能否直接在现有静态数据上进行 **100% 全量 `6,725/6,725` 关键帧与 `3,743/3,743` 点云** 同 UID 物理核验（替代 `0.40%`/`0.37%` 抽样），同时诚实保留“上游 FAST-LIVO2 VIO 仍消费全部 `bag0.bag` 帧”边界？
2. **真实载荷全链隔离与旁路防护闭合**：
   - 经 [`docs/arch/oxf_b1_cpu_fix_landing.md`](../arch/oxf_b1_cpu_fix_landing.md) 在 B1 工作副本闭合 `CameraProvider` 与 `PointCloudProvider` 的 opt-in 旁路阻断后，验证：
     - (a) **真实 FIX 全量 10,468 事件**经 `CausalReplayBridge`（仅加速重放用于 CPU 路由检查，不用于墙钟可行性声明）驱动实际 `CameraProvider`、`A3ObservationQueue`、`CameraHistory`、`RepresentativeReplayPool` 与 `PointCloudProvider`（CPU `GaussianModel` 桩显式标注仅覆盖路由/非 CUDA 锁），全部入窗/历史/池/观测/点云 `color_source_uid` 与官方 128 留出 UID 零交集，`test_cameras == []`、`history_test_count == 0`；
     - (b) **端到端反例**分别输出 keyframe 与 cloud 的 `skipped_test` / `skipped_unknown`，并在写入任何队列/缓存前后快照验证拒收发生于入队前；同时说明 `Cam0SplitIndex` 稀疏留出黑名单对合法未列名 `cam0:<ts>` vs 非法/缺失 UID 的判定口径；
     - (c) **直连旁路反例**证实绕过 `CausalReplayBridge` 时 `CameraProvider` 与 `PointCloudProvider` 均在写缓存/写地图前拒收（`test_cameras_uids == []`, `history_test_count == 0`, `pointcloud_provider_bootstraps == 0`）；
     - (d) **Default-OFF 等价性**与现有 `OXF-GATE` 回归套件（`28 + 24 + 15`）全通过；
     - (e) 静态单一入口锁校验与明确区分“CPU 可验证路由 vs 未来 GPU 持续事件账本”。
3. **1x/360 s 启动—运行—保存预算拆解与候选配置包**：
   - 实测本机 Python/`torch`/`rospy` 初始化与 `CausalReplayBridge._load(10,468)`（冷/热缓存声明）、结合历史 RTX 3060 `compensation1` 实测的 CUDA bootstrap、`DRAIN`、`terminal_checkpoint` 保存及 `FlowLedger.close()` 耗时，对照 `READY + 416.807294 s`（360 s 首帧）与 `READY + 418.038573 s`（末帧 `361.196 s`），精确量化 **`450 s` 候选 vs `470–480 s` 缓冲**的剩余余量与缺口；
   - 生成严格剔除旧 `140/160/170` 残余的候选 `release_plan.json`、`r3_manifest.json` 与只读模板脚本供 Planner 与用户审批 B1-R1。

## 2. 产物路径与独立审查

- 脚本：`cross_dataset/oxford_spires/oxf_full_b1/{build_b1_workcopy.py,verify_fix_full_provenance.py,verify_b1_cpu_fix.py,analyze_b1_budget.py}`
- 机读摘要：`output/cross_dataset/oxford_spires/diagnostics/oxf_b1_cpu_fix/`
- 报告：[`docs/graduation/oxf_b1_cpu_fix_report.md`](oxf_b1_cpu_fix_report.md)
- Architect 收口：[`docs/arch/oxf_b1_cpu_fix_checkpoint.md`](../arch/oxf_b1_cpu_fix_checkpoint.md)
- 独立只读审查：[`docs/graduation/oxf_b1_cpu_fix_review.md`](oxf_b1_cpu_fix_review.md)
