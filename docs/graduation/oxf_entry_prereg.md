# OXF-ENTRY prereg — 原Oxford科学实验延续

登记：2026-11-16 UTC；状态`running`（仅CPU接口修复，O-2 CUDA消耗0）。用户已批准继续原实验，本卡不是新方向或新增臂；它在未消耗O-2前登记，**不追称global8派生启动前已有本文件**。[现行计划](../../plan.md#oxf-entry)、[DEC-007](../../research/decisions.md#dec-007-oxf-entry延续与预算操作口径)、[dossier](../../research/experiments/closed/OXF-ENTRY/meta.md)为执行入口。

## Step card：问题、预期与可验证完成条件

| Goal / step | 问题与方法 | 预期 / 判据与分母 |
|---|---|---|
| G6 / O-0、O-1、R3 | global8原输入能否经同一A6在线provider/LatestK4/history被有界、无未来可见地消费？仅必要数据薄层/五项接口修复，复用未变CPU证据。 | 真消息/参数/源时间/UID/坐标及test隔离闭合；实际provider/队列/水位/READY CPU证据通过，五项缺陷逐项有实际执行链回归。文件/参数名存在不算通过。 |
| G7 / O-2 NVS、FPS | TB1-static seed1在Oxford官方cam0双留出集合的质量/资源读数如何？唯一训练＋唯一评测，不扫参。 | 完整in23/out105共128 UID，逐图PSNR/SSIM/LPIPS与有效像素/覆盖、分集合汇总和渲染计时可复核；已定义几何/隔离有效。真实缺测记`not_measured`，不能充通过。 |
| G5 / O-2 TLS | expected-depth表面相对独立TLS是否准确？同一评测导出，CPU反投影/公共ROI比较。 | 深度表面而非Gaussian中心；scale1独立训练参考链、ROI/采样分母有效，双向距离和F1@5/10cm实际结果及独审。缺链则受影响项未测，不用NVS替代。 |

H_N沿原合同：若获得同协议Splatfacto参照，比较PSNR_in−PSNR_out跌幅及绝对out PSNR/SSIM/LPIPS，防两边都差但跌幅小。已有官方保存面板/原尺寸数字只能作context；无同协议参照不宣布领先。单seed只是接入/方向证据，不能声称SOTA、稳定多seed或动态泛化。本卡不替G4/G9既有规则，也不将G10≈22dB/约5数据集的metric/TBD擅定为已通过标准。

## 输入、源码与因果边界

输入为Oxford Spires `2024-03-12-keble-college-04`，唯一已完成派生`output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8`（下称RUN）。源进度140.098s，**最终inventory2582KF+1461cloud=4043**；旧status2581KF仅结束前snapshot，原件均保留。不新ROS/frontend/bagplay、无global9，不补录缺字段。

以A6 Q_clean冻结核心的新实验副本为TB1；绝不改`output/stage_sota/gs_a6/source/repo`。Oxford只移植必要profile、预处理/标定/topics/source元数据。保留S1、0.7Hz准入、window32/history32 p=.3、SH上升、原online CameraProvider/PointCloudProvider、LatestK4及有界队列；seed1，sourcefilter OFF、dynamic ROI OFF。实际参数和命令快照按[TB1计划](../../plan.md#2-tb-1固定论文参照)和原已核命令，不混入root长期用户版其它差异。

原记录只读＋轻量overlay/索引；按已批准记录`recv_ts`的**回调/处理壁钟**1×逐项释放，不预读未来相机/云、不绕到A6 offline provider。image源时间取真实header/UID；cloud取actualreference_ns；publication独立记录。cloud严格入口mono未保存、两流采样位置混合，严格到达序未知：不伪造入口mono、不声称逐包复现或前后端并发实时性。记录处理wall span162.702s/source span140.348s，预算内不足source140就partial，不先压缩或要求完整可达。

官方in/out**均heldout**，按真实manifest身份而非集合名判断；test不入bootstrap/颜色/训练/history。拒test/unknown彩云整条并计舍弃点数。bridge已virtual320，pose=T_cw、world点不再施T_wl、replay不再warp；旧M3DGR默认/允许条件不变。独立GT/COLMAP pose仅离线参考，不喂online，不在test拟K/色彩/gauge。

## 五项CPU修复与实际执行条件

依[Architect landing](../arch/oxf_entry_landing.md)及[定点复核](../arch/oxford_causal_replay_conformance.md)：guard硬超时、误切CHW RGB、Sim3旋转含scale、评测未virtual320、日志父目录五项当前**待修/待CPU复验**，不因登记而通过。

测试必须贯通实际入口：延迟/缺READY和进程组收尾；renderer合同的完整(3,H,W)至指标；非单位scale的相机SO(3)/中心/方向；官方processed K→virtual320/有效域/同尺寸；不存在日志目录的入口。复用已有READY/R3、队列、九射线/source CPU证据，不额外GPU smoke。架构落点不新增大平台，不向training()净增逻辑；必要例外由Architect记waiver。

## 训练、评测与预算硬边界

唯一训练目标source140s，READY+160工作截止与**launch单调起点+170s绝对hard**取更早。launch至整个子进程组结束≤170s，包含CUDA初始化、等待READY与收尾grace，不能另加210startup、READY+170或deadline后宽限。独立eval从launch至进程结束≤180s；最多2触CUDA阶段、累计≤350s。分别记录launch/真实READY/工作截止/停止/退出/实际source水位，READY marker不能陈旧。

任一阶段触CUDA后失败/partial不自动重跑；不足source140不压缩、延期、补跑或用未来帧补齐，训练产物有效性据实际水位判定。本轮不增加臂、不改算法超参数。原CPU准备目标06:51:55→07:36:55 UTC已超，未重置；模型限额中断/返修分列，当前继续既有修复不回填为按时。新增≤14GiB/free≥4GiB，保留512MiB科学预留；MemAvailable<1GiB只停本次私有组。任何工具/外部写拒绝按真实权限处理，不动他人进程/旧资产。

## G7：统一virtual320 NVS及FPS

训练与NVS评测均320×240，K=(160,160,159.5,119.5)，按实际bridge整数像素中心/699系map与processed每帧PINHOLE K核同一射线和有效域，九解析射线≤.5px，不套旧+0.5约定。完整128 UID分别列in23/out105，逐图RGB指标与有效像素分母、缺失/无效覆盖和宏平均留存；不得只报成功子集。官方processed色彩生产链未知，光度域限制单列，不用test校色。

唯一独立评测内5帧warmup不评分/计时，然后128张各一次评分/计时；CUDA event render-only与同步host wall分别报，D2H、指标、写图/深度导出另列，记录相机域/分辨率/N/SH/设备/显存及逐帧计时。render FPS、optimizer events/s、回放服务/全流程并发速度分列，不互换。

实际admitted参考训练后从日志取得，不以录制或dryrun帧冒充；训练前核可匹配train-eligible参考和隔离即可，不要求尚未产生的实际admitted/checkpoint。独立eval前只用真实训练侧参考拟NVS gauge/online映射，Sim3仅尺度化相机中心、旋转保持SO(3)；独立COLMAP gauge作cross-check。无效坐标链则受影响项未完成，不重训练。

## G5：独立TLS深度表面

沿[原合同](../../research/archive/plan_history/plan_history_cross_d1_cpu_close_20261112.md)从实际admitted训练相机（≤128、按时间留存）在同一eval导出expected depth/alpha/fullK/T_wc，计入180s；CPU表面反投影/统计≤1h。不用Gaussian中心代替表面。工程初值alpha≥.5、depth[.3,60]m、stride2、两云voxel .02m；基于训练参考预冻公共ROI（优先官方，现25m轨迹ROI需核实际时间/坐标），不按预测好坏选区。

online world→TLS仅训练侧独立GT刚体scale1，保存匹配数/残差/退化/方向。真实训练后按原参考窗1710256665.0288537–1710256804.9772332核覆盖。报告裁外/无覆盖/无效及采样前后点数，accuracy=recon→TLS均距、completeness反向、Chamfer为两均距/2（m非平方），P/R/F1@.05/.10m。空重建F1=0，不误报优秀precision。官方ICP若另要求只按原协议分列，不伪装绝对几何；光度缺口不阻断独立有效TLS。

## 产物、审查与停止

RUN原件、`governance/`命令/版本/输入manifest/双阶段ledger与guard日志、训练checkpoint/实际准入、`eval_o2/`逐图/NVS/FPS/depth和CPU geometry输出增量保存。Coder报告沿`docs/graduation/oxford_user_entry_run_report.md`；独立科学Reviewer尚未执行/未产生结论。审查限定输入/坐标/TLS、数值/计时、heldout因果隔离、预算/冻结/结论四项，不复审TB1已过部分、不改门。Architect round-close跑code_metrics并交checkpoint/flag lifecycle；真实缺测/错误/协议偏离保留，不升级为负质量结论或PASS。之后按既有闭环独立猜想与Planner取舍，不自动下一臂。

## 2026-11-17 UTC补充：主Planner误中断后唯一补偿

本节是用户新授权的日期化增补，**不修改上述2026-11-16原prereg，也不追认旧2CUDA/350s与触CUDA后不重跑合同已履行**。[DEC-008](../../research/decisions.md#dec-008-oxf-entry主planner误中断与一次补偿例外)记录用户原话：“允许一次补偿训练，累计上限430秒”。

主Planner据过时启动错误cancelled/exit143科学Code job `job_1794899616695_4sq61p`，误中断已运行训练；不是算法/guard失败或安全CPU边界。原两次pre-CUDA ROS_DISTRO/ROS_MASTER_URI source失败保留。真实CUDA账为旧interrupted train1/eval0/补偿0。guard started_wall1794900480.480843、READY1794900486.9862566、最后正常日志1794900556.33，约2145rawiter/40traincams不是optimizer_completed（需Coder复算）；约75.85s活动不是精确全组退出时长。MCP finished_at2026-11-17T07:29:15.727Z与最后模型日志约.6s不一致、guard停ready/缺最终exit；旧时长precision unknown明列，不编造结算。

先原owner CPU核残留/可用checkpoint、set-u与真实Noetic环境；当前未发现可评测checkpoint，但尚未确认不存在。**仅确认无可评测checkpoint后**允许新增一次≤170s补偿训练，加原尚未用唯一eval≤180s；总最多3触CUDA阶段＝旧partial＋补偿train＋eval，累计≤430s。eval同时受真实累计remaining限制，不默认把完整180重新加上。若旧checkpoint可评测，不新增补偿train。累计包括旧partial并据真实证据结算，未知精度如实报，不把约75.85s当精确退出值或把旧partial漏算为0。

seed1、source140目标、READY+160内部停优化/自然收尾、launch绝对hard170及数据/算法/评测全参数不变。新产物独立子attempt/目录；旧run model/log/ledgers原样保存，不覆盖。部分source不压缩/延期/补齐，无进一步自动重跑、无前端/global9。此时补偿尚未开始、没有训练在跑，NVS/FPS/TLS仍not_measured；授权和登记均不是测量结果。原私有ROS master可能残留，由原owner仅处理本RUN自有进程；不在文书环节启动或终止进程。
