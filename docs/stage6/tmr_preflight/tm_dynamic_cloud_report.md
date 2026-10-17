# SVC-D5 独立轻量点云动态检测报告

任务：`D5_CLOUD_20261025`；run id：`d5-20261025-single`；Coder 完成实现、预检、唯一一次 60 s/1× 回放、机器分析与本报告。`plan.md` 未编辑，未 commit/push/reset；独立 Reviewer 复核待办。

## 1. 范围与入口

独立 CPU ROS 节点只订阅 `/cloud_registered` 与 `/aft_mapped_to_init`，不 import `CameraProvider`、Gaussian、torch、render，不运行 `train_slam`。训练关闭；RGB 只用于事后叠图，检测节点不订阅、不发布 RGB。回放固定为 bag progress 70–130 s（60 s，1×），原 bag 146.5 s；发布 2400 条 cloud（1200 LIO + 1200 VIO）、1200 条 odom，跳过 1200 条 RGB，0 发布错误，实际 wall 60.25 s。

## 2. 实现

C++ 共享库完成射线、0.1 m 稀疏格、历史空闲、seed、0.2 m/≥3 点簇、同 cell 确认；Python 只做 ROS 编排、消息解析、pose 插值和发布。输入只接受 intensity+curvature 且无 rgb 的 LIO 布局；同戳 VIO rgb 布局在入口拒绝，不进入核心。源身份按 bag 记录号 + 真实 wire seq 精确匹配：rospy 序列化会覆盖 `Header.seq`，发布端在 `impl.c_lock` 内预测 `impl.seq+1`、先写 sidecar 再发布（沿用 `pf1_handshake` 模式）；缺配对记 unknown，不按到达顺序猜。世界点不重复变换；odom 为 IMU 位姿，传感器原点为 `R_wi·t_imu_lidar+t_wi`（FAST-LIVO2 `m3dgr_mid360.yaml`），pose 插值上限 50 ms、等待 5 ms。

参数按 D5：ROI 0.8–20 m、0.1 m 格、1 s 内 ≥2 个不同扫描射线通过、端点保护 0.2 m；历史空闲须早于当前占用 streak，且同扫描“既占用又空闲”的自由证据被删除，避免静态面因采样抖动变成 seed；当前 cloud 0.2 m 邻域 ≥3 点成候选；同 cell 3 个不同扫描、0.5 s 窗口、`min_dt=0.01`、`min_span=0.05`；连续 2 帧可见稳定且无 seed 撤销；active 1 + latest pending 1、ROS queue 1、局部格 300000、2 s 未见回收；发布事件驱动，原 recv 起 100 ms，5 ms 检查旧输出并 clear/unknown。射线按确定性子采样上限 4096 条/帧，属于运行前 CPU 预算工程选择，未据结果扫参；本轮没有用检测结果反向调参，4096 射线上限和 streak 保护都是在唯一回放前为 CPU/静态误报做的工程修正。

## 3. 预检

真实 C++ 核心合成测试：静止背景无误报、移动簇确认、同源重发不计 hit、暂停撤销均通过。最小 schema 测试：同戳 LIO 进入、同戳 VIO 被排除、重发 source duplicate 且不调核心、缺 provenance 为 unknown、XYZ 解析正确，全部通过。ROS 管线 smoke：6 帧处理、2 帧 confirmed、VIO 拒绝、source 全有效。运行前用已有 labelme 矩形固定 6 个运动 ROI（uid 247/319/343/367/391/415）和后方静态盒；检测器不读取 ROI 文件。预检均调用真实 C++ 核心和真实 ROS 消息，非 mock；smoke 只是短合成流，不替代真实回放。

## 4. 指标①：recv→发布

| 项目 | 数值 |
| --- | --- |
| 总时延 p50 / p95 / max | 57.96 / 87.48 / 109.55 ms |
| 100 ms 内（已发布帧） | 1153/1160 = 99.40% |
| 100 ms 内（pending 替换计未达标，保守） | 1153/1181 = 97.63% |
| confirmed 非空及时 | 1061/1067 = 99.44% |
| late / stale clear / pending replaced | 7 / 66 / 21 |

阶段 p50：parse 0.19、pose 0.12、core 38.44（ray 36.86、candidate 0.47、confirm 0.10）、publish 0.16、队列等待 6.13 ms；core p95 60.16、队列 p95 56.92 ms。100 ms 目标通过（两种分母均 ≥95%）；40 ms 计算目标未通过，主耗时在 ray，其次为 active/pending 队列等待。confirmed 非空 1067/1160=92.0%。时间戳核对：1160 帧的 bag 记录号唯一，wire seq/header stamp/bag time 与发布日志逐帧一致；1171 条 VIO 全部在入口拒绝，source_unknown、source_duplicate、pose_unknown 均为 0。

## 5. 指标②：检出、静态误报与暂停

| uid | 窗口帧 | 原始有人帧 | confirmed 非空帧 | 最大 confirmed 点 | candidate 点 | 窗口内候选→首次确认 |
| --- | --- | --- | --- | --- | --- | --- |
| 247 | 10 | 7 | 4 | 47 | 514 | 0 ms（已跟踪） |
| 319 | 11 | 11 | 11 | 12 | 372 | 0 ms |
| 343 | 12 | 12 | 12 | 50 | 1182 | 0 ms |
| 367 | 12 | 12 | 12 | 52 | 892 | 0 ms |
| 391 | 12 | 12 | 12 | 21 | 1013 | 0 ms |
| 415 | 12 | 12 | 12 | 37 | 1267 | 0 ms |

6/6 固定运动 ROI 有 confirmed 非空；247 有 3/7 个原始有人帧未确认，其余 ROI 全帧确认。真实检出不是全空：343/367/415 的窗口内最大 confirmed 点分别为 50/52/37，静态盒 confirmed 误报仅 45 点，说明并非把所有静态面都报成动态。窗口起点时人物已被跟踪，故“候选→首次确认”观测为 0 ms；全程首个 candidate→confirmed 为 532.6 ms（非人物专属，含建图预热）；合成测试同 cell 第 3 个不同扫描确认，实际 span 0.10 s，重发不计 hit。真实逐 cell hits/span 未单独导出，确认逻辑与合成证据一致。

静态 ROI：confirmed 45/227334 = 0.0198%，candidate 1989/227334 = 0.875%，逐帧 confirmed 比例中位数 0；低于 1% 参考值。暂停：bag 内没有运行前固定的停顿段；事后对固定 ROI 做原始点云质心稳定性检查，只找到 0.10–0.20 s 的短稳段，期间 confirmed 未清空，故真实暂停撤销记为 N/A。合成暂停在人物停止后约 0.55 s（seed 停止后连续 2 帧）撤销 confirmed，通过。6 张事后 RGB 叠图（蓝=原始 LIO，红=detector confirmed）见 `analysis/overlays/`，人物位置可见红色确认点；RGB 未进入检测。

## 6. 指标③：CPU / RSS

事后资源探针（同 60 s 窗口的 1200 条 LIO 源帧、同核心；无 ROS/发布/训练，不产生检测指标）：wall 41.45 s、进程 CPU 41.43 s（99.95% 单核）、峰值 RSS 455 MB（VmHWM 465916 kB）；core p50 37.44 / p95 57.88 / max 72.44 ms；parse p50 0.234、ray p50 35.85、candidate 0.48、confirm 0.15 ms；真实 run 的 publish p50 0.16 ms。按 1200 帧折算 core+parse 约 34.5 ms/帧，20 Hz 下约 69% 单核。峰值 RSS 主要来自 300k 局部格与堆。

## 7. 实际遇到的问题

1) 首次 ROS smoke（19:09）6/6 LIO 全部 `source_unknown`、0 处理：rospy 在序列化时用发布器计数覆盖 `Header.seq`，sidecar 写的是原消息 seq；改为在 `impl.c_lock` 内预测 wire seq 后，正式 run 的 seq/stamp/bag_time mismatch 均为 0，631 组同戳 LIO/VIO 由 seq 正确区分。
2) 核心初版在 68–69 s 离线小段出现 200–400 个 confirmed cell，静态面采样抖动造成 seed；加入“历史空闲早于当前占用 streak、删除同扫描自由证据、1 s 内重入不算新 streak”后，同段 69.6 s 降到 21 个 confirmed，最终静态 ROI confirmed 误报 45/227334。
3) 正式 run（19:18–19:20）21 帧 pending 被替换、66 次 stale clear、7 帧 late；现象集中在 core p50 38.4 ms + 队列 p95 56.9 ms 的 20 Hz 压力下；未重跑。
4) 首版分析缺 kf247 叠图：该 label cloud 不在已处理帧集合中（pending 替换/接收边界）；改为只在叠图阶段独立保存 label cloud，6 张叠图齐全。
5) 2400 条 cloud 中节点收到 2352 条（少 19 LIO + 29 VIO），为 queue 1/停止边界丢包，已计入覆盖说明。

## 8. 结论

时延结论：100 ms 发布门通过（已发布 99.40%，保守 97.63%），confirmed 非空及时 99.44%；40 ms 设计目标未通过（p50 58 ms，ray 36.9 ms 为主）。检测质量结论：该 bag 的 6/6 运动 ROI 有 confirmed，静态 ROI confirmed 误报 0.0198%（低于 1% 参考），247 有漏检；真实暂停无运行前固定段，N/A；合成暂停通过。不把 synthetic 成功当作真实检出，真实检出证据是 6 个 ROI 的 confirmed 点与叠图。当前 bag 只有人物运动，结论仅限该场景，不外推通用鲁棒性。

## 9. 交付、命令与 hash

- 运行：`output/s6/tmr_preflight/dynamic_cloud_d5/run/`（`started_marker.json`、`node_frames.jsonl`、`node_summary.json`、`replay_summary.json`、`run_result.json`、sidecar）。
- 机器结果：`analysis/metrics.json`、`summary.json`、`latency.json`、`source_check.json`、`moving_roi.json`、`static_roi.json`、`pause.json`、`resource_probe.json`、`overlays/`；预检 `tests/`、`smoke/`；ROI `eval_rois.json`。
- 实际命令：`/usr/bin/python3 scripts/tm_dynamic_cloud_d5/run_once.py --execute`；分析 `analyze_run.py`；资源 `probe_resources.py`；测试 `test_core.py`、`test_schema.py`、`smoke_ros.py`；核心 `g++ -O3 -std=c++17 -fPIC -shared -o .../libdynamic_cloud_core.so .../dynamic_cloud_core.cpp`。
- hash：bag `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`；plan `8daee701f86922a21635a707f6d71b706f437d8d3cd377ddf172cefcb9e6d638`；core cpp `fd173cf93167b308a5e5a9253b11b03bc134cfa2331d4cd93944e80e76f55ca2`；core so `62a07b18b84a9181ea3892fcac01c809719fcb26ffc999231e72cc677b430817`；ROI `7d20ab51f3108961ef8bcf7cd077af133dda060497fab5af31d8cb33458234d2`；node frames `41ebed6e3b44b2508e7c1781282221d6db8cfa835328cc90614f609016bf42c1`；replay log `00277701184fb4d8402cd7b608f3a3b4726db98ff3184493d0cff962efd61f50`；metrics `6f25c07cd2506888864298cfe62541f6da743b5ab19f805674167df5970743b8`。
- 本轮 diff：`output/s6/tmr_preflight/dynamic_cloud_d5/round_diff.patch` 与 `diff_summary.json`；tracked diff before/after 同为 `65a87194f3a57370bffdc7a4728ae14424db8212dcf28437377da497e165b0e8`，说明本轮只新增 `scripts/tm_dynamic_cloud_d5/`、报告与输出，未改原脏树。HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，branch `code-advice-priority-implementation`；无 commit/push/reset。机器可复算入口为 `analysis/summary.json` 与 `metrics.json`，报告中的每个数字均可回溯到 `node_frames.jsonl`、replay log、ROI JSON 与资源探针。独立 Reviewer 复核待办。

**勘误（D5_FRESHNESS_FIX_20261025，不改写历史 rows/counts/hash）：** 最保守时延分母应为已发 1200 条 LIO，1153/1200=96.08%（另有 19 条未到 node）；40 ms 是平均计算目标，core 35.68+parse 0.47+pose 0.13+publish 0.15=36.43 ms<40 ms 达标，57.96 ms 是含排队的 recv→publish p50，不用于判 40 ms 失败，ray 34.34 ms 仍超 25 ms 子预算；ROI 窗口首帧已有 confirmed 属左删失，首次确认 N/A，532.6 ms 非同 cell/同人物级；CPU 99.95%/RSS 455 MB 是离线探针，不是实跑节点直接测量，69% 为外推下界；真实 pause 仍 N/A，合成 pause 仅证核心状态机；容量应列出 n_evicted 累计 14214659（约 12254/帧）且 300000 格持续饱和。静态 1% 仅参考，不触发重跑。复核指出的 6 条 late confirmed 是旧实现缺陷：detector_node 已改为按原 cloud recv+100 ms 到期、发布前复查年龄、超龄发布空 confirmed/candidate + state=unknown/reason=stale_drop、stale 消息补 source/recv/header_ts，并在空清除后解除 armed；本轮只做 CPU 回归（freshness_test.json/cpu_time.txt），没有新 60 s 回放，原 60 s 仍只作工程/时延证据。修改与 hash 见 post_run_fix/post_run_fix.patch 与 post_run_fix/current_hashes.json，D6 不执行；本任务未写 plan，运行记录中的 plan hash 8daee 保留，当前 plan 66745 为外部更新，未回滚。
