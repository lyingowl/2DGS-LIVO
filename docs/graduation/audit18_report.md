# AUDIT-18 R0 执行报告

报告时间：2026-11-12T06:08Z（返修后，运行时 UTC）
执行者：单一 Coder / run owner。模型实际顺位：DeepSeek v4.1 Flash Free（429）→ GLM5.3 Flash Free（429）→ OpenCode Go DeepSeek v4.1 Flash（当前）。
复核状态：独立 Reviewer Codex 已给出 **REQUEST CHANGES**（Gemini 超时、无裁定、不记为已审）；本次按 `docs/graduation/audit18_review_codex.md` 做唯一一次定点返修，等待 Codex 定点确认。**未自评 PASS，未自评独审关闭。**
写入范围：`output/graduation/audit18/`、`docs/graduation/audit18_report.md`、`docs/graduation/external_online_readiness.md`；根 `scripts/` 仅新增 `benchmark_terminal_render.py` 与其定点测试。返修响应：`docs/graduation/audit18_repair_response.md`；勘误：`output/graduation/audit18/errata_20261112.json`。

## 0. 一句话结论

| 任务 | 机械完成 | 科学结论 | 是否阻断后续声明 |
|---|---|---|---|
| R0-T | 物理旁路/单次重放完成 | 正式 ATE **NA**；仅给出异原点、外参未核实的 SE(3) 诊断代理 RMSE 0.145757 m | 是：不能称定位 ATE，不能修旧 D01 NA；前置 CPU 门/冻结时序未证 |
| R0-F | 测量完成 | 120 次纯渲染完成；CUDA-event 266.4668 FPS，host 同步 262.6051 FPS | **原单会话协议 FAIL（2 次触 CUDA）**；数值仅限第二次有效会话的纯渲染吞吐，不能外推端到端 20 Hz |
| R0-P | 是 | 27.3 dB 与 8 GB 均**无法归属**；保持 UNRESOLVED；observation 分母已修正为 received message | 是：不能把 27.3 dB 写成项目结果 |
| R0-B | 是 | Gaussian-LIC 本地 **NOT READY**；关闭 depth_completion 不能绕过构造阻断 | 是：不得开展外部对比或宣称同协议 |

## 1. R0-T：源状态时间与独立 FAST-LIVO2 重放

### 1.1 结果

| 指标 | 数值 | 单位 | 来源 | 符号/口径 |
|---|---:|---|---|---|
| 成功构建墙钟 | 76 | s | `timebase/attempts/build_attempt3.log`，RC=0 | 仅 attempt3 成功构建；三次诊断总时长未测，不是 30 min 总账 |
| rosbag play 墙钟 | 143.432677243 | s | `timebase/attempts/replay_attempt1/` | 仅 play 进程；<210 s；play_rc=0 |
| 重放 meta 起末 | 163 | s | `attempts/replay_attempt1/meta.txt` | 含启动/排空/关闭；05:21:23–05:24:06Z；<210 s |
| 发布 LIO 状态 | 2800 | states | `timebase/states.csv` | 计数 |
| 冻结窗口内有效状态 | 2798 | states | 窗口 `[1732437229.7428532, 1732437369.7428532]` | 计数 |
| 重复/冲突/非单调 | 0 / 0 / 0 | states | `timebase/timebase_audit.json` | 计数，均为 0 |
| 窗口内匹配 GT | 2793 / 2798 | matches | `timebase/ate_summary.json` | 5 个未匹配来自 GT 间隙 |
| 匹配覆盖率 | 0.998213 | 比例 | 2793/2798 | 0–1 |
| 诊断 SE(3) RMSE | 0.145757 | m | `timebase/ate_summary.json` | 误差幅值，非有符号偏差；固定 scale=1 |
| 诊断 SE(3) mean | 0.130731 | m | 同上 | 误差幅值 |
| 诊断 SE(3) p95 | 0.227689 | m | 同上 | 95 分位误差 |
| 正式 ATE | **NA** | — | `timebase/ate_summary.json` | 外参未证明，不能计算 |

诊断轨迹源：`timebase/trajectory_source.tum`；GT：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.txt`。匹配/对齐协议复用 `cross_sequence/ate_eval.py` 的语义：确定性最近时间、`|dt| <= 0.02 s`、单次全局 SE(3) Umeyama、scale 固定为 1，无 τ 扫描、无首/末/平均挑选。精确 RMSE 为 0.1457569392 m。

**前置门未证**：`source_freeze.json` 记录 05:32:15Z，晚于真实重放 05:21:23–05:24:06Z；脚本 mtime/命令与窗口身份可支持当前执行，但不能据此追认完整源码/命令在运行前已冻结。12 项 CPU 测试是后处理/关联/ATE/CSV 夹具，不覆盖蓝图要求的 ONLY_LIO 扫描末、LIVO 修正及先后、原 odom/TF 注入时钟源逻辑；没有运行前测试通过留存。历史手写 UTC 标签除 replay meta 起末和本次返修运行时外，未独立核记，不作为预冻结证据。

### 1.2 状态时间语义（源码核对）

- LIVO 分支把扫描切到经 `img_time_offset` 与 exposure 修正的图像时刻；本配置 `img_time_offset=0.1`、exposure=0.0，所以状态时间是 **图像 header + 0.1 s**，不是原始图像 header、不是扫描末点、不是 VIO 更新后的 LIVO 状态。
- 发布发生在 LIO 更新之后、VIO 更新之前；本次以独立旁路记录发布瞬间的 `state_id/source_state_stamp/publication_stamp`，原 `/aft_mapped_to_init` 与 TF 的 stamp/语义未改。
- 2800 条状态全部 `imu_need_init=0`、`meas_imu_count>0`、`delta=0`、`LIO_pre_VIO`；初始化/空 IMU 早退没有产生假状态。
- 时钟审计（`timebase/clock_audit.json`）：IMU 与 GT 的 header 相对 bag record 偏移为亚毫秒级且稳定；LiDAR header 约滞后一个 scan 时长。这是起中末抽样，不是全包逐条无漂移。GT 文件/话题核对是 180 个采样、≤1 µs 时间邻域、最大位置差约 5e-7 m，不是全部 52,134 条与 bag 逐条严格相等。

### 1.3 阻断

**正式 ATE 阻断**：UGV marker/body → MID-360 IMU 的旋转与杠杆臂没有文档化标定。现有 `config/m3dgr_mid360.yaml` 只有 LiDAR→IMU 平移、R=I，没有 UGV 刚体到 IMU 的外参。SE(3) 对齐不能消除旋转运动下错误外参带来的误差，因此 0.145757 m 只能叫“异原点轨迹对齐误差代理（外参未核实）”，不是定位精度，也不能用于修复旧 D01 历史 ATE 的 NA。

构建/回放记录：attempt1 因 CMake <3.5 policy 失败，attempt2 因 conda Python 3.13 缺 `empy` 失败，attempt3 成功；76 s 只是成功构建，三次诊断总时长未保留。只做了一次有状态回放，没有在状态存在后自动重跑；`rosbag play` 143.43 s，meta 起末 163 s，二者分开。私有 ROS master `:11319`，无 RViz；GPU 监测对节点逐次采样 fd=0、compute-apps 空，支持“未观察到 GPU 使用”，但未留进程动态库映射，不能追溯证明采样间隙绝对零 GPU。所有尝试日志保存在 `timebase/attempts/`。

## 2. R0-F：终点纯渲染测速

### 2.1 结果

| 指标 | 数值 | 单位 | 来源 | 符号/口径 |
|---|---:|---|---|---|
| 计时渲染帧数 | 120 | frames | `render_benchmark/frames.csv` | 3 pass × 40 身份 |
| 预热 | 5 | frames | `render_benchmark/summary.json` | 预热不计入 120 |
| 事件总秒 | 0.450337504 | s | 120 次 CUDA-event 之和 | 正数；GPU-only |
| 事件 FPS | 266.4668 | frames/s | 120 / 0.450337504 | 总帧/总秒，不是逐帧 FPS 均值 |
| host 同步总秒 | 0.456959862 | s | 每次调用前后 host 同步 | 含 Python 调度与同步 |
| host FPS | 262.6051 | frames/s | 120 / 0.456959862 | 总帧/总秒 |
| 事件逐帧 p50 | 3.3361 | ms | `summary.json` | 延迟分位 |
| 事件逐帧 p95 | 5.3847 | ms | 同上 | 延迟分位 |
| host 逐帧 p50 | 3.3734 | ms | 同上 | 延迟分位 |
| host 逐帧 p95 | 5.5938 | ms | 同上 | 延迟分位 |
| PyTorch peak alloc | 349,227,520 | bytes (333.049316 MiB) | 预加载结束后 reset，再测 | 进程 allocator，不是整卡峰值 |
| 整卡采样峰值 | 1934 | MiB | `nvidia-smi` 0.2 s 采样，3 个样本 | 采样下界；非真峰值 |
| 整卡采样峰值利用率 | 89 | % | 同上 | 采样值 |
| 有效会话墙钟 | 3.379 | s | `summary.json` | <60 s；仅第二次有效会话 |
| 触 CUDA 会话总数 | 2 | sessions | 日志/status | valid=1 + invalidated=1；原“一次 GPU 会话”协议 **FAIL** |
| 无效会话墙钟 | ~4 | s | `gpu_run_attempt1_failed.log` | 估计值，精确未测；已测量，不能从次数中剔除 |
| 累计触 CUDA 墙钟 | ~7.4 | s | 上述两项 | 总时长不能抵次数 |
| 模型 | 305,129 | Gaussians | `summary.json` | SH degree 3 |
| 分辨率 | 320×240 | px | 同上 | 完整 fx/fy/cx/cy，黑背景 |

输入固定为：checkpoint `.../terminal_checkpoint/terminal_004462.pth`（迭代 4462，216,040,794 B），manifest `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`（40 身份，identity list sha256 `be3dda86...`），运行时源码 `output/stage_sota/gs_a6/source/repo`。模型和全部 40 相机在计时外加载；无 D2H、无写图、无训练、无 optimizer `step`/`zero_grad`、无 backward。

### 2.2 口径与偏差

- 事件计时只覆盖调用前后当前流并随后 `device synchronize`，不是所有 CUDA 内核耗时之和，也可能含流空闲。冻结 Python 快照无 submodules，实际扩展来自 `gs_env` 已安装包；运行时扩展的跨流关系本轮未证明，不能把事件值升级为经核实的全设备 GPU-only 时间。事件与 host 两套耗时**不相加**。
- host 区间包含 Python 调度、event 记录/读取和完成同步；每帧没有独立的前同步，前帧完成同步形成串行起点，在该串行循环中可解释为同步调用耗时。
- 整卡监控只有 3 个样本（0.2 s 周期，首末跨 0.522879 s），峰值 1934 MiB 只能作**采样下界**。运行内 `parallel_load` 的 `nvidia-smi --query-gpu=compute-apps=...` 写法无效，记录为 unavailable；运行结束后 `nvidia-smi --query-compute-apps` 为空**不证明**运行时无其他进程，并行负载保持 unknown。补充记录在 `render_benchmark/parallel_load_note.json`，未修改已测 `summary.json`。
- PyTorch 报 5913.25 MiB（6,200,492,032 B），`nvidia-smi` 报 6144 MiB；两个 API 的差额原因 **unknown**，分别原样记录，不据此判断硬件缩水，也不新跑 GPU。333.049316 MiB 仅是预加载 reset 后的进程 allocator 峰值，不含 CUDA 上下文、所有库或整卡峰值。
- `protocol.json` 曾被随后一次 CPU `--preflight` 覆盖；已在**不重跑 GPU**的前提下从 `summary.json`、`frames.csv`、`gpu_run.log` 和实际命令重建，并标明 `reconstructed_after_preflight_overwrite` 与 `created_unix` 的 mtime 上界来源。`created_unix` 不是运行前冻结时间，不能据此声明预冻结。工具已改为 preflight 只写 `preflight.json`，不再覆盖测量协议。
- **原协议 FAIL（不可擦除）**：第一次完成 120 帧测量的进程在测量结束后的 `CardMonitor.stop()` 崩溃（Event 属性遮蔽了 `Thread._stop`），没有写出结果；修复后重跑一次。两次触 CUDA 的会话分别约 4 s 与 3.379 s，总计约 7.4 s；**总时长小于 60 s 不能把两次合并成一次**。前一次已经测量，不能按“无有效输出”剔除。两次之间未见主动选优/改协议证据，但这只是 Coder 声明，无法独立证明“没有挑结果”。无效会话日志保留为 `gpu_run_attempt1_failed.log`，并新增了 CPU 回归测试。
- 没有调用方图像 D2H 或写图，二者记“图像导出未测”；不能把“无 D2H”扩大到扩展内部任何标量传输。
- 266 FPS 只是该 320×240 端点、305k Gaussians、SH3、纯 render 调用的吞吐，**不能**替代 D01 输入约 20 Hz 的端到端跟随能力，也不能替代有效 optimizer events/s。

## 3. R0-P：27.3 dB 与 20 Hz 服务证据

### 3.1 27.3 dB 归属

| 项 | 内容 |
|---|---|
| 原始文件 | `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`，1,088,868 B，core created/modified 均为 2026-11-07T13:50:51Z |
| 原文位置 | 第 214 段（`provenance/docx_text_clean.txt`） |
| 原文 | “……重建峰值信噪比可以达到 27.3dB。” |
| 同节上下文 | 第 200 段“系统方案的可行性前期验证”，第 201 段只写“PC 平台（RTX 3060）”，**未写 Laptop 或 6 GB**；第 213 段图注“2DGS 30000 次训练的误差曲线”；第 207 段“显存峰值……8GB 左右” |
| 缺失 | 数据集名/版本、train/held-out split、分辨率、相机模型、场景身份、迭代/checkpoint、PSNR 定义、评测帧数/代码 |
| 结论 | **UNRESOLVED**；不采纳为结果，不猜最近实验，不把 27.3 迁移到任何 checkpoint |
| 8 GB 归属 | docx 约 8192 MiB；本机 RTX 3060 Laptop 6144 MiB。现有元数据不能把 8 GB 关联到本机，原实验硬件/协议未知；不能据此推断 27.3 dB 来自本机，也不能否定原实验或 27.3 dB 在其原硬件上的复现。 |
| 仓库检索 | 未找到匹配的 27.3 dB 实验元数据；`27.393` 是 optimizer events/s，`127.3` 是显存 MB，`27.24/27.224411/27.488374` 是毫秒计时，均非 dB |

完整 JSON：`provenance/claim_27_3.json`。27.3 dB 保持 UNRESOLVED；8 GB 与 27.3 dB 都不归属当前机器，也不据此否定原实验。

### 3.2 20 Hz 输入服务/排队可识别性

`provenance/service_evidence.csv` 共 31 行，全部来自既有 A6 Q_clean 140 s 在线回放日志，未新增 ROS 回放。关键量：

| 指标 | 数值 | 单位 | 可识别性 |
|---|---:|---|---|
| odom 输入率 | 19.9857 | Hz | 仅派生输入通道计数，不证明每条被接纳 |
| RGB 输入率 | 19.9786 | Hz | 同上，不证明每条配对 |
| pair 决策 | 2,789 | decisions | 含 accepted 317 + rejected 2,468 + flushed 4 |
| accepted | 317 | decisions | train 82 + test 235 |
| rejected | 2,468 | decisions | low_motion 1,653；rate_limit 815 |
| pair service 均值 | 907.4109 | µs/pair | pairing 计时器，不含 ROS 传输/传感器采集 |
| observation service 均值 | 594.4005 | µs/received message | `observe_us_total / received_total = 3325671 / 5595`；不是 µs/pair，也不是端到端延迟 |
| cloud 入队→出队 p50 | 77.936 | ms | host-monotonic 队列驻留 |
| cloud 入队→出队 p95 | 127.756 | ms | 长尾可识别 |
| RGB 入队→出队 p50 | 0.279 | ms | RGB 消费及时；后续选择等待是训练调度 |
| RGB 入队→出队 p95 | 8.913 | ms | 同上 |
| cloud 观测队列深度 max | 5 | messages | 观测值，不是配置上限 |
| RGB 观测队列深度 max | 3 | messages | 同上 |
| 配置窗口 | 32 | frames | `window_size` |
| pair cache | 4096 | entries/channel | 配置上限，不是观测占用 |
| train 接受最小间隔 | 1.4285714286 | s | 解释 rate_limit 约 0.7 Hz |
| lifecycle selections / updates | 4,462 / 4,461 | events | 只保留计数；差 1 原因未独证，不改变 TB-1 固定 4462 事件/速率口径 |
| train / test 身份 | 82 / 235 | identities | test 不是本报告 R0-B 的 fixed40 held-out |
| evicted / in_window_at_end | 50 / 32 | identities | 32 等于配置窗口 |

补充：`batch_extended` 的 2,358 是 `stage=cloud_outcome AND reason=batch_extended`；单独 `stage=batch_extended` 为 0。`pair_service` 907.4109 µs/pair 的分母 2,789 正确；`observe_service` 的分母已改为 5,595 received messages。lifecycle 4,462/4,461 只作旁列计数，差 1 原因未独证，不改 TB-1 固定 4,462 事件/速率口径。

结论：**输入服务约 20 Hz 可识别；端到端 20 Hz 跟随、渲染 FPS、有效 optimizer events/s 是三个独立量，互不替换。** 本报告不声称系统端到端达到 20 Hz。

## 4. R0-B：Gaussian-LIC 就绪性

完整文档：`docs/graduation/external_online_readiness.md`。结论 **NOT READY**，本轮未安装、未下载、未编译、未启动基线、未使用 GPU。

关键阻断：

1. `ckpt/Large_300.pth`、SPNet ONNX、TensorRT engine 全部缺失；`ckpt/` 仅 92 KB，无任何 `.pth/.onnx/.engine`。
2. D01 固定 320×240，但 `src/mapping.h` 只支持 512×640 / 480×640 engine 路径；320×240 会得到空路径，`DepthCompleter` 无法初始化。**关闭 `depth_completion: false` 也不能绕过**：`Dataset` 无条件构造 `DepthCompleter`，构造期仍读取/反序列化 engine；需改变代码路径并另立合同，本轮未执行。
3. CMake 硬编码 CUDA 11.7、OpenCV 4.7.0-CUDA、LibTorch 2.0.1、TensorRT 8.6.1.6；本机只有 CUDA 11.8，其余路径全部 MISSING。
4. Coco-LIC 工作区不存在；官方流程需要 Coco-LIC 前端 + Gaussian-LIC 后端两套进程。
5. D01 bag 有 compressed RGB/compressedDepth/LiDAR/IMU，但 Gaussian-LIC 需要的 `/points_for_gs`、`/pose_for_gs`、`/image_for_gs`、`/depth_for_gs` 没有任何生产者；需要适配器，且 `pose` 必须是 camera-to-world，点云必须是世界系 XYZRGB，深度必须是米制 32FC1，点变换后必须正深度。
6. 原程序没有 fixed40 身份、split、逐图键或 held-out 排除；`select_every_k_frame` 的 test 不是 held-out，点云包含所有帧。不能直接把原输出当 fixed40 外部对比。
7. 6 GB 峰值未知；README 仅 3090/4090，未实测。

可复用点：`config/camera_pinhole_m3dgr.yaml` 的 640×480 + scale 0.5 恰好得到 D01 320×240 的完整 fx/fy/cx/cy；`src/camera.h` 的投影使用非中心主点。外参可由 `T_w_imu × T_imu_lidar × T_lidar_cam` 推导，但方向/正深度/像素约定未验证，不能写成已核实。

## 5. 目标支持范围（本报告结果适用于什么）

| 结果 | 支持范围 | 不支持的范围 |
|---|---|---|
| R0-T 诊断 ATE | 本机、`Dynamic01.bag`、私有 master、单次 CPU 重放、冻结窗口、生产提交 `b145cbdd...`（dirty tree + `patch_r0t.diff`） | 其他序列/机器/窗口；正式定位精度；旧 D01 历史 ATE 修复 |
| R0-F FPS | 本机 RTX 3060 Laptop 6144 MiB、驱动 535.230.02、`gs_env` torch 2.7.1+cu118、320×240、305,129 Gaussians、SH3、纯 render；**仅第二次有效会话** | 原“一次 GPU 会话”协议（FAIL）；端到端 20 Hz；训练/优化吞吐；其他分辨率/模型/场景；整卡真峰值 |
| R0-P 27.3 dB | 仅原 docx 文本归属审计 | 任何实验复现、数据集/split 归属、8 GB 归属或原实验硬件/协议推断 |
| R0-P 服务证据 | 既有 A6 Q_clean 140 s 回放日志 | 新回放、其他序列、端到端时延 |
| R0-B | 本地 `/home/zcyf/Gaussian-LIC` checkout 的只读盘点 | 外部基线运行、PSNR/SSIM/LPIPS 对比、6 GB 可行性 |

## 6. 执行账本（时间来源混合）

除 `replay_attempt1/meta.txt` 的起末和本次返修运行时外，下表历史时间来自当时的 status/日志，**未独立核记**；不据此追认预冻结或全流程时序。

| UTC | 阶段 | 命令/动作 | 结果 |
|---|---|---|---|
| 05:21:23–05:24:06Z | R0-T 重放 | 私有 master、`rosbag play -d 2 -u 140.35` | meta 起末 163 s；play 143.43 s；单次有状态臂 |
| 05:32:15Z | source freeze | 记录生产树 commit/dirty 状态 | **晚于重放**，只能作事后身份记录，不能证明运行前冻结 |
| 2026-11-12T05:32:49Z | 边界修正 | 将 R0-T 工具/测试移入 `output/graduation/audit18/timebase/` | 根 `scripts/` 不再有 `audit18*`；12 项后处理 CPU 测试通过（非运行前门） |
| 05:33:26Z | R0-T 后处理 | `python3 output/.../audit18_timebase_ate.py postprocess` | 2800/2798/2793，RMSE 0.145757 m；正式 ATE NA |
| 05:34:30Z | R0-P | docx XML 提取 + `claim_27_3.json` + `service_evidence.csv` | 31 行服务证据；27.3 dB UNRESOLVED |
| 05:35:42Z | R0-F 尝试 1 | `python3 scripts/benchmark_terminal_render.py` | 系统 Python 缺 `diff_surfel_rasterization`，未触 CUDA |
| 05:36:04Z | R0-F 尝试 2 | 改用 `gs_env` | `utils` 为 namespace package，`__file__=None` 检查崩溃；未触 CUDA |
| 05:36:43Z | R0-F 尝试 3 | 修复后运行 | 120 帧测量完成，但 `CardMonitor.stop()` 在写结果前崩溃；无效会话，日志保留 |
| 05:37:14Z | R0-F 有效会话 | 修复 `_stop` 遮蔽并加回归测试后运行 | 05:37:18Z 完成；120 帧，3.379 s，事件 266.4668 FPS |
| 05:40:16Z | R0-B | 只读盘点 + 写 `external_online_readiness.md` | NOT READY；无安装/下载/编译/GPU |
| 05:40:29Z | 状态 | 更新 `status.json` | R0-T/P/B/F 阶段与偏差入账 |
| 05:42:24Z | 报告/状态 | 写本文件并更新 `status.json` | 等待独立 Reviewer；无自评 PASS |
| 05:43:27Z | 协议修复 | preflight 改为写 `preflight.json`；重建被覆盖的 `protocol.json` | 未重跑 GPU；测量值未改 |
| 05:43:52Z | 状态收尾 | 更新 `status.json` | 等待独立 Reviewer；无自评 PASS |
| 2026-11-12T06:07:59Z | 定点返修 | 按 Codex 独审修账本/分母/条件/显存/补全路径/sim_time | 只改报告/派生 CSV/状态/必要 CPU 例；无 GPU/ROS/重放/训练/下载/安装/新 hash |

## 7. 新增/修改代码与定点测试

| 文件 | 作用 | 测试 |
|---|---|---|
| `scripts/benchmark_terminal_render.py` | R0-F 纯渲染测速；冻结源码优先；5 预热 + 3×40；事件/host 分离；无 D2H/写图/训练；本次移除额外 manifest SHA 计算 | 既有 `python3 scripts/test_benchmark_terminal_render.py` → **15 tests OK**（审查复用；本次未重跑全套，只做 `py_compile`） |
| `scripts/test_benchmark_terminal_render.py` | 调度/汇总/超时/缺帧/重复/optimizer 哨兵/导入副作用/namespace 冻结检查/CardMonitor 回归 | 同上 |
| `output/graduation/audit18/timebase/audit18_timebase_ate.py` | R0-T 后处理、时钟审计、诊断 SE(3) 代理；复用 `cross_sequence/ate_eval.py` 语义；本次改为读取 CSV 真实 `sim_time` | 既有 12 tests OK（审查复用）；本次只运行新增 `sim_time` 回归 1 项 → OK |
| `output/graduation/audit18/timebase/test_audit18_timebase_ate.py` | 后处理/关联/ATE/CSV 夹具；**不覆盖** ONLY_LIO 扫描末、LIVO 修正及先后、原 odom/TF 注入时钟源逻辑；无运行前通过留存 | 本次仅运行 `StateAuditTest.test_publication_clock_reads_sim_time_not_equality` |
| `docs/graduation/external_online_readiness.md` | R0-B 就绪性/阻断 | 文档核对 |
| `output/graduation/audit18/provenance/claim_27_3.json` | 27.3 dB 归属审计 | `python3 -m json.tool` 通过 |
| `output/graduation/audit18/provenance/service_evidence.csv` | 31 行 20 Hz 服务/排队证据 | CSV 行数/来源核对 |

既有 R0-F `--preflight` 结果：40 个不同身份、checkpoint 迭代 4462、文件大小 216,040,794 B；未加载 CUDA。本次移除额外 manifest SHA 计算后只做 `py_compile`，未重跑 CUDA/未重算图像身份。

## 8. 未完成/需 Planner 决策

1. **R0-T 正式 ATE**：需要 UGV marker/body → MID-360 IMU 的旋转与杠杆臂标定，或明确的测量方案。当前只能保留诊断代理。
2. **27.3 dB**：需要原始实验日志/评测 CSV/作者说明/checkpoint+相机清单之一；否则保持 UNRESOLVED。
3. **Gaussian-LIC**：需要授权安装/下载/构建、补齐 `Large_300.pth` 与 320×240 engine、实现四路适配器与 fixed40 排除接口，并做一次短 D01 冒烟；当前 NOT READY。
4. **R0-F 整卡峰值**：3 个采样点不足以称真峰值；若需更强证据，需另批一次更长监控，但本轮不重跑已测 GPU。
5. **独立复核**：本文件不自我判定 PASS；实际 Reviewer 为 Codex（Gemini 超时、无裁定），请 Codex 按上述单位、来源、符号、窗口和阻断做定点确认。
6. **R0-F 原协议 FAIL 不可擦除**：2 次触 CUDA（valid=1 + invalidated=1，pre-CUDA 失败=2）；累计约 7.4 s 不能抵次数。

## 9. 关键产物索引

- 状态：`output/graduation/audit18/status.json`
- R0-T：`output/graduation/audit18/timebase/{source_freeze.json,states.csv,timebase_audit.json,trajectory_source.tum,ate_summary.json,clock_audit.json,attempts/}`
- R0-F：`output/graduation/audit18/render_benchmark/{protocol.json,frames.csv,summary.json,gpu_run.log,gpu_run_attempt1_failed.log,parallel_load_note.json}`
- R0-P：`output/graduation/audit18/provenance/{claim_27_3.json,service_evidence.csv,docx_text_clean.txt}`
- R0-B：`docs/graduation/external_online_readiness.md`
- 协议参考：`docs/arch/audit18_timebase_and_baseline.md`、`docs/arch/render_benchmark_interface.md`、`cross_sequence/ate_eval.py`
