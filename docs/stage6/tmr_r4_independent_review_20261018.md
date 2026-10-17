# R4 测量工具与A2补交独立复审（2026-10-18）

结论：**R4工具和新增sidecar协议的A2证据可限定保留，预审R4F1/F2/F3三项P1已关闭；新发现R4F4“零参数变化仍记有效完成”的P1待修，R4整体准备度仍partial。** 不进入R5/pilot，不判质量、实时性、完整资源有界或阶段通过。R1默认资源、R3真实来源和完整支持域的既有不足保持。

本报告审查原R4最终8文件增量，SHA256为 `a2faea009e103f753881e64fee8ac46eec4945b7999c80a15e70ee3b67a89e83`。读取plan R4/服务契约、当期报告、manifest/checks、受控流与A2必要证据；只新增本报告和 `output/s6/tmr_r4_review/`。未改生产/计划/旧报告或Coder产物，未运行GPU、训练、live或候选实验，未委派。R4F4后续另交delta复验，不倒写本报告的原交付结论。

## R4F1/F2/F3独立复验

预审曾独立复现删除全部selected并连续重编号仍通过、publish自报epoch加100000仍有效，以及tap淘汰被当作已知ATS去向。预审源码和结果冻结在 `preliminary_tmr_flow.py`、`preliminary_context.json`、`preliminary_checks.json`，未被修后结果覆盖。

R4F1当前完成事件有实际参与occurrence列表和各自先行selection父ID，审计核同身份、父事件类型与事件/单调时序。删除selected再连续重编号的独立反例现在invalid、realtime_pass=false。多参与身份测试核每个身份父join，缺一父即invalid；当前生产训练一步只有一个相机，未将schema支持写成已运行混合batch负载。R4F1关闭。

R4F2当前forward前在公共模型锁内写独立state_captured，RGB完成GPU→CPU后写preview_render_completed，publish返回再记录引用父ID。审计核对独立父行、capture ID、epoch/seq、捕获/渲染/发布时序与捕获时最新完成状态；允许非optimizer地图写入推进epoch。独立publish epoch+100000反例现在有效预览0、realtime_pass=false；删除capture/render、重复capture或篡改capture也被控制回归拒绝，不再只信publish自报值。R4F2关闭。这验证记录之间的一致性，不能检测攻击者把所有独立记录与计数一起无痕重写。

R4F3当前tap缓存淘汰/对象ID复用为sync_observation_lost，ATS去向保持unknown/in_flight。独立source齐全、仅tap观察丢失的输入现在integrity=partial、realtime_pass=null；未把19/19接受集数字当作同步覆盖完成。65张相同header在真实bridge方法仍产生不同occurrence，晚到配对缺receive tap也保留不足。ATS本身没有提供timeout回调，本轮不能证明实际同步超时/丢弃数量；缺source账本也继续unknown。R4F3关闭。

## 新P1：R4F4零参数变化被记成有效optimizer完成

定位 `train_slam.py` 的 `_r4_effective` 计算与 `utils/tmr_flow.py::FlowLedger.gpu_completed()`。前者仅看梯度有限且非零，后者在CUDA event同步后以该布尔值推进rgb_update_seq/写optimizer_completed，未与本次参数实际变化结果join。R3已有optimizer前后内容摘要，能识别零变化，但R4没有使用其结果。

独立最小CPU反例真实调用GaussianModel、真实Adam与生产optimizer_step：所有参数组lr=0，梯度有限且非零，六类参数前后逐元素完全一致，R3 map_epoch保持0→0。按生产表达式 `_r4_effective=true`；随后调用真实gpu_completed，只有CUDA Event/current_stream替换为明确CPU顺序fixture，记录顺序为record→synchronize，结果仍 **`stage=optimizer_completed，rgb_update_seq=1`**。证据 `zero_update_observer_result.json`，脚本 `zero_update_recheck.py`。未执行GPU或训练，也没有把不完整孤立ledger称为服务通过。

该反例说明“有限非零梯度”不等于“真实参数更新”，影响首次有效更新延迟、完成覆盖和新状态预览计数，违反冻结服务契约。lr=0为可达配置；更小于float精度的更新也需要相同语义。当前没有真实服务通过结论，不倒推旧日志已发生此问题，但工具局部完整验收应先修。

最小修法：R3 optimizer_step暴露本次changed结果和唯一step/token，R4完成观察器核本次token、selection参与身份及finite/effective条件；只有本次真实changed才credit，零变化明确skip、不推进seq。不能只取“最近一次changed”或任意map_epoch差，因为前一step和点云/拓扑变更都可能污染归因。补lr0、float舍入零变、正常变化、changed→unchanged及旧token/错父事件反例，仍可CPU完成，不必重GPU或训练。本项已交Planner/Coder独立局部返工，本原R4报告不先行标关闭。

## 服务分母、时钟、守恒与删除检测边界

独立执行最终R4脚本17/17通过，包含1秒含边界、未完成、最后1秒右删失、空集、140秒截断、零频率段、linear p10、缺上游、异时钟、资源失败优先、输入丢弃/接受保护等。成熟分母取窗内接受train且receive≤end−1秒，未选/skip/未完成不从该分母删除；test和策略拒绝另列。窗口ready+5至ready+150，measurement_stop与事后run_end分开；源/ROS/bag列只作metadata，延迟用host monotonic。29段零频率保留，测试构造频率0/5…28/5的linear p10=0.56Hz，符合线性分位数口径。

真实bridge/Provider控制方法覆盖full、flush两帧、train/test接受、低运动拒绝，以及cloud采样与loss-gate。局部父分支/终态检查残差0可保留为观察范围的消息账本结果；没有bag源账本/真实ATS去向时不能升级为全输入守恒，不能从丢弃比例推空间覆盖。GPU observer CPU替身只验证同步先于credit顺序；R4F4说明其“有效”语义还需收口，17项未覆盖零参数更新。

独立删除单个completion并重建其他父ID的反例，成熟分母仍20、及时19，**19/20=95%本来就满足阈值，不应改阈值**。存留capture对原完成seq的引用与latest完成状态矛盾，使有效预览只余4张、整体false。若没有任何独立计数/父引用证明那次完成曾发生，它只能表现为未完成，不能声称任意删除都可被识别。本工具首尾计数由同份事件派生，并非独立防篡改源；必须将检测范围限定为序号缺口、父join及保留证据矛盾。未记录来源与一致重写的数据不具备可恢复性。

生产ready在首云/首相机和训练初始化之后，尚无外部发布器在ready前等待的握手，报告已明确不足。当前工具拒绝eager replay/lockfree-dedup组合，不将不支持路径假装接齐；OFF门控及R3b受影响回归已有Coder13/13证据，本轮未重复无关回归。SQLite逐事件commit/结束时分析、同步和摘要成本尚无OFF/ON真实负载验证，不能称≤5%。

## A2：新增显式sidecar协议可保留

本轮没有重跑GPU，独立CPU审核Coder已执行的真实PLY/checkpoint往返证据。两模型均来自同T-M1 run、iteration5000、291094点；sidecar明确active/max SH=3、背景、renderer/scaling/screenspace，且记编译扩展、模型/config/replay/逐NPZ hash。CPU预检六类原始渲染参数完全相等，GPU只读重建无optimizer；本轮读取源码确认不是从checkpoint复制模型来冒充PLY加载。

独立逐行复算488张表：MD5与sidecar相机集合严格一致，每张n_elements=230400，SSE/n=MSE、R0 PSNR公式误差0，逐帧两端RGB最大差和PSNR差全部0，满足<1e-4dB。427 train_history+61test明确；raw汇总train=0是literal标签派生计数错误，原raw/逐帧表未改，更正summary单列427。checkpoint/PLY/config/renderer/metric/488NPZ hash与sidecar、raw结果hash均独立吻合，见 `a2_independent_checks.json`。

裁定为新增 `tmr-r4-ply-render-sidecar-v1` 证据通过；PLY本体缺的配置由对应checkpoint/config显式补足，不追认原历史“自含PLY往返”判据。GPU数字由Coder执行、本轮只独立审计文件与公式，不冒称再次重渲染。资源751/6144MiB为110个50ms请求采样的观测下界；CUDA allocated峰256421888、reserved278921216、RSS观测峰805785600均属只读双模型负载，无训练/前端/ROS，不能证实6GB生产可行或服务通过。

## 交付核对与最小后续清单

在R4F4后续delta开始前独立核对原8文件patch及最终manifest：patch hash正确，8文件当前hash和309项列明artifact hash全部匹配，结果 `final_hash_checks.json`。Coder语法/whitespace/保存dirty基线的实际应用检查已读；不是将全工作树diff归因。原GPU失败/派生统计更正和早期fixture错误按commands/原始目录保留。

本轮独立命令为 `scripts/test_tmr_r4.py --out output/s6/tmr_r4_review/final_checks`（17/17），纯CPU `recheck_after_fixes.py`（原三项及删除边界）和 `a2_recheck.py`（488行/hash/公式），以及零更新反例。后者首次被既有network_gui导入socket的沙箱限制拒绝，获批后CPU重跑成功；没有新增GPU请求。预审与修后结果分开，synthetic baseline可输出realtime_pass=true，但 **measured_realtime=false**，绝非实测服务通过。

下一步当期工具只需先收口R4F4及其必要CPU回归。真实来源与运行前置另须建立发布前ready握手、冻结bag发布原点/话题映射、source→receive逐occurrence账本及明确ATS未知去向策略；cloud颜色/组成、depth及checkpoint历史来源与R3完整留出支持域仍须补证，不能凭header或现有CAL21填齐。完整输入计数、真实CUDA/ROS负载、全组件整卡资源和OFF/ON成本需要未来单独授权的验证，当前不通过增加GPU/live自动补足。

R4整体partial、真实realtime_pass=null的登记合理。R1完整默认长程资源有界和R3真实来源/支持域不足尚在，即使R4F4关闭也不能绕过这些前置开pilot。H6/Q1、候选OFF、reset0.1及阶段状态保持原裁定。
