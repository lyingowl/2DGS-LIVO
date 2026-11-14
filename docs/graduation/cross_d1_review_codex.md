# CROSS-D1 独立审查：失败可收口，物理门未闭合

审查者：Codex，替代本轮实际 `auth-required` 失败的 Gemini/Antigravity；不记为 Gemini 已审。范围为 `plan.md §8`、AUDIT-19 与当前 CROSS-D1 CPU 产物，不重审 TB-1/R0。候选以 Coder 08:29 UTC 收尾版本为准。

**裁定：REQUEST CHANGES；前端启动停止门 FAIL，训练/本方法NVS/TLS/FPS均未完成。** 部分失败有足够材料接受独审，不必等完整GPU结果。资产身份、官方面板的限定重采样统计和CPU预处理可留存；当前证据既不能证明本方法跨数据集效果，也不能证明源图与官方图几何不一致。返修应纠正结论、指标与账本，不继续ROS/GPU。

## P1：相机交叉核验的PSNR量纲错误，几何否定结论应撤回

`offline_fixtures.py:38–40,45–62`对0–255图像差直接使用峰值1的PSNR公式，漏掉 `20 log10(255)=48.13080361 dB`。用现存MSE等价修正：sensor.yaml路线 **18.39858950 dB**，官方FAST-LIVO标定路线 **18.57777547 dB**，1px循环平移参考 **25.93522780 dB**，不是报告`:59`的−29.73/−22.20。MAE=22.82996是0–255强度单位，数值可保留；原负数不能称正确PSNR。

修正量纲后，也不能从这两个光度差值推出“不是1–2px误差”或“已证不能得到同一射线域”（报告`:59–61,161,181`、status相应字段）。已实际查看两张产物：交叉图左右存在明显色偏，但建筑轮廓大体对齐，未提供特征对应/边缘重投影残差支持“中心/尺度明显不同”。检查图左右RGB均值分别约[75.12,89.17,62.83]与[95.77,93.32,102.97]，足以说明光度干扰不能忽略，不足以确认具体是哪路做了白平衡/曝光处理。`np.roll`还把一列绕回另一边，不是严格无边界污染的平移误差上限。相机几何与颜色处理均应写 **尚未验证**，不反向宣称已等价。

最小返修为统一该函数的输入范围与峰值、保留原记录并加勘误；用已存在的一对图作CPU数值核验即可，加“0与255恒图应0dB、1灰度级恒差应48.1308dB”的定点例，不需重跑大评测。结论恢复为“光度/去畸变/像素坐标链未闭合”；不能靠测试集调K、拟颜色或挑分数确认模型。

## P1：测试隔离目前只是名单，尚未进入真实输入链

`identity.py:109–114`保存all-camera测试路径，`test_cpu.py:160–171`只确认官方元数据中的成员关系；没有执行bootstrap、颜色初始化、训练或回放排除。实际 `adapter/virtual_camera_node.py:24–30,45–77`仅按到达计数stride=2抽帧、解码、向前端和虚拟RGB发布；既不加载identity_manifest，也不按源时间/相机身份拒绝test。`run_frontend.py:28–30,84–87`回放整条cam0通道，没有测试身份过滤。各相机同源采集身份的归并/时间容差规则也未实现。

因此可确认“已取得排除所需的静态名单”，不能写“测试身份不进入训练身份”已验收。由于实际没有可用odom/cloud、bootstrap或训练，当前没有本方法学习产物可判泄漏；这是 **隔离能力未实现/未验证**，不是已经发生训练泄漏的证据。继续任何可能产生可用彩色地图的前端或GPU前，必须落实all-camera同源身份过滤、bootstrap/颜色来源账与实际消费者的拒绝证据；仅测试Python集合不够。本审查不要求在已停止本轮实现/运行它。

## P1：真实相机/世界坐标门未完成，不能由14个fixture代替

输入实际为bag中 **debayered CompressedImage/JPEG**，并非此次需重新Bayer解码的RAW：`extract_one_frame.py:24–31`原样提取JPEG；adapter用OpenCV BGR解码并发布bgr8（`:49–64`），格式链本身合理。源图的颜色偏差不能据此归因为Bayer顺序错误。官方NVS图的去畸变、缩裁/光轴及颜色处理过程仍缺可追溯说明。

sensor.yaml的OPENCV_FISHEYE与选中frontend的EquidistantCamera是同类模型，但参数不是同一套：sensor的fx/fy≈698.169/698.515、k2≈−.002422；实际frontend相机文件为699.374/698.047、k2≈+.000622，其余畸变也不同。`prepare_frontend.py:142–155,172–224`直接保留frontend的官方fork相机参数，却用sensor.yaml生成训练虚拟图。不能把“都来自官方”当作这两条实际链已经互相核准。应保留两套来源，查清对应的标定版本与实际去畸变过程；现有证据未定位导致零状态的物理根因。

`projection.py:24,109–121`用整数索引+0.5生成射线，同时cx=159.5/cy=119.5；`sample_bilinear:158–175`及OpenCV remap则按数组索引坐标采样。数学正反函数用同一约定会自洽，但未与最终renderer的像素中心约定相验，不能据roundtrip把整个相机合同标完成。76800全落图内仅支持当前假设模型下无越界，不证明真实对应射线、颜色或姿态正确。

GL→CV翻轴与Sim(3)函数只经合成fixture；未得到真实训练共同身份的COLMAP→米制参考转换、frontend世界→TLS固定scale1变换，也无真实base/IMU/camera正深度链验收。官方明确 `gt-tum` 为TLS世界中的 **base frame**，sensor.yaml另给 `T_base_lidar`，不能当IMU位姿直接使用；后续须由该链接相机、仅训练侧参考拟必要转换，不缩放Gaussian地图、不用test拟合。原始COLMAP transforms与Nerfstudio配置的自动居中/缩放也应区分。[官方GT定义](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth)、[官方标定](https://raw.githubusercontent.com/ori-drs/oxford_spires_dataset/main/configs/sensor.yaml)。

`calibration_contract.json`与整轮 `input_manifest.json/protocol.json`当前未生成，只有D1-0协议、分项文件及各attempt commands。失败收口应明确缺失/未完成，不事后伪造为执行前冻结；报告`:160,176`的“done/已冻结”缩窄为对应静态映射/名单及当前参数记录。

## P1：停止门实际超2次，零状态根因还没有被证实

五个attempt/diagnostic的status与报告`:98–102`墙钟一致：28.448、178.564、54.449、52.453、52.479 s，合计 **366.393 s**；每次CLI的play_rc=0不代表LIO成功。派生文件或空或仅RGB，均无odom/cloud/state；没有一次成功的140s有状态臂。按本轮 **最多3次零状态启动** 的门，第4、5次越界，故是 **超2次**。报告`:107`“多出4次”把一个成功臂额度与启动失败额度混算，应纠正；diagnostic标签不得豁免，时间和小于210s也不抵次数。构建4次须与这5次启动分列，前三构建原日志被覆盖只能保留失败原因未独证的强度。

`roslaunch.log`的CDBG只记录 `pcl::fromROSMsg` 后pl_orig输入点数61802（实际 `preprocess.cpp:566–570`），不是pl_surf过滤后输出，更不是sync切片或去畸变后点数。离线过滤60389只能说明 **该单条scan在列明规则下预计非空**，不能排除运行中其它scan、切片、时间/缓存路径为空。`IMU_Processing.cpp:538–565`确有初始化早退；但日志又有IMU Initials成功输出，`UndistortPcl:472`也可因待处理点为空返回。报告`:116`把后续空feats唯一归因于初始化/空IMU过强。

此外Reset在 `IMU_init`首次分支内本来就执行（`:110–117`），并邻接初始化日志；不能凭显示顺序叫“初始化后又重置”故障。现有证据可定位“尚未观察到成功LIO发布，若干调用在空点门返回”，不足以定位长期停滞发生于WAIT、切片、IMU、图像积压中的哪一条。将三条解释保留为待调研假设；若未来另获预算，先有区分这些路径的源码/协议证据，再考虑前端运行，本审查不指定猜测性参数修补或批准第6次。

各次commands在spawn前写入（`run_frontend.py:77–96`），可支持尝试命令账；源码/配置仍在同一副本间被修改，未保留每次不可变patch/配置快照。例如现preprocess的CDBG修改mtime为08:13:48，晚于前几次启动。不能凭当前树追认所有attempt同一实现或完整预冻结。报告应分列已有命令冻结与缺失的每次源码身份、CPU门先后证据；不得补做“过去已冻结”。status.subprocesses是过期命令文本，不等于当前活进程；主Planner提供的实际无残留核查与该字段分开记录。

## P2：官方身份/面板和baseline可窄引用，不能解释成“cam0更容易”

发布的Splatfacto配置确为5000步，in使用fraction=.9、out使用filename；`identity.py:52–79,95–116`的排序后确定性划分符合版本化实现，全相机69/312、cam0 23/105并非fixed40。[Nerfstudio v1.1.4划分源码](https://raw.githubusercontent.com/nerfstudio-project/nerfstudio/v1.1.4/nerfstudio/data/utils/dataparsers_utils.py)。保留 `identity_panel_verification.json` 的23/23与105/105左半GT解码近似匹配证据；阈值mean<3/p99≤8是容忍JPEG解码差的身份交叉检查，不是字节相等或相机标定证明。图像实看支持quad/lawn不同观察位置、同一建筑群，不宜写成独立采集/完全不重叠场景。

`baseline_same_ray.py:36–45`的PSNR峰值255处理正确，不能与坏掉的offline_fixtures.psnr混同。本审查从保留逐图行重算均值：in全图21.1116294/.6938750，虚拟20.3151924/.6142234；out全图20.6510972/.6836321，虚拟20.5125092/.5909620，分母23/105。虚拟PSNR差−.19731686 dB与发表全相机差+.54399109 dB的算术成立。SSIM是本地utils.loss_utils实现、保存PNG量化后的度量；LPIPS未算，不能视为原生官方三指标完整复现。

cam0子集比发表全相机PSNR高+.6461/+.7295只说明这些保存面板在当前实现下的聚合值不同；子集/实现/量化差异没有被分解，不能证明“cam0更容易”，更不能用这个差来证明面板拆分正确。面板身份应由左GT匹配独立支持。`baseline_same_ray.py:7–8,87–90`的“reproduce/proves”和full_res_reproduction_error命名也应降为“cam0 subset versus published aggregate”，不是复现误差。

−.197 dB只说明两集合的重采样面板平均 **PSNR**关系；out的SSIM .59096低于in .61422，不可泛称“out更好”。这些是 **官方保存GT/预测面板按指定虚拟映射重采样** 的参照，不是本方法同协议基线、不是重新按虚拟相机渲染，更不表明两路源图物理相机合同已经通过。H_N尚未检验。

## P2：TLS、背景APE、资源和状态应按实际产物命名

TLS为独立实物参考，官方说明包含厘米分发点云及测量/配准误差，并非无误差的“毫米级真值”。当前预处理JSON记录64,603,395→bbox52,735,729→ROI45,078,431→voxel28,718,341，80.27s；本审查仅核源码/计数记录，未重读全TLS。`tls_prepare.py:41–68`按训练时段GT base位置25m邻域裁剪，与预测无关，符合独立参考方向；所谓2335点/m²是 **点数/XY包围矩形面积**，不是曲面面积密度或覆盖率。公共ROI尺度与训练相机实际可见覆盖尚未由重建核验。只能说TLS预处理已做；无深度/表面，accuracy/completeness/F1/Chamfer未测，不能填0或关闭A4。

M3DGR APE保留为本轮evo现有轨迹CPU背景产物：2787配对、RMSE .145689875 m、scale1/默认.01s，原异原点限制保留。未重开R0或重新估计；“差异完全只有容差”宜收窄为两个匹配/实现协议不同、数值接近，未逐配对独核全部差异。JSON内两个新输入SHA是额外普通内容hash，不是本次独审要求，本审查未计算或复算；可登记额外动作，不将其当新增科学证明。

12.01GiB新增和8.23GiB空闲可称收尾盘点，不是持续观测的全过程磁盘峰值；protocol_d1_0.json仍称官方结果1440×1080，而实际面板2000×534、每半1000×534，应加版本化勘误，不覆盖旧记录来追认。无CUDA命令/本方法checkpoint，维持本方法NVS/TLS/FPS notrun；14tests为数学/静态元数据fixture，不能升级为真实坐标、test输入隔离或前端接入成功。报告`:170`应在收审后更新为实际Codex替代独审，不能以“没有完整结果可审”取消失败审核。

## 返修边界与可用交付

Coder最小返修：纠正相机PSNR及其结论、区分光度/几何待证，隔离标NOT_IMPLEMENTED/UNVERIFIED，停止门超2次，缩窄No point根因，分清每次命令与源码冻结，改cam0易度/全面更好/复现误差及密度/盘点/旧分辨率等口径，并把当前独审接入台账。仅PSNR量纲需要小CPU例；复用128面板、14tests与既有数值记录，不重跑大TLS、不下载、不运行ROS/GPU、不改门补证。

可引用的窄结论是：官方Keble-04资产及cam0 23/105身份/面板交叉核验已取得；保存面板的指定映射重采样统计如上；TLS参考预处理已做；五次前端均无有效LIO发布且超过停止门；因此本方法学习、NVS、TLS表面和FPS仍未完成。继续前端前尚需可区分零状态路径的物理调查；继续GPU前另需真实坐标/相机/颜色链及执行级test隔离。预算和后续授权归Planner/用户，本审查不替其立下一轮。

定点CPU算术与检查图均值记录：`docs/graduation/cross_d1_review_evidence/cpu_checks.json`。未重跑候选main、14tests或全图评分（测试setUpClass会重写identity_manifest），未启动任何进程型实验或计算普通内容hash；实际查看交叉图与9图contactsheet。上述缺口允许失败报告受限收口，不构成本轮科学验收PASS。

## 定点关闭：文书/数值修复已接受，科学缺口及停止门FAIL保留

消费原Coder同一CPU返修轮及08:42:06 UTC漏项补齐后，本审查列出的文书/派生字段/PSNR函数返修 **已关闭，无剩余返修项**。原审查的REQUEST CHANGES为历史裁定；当前允许按失败、部分产物受限收口，不把它改为科学PASS。

已核主报告、status、返修响应与勘误：五次零状态启动、允许三次、超两次和366.393 s总账明确；仅命令有spawn前记录，每次源码冻结不全、前三构建日志缺失保留。No point只解释为空门观测与待调查路径，Reset未再当异常根因。隔离标NOT_IMPLEMENTED/UNVERIFIED；相机/颜色/像素中心/真实坐标链未证、机器合同文件缺失及本方法各项notrun均未被改成完成。

PSNR函数现显式peak=255，原错误offline_fixtures.json保留，新增勘误给18.39858950/18.57777547/25.93522780 dB。独审仅执行黑白恒差、1灰度恒差、相同输入三个小例，结果0 dB、48.1308036086791 dB、正无穷，全部通过，记录在 `docs/graduation/cross_d1_review_evidence/psnr_targeted_closure.json`。后续仅静态核补漏，未重复该有效测试；errata生成器现把正无穷序列化为字符串`+inf`并以allow_nan=False写盘，实际JSON无非标准Infinity。

报告§9的“已证不一致”残句已撤回；offline_fixtures顶部说明已明确光度比较不验证/否定同光轴。baseline生成器本身已改为v2、生成新命名/兼容deprecated字段和说明，并改docstring/打印，不再依赖事后手改JSON；现存cam0子集统计、逐图数据与此前独审依据继续复用。PSNR/SSIM分别解释、LPIPS未测，TLS密度定义、磁盘收尾盘点、旧分辨率勘误与背景APE差异限制亦已落实。未重跑128面板、14-fixture、大TLS、ROS/GPU或普通内容hash。

**继续责任不因关闭而消失**：启动停止门FAIL不可擦除；零状态物理根因、真实相机/颜色/坐标链和执行级test隔离仍待解决，每次历史源码冻结缺证不能补写为已证；无checkpoint、本方法NVS/TLS表面/FPS未测，H_N未检验、A4未关闭。Planner可据这些范围登记本轮失败收口；任何继续前端/GPU均需独立授权与相应科学前置证据，本次审核没有授权新实验或下一轮。
