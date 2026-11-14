# GS-B10：3000 维护节点同步延后 4800，两 seed ON 报告

- 计划：`plan.md` §12.8.59（已批准同步延后方案；旧“只改 reset、留下 size 3000”方案未执行）。
- 范围：只新增 seed0/seed1 两次 ON；OFF 直接复用 B8 已审同 seed OFF，沿 B9 已跑通的
  结构化 argv/ROS/评测路径。未改训练源码/ArmD/R4、未新增训练开关或平台、未改 B8 冻结树。
- 未改：`plan.md`、`review.md`、`docs/paper_evidence.md`、生产默认；未 Git 操作、
  未更新子模块/安装包、未新增剖析/probe/扫参。
- 产物：`output/s6/gs_host_b10/`；进度：`output/s6/gs_host_b10/progress.md`。
- 审查：Haiku 四项独立审查已完成且无阻断（数值复算/OFF 同源复用/数据泄漏/分母预算），
  见 `docs/stage6/gs_host_b10_review.md`；独立复算证据
  `output/s6/gs_host_b10/review/b10_recompute.json`。

## 1. 实际结论

1. **两次 ON 正式在线均成功**（status=ok、train_rc=0、publisher_rc=0、handshake
   11190/11190）；保留 1 次允许的零优化参数失败归档，已优化失败 0、无已优化臂重跑。
2. **速度逐 seed 均过 ≥35% 门（通过）**：
   - seed0：18.9380 / 12.6430 = **+49.79%**（2928 / 154.609905 s）
   - seed1：18.8651 / 12.5967 = **+49.76%**（2917 / 154.623801 s）
3. **终点规模逐 seed 均在 120,000–180,000（通过）**：
   - seed0 **160,460**（`terminal_003033.pth`）；seed1 **161,930**（`terminal_003025.pth`）。
   未扫参、未追剪点、未改预算、未挑其他终点。
4. **质量逐 seed 未全过（失败）**：
   - seed0：fixed40/末段98 四项全部在 2s 门内 → 本 seed 质量类通过。
   - seed1：fixed40 SSIM **−0.016456 < −0.010494（退化）**；其余三项门内。
   - 无指标超正门，**不登记质量收益**；主验收不能只看 PSNR 而忽略 SSIM。
5. **三类逐 seed 全满足不成立**：速度、规模通过；质量在 seed1 未过。因此
   **不登记高速工作基线**，不自动改 B1、不提前运行 B11、不自行加臂。
6. 机制边界：本轮是“双开+lockfree+间隔160+reset4800+size-prune4800”的**联合干预**。
   opacity 与 world/size 掩码有交叠，不能按旧 4.6 万+3.1 万线性加回预测点数；
   两种维护的单项因果未分离。质量读数只说明当前联合配置的终点表现，不预称根因。
   **B10−B9 是跨轮参照**（相隔约 1 h、环境未受控，且终点规模差 2.5–3.8 万点），
   不能把 B10−B9 的部分改善独立归因于两项维护延后；相对 B8 OFF 则明确
   **无指标超正门收益**（seed0 四项门内、seed1 fixed40 SSIM 超负门）。
7. 维护语义（按 raw 步收窄）：两 ON 的终点 raw iteration 为 **3033 / 3025，均已超过 3000**；
   3000 处没有发生 opacity reset 的原因是配置已改为 4800，**不是 raw 步没走到 3000**。
   raw 终点尚未到 3040，因此本轮**没有实证 3040 size-prune 的反事实**；
   只能说“该节点在本轮未触发”，不能说“已验证 3040 的尺寸剪枝不发生/无影响”。
   densify 在 640…2880 共 15 次，常规 opacity 低值剪枝与 3 次 merge 仍照常发生；
   本轮也未跨 4800（距 1767/1775 步），不能外推长期无需维护或该节点可永久移除。

## 2. 复用关系：跨轮，不是同轮四跑

| seed | B10 ON（本轮） | B8 OFF（已审，未重跑） |
|---|---|---|
| 0 | `output/s6/gs_host_b10/runs/seed0_on/attempts/attempt_20261104T020000Z_b10_s0_on` | `output/s6/gs_host_b8/runs/pair0_off/attempts/attempt_20261103T130143Z_p0_off` |
| 1 | `output/s6/gs_host_b10/runs/seed1_on/attempts/attempt_20261104T020000Z_b10_s1_on` | `output/s6/gs_host_b8/runs/pair1_off/attempts/attempt_20261103T130143Z_p1_off` |

- OFF 的 W/端点/事件/配置/结构化 argv 直接来自 B8 原始 attempt 与
  `output/s6/gs_host_b8/analysis/b8_analysis.json`；未重跑、未改写 OFF。
- 两 ON 与对应 OFF 的 `runtime_source_sha.json` 11 个文件完全相同
  （`source_hash_equal=True`）；与 B9 ON 亦完全相同（`source_hash_equal_vs_b9=True`）。
  训练代码均为 `output/s6/gs_host_b8/source/repo` 冻结副本，未新冻结/未重哈希。
- OFF 实际参数键（B8）：`densification_interval=100`、`opacity_reset_interval=3000`、
  `size_prune_from_iter=3000`、B8 双开关/lockfree 均 False。
- **跨轮限制**：B8 OFF（2026-11-03）与 B10 ON（2026-11-04）相隔约 23 小时，
  主机热状态/后台负载未完全受控；速度超额不能全部分配给配置差异，也不能把跨轮
  环境差当作已排除。B9 结果只作干预参照，不冒充同轮配对。

### 本轮 ON 与 OFF 的全部非路径配置差异

`b8_unlock_lockfree_r4` False→True、`b8_light_r4_audit` False→True、
`lockfree_dedup` False→True、`densification_interval` 100→160、
`opacity_reset_interval` 3000→4800、`size_prune_from_iter` 3000→4800。
其余 B1 控制项一致；`model_path`/`tmr_*_dir`/`*_run_id` 为运行路径差异，可解释。

B10 ON 相对 B9 ON 仅差 `opacity_reset_interval` 与 `size_prune_from_iter`
（均 3000→4800）。

## 3. 参数接线与有效配置

- 两个维护键都是**既有键**，未新增训练开关：
  - `--opacity_reset_interval`：`arguments.OptimizationParams`，默认 3000；
  - `--size_prune_from_iter`：`train_slam.py` slam arg，`type=int, default=3000`。
- 预运行离线检查（`prepare.json.maintenance_check`，未启动在线试探）：
  - `OptimizationParams` 实测解析 `opacity_reset_interval=4800`；源码无
    `args/opt.opacity_reset_interval =` 后置覆盖；
  - `size_prune_from_iter` AST 声明为 `int/3000`；无后置赋值；使用点
    `iteration > int(slam_args.size_prune_from_iter)`；
  - `--slam_densify_defaults` 不在 argv，且该分支不触碰这两个键。
- 运行后生效 cfg（两 ON 一致）：`opacity_reset_interval=4800`、
  `size_prune_from_iter=4800`、`densification_interval=160`、
  `opacity_reset_value=0.1`、`densify_from_iter=500`、`densify_until_iter=15000`、
  `densify_grad_threshold=0.0002`、`slam_densify_defaults=False`。
- 其余日程未改：SH 升阶、损失/LR、深度权重阶段照旧；exact=True/vectorized=False、
  lockfree=True、WAL、window32、首更 n=1、rate 1.4285714286、reset 上限 0.10；
  history replay/B7 profile/defer 全关。
- 结构化 argv 由 `scripts/gs_b10_runner.py` 在 B9 薄入口上仅追加上述两键生成；
  展示串未手抄。

## 4. 预算、运行与失败账

| 臂 | 预算 | 结果 |
|---|---|---|
| seed0 ON | 140 s 输入；ready+160 s；hard 170 s；margin 0.5 s | ok，handshake 11190/11190，iter 3033 |
| seed1 ON | 同上 | ok，handshake 11190/11190，iter 3025 |

- 两次 ON 均从 B1 原起点独立启动；无 checkpoint 继承。
- 失败账：
  - **保留 1 次允许的零优化参数失败归档**：seed0 首次 run 时外层 runner 删 flag
    留下孤儿值 `3000`，argparse `unrecognized arguments: 3000` 立即失败，
    **未执行任何优化步**；修复 runner（连值删除）后重跑同一未优化臂。原日志保留为
    `train_pre_opt_fail1.log`、`run_result_pre_opt_fail1.json`。
  - 已优化失败臂 0；**无已优化臂重跑**；无额外在线 probe；无新剖析/扫参。
- 只清理本轮自启的 ROS/训练进程；未碰无关进程。
- 两臂 `window_complete=false`：`finish=measurement_stop`，W 真实结束约
  154.61–154.62 s（stop margin）；分子分母为同一 W，率仍可比，**不外推成 160 s**。

## 5. 速度：真实 W 分子/分母

W=ready+5 s 至 min(deadline, run_end, measurement_stop)；分子为 W 内唯一
`step_token`，且有限 loss、有效梯度、真实 optimizer 调用、GPU
`cuda_event_synchronize` 实际完成。light 不证明逐步参数 byte 改变。

| seed | ON W 分子 / W 秒 | ON iter/s | ON 全程唯一完成 | OFF W 分子 / W 秒 | OFF iter/s | OFF 全程唯一完成 | 相对增益 | 门 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 2928 / 154.609905 | 18.9380 | 3017 | 1954 / 154.551930 | 12.6430 | 2033 | **+49.79%** | 35% | 通过 |
| 1 | 2917 / 154.623801 | 18.8651 | 3009 | 1948 / 154.643823 | 12.5967 | 2028 | **+49.76%** | 35% | 通过 |

OFF 原 byte 计数另列（不重算）：changed=True 的 byte-verified 总数/W 内 =
2033/1954、2028/1948；B8 receipt 总（含 15 次 unchanged 验证，仅 receipt 计数，
不进率分子）为 2048/2043。15 次 `no_parameter_change` 的 `effective_gradient`
均为 false，`nochange_common` 为 0。ON 为 light 模式，无严格 byte 计数，
不能与 OFF 严格计数混算。全程数只作事件总数，不除以 W 秒冒充吞吐。

## 6. 规模：终点 checkpoint 与峰值

| seed | 终点 n_gaussians | checkpoint | 允许范围 | 判定 |
|---|---:|---|---:|---|
| 0 | **160,460** | `terminal_003033.pth` | 120,000–180,000 | 通过 |
| 1 | **161,930** | `terminal_003025.pth` | 120,000–180,000 | 通过 |

峰值单列（**不以峰值替代终点门**）：

| seed | `prune_log n_after` 峰值 | `fps_log points` 峰值 | 终点 iteration |
|---|---:|---:|---:|
| 0 | 203,922 @2880 | 180,849 @2864 | 3033 |
| 1 | 203,488 @2880 | 181,948 @2855 | 3025 |

峰值出现在 2880 densify 后瞬时，随后其他清理回落；终点 checkpoint 才是规模门。
本轮上限已按审批放宽到 18 万，未沿旧 17 万误判，也未因峰值越界改判终点。

## 7. 质量：固定 40 / 末段 98（终点，全精度 2s 门）

身份：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；门：
`output/s6/gs_budget_b4/noise/b4_noise_gate.json`（fixed40 0.446203/0.010494，
末段98 1.358365/0.041235，全精度参与判定）。逐图 clamp[0,1]、RGB 全元素 MSE→PSNR，
再集合均值；SSIM 沿既有实现；40/98 均完整（缺失 0）。

| seed | 集合 | ON | OFF | ON−OFF | 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.218528 | 16.245966 | −0.027438 | 0.446203 | 门内 |
| 0 | fixed40 SSIM | 0.555584 | 0.563871 | −0.008286 | 0.010494 | 门内 |
| 0 | 末段98 PSNR | 16.285633 | 15.891261 | +0.394371 | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.541600 | 0.537960 | +0.003640 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 16.141977 | 16.427115 | −0.285138 | 0.446203 | 门内 |
| 1 | fixed40 SSIM | 0.549034 | 0.565490 | **−0.016456** | 0.010494 | **退化** |
| 1 | 末段98 PSNR | 16.171176 | 15.825338 | +0.345839 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.540939 | 0.536523 | +0.004415 | 0.041235 | 门内 |

- seed0 四项门内；seed1 仅 fixed40 SSIM 超负门。**质量类失败**，不登记收益。
- 末段98 是固定 train 参考集，不是泛化集；尾43（98 的 [125,140) 子集，诊断）
  ON−OFF：seed0 PSNR +0.162535 / SSIM −0.001410；seed1 PSNR −0.004150 /
  SSIM −0.003733，均在诊断门（0.698864/0.033281）内。
- 对 B8 OFF 的 Δ 即上表；**B10−B8OFF 差值**：seed0 −0.027438/−0.008286、
  +0.394371/+0.003640；seed1 −0.285138/−0.016456、+0.345839/+0.004415
  （fixed40 PSNR/SSIM、末段98 PSNR/SSIM）。

### B10−B9 差值（跨轮参照，不是验收门）

| seed | fixed40 PSNR | fixed40 SSIM | 末段98 PSNR | 末段98 SSIM |
|---|---:|---:|---:|---:|
| 0 | +0.154439 | +0.007843 | +0.899136 | +0.019940 |
| 1 | +0.663157 | +0.028876 | +1.221322 | +0.041695 |

- B9 ON 绝对读数：seed0 fixed40 16.064089/0.547741、末段98 15.386497/0.521660；
  seed1 fixed40 15.478821/0.520158、末段98 14.949854/0.499243。
- 上述差值只说明“同 seed、同冻结源、仅维护节点不同”的跨轮方向；B9 与本轮相隔
  约 1 小时，仍不构成同轮配对，**不能把 B10−B9 的改善独立归因于两项维护延后**。
  需要分清：**相对 B8 OFF 无任何指标超正门收益**（seed0 四项门内、seed1 fixed40 SSIM
  超负门）；B10−B9 的多数指标为正只是跨轮参照中的部分改善，不是维护延后的已证收益。
- 端点规模：B10 160,460/161,930 对 B9 135,519/124,358；增速为 +24,941/+37,572。
  速度：B10 18.9380/18.8651 对 B9 19.2849/19.0930（−0.347/−0.228 iter/s），
  仍远高于 B8 OFF。

## 8. 每帧更新预算、源覆盖、点数与显存

分母为实际接纳 train（含 0 更新），W 与全程分列；不使用固定 98 代替实际 train。
**cohort 说明**：下表的“W 内”是按接纳事件发生在 W 内筛出的 **79 帧**（W 前已接纳的 3 帧
不计入本行），每帧数值仍是该帧**全程累计**的 common 有效更新数；这不是“全部 82 帧在
W 时间窗内的更新平均”，也没有把时间窗限定混入计数。

| 指标 | seed0 ON | seed1 ON |
|---|---:|---:|
| 全程实际接纳 train（分母） | 82 | 82 |
| 其中 W 内新接纳（本行 cohort） | 79 | 79 |
| 全程 82 帧的每帧总更新 min/median/mean/max | 11 / 35 / 36.793 / 127 | 11 / 34 / 36.695 / 129 |
| W 内新接纳 79 帧的每帧总更新 min/median/mean/max | 11 / 34 / 34.253 / 75 | 11 / 34 / 34.114 / 75 |
| 末段[105,140) 实际 train 帧数（分母） | 19 | 19 |
| 末段 19 帧的每帧总更新 min/median/mean/max | 11 / 19 / 19.526 / 28 | 11 / 19 / 19.526 / 28 |
| 末段 19 帧均在 W 内（与上行同 cohort） | 是 | 是 |
| 0 更新帧 | 0 | 0 |
| 源进度覆盖 | 0.704–138.831 s | 0.704–138.831 s |
| 终点点数 | 160,460 | 161,930 |
| 峰值显存 MiB | 2696 | 2683 |
| 进程峰值 MiB | 1730 | 1732 |

- B8 OFF 全程 82 帧每帧更新 mean 24.793/24.732、median 21/20.5、min 5、zero 0。
- **全体与末段预算分清**：全体 82 帧均值约 **36.8/36.7**；末段[105,140) 实际 19 帧均值
  **19.5/19.5**、中位 19、最小 11（含 0 分母口径下无 0 帧）。两者分母不同，不能互相替代。
- 末段这 19 帧在 W 内，故其“全程”与“W 内 cohort”数值相同；这是 cohort 事实，不是重复计数。
  这给出 **p=0.3 历史回放的预算余量描述**：样本层面并非“无更新可回放”，
  但回放收益未被本轮测量，不能把平均更新次数当作回放收益；P1 仅为潜力、未测，
  本轮不激活 P1。

## 9. 维护阶段、densify 与摄云（已有日志派生）

| 项 | seed0 ON | seed1 ON |
|---|---:|---:|
| densify 触发次数 | 15 | 15 |
| densify iteration | 640…2880（间隔160） | 640…2880 |
| clone / split | 109,285 / 213,296 | 110,003 / 214,930 |
| prune union | 108,817 | 109,361 |
| opacity reset | **未触发**（raw 3033 已过 3000；配置 4800 故未 reset） | **未触发**（raw 3025 已过 3000；配置 4800） |
| size prune（`size_threshold=20`） | **未触发**（raw 3033 未到 3040；配置 4800，未实证 3040 反事实） | **未触发**（raw 3025 未到 3040；同左） |
| 距配置 4800 的剩余步数 | 1767 | 1775 |
| merge rows / removed / appended | 3 / 106,891 / 44,072 | 3 / 104,928 / 43,591 |
| `[EXTEND]` 次数 / 新增点 | 2084 / 115,618 | 2074 / 114,640 |

- **raw 步语义**：两 ON 终点 raw iteration 为 3033/3025，**均已超过 3000**；3000 处没有
  opacity reset 的原因是配置改为 4800，不是 raw 步未到 3000。raw 终点仍未到 3040，
  因此本轮**没有实证** 3040 size-prune 的反事实；只能说该节点“未触发”，
  不能说“已验证 3040 的尺寸剪枝不发生/无影响”。
- 2880 densify 行 `size_threshold` 为空、`n_prune_world=0`；但常规 `n_prune_opacity`
  仍为 7915/…/8741（seed0）与 8150/…/9128（seed1），且两臂各有 3 次 merge
  （removed 约 10.7 万/10.5 万）。因此“延后两处定时节点”不等于“禁用所有剪枝”，
  也不是“本轮无任何维护”。
- 本轮未跨 4800（距 1767/1775 步），无法观测 4800 的实际 reset/size 事件；这是预算内
  事实，不是证明该节点可永久移除或长期无需维护。B9 在 3000/3040 的实际事件仅作对照，
  不能把 4.6 万+3.1 万当独立净删来预测本轮规模。

## 10. 身份：fixed40/末段98 与 training 参与

事件级 join（`image_md5 + source_time`，非按布尔字段推断），两 ON 与 B8 OFF 一致：

- fixed40 ∩ `accept_train` = **0**；fixed40 ∩ `accept_test` = **25/40**；
- 末段98 ∩ `accept_train` = **3/98**；∩ `accept_test` = 0；
- `run_accepted` 只表示准入，**不等于 train**；25 是 accept_test，98 内 3 帧是固定
  train 参考设计，不是训练泄漏。
- 未按接纳结果重选 40/98，身份与度量公式未改。

## 11. 源码、argv、复算与限定

- 训练源：`output/s6/gs_host_b8/source/repo`（B8 冻结副本；本轮未新冻结/未重哈希）。
  两 ON attempt 的 `commands.json`、`actual_commands.txt`、`prepare.json`、
  `runtime_source_sha.json`、`environment.json`、`run_result.json` 均保留。
- 外围入口：`scripts/gs_b10_runner.py`（复用 B9/B8 冻结入口）、
  `scripts/gs_b10_analyze.py`（复用 B5/B8/B9 分析函数）；旧入口原默认/含义保留。
- 复算：`output/s6/gs_host_b10/commands/reproduce.sh`（prepare/run/eval/analyze；
  OFF 不重跑，已优化臂不重跑）。
- 分析：`output/s6/gs_host_b10/analysis/b10_analysis.json`、
  `b10_speed_scale_quality.csv`、`b10_ledger.json`。
- 审查：Haiku 四项独立审查已完成且无阻断（数值复算/OFF 同源复用/数据泄漏/分母预算）；
  证据 `docs/stage6/gs_host_b10_review.md`、
  `output/s6/gs_host_b10/review/b10_recompute.json`。审查要求收窄的维护语义已在本报告
  §1.7/§8/§9 落实，数值与门未改。
- 路由/会话（事实记录）：本轮实际模型路由为 `opencode/deepseek-v4.1-flash-free`，
  session `ses_e5b8965dbffePc6NoDRdBofqka`（**不是**沿旧 Go 会话）；中间出现 transport
  提示，但两 ON 与全部文件均已完成。仅记录当次事实，不推断免费额度长期状态。
- 限定：light 共同完成口径不证明逐步 byte 参数变化；W 约 154.61–154.62 s
  （`finish=measurement_stop`，`window_complete=false`，分子分母同一 W，仍可比，
  不外推 160 s）；跨轮主机热/负载差未受控；B10−B9 仅参照。
- 未改 ArmD/R4 实现、未新增模块 hash、未重复全包 hash、未新增训练子进程模块路径。

## 12. 未完成与恢复条件

- **未完成**：seed1 fixed40 SSIM 超负门，质量类未过；因此三类全过不成立，
  不登记高速工作基线、不承接 B11、不激活 P1。
- 未定位质量退化根因；未把点数/拓扑、reset/size-prune 延后或某一机制写成已证根因。
- 未观测 4800 实际维护事件（本任务终点约 3025–3033）；raw 未到 3040，未实证其反事实；
  不能外推长期无需维护。
- 恢复条件：仅在用户批准的新有界任务中处理质量退化；届时仍需两 seed ON/OFF、
  同一冻结门与完整四项重判，不能沿用本轮读数，也不为补观测加跑。
- 审查：Haiku 四项已完成且无阻断，见 `docs/stage6/gs_host_b10_review.md` 与
  `output/s6/gs_host_b10/review/b10_recompute.json`；裁定仍为速度/规模通过、
  seed1 fixed40 SSIM 未过，不升基线、不启动 B11/P1。

## 13. 证据路径

- 两 ON attempt：
  - `output/s6/gs_host_b10/runs/seed0_on/attempts/attempt_20261104T020000Z_b10_s0_on/`
  - `output/s6/gs_host_b10/runs/seed1_on/attempts/attempt_20261104T020000Z_b10_s1_on/`
  - 内含 `commands.json`、`actual_commands.txt`、`prepare.json`、
    `runtime_source_sha.json`、`environment.json`、`run_result.json`、`train.log`、
    `publisher.log`、`resources.csv`、`run_id/r4/{events.jsonl,integrity_service.json}`、
    `run_id/model/{slam_cfg.json,prune_log.csv,merge_log.csv}`、
    `run_id/terminal_checkpoint/terminal_*.pth`。
- 端点评测：`output/s6/gs_host_b10/runs/seed{0,1}_on/endpoint_eval/{per_image.csv,summary.json,worst5/}`
- 分析：`output/s6/gs_host_b10/analysis/{b10_analysis.json,b10_speed_scale_quality.csv,b10_ledger.json}`
- 复算脚本：`output/s6/gs_host_b10/commands/reproduce.sh`
- 独立审查：`docs/stage6/gs_host_b10_review.md`、
  `output/s6/gs_host_b10/review/b10_recompute.json`
- B8 OFF 复用：`output/s6/gs_host_b8/runs/pair{0,1}_off/attempts/attempt_20261103T130143Z_p{0,1}_off/`；
  B8 分析：`output/s6/gs_host_b8/analysis/b8_analysis.json`
- B9 参照：`output/s6/gs_host_b9/analysis/b9_analysis.json`、`docs/stage6/gs_host_b9_report.md`
