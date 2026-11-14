# CROSS-D1：Planner机制整合与条件式修复草案

日期：2026-11-12 UTC。本稿仅综合既有证据及主Planner决定，不执行新实验。

## 已证事实及本轮收口

[报告](cross_d1_report.md)、[返修响应](cross_d1_repair_response.md)、[Codex独审及定点关闭](cross_d1_review_codex.md)支持按CPU失败受限收口：5次前端全零odom/cloud/state，wall合计366.393s，≤3零状态门超2次，FAIL不可追认。主Planner已中断，无残余私有ROS/前端，无本方法checkpoint/NVS/TLS/FPS。
文书/派生字段/PSNR小CPU修复已关闭，无剩余返修项；不是原科学验收PASS。仅命令有spawn前记录，每次源码/配置快照不全、前三构建日志缺失，不补写成过去已冻结。
官方cam0 in23/out105及128面板交叉核验可留存。保存面板按指定映射重采样的PSNR为20.31519/20.51251dB、SSIM为.614223/.590962；非同协议新渲染，LPIPS未测，不证明cam0更易或out全面更好。
相机光度PSNR漏255已勘误18.39858950/18.57777547dB；色偏/轮廓观察不能选择K或证明/否定几何等价。14项数学/身份fixture不抵真实物理门；执行级test隔离NOT_IMPLEMENTED，真实相机/颜色/世界链未闭合。
TLS预处理28,718,341点不抵重建表面评测；M3DGR APE .145689875m/2787配对仅前端benchmark背景，非同点IMU精度。

## 实际参与者

Coder为Go DeepSeek，session `ses_e315c24a3ffeMB5YfvbauOgP0g`；Gemini本轮auth-required未恢复，实际Reviewer由Codex替代。Sonnet猜想job `d-a92fcfe7` 180s timeout、exit143，无稿、明确缺席，不重试。
[独立Codex备选](cross_d1_hypotheses_codex.md)有效交稿，不是Gemini意见。以下由主Planner审查整合，保留顾问提出的假说身份，不把它们当独审结论。

## 三个优先假说与反例

| 方向 | 采纳部分/区分证据 | 不采纳的推断 |
|---|---|---|
| H1 同步/逐点时间覆盖 | 固定offset0/stride2/原IMU参数，首2源秒的真实消息顺序、header/点时及WAIT/切片分支；连续≥10候选图有LiDAR/IMU覆盖且切片非空则否定持续静态时间失配，转H2。首图早于首scan可属正常启动。 | 首图丢弃即根因；盲调offset、IMU阈值或stride。 |
| H2 初始化后缓存交接 | 调用真实C++预处理/同步/初始化函数的有界小fixture，记录raw→filter→cur/next→undistort/early-return，区分初始化正常空调用与后续持续空交接。 | 复制Python或抽象控制流当真实C++验证；仅凭Reset日志顺序判故障。 |
| H3 相机几何/光度分离 | 原JPEG→virtual→renderer的9解析射线≤.5px；至少3个合法训练共同身份，零拟合边缘/对应检查，几何残差与光度统计分列，查官方去畸变/颜色/标定版本。 | 27手工角点/单图即升级全链；凭PSNR选K；测试拟K/颜色、未来BA或全离线图替在线观测。 |

当前无map只证接入失败，不证算法质量。No point只定位到空门，持续零状态根因尚未证；官方相机/颜色链缺说明处标“需要调研”，不凭空归因。

## 接入前必须同时修的执行隔离

默认在图像进入前端前按源身份拒绝all-camera同源test，因当前彩色云不可追色；此举改变前端可见RGB与实际stride身份，须记拒绝与实际抽帧，不作未过滤前端的公平单因素比较。若保留test作定位，先证明独立颜色路径隔离，不自动放行。
身份优先官方同步组/frame_uid，否则camera_id＋header纳秒；跨相机同源|dt|≤1ms是相对约50ms帧周期的工程初值，非物理证明，核唯一匹配/时间差，歧义拒绝，不按评分调容差。manifest真实身份和受控消息走真实入口，覆盖首test/正常train/另相机同源/±1ms边界，不另重放14s。真实bootstrap/颜色/训练/回放入口须spy/负例；当前无学习产物，不追认历史泄漏。静态外参与方向在前端前核，frontend世界→TLS在取得真实state后核，避免循环门。

## §9待用户一次批准的条件式合同

推荐一次批准整个CPU证因/隔离与相机门→额外唯一第6次前端→原未消耗单训练/单评测预算，不在CPU完成后再索二次审批；当前整份仍待批准。
CPU准备R-0/R-1合计≤45min，Architect先给现功能域最小正交接口，Coder只修已证缺陷，不扫算法参数。真实单函数固定小输入可作必要状态更新；禁止整段轨迹/地图及完整前端循环。完整同步+状态估计循环不论headless/offline/unit标签，都计额外第6次，不能藏进CPU准备。
CPU缺可区分预测/已验证计数或前端前物理/隔离门未过即停报告；不要求先唯一证明根因，现场队列/调度由满足门后的唯一第6次区分；通过且获本次整体批准，才允许源140s/wall≤210s一次前端，任意失败停止、不再diag、不重置原3次额度。取得真实RGB/odom/cloud/source-state及GPU前相机/隔离/世界门闭合后，才用原未消耗训练source140/ready160/hard170与评测≤180s、CUDA共≤350s预算。
原官方NVS双集合/TLS表面/FPS要求全部保留，不新Splatfacto训练，不改变dataset/normal/SH/曝光/损失探索。旧FAIL不抵消，阶段前落版本化证据；新独审后再猜想。现停于用户预算审批，未派发§9。
