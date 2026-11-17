# OXF-ENTRY合同结案归档（2026-11-17 UTC）

以下保留结案修改前的完整OXF-ENTRY合同/原anchor/DEC-008例外与当时状态，仅为归档目录重定位Markdown相对链接。最终裁定见[独立Codex点闭](../../../docs/graduation/oxf_entry_review_codex_close.md)；历史运行中/待点闭措辞不是当前状态。

---

<a id="oxf-entry"></a>

## [OXF-ENTRY] Oxford输入与原科学实验 — reported

**当前依赖**：global8原件保留；ATT=`attempts/20261117T_oxf_entry_compensation1`已交phase ledger/结果。报告all128 PSNR9.5082246/SSIM.2847086/LPIPS.6262178；render-only177.638event/175.361host FPS，非全流程。checkpoint004450/N423142、源137.698partial/87实际admitted导出，TypeError与hard终止非正常成功。guard169.93316556、wrapper粗171分列，eval13.237、TLS61s。旧76s上界不足、不能称累计260已证；按旧170保守界总353.170<430，精度/账本待独审返修。G7/G5为受限reported读数；初审待CPU账本/解释澄清，不升级正常训练PASS、22dB/SOTA/法向因果。

### OXF-ENTRY/O-0 必要适配与CPU确认（准备目标≤45min）

- **目标/输入**：外部用户`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch`及`config/{oxford_spires,camera_fisheye_oxford}.yaml`；root新`config/pinhole_oxford.yaml`、`ros_bridge.py/train_slam.py`和架构接口。launch含image_transport解压、use_sim_time默认false，遵循用户正常入口，不强制旧`--clock`。
- **方法/唯一改动**：以`output/stage_sota/gs_a6/source/repo`新实验副本为TB1核心，只移植用户dataset预处理/标定/topics/source元数据薄层，原冻结不动。root长期版缺A3/LatestK4/A6 flags，不能直接替TB1；保留冻结bridge的`pointcloud_queue`注入及LatestK4选择，保留原M3DGR无预处理调用、默认和pose允许条件。
- **时间/几何合同**：三个输出publication now不能当源。图传播实际VIO源header/UID，odom传播对应估计状态时刻，world cloud带扫描范围/参考时刻/实际采色UID，必要有界sidecar稳定ID绑定，publication另列。`T_ab`为b→a，T_wi与T_cl/T_il方向按架构闭合、world点不重复变换；实测QT64字段/秒与IMU单位，不只信配置数字。
- **相机/隔离**：用户640×480/fx320本身不判错；可直接remap到320×240或一致缩图与K，核像素中心/有效域、避免重复去畸变，CPU纸面投影与真实像素链一致。官方NVS processed相机域独立；test不拟K/颜色。保留真实sourceUID/采色来源，学习前最早消费入口拒test/unknown整cloud，记所弃点数/几何变化，核bootstrap/extend/cache/replay负例。
- **预期/验证/输出/停**：CPU核实际XML/YAML/pkg/include/namespace/binary来源、参数加载、真消息格式与单位、pose/投影、源时间和UID/test、A6参数解析及LatestK4真实注入；Architect复核仅适配差异。产物为Oxford新版本输入合同/topic表、配置/源码补丁/构建与命令快照及CPU记录。外部修改必须经实际`require_escalated`许可，未获准保持只读、不绕权限。45min不足交真实缺口，不扩诊断矩阵，不假写已适配。

### OXF-ENTRY/O-1 单次正常派生与同次桥接验收（已执行global8，非重跑许可）

- **目标/方法**：新用户授权的唯一正常前端派生，全球后续编号如实记8，source140s/wall≤210s，私有组、无RViz；按实际用户launch构建/运行。**同一次**前10–15源秒CPU bridge-only实际订阅RGB/odom/cloud，核source时刻/UID、编码、尺寸/K、world frame、转换/入队/真实消费与有界缓存；不建GaussianModel、不触CUDA，不另开smoke/多轮诊断回放。
- **预期/验收/停止**：三流数据与桥接合同闭合则不中断继续同次140s；失败立即留真实输入/错误/ledger，禁盲重试、无自动第9。主机MemAvailable<1GiB仅停本次私有组防OOM，非6GB GPU科学门；新增≤14GiB/free≥4GiB。记录正常派生input、record起点、实际T_valid及缺失前缀，完成水位T_valid−.5s，不假填140s。

### OXF-ENTRY/O-2 有效派生后原未消耗科学实验

- **本次接入决定**：原记录只读，以轻量overlay/事件索引按已录`recv_ts`回调/处理壁钟作有界因果释放，注入原online CameraProvider/PointCloudProvider、LatestK4及history，不用A6 offline分支；源时间独立取image header/cloud actualreference_ns，不用publication。cloud严格入口recvmono未保存、采样位置混合及次序限制报告，不称逐包复现或前后端并发速度。CPU实测实际消费/容量/水位/无未来，不以参数名替通过。仅本次新生成可再生的完整`replay_training`副本明确可移除，以留512MiB科学预留；不全量复制、不清旧/唯一资产。
- **条件/方法**：程序正常且数据契约闭合后，实际学习前补原真实消费隔离/9解析射线≤.5px/世界→TLS和COLMAP训练参考链，非前端专题前置。仅TB1-static seed1：sourcefilterOFF/dynamicROIoff，S1及其它优化/准入/SH/回放不变，不以GT/COLMAP pose喂online，不扫参、不新GPU臂。
- **原预算/输出/验收（历史；本次唯一例外见下）**：单seed1训练source140目标、READY+160工作截止与launch绝对hard170取更早，launch至进程组结束≤170s（含初始化/READY等待/收尾grace，不另加宽限）；1独立评测launch至结束≤180s，最多2CUDA阶段共≤350s。source不足140如实partial，不压缩/延期/补跑，触CUDA后失败不重跑。完整[官方cam0 in23/out105 NVS、TLS深度表面、FPS原合同](plan_history_cross_d1_cpu_close_20261112.md)不缩；Oxford新attempt/checkpoint/逐图指标/表面与资源计时/报告增量保存，标实际T_valid/颜色有效域。正常数据接入不抵科学质量通过，缺门交未完成；交一次独审与后续猜想，不自动扩数据/预算。


**2026-11-17 UTC唯一例外（授权历史；补偿现reported，不是再启动许可）**：用户“允许一次补偿训练，累计上限430秒”。仅CPU确认无可评测checkpoint才新增一次train≤170s＋原unused唯一eval≤180s，连旧partial累计≤430s/最多3触CUDA；eval受累计remaining约束，旧退出精度unknown不能编算。若旧ckpt可用不加补偿train。源140/READY160/绝对hard170、seed/算法/数据/评测不变，独立子attempt不覆盖旧model/log/ledger，无自动更多重跑/前端/global9；原350s/2阶段与不重跑门不被静默追认。[完整条款](../../../docs/graduation/oxf_entry_prereg.md#2026-11-17-utc补充主planner误中断后唯一补偿)。
