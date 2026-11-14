# CROSS-D1 CPU失败收口：原§8完整合同与执行状态归档（2026-11-12 UTC）

仅归档合同与记录，不封板、不取消或缩小原NVS双集合/TLS/FPS目标。原启动停止门FAIL保留；进一步前端与GPU须按新待审§9取得授权。

## 8. CROSS-D1：Oxford Spires官方NVS＋TLS＋FPS（AUDIT-19修订，用户已授权）

**状态/责任**：5次前端启动（含diagnostic）已越≤3零状态门，主Planner已API中断并核无残留私有前端/ROS。现仅CPU≤10min定位/补账报告后独审，禁止回放/GPU；不追认越预算，未整轮结案。Architect已交[功能接口](../../../docs/arch/cross_dataset_interface.md)与[公开资产/预算](../../../docs/arch/oxford_benchmark_assets.md)；原合同单一Coder流程为CPU门→1次训练→1次独立评测→合并独审，不改生产/冻结源，不建gs_a9轮次补丁。

### AUDIT-19五项取舍与探索命题

| 必答 | 决定与判定范围 |
|---|---|
| 官方NVS/序列外 | 采纳官方in/out真实身份。Keble-02不在官方三组，选Keble-04：quad训练/序列内、同次采集后段lawn轨迹外，无须另找独立录制。H_N：Δ=PSNR_in−PSNR_out小于Splatfacto，且绝对out_PSNR/SSIM不低、out_LPIPS不高，防止两边都差但跌幅小。 |
| 独立TLS几何 | 采纳GPU导出expected depth/alpha再CPU表面评测，不是仅CPU一次即可关闭A4。实际完成及独审后才记独立几何已测，不自动证2D优于3D或法向单因素收益。 |
| ATE位置 | 仅FAST-LIVO2背景及时间/坐标验证，移出领先和后端贡献；不证优于前端或反馈。M3DGR官方benchmark CPU≤30min保留，非主推进。 |
| FPS | 并入唯一评测GPU进程，预注册5帧预热＋全部实际官方cam0 in/out一次；不重测D01。 |
| 领域主张 | 当前领先命题限在线因果LiDAR-视觉2DGS/6GB；动态研究旧局部正面及负结果如实保留，不借Oxford无标签冒称动态SOTA，不新D01 OFF/ON。核心研究目标与原数值对账不自动取消。 |

**可比性**：单seed只看方向；任何领先需≥3seed同输入/相机/划分/指标/资源及代表性外部对照。本轮前缀140s、单cam、320×240、稀疏admitted训练不同官方完整轨迹/多cam/原尺寸/5000步；发表数值仅context。无同分辨率基线渲染/checkpoint不判H_N胜出；即使赢一个Splatfacto参照也不自动SOTA，不归因法向单因素；Oxford的动态ROI关闭差异单列，不改D01冻结基线或动态研究目标。

### D1-0 资产与存储预检（准备≤1工作日）

- **目标/输入**：选 `2024-03-12-keble-college-04`。首bag `raw/rosbag/1710256650_2024-03-12-15-17-31_0.bag` 官方9.47GB≈8.82GiB；TLS `ground_truth_map/keble-college/merged-cloud-1cm.pcd` 官方1.55GB≈1.44GiB；GT候选 `processed/trajectory/gt-tum.txt` 须HEAD实核。加sensor.yaml、官方FAST-LIVO2 `config-used-OSD`参考。精确公共URL见[资产接口](../../../docs/arch/oxford_benchmark_assets.md)。
- **方法/预期**：先公共HF API/HEAD核版本/许可/署名、真实字节/条目及 `novel_view_synthesis_benchmark/training_data/nvs*` ZIP确名。用成熟HTTP range/ZIP工具先取小metadata、官方transforms与两split，再按条目仅取cam0测试图；不默认全ZIP/全库/训练图包。Web不可达不等于不存在，可用用户授权公开网络CLI探针；真实权限拒绝须解决，不能绕过。
- **预算/输出**：项目与/tmp同盘约21GiB可用；新增总≤14GiB且空闲≥4GiB，含raw/cache/ZIP/派生/源码/ckpt/TLS/日志，统一 `output/cross_dataset/oxford_spires/`。写 `input_manifest.json`、`asset_probe.json`、峰值预算及架构接口。不得清用户旧数据/失败记录；临时缓存仅在独立输入已验证保留、来源可重取且非唯一后可清理。
- **验收/停止**：先探针再大下载；range不支持且完整包超预算，报真实所需字节/可选存储，不暗扩预算、换数据或删测试。30min为下载观察点，保留续传partial、不反复重启。许可/访问/磁盘真阻断交对应owner；需新依赖安装先报告，不污染gs_env/生产。

### D1-1 官方身份、虚拟相机与坐标CPU门

- **目标/输入**：读真实bag、[官方NVS](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/blob/main/novel_view_synthesis_benchmark/README.md)、transforms_train/transforms_train_eval及当时Nerfstudio划分规则，重建全部实际cam0 in/out身份，不猜fraction=固定40。Hesai逐点时钟/单位、IMU与debayered/color话题按真字段核验；源状态沿R0旁路。
- **方法/预期**：训练原鱼眼与官方已去畸变图各按自身模型映射同一cam0虚拟320×240，初值HFOV90°、fx=fy=160、cx=159.5/cy=119.5；保存GT重采样有效mask。几何重采样有效域mask与动态ROI分离，训练/评测仅合法相机像素；90°视域CPU证实全有效则沿原路径、不加新防御层。RGB评分仅预注册GT有效域，不用pred alpha剔难像素；官方去畸变图不再按鱼眼处理。中心/边缘射线往返≤.5px，9图contactsheet实看。
- **隔离/坐标**：两test集合及全部同源相机身份不进bootstrap/颜色初始化/训练/回放，lawn仅离线；逐点/帧颜色provenance闭合。官方COLMAP pose可作离线测试参考，未来BA不自动等于训练泄漏，但不能把未来修正pose送在线学习。世界转换只用训练共同身份/独立GT预冻，不用test图拟合；COLMAP无米制尺度时仅用训练GT求唯一Sim(3)转换参考pose单位，不缩放Gaussian地图、不在test拟合。地图→TLS尺度保持1；[GT base/IMU链](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth)按[标定方向](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml)核验。
- **输出/验收/停止**：`calibration_contract.json`及完整身份/时间/pose/K/采样空隙/有效域/覆盖账。关键模型、身份或坐标证据缺失，阻断相应GPU测量，不假称官方可比，继续独立CPU项。模块按功能命名，接口落点沿架构，不改冻结训练默认。

### D1-2 单次因果前端派生与一个在线训练臂

- **目标/输入**：沿成熟CROSS-C1入口；独立副本只适配dataset/calib/必要adapter，保留生产odom/TF及source/publication/stateID旁路。
- **方法/预算**：前端运行前冻结协议/源码补丁/输入/命令；无RViz/私有master，源140s单次CPU派生、真实1臂wall≤210s；不足则预记T_valid/完成水位T_valid−.5s。之后seed1采用TB1-static：无本序列因果语义观测，明确关闭动态语义ROI loss mask，不套D01 YOLO/cache，源滤OFF；S1 clamp及其它优化/准入/SH3/LatestK4/K32p.3不变，不插normal/SH/曝光扫参，1次训练attempt source140/ready160/hard170s。
- **输出/预期/验收**：`runs/` checkpoint、逐行及时日志与阶段尝试账。明确140s前缀/单cam/稀疏admitted覆盖不同官方完整多cam训练；两官方test集合全部报覆盖与结果，不挑可见视角删差图，不宣称原始流前后端同机并行全流程速度。GPU前冻结两split与本阶段输入/命令/预算。

### D1-3 唯一独立CUDA评测：NVS、FPS、深度导出及CPU TLS

- **目标/输入**：复用既有终点评测/完整K恢复链，不改巨型train_slam嵌评测。评测进程≤180s（新增双集合/深度导出，事前由60调整）；训练+评测最多2个触CUDA进程、累计≤350s，每阶段一次。
- **NVS/FPS方法**：预注册5帧warmup不评分/不计时，随后所有实际官方cam0 in/out各一次，逐图PSNR/SSIM/LPIPS及CUDA event当前流时间/同步host分别报；D2H、指标、写图、深度导出另计。逐帧及时落盘，monitor收尾异常保留结果，不另测D01；无同协议Splatfacto不宣领先。
- **表面方法**：同一GPU进程导出所有实际admitted训练相机（≤128，按时间留存）的expected depth/alpha/fullK/T_wc，再CPU反投影表面cloud，不拿Gaussian中心PLY代替表面。工程初值预冻：alpha≥.5、depth[.3,60]m、stride2、两云voxel .02m；若官方不同，官方完整协议与项目派生协议分列。GPU导出计180s，TLS读取/融合/KD统计CPU≤1h。
- **TLS验收**：优先官方公共ROI；前缀不覆全站时预先按训练参考轨迹/观测域限定公共ROI，不按预测哪里好选。记录裁外/无覆盖/无效、采样前后数/密度；empty recon F1=0，不误报优秀precision。依[论文§6.2](https://arxiv.org/html/2411.10546v2#S6.SS2)报precision/recall/F1@.05/.10m，accuracy=recon→TLS均值、completeness反向，补充Chamfer=(两有向均值)/2，单位m非平方；原论文几何对照VILENS-SLAM/OpenMVS/Nerfacto，不是Splatfacto点云。地图→TLS仅固定训练侧独立参考变换、scale1；若官方要求ICP，以固定参数单列配准后指标，不伪装绝对几何。
- **输出/停止**：`eval/`、`nvs_in/`、`nvs_out/`、`geometry/` 保存逐图/深度/表面/距离统计/阶段计时。资源预算内能做则实做，不只列可行性。任一分支阻断仍记录对应未完成及owner，不抹任务或声称A4全已测；保存已得artifact。OOM/超时/触CUDA或实测后崩溃不自动重跑，不降画幅/换窗凑通过；仅CPU/import未触CUDA前失败按既有≤3规则修。每阶段开始前落protocol/命令/补丁/身份与预算，durable日志，不事后重建。

### D1-4 独立CPU收口与对照表

- **目标/输入/方法**：M3DGR官方benchmark≤30min沿[旧合同](plan_history_cross_d1_before_audit19_20261112.md)单次用R0现有轨迹，先核并固定[官方evo默认](https://github.com/sjtuyinjie/M3DGR#6-evaluation)，不扫容差/τ/拟标定/重放、不改旧NA。Architect对[GS-LIVM](https://github.com/xieyuser/GS-LIVM)接口/依赖/heldout CPU≤90min独立并行，不阻GPU；不安装/新baseline训练，给一个推荐和最短smoke预算。
- **预期/输出/验收**：`eval/m3dgr_benchmark_ape.json`、`docs/arch/external_online_selection.md`及对照表。发表NVS原尺寸/5000步数字仅context；若公开有同相机baseline渲染，按同虚拟射线CPU重算，无则列后续同协议待测，不借数冒SOTA。TLS仅列实际可得官方方法；冻结先后、两CUDA阶段、partial/failed总账完整。

### D1-5 一次独审与完成标准

- **输出/流程**：统一 `output/cross_dataset/oxford_spires/{input_manifest.json,asset_probe.json,calibration_contract.json,protocol.json,runs/,eval/,nvs_in/,nvs_out/,geometry/}`，报告 `docs/graduation/cross_d1_report.md`，架构两接口为 `cross_dataset_interface.md`/`oxford_benchmark_assets.md`。独立Gemini四项：输入/坐标/独立TLS、数值/计时、test隔离、预算/前置freeze/结论；失败如实替代。不重审TB1已过部分。
- **验收/停止**：CPU启动或元数据可读不算完成；须分别交官方NVS双集合、TLS表面几何和FPS实际结果/覆盖，真实阻断记对应未完成与后续owner。独立几何完成及独审后才更新A4已测，不自动证明2D优于3D/normal因果。低纹理/rolling shutter/去畸变边缘/时钟漂移/动态物体/IMU与GT原点/采样空隙保留反例；单seed只方向，领先需≥3seed同协议代表对照。独审后Planner+Sonnet+Gemini独立猜想，整合下一轮待审；本轮越启动门已中断，仅CPU收口/独审；新前端须另批明确预算，不扩dataset/训练臂。
