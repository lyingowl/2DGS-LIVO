# Architect checkpoint — OXF-FULL-B1-R2 — 2026-11-19 UTC

**实际命令验收：NO-GO，CPU A/B 证据不能直接用于 GPU 放行。** A 报告 141 项 producer→roster CPU 验证，B 的 >128 和 guard 测试使用 CUDA/renderer/checkpoint 替身，真实 CUDA、完整性能及末端消费仍待运行期验证；独立科学审查另行进行。实际命令存在下列阻断，必须由 Coder 修复并提交针对真实入口的 CPU 验证，再交 Architect / 独审，不以 GPU 作探针。

`cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh` 在真实 guard 命令尾部硬编码 `--skip-lpips`，违背官方 128 图的 PSNR/SSIM/LPIPS 合同；去除或改为明确仅测试 opt-in，并验证真实命令无该选项、缺依赖时如实失败。当前本机 `~/.cache/torch/hub/checkpoints/` 存在 `vgg.pth` 和 `vgg16-397923af.pth`，另有 `.partial`；文件存在不等于依赖可加载或 180 s 内完成，不能下载或以跳过冒充完成。

`train_b1_r1.sh` 在训练前要求 `ROS_MASTER_URI` 的 master 可达；`prepare_b1_r1.py` 只记录可达状态而不保证它。causal replay 仍需 `rospy.init_node`：实际启动须事先有经授权、隔离且可恢复的 private master，并统一传递 URI、生命周期和清理责任；不停止用户 master、不启动 rosbag。不要把当前会话可见性当作宿主最终状态。训练脚本遍历整个 JSON 文本查子串 `140/160/170`，源 UID、时间、路径或说明可能合法包含这些数字而被误拒；须改为仅检查实际影响期限/目标的结构化字段，核 360、419、480、1x，同时对旧预算字段残留做正负例。`prepare`/训练脚本固定 `20261119T_oxf_full_b1_r1` 及对应 status；必须确认新 run 身份、路径和全部生成配置/评测调用一致且不覆盖已有记录，不能通过删旧数据绕过新鲜目录门。

当前 `eval_b1_r1.sh` 以 180 s guard 包围 `eval_b1_r1.py`，后者以子进程执行 roster、两种 fit、渲染与几何；需以实际命令确认所有后代处于同一 guard 进程组并在正常/超时/异常时收尾，真实训练 guard、watchdog 和训练子进程同样核实。训练外 guard 是 launch+480，内部 C=READY+418.5、D=READY+419；必须核实际 config、运行期 READY、最终 checkpoint、已完成 participant 截止与真实最后梯度，计划释放不等于完成。训练正常退出、watchdog 状态及无泄漏、完整可恢复 checkpoint、闭合 roster 和本次配准是评测前置；缺任一受影响结果不测。

`b1_tls_prepare.py` 为独立 CPU 预计算全窗 GT 轨迹、TLS ROI 和 voxel 文件，设计上可在 GPU 前物化；当前 `output/cross_dataset/oxford_spires/geometry_b1_360s/` 未见可用目录。实际可写、输入可读、生成文件完整与 140 s 固定 ROI 分离仍须在获批 CPU 准备中验证；不预断已完成。后续若预算内无法完整输出 >128 深度或全窗 TLS，则有关指标 `not_measured`，不得静默截断。

**代码健康。** `python research/tools/code_metrics.py`：root `train_slam.py` 7339 行、`training()` 3109、241 flags；scene 2201 / 最长 404；scripts 379、utils 40，与 R2 基线一致。新评测 CLI 属 B1 opt-in，保留 legacy 语义需依已交回归与独审验证。此 checkpoint 只读现有源码和报告、检查缓存与目录；未重跑测试、未启动 GPU/ROS。

## 返修后定点状态 — 2026-11-19 UTC

只读当前最终文件：`eval_b1_r1.sh` 的实际 180 s guard 命令已去掉 `--skip-lpips`；`prepare_b1_r1.py` 和 `train_b1_r1.sh` 已由整份 JSON 子串扫描改为结构化预算字段检查，训练入口还显式核 target/checkpoint targets、deadline、split 与真实 READY 条件。`geometry_b1_360s/` 已有 `reference_trajectory_360s.npy`、`tls_prepare_360s.json` 和约 374 MiB 的 `tls_roi_360s_voxel002.npy`；文件存在不等于独立审查已验证域、分母和可读性。训练内 `--eval_skip_lpips` 是训练内评估选项，与独立 128 图评测 shell 不再强制跳过 LPIPS 的事实分开记录。

返修任务在 275 s 超时且无最终报告，Reviewer 两次未交正式结果；因此本次只确认上述源码和文件状态，**保留 NO-GO，不放行 GPU**，不将未交报告或测试结果推定为通过。固定 run ID / 新鲜路径、private ROS master 与清理责任、实际 guard 后代、闭合 participant roster/末梯度、LPIPS 缓存可加载及 180 s 实际性能仍须按本 checkpoint 和原卡经独立审查与 launch-ready 交接关闭。未重跑测试或启动 ROS/GPU。

## 宿主启动前签收 — 2026-11-20 UTC

独立 Hydrogen 审查为 `ACCEPT WITH ERRATA`，CPU 替身、未直接执行训练 shell 的覆盖边界保留。现有 `governance/preflight_cpu_report.json` 显示新组装副本的 scene / causal / R4 imports 均指向本轮 workcopy、CUDA 未初始化、FIX replay 与官方 split 正确、TLS360 ready、磁盘剩余 39.508 GiB、无 rosbag；其默认 localhost master 不可达与沙箱 GPU exit9 是该 preflight 时的视野，另据宿主实测 RTX 3060 6144 MiB / 桌面占用 933 MiB。release/R3 实物为 FIX、1x、360、READY+419、margin 0.5、hard 480、真实 READY 注入，run ID 一致；未见 model/R4/checkpoint 已存在。`private_ros_master.json` 记录独立 loopback `127.0.0.1:54095`、PGID 16592、ready；Planner 报告同 URI 的 getUri 已实测。只读核 `/tmp/oxf_b1_private_master.py`：将同一 URI 环境传给训练，启动自己的 session，退出 finally 仅清理该 master PGID，不启动 bag；其 180 s 等待超时须在操作时确认仍 ready。

**Architect 签收：在该私有 master 仍存活、同 URI 与新鲜目录再次确认的条件下，允许执行已批准的唯一 480 s 训练；评测须在正常退出、无泄漏、可恢复 checkpoint 和真实梯度/配准门成立后才进入独立 180 s 阶段。** 真实 CUDA 同步、终点、最后梯度、实际内存和 180 s 性能属于运行期证据，不作为事前已通过。任一 guard/身份/运行失败照实停止，不补跑。此签收不触发 release，不修改权限或进程。

## 唯一宿主启动后的最终 checkpoint — 2026-11-20 UTC

**结果：启动失败、未到 READY；撤销本次可启动条件签收。** `guard_status.json` 为 exit 0、315.487717 s、READY null；这只表示进程退出码，不能作为训练成功。实际 R3 `inputs.sqlite3` 两条分别为 cloud 与 RGB `unknown / bag run id mismatch`，未形成有效 point-cloud bootstrap；训练未完成，独立评测未启动。私有 master 账本为 `cleaned`。运行时成果、终点、梯度和质量均 `not_measured`；唯一启动机会已使用，任何再次训练须重新取得授权。

**原因与最小候选修正。** 已核实际工作副本 `train_slam.py:4248–4249` 将 release plan 的 `run_id=20261119T_oxf_full_b1_r1` 传给 `CausalReplayBridge.run_id`；`utils/causal_replay.py:225` 将其写为输入 provenance 的 `bag_run_id`。实际 R3 manifest `mapping.bag_run_id=20261119T_oxf_ram_fix`，`utils/tmr_boundary.py:242–245` 按不等判 unknown。两者应表达不同身份：新训练 run 与 FIX 源 replay；不能放宽 R3 检查、伪造源身份或改写历史数据。优先在新配置中明确 source/bag run ID，并在独立工作副本的 causal bridge 构造处传该真实源 ID；保留当前训练 run ID 给运行目录、ledger 与 READY 等原有语义。若采用其他兼容配置方案，须实证不会将训练运行 ID 误报成源身份、不会影响旧调用；源码接口改动先另行 landing 和授权。

**后续 CPU 验收条件（不授权重跑）。** 用真实 B1 `CausalReplayBridge → R3 ledger → CameraProvider/PointCloudProvider`，在 CPU 使用可控模型/ROS 表面替身，读取 FIX 的真实两条 bootstrap 事件及实际候选配置；确认 RGB 与 cloud 的 bag run ID 是 FIX、各自 R3 分类可接受，两个 provider 实际消费首图与首云并进入真实 READY 条件。构造训练 run ID 不同但源 ID 正确的正例、源 ID 不匹配反例（必须仍为 unknown 且不 bootstrap）、缺源 ID 与旧调用兼容反例；核对 R3 记录、事件身份、队列和 ready marker，替身不得宣称真实 CUDA 初始化/性能。CPU 成功仅证明该接口，不保证后续训练质量或预算。保留本次 guard、输入与错误账本；本次检查只读，未改代码或执行新实验。
