# AUDIT-18 / R0：Planner整合与下一决定

日期：2026-11-12 UTC；本文件为科学取舍，不执行新实验。

## 1. 受限结案依据

[报告](audit18_report.md)、[返修响应](audit18_repair_response.md)与[Codex独审定点关闭](audit18_review_codex.md#定点关闭2026-11-12-06130614-utc)共同构成本轮证据。独审已关闭文书及sim_time字段返修；原协议未变成全PASS。
R0-T单次有状态CPU回放：2800总状态、2798窗内、2793匹配，重复/冲突/非单调均0；原同点正式ATE仍NA，异原点SE(3)诊断RMSE 0.145756939m。
R0-F第二个有效会话120次：事件266.4668FPS、同步host262.6051FPS（320×240、305129点、SH3）；触CUDA2次（有效1+测后失败1），另2次pre-CUDA失败，原单会话协议FAIL不可擦除。
protocol事后重建、运行前冻结/CPU门时序未证、扩展流覆盖与并行负载unknown；1934MiB仅3采样下界。27.3dB来源UNRESOLVED；原文PC RTX3060不等于确认本Laptop，8GB不证明原实验不可能。Gaussian-LIC NOT READY、6GB未知，关补全不能绕过构造。

## 2. 顾问实际身份

主Planner依据数据独立判断；[Gemini独立猜想](audit18_hypotheses_gemini.md)与[Codex独立备选](audit18_hypotheses_codex_alternative.md)均有效交稿。Sonnet两次180s/90s超时无稿，不记完成；Codex备选不是本轮Reviewer。
Gemini审查420s超时无文件/裁定，实际Reviewer为Codex。Coder实际顺位DS Free→GLM Free（均429）→Go DS4.1 Flash。文书Gemini402后由Codex录入，均不改写成其他模型意见。

## 3. 三路取舍与可区分的下一步

| 方向 | 采纳与不采纳 | 下一验证 |
|---|---|---|
| GT原点与可测性 | 采纳错原点/杠杆臂可能影响残差；漂移、GT间隙、同步仍是替代解释。不接受“唯一原因”、静止/纯旋转必然充分标定，或在评估轨迹拟外参后证明<5cm。 | 先核官方benchmark约定与独立外参链；不再向用户追索其没有的标定。 |
| 服务与渲染 | 采纳render/输入服务/events三分。终点快渲染不能推出全流程瓶颈，不接受25ms/5ms即判主因，也不批模拟backward测速GPU。 | 新序列接入保留源/host时钟、延迟/队列/完成事件及显存读数；只报告可识别部分。 |
| 外部baseline | 采纳有界CPU更换候选，停止无上限Gaussian-LIC盘点；500行/4.5GB等无论证门不采用。 | GS-LIVM只读接口/依赖/heldout审查，列一个推荐及最短下一smoke预算；本轮不安装或运行。 |
| 数据独立性 | 用户要求使用M3DGR外数据；D01/02仅同集迁移，取消仅此替代全部外部数据的提议。 | 首选Oxford Spires单序列，解决真实鱼眼/旋转雷达/GT链接入；动态标签缺失不冒称动态泛化。 |

## 4. 官方M3DGR证据改变的是评价语义

[官方README评测](https://github.com/sjtuyinjie/M3DGR#6-evaluation)确实对RTK/Mocap给出直接 `evo_ape tum GTDynamic01.txt Dynamic01.txt -ap` 的约定。
[官方协作者答复](https://github.com/sjtuyinjie/M3DGR/issues/38)称可对齐任意输出坐标系、影响较小；后续UGV→IMU参数追问未见答复。[官方标定](https://github.com/sjtuyinjie/M3DGR/blob/main/calibration.md)仅见传感器间外参，无marker→IMU数值。
据此可另报“按官方benchmark约定的对齐APE”；它与“同一IMU原点厘米精度”不同。未知杠杆臂不禁止一切benchmark评价，经验意见也不是5cm严格误差界。R0已注册同点门NA及诊断不回填。
下一轮先固定官方匹配/对齐与当前工具默认，再仅用已有R0轨迹单次CPU补benchmark_APE；不扫τ/容差、不重放、不在评估轨迹拟标定。

## 5. 首选下一轮CROSS-D1，待用户审核

首选Oxford Spires `2024-03-12-keble-college-02`：官方给出base原点GT、公开外参链及FAST-LIVO2配置参考，最能同时推进定位可测性和静态表面/外观跨域。Hesai、鱼眼与6GB均须真实验证，不是即插即用。
[传感器](https://github.com/ori-drs/oxford_spires_dataset/wiki/Sensors)、[GT原点/方法](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth)、[标定](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml)、[官方接入参考](https://github.com/ori-drs/oxford_spires_dataset#localisation-benchmark)。
只拟下载单bag（官方5.13GB）、gt-tum.txt（1.2MB）和sensor.yaml，预算20GiB内；不下全库/图片包/TLS map。前相机虚拟针孔320×240/HFOV90°、fx=fy=160、cx=159.5/cy=119.5是待验证工程初值。
获一次审批后CPU门通过即继续一个seed1在线训练臂及一次独立fixed40评测，复用成熟入口，不改train_slam嵌评测；预登记最多2个可触CUDA进程、累计≤230s，每阶段单次，失败不自动重跑。
备选BotanicGarden仅保留，不并行下载；[官方数据说明](https://github.com/robot-pesg/BotanicGarden#data-sequences)。
GS-LIVM [官方仓库](https://github.com/xieyuser/GS-LIVM)及[CMake](https://github.com/xieyuser/GS-LIVM/blob/main/CMakeLists.txt)列ROS/PCL/Ceres/Sophus/TBB/CUDA/Torch，未见Gaussian-LIC式TensorRT/SPNet构建项；较低移植负担仅为待验证假设，不保证6GB可运行。

当前R0受限结案，无待执行本轮实验；§8 CROSS-D1未审批、未下载、未执行。旧R1暂停未执行。研究目标不能由封板或NA自动算通过；CCF-B/专利按用户决定不跟踪。
