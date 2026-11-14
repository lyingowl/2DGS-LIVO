# CROSS-C1：Occlusion01 TB-1 单配置跨序列迁移 独立审查报告

**审查人**：CROSS-C1 唯一独立 Reviewer（Antigravity Gemini，独立新会话）  
**审查目的**：核验已完成 Occlusion01 TB-1 单配置实验的数据/执行/指标可信度、是否履行用户 AUDIT-11 批准的 `plan.md` §26 合同，以及可引用的结论强度。  
**审查原则**：只审核本轮，不设计下一轮、不新增质量/吞吐门、不重审已封板旧实验；未参与设计/编码/猜想；CPU 只读代码/输入/日志/已保存 float 渲染与图片；禁止 GPU、训练、前端回放、重渲染、安装、计算任何新 hash、修改被审代码/报告/原产物/plan/共享文书。  
**审查证据路径**：`output/stage_sota/cross_c1/review/`（含独立复算的指标、ATE 及核查清单）  

---

## 1. 审定总体裁定

**总体裁定**：`ACCEPT_WITH_CITATIONAL_CONSTRAINTS`（**接受交付，履约合规，附带严格引用强度限制**）

| 审核维度 | 判定 | 说明 |
|---|---|---|
| **合同履行度** | **PASS（100% 履约）** | 严格遵循 `plan.md` §26 合同约束，执行 CPU 门、单在线 Attempt、无新 Hash 身份解析、40 个事前冻结 Fixed40 评测、守恒与零泄露闭合。 |
| **数据与执行可信度** | **HIGH（高可信度）** | 原始 Bag 到派生流因果链闭合，首云 Bootstrap 无未来点云，日志与账本守恒，完成事件率 31.803 /s 有限无发散，40 张 Float 渲染全部保留且数值完全复现。 |
| **指标可信度** | **VERIFIED（已独立复算）** | CPU 独立复算 40 图 Full PSNR 均值 **27.643978 dB**（差值 5.81e-7 dB）、Full SSIM **0.837094**（差值 1.19e-7），ATE 代理 RMSE **14.933 cm**（差值 3.55e-15 cm）。 |
| **结论引用强度** | **STRICTLY CONSTRAINED（严格限制）** | **禁止宣称高保真场景重建或证明 21+ dB 目标跨序列达成**；高 PSNR 主要衡量大面积均匀平滑色面预测误差；异原点 ATE 仅为轨迹形状代理，不构成正式定位 ATE 或 <5 cm 承诺。 |

---

## 2. 核心核验事实与数据可信度分判

### 2.1 原始输入、因果回放与源映射（Area 1）
- **原始 Bag 核实**：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag`，实测 1,565,727,389 字节，时长 142.465640 s。包含 RGB 4270（640×480）、LiDAR 1425、IMU 28492、VRPN UGV 动捕 42832。
- **因果回放与派生 Bag**：同版 FAST-LIVO2 私有节点一次回放（wall 153.33 s ≤ 30 min 预算），生成 `output/stage_sota/cross_c1/replay/run/derived_occlusion01.bag`（1,476,715,562 字节，记录 11,362 条：`/rgb_img` 2840、`/aft_mapped_to_init` 2841、`/cloud_registered` 5681）。
- **首次回放失败性质**：`replay/attempts/20261110T083919Z_failed_play_argv` 日志显示 `rosbag: error: You must specify at least 1 bag file to play back`，系 CPU 启动 argv 顺序错误，运行 10.28 s 产生 0 字节派生 bag，**无任何实际有效回放或重复运行**。
- **逐像素源映射**：派生 `/rgb_img` 通过 `build_source_map.py` 映射回源相机时间，2840/2840 帧精确匹配，逐像素 L2 最大差 **0.0**，源时序严格单调递增，无重复源序号，**无新 hash**。
- **时间水位与冷启动**：原始首帧 header 1732436778.730144，派生首帧有效 header 1732436778.965802，冷启动损失 0.235657 s；派生流可用连续跨度 141.909103 s。严格执行 $T_{\text{valid}}=140.0\text{ s}$ 上限，实际释放源跨度 **139.898685 s**，首云与相机均在同一源原点起步。
- **切分与事前冻结**：有效 RGB 2790 帧，按源序 `frame_index % 8 == 0` 切分为 2441 train + 349 test；`fixed40` 在 test 列表按 `np.linspace(0, 348, 40)` 取 40 个唯一身份，全部事前写入 `input/identity_split.json` 与 `input/fixed40_eval_manifest.json`，并在 GPU 启动前由 `freeze/pre_gpu_freeze.json`（2026-11-10T09:09:04Z）锁定路径/大小/mtime。

### 2.2 运行预算、零优化失败与科学配置（Area 2）
- **零优化启动失败**：`20261110T090700Z_cross_c1` 在启动后由于 `train_slam.py` 的时钟检查抛出 `RuntimeError: recv clock preflight failed: /use_sim_time is not explicitly false: None`。经审查其 `model/` 目录，无 loss_log、无 checkpoint、无任何梯度或优化步，依 `plan.md` §0 明确属于 `launch_failure 1/3`，不扣减 attempt。
- **修复与重冻结**：runner 显式设置 `/use_sim_time false` 后，CPU 门重新执行（24/24 + 8/8 通过），pre-GPU freeze 重新落盘。
- **唯一正式 Attempt**：`20261110T090900Z_cross_c1` 为唯一正式 GPU 运行，train_rc=0，publisher_rc=0。配置严格锁定 TB-1（A6 Q_clean）：准入 0.7 Hz、window 32、K32 p=0.3、Latest-K4、S1 出生约束、densify 280、reset 4800 / 0.10、SH3、`mixed_batch=False`。
- **最小差分代码**：`output/stage_sota/cross_c1/source/repo` 与基线 `gs_a6` 对比，仅存在 `diff_vs_gs_a6.patch` 一处修改，仅向 `utils/source_identity.py` 增加无 hash 的 `cross-c1-identity-split-v1` 记录序号解析分支，无任何其他算法改动。
- **无检测缓存与原生无框**：输入 `empty_detection_cache.json`（`detections: {}`），训练日志中 5072 条 mask 全部记录为 `mode=no_box`、`pixels=0`、`unmasked=1.0`。未借用 Dynamic01 Person16 框，未调用额外 GPU 目标检测。

### 2.3 零 Test RGB 泄露与位姿一致性（Area 3）
- **零 Test RGB 泄露证据**：
  - `lifecycle` 中 test updates = **0**，train updates = 5071。
  - `selected_test_uids` 与 `completed_test_uids` 严格为空 `[]`。
  - `gs_a6_observations.csv` 中 349 个 test 身份全部记录为 `skipped_test`（仅元数据，不缓存 RGB 张量）。
  - `history_replay` 命中 1019 次，非 train header 计数为 **0**。
  - 测试时刻点云作为合法配准几何输入，依合同不构成 RGB 泄露。
- **33/40 Provider 相机完整 4×4 位姿一致性**：
  - 40 个 fixed40 相机中有 33 个进入了 `CameraProvider`，其实时探测文件 `frame_identity_probe.jsonl` 与事前冻结的 `fixed40_eval_manifest.json` 逐一对比：
    - **平移最大绝对误差**：$1.78\times 10^{-15}\text{ m}$（浮点机误级别）；
    - **旋转矩阵最大绝对误差**：$0.0$（经匹配 odom 消息复算，完全一致）。
- **7/40 离线相机合法性**：
  - 剩余 7 个 fixed40 相机（ordinal 5, 8, 10, 12, 13, 26, 31）因静止/队列策略在 provider 中被丢弃或未进 lifecycle，其位姿由离线复现的精确 `ApproximateTimeSynchronizer` 事前绑定并冻结；其 observation 状态均为 `skipped_test`，零训练更新，可合法用于只读终点评测。

### 2.4 守恒闭合与指标独立复算（Area 4）
- **数据守恒闭合**：
  - Handshake：发布 11198 记录 = 10 prefix + 11188 released；派生总数 11362，扣除 140s 后的 164 条，完全闭合。
  - 点云：接收 5599 = 79 invalid/empty + 5520 enqueued；队列 5520 = 2643 superseded + 2877 taken；taken 2877 全部经由消费决策处理，pending = 0，inflight = 0。
  - 事件与步数：raw iteration 5072，submitted 5071，verified 5071，`optimizer_completed` **5054**。首末事件跨度 158.915492 s，**有效事件完成率 31.803067 /s**。
  - 资源：显存采样峰值 1505 MiB（NVML 周期采样，非静态分配），进程 RSS 峰值 2019 MiB；高斯基元数 $N = 33,288$。
- **Reviewer CPU 独立复算指标**（`recomputed_metrics.json`，无 Hash 数值路径）：
  - 40 张 Float 渲染图（`final_eval/renders/*.npy`）与 GT（`final_eval/gt/*.npy`）全部有限无 NaN/Inf；
  - **Fixed40 Full PSNR**：逐图均值 **27.643978 dB**（报告值 27.643978 dB，最大逐图差值 $5.81\times 10^{-7}\text{ dB}$）；Pooled PSNR **26.684660 dB**；
  - **Fixed40 Full SSIM**：逐图均值 **0.837094**（报告值 0.837094，最大逐图差值 $1.19\times 10^{-7}$）；
  - **术语口径纠偏**：Full SSIM 衡量全图 SSIM，与历史带 mask 的 `strict-SSIM` 评测域不同，不可混同；31.803 /s 仅为优化完成事件率，严禁标注为渲染 FPS。

### 2.5 核心物理反证与低纹理场景核实（Area 5，重点）
- **核验动因**：Planner 观察代表图 0/17/39，发现 GT 几乎整幅为蓝青色、低纹理平滑面，Render 亦为平滑色面。需判定该现象是否为解码、色彩空间错乱（BGR/RGB 反转）、缩放失真或 GT 导出错误。
- **Reviewer 独立源码级核对**：
  - 从原始 Bag `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag` 的 `/camera/color/image_raw/compressed` 中提取对应源时间的 JPEG 原图（640×480）；
  - 解码原图通道统计：
    - `fixed_00`：R 均值 50.2 (std 13.2)，G 均值 145.5 (std 4.7)，B 均值 172.7 (std 6.1)；
    - `fixed_17`：R 均值 42.7 (std 15.4)，G 均值 148.2 (std 3.9)，B 均值 177.9 (std 5.3)；
    - `fixed_39`：R 均值 35.2 (std 14.5)，G 均值 130.8 (std 3.5)，B 均值 162.8 (std 4.8)；
  - 原始 640×480 双线性缩放至 320×240 后，与 `final_eval/gt/` 下的评测 GT 逐像素比较：平均绝对差仅 **0.55 ~ 0.61 / 255**（完全符合 OpenCV 与 PIL 双线性插值的整型截断误差），最大差值 ≤ 7。
- **事实定性**：
  1. **无技术管线故障**：不存在 RGB/BGR 颠倒、解码损坏或 GT 导出错漏。原始 Bag 中的相机流**客观上就是整幅大面积蓝青色、低空间方差的平滑色面**。
  2. **PSNR 读数本质**：27.64 dB 衡量的是模型在全图平均相邻梯度仅 0.00986、逐图空间标准差仅 0.03053 的平滑色面上预测大面积接近均值色块的能力；在此类低高频纹理场景下，均方误差极低（MSE ~0.0017），因而产生膨胀的 PSNR 读数。
  3. **因果与证据边界**：低纹理是客观实测事实，但**禁止在报告或论文中将未记录的物理遮挡猜想（如人工遮挡镜头、盖板布帘）定性为已证实实测事实**；同时，**绝对不能把 27.64 dB 声称为高保真 3D 场景重建，更不能声称跨序列达成了 21+ dB 质量目标**。

### 2.6 CPU ATE 代理误差独立复算（Area 6）
- **核验条件**：基于实际派生 `/aft_mapped_to_init`（2841 帧）与原 Bag `/vrpn_client_node/UGV/pose`（42832 帧），时间差 $|dt| \le 20\text{ ms}$。
- **复算结果**（`recomputed_ate.json`）：
  - 匹配对数：**2836 / 2841**（覆盖率 99.82%），最大时间残差 19.225 ms；
  - 单一全局 SE(3) Umeyama 刚体对齐（尺度固定为 1.0，无分段对齐，无时延搜索，$\det(R)=1.000000$）；
  - **RMSE**：**14.933 cm**（复算差值 $3.55\times 10^{-15}\text{ cm}$）；Mean 13.432 cm，Median 12.302 cm，P90 24.123 cm，Max 31.981 cm。
- **口径边界**：FAST-LIVO2 里程计原点（IMU）与 VRPN 刚体标记原点存在未标定外参/杆臂，且 TB-1 沿用了 `lidar_legacy` 约定。本项仅作为**异原点轨迹对齐误差代理**，绝非正式定位 ATE，不能作为 <5 cm 承诺。

### 2.7 无新 Hash 与接口纯洁性（Area 7）
- `cross_sequence/` 脚本中未引入任何 `hashlib` 计算或新 SHA256 签名，清单中 `bag_sha256` 均显式标记为 `None` 或 `''`。
- 未调用会隐式计算 mask SHA 的 `utils.rgb_metrics.metric_record`。
- `check_exclusion_entry.py` 真实测试了 `BagRecordProvenanceReader` 与 `SourceSplitIndex` 在序号、Header 与 Seq 异常下的失败关闭行为（8/8 通过），真实入口逻辑受控。

---

## 3. 合同履行与偏离判定表

| 合同条款（`plan.md` §26） | 执行实测 | 判定 |
|---|---|---|
| **C1-0: 原始 Bag 与因果回放** | 142.47s 原始 bag，FAST-LIVO2 一次回放 153.33s，派生 11362 记录，L2=0 源映射 | **COMPLIANT** |
| **C1-1: $T_{\text{valid}}$ 消除死门** | 释放源跨度 139.899s ≤ 140.0s，冷启动损失 0.24s 记录在案 | **COMPLIANT** |
| **C1-1: 320×240 K 缩放** | 权威标定等比 0.5 缩放，正交 det=1.0，投影像素误差 6.1e-5 px | **COMPLIANT** |
| **C1-1: 身份元组与无新 Hash** | (topic, source_ns, frame_index)，split 事前冻结，无 payload hash | **COMPLIANT** |
| **C1-1: Holdout 切分与 Fixed40** | index%8 切分（2441 train / 349 test），linspace 取 40 个唯一 fixed40 事前冻结 | **COMPLIANT** |
| **C1-1: 评测域与无 ROI** | 空检测缓存，unmasked=1.0，全图 loss，仅报全图 PSNR/SSIM，不报背景 | **COMPLIANT** |
| **C1-2: 严格继承 TB-1 配置** | 0.7Hz、window32、K32、Latest-K4、S1、densify280、reset4800、SH3 逐项吻合 | **COMPLIANT** |
| **C1-2: 单 Attempt 与启动规则** | 1 次零优化 launch failure（/use_sim_time 修复并重冻结），随后唯一 attempt rc=0 | **COMPLIANT** |
| **C1-2: 点云 Bootstrap** | 首云 1042 点原生初始化，无预用未来点云 | **COMPLIANT** |
| **C1-3: 零 Test RGB 泄露** | lifecycle test updates = 0，observation 为 skipped_test 元数据，replay 0 泄露 | **COMPLIANT** |
| **C1-3: 指标与证据交付** | 40 图 float 渲染、守恒闭合、31.803/s 完成率、14.933cm 代理 ATE 已归档 | **COMPLIANT** |

---

## 4. 论文与结论引用强度约束（Reviewer 裁定准则）

为确保后续学术写作与项目证据链的严谨性，以下事实与边界被裁定为**不可突破的引用红线**：

1. **绝对禁止宣称达成质量目标**：
   - 27.643978 dB 是特定低纹理序列上的实测读数，**不可作为项目“全图 21+ dB”研究目标已达成或跨序列泛化成功的证据**。
2. **严禁跨序列直接比较 PSNR**：
   - 本轮 27.64 dB 与 Dynamic01 上的 OFF-Q1（19.44 dB）或 EXT-G1（20.23 dB）处于完全不同的视觉信息熵分布区间。跨序列比较无几何与外观对比意义，禁止计算“跨序列提升 7.4 dB”或对数比例。
3. **物理遮挡不可定性为已证实主因**：
   - 评测帧表现为大面积蓝青色平滑面是数值事实，其低方差与高 PSNR 具有直接因果性；但 bag 录制现场的具体物理情况（是镜头盖未取、贴近平整挡板、还是纯色房间墙面）属于无元数据支持的外部未知信息，论文与总结中**必须表述为“低纹理平滑视觉流（low-texture visual stream）”，严禁断言为“镜头物理遮挡”**。
4. **指标与服务口径严格分立**：
   - 31.803067 /s 必须明确标注为 `optimizer_completed events/s`，严禁写成或暗示为渲染帧率（FPS），不可用于宣称实时 30 FPS。
   - SSIM 必须标注为 `Full-frame SSIM`，不可与 Dynamic01 的 `strict-SSIM` 混同。
5. **ATE 必须维持代理标签**：
   - 14.933 cm 必须维持“异原点轨迹对齐误差代理（外参未核实）”描述，不构成对开题 ATE < 5 cm 目标的实测闭环。

---

## 5. 审查结论与交接

1. **审查结案**：本轮实验数据源头因果链完整，代码与执行遵循最小改动与严格冻结原则，零测试泄露闭合，全部指标已在 CPU 上无 Hash 复算验证，已满足 `plan.md` §26 全部验收条件。
2. **无需补充修改**：`docs/stage_sota/cross_c1_report.md` 文本陈述客观，已主动列明了上述低纹理边界、异原点 ATE 说明及事件率口径，无需打回修改报告。
3. **下游交接**：CROSS-C1 正式结案，评审证据存于 `output/stage_sota/cross_c1/review/`；后续研究讨论直接基于上述已核实事实与引用强度约束开展。不追加后续试验，不外溢审查权限。