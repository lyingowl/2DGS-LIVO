# Oxford O-2 科学评测接手

O-2 接在完整且有效的唯一正常派生之后。实际学习前确认标定、单位、独立参考来源、可匹配的真实 train-eligible 观测与隔离，并准备可执行评测；此时不冒称已有实际 admitted 列表。唯一训练完成后、独立 CUDA 评测前，从真实日志取得 admitted 参考并冻结坐标链和公共 ROI。当前尚无这些结果或可直接执行的 Oxford 128 图终点评测入口；不能将旧固定40评测或文件名约定当作已闭合合同。预算仍按 `plan.md` §O-2，不追加实验。

## 实际输入和可复用入口

资产根为 `output/cross_dataset/oxford_spires/`。`identity_manifest.json` 给官方 cam0 in23/out105 图像路径、身份及 poses；实际 split 索引为 `integration/inputs/official_cam0_split.json`，in/out 均 heldout。官方图像和逐帧 PINHOLE K/poses 在 `assets/nvs/nvs_keble_04/` 的 `transforms_train.json`、`transforms_train_eval.json`；原鱼眼标定、原始 bag、GT TUM、COLMAP transforms 和 TLS 分别在 `assets/downloads/{sensor.yaml,bag0.bag,gt-tum.txt,transforms_colmap.json,merged-cloud-1cm.pcd}`。`protocol_d1_0.json` 是历史资产记录，`recovery/protocol/protocol.json` 是旧入口协议；根目录并无 `protocol.json` 或 `calibration_contract.json`，不得作为现成输入。

`cross_dataset/oxford_spires/identity.py` 构建官方身份；`projection.py` 提供 `fisheye_from_sensor`、`virtual_rays`、`virtual_to_fisheye`、`virtual_to_pinhole`、`resample_to_virtual`、`gl_to_cv`；`transform.py` 的 `umeyama(...,with_scale=False)`、`apply_sim3`、`transform_pose` 可实现固定尺度坐标变换。它们是函数，不是完整 O-2 命令。`geometry_eval.py` 提供 `crop_roi`、`voxel_downsample`、`point_metrics`；已有 `geometry/tls_roi_voxel002.npy`、`reference_trajectory_140s.npy` 及 `tls_prepare.json`，后者记录官方 GT 140s、25m ROI、2cm voxel，需先确认其时间窗/坐标与实际派生一致再复用。

A6 副本 `scripts/gs_a6_eval.py` 和 `utils/terminal_eval.py` 提供 checkpoint/渲染和 full-K 相机参考，但前者硬编码 D01 fixed40、语义检测及人框，不能直接用于 Oxford。`baseline_same_ray.py` 是已有官方离线面板处理脚本，不是本次 2DGS 评测入口，也不增加 baseline 运行。

## 派生后最短闭合路径

1. 训练前先核真实 train-eligible 观测与独立参考可匹配、隔离成立；唯一训练完成后，从本次实际训练准入记录提取 source UID、源时间、T_wi/T_cw 和 admitted 状态，剔除 in∪out；不能用录到但未准入的帧冒充实际训练参考。按时间和外参匹配官方训练段 GT，基于训练参考拟合 online world→TLS 刚体 `s=1` 并记录匹配数量、残差、退化和方向；独立建立 COLMAP gauge→online camera 的训练参考链，明确尺度及两个世界方向，验证仅使用训练侧匹配。官方 GT/COLMAP pose 只用于离线对齐和评测，不能喂 online，不得用 test 身份拟合 gauge；COLMAP 离线 pose 可作为评测参考，train-only gauge 匹配允许，即使其 BA 可能联合了其他帧，也不将该 pose 喂在线。共同 world 链须有实际证据。若独立评测前缺对应或不满足物理几何门，受影响的 TLS 或 NVS 支项记未完成，不补训练，也不以另一项的负值替代。
2. 统一训练 `config/pinhole_oxford_320x240.yaml` 的 K=(160,160,159.5,119.5) 和 320×240，raw 鱼眼用 sensor.yaml，processed 图用对应 JSON 的 K。检查 `projection.virtual_pixels()` 使用 `arange + 0.5` 而 OpenCV remap 按整数像素索引，须先明确统一坐标约定并对比实际 bridge map：九条解析射线在两路及真实图像域 ≤0.5 px、有效 mask 和像素中心一致。公式往返不足以证明两个标定描述同一物理射线；给出真实对应关系证据。该门未通过则 NVS 几何不可用。
3. 生成本次评测 manifest：完整 23+105 UID、processed 图路径、每帧 K、经上述映射后的相机、valid mask 和冻结 checkpoint 身份。复用 A6 full-K renderer 及指标计算，编排一个 Oxford 终点评测入口，在同一个独立评测进程内完成 128 张逐图 RGB 指标、FPS 计时及 expected-depth/alpha 导出；保存逐图、分 in/out 汇总、真实有效像素与计时。该入口及治理文件目前尚需 Coder 实现；不能直接执行现有 D01 命令。固定唯一训练140/ready160/hard170、一次评测≤180、CUDA 总≤350，不在失败后补臂。
4. 将同次评测深度按相机 K/pose 反投影为表面点，alpha≥0.5、深度0.3–60m、stride 2；应用训练参考确定的 world→TLS，按同一训练参考 25m ROI 裁两侧、2cm voxel，再调用 `point_metrics` 输出双向距离与 5cm/10cm precision/recall/F1。不能以 Gaussian 中心代替深度表面；空点遵照现函数规则。TLS 与图像光度链独立，物理变换有效时可单独评测。

官方 processed 色彩生产链尚不确定；此前同 UID 单帧 raw/processed 差异是观察，不足以校正或判几何。报告光度域差对 PSNR/SSIM/LPIPS 的可比性限制，不用 test 图拟合色彩；这不阻断独立 TLS。完成后交同一独立评测与真实结果，不把缺失项写成 PASS。

## global 8 replay 时间：训练前 CPU 闭合

本次正在运行的实际 probe 图像源时 `1710256680.6786668`，cloud header/发布时 `1794558331.5421116`；实际 cloud NPZ 的 `ts/header_ts=1794558414.4052463`，而 `oxford_reference_ns=1710256752977801800` 是状态源时。前者是发布时域的稳定关联键，不能当源采集时间。该问题阻断 replay 训练，不否定正在进行的 frontend 派生；不要更改其运行文件或重跑 frontend。

A6 `replay_bridge.py` 把 `ts` 同时用于选帧时间范围、cloud bootstrap、按相机水位推进及时间对齐；混合两个 epoch 会错误过滤/调度。派生完成后 Coder 建新 CPU 规范化副本和逐字段变更说明，保留原始派生；image 源时间取其真实 header/UID，cloud 源时间取有效 `oxford_reference_ns / 1e9`，验证非零、同源域和状态参考语义。保留原 cloud header、publication、UID、source reference、接收时间为独立字段，禁止重写成伪源身份；不能把 publication 作为源时间。选帧范围、source progress 和物理时间匹配使用源时间。

因果调度应依据真实跨流接收顺序，独立于源进度。当前 bridge 中有 cloud `recv_mono_ns`，但 `OxfordReplayRecorder.save_pointcloud` 未将其写进 NPZ；image 保存 `oxford_recv_mono_ns`，manifest 按写入顺序记录且 A6 `_load_manifest` 重排，不能从这两者推定完整跨流接收顺序。先检查本次现存事件日志能否逐记录恢复真实 cloud 接收单调时间，若能则在副本中绑定它，按同一 monotonic 时钟建立 watermark，源时保留给上述源时间用途，并修改 A6 消费接口区分两者；逐记录核原身份、相对顺序与无未来消费。若无完整证据，标明严格接收次序未知，不以 manifest、publication 或源时间伪造，不得宣称已恢复原因果合同；交 Planner 决定受影响训练，不能擅自重跑或弱化验收。CPU 例子需覆盖早到晚写、跨流先后反转、bootstrap、时间窗及水位，原文件不动。

## global 8 后的 A6 消费入口与接收壁钟

实际 A6 `train_slam.py:4040–4167` 明确禁止 `--history_replay_enabled` 与 `--offline_replay_dir` 共用；offline 分支实例化 `ReplayCameraProvider/ReplayPointCloudProvider`，不把云注入 live `LatestCloudQueue` 和 `PointCloudProvider`。默认 `replay_ingest_every_n_iters=0` 的 replay camera 直接装载最后窗口；增量模式仍预建所有 Camera，某些条件下用未来窗口估计 extent，cloud 默认非 prequential 可提前 bootstrap。仅给 offline 命令加 LatestK4 参数不能证明原 TB1 因果或 history 行为。

唯一推荐在 A6 实验副本增加有界定时 replay emitter：读取本次已完成派生的 native 记录，将已 virtual320 的 RGB、已算好的 T_cw 和 world cloud 以实际可证明的接收壁钟顺序逐项注入原 `CameraProvider` 和 `PointCloudProvider` 使用的真实 keyframe 队列及 `LatestCloudQueue`，复用现有 history、准入、训练和优化器；不再次 warp、套外参，不绕到 offline 两个 provider。source 时间与 release/接收时间分字段；image 原 source header，cloud `reference_ns` 是源状态时间；计时控制按录制接收壁钟相对偏移，不能将 cloud publication header 当源时。派生数据保留不动，CPU 建索引/规范化副本，保持固定训练预算和事件水位；prequential Bootstrap 只能用实际已释放的 cloud，不能预读未来相机计算训练 extent。

当前记录 image `recv_ts` 是 image/odom ATS 同步回调的 ROS now，另存该回调 monotonic；cloud `recv_ts` 在无 pending 时是 cloud 解析后的 ROS now，在 pending 路径是收到 cloud 后暂存的 ROS now，不是所有情况下统一的消息入口时刻。`use_sim_time=false` 时这些为同一机器壁钟，可在核对有效性、单调性、平局及前后关系后，重建**记录的回调/处理壁钟顺序**和间隔；它不是统一严格 receive-entry monotonic 证据，也不等同源时间或精确原始到达顺序。cloud 单调接收时间未保存，不能推算或冒称存在；manifest 写入顺序也不能代替入口顺序。保留两种时间、记录混合采样位置和未能判定的平局/异常，让 Planner 决定该壁钟近似是否满足本次因果主张；不能仅因缺 cloud monotonic 就推断一切壁钟因果不可用，也不能把近似描述成严格原序。

CPU 对真实记录检查各字段覆盖、可比性和时间回退，实测 emitter→实际两个 provider/LatestK4 的消费、容量/淘汰、水位、history 接受以及无未来输入；按已授权一次训练运行，不引入额外 frontend 或 GPU 臂。若壁钟证据无法支撑选定合同，报告受影响结论并由 Planner 决策，不猜测补齐。
