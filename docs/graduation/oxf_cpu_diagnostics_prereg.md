# OXF-GATE + OXF-DOMAIN — approved CPU preregistration

2026-11-17 UTC，用户批准现有两卡；原参数、通过门和停止条件不变。两卡独立、GATE优先；共用一次报告和独立审查。实施前须 Architect landing。

包 implementation＋verification 观察上限45min；各卡单次≤20min；DOMAIN输出≤100MiB。无GPU/ROS/前端/新下载/新包，未来GPU另批；冻结A6只读。

### OXF-GATE（G6，支撑G7）

**目标/输入。** 修参考状态意义而非调大阈值：输入global8固定2582KF源trace、实际消费cutoff137.6984055s及当前admission实现。先复现旧6791.027→6792.777的自锁和累计14.72日志，复现不符报差异，不调参数凑结果。

**唯一改动/预期。** Oxford显式opt-in分离source可信连续性参考与training-admitted参考，默认legacy/D01完全保持；maxjump2m、interval1.4285714286s、.1m/5°不变。来源/身份/finite/真实source异常门通过才推进source参考，即便后续rate/minmotion拒训练也推进；真异常不推进。training参考只在真实train-admit推进，不能无条件每帧更新掩盖坏跳。预期消除抽样造成的假jump，保留真实异常拒绝，不预言PSNR收益。

**验证/通过门。** CPU fixtures覆盖：平滑1.2m/s@20Hz＋1.75s训练gap（跨2m，旧假拒/新source连续可用）及真实2.20015m事件；孤立10m真异常不推进可信参考、下一正常可恢复；rate/minmotion仍按train参考；test/unknown身份不放行；legacy默认行为等价。固定真实trace/cutoff对照old/new逐帧拒因、source/admitted末次参考及数量。全部fixtures/legacy等价通过，真实平滑后缀不因冻结train参考持续拒、异常及隔离不变，才算该CPU修复work。

**产物/停止。** 拟`output/cross_dataset/oxford_spires/diagnostics/oxf_gate/`：CPU单测、逐帧trace/计数、有限反例、patch与Architect code-health。新landing须选功能域最小接口，不给巨型training加逻辑/轮次补丁；确需flag则标lifecycle、默认off。定位与全trace单次≤20min、包总≤45min。实际源丢帧或连续两source位移>2m仍可能停住，报边界，不提高阈值/自动重置。失败不改原冻结run、不启动GPU。

### OXF-DOMAIN（G7；不依赖GATE修改）

**目标/输入/唯一改动。** 分离当前9.508dB中raw/processed评测域、近黑proxy及训练视角支持的贡献。只新增只读CPU诊断与派生报告；原128 saved renders/per-frame/官方GT、87 actual gradient cams、global8 raw bag/精确sourceUID和实用virtual320 map为输入（699系rawK、integer OpenCV，不是旧sensor/+.5 map）。不改模型/位姿/ROI/原metrics，不拟test颜色或paintwhite。

**配对执行门。** 先查rawbag是否覆盖128精确sourceUID并本地解码/remap；禁近邻替图/新包，missing逐项报partial，不换主分母。按训练source排序固定首/中/末3实际UID，核rawvirtual与保存训练输入：uint8 maxdiff≤2、归一化meanabs≤.25/255；不符停配对归因、交图/差异，不改插值凑门。相同PNG对officialGT重算CPU PSNR/strictSSIM，PSNR与原浮点结果偏差≤.01dB为对应检查，量化重算不替成绩。三训练UID只钉raw预处理，不证明官方processed颜色生产链。

**方法/诊断判据。** 固定同一PNG分别对rawvirtual与processed GT，逐图paired PSNR/strictSSIM。ΔPSNR(raw−official)中位≥3dB且多数正支持重要评测域贡献，<1dB弱、1–3dB未决；不能归为纯颜色/唯一根因，SSIM方向相反报混合结果。LPIPS仅已有依赖/cache可CPU完成才列，无cache不下载且不阻主诊断。输出全128/in23/out105；缺raw保留原128，另报配对n/缺因，不用partial覆盖原表。固定近黑maxRGB<8/255报面积及原fullSSE份额（76800像素/帧），proxy不当alpha/sky。

**独立视角关联。** 复用已审Sim3，在metric world对87gradient→128test求nearest distance、min angle、nearest相机angle，及是否存在**同一train j**满足d≤10m且theta≤30°，不拼接各自最小值。给连续Spearman/分母，固定角度15/30/60°、距离2/5/10m bins，不扫阈值/声称因果；明示消费cutoff的in15/8与末gradient的13/10。此表不使用NVS alpha替代或改变评分mask。

**产物/完成/停止。** 拟`output/cross_dataset/oxford_spires/diagnostics/oxf_domain/`：128身份覆盖/缺失表、raw-input检查、配对与视角逐帧表、固定显示范围联系图/结论。可追溯对应检查过且按预定阈值给支持/弱/未决、真实分母完整，才算诊断完成，非质量提升。单次CPU≤20min、输出≤100MiB、包总≤45min；超限partial，缺raw不阻GATE。色域/视角可混杂、近黑含真实暗物且无NVS alpha，不做白背景oracle、不加GPU补alpha、不由时间out推空间全未见。

## Roles and delivery

Planner：主会话；Architect：Codex GPT 6.1 Terra `/root/oxf_cpu_architect`（准备中）；Coder与独立Reviewer尚未派发。Doc：Codex `/root/oxf_cpu_docs`，替代AGY MCP job `job_1794923886267_vghjcs`（启动参数解析exit2，未修改）。Reviewer优先独立Gemini，不可用时如实记录替代。

共用报告拟 `docs/graduation/oxf_cpu_diagnostics_report.md`，独审拟 `docs/graduation/oxf_cpu_diagnostics_review.md`；审核状态参考/legacy等价、heldout隔离、固定预测配对分母、预算与结论证据。轮末Architect checkpoint和文档链接检查由执行owner完成。
