# OXF-ENTRY Planner整合与下一CPU包待审卡

定稿：2026-11-17 UTC。当前轮`closed_limited / accept_with_limits`，依据[Gemini初审](oxf_entry_review_gemini.md)与[独立Codex点闭](oxf_entry_review_codex_close.md)。以下两卡**尚待用户批准，未登记active/INDEX planned，未实施**；不是当前结案的隐含续跑许可。原full128、TLS、checkpoint、失败与DEC-008责任/补偿历史保留。

## 本轮接收的是受限测量，不是正常训练PASS

seed1、virtual320、raw训练图→official processed GT、源137.698/140s partial：NVS all/in/out PSNR9.508/12.495/8.854dB，render-only CUDA177.638FPS，TLS expected-depth表面F1@.10m=.358736。完整SSIM/LPIPS、128分母、87实际训练深度相机、ROI/过滤和其余几何值见[执行报告](oxford_user_entry_run_report.md#10-2026-11-17-o-2-execution-real-training-evaluation-and-tls-results)。有效completed补偿4435/raw4450、旧2139/raw2145；历史4435个participantNULL仍unknown/insufficient，新producer仅前向修复。checkpoint后TypeError、guard exit124不追认为正常退出。guard169.93316556s与wrapper171s分列；旧精确exit未知，累计严格保守353.170320234s<430，非精确260s总账。Planner误中断责任保留，CPU修复未新增成功GPU运行。

官方NVS bbox3.515×5.355×5.633是native gauge而非米；字段元数据已更正，空间覆盖仍未量化。时间out不推出全部空间未建图。G5/G7已有受限实测，G6适配可用但准入风险未修；G8 Oxford多seed未做，G13仍仅2独立来源、其余unknown。约22dB×约5数据集的精确口径仍TBD，不以新mask好分替代。无SOTA、normal因果或全流程FPS结论。

实际分工：Gemini完成初审、独立Codex因Go月额耗尽替代点闭；头脑风暴为主Planner＋[Sonnet](oxf_entry_hypotheses_sonnet.md)＋[隔离Codex备选](oxf_entry_hypotheses_codex.md)，Gemini猜想无终稿。Doc实际Codex替代，Architect Terra最终[checkpoint waiver](../arch/oxf_entry_landing.md)已消费：root training3109→3109，A6实验副本3951→3952仅既有flow注入；root flags241→241，guard辅助参数仍experimental。原A6冻结禁改。付费Code核心/小补齐均exit0，无运行任务。

## 主Planner独立猜想与两路取舍

先于读取两稿形成：M1 raw/processed域差存在，颜色与标定/重采样贡献未分，首选固定pred、同UID两GT的paired CPU诊断；M2近黑空洞/背景可能贡献大，但天空仅候选，NVS alpha未存，不能拿87训练cam alpha替代或精确合成白背景；M3全25m TLS参考与可观测域不一致可能压低recall，未来可GT几何＋固定train frustum独立诊断，不按预测好坏改ROI/F1，本包不优先。

采纳两稿的评测域取证方向，不为凑Codex9对下载或找近邻。Sonnet近黑SSE探索in约44%/out约71%、min-angle–PSNR Spearman约−.63未预注册；test-GT oracle/上半黑填白不作成果或下一修复，不引用+5dB为可达收益，不接受“绿色一致排除建图缺陷”。Codex所报out时间四分PSNR6.10/10.45/7.46/11.51及PSNR–LPIPS正相关.600，同样不能单凭时间/PSNR证明覆盖恢复。正式逐帧诊断须用户批准；预测支持mask不改主评分。

主Planner只读2582source KF：世界相机中心相邻step中位.061669/p99.132837/max.429115m，无>1m。Architect确认使用正确world中心；last-admitted参考在身份/pose/限频门后才更新。1710256791.027396→1710256792.7773767连续约1.75s移动2.20015m，超过2m后参考冻结，末段相对旧点累计14.72098m持续拒。自锁风险已定位，不是T_cw平移列错误/前端相邻大跳，画质贡献未测。末次gradient源6791.027与consumed源6803.077不同，in分层13/10与15/8不得混同。

<a id="oxf-cpu-package"></a>

## 待用户审批：OXF-GATE与OXF-DOMAIN独立CPU包

推荐优先修已定位的准入自锁，再做不改预测的域/覆盖取证；**两卡独立可执行、互不作为通过前置，一次审批、共用一次报告/独审**。整个包implementation＋verification观察上限45min；每卡单次定位/全trace或诊断≤20min，超时交已知缺口、不自动扩展。冻结当前测量版本及原A6只读，新副本/最小接口由获批后的Architect landing确定。无ROS/前端/CUDA/新下载，复用原bag、不全量复制；不重开法向/SH/reset/曝光扫参，未来GPU必须另批。

### 拟议OXF-GATE（G6，支撑G7）

**目标/输入。** 修参考状态意义而非调大阈值：输入global8固定2582KF源trace、实际消费cutoff137.6984055s及当前admission实现。先复现旧6791.027→6792.777的自锁和累计14.72日志，复现不符报差异，不调参数凑结果。

**唯一改动/预期。** Oxford显式opt-in分离source可信连续性参考与training-admitted参考，默认legacy/D01完全保持；maxjump2m、interval1.4285714286s、.1m/5°不变。来源/身份/finite/真实source异常门通过才推进source参考，即便后续rate/minmotion拒训练也推进；真异常不推进。training参考只在真实train-admit推进，不能无条件每帧更新掩盖坏跳。预期消除抽样造成的假jump，保留真实异常拒绝，不预言PSNR收益。

**验证/通过门。** CPU fixtures覆盖：平滑1.2m/s@20Hz＋1.75s训练gap（跨2m，旧假拒/新source连续可用）及真实2.20015m事件；孤立10m真异常不推进可信参考、下一正常可恢复；rate/minmotion仍按train参考；test/unknown身份不放行；legacy默认行为等价。固定真实trace/cutoff对照old/new逐帧拒因、source/admitted末次参考及数量。全部fixtures/legacy等价通过，真实平滑后缀不因冻结train参考持续拒、异常及隔离不变，才算该CPU修复work。

**产物/停止。** 拟`output/cross_dataset/oxford_spires/diagnostics/oxf_gate/`：CPU单测、逐帧trace/计数、有限反例、patch与Architect code-health。新landing须选功能域最小接口，不给巨型training加逻辑/轮次补丁；确需flag则标lifecycle、默认off。定位与全trace单次≤20min、包总≤45min。实际源丢帧或连续两source位移>2m仍可能停住，报边界，不提高阈值/自动重置。失败不改原冻结run、不启动GPU。

### 拟议OXF-DOMAIN（G7；不依赖GATE修改）

**目标/输入/唯一改动。** 分离当前9.508dB中raw/processed评测域、近黑proxy及训练视角支持的贡献。只新增只读CPU诊断与派生报告；原128 saved renders/per-frame/官方GT、87 actual gradient cams、global8 raw bag/精确sourceUID和实用virtual320 map为输入（699系rawK、integer OpenCV，不是旧sensor/+.5 map）。不改模型/位姿/ROI/原metrics，不拟test颜色或paintwhite。

**配对执行门。** 先查rawbag是否覆盖128精确sourceUID并本地解码/remap；禁近邻替图/新包，missing逐项报partial，不换主分母。按训练source排序固定首/中/末3实际UID，核rawvirtual与保存训练输入：uint8 maxdiff≤2、归一化meanabs≤.25/255；不符停配对归因、交图/差异，不改插值凑门。相同PNG对officialGT重算CPU PSNR/strictSSIM，PSNR与原浮点结果偏差≤.01dB为对应检查，量化重算不替成绩。三训练UID只钉raw预处理，不证明官方processed颜色生产链。

**方法/诊断判据。** 固定同一PNG分别对rawvirtual与processed GT，逐图paired PSNR/strictSSIM。ΔPSNR(raw−official)中位≥3dB且多数正支持重要评测域贡献，<1dB弱、1–3dB未决；不能归为纯颜色/唯一根因，SSIM方向相反报混合结果。LPIPS仅已有依赖/cache可CPU完成才列，无cache不下载且不阻主诊断。输出全128/in23/out105；缺raw保留原128，另报配对n/缺因，不用partial覆盖原表。固定近黑maxRGB<8/255报面积及原fullSSE份额（76800像素/帧），proxy不当alpha/sky。

**独立视角关联。** 复用已审Sim3，在metric world对87gradient→128test求nearest distance、min angle、nearest相机angle，及是否存在**同一train j**满足d≤10m且theta≤30°，不拼接各自最小值。给连续Spearman/分母，固定角度15/30/60°、距离2/5/10m bins，不扫阈值/声称因果；明示消费cutoff的in15/8与末gradient的13/10。此表不使用NVS alpha替代或改变评分mask。

**产物/完成/停止。** 拟`output/cross_dataset/oxford_spires/diagnostics/oxf_domain/`：128身份覆盖/缺失表、raw-input检查、配对与视角逐帧表、固定显示范围联系图/结论。可追溯对应检查过且按预定阈值给支持/弱/未决、真实分母完整，才算诊断完成，非质量提升。单次CPU≤20min、输出≤100MiB、包总≤45min；超限partial，缺raw不阻GATE。色域/视角可混杂、近黑含真实暗物且无NVS alpha，不做白背景oracle、不加GPU补alpha、不由时间out推空间全未见。

## 共用交付与独审目的（均为拟议路径，不创建空产物）

获批后共用`docs/graduation/oxf_cpu_diagnostics_report.md`与`docs/graduation/oxf_cpu_diagnostics_review.md`。Reviewer优先独立Gemini，不可用如实替代；只审两卡新增patch/fixtures、真实trace/配对表和共用报告的可信性，核四点：状态参考意义/legacy等价、heldout与来源隔离、固定预测逐帧配对/分母、预算及结论与证据一致。不给定通过结论，不重审已封板法向等，不要求重跑GPU。用户未批则不派发、不登记新active或INDEX planned。
