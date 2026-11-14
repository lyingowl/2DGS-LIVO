# GS-A4：积压批量消费（Q0）＋入队快照源过滤（F0），M0→Q0→F0 三臂报告

- 计划：`plan.md` §16（用户已批准）。同轮 **seed 1**、同一 B11/A3 冻结底座与预算
  （source 140 s / ready 后 160 s deadline / 170 s hard），**3 个在线臂**：
  `M0 = S1 尺度双限 + 严格 ROI 联合 mask + 旧 FIFO 消费（源滤 OFF，同轮正式对照）`、
  `Q0 = M0 + 积压批量消费（Kmax=8，最老优先）`、
  `F0 = Q0 + cloud 入队前绑定已到达相机快照的逐子云源过滤`。
- 共享能力：S1 出生两轴 ≤0.15 m / 实际 `optimizer.step` 后 ≤0.25 m，被截断轴
  `exp_avg` 清零（`exp_avg_sq`/`step`/其他轴不变）；训练 mask 仍为
  `dilate5(boxes) ∩ [(photo>0.10) ∨ 有效几何]`，无框恒 0、无全图 fallback；
  GS 准入 0.7 Hz、窗口 32、K32-p0.3、interval 160、reset-size 4800、其余 LR 不变。
- **结论先行：三臂都完成了 140 s 训练窗并正常退出，但 A4 的主机制目标全部未达标。**
  Q0/F0 把“云端点累积追加量”从 M0 的 84,921 提升到 673,105/663,268（非终态点数），但
  **消费滞后没有恢复**：运行期 source lag 中位 20.6–22.1 s、仅 0.6% 的 1 s 采样点 ≤0.2 s，
  终点 1.59/1.69 s（目标 <0.5 s）；同边界终态 R4 守恒下，队列满丢弃为
  **2016/5595（Q0，36.0%）与 2149/5595（F0，38.4%）**。
  F0 的入队快照确实执行（236 次当前地图渲染、**16,209 点被真实拒止**），但
  **dt≤0.1 s 匹配只有 1126/5532 = 20.4%**（目标 >80%），4,380 条在入队绑定瞬间即超门；
  快照只能消除“2 s 队列淘汰”这一层，剩余失配的原因**本轮未测量、未隔离**
  （无相机 arrival→ready 逐帧计时）。质量：fixed40 框外 PSNR
  M0/Q0/F0 = 18.5246/18.6653/18.6899 dB，均未到 19 dB；**F0−Q0 = +0.0245 dB
  （目标 ≥+0.2）且严格 SSIM +0.0023（目标 ≥+0.005），净化候选不成立**。
- 本轮无第 4 臂、无扫参、无离线续训、无已优化重跑；三个 attempt 全部 `train_rc=0`。
- 未改 `plan.md`/`review.md`/A3/A2 历史原始 CSV 或 checkpoint；未 commit/push；
  未重置 dirty 树；未另派代理。
- **本版为独审后文档勘误**：`docs/stage_sota/gs_a4_review.md`（agy Gemini 3.8 Flash，
  只读 CPU）已完成数值复算与协议审计。本次只改本文件文字/表格口径，**不改数值、
  不改源码、不重跑、不重渲、不新增 GPU 测量、不改原始 CSV/checkpoint、不改
  plan/review**；未改生产默认，新增源码与 no-drop/冻结违规按审查裁定真实登记。

## 1. 运行保护（A4-0）：先落实，再跑

- 新增 `scripts/gs_a4_run_guard.py`（复用既有 `gs_a4_runner.py` → `gs_b6_runner`）：
  - `start` 先做 **preflight**：若存在活的 guard 进程、已有 `exit.json`、或任何
    `terminal_checkpoint/*.pth` / `point_cloud/*.pth|ply` / 非空 `loss_log.csv`
    （= 已有优化证据），直接拒绝启动并写 `guard/refused.json`；
  - 通过后以 `setsid`（`start_new_session=True`）+ 日志重定向启动 `supervise`，
    CLI/模型连接退出不影响它；
  - `supervise` 无论成功/异常都在 `guard/exit.json` 写 `rc/status/finished_utc/wall_sec`，
    并更新 `guard/state.json`（launched→running→finished）；
  - `status` 是独立的健康/结果入口（state、exit、pid 存活、优化证据、日志尾）。
- **CPU 假任务验证（不涉及训练/GPU）**：用同一 guard 启动
  `sleep 15 → 写结果文件`，然后在启动方 shell 所在会话上 `SIGKILL` 整个进程组。
  结果：假任务仍完成，`fake_result.txt = "done"`，`guard/exit.json` 独立可读且
  `rc=0 / status=ok / wall=15.027 s`（证据：`output/stage_sota/gs_a4/results/guard_selftest.json`）。
- 三个真实 attempt 均经 guard 启动，`guard/exit.json` 的 `rc` 与
  `run_result.json` 的 `status/train_rc/publisher_rc` 一致（见 §2）。
- 未 kill 任何无关 GPU/ROS 服务；每个 attempt 自带 task-local roscore。

## 2. 三臂实跑事实（原始 attempt / exit / 预算）

| 臂 | attempt | guard exit | run status / rc | 终端 iter | 终态点数 | 训练窗 W 窗口 | GPU 峰值 |
|---|---|---|---|---:|---:|---:|---:|
| M0 | `20261106T030525Z_a4_m0` | rc=0, 177.905 s | ok, train_rc=0, pub_rc=0 | 2835 | 295,934 | 154.620 s | 2681 MB |
| Q0 | `20261106T030637Z_a4_q0` | rc=0, 177.922 s | ok, train_rc=0, pub_rc=0 | 4103 | 379,506 | 154.646 s | 2984 MB |
| F0 | `20261106T030639Z_a4_f0` | rc=0, 177.736 s | ok, train_rc=0, pub_rc=0 | 4111 | 374,483 | 154.649 s | 3048 MB |

- 每臂 82 个 train 帧、全部至少 1 次有效更新；**test 帧更新数 = 0**（236 帧）。
- 三臂 `slam_cfg.json` 的 A4 开关：M0 无 A4 flag；Q0 仅 `batch_enabled`；F0
  `batch_enabled + snapshot_filter`（`actual_commands.txt` 与 `prepare.json` 可核）。
- **实际有优化的 attempt = 3**（无首跑中断、无重跑）。旧 A3 MF 的短 W 窗与缺失
  wrapper result 只作历史参照，非本轮 M0。
- 入口：`scripts/gs_a4_runner.py`（prepare/run）、`scripts/gs_a4_run_guard.py`（生命周期）、
  冻结源 `output/stage_sota/gs_a4/source/repo`（`prepare/source_manifest.json`、
  `prepare/inputs.json` 固定 hash）。

### 2.1 源版本违规（运行期改码，必须如实登记）

**裁定：这是运行期改码的合同违规，不是可以一笔带过的记账差异。**
`gs_b6_runner._source_hashes` 只覆盖固定文件清单；三臂 `runtime_source_sha.json` 显示
**仅 `scene/__init__.py` 在 F0 与 M0/Q0 间不同**；`scene/gs_a4_pipeline.py` 未进入该
哈希清单，且被函数内惰性 import，Q0 运行后期实际加载了被改后的版本。

- 具体时点（文件 mtime / guard launch 交叉核对）：`scene/gs_a4_pipeline.py` 在
  **Q0 运行期间**被修改并由函数内惰性 import 在 Q0 后段加载；`scene/__init__.py`
  在 **Q0 退出后、F0 启动前**被修改。两处都**覆盖了先前字节且未留旧字节快照**，
  违反“运行期源码绝对冻结”合同；`prepare/source_manifest.json` 只代表终态代码，
  **不能反推/证明 M0、Q0 当时实际执行的字节**。本轮**不重构、不回填、不伪造旧字节、
  不补跑**，违规按审查裁定登记（功能实现裁定 RESTRICTED）。
- 修改内容（仅用于说明差异位置，**不作为免责理由**）：

1. 批量分支额外 cloud 的 recorder 调用加 `if self._recorder is not None` 保护
   （Q0 的 `rec_err=2800` 就是缺此判定造成的假错误；`saved=0`，实际未录制）；
2. `_a4_note_committed` 同步写 `watermark.last_committed_source_ts`（Q0 该字段为空）；
3. `_a4_finish` 逐 cloud 记 `points_committed`、批量路径累加 `processed`（仅记账）；
4. 新增 `A4SnapshotFilter._maybe_dump_projection` 与 `_reject` 中一次调用
   （F0 才执行；Q0 无 snapshot filter，不触发）。

批大小选择（`next_batch_size`）、去重/提交路径、快照 dt 门、ROI/τz/alpha 阈值
三臂一致（这是代码对照结论，不等于历史字节可证）。`prepare/source_manifest.json`、
`prepare/inputs.json` 与 `prepare/contract_tests.txt` 描述的是**最终源**（F0 实际执行版）；
M0/Q0 实际执行的源码哈希以各自 attempt 的 `runtime_source_sha.json` 为准。

## 3. 消费/批处理账（A4-2/3/4/7）

主账：`results/consumption.json`、每臂 `a4_*/model/gs_a4_clouds.csv`（F0 3203 行、
Q0 3355 行，逐 cloud 一行）、`results/first_update_*.csv`、`results/lag_series`（在
`consumption.json` 的 `lag_series`）。M0 无 A4 账本（按设计保留旧 FIFO），其逐 cloud
时序由同一单调时钟的 R4 flow 事件（`cloud_received/enqueued/dequeued/cloud_outcome`）重建。

**范围先说清**：下表的 `recv/enq/deq/drop_full/invalid` 是**同一范围、同一终态**
（R4 事件流全量，三臂同边界）；`gs_a4_clouds.csv` 的 3355/3203 行是**账本范围**
（停机前的批写入行数，不含随后排空），两个范围不能混用。报告旧版的
`5446/3386/1997` 等数字是运行中 **WARN 节流日志的中途采样**，不能当中途/终态混用；
现按终态守恒替换，原始日志与 CSV 均未改动。

终态守恒（每臂独立成立）：
`recv 5595 = enq + drop_full + invalid 63`，且 `consume = deq`。

| 指标（同范围终态） | M0 | Q0 | F0 |
|---|---:|---:|---:|
| recv | 5,595 | 5,595 | 5,595 |
| enq = deq = consume | 3,446 | 3,516 | 3,383 |
| drop_full | **2,086** | **2,016** | **2,149** |
| drop 率 | 37.3% | **36.0%** | **38.4%** |
| invalid | 63 | 63 | 63 |
| 账本写入行（另范围，停机前） | —（无 A4 账本） | 3,355 | 3,203 |
| 账本内 committed（账本范围） | 3,055（事件） | 3,343 | 3,190 |
| 批次数 / 批大小 | 0（逐条） | 436（8×416，其余 1–3） | 417（8×397，其余 1–3） |
| 批周期（dequeue→commit） | — | 320.2 ms 均值（p95 460 ms） | 337.8 ms（p95 498 ms） |
| arrival→dequeue 等待 | 19.52 s 均值 / 22.07 s p50 | 18.64 s / 22.01 s | 19.46 s / 23.55 s |
| arrival→commit 墙钟 | 19.56 s / p95 30.6 s | 18.88 s / p95 31.1 s | 19.72 s / p95 32.2 s |
| 运行期 source lag p50 / 均值 / p95 / max | 22.08 / 19.52 / 29.12 / 29.92 s | 20.62 / 17.70 / 27.67 / 28.60 s | 21.45 / 18.34 / 28.80 / 29.70 s |
| 1 s 采样中 lag ≤0.2 s 的比例 | 0.63% | 0.63% | 0.63% |
| 系列终点 lag | 11.92 s | **1.59 s** | **1.69 s** |
| camera−cloud 源进度差（末值） | 10.50 s | 10.70 s | 12.81 s |
| 云端点**累积追加**（events `added_points` 求和） | 84,921 | **673,105** | **663,268** |
| 终态 Gaussians（含 densify/prune 后） | 295,934 | 379,506 | 374,483 |
| cloud 采样点合计（events） | 4,425,471 | 4,072,028 | 3,895,165 |
| 单点采样耗时（账本） | — | 3.5 ms 均值 | 3.5 ms 均值 |

（lag 序列为 1 s 分箱；M0 由事件流、Q0/F0 由账本，同一单调时钟与同一
committed 判据。**`added_points` 是累积追加量**，会被后续 densify/prune 调整，
与终态点数不是同一量，不能混用或相减当净增。）

- **lag 目标（运行 ≤0.2 s、终点 <0.5 s）FAIL**：三臂 p50 都在 20.6–22.1 s，只有 0.6% 的
  采样点达标；Q0/F0 在训练结束后的尾部排空才降到 1.6 s，仍 >0.5 s。
- **“不能只推进最新一条水位”**：账本逐 cloud 记录 `committed` 与 `watermark_after`；
  Q0/F0 的 committed 数（3343/3190，账本范围）说明账本内被消费的 cloud 都推进了各自
  水位；但同范围终态下 bridge 因队列满丢弃 **2,016/2,149 条（36.0%/38.4%）**，这些
  **没有入图**，不能声称全段入图，更不能拿“有记录”当作 no-drop 合同达成。
- **首更近期几何支持 FAIL（受限代理）**：82 个 train 帧的“首次被选中（first
  selected）”处，最近已提交 cloud 与相机 source 时差 `|dt|≤0.2 s` 的只有
  **1/82（1.22%）**（三臂相同），中位 ≈22–24 s。**这是“首次 selected”代理，
  不是严格的“首个 optimizer step 完成”时刻**；真实 first-completion 时刻本轮
  未记录/未核。结论只能写成“在该代理定义下基本不成立”，不扩大为精确定义下的
  完成时覆盖率。该指标按合同不改 GS 准入去凑。
- **批处理没有恢复吞吐**：批周期 320–338 ms/8 cloud ≈ 40–42 ms/cloud，与 M0 的逐条
  消费（≈40 ms/cloud）几乎相同；批内采样合计 ≈28 ms，`extend` 锁内保持 50 ms/批
  （`ext_lock_ms/ext_lock_n`），剩余为去重/快照复制/锁等待，**本轮未单独计时，
  不做单环节归因**。可确认的是：去重/提交次数从 M0 的 1993 次降到 417/436 次，
  却没有带来消费速率提升，因此“逐帧去重是积压唯一根因”不成立。

## 4. F0 入队快照与逐子云源过滤（A4-5/6）

实现（默认 OFF，F0 才接）：
- `ros_bridge._pc_callback_impl` 在 `pointcloud_queue.put` **之前**（即采样/去重/
  地图锁之前）调用 `build_cloud_snapshot(observation_queue, cloud_ts)`；快照只含
  已 `arrival_mono <= 决策时刻` 的、非 test / 非 fixed40 身份的最近观测的
  `w2c/pose、fx,fy,cx,cy,W,H、frame_uid、image_md5、source/arrival 水位、人物框`，
  **不含相机对象、GT 图或 GPU 张量**；未匹配/后到帧不借离线缓存。
- 消费时 `A4SnapshotFilter` 对**每个子云**用**它自己的快照位姿**在当前地图渲染
  `surf_depth/rend_alpha`，ROI=`dilate5(boxes)`，仅拒 `alpha≥0.8`、正有效深度、
  `z_point ≤ z_render + max(0.15, 0.03·z)` 的 ROI 内点；无框/无快照/dt 超门/
  bootstrap/前 50 有效步 → unknown 放行；**先逐子云过滤，再合批下采样/去重/
  一次 extend**。同一批次内同一快照帧共享一次渲染（同帧同时刻，不是跨时刻共用 mask）。

实测（`F0/a4_f0/model/gs_a4_runtime_summary.json` + 账本）：

| 阶段 | clouds | points |
|---|---:|---:|
| bridge 入队快照 offered | **5532** | — |
| 其中 matched（dt≤0.1 s） | **1126（20.4%）** | — |
| dt_fail | **4380（79.2%）** | — |
| no_obs / malformed / errors | 26 / 0 / 0 | — |
| 账本子云（消费侧） | 3203 | 3,895,165 |
| 子云 matched / dt_fail / no_obs | 607 / 2441 / 26 | — |
| 有框（进入 ROI 判定） | 375（607 中） | 35,511 在 ROI |
| 有效渲染深度（alpha≥0.8 且正深度） | 375 | 33,564 ROI 内有效 |
| 实际 render 调用 / 快照缓存命中 | **236 / 139** | — |
| **实际拒点** | — | **16,209** |
| 无框 / bootstrap 放行 | 232 / 1 | — |

- **账本缺陷**：`gs_a4_clouds.csv` 的 `snapshot_dt` 全列空/NaN（未把 `snap['dt']`
  写入逐 cloud 账），因此只能给云的 matched/dt_fail 计数，**无法给 dt 分位数**；
  相机侧 arrival→ready 也未逐帧计时。原始 CSV 不改，缺陷如实保留。
- **dt≤0.1 s 匹配率 = 1126/5532 = 20.4%，FAIL（目标 >80%）**。快照确实解决了
  “消费时 2 s 相机队列已淘汰”这层问题（A3 为 2.70%），但 4380 条 cloud 在
  **入队绑定时刻**就 dt 超门说明“当时已到达的最近相机帧”已经落后 >0.1 s。
  **剩余失配的原因未隔离**：本轮没有 ROS 回调/相机 ingest/深度绑定的逐帧
  arrival→ready 计时，不能把 20.4% 断言为“相机管道滞后”这一单一原因；
  账本 `snapshot_dt` 列全为空（NaN），也无法给出 dt 的数值分位数。
- **有框 render/拒点真实非零**（236 次渲染、16,209 点、占采样点 0.42%），满足
  “不能只报匹配率”的要求；但**拒点非零不等于净化有效**，见 §6 的质量门。
- 无框不拒是正确行为；`unknown` 分母（dt_fail/no_obs/bootstrap）全部单列，
  未把 unknown 计入匹配率，也未用 bad-case 分母包装。
- 快照成本：`build_cloud_snapshot` 在 ROS 回调线程上做一次 ≤512 条记录的最近邻
  （O(n)），未单独计时；渲染成本 236 次共 **6.54 s**（≈27.7 ms/次），已计入
  F0 批周期（337.8 ms vs Q0 320.2 ms）。
- 投影图：`results/figures/source_projections/`（6 张，深度灰底＋ROI 蓝框＋
  保留绿点＋拒止红点；仅当前地图渲染深度，无 GT 图）。文件名中的 `dt…` 实际是
  快照 source 时间戳（命名瑕疵，不影响内容）。

## 5. 端点质量（A2 冻结 40/98 身份；PSNR 域不变）

算子：人物域来自 A2 冻结 `prepare/semantic_detections.json`（eval PNG 优先）膨胀 11 px；
`legacy SSIM` = A2/A3 原算子（valid 11×11 只取 `background[5:-5,5:-5]` 中心）；
`strict SSIM` = 背景先腐蚀 5 px（11×11 核）再取 valid11 中心，即**整个 11×11 窗口
都落在冻结膨胀背景域**。两套协议分列，历史 A3 数值不追溯修改。

| 臂 | fixed40 全图 PSNR | fixed40 框外 PSNR | 框外 legacy SSIM | 框外 strict SSIM | 末段98 框外 PSNR | 末段98 strict SSIM |
|---|---:|---:|---:|---:|---:|---:|
| M0 | 17.3728 | 18.5246 | 0.60344 | 0.60445 | 18.0196 | 0.56402 |
| Q0 | 17.5116 | 18.6653 | 0.59938 | 0.60035 | 18.2943 | 0.56879 |
| F0 | 17.5441 | **18.6899** | 0.60175 | 0.60263 | **18.3419** | **0.57014** |

严格整窗 SSIM 的分母（每图中心有效像素均值，三臂同身份同 mask）：
legacy 63,926、strict 63,013；两协议数值差 ~0.001，说明该场景人物框占比小，
旧协议的中心点偏差在本轮不是主要误差源；仍按合同并列报告。

**08/09 口径纠正（撤回旧“漏框”表述）**：A2 缓存与 `eval_masks` 在 08/09 上**确有
有效人框**（08 有 4,004 人框像素、09 有 4,324；YOLO 置信度 0.72/0.66），因此它们
**本就应该且确实包含在 Person-16 里**，不存在“漏框被误纳/另列”的问题。下表只是
这两帧的**诊断单列**（框外 PSNR / 人物域 PSNR / 框外 strict SSIM），不改变
Person-16 身份集合：

| 帧 | M0 | Q0 | F0 |
|---|---:|---:|---:|
| ord08 | 20.095 / 15.36 / 0.6023 | 16.191 / 14.49 / 0.4105 | 16.801 / 14.28 / 0.4677 |
| ord09 | 19.731 / 16.08 / 0.4819 | 17.999 / 16.40 / 0.4349 | 18.039 / 16.78 / 0.4725 |

两帧在 Q0/F0 上明显低于 M0（−3.9 / −1.7 dB 框外），审查复核显示误差遍布全画面
（大面积涂抹），**不是单纯由人框缺失造成**；Person-16 仍是“检测人框 16 图子集”，
不是完整动态真值，框外域也不能代表“静态无 FP/真值完备”，本轮未测这些。

配对逐图差（40 帧 fixed40 / 98 帧末段；SE 仅描述离散度，单 seed 不作显著性推断）：

| 比较 | 量 | Δ均值 ± SE | 胜/负 |
|---|---|---:|---:|
| Q0−M0 | fixed40 框外 PSNR | +0.1407 ± 0.1774 | 21/19 |
| Q0−M0 | fixed40 框外 strict SSIM | −0.0041 ± 0.0063 | 14/26 |
| Q0−M0 | 末段98 框外 PSNR | +0.2747 ± 0.0977 | 65/33 |
| Q0−M0 | 末段98 框外 strict SSIM | +0.0048 ± 0.0021 | 50/48 |
| F0−Q0 | fixed40 框外 PSNR | **+0.0245 ± 0.0947** | 26/14 |
| F0−Q0 | fixed40 框外 strict SSIM | **+0.0023 ± 0.0037** | 26/14 |
| F0−Q0 | 末段98 框外 PSNR | +0.0477 ± 0.0781 | 49/49 |
| F0−Q0 | 末段98 框外 strict SSIM | +0.0014 ± 0.0018 | 61/37 |
| F0−Q0 | fixed40 人物域 PSNR（16 帧） | +0.1367 ± 0.0739 | 10/6 |

- **19/20 dB 目标未达**：三臂 fixed40 框外仅 18.52–18.69 dB，全图 17.37–17.54 dB；
  末段 98 框外 18.02–18.34 dB。
- **F0−Q0 的净化门 FAIL**：框外 PSNR +0.0245 dB（需 ≥+0.2）、严格 SSIM +0.0023
  （需 ≥+0.005）；末段 98 框外仅 +0.048 dB / +0.0014，而末段 98 的**全图 PSNR
  −0.046 dB、人物域 pooled −0.023 dB**，即“末段不退化”也不成立（混合）。
- Person-16（A2 冻结 fixed40 中 `person_px>0` 的 **16 个身份（含 08/09）**：
  01,03,08,09,10,14,15,16,21,22,23,28,29,33,34,35；不按本轮检测/得分重选）：
  框外 PSNR M0 18.7756 / Q0 18.6377 / F0 18.7659；人物域 pooled PSNR
  11.3822 / 11.4775 / **11.5706**。F0 相对 Q0 人物域 +0.09 dB、帧级 +0.137 dB，
  方向为正但**不足以称残影减少**（见 §7 目视）；Person-16 不能替代全 40 帧结论。
  Person-16 是检测人框子集（08/09 有框并在其中），不是完整动态 GT。
- 质量退化/收益都只在 Q0−M0 的末段 98 上稳定为正；fixed40 上 SSIM 反而略降，
  因此“批处理改善质量”只能作为部分、非一致的观察。

## 6. 服务与代价（W = 唯一有效 GPU 完成/秒，B1/B11 原口径）

按 `tm_service_runtime._service_gate_95` 窗口 + `gs_b1_analyze._valid_completion`
（`cuda_event_synchronize` / finite_loss / effective_gradient，按 `step_token` 去重）：

| 臂 | W | 窗口 | W/s | 相对 | GPU 峰值 | 终端迭代 |
|---|---:|---:|---:|---:|---:|---:|
| M0 | 2,713 | 154.620 s | **17.546** | 1.000 | 2681 MB | 2835 |
| Q0 | 3,924 | 154.646 s | **25.374** | 1.446 | 2984 MB | 4103 |
| F0 | 3,936 | 154.649 s | **25.451** | 1.003（对 Q0） | 3048 MB | 4111 |

- 全部 `audit_mode=light`、`parameter_change_verified=false`：完成数是真实 GPU 完成，
  但不是字节级参数变更验证。窗口为三臂各自 gate 窗口（长度差 <0.03 s）。
- **训练吞吐随批量消费上升 44.6%（真实测量）**：M0 每约 1.7 条 cloud 做一次 extend
  （1993 次），Q0/F0 每批一次（417/436 次）。这是训练侧实测并发改善，
  **不等于消费能力追平供给**；其具体来源（锁竞争/CPU 时间/中断次数）本轮未拆分，
  不把“中断减少”写成已证明的单因。
- **但 ingest 侧并未因此跟上供给**：批周期 ~320–338 ms/8 cloud，消费 ~24 cloud/s，
  供给 ~40 cloud/s；所以服务吞吐的改善**不等于**消费 lag 恢复（§3）。
- 新增源渲染成本：F0 236 次渲染 / 6.54 s（占训练窗 4.2%），快照缓存命中 139 次；
  Q0 无源渲染。快照本身（pose/K/box 数字）字节量可忽略，未单独计时。
- 首更/接纳身份：三臂各 82 个 train 帧全部至少一次有效更新，test 更新 0；
  首更的“近期几何支持”见 §3（1/82）。
- 未为 lag 改变 GS 准入/体素/丢包/训练调度；Kmax=8 本轮固定，未试 4/16。

## 7. 固定视觉与目视检查

- 图：`results/figures/contact_fixed_a4.jpg`（ord 08,09,20,21,22,23,26,28：
  GT | M0 | Q0 | F0 | F0 |GT−R| | 冻结人物 mask），
  `results/figures/contact_person16_a4.jpg`（Person-16 全部 16 身份），
  `results/figures/source_projections/`（F0 源滤投影 6 张）。
  身份集合取自 A2/C1 固定 worst5 与 ord26/28 的并集，**未在看到 A4 结果后重选**。
- 实际查看后的判断：
  - 三臂共同问题：墙面/地面大片涂抹与竖向拖影、成片浮空黑/绿色斑（ord21/22/23 最重），
    静态纹理普遍模糊，远处结构重影明显。**以上只是视觉观察**；本轮没有把
    “缺近期种子/尺度未受约束”与这些伪影建立因果证据（lag 与首更支持同轮失败，
    但相关性不等于伪影成因），不作因果判定。
  - M0 与 Q0 相比：ord08/09 的整幅涂抹在 Q0 更重（数值也下降 3.9/1.7 dB），
    ord20/26/28 的墙面色块 Q0 略好但仍有条带；**没有一致改善**。
  - F0 相对 Q0：ord08 的亮色浮空块略减、ord09 人物右侧稍干净，但 ord21/22/23
    的大块涂抹和 ord26/28 的竖条依旧；F0 的 |GT−R| 与 Q0 结构几乎相同。
    因此**不能写“残影已减少/净化成功”**，与 §5 的小幅正差一致但不足。
  - 源滤投影图只说明**当前地图深度/ROI/点投影的接线**（蓝框=ROI，绿点=保留，
    红点=拒止）；它**不等于源滤判定正确**，也**不能证明静态点无误删**。只有 236 个
    subcloud 真正进入该路径，投影覆盖稀薄，不能代表全段；审查指出 ROI 常占半幅，
    粗糙深度门控下静态误删风险高，本轮未测该 FP。
  - Person-16 表里 ord03/10/29/33/34/35 的右侧出现**大块白色低透明度盘片**
    （例如 ord03 右半幅、ord10 右侧整条）：这是静态地图侧的尺度/浮空盘伪影
    （A3/Q5 已知域），不是源滤能处理的动态点；三臂都有，F0 未消除。
  - 人物区（ord10/14/15/29/34）在 render 中没有一致“干净”趋势：F0 局部背景
    颜色更接近 GT，但同一帧内也有新的块状过渡，不能据此称残影减少。

## 8. 验收判定

| 判据 | 目标 | 实测 | 判定 |
|---|---|---|---|
| A4-0 训练脱离模型连接 | 断开不杀训练 | CPU 假任务杀启动会话后仍 rc=0 完成；三臂 guard exit 与 run_result 一致 | PASS |
| 启动前已优化/运行检查 | 有证据拒绝启动 | `preflight` 检查 terminal ckpt / point_cloud / loss_log / 活 pid | PASS（本轮未触发拒绝，因三臂均新目录） |
| 实际有优化 attempt | ≤3 | 3（M0/Q0/F0，均 rc=0，无重跑） | PASS |
| Q0 批消费合同（K=8，最老优先，全身份保留） | 必须 | 账本逐 cloud ID/source/arrival/批号/水位；416×8+少量 1–3 | 语义实现 PASS（运行期改码另列 VIOLATION） |
| 默认不丢 cloud（no-drop 合同） | 必须 | 同范围终态 drop_full **Q0 2,016/5,595=36.0%、F0 2,149/5,595=38.4%**（M0 2,086=37.3%） | **VIOLATION**（有记录≠达标） |
| 运行期源码冻结 | 必须 | `gs_a4_pipeline.py` 在 Q0 运行期间被改并由惰性 import 加载；`scene/__init__.py` 在 Q0 退出后/F0 前被改；旧字节均无快照 | **VIOLATION**（事后 manifest 不能证明历史字节） |
| 运行 lag | ≤0.2 s | p50 20.6–22.1 s；≤0.2 s 占 0.63% | **FAIL** |
| 终点 lag | <0.5 s | Q0 1.59 s / F0 1.69 s（M0 11.92 s） | **FAIL** |
| 首更前同源 ≤0.2 s 几何支持 | 应可用 | 1/82 = 1.22%（**first-selected 代理**，真实 first-completion 未核） | **FAIL（受限代理）** |
| F0 快照在入队前绑定、逐子云过滤 | 必须 | 5532 次入队绑定；先逐子云再合批；同帧共享渲染 | PASS（实现） |
| F0 全 cloud dt≤0.1 s 匹配 | >80% | **1126/5532 = 20.4%**；`snapshot_dt` 未落账、相机 arrival→ready 未测，剩余原因未隔离 | **FAIL** |
| F0 有框 render / 拒点 | 真实非零 | 236 次渲染 / 16,209 点 | PASS |
| 20.4% 匹配下的净化有效性 | 拒点正确 | 见质量门（F0−Q0 远低于阈值）；未达执行条件 | 不作有效性结论 |
| fixed40 框外 PSNR 19 dB | ≥19 dB | 18.5246 / 18.6653 / 18.6899 | **FAIL** |
| 末段 98 20 dB | ≥20 dB | 18.02 / 18.29 / 18.34 | **FAIL** |
| F0−Q0 框外 PSNR | ≥+0.2 dB | **+0.0245 dB** | **FAIL** |
| F0−Q0 框外严格 SSIM | ≥+0.005 | **+0.0023** | **FAIL** |
| F0−Q0 末段 98 不退化 | 不退化 | 框外 PSNR +0.048 / strict SSIM +0.0014；但**全图 PSNR −0.046、人物域 −0.023 dB** | **混合，不成立** |
| Person-16 残影减少 | 应减少 | 人物域 pooled +0.093 dB、帧级 +0.137 dB；目视不一致 | 不成立（Person-16=检测人框子集，非完整动态 GT） |
| 框外域静态 FP / 真值完备 | 不得当作已测 | 仅人物框外代理域；未做静态 FP 与完整动态真值核验 | **未测** |
| 无框 mask=0 / ROI 外 mask=0 | 必须 | 沿用 A3 mask（本轮三臂同配置），A3 已验 | PASS（沿用） |
| W ≥0.9 M0 | 服务门 | Q0 1.446×、F0 1.003× Q0 | PASS |
| 未为 lag 改准入/体素/调度 | 必须 | 三臂仅差 A4 flag；K=8 固定 | PASS（丢包本身是容量事实，已单列 VIOLATION） |
| 单 seed | 不得称稳健/显著 | 全文按单 seed 陈述，SE 只作离散度，不作显著性推断 | PASS |
| 独审 | 已完成 | `docs/stage_sota/gs_a4_review.md`（数值 PASS、实现 RESTRICTED、因果 RESTRICTED/UNVERIFIED、协议 VIOLATION、主机制 FAIL） | 已登记 |

**总判定：GS-A4 主机制未通过，且存在两项合同违规。** 批量消费（Q0）把云端点累积
追加量提高到 7.9×（非终态点数）、训练吞吐 +44.6%（实测）、末段 98 框外 PSNR +0.27 dB，但**没有消除积压**：
同范围终态丢弃 36.0%/38.4%（Q0/F0），lag 中位 20.6–22.1 s，终点 1.59/1.69 s。
入队快照（F0）把 dt 匹配从 A3 的 2.70% 提到 20.4%，并有真实的 236 次渲染/16,209 拒点，
但 **dt 门、lag 门、F0−Q0 质量增量门全部未达**；三臂质量均远低于 19/20 dB。
**协议裁定：no-drop 违规 + 运行期改码（旧字节无快照）违规**，按审查登记为
VIOLATION；不重构、不回填、不补跑。本轮不把任何 A4 能力升级为生产默认。

## 9. 缺口、偏差与不能声称的事

1. **相机供给滞后只是未验证假设，未隔离**：F0 的 4380 条 dt_fail 发生在**入队绑定
   时刻**，说明“当时已到达的最近相机帧”落后 >0.1 s；但本轮**未测** ROS 回调/
   相机 ingest/深度绑定的逐帧 arrival→ready 计时，因此只能说“快照消除了 2 s 淘汰
   这一层”，不能把剩余失配归因到任何单一环节（采集/ROS 回调/深度绑定/GPU）。
2. **批周期剩余时间未拆分**：账本有采样（3.5 ms/cloud）、extend 锁内保持（50 ms/批）、
   批周期（320–338 ms），但没有去重/锁等待/快照复制的子计时；不做单环节归因。
   下一轮若要定位，应先加锁等待与去重计时（本轮合同禁止为调参改口径后重跑）。
3. **源版本违规**：见 §2.1。`gs_a4_pipeline.py` 在 Q0 运行期间被改并由惰性 import
   在 Q0 后段加载；`scene/__init__.py` 在 Q0 退出后/F0 前被改；**旧字节均未快照**，
   事后 manifest 只能代表终态。代码对照显示消费/过滤参数未变，但这**不能**把违规
   降级为“无影响”；本轮不重构/不回填/不补跑。F0 另比 M0/Q0 多 8 次投影 dump
   （未单独计时）。
4. **逐 cloud 快照 dt 未落账**：`gs_a4_clouds.csv` 的 `snapshot_dt` 全列为空/NaN，
   快照状态只落“过滤原因”，dt 数值只在 bridge/filter 聚合里；因此无法给 dt 分布的
   分位数，只能给 matched/dt_fail 计数。
5. **M0 无 A4 账本**：其消费时序由 R4 事件重建（同一单调时钟、同一 committed 判据），
   “云端点入图”用 events 的 `added_points` 求和（三臂同口径）；M0 的
   `points_in`/`sampled` 只有事件级合计。
6. **Person-16 是“检测人框 16 图子集”**，不是完整动态 GT；08/09 确有有效人框并
   包含在其中（旧“漏框”表述已撤回）。框外域只是冻结人物框外的代理域，
   **静态 FP 与完整动态真值完备性本轮均未测**，不能当作已测结论。
7. **质量结论只对 seed 1 / 本轮配置**；无跨 seed、无显著性推断、无第 4 臂。
8. `gs_a4` 只在 F0 里真正执行；Q0/M0 的 `a4_snapshot` 能力默认 OFF，未把
   “`snapshot_filter` 接线成功”当作“源过滤有效”。
9. **guard 断线测试与投影图不能扩大解释**：它们分别只证明“进程存活/结果可读”和
   “投影接线”，不证明源滤判定正确，也不证明静态点无误删。
10. **质量结论单 seed**：不做跨 seed 稳定性/显著性主张；strict 与 legacy SSIM 语义
   分开，legacy 只作旧口径参照。

## 10. 产物与复现入口

- 报告：`docs/stage_sota/gs_a4_report.md`
- 根目录：`output/stage_sota/gs_a4/`（`README.md` 索引）
- 冻结源：`source/repo/`（`prepare/source_manifest.json` 2,472 文件哈希、
  `prepare/inputs.json` 入口/输入哈希、`prepare/contract_tests.txt` ALL PASS）
- 入口：`scripts/gs_a4_runner.py`、`scripts/gs_a4_run_guard.py`、
  `scripts/gs_a4_contract_tests.py`（5 组合约：快照因果/逐子云拒点/最老优先/
  账本水位/默认 OFF）、`scripts/gs_a4_eval.py`、`scripts/gs_a4_analysis.py`、
  `scripts/gs_a4_service_recompute.py`、`scripts/gs_a4_sheets.py`
- 运行：`runs/{M0,Q0,F0}/attempts/<id>/`（`guard/{state,exit,launch}.json`、
  `run_result.json`、`runtime_source_sha.json`、`train.log`、`publisher.log`、
  `resources.csv`、`a4_*/model/gs_a4_clouds.csv`、`gs_a4_runtime_summary.json`、
  `terminal_checkpoint/*.pth`、F0 的 `gs_a4_source_projections/`）
- 评测：`runs/{M0,Q0,F0}/results/<arm>/{per_image.csv,summary.json,images/}`（每臂
  138 张：40 fixed + 98 last，各 render/gt/diff/personmask 4 个 PNG）
- 汇总：`results/consumption.json`、`results/paired_deltas.json`、
  `results/service_recompute.json`、`results/run_facts.json`、
  `results/guard_selftest.json`、`results/first_update_*.csv`、
  `results/figures/{contact_fixed_a4.jpg,contact_person16_a4.jpg,source_projections/}`
