# R1 历史资源生命周期交付报告（2026-10-18）

本轮修复了 T-M 新增的默认完整历史 Camera 强引用及预算计数累积。隔离既有留出策略后，OFF、固定集 ON、历史 ON 三条真实 Provider 路径均完成 20000 次接受/逐出，1000 次暖机后的 RSS 净增分别为 0、811008、1638400 字节，低于 32 MiB 排查线。历史缓存遵守 64 帧和 256 MiB 双限，历史缓存没有 CUDA 张量，解码/构造在途峰值为 1。Coder 自测支持这些限定结论，独立验收仍交 Reviewer。

完整生产默认路径有界性登记为**部分交付/不足**。按 Planner 在 plan.md §12.8.24.11 的范围澄清，本轮保留既有 `_test_cameras` 和 replay `_all_cameras` 策略。最终 `test_every=8` 且测量 OFF 的 20000 帧检查仍保留 2500 个 holdout Camera，暖机后 RSS 增 48660480 字节（46.40625 MiB），超过 32 MiB 线。不能把隔离路径结果称为全系统长程有界，也没有据此声称已经发生 OOM。

本轮不修改 R0 的数值公式、采纳器、原报告或阶段状态，不实现 R2/R3，不运行训练套件、候选质量实验或 opencode，不 commit/push。开始前基准为 `630f0f9`，当时工作树已有 R0 等 dirty 修改；保存于 `output/s6/tmr_r1_delivery/baseline/`、`baseline_manifest.json` 和 `git_status_before.txt`，本轮补丁相对于这份开始前内容生成。

## 实现与适用范围

`CameraProvider` 的 `_train_history` 完整列表已移除。默认 `_history=None`，不创建历史容器、索引或 payload 文件；预算优先候选 OFF 时 `_selections=None`。开启优先候选才创建弱键计数，同 UID 的原对象和历史解码对象在已登记对象仍存活时共享选择计数，避免交替更新各自从零计数；Camera 不再被窗口、旧缓存栈或当前步骤引用后，辅助计数随之释放。未改原随机采样链、优先选择顺序或默认 RNG 调用位置。

在线历史重评或历史重放启用时，`CameraHistory` 将精简 RGB uint8、R/T、标定、时间与身份写入 NPZ，以 SQLite 保存完整接受顺序和 UID/split 索引。固定集合单独启用时只归档指定 UID，已逐出帧继续从磁盘读取，不因 LRU 淘汰改变固定集合。CPU 解码 LRU 默认 64 帧、268435456 字节，先触达者生效；索引页缓存另外固定为 1 MiB。仅历史重放需要时保存深度，普通重评不保存 LiDAR 深度及设备矩阵。按需构造的 CUDA Camera 归调用者所有，缓存只持有 numpy 数组。

历史抽样从完整磁盘索引中排除当前窗口 UID，按原接受顺序枚举后只调用一次 `randint(0,n-1)`，缓存淘汰不缩小抽样域。100 次固定 RNG 对照中，实际抽中 UID 序列和结束 RNG 状态与原完整离窗列表一致。这是控制输入下的域/调用语义检查；线程时序、磁盘成本和历史重放质量未验证，本轮没有启用 hr10 候选实验。

最终重评按相机逐个调用原 `training_report`，每个相机的 R0 指标与 CSV 字段保持。固定集评测的 `frame_rows` 在写出身份行后丢弃 Camera 引用，保留聚合所需标量；生产入口回归同时最多只保留 1 个重建相机。当前仍逐帧加地图锁，整批地图一致性尚待 R3，不能据此宣称冻结快照已完成。原 test Camera 全集的保留策略没有改动。

`FrameLifecycle` 的完整 `_records/_order` 历史累积改为 Camera 弱键活跃状态、磁盘总计与流式事件。旧 `frame_lifecycle.csv` 的 `run_id + FRAME_LIFECYCLE_FIELDS` 表头不变，`flush()` 逐行从 SQLite 原子导出，不把所有行装入 list。新增同路径 `.sqlite3` 和独立 `_events.csv`，事件保存 `entry/holdout/selected/optimized/exit/in_window_at_end`、exit 冻结更新数及后续增量。内部以 `(frame_uid, image_md5)` 区分相同像素的不同 occurrence，不静默折叠。R0 身份验收仍可将跨 UID 的相同 MD5 标为歧义，本轮不修改其拒绝规则。

同一 occurrence 的历史重建对象与原旧栈对象可以交替更新；每次修改读磁盘最新总计，避免某对象局部快照回写覆盖另一对象的更新。窗口逐出不删除仍被旧栈持有的状态，随后更新仍有事件，最终无外部 Camera 引用时弱键释放。holdout 无需活跃预算计数，记录落盘后不长期留在辅助字典。

NPZ 先写临时文件再原子替换、随后提交索引。缺图、损坏、写盘异常直接报错；真实摄入线程异常由 public Provider 接口和 shutdown 显式抛出。shutdown 若 2 秒内写入线程未结束则报归档不完整，不静默关闭其正在使用的数据库。目录内已有非空历史/生命周期数据库时显式拒绝复用，避免不同运行 UID 混写；本轮没有实现历史数据库断点续写协议。

## 压力与设备实测

压力路径调用真实 `CameraProvider._append_accepted_camera`（生产摄入通过姿态过滤后调用的同一接口）、真实 `get_train_cameras`、`FrameLifecycle`、磁盘缓存和 shutdown。构造真实 `Camera`，CPU 压力仅将 `Tensor.cuda()` 重定向到 CPU；另有 12 帧经过真实 queue/摄入线程。采用固定空地图、无增密、32 帧窗口、24×32 RGB 和固定本地 RNG，以隔离辅助状态。三种目标模式分别执行 20000 次，额外真实默认 holdout 路径同样执行 20000 次。没有将这些数目写成 ROS 真实输入或完整训练实验。

| 模式 | 测量开关 / test_every | RSS 净增（1000→20000） | 原始 Camera 存活峰值 | shutdown 后存活 | 判断 |
|---|---|---:|---:|---:|---|
| 隔离 OFF | 历史/测量 OFF，0 | 0 B | 45 | 0 | 新增历史回归排查通过 |
| 固定集 ON | 60 UID，生命周期 ON，0 | 811008 B | 45 | 0 | 本范围资源线通过 |
| 历史 ON | 完整归档，生命周期 ON，0 | 1638400 B | 45 | 0 | 本范围资源线通过 |
| 真实默认留出策略 | 历史/测量 OFF，8 | 48660480 B | 2539 | 0 | 既有 holdout 仍增长；全默认有界不足 |

固定集和历史模式每个采样点的活跃生命周期计数最多 42，键全部属于窗口/旧栈/当前步骤持有的 Camera。所有模式均检查这些持有集合之外的旧 Camera 弱引用释放、关闭后存活清零，资源路径没有消费生产 Python RNG。显式旧栈反例在 Provider 已逐出后才首次选择该相机，exit 冻结更新数为 0，随后旧栈优化使 total=1，清除最后引用后弱键释放；相应 `first_after_exit` 是否可用于主指标交 R3，不在这里伪造窗内增益。

缓存上限采用两组独立检查。小图访问 100 UID 后缓存恰为 64 帧，另将测试实例的字节上限降为约 8 KiB 后只有 2 帧；这只用于证明字节淘汰分支，生产默认仍为 256 MiB。320×240 真尺寸 RGB 在 1 MiB 测试上限下仅缓存 4 帧、928528 字节。4 个并发载入线程的请求构造峰值为 1，未保存待处理 Camera 列表。缓存 payload 每个值均为 numpy 数组，除省略深度的普通归档外，另外对历史重放深度做了往返检查。

RTX 3060 Laptop 的最小 CUDA 冒烟使用 128 个真实 320×240 Camera，输入 Camera 附 CUDA 深度，最终窗口 32。先用同一 Camera 构造/矩阵 inverse 路径暖机，再记录 allocated/reserved。活动分配为 8519680→18415616→8519680 字节，reserved 为 23068672→33554432→33554432 字节；关闭后 allocated 精确回到暖机基线、弱引用清零，reserved 保留量单列。CPU 历史缓存为 64 帧、14858656 字节，无 CUDA payload。首轮未暖机时 cuSOLVER 惰性初始化留下 8519680 字节，不能当成 Camera 泄漏；曾尝试的 1 MiB 测试容差未解决该失败，最终脚本已删除该容差并固化暖机，要求 allocated 精确相等。

实际 full-run 的小图历史 NPZ 预计约 100–160 MiB，另有 SQLite 和流式事件的数十 MiB 临时数据；未保留全量压力图像，测试结束用 TemporaryDirectory 清理。320×240 GPU 冒烟归档 128 帧约 29 MiB RGB 加元数据。以上为按尺寸估算，未测文件系统实际峰值；完整生产长期历史写盘会继续增长，磁盘容量/写入吞吐需要后续成本验证，CPU LRU 上限不等于磁盘有界。

replay 使用任务开始前模块与当前模块对同一 48 帧磁盘输入对照，逐迭代 train/test 顺序、时间和支持域一致。两个实现都保留 48 个 `_all_cameras` 源，基线另有 42 个 `_train_history` 引用，当前 OFF 不再创建该容器或历史磁盘目录。它只证明本轮不新增历史所有权，未修复原 eager replay 源。

## 命令、失败与交付

最终命令及退出码的机器记录见 `output/s6/tmr_r1_delivery/commands.json`；归档 CSV 仅将标准 CRLF 统一为 LF 以通过补丁 whitespace 检查，字段和数值不变，原始 CRLF 文件保留在 output。详细曲线、缓存统计、UID 0 事件见 [资源数据](tmr_r1_resource_data/summary.json)。压力完整命令为 `conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r1.py --steps 20000 --gpu --out output/s6/tmr_r1_delivery/tests`，最终完整运行退出 0。之后针对性扩充测试，`--focused-only` 退出 0，固化暖机后的 `--gpu-only` 退出 0，并单独重跑 `--mode default_holdout --steps 20000` 退出 0（它按契约记录 RSS 超线，未将不足模式伪装资源通过）。末尾共享优先选择计数修正后再次运行 `--focused-only`，退出 0，包含 `priority_counter_weak_release_same_uid_shared`；压力和 CUDA 数字沿用该末尾修正之前的实测，不宣称重新执行了整套压力。

R0 回归 `scripts/test_tmr_r0.py --out output/s6/tmr_r1_delivery/r0_regression.json` 退出 0：13 项中 12 通过、1 个本次未请求的 GPU 数值测试跳过。既有 `scripts/test_frame_identity.py` 在设备环境退出 0，CSV 表头及累计字段回归全部通过；`PYTHONPATH=scripts/audit_geom_gate/rostub:. ... scripts/test_replay_train_test_split.py` 退出 0。语法检查、本轮 diff whitespace 检查和在开始前文件副本上的补丁应用检查记录于 delivery 检查文件。

较早失败保留在命令 ledger：沙箱不能创建 SIBR socket/不能访问 CUDA，经 escalation 后复跑；初次固定姿态 queue fixture 被真实 low-motion 拒绝，测试明确关闭该 fixture 的筛选阈值；两次预检错误地假设 UID 0 只更新一次或读取旧对象局部计数，改为核对磁盘权威累计数；首轮 GPU 缺少库初始化暖机造成基线不等。测试修订没有更改生产输入过滤阈值、32 MiB 资源线或 GPU 活分配最终精确相等要求。

本轮文件为四个局部生产修改（`scene/__init__.py`、`train_slam.py`、`replay_bridge.py`、`utils/frame_lifecycle.py`）、新增 `utils/camera_history.py`、`scripts/test_tmr_r1.py`、本报告及资源数据。增量补丁为 `output/s6/tmr_r1_delivery/r1_increment.patch`，基线/hash/依赖清单为 `delivery_manifest.json`。train_slam 当前既有 R0 修改是基线依赖，补丁不包含其原指标/采纳改动；原报告未被覆盖。

剩余边界包括真实默认 holdout 与 eager replay 源的无界所有权、长期磁盘容量、真实慢盘成本、断电/SIGKILL 后最后缓冲事件完整性、生产训练中地图扩张及历史重放吞吐/质量。可控慢写 shutdown 的失败已验证，无法据此外推实际磁盘超时性能。R1没有提供 R3 的地图快照、exit 图像评分、信息水位或 R4 的服务实时性证明，H6/Q1/阶段状态及候选默认 OFF 均不变。论文证据更新为无：本轮只有测量/资源返工事实。
