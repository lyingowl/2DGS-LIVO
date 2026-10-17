# 阶段 0 与 S1-preflight 完整协议历史归档（plan.md §6 迁移，2026-09-02）

> 本文件是 `plan.md` §6（阶段 0 与 S1-preflight 推进记录）在阶段被 Planner 判定
> `已完成` 后的逐段原文迁移，未改写任何事实（原文照录）。`plan.md` 中该阶段已按
> §0 阶段压缩规则压缩为阶段名称 + 工作概况，详细协议、任务清单、边界条件、Reviewer
> 处理记录与逐次验收结论请查阅本文件。权威结论摘要另见 `docs/paper_evidence.md` §3–§5。

## 6. 阶段 0 与 S1-preflight 推进记录

### 6.1 目标

修复并验证实验有效配置的落盘与恢复，避免后续 baseline 从错误的 `slam_cfg.json` 读取旧内参。此步骤只处理配置可追溯性，不启动阶段 1 训练，不引入动态算法。

### 6.2 本轮唯一假设

若训练实际使用的 yaml 覆盖值和图像缩放后的有效内参能完整写入并重新读取，阶段 1 baseline 才具备可复现实验前提。

### 6.3 S1-preflight 任务

1. 修复 `train_slam.py` 的配置记录路径：加载 `--calib_yaml` 后，将实际使用的 `fx/fy/cx/cy/img_width/img_height` 和缩放来源写入 `slam_cfg.json`，或在输出阶段直接记录有效配置对象。
2. 保留原始 yaml 值、实际输入图像尺寸、缩放比例和最终 renderer 内参，避免把 `scale: 0.5` 重复应用。
3. 为配置落盘增加 CPU 测试：使用 `config/pinhole_m3dgr.yaml` 和 320x240 输入，断言记录值对应 607.8 系列标定经过 0.5 缩放后的有效内参，而不是旧的 458.654 系列。
4. 用干净解释器生成一个最小输出目录，读取 `slam_cfg.json`，核对落盘值与训练/相机构造实际接收的值一致；记录命令、commit、seed、GPU 和产物。
5. 不在本步骤启动完整 baseline，不修改动态 mask、滑动窗口、体素删除或优化器逻辑。

### 6.4 必须产物

- 配置记录修复及对应的 CPU/最小化回归测试。
- 一个新的最小输出目录及正确的 `slam_cfg.json`。
- `docs/stage0/rev_baseline_errata.md` 的更新说明，注明旧产物仍不可作为 baseline。
- S1-preflight 执行反馈。

### 6.5 S1-preflight 验收门槛

- 新输出的 `slam_cfg.json` 记录实际生效的 yaml 覆盖内参、输入尺寸和缩放比例；不再出现旧 458.654 系列值。
- CPU/最小化测试通过，且没有改变当前 renderer 实际使用的数值。
- 配置可从干净解释器生成并重新读取，命令、commit、seed、GPU 和产物可追溯。
- 旧 REV 产物仍明确标为历史参考；阶段 1 baseline 不得引用其错误字段。
- S1-preflight 通过后，才激活阶段 1 的最小静态局部 baseline。

### 6.6 S1-preflight 边界条件与可能失败原因

- `/cloud_registered` 已确认是当前配准帧，但动态点在 GS 作出判断前已经写入 FAST-LIVO2 历史 voxel-octree；单纯阻止后续插入仍不足以清理旧污染。
- ROS header 时钟若来自不同 clock domain，表面上 `dt<100 ms` 仍可能无意义；仿真时间、回放时间和 wall time 必须区分。
- 世界系虽同名但原点/重定位后发生跳变，会让体素误伤静态区域；frame 名相同不是变换正确的证据。
- 当前相机内参存在两套历史值，错误版本会把投影误差伪装成动态 residual。
- 缺少动态 3D 真值时，单看 loss 会奖励“大面积屏蔽”；必须建立人工标注或独立几何评估。
- Dynamic01 提供同一 rosbag 和 VRPN 真值候选，但坐标变换、时间戳和有效覆盖未经验证前仍不能评价定位收益。
- 直接删除整个根 voxel 会连带删除其中静态平面点；只删叶/点又要求重算平面均值、协方差、法向和层级状态。未通过误删保护测试前不得接入在线地图。
- LIO/VIO 同步删除涉及跨容器所有权和引用生命周期；任何只验证“程序没崩”的测试都不够，必须检查残差构建不再访问已删除 feature、地图统计量有限且可继续更新。
- Dynamic01 若不包含暂静后复动事件，只能支持“移动动态物体”结论；该边界只能等待合适的补充公共数据验证，不能凭算法设计声称已解决。
- “人工标注”仅指从公共 Dynamic01 抽取少量代表帧，对可见人物做 2D mask，并借助 bag 内对齐深度生成可核查的 3D 动态区域参考；它不修改原 bag，也不要求项目负责人重新采集数据。若深度遮挡或对齐质量不足，该帧必须排除或只作 2D 评估。
- 原始 Dynamic01.bag 不包含三个派生话题，直接 `rosbag info` 不能替代 FAST-LIVO2 运行时采样。
- FAST-LIVO2 用 `ros::Time::now()` 重写派生消息时间；即使三个派生话题 header 很接近，也不能证明原始 RGB/LiDAR 观测同步。
- 启动期、暂停回放或非 1x 回放会污染频率和 wall-time 延迟；必须记录稳定采样区间与 `/use_sim_time` 状态。
- replay 保存的 lidar depth 与当前重投影可能共享同一实现假设，二者一致不能独立证明真实传感器标定正确；这里只能证明软件闭环一致性。
- 主点偏移、图像 0.5 缩放、矩阵左右乘或 world-to-camera/camera-to-world 取逆错误都可能在特定帧上偶然抵消，多帧分散采样用于降低该风险。
- 旧 JSON 只有一个 keyframe 220 样本，不能直接继承 `overall_passed=true`。
- 文档修正不能掩盖 `slam_cfg.json` 的实现 bug；该 bug 仍是阶段 1 首次实验前的强制 preflight。
- 直接把 `scale: 0.5` 写入配置并再次缩放会产生双重缩放；必须区分来源说明和计算字段。
- 只测试 JSON 字段存在而不对比相机构造实际值，仍可能出现“日志正确、训练错误”或相反情况。
- 最小输出测试若依赖 CUDA/ROS，则不能作为配置落盘的唯一证据；必须保留 CPU 可执行检查。

### 6.7 已确认决策（2026-08-05）

1. 目标部署话题为 `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`；后者经源码核查为 `camera_init` 下的当前配准帧，不是累计地图。
2. 最终目标必须删除历史 voxel-octree 动态点；仅过滤未来残差/插入只能作为前置保护层，不能作为最终完成条件。
3. FAST-LIVO2 工作树位于 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2`；目标数据是 `datasets/Dynamic01.bag`，其中 `/vrpn_client_node/UGV/pose` 为真值候选。
4. 权威标定为 `config/pinhole_m3dgr.yaml`（fx≈607.8），并与 FAST-LIVO2 的 `config/camera_pinhole_m3dgr.yaml` 数值一致。fx≈458.7 的历史结果不再作为 Dynamic01 标定依据。
5. 当前最低部署基线是 RTX 3060 6 GB；所有显存和吞吐验收以该卡为准。
6. 目标性能是 30 FPS，而不是允许滞后 30 帧。
7. 历史动态点必须从 LIO `voxel_map_` 与 VIO `feat_map`/关联 feature 同步删除。
8. 当前尚未找到与 Dynamic01 同场景且适合边界对照的数据集；Dynamic01 仍作为第一主数据集，缺失场景不得被默认为已覆盖。
9. 30 FPS 是最终 GS 主循环目标；S0.1 实测当前 dirty FAST-LIVO2 派生速率为 RGB≈20 Hz、pose≈20 Hz、cloud≈40 Hz。阶段 6 必须重新冻结实际系统的多速率验收，不能通过重复消息伪造独立更新。

### 6.8 已确认的阶段 0 产品范围

1. 当前结论先严格限定为 Dynamic01 覆盖的持续移动动态物体；“暂时静止后重新运动”列为未验证边界。
2. 后续实验允许从公共 Dynamic01 抽取少量代表帧制作人物 2D mask/深度支持的 3D 参考标注；不修改原始 bag，也不要求重新录制。

### 6.9 Reviewer 处理记录（S0.3 最终更新，2026-08-16）

| Review 项 | 最终状态 | 关闭节点/绑定步骤 |
|---|---|---|
| B-1 Dynamic01 运行证据缺失 | **已关闭** | S0.1 通过（2026-08-11）；运行产物齐全，结论限于记录的 dirty FAST-LIVO2 单次运行 |
| B-2 标定闭环脚本丢失 | **已关闭** | S0.2-R1 通过（2026-08-16）；可审查源码、交叉 depth 判定、完整 exclusions 与合并后的系统合约均已核对 |
| B-3 `slam_cfg.json` 内参错误 | **已关闭** | S1-preflight-R1 通过（2026-08-17）；真实 offline replay 首帧 Camera、配置记录和 `slam_cfg.json` 四方一致，正/负对照与 Implementer 反馈齐全 |
| B-4 yaml 缺少 `scale: 0.5` 说明 | **已关闭** | S0.3 完成；`docs/system_contract.md` §8 补充 FAST-LIVO2 `scale:0.5` 来源说明，明确本项目不引入第二次缩放 |
| B-5 `bgr8` 未写入 JSON | **已关闭** | S0.1 已补齐；`docs/stage0/dynamic01_runtime_topics.json` 含 `encoding: bgr8 (confirmed, 100% consistent)` |
| B-6 早期 gate 与最终质量混读 | **已关闭** | S0.3 完成；`docs/stage0/rev_baseline_errata.md` 分开记录 iteration-20 gate fail 与最终 PSNR 17.8--18.4 停滞；REV 不作为可信 baseline |

### 6.10 S0.1 Planner 验收结论（2026-08-11）

`S0.1：已完成`。Planner 独立核对四类产物，CSV 稳定窗口计数为 RGB 3466、pose 3467、cloud 6933；空点云 78 帧，占 1.125%，与 JSON 一致；JSON 格式有效，运行命令、版本、dirty 文件和限制均有记录。五项 6.5（旧版 S0.1）门槛满足，reviewer B-1 关闭。

阶段性事实：当前 dirty FAST-LIVO2 派生话题为约 20/20/40 Hz，`/rgb_img.frame_id` 为空，`/cloud_registered` 为双 schema。时间统计是派生发布时间关系，不是传感器源同步证据。单次 dirty 版本运行、未验证重启/重定位，是可接受但必须保留的范围限制。

### 6.11 S0.2 Planner 验收结论（2026-08-15）

`S0.2：已执行，未通过`。以下内容已满足：可审查源码恢复；内参检查覆盖 526 帧；SO(3) 与 FAST-LIVO2 `Rcl/Pcl` 数值检查通过；LiDAR→camera 方向文字已修正；12 个候选无早停；新旧 JSON 差异已反馈。

退回原因：

1. replay `depth_residual` 用投影点云构造 z-buffer，再用同一批点查询该 z-buffer，结果天然非负且在低碰撞数据上几乎恒为零；当前 `passed` 实际只取决于 overlap 和接受样本数，不能构成 replay depth 闭环证据。
2. run_002 的部分 keyframe 明确包含录制时保存的 `lidar_depth.npy`，脚本没有使用这一独立产物做交叉比较。
3. JSON 只保存前 5 条 `excluded_time_gate_sample`，与反馈“全部 122 条排除记录已写入 JSON”不一致。
4. `docs/system_contract.md` 被旧内容覆盖，丢失已验收的 S0.1 第 7 节，并重新声称运行时字段/频率仍待记录，构成证据回退。

因此 B-2 只能算“源码缺失部分关闭”，完整标定闭环可复现性仍未通过。S0.3 不激活。

### 6.12 S0.2-R1 Planner 验收结论（2026-08-16）

`S0.2-R1：已完成`。Planner 独立核对实现与机器可读产物：replay 判定使用 keyframe 保存的 `lidar_depth` 与独立重投影 depth 的交叉残差；旧 z-buffer 自一致性不参与 verdict；JSON 含 122 条完整时间排除、12 个确定性候选和 4 个通过样本。通过样本为 kf 45/155/232/342，overlap 703/1121/1473/838，median 约 0.86e-7--1.97e-7m，P90 约 2.65e-7--4.55e-7m，满足预冻结 1e-4/1e-3m 门槛。`docs/system_contract.md` 同时保留 S0.1 的 20/20/40Hz、双 schema、TF/时间限制和 S0.2 外参方向裁决。

结论范围仅为软件闭环一致性，不独立证明真实传感器标定精度；7 个候选 overlap<50、1 个缺少保存 depth 均已如实排除。Reviewer B-2 关闭，S0.3 激活。

### 6.13 后续排队步骤（历史）

1. 完成当前 `S1-preflight-R1` 的集成补证并通过验收门槛。
2. S1-preflight-R1 通过后，激活阶段 1 的最小静态局部 baseline。

### 6.14 阶段结论

`阶段 0：已完成（S0.3，2026-08-16）`。S0.1 运行时证据、S0.2-R1 标定/深度软件闭环、S0.3 文档勘误、Dynamic01 片段登记、证据索引和 REV baseline 勘误均已形成；S0.2 首轮失败记录保留用于审计。S1-preflight-R1 已于 2026-08-17 通过，当前唯一进行中步骤已切换为阶段 1 的 `S1.1`。现有 REV baseline 继续只作历史参考。

### 6.15 S1-preflight Reviewer 处理与 Planner 判定（2026-08-16）

Reviewer 审查了 commit `fecbbfe`，并在 `review.md` §I 给出补充范围验证。Planner 映射如下：

| Reviewer 意见 | 已有证据 | 阶段影响 | Planner 动作 |
|---|---|---|---|
| 新配置记录包含 yaml 原值、320x240 输入、0.5 缩放和 renderer 内参，且无旧 458.654 系数值 | `output/S1_preflight_cfgcheck/{slam_cfg.json,provenance.json}`；CPU 测试 PASS | S1-preflight 数值核心风险已闭合 | 接受，保留为待最终验收证据 |
| `train_slam.py` 首次入库，普通 git diff 无法证明未夹带范围外修改 | `archive/s1_preflight_scope/` 以旧 pyc 重建并作指令级比对；8 个变更区均与标定记录有关，范围外关键词 0 命中 | 原结构性审查风险已闭合 | 接受；不再要求重复范围审计 |
| 当前测试只覆盖纯函数，未行为级执行实际 offline/online 集成路径 | Reviewer 静态核对集成点，但未运行最小 replay/相机构造闭环 | 不满足 §6.3.4 中“落盘值与训练/相机构造实际接收值一致”的强表述 | 退回补证；不得以静态阅读替代行为证据 |
| 缺少第 0 节固定模板的 Implementer 执行反馈 | `review.md` 仅有 Reviewer 反馈 | §6.4 必须产物不完整 | 退回补交 |

**Planner 判定：`S1-preflight：证据不足，暂不通过`。** 这不是数值修复失败；原因是行为级集成证据和必须反馈缺失。阶段 1 baseline 不激活。

#### S1-preflight-R1 唯一任务

本轮只补证，不重写配置方案、不运行完整 baseline、不触碰动态 mask、滑动窗口、体素或优化器：

1. 通过实际 `train_slam.py` offline replay 配置/首帧相机构造路径执行最小集成检查；允许在进入优化前停止，但不得用仅调用 `build_calibration_record()` 的纯函数测试代替。
2. 从同一次运行导出三方值：yaml 原始内参、首帧相机构造实际接收的输入尺寸与 renderer 内参、最终 `slam_cfg.json` 顶层及嵌套内参。
3. 逐字段断言三方一致，断言缩放只应用一次，并确认旧 458.654 系值不存在；记录任何导入、ROS、CUDA 或数据缺失失败，不得跳过后仍报 PASS。
4. 产物写入新的 `output/S1_preflight_r1/`，记录命令、commit、dirty 状态、seed、GPU/CPU、输入 keyframe 和退出点；不得覆盖 `output/S1_preflight_cfgcheck/`。
5. Implementer 按第 0 节固定模板提交完整执行反馈，并明确 `论文证据更新：新增 / 修订 / 无（说明原因）`。

#### S1-preflight-R1 验收门槛

- 行为级检查确实经过 `train_slam.py` offline replay 配置和真实首帧相机构造路径，并在产物中给出可审计标记；仅 monkeypatch 返回预期常量、仅静态阅读或仅纯函数调用均不通过。
- yaml 原值、实际相机构造值与落盘值逐字段一致：640x480 的 607.8 系标定只缩放一次为 320x240 的 fx/fy≈303.9；无旧 458.654 系值。
- 检查可重复运行，失败时非零退出；产物和 provenance 完整，旧 REV 产物保持不变。
- Implementer 标准反馈完整，包含实际结果、失败样本、范围限制和论文证据更新。
- 满足后由 Planner 标记 `S1-preflight-R1：已完成`，关闭 B-3，并把阶段 1 最小静态局部 baseline 设为唯一进行中步骤。

### 6.16 S1-preflight-R1 Planner 最终验收（2026-08-17）

`S1-preflight-R1：已完成`。Planner 独立读取并复跑 `review.md` §J 的正向、负向和 CPU 回归：

- 正向命令真实经过 `train_slam.py` offline replay 配置、`ReplayCameraProvider` 的 5 个 Camera 构造及检查函数，在 `ReplayPointCloudProvider` 和训练循环前退出 0；`output/S1_preflight_r1/s1_r1_report.json` 为 `overall_passed=true`。
- yaml 原始值为 640x480、fx/fy 约 607.8；首帧 Camera、calibration record、`slam_cfg.json` 顶层及嵌套 renderer 内参均为 320x240、fx/fy 约 303.9，证明 0.5 缩放仅应用一次，旧 458.654 系值不存在。
- 空切片负向对照构造 0 个 Camera，`output/S1_preflight_r1_neg/s1_r1_report.json` 为 `overall_passed=false`，进程退出 1；失败路径未静默通过。
- `scripts/test_slam_cfg_persistence.py` 在 `gs_env` 中通过；Implementer 反馈包含命令、commit、dirty 状态、seed、RTX 3060 Laptop GPU、退出点、失败样本和范围限制。

结论范围仅为配置落盘与相机构造的软件集成一致性，不独立证明真实物理标定精度。Reviewer B-3 关闭，阶段 1 baseline 激活。

