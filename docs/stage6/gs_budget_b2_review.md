# GS-B2 + D2-A′ 独立审查（2026-11-02，只读 CPU）

本审查对象为 plan.md §12.8.51 的一轮结果：B2 在线选帧对照与离线 D2-A′ 完整 loss 敏感性臂。审查范围严格限制为只读 CPU 复算：未查询 CUDA 可用性、未做 GPU 初始化、未训练/渲染/ROS/bag、未加载任何 checkpoint 张量（hash 与 CSV/JSONL 足够）、未追加实验，也未改写 Coder 报告、实现或原始产物。CPU 复算结果集中记录在 [recompute_b2.json](gs_budget_b2_review_evidence/recompute_b2.json)。

**裁定：B2 不保留为候选（整体 40/98 相对 B1 明显下降，未达本轮判据）；A′ 读数通过，无几何压制证据，但不独立证明唯一步数因果。实现无阻断缺陷，另有一处真实计数缺陷与若干报告错项需同轮集中修正；不要求新 GPU 重跑，也不执行下一分支。**

## 1 实现

证据链闭合。包内 `SHA256SUMS.txt` 1108/1108 全部通过（首次读取时 STATUS.md 正在写盘，复查已一致），`task.diff` 与 `task.patch` 逐字节相同（`610f40f9…`），只含两份生产源码、七个本轮脚本与三份文档。把 baseline 的 `train_slam.py` 加本轮生产 hunk（+93/−0）与 `scene/train_budget_priority.py`（+161/−0）后，得到 `68fccdb5…` 与 `8e83ff5f…`，与 `runtime_source_sha.json` 及当前工作树三者一致，说明实际训练用的就是这份源码。

B2 接点位置正确：候选链为 provider 一次优先 → 补预算 → 原栈，`_take_stack_camera` 仍是移除同一 occurrence 的唯一路径；有效计数只读 R4 `optimizer_completed`（`cuda_event_synchronize`、`finite_loss`、`effective_gradient` 三项同时为真），`selected`/attempt 不计入进度；三个开关默认关闭，B1 行为在关闭时不变。CPU 26 项检查覆盖排序、平局、饱和回退、3 次退出、有效完成复位与默认关闭，与代码逐条对应。R4 on / lockfree off / exact on / interval `1.4285714286` / window 32 / priority 1 与原 loss、稠密化、merge、reset 日程均未变动。

**一处真实缺陷（不阻断本轮读数）**：`underbudget_candidate()` 每轮在 provider 优先之前就被调用一次，因此 provider 优先获胜的那 82 轮也各自被计了一次 attempt，模块 `selected=1652` 比 R4 `budget_tag=underbudget` 的 1570 恰好多 82，与 `provider_priority` 获胜次数相等。更关键的是这次幽灵调用同时给被选中的 uid 记了一次 `_stalled`，所以 3 次退出闸门被幽灵 attempt 喂数。`exit_events=0` 只能说明本轮没有帧真的被踢出，不能推出实现完全无缺陷。本轮所有关键数值（每帧有效更新、吞吐、质量）都从 R4 独立统计，不依赖该计数，所以读数可用；但若将来复用该接点，必须先修。修法是纯 CPU 的最小改动——把调用移到 `provider_priority_candidate` 返回 None 之后，或改为选中后才记账——不补跑，运行版与修后版分开留档即可。

## 2 读数

B2 唯一在线运行 `attempt_20261102T053422Z` 状态 ok、publisher/train 均 rc=0、握手 11,190/11,190，无在线重试；`startup_retry.txt` 记录的第 1 次启动在入口自检断言阶段中止且 publisher/train 均未启动，因此该目录里“命令被执行过两次”是事实，但不构成第二次在线训练。独立复算：W 154.6448 s、W 内唯一有效完成 2214、总有效 2293、14.3167 iter/s；82 个 admitted train 帧每帧有效更新 min 22 / p10 23 / median 26 / mean 27.96 / 82 全 ≥20；真实准入年龄（`measurement_stop` 减 `accept_train`，host 单调钟）min 20.91 s，落在 [0,10] 秒层的是 0 帧。终点 2312 iter、135,091 GS、checkpoint `52844c81…`。

质量侧用 `image_md5+source_time` 与 B1 自身 per_image.csv 逐图配对（98/98 全部交集），结果与报告主表一致：fixed-40 15.1186（对 B1 −1.3871，9 改善 / 31 下降），last-98 15.1884（对 B1 −1.0109，15/83），tail-43 15.6623（对 B1 −0.7321）。fixed-40 与原 Q4 的 md5 交集为 0，无评测图进入训练。

A′ 独立复算全部吻合：同 checkpoint `0bf04911…`、68476 点、active SH=2、序列 hash `ace3324b…`；3000 步全部为有效高斯更新，non-finite 与 depth skip 均为 0；全局 2360–5359 连续，λ=0.1 覆盖 640 步、0.05 覆盖 2360 步，与 S4 cfg 的 `lidar_depth_weight_switch_iter=3000` 一致；`lambda_normal` 因 `lambda_normal_from_iter=7000` 在本轮有效为 0，`lambda_dist=0`，均照实报告未提前激活。每步 depth 有效像素非零、Huber 非零，depth 项确实生效。第 0 步 434 行对 Q4 与 D2-A 逐图差为 0（独立重算同样为 0）。终点 eval 18.6361 / train 18.0555，对 A 的 18.5236 / 18.0931 为 +0.1125 / −0.0376。

## 3 解释

B2 的机制确实生效且效果显著：更新分布从 B1 的 5–106（median 23、53/82 ≥20）压到 22–57（全部 ≥20），吞吐 14.32 iter/s 回到 S4 的 14.68 附近并高于 B1 的 12.91。但计划设定的保留判据是“fixed-40 与末段 98 相对 B1 无明显退化”，实测为 −1.39 dB 与 −1.01 dB，不属于“无明显退化”，因此**本配置不保留为候选，也不推广**。尾部 43 相对 B1 −0.73 dB，比整体降幅小，这支持“不能把整体失败只归给 tail”，但反过来也不能用 tail 当挡箭牌——整体两集合的退化本身就足以否决。

关于退化归因，冻结 98 帧里 B2 只有 3 帧真正准入 train（这 3 帧 +4.37 dB），其余 93 帧本轮未训练。这里有两点必须同时写清：其一，未准入身份确实承担了大部分聚合降幅，因此“新准入帧拖累”不成立；其二，未准入身份分层**不是**已证明的唯一原因——B2 与 B1 的 unknown 集合 88/98 重叠，同一批未训练身份在 B1 上却是 +0.98 dB，说明地图状态、队列时序与稠密化时钟的差异仍在起作用，只是本轮没有能把它们分开的测量。报告标题层面的“主要由未训练身份驱动”应降为“与未训练身份高度相关，因果未分离”。另需注意，报告把 rate_limit / low_motion 这类已知拒绝原因一并计入 `unknown`，抹掉了本可保留的信息；“unknown”应正名为“未准入（已知原因）”，真正的 identity 缺失才叫 unknown。

A′ 的解释边界同样要收紧。它证明的是：在固定 68476 拓扑、同一批 3000 项采样下补上 S4 深度项，eval 不但没被压制还高了 0.11 dB。这支持“几何监督不是本轮在线差距的原因”，也支持“预算/训练机会方向值得继续”。它**不能**证明在线差距仅由步数造成——离线臂用的是全量 394 帧、无窗口淘汰、无动态地图、深度为重建值，与在线协议是两套东西；18.6 dB 也不能被当作正式质量通过线。按用户预授权的分支，A′ 无压制即不自动派几何 loss 优化，本轮不执行任何下一任务。

## 4 需同轮修正项（集中一次，后续只核返修点与哈希）

以下各项都不影响上面已经写死的结论，属文档与派生标签层面的修正，不新增实验：

1. **§5.1 分箱 B1 列错数。** 报告写 B1 为 +2.348 / +1.682（105–115 s / 115–125 s），而 B1 自身 per_image.csv 与 B1 报告均为 +3.912 / +1.942。已尝试按窗口边界、截尾均值、按本轮决定过滤等多种口径，均无法复现 2.348 / 1.682。应以同 98 集合逐图 CSV 配对重算并改正；B2 侧 +1.872 / +1.214 正确。

2. **§3.2 `fps_log.points` 来源写错。** 实际写入表达式为 `train_slam.py:5903` 的 `tracker.tick(..., int(gaussians.get_xyz.shape[0]))`，该列是当前高斯数，不是 provider 点计数。三次运行的末行分别是 135,091 / 144,202 / 68,476，与终点 GS 数完全一致。报告正文与 `analysis.json:fps_vs_points.points_note` 都要改；图本身纵轴已标 “fps_log 'points' column”，无需为新混淆图重跑，也不必与 §3.1 的 N(t) 合并重画。

3. **首更 ≤1 s 分子/分母缺项。** 计划明确要求交这个分子分母，报告未给。CPU 复算为 82/82（min 0.041 s、p50 0.105 s、max 0.229 s）；B1 的对应值应同法从其 R4 重算后并列。属缺项补写，不是新测量。

4. **`unknown` 标签语义。** 见 §3，把 rate_limit / low_motion 等已知拒绝从 `unknown` 拆出（或就地注明），不要把“未准入（已知原因）”与“身份缺失”混为一谈。

5. **A′ 汇总字段。** `run_summary.total_wall_sec=98.54 s` 是 `final_A_prime.pth` mtime 减 `started_unix` 的估计，而尝试级起止时间戳跨度为 260.83 s；`peak_gpu_bytes` 与 `eval_sec` 因收尾 bug 为 null。三处都要在报告里写成“估计/未持久化”，不要让 98.5 s 看起来像完整墙钟。

6. **A′ 运行版脚本未保留字节。** 记录的执行哈希 `18e92c5b…` 与当前文件及 patch 中的 `48fa4ad9…` 不同，包内也没有归档运行时副本。报告已如实说明差异仅限于收尾聚合与重建路径，`summary_A_prime.json:rebuilt` 也记录了重建来源；但这意味着“训练路径在执行时与当前文件逐字节相同”这一点本轮无法证明。要求 Coder 补一个可核的劳动来源（例如给出能逐字复现 18e92c5b 的说明，或声明其不可得），**不得用现有 hash 反推伪造**。在此之前，审查记录保留“A′ 训练执行版脚本字节未留存”为复现限制，这既不推翻读数，也不要求重跑。

7. **phantom 82 计数缺陷**已在 §1 列明：登记为已知缺陷，修法限于 CPU/调度接点，运行版与修后版分开；本轮数据不因此作废。

## 5 深度与 D1

深度资产按用户已批准的“精确绑定重建”口径接受，不因 S4 未保存逐像素张量而要求补跑或否决。已核：394 帧全部绑定、0 帧零有效、dt 最大 0.0302 s ≤ S4 门 0.1 s、266/394 个 stamp 对应多条 cloud（共 726 个候选文件），按生产缓存“平局取先入队”取 canonical；与 S4 `loss_log.csv` 可比的 175 条有效像素数 175/175 一致、cloud ts 0 不匹配，且 175 个 uid 无重复。报告保留“原 tensor 未保存、数值为重建”的限定是正确的，也不应被改写成“随便取最近点云”。这组证据证明的是有效像素支持与 cloud 身份一致，不是原始深度值逐像素等价。

D1 按用户最新修正维持现行登记：同包存在质量回退（时间协议未完全对齐），14.5349 对 17.1405 / 17.2534 dB；原因沿每帧更新次数与损失构成两条既有证据推进，不另立排查任务，也不虚构时间协议误差上界。旧 review 中“不能独立证明”的措辞已由本轮现行登记覆盖。

## 6 收口

本轮审查关闭，未新增 GPU 作业、未补跑、未改动 plan/review/paper_evidence、未 commit。对下一轮的唯一定向建议以已有证据为准：**不要再沿同一条 hard-20 配额加跑**——B2 已经证明把每帧压到 ≥20 次并不能保住 B1 的质量收益。B1 仍是已观察到的质量候选，但带明确的速度与尾段代价，不设为生产默认。若后续要进一步验证“步数是否为唯一因果”，那是一个尚未验证的假设，需要在离线臂上把窗口淘汰与动态地图拆开才能回答，不属本轮范围。下一任务由 Planner 制定并等待用户反馈，本轮不审、不执行、不新增要求。

## 7 同轮返修关闭（2026-11-02，定点核对，非新审查轮次）

Coder 按 §4 的七项做了集中返修；本节只核对返修点与 hash，未重读原始 R4/CSV/checkpoint/cloud/depth/整份 bag，未重跑 1128 全文件检查或旧 26/14 测试，未做任何 CUDA/GPU/渲染/训练/ROS 动作。

**包级一致性。** `task.diff` = `task.patch` = `482f62570202…440d09b21`；报告 `0c2514e5…`、`SHA256SUMS.txt` `49ce0e6c…1740f5ac`（Coder 侧 1128/1128 已核）、`provenance.json` `f61b0992…cc5ef39b`，四处均与交接值一致。初版报告/README/STATUS/patch/provenance/SHA 与受影响派生标签归档在 `archive/original_20261102_review1/`（含 `analysis.original.json`、`fps_vs_points.original.png`），原始数值、图片 map、checkpoint、深度与 attempt 未改。

**逐项核对。**

1. **B1 分箱**（报告 §5.1）：已改为 105–115 s **+3.912**、115–125 s **+1.942**，并就地注明初版 +2.348/+1.682 有误、按 B1 自身 `per_image.csv` 复算更正。B2 侧 +1.872/+1.214 未变。
2. **`fps_log.points`**（§3.2）：正文改为 `int(gaussians.get_xyz.shape[0])` 即当前高斯数，列出三运行末行 135,091 / 144,202 / 68,476 与终点 GS 一致，并声明图仅从既有原始表重画、未做前向。`analysis.json:fps_vs_points.points_note` 同步更正；`fps_vs_points.png` 轴标签已改为 “Gaussian count (fps_log points = get_xyz.shape[0])”、标题为 “fps vs Gaussian count”，散点位置与初版一致，只是轴说明变化。
3. **首更 ≤1 s**（新增 §3.4，`analysis/first_update_1s.json`）：W 门禁与全程两套分母分列且明确不可互比——B2 W **79/79**（全程 82/82，p50 0.105 s、max 0.229 s），B1 W **77/79**（全程 80/82，p50 0.106 s、max 2.485 s），S4 W 374/376（全程 392/394）。表中数值与 JSON 逐项吻合。
4. **`unknown` 语义**（§4.2、§5.2、`classification_scheme`）：已拆为 `train` / `test` / `not_admitted_known`（保留 rate_limit、low_motion 原因）/ `unknown`（`identity_not_seen` 或 md5 匹配但源时间不一致）。B2 last-98 为 train 3 / not_admitted 93（43+50）/ unknown 2；B1 为 3 / 89（43+46）/ 6；`analysis.json` 各 run 的 `rows[].reason` 与计数一致。
5. **因果措辞**（§4.3、§7、§10）：已把“未训练身份驱动退化”降为“**与**该分层高度相关”，并明确写出同一批未准入身份在 B1 为 +0.97 dB、地图状态/队列时序/稠密化时钟差异未分离、因果未证明；结论段也保留“整体两集合对 B1 的退化已足以否决，不能用 tail-43 当挡箭牌”。
6. **A′ 时间字段**（§6.3、`a_prime/analysis/timing.json`）：训练步耗时合计 **67.69 s**、**98.54 s 为 ckpt mtime 减 started_unix 的下界估计**（覆盖训练与评测、不含 summary 重建）、**attempt 级跨度 260.83 s**（含收尾重建，不能当训练墙钟）三者分列；`eval_sec` 与 `peak_gpu_bytes` 明写未持久化，逐步 184.5/896.0 MB 注明是当前内存采样而非真实峰值。
7. **A′ 执行版字节**：`a_prime/runtime/gs_b2_a_prime.executed.py` 独立哈希为 **`18e92c5b…1a94b`**，与运行前 `runtime_source_sha.json` 记录一致，`gs_b2_a_prime.executed.provenance.json` 记有 message `msg_19ac2c89…`、tool call `call_00_z3m3r…`、导出 sha `d85b89f7…c6b5`，并声明“非由当前文件重建”。当前文件/patch 中的 `48fa4ad9…` 与执行版的差异限于收尾聚合与重建路径，与训练路径分离，`summary_A_prime.json:rebuilt` 亦记录重建来源。**复现限制解除**：执行版字节现已可核。
8. **phantom 计数缺陷**：运行版字节原样归档为 `runtime/train_slam.running.py`（`68fccdb5…6936`）与 `runtime/train_budget_priority.running.py`（`8e83ff5f…57df`），与 `runtime_source_sha.json` 一致。`runtime/phantom_fix.diff` 仅在 `_underbudget_cam` 的调用条件上加 `and _provider_cam is None`（3 行注释 + 2 行条件，链序、排序、阈值、loss、点数参数均未动），materialize 为 `runtime/train_slam.cpu_fixed.py`（`fadeb44c…`）；与运行版 `diff` 全文仅此一处，无其它改动。`analysis/phantom_fix_check.json` **14/14 通过**，其中 `provider_win_no_selector_call`、`provider_none_calls_once`、`disabled_off_no_call`、`three_real_ineffective_then_exit`、`effective_completion_readmits`、`default_off_arg_unchanged` 正是该缺陷的判据；`analysis/cpu_check_fix_round.json` **26/26**，helper 字节未变。返修版未在 GPU 实跑、未用于任何本轮读数，报告与 STATUS/README 均已如此登记——符合“运行版与修后版分开、不补跑”的要求。

**残余（记录限定，不追加返修）。** `gs_b2_a_prime.executed.provenance.json` 中 “the run started after the session ended” 一句按历史快照理解：该 export 截至其导出时刻，同一 session 随后仍由 Go 续办；由于字节来源的 write tool call 与运行前 hash 已完全匹配，该措辞不构成证据缺口，不要求改包。此外 `SHA256SUMS.txt` 首次在包写盘中途被读取时曾报 1 处不匹配，包定稿后复检干净，非实质问题。

**关闭裁定。** 七项与本项 guard 全部核实，未发现新的实质错误，无需再开返修。维持首轮全部结论：**B2 不保留为候选**（fixed-40 −1.3871 dB、last-98 −1.0109 dB vs B1，未达判据；机制生效但质量未跟上）；**A′ 读数可用**（18.6361 对 A 18.5236，无几何压制证据），但只支持预算/训练机会方向，不证明唯一步数因果，**不下调几何 loss**；D1 保持用户现行登记“同包存在质量回退（时间协议未完全对齐）”14.5349 对 17.1405/17.2534 dB。下一 GS-B3 仅由 Planner 提方案并等用户反馈，未授权执行，本轮不审、不执行、不新增要求。审查会话 `3f8b66ca-2d65-4938-9c12-e232c9ecddc7`，CLI 侧记录模型 `claude-haiku-5-5`。
