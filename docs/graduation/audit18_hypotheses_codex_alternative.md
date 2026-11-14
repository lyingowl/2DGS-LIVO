# AUDIT-18：独立备选研究判断与跨数据集入口

作者：Codex 独立研究顾问；Sonnet 超时后的备选，未担任本轮 Reviewer。依据仅为 `plan.md` 当前背景/§7、有效 Codex 独审、R0 报告、外部就绪性文档和本轮汇总 JSON；未读其他猜想稿。检索日期：2026-11-12 UTC。

**首选下一任务是 Oxford Spires 的单序列跨域接入审计，序列 `2024-03-12-keble-college-02`。** 它同时提供 RGB、LiDAR、IMU、明确的 GT 原点和公开外参链，且官方已有 FAST-LIVO2 配置分支，最值得先消除物理接口未知量。先形成可审批的文件/存储/适配清单，再决定下载和短运行预算。本轮仅完成只读检索；数据集全流程、6GB 可行性及外部基线均未实测。D01/D02 仍属 M3DGR，不能充作跨数据集；CCF-B/专利不纳入跟踪。

## 一、先解决同点真值，再判断定位误差来源

**假说 H1：D01 诊断残差中存在由错原点产生、随姿态变化的系统分量；补齐独立外参能改变误差解释。** 已证的是源状态时基与本次 LIO 发布相位：2798 条有效状态、2793 对匹配、覆盖 0.998213、诊断 RMSE 0.145756939 m。尚未证明 UGV marker/body→MID-360 IMU 的旋转和杠杆臂。替代解释包括真实漂移、GT 间隙和残余同步误差；当前证据不能判定哪项主导，更不能预言补齐外参后低于 0.05 m。

最小区分验证应先索取官方刚体定义/标定，或另采独立标定序列并冻结外参；只用已存轨迹后处理，无需再次回放。采用 `T_wI=T_wM·T_MI` 的明确方向，在相同 2793 对上比较转换前后残差与姿态变化的关系；保持 scale=1、原窗口、最近一对一匹配、τ=0.02 s，不搜索时间偏移。杠杆臂导致的位置项为 `R_wM(t)·t_MI`，单次世界系 SE(3) 不能普遍消除它；若独立转换后该系统分量不下降，假说即受反证，转而分析真实运动误差。停止门是外参来源/方向无法证明；此时正式 ATE 继续 NA，不在同一评估轨迹拟合外参后报告独立 ATE。论文收益是将时间正确、坐标正确和真实定位性能分开，得到可用的定位实验入口，而非修饰旧代理数值。

## 二、跨域先测因果服务链，避免把快渲染写成快系统

**假说 H2：当前在线系统的主限制更可能在选帧、扩图和优化调度，而非终点 render 调用。** 第二次有效会话在 320×240、305129 点、SH3 下观测到 event 266.4668 FPS、同步 host 262.6051 FPS；现有服务证据另有约20Hz输入、cloud 驻留 p95 127.756 ms、train 接受间隔约1.4286 s。替代解释是在线点数增长、GPU竞争或前端延迟会改变瓶颈，终点模型不能代表整个过程。R0-F 已两次触 CUDA，原单会话协议 FAIL 保留；本建议不要求重测该结果。

下一轮获批后，最小区分验证可在首选序列先跑一个冻结的60源秒前缀、单前相机、原20Hz输入，采用事先定义的320×240去畸变针孔视图及新 K；seed=0 只作接入/资源冒烟，不作方法收益证据。逐身份记录接收、合法性决定、排队、前端状态、入图、优化完成、预览发布的 host-monotonic 时刻，并保留 source stamp；分别归因等待与计算，不用采集时间直接减重放墙钟。按各自合法输入/接受帧分母报告覆盖、明确丢弃理由、队深随时间及延迟分布。若 render 占关键路径主要份额且排队随其增长，H2受反证；若增长来自扩图/更新阶段，才进入相应调度消融。

初始停止门建议为一次冒烟≤120墙秒、源前缀60 s，发生 OOM、时钟/外参方向不明或身份收据无法闭合即停止，不自动减画幅或换输入补成通过；具体显存/队列安全水位须由执行者根据既有容量合同在运行前冻结。6GB 仅决定要从有界前缀和单相机开始，不构成不会 OOM 的保证。论文收益是可解释的20Hz输入服务能力和资源边界；它不能验证全流程30FPS，更不能单独证明动态保护有效。

## 三、外部在线比较先回答“同协议能否成立”

**下一决定 H3：Gaussian-LIC 是否值得进入受限接入阶段，取决于能否保持深度补全、原生前端与真正留出，同时满足本机资源。** 当前是 NOT READY：权重/依赖缺失，320×240 engine 无入口，四路适配和 fixed40 完全排除均缺；`depth_completion:false` 不会绕过无条件构造。替代解释是主要困难只是可修复的接口工程，补齐后即可比较；6GB实测尚不能支持或否定它。

优先审批一个 CPU 接口设计门：冻结 BGR8→RGB、米制32FC1深度、世界系XYZRGB、`T_wc` 的来源与方向；用中心/边缘点、逆变换、±0.01 s 四路匹配、held-out污染夹具验证。依赖版本、`Large_300.pth` 来源、320×240 engine方案和下载/构建/存储预算全部列明后，才申请一次短原生系统冒烟；缺任一关键件即停止升级，不先开始≥3seed质量主表。固定已知位姿的后端比较可独立研究外观，但仍不能抵作外部在线完整系统对比；若最终无法公平接入，应由用户/导师明确批准替代。论文收益是一个可解释的公平外部对照或清楚的替代决定，避免把环境移植差异当方法差异。

## 两个候选的官方证据与取舍

**首选 Oxford Spires：优先定位/静态几何与外观跨域。** 原生为3路1440×1080彩色鱼眼20Hz、Hesai QT64 10Hz、Alphasense IMU 400Hz；本机只接前相机。与 M3DGR 的 MID-360/driver2 CustomMsg、针孔RGB不同，需要 Hesai PointCloud2逐点时间/去畸变契约、鱼眼重映射和新的 LiDAR–IMU–相机链；不能仅改话题名。官方提供 FAST-LIVO2 的 `config-used-OSD` 分支，可作为接入参考，不能据此声称本机已可运行。[官方传感器说明](https://github.com/ori-drs/oxford_spires_dataset/wiki/Sensors)、[官方评测仓库](https://github.com/ori-drs/oxford_spires_dataset#localisation-benchmark)。

该序列最小定位接入文件集是 ROS1 单 bag `raw/rosbag/1710255615_2024-03-12-15-00-16_0.bag`（官方列5.13 GB）、`processed/trajectory/gt-tum.txt`（1.2 MB）及 `configs/sensor.yaml`；不用下载全库/三相机图片压缩包/处理后地图。此处为单序列最小文件集，不声称它是全库体积最小的序列。几何评测另需该站点 TLS map，其下载与解压预算须另列。[官方bag清单](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/tree/main/sequences/2024-03-12-keble-college-02/raw/rosbag)、[官方GT清单](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/tree/main/sequences/2024-03-12-keble-college-02/processed/trajectory)。

GT 是移动LiDAR云向独立 TLS 地图配准得到的 **base frame** 位姿，官方说明轨迹精度约1–2 cm；TLS点精度不能冒充轨迹精度。base←LiDAR 的平移为 `[0,0,0.124]` m、四元数xyzw为 `[0,0,1,0]`，相机←LiDAR及相机←IMU也有公开数值和方向，故存在可查的旋转/杠杆臂链；仍须CPU验证组合方向与实际前端状态原点。无需从测试轨迹拟合外参。GT依赖LiDAR地图配准，论文应说明其生成过程。[官方GT方法与原点](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth)、[官方标定数值](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml)。

真实待补是 bag实际话题/逐点字段核验、原始图像是否需debayer、鱼眼有效视域/新K、前端输出相位、GT覆盖和运行/存储预算；wiki使用 `color/image/compressed`，当前YAML使用 `debayered/image/compressed`，不能预认两者等价。本次未找到该序列的逐帧动态类别/运动掩码证据，故先用于定位和静态重建跨域，不承担动态场景泛化结论。

**备选 BotanicGarden：传感器接近，GT原点清楚，下载量含义更需谨慎。** 可取单序列1018-00的公开VLIO bag，RGB为DALSA，另有VLP16/AVIA和Xsens/BMI088；建议优先VLP16+Xsens链，需新增旋转式PointCloud2接入。若改用AVIA，则是 `livox_ros_driver/CustomMsg`，并非现有driver2类型；BMI088加速度单位也有官方特别说明。官方表对1018-00列13.0 GB，但脚注明确指 imagezip 与无视觉bag，不能把13 GB当RGB+LiDAR+IMU单bag精确下载预算，需下一轮核VLIO文件元数据。[官方数据/话题/体积脚注](https://github.com/robot-pesg/BotanicGarden#data-sequences)。

其GT追踪VLP16原点，来自测量级地图内定位；公开 `T_xsens_vlp16` 和 `T_rgb0_vlp16` 含旋转、平移及方向注释，具备直接转换的证据。README建议手眼对齐，正式评估应优先使用独立官方标定，不能在被评轨迹上拟合后称独立ATE；`seq_extrinsics.yaml` 是序列之间的世界系关系，不是替代IMU杠杆臂。1018-00未列在语义标注序列中，已公布语义也不自动等于动态物体运动真值，故同样先作植被环境定位/几何跨域。[官方GT说明](https://github.com/robot-pesg/BotanicGarden#evaluation)、[官方传感器外参](https://github.com/robot-pesg/BotanicGarden/blob/main/calib/extrinsics/calib_chain.yaml)、[序列间变换](https://github.com/robot-pesg/BotanicGarden/blob/main/calib/extrinsics/seq_extrinsics.yaml)。

## 交接

Planner先将首选的 **Oxford Spires keble-college-02单序列接入审计** 写成下一轮待审合同，确定存储位置、仅上述最小文件集、下载/解压/适配与冒烟预算，再申请执行授权；独审返修是否关闭仍由原Reviewer定点确认。本稿交付路径为 `docs/graduation/audit18_hypotheses_codex_alternative.md`，不修改计划、源码、实验数据或R0报告。
