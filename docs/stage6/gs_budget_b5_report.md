# GS-B5：在线 32 代表视角回放与 B1 重复对照（Coder 交付；Haiku 核心审查与文档返修已关闭）

- **状态**：Coder 已完成实现、CPU 检查、OFF/ON 两跑、终点评测和配对分析；Haiku 独立审查（`claude-haiku-5-5`，会话 `3ac1353a-6fe7-407e-ba6d-daf81c503fbb`）已核核心实现/读数、无算法阻断，并已在同会话定点关闭文档/派生统计返修。**Haiku 核心审查与文档返修已关闭；本轮主比较支持，跨重复稳健性未定；流程偏离与追溯限制保留。** `plan.md`/`review.md`/Haiku 审查文件未被本任务修改。
- **执行模型/会话**：OpenCode Go `opencode-go/deepseek-v4.1-flash`（DeepSeek V4.1 Flash），会话 `ses_e637d3c6dffed8qJCI4FlQI9ig`。此前两路免费路由（DeepSeek free、GLM free）均返回 `Free usage limit reached`，零 token/工具/实验；本会话按用户既定路由切到第三项，未改变实验范围或运行次数。
- **任务边界**：只执行 §12.8.54 的 OFF/ON 各一次、固定端点评测、CPU 检查和交付报告；未扫 p/K、未加中途评测、未跑全 train 渲染、未执行 1.2 帧/s、未解锁 H6/阶段 7/8、未委托 Coder/Reviewer。

## 1. 摘要

主比较是 **ON − 本轮 OFF**，使用 B4 已审的 R1−B1 2s 门（不从 ON 差值重定）：

| 集合 | n | ΔPSNR（ON−OFF） | 2s 门 | ΔSSIM | 2s 门 | PSNR 改善/下降 |
|---|---:|---:|---:|---:|---:|---:|
| fixed40 | 40 | **+1.043891 dB** | 0.446203 | **+0.031606** | 0.010494 | 29 / 11 |
| 末段 98（105–140 s） | 98 | **+0.166645 dB** | 1.358365 | **+0.010231** | 0.041235 | 54 / 44 |
| 尾 43（125–140 s，由 98 派生） | 43 | **+0.102565 dB** | 0.698864 | **+0.011722** | 0.033281 | 24 / 19 |

按用户 2026-11-02 的保留规则，主比较四项保留条件满足：fixed40 PSNR **超过正向门**（+1.043891 > 0.446203），fixed40 SSIM 实际**也超过正向门**（+0.031606 > 0.010494）；末段 98 PSNR/SSIM 未破负门（门内）。但 **本轮 OFF 相对旧 B1 的 fixed40 SSIM 为 −0.012966，超过同一 0.010494 门**；按同条规则应登记为：

> **“本轮主比较支持，跨重复稳健性未定”**，不是无条件“通过”或可推广结论。门内只表示未检出超过经验门的差异，不证明等效、非劣或没有退化；2s 是单次重复的经验门，不是置信区间/显著性检验。

其余读数：ON 实际回放 **330 / 2,067 次选择 = 15.97%**（W 内 330/1,986 = 16.62%），不是名义 p=0.3；池上限 32、唯一回放 UID 39、空池命中 266、池/窗口/未来/索引/淘汰违规均为 0。OFF/ON 的 accepted train 与 accepted test 身份集合完全相同（82 和 236，按 `image_md5+source_time`），provider-priority 选择均为 82 次。

## 2. 基线与输入冻结

- 改前 HEAD：`ffda461daa70106ea71cb4cbd12809f98724eaaf`。
- 改前 dirty 差分：`output/s6/gs_budget_b5/baseline/git_diff_tracked.patch`（8,039 行）；未跟踪清单 `baseline/untracked_files.txt`（204 条）；完整 `git status --short` 和 HEAD 均已归档。未执行 reset/clean/stage/commit。
- 任务相关改前源码副本与 hash：
  - `train_slam.py` = `68fccdb5…`（等于 B1 归档执行版）
  - `scene/__init__.py` = `bb3bb8b7…`（等于 B1 归档执行版）
  - `scene/train_rate_limit.py` = `ef389e4f…`
  - `scene/train_budget_priority.py` = `8e83ff5f…`
  - `utils/camera_history.py` = `98358b09…`
- 冻结输入（`inputs/`）：
  - B1 `frozen_eval_manifest.json`：fixed40 40、末段 98、尾 43；与 B1 字节相同。
  - B4 `b4_noise_gate.json`：`fixed40 2s = 0.44620303411060286 / 0.010493982407400156`；`last_train_98 2s = 1.3583648393579395 / 0.041235499844259144`；`tail43_125_140 2s = 0.6988641050537454 / 0.03328059440435365`。全精度数值直接取自该 JSON。
  - B1 的 `commands.json`、`slam_cfg.json`、`prepare.json` 副本及 SHA256；`inputs/source_inputs.json` 记录来源/哈希和 40/98/43 计数检查。
- 两跑除候选开关、run id、输出路径外参数一致；prepare 检查覆盖 S4 argv、R4 on、lockfree off、exact on、vectorized off、140/160/170/0.5 s、seed0、window32、priority1、aux skip、reset0.1、size prune3000、calib 和 terminal checkpoint 路径。

## 3. 实现与最小 CPU 检查

### 3.1 模块边界

新增 `scene/representative_replay.py`：

- `RepresentativeReplayPool.offer(camera)`：只接收 Provider 真实从训练窗口淘汰的 accepted train Camera；保存 Camera 引用及 CPU 位姿（世界中心 + c2w 旋转），最多 K=32。
- `RepresentativeReplayPool.sample(u)`：返回 `floor(u*size)` 的成员或空；池不抽随机数、不改准入/首更/loss。
- 距离沿用 B4：`d = ||C_a−C_b||₂ + 1m · θ/(π/6)`，θ 为最短相对旋转角；满池时在 32+新帧共 33 个候选中删除最近邻距离最小者，允许拒绝新帧；平局先删新帧，否则按 `(source_time, uid)` 最旧。
- Provider 只在 `_append_accepted_camera` 的 train 分支、真实 `evicted` 非空时调用 `offer(evicted)`；test 分支不调用。未保留无上限相机历史；`camera_history` 未启用（运行目录无该目录）。
- 训练侧 `BudgetAllocator` 增加默认关闭的 `history_replay_enabled/probability/capacity/log`；每个被选帧先用独立 `Random(0)` 抽 p、`Random(1)` 抽 u（各一次，空池/未命中/命中都推进），在 provider-priority 之前判断；命中且池非空时 `sample(u)`，不预取原候选，不新增 provider attempt；未命中执行原 B1 选择链。
- 被回放的 Camera 是原 Provider 对象，RGB、pose、LiDAR depth/evidence、occurrence identity 和原 R4 身份均未重建。

### 3.2 CPU 检查

`analysis/cpu_check.json`：**41/41 通过**。覆盖：

- 30° = 1 m、180° = 6 m、3-4-5 = 5 m；相机中心与 c2w 旋转约定；
- 空池、逐帧加到 32、重复 UID、33 候选最近邻淘汰、平局删新/删旧；
- `floor(u·size)` 索引、池不消耗全局 RNG；
- OFF 不建池、不建 p/u RNG、不写日志、不消耗 legacy RNG；默认 recent-bias 分支与改前链在 20 个 seed 上逐次相同（选中 UID 与 RNG 状态）；
- ON 的 p/u 序列分别等于 `Random(0)`/`Random(1)` 参考；空池仍推进两流；命中不调用 provider-priority；
- AST 检查 `offer` 只在 train 淘汰分支、`history_replay_draw` 在 `provider_priority_candidate` 之前、argparse 默认关闭、懒加载模块。

`analysis/integrity_checks.json`：实际 ON 日志 **2,067 行 = 2,067 个唯一 selected iteration**，p/u 全序列与 seed0/seed1 参考逐位相同；hit 规则、`floor(u·size)`、容量/窗口、回放 UID 属于 accepted train、OFF 无历史日志/摘要/`[B5]` 标记均通过。OFF/ON 的 accepted train/test 身份集合相同；拒绝/flush 计数差异（OFF low_motion 1624 vs ON 1602，flush 36 vs 58）作为调度结果单列，不归因于回放。

## 4. 执行记录与重试

两跑的实际起点/结束和 handshake：

| 臂 | 目录 | UTC | iteration | 终点 GS | handshake |
|---|---|---|---:|---:|---|
| OFF | `runs/OFF/attempts/attempt_20261102T140057Z_off/` | 14:01:00–14:03:52 | **2,123** | **165,781** | 11,190/11,190，ok |
| ON | `runs/ON/attempts/attempt_20261102T140446Z_on/` | 14:04:49–14:07:40 | **2,067** | **135,096** | 11,190/11,190，ok |

终点 checkpoint：

- OFF：`terminal_002123.pth`，sha256 `d6f086d69857199a06067566b59f564ddb309b7f023dbde482eb4189492b37b6`。
- ON：`terminal_002067.pth`，sha256 `71d7839c32fbd6a6a6a1b292772a964c44fc698b507172cad0188ca46b3c8044`。

**runner 版本可追溯性限制（新增）**：两臂启动前没有分别保存 runner 的字节快照/hash。当前 `scripts/gs_b5_runner.py` 的 mtime 为 **2026-11-02 14:04:10 UTC**（本地 `06:04:10 -0800`），落在 OFF 结束 14:03:52 与 ON 开始 14:04:49 之间（时间基准均为 attempt 日志的 UTC；mtime 为文件系统本地时间换算）。mtime 只说明文件在该区间被写过，**不能证明具体字节/行变化，也不能证明两臂 runner 字节一致**。实际 argv（`commands/actual_OFF.txt`、`actual_ON.txt`）与两臂 `slam_cfg` 已核对：除 run id/输出路径和候选开关（`history_replay_enabled`、`history_replay_log`）外无差异。当前 runner 副本/hash 已保存为 `source/runner_postrun/` 的 **postrun 快照**，不冒充历史运行版。

**训练前失败（均保留，未产生 optimizer step / checkpoint / 评测）**：

1. `runs/OFF/attempts/attempt_20261102T135802Z/`：`roscore` 因 shell 未 source `/opt/ros/noetic/setup.bash` 而退出（`Resource not found: roslaunch`），publisher/train 未启动。
2. `runs/OFF/attempts/attempt_20261102T135859Z_retry1/`：Coder runner 在 `_start_task_master` 前快照了 `env`，train child 继承 `localhost:11311`，在 `rospy.init_node` 失败；publisher 等 subscriber 超时；monitor 还有 `writer.flush()` 缺陷。零训练步。**这是 Coder runner 代码缺陷，不是基础设施故障**；runner 已改为在 master 启动后刷新 `ROS_MASTER_URI/ROS_HOME/ROS_LOG_DIR` 并传给两个 child；资源采样改为 `stream.flush()`。冻结的候选源码 hash 未变。

**启动次数与重试口径（如实登记）**：全任务实际启动 **4 次**——2 次失败启动（均 0 optimizer step）+ 有效 OFF + 有效 ON。第 2 次失败是 Coder runner 代码缺陷，不属基础设施；**0 优化步不豁免**。相对“全任务最多一次训练前/基础设施故障重试”，多出 **1 次启动**，不能称完全按预算；不能因最终读数可用而把流程写成合规。结果产生后没有新增任何训练/重跑；ON 也只执行一次。若审查要求，按本记录否决/要求说明，不用旧读数替代。

## 5. 终点质量

### 5.1 绝对读数

| 臂 | fixed40 PSNR / SSIM | 末段 98 PSNR / SSIM | 尾 43 PSNR / SSIM |
|---|---:|---:|---:|
| 旧 B1（参考） | 16.5057 / 0.56589 | 16.1993 / 0.54667 | 16.3944 / 0.54620 |
| B3 R1（参考） | 16.3785 / 0.56113 | 15.5201 / 0.52605 | 16.0450 / 0.52956 |
| **本轮 OFF** | **16.2216 / 0.55292** | **15.8845 / 0.53239** | **16.2613 / 0.53554** |
| **本轮 ON** | **17.2655 / 0.58453** | **16.0511 / 0.54262** | **16.3639 / 0.54726** |

所有评测均为每臂终点 checkpoint 一次 40+98 前向；尾 43 是从 98 按 `source_progress_sec∈[125,140)` 派生，没有单独重跑或中途评测。评测入口为 `scripts/gs_b1_eval_render.py`，原 Q4/terminal-eval 公式与冻结身份；两臂没有训练泄漏（fixed40 与 Q4 md5 交集 0 的既有检查沿用）。

### 5.2 主比较（ON − OFF）

| 集合 | n | ΔPSNR | ΔSSIM | PSNR 改善/下降 | SSIM 改善/下降 | 2s 门 PSNR/SSIM | 结论 |
|---|---:|---:|---:|---:|---:|---:|---|
| fixed40 | 40 | +1.043891 | +0.031606 | 29/11 | 36/4 | 0.446203 / 0.010494 | PSNR 与 SSIM 均超正向门 |
| 末段 98 | 98 | +0.166645 | +0.010231 | 54/44 | 71/27 | 1.358365 / 0.041235 | 未低于负门 |
| 尾 43 | 43 | +0.102565 | +0.011722 | 24/19 | 33/10 | 0.698864 / 0.033281 | 未低于负门 |

主比较 PSNR 的 `D=|mean|` 与 `SE`：fixed40 `1.043891 / 0.202980`，末段 98 `0.166645 / 0.094341`，尾 43 `0.102565 / 0.132908`；门始终使用 B4 的固定 2s，不用本轮 D/SE 重定。

### 5.3 源段（ON − OFF，描述性）

| 源段 | fixed40 n / ΔPSNR / ΔSSIM | 末段 98 n / ΔPSNR / ΔSSIM |
|---|---|---|
| [0,35) | 10 / **+2.156178** / +0.048870 | 0 |
| [35,70) | 10 / +0.905737 / +0.033698 | 0 |
| [70,105) | 9 / +0.348150 / +0.029018 | 0 |
| [105,140) | 11 / +0.727558 / +0.016128 | 98 / +0.166645 / +0.010231 |
| 105–115 | — | 21 / +0.743911 / +0.017028 |
| 115–125 | — | 34 / −0.108858 / +0.004149 |
| 125–140（尾 43） | — | 43 / +0.102565 / +0.011722 |

fixed40 的 [0,35) 段 PSNR 超其 0.879130 门；[35,70)、[70,105)、[105,140) 及各末段子段均在各自门内或无可用的预注册子段门（105–115/115–125 只作描述，不用 N/峰值替代门）。

### 5.4 旧基线参考（仅漂移/稳健性诊断）

| 比较 | fixed40 ΔPSNR / ΔSSIM | 末段 98 ΔPSNR / ΔSSIM | 尾 43 ΔPSNR / ΔSSIM |
|---|---:|---:|---:|
| OFF − 旧 B1 | −0.284056 / **−0.012966** | −0.314847 / −0.014280 | −0.133055 / −0.010661 |
| ON − 旧 B1 | +0.759835 / +0.018640 | −0.148201 / −0.004048 | −0.030490 / +0.001061 |
| OFF − R1 | −0.156843 / −0.008206 | +0.364336 / +0.006338 | +0.216377 / +0.005979 |
| ON − R1 | +0.887048 / +0.023400 | +0.530981 / +0.016570 | +0.318942 / +0.017701 |

按既有表逐项分类，不能写成“其余旧参照均在门内”：

- **ON − 旧 B1 fixed40**：PSNR +0.759835 > +0.446203，SSIM +0.018640 > +0.010494，**两指标均超正向门**；
- **ON − R1 fixed40**：PSNR +0.887048 > +0.446203，SSIM +0.023400 > +0.010494，**两指标均超正向门**；
- **OFF − 旧 B1 fixed40**：SSIM −0.012966 < −0.010494，**超负门**；其 PSNR −0.284056 在门内；
- **OFF − R1 fixed40**：PSNR −0.156843、SSIM −0.008206，均在门内；
- **所有四个比较的末段 98 与尾 43 各行均在门内/未破负门**，包括 ON−B1 末段 PSNR −0.148201、SSIM −0.004048 等点估计；这些仍只是门内，不是等效或改善主张。

因此，旧参照中只有 ON 对 B1/R1 的 fixed40 双指标超正门、OFF−B1 的 fixed40 SSIM 超负门；其余 OFF 项和所有末段/尾 43 在门内。ON−B1 fixed40 PSNR 超正向门这一条不能单独摘出而遗漏其 SSIM 同样超正门，也不能把 ON−R1 fixed40 的双指标超正门漏掉。旧参照不作为主比较或推广依据。

## 6. 服务、更新机会与资源

### 6.1 服务/更新

| 指标 | OFF | ON |
|---|---:|---:|
| W = ready+5 s → min(deadline, run_end, measurement_stop) | 154.590828 s | 154.625189 s |
| W 内唯一有效完成 / 有效 iter/s | **2,028 / 13.1185** | **1,972 / 12.7534** |
| 总有效完成 / 总 optimizer_completed | 2,107 / 2,107 | 2,052 / 2,052 |
| accepted train / test / rate_limit / low_motion | 82 / 236 / 811 / 1,624 | 82 / 236 / 811 / 1,602 |
| 每帧有效更新 min / p10 / median / mean / ≥20 | 6 / 10 / 22 / 25.695 / 50/82 | 4 / 5.1 / 16 / 25.024 / 31/82 |
| 每帧 attempt min / p10 / median / mean / ≥20 | 6 / 10 / 22 / 25.890 / 51/82 | 4 / 6 / 16 / 25.207 / 32/82 |
| 0 有效更新帧（分母保留） | 0/82 | 0/82 |
| 首更 ≤1 s，W 内 | 79/79 | 79/79 |
| 首更 ≤1 s，全程 | 82/82 | 82/82 |
| 终点 GS / iteration | 165,781 / 2,123 | 135,096 / 2,067 |

每帧分母是各臂全程实际 accepted train（82），不是 selected 或 attempt；W 内 accepted train 79。首更分母 W/全程分开列，未互相替代。

### 6.2 回放与池审计（仅 ON）

| 指标 | 全程 | W |
|---|---:|---:|
| 选择 / draw（每选帧一次 p、一次 u） | 2,067 | 1,986 |
| hit / 空池 hit | 596 / 266 | 580 / 250 |
| 实际回放 | **330（15.97%）** | **330（16.62%）** |
| 历史有效更新 / 全部有效更新 | **328 / 2,052 = 15.98%** | **328 / 1,972 = 16.63%** |
| 0 更新回放（留在尝试分母） | 2/330 | 2/330 |
| 池空 draw / 非空 draw | 892 / 1,175 | 811 / 1,175 |
| 非空命中后的采样成功率（`sample_calls=330`、`sample_empty=0`） | 330/330 = 1.0 | 330/330 = 1.0 |
| P(hit \| 池非空) | **330/1,175 = 0.280851** | **330/1,175 = 0.280851** |
| P(hit) | **596/2,067 = 0.288341** | **580/1,986 = 0.292044** |
| P(hit \| 池空) | **266/892 = 0.298206** | **250/811 = 0.308261** |
| 唯一回放 UID | 39 | — |
| 原路径选中窗外帧 | 29 / 1,737 = 1.67% | 29 |
| 窗口/未来/索引/容量/淘汰违规 | 0 / 0 / 0 / 0 / 0 | — |

池事件：offer 50、add 32、duplicate 0、reject_new 11、replace 7、evictions 18；最大/终点池 32；平局删新 11、删旧 7；最终成员与候选 UID 均属于 accepted train。实际回放 15.97% 低于名义 p=0.3，原因是 596 次命中中有 266 次发生在空池（892 次空池 draw）；非空命中后的采样成功率为 330/330。全程 P(hit|池非空)=330/1,175=0.280851，P(hit)=596/2,067=0.288341，P(hit|池空)=266/892=0.298206；W 内同口径为 330/1,175、580/1,986、250/811，均由既有 history CSV 重算，未猜分母。`sample_calls=330`、`sample_empty=0`，因为只在非空命中时调用采样。

选择标签：OFF `provider_priority=82`、其余 2,041；ON `provider_priority=82`、`history=330`、其余 1,655。ON 的 provider-priority 次数与 OFF 相同，history 命中未消耗 provider 优先尝试，也没有 phantom 记账。

回放来源段：[0,35) 265、[35,70) 62、[70,105) 3、[105,140) 0。代表性池明显偏向早期视角；这限制 G1 的解释，不用于声称空间覆盖已充分。

### 6.3 5 s 点数/速度与资源

| 指标 | OFF | ON |
|---|---:|---:|
| 5 s 桶数 | 31 | 31 |
| 终点/桶末 GS 数 | 165,781 / 165,781 | 135,096 / 135,096 |
| 5 s 桶 GS 数 min / median / max | 19,497 / 63,841 / 165,781 | 19,611 / 63,612 / 147,649 |
| 桶 fps mean / median | 13.219 / 13.200 | 12.845 / 13.400 |
| 桶 iter_ms mean / median | 81.22 / 74.81 | 87.14 / 73.87 |
| 点数–fps Pearson（描述） | −0.964 | −0.978 |
| 进程显存峰值 / 整卡采样峰值 | 1,584 / 2,525 MB | 1,582 / 2,515 MB |
| RSS 峰值 | 1,987.0 MB | 1,870.6 MB |
| 资源采样数 | 33 | 33 |

`fps_log.points` 是 `int(gaussians.get_xyz.shape[0])`（Gaussian 数），不是 provider 点计数；5 s 桶相关只作描述，不证明点数因果或速度显著性。资源来自 runner 的 5 s `nvidia-smi`/`/proc` 采样，缺测项未补跑。

## 7. G1–G3：只用现有数据的有限描述（均未验证）

- **G1 代表性偏差**：39 个唯一回放 UID，top1 UID 1 回放 38 次（11.5%），top5 占 35.2%，26 个 UID ≥5 次、12 个 ≥10 次；330 次回放中 265 次来自 [0,35)。fixed40 各源段收益为 +2.156/+0.906/+0.348/+0.728 dB，收益并非只出现在 [0,35)；因此“收益完全由少数代表视角造成”不获支持，但回放覆盖确实集中早期，不能证明空间代表性是原因。替代解释仍是集合难度、源段权重、优化随机性和在线拓扑。
- **G2 近期预算挤占**：105–140 s 的 19 个 accepted train 有效更新从 OFF mean 10.421/median 10 降到 ON mean 6.316/median 6；同一 19 个源身份的共同子集 delta 为 −4.105 次。尾 43 质量 +0.103 dB / +0.0117 SSIM 在门内，未检出超门下降。因此本轮**观察到更新机会向回放转移**，但**不能证明它造成质量损失**；也不把“未超门”写成等效或非劣。
- **G3 在线资源反馈**：ON 终点 GS 135,096，低于 OFF 165,781；W 吞吐 12.7534 vs 13.1185 略低。点数扩张抹平收益的链条在本轮不获支持；吞吐差异是描述性的，不能与池维护/调度/拓扑/可见性分离。

## 8. 限制与保留事项

1. 单次重复的 SE/2s 只是经验门，不是 σ、置信区间或显著性检验；OFF 自身 fixed40 SSIM 漂移超门，跨重复稳健性未定。主比较支持不等于可推广。
2. 回放实际 15.97%，不是 30%；早期空池导致 266 次空命中。阴性/弱阳性结果不能证明“充分回放也无效”。
3. 池只覆盖到 [0,35) 为主，不能证明代表视角覆盖足够；K=32 只是候选池上限，不证明总内存有界或无上限历史被消除。
4. 在线 densify/prune、点数、队列 flush、可见性和调度差异与回放同时存在；本任务只识别候选整体作用，不做唯一归因。OFF/ON 的 flush 36 vs 58、low_motion 1,624 vs 1,602 是调度结果，单列。
5. 未测 ATE、前端 p95、真实地图覆盖；GS 有效吞吐/点数不是前端服务或 30 FPS 证明。
6. 两臂都从零开始、各自终点 checkpoint；关闭开关只回到基线代码路径，不能撤销 ON 已造成的模型/优化器变化。恢复基线须从原起点重新启动或加载基线 checkpoint，不能把“关闭开关后继续训练的 ON checkpoint”当基线。
7. 启动次数：2 次失败启动（均为 0 optimizer step）+ 有效 OFF + 有效 ON，共 4 次；第 2 次失败是 Coder runner 代码缺陷而非基础设施，0 步不豁免，相对一次失败重试多 1 次，不能称完全按预算。
8. 未执行 1.2 帧/s、未扫 p/K、未加中途评测、未跑全 train 渲染；阶段 7/8/H6 未解锁。
9. runner 没有运行前逐臂 hash/快照；当前 mtime 落于两臂之间，仅说明该区间被写过，不能证明两臂 runner 字节一致或具体行变化。实际 argv 与 `slam_cfg` 已核对，除 run id/路径和候选开关外无差异；当前 `source/runner_postrun/` 只是 postrun 快照，不是历史运行版。
10. OFF 首次 `runtime_source_sha.json` 的导入探针使用 ROOT cwd；事后 candidate cwd 探针不能反推历史完整导入闭包。只能限缩为：实际执行的 train 脚本是 candidate 副本；OFF 未触发回放代码（无 history 日志/summary/`[B5]` 标记、argv 无开关），不能声称已证明完整导入闭包或两臂 runner 字节一致。

## 9. 产物、复现与恢复

- 根目录：`output/s6/gs_budget_b5/`
  - `source/baseline/`：B1 改前源码副本；`source/candidate/revision1/`：实际执行副本（train_slam `181aeca2…`、scene init `7d8040c9…`、pool `b83a5906…`）；`source/revisions/revision1.patch`：baseline→candidate 生产源码差分。
  - `source/runner_postrun/`：当前 runner 的 postrun 快照（不是历史 OFF/ON 运行版）；`source/analysis_script/`：产生原始 `b5_analysis.json` 的分析脚本 run_version 与当前 post-fix 版本说明。
  - `inputs/`：冻结清单、B4 噪声门、B1 commands/cfg/prepare、`source_inputs.json`、`SHA256SUMS.txt`。
  - `runs/OFF/`、`runs/ON/`：attempt、原始日志、checkpoint、`resources.csv`、`endpoint_eval/`（`per_image.csv`、`summary.json`、worst5）。
  - `analysis/`：`cpu_check.json`、`integrity_checks.json`、`service_OFF/ON.json`、`b5_analysis.json`、`b5_paired_rows.csv`、机制数值位于 `b5_analysis.json.mechanism`。
  - `commands/`：实际命令、评测/分析命令与恢复说明。
  - `task.diff` = `task.patch`、`provenance.json`、`SHA256SUMS.txt`。
  - `archive/review1_doc_fix_pre/`：本轮文档返修前的报告、progress、paper_evidence、README、RECOVERY、原始 `b5_analysis.json`/`b5_paired_rows.csv`、`provenance.json`、旧 `SHA256SUMS.txt` 的小型归档；不复制旧实验包/模型/checkpoint。
  - **Coder 包/manifest 排除项**：Reviewer 自己的 `review.md`、`docs/stage6/gs_budget_b5_review.md` 及 `docs/stage6/gs_budget_b6_review_evidence/haiku_review_evidence.json` 等审查/证据文件不属于 Coder 交付包，已从 `SHA256SUMS.txt` 排除；这些文件的关闭/更新不触发 Coder 重封。
  - 原始数据校验：`analysis/original_data_integrity.json` 对照改前 manifest 检查 674 个 run/input/candidate/baseline 文件，**0 changed / 0 missing**；原始 CSV、日志、checkpoint、endpoint 图像和 service JSON 未被本轮文档返修改动。
- 实际命令（摘要；完整参数见 `commands/` 和 attempt 的 `actual_commands.txt`）：
  - prepare/run OFF：`scripts/gs_b5_runner.py prepare|run --attempt-root output/s6/gs_budget_b5/runs/OFF/attempts/attempt_20261102T140057Z_off ...`
  - prepare/run ON：同入口，`--arm ON`，attempt `.../attempt_20261102T140446Z_on`。
  - 终点评测：`scripts/gs_b1_eval_render.py --attempt ... --run-id b5_off|b5_on --frozen output/s6/gs_budget_b5/inputs/frozen_eval_manifest.json --out-dir .../endpoint_eval`。
  - 分析：`scripts/gs_b5_analyze.py ...`；完整性：`scripts/gs_b5_integrity_check.py ...`；CPU：`scripts/gs_b5_cpu_check.py ...`。
- 恢复：`source/baseline/` 是改前源码；`source/candidate/revision1/` 是实际运行版。OFF 复现需使用同一 candidate 且不传 `--history_replay_enabled`；ON 复现需传 `--history_replay_enabled --history_replay_probability 0.3 --history_replay_capacity 32`。重跑属于新实验，需用户/Planner 另行授权；本任务不提供“关闭开关继续 ON checkpoint”的伪基线。
- **runner/导入证据的限缩**：`source/runner_postrun/` 是当前 runner 的 postrun 快照，不能冒充 OFF/ON 历史运行字节；没有运行前逐臂 hash，mtime 落在两臂之间只能说明写过、不能证明字节/行变化。实际 argv 与 `slam_cfg` 已核对，除 run id/路径/候选开关外无差异。OFF 首次导入探针使用 ROOT cwd，事后 candidate 探针只能说明执行脚本为 candidate 副本、OFF 未触发回放；不能反推历史完整导入闭包。

## 10. 论文证据登记

`docs/paper_evidence.md` 的 GS-B5 条目登记为“Haiku 核心审查与文档返修已关闭；本轮主比较支持，跨重复稳健性未定；流程偏离与追溯限制保留”：实际读数、门、caveat 和限制；不写“通过/推广”。

---

### 附：审查入口

请 Claude Code Haiku 重点核对：① 模块/接线是否只有候选开关差异、OFF 是否确实不建池/不抽 p/u/不写日志；② 实际执行副本/hash 与 import 解析（OFF 的首次 `import_resolution` 探针使用 ROOT cwd，已附 `postrun_import_resolution.json` 更正；ON 记录为 candidate 路径）；③ 历史日志的 p/u 序列、命中/空池/索引/窗口/未来/淘汰规则与分母；④ 40/98/43 配对和 B4 2s 门是否原样使用、OFF−B1 fixed40 SSIM 漂移 caveat；⑤ 两次训练前失败和单次重试口径；⑥ 是否接受“本轮主比较支持、跨重复稳健性未定”的限缩表述。
