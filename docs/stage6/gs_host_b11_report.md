# GS-B11：B10 高速配置 + K32 历史回放 p=0.3，两 seed ON 报告

- 计划：`plan.md` §12.8.60（用户已批准；本轮为阶段 6 后端吞吐/选帧支线收官，不启动 B12）。
- 范围：只新增 seed0/seed1 两次 ON；晋级参照为 B8 已审同 seed OFF，增量参照为本轮
  引用的 B10 同 seed ON（同 fast 配置、回放关）。未重跑 OFF、未继承 checkpoint、
  未改训练源码/B8 冻结树、未新增训练开关或平台。
- 实验轮未改：`plan.md`、`review.md`、`docs/paper_evidence.md`、生产默认；未 Git
  操作、未更新子模块/安装包、未新增剖析/probe/扫参。本轮收官仅更新本报告、
  `docs/paper_evidence.md`、`progress.md`，并新增最终配置/复现说明；未改训练源码。
- 产物：`output/s6/gs_host_b11/`；进度：`output/s6/gs_host_b11/progress.md`。
- 审查与选择：Haiku 四项独立核实通过、无硬阻断；本版已勘误其指出的两处文档错误
  （§1.7 正门措辞、§8 “同轮”）。Planner 已选择 **B11** 为阶段 6 后端最终高速
  工作基线；生产默认不改，B10 保留为同冻结源、回放关的独立新 run 备选/历史对照。
  最终配置见 `config/stage6_backend_final.json`，复现入口见
  `output/s6/gs_host_b11/final_baseline.md`。

## 1. 实际结论

1. **两次 ON 正式在线均成功**：status=ok、train_rc=0、publisher_rc=0、handshake
   11190/11190；官方 ON 预优化失败 0、已优化失败 0、无已优化臂重跑。
2. **速度逐 seed 均过 35% 门**：seed0 19.0315/12.6430 = **+50.53%**
   （2943/154.638007 s）；seed1 18.9501/12.5967 = **+50.44%**
   （2930/154.616868 s）。
3. **新 B11 晋级条件逐 seed 均通过（速度 + PSNR）**：
   - seed0：fixed40 PSNR **+0.316712 ≥ −0.446203**；末段98 PSNR
     **−0.307766 ≥ −1.358365**。
   - seed1：fixed40 PSNR **+0.975696 ≥ −0.446203**；末段98 PSNR
     **+0.298224 ≥ −1.358365**。
4. **SSIM 完整披露（监测/择优，不作单 seed 否决）**：
   - seed0：fixed40 **+0.003966**、末段98 **−0.008839**，均在原门
     0.010494/0.041235 内。
   - seed1：fixed40 **+0.032864（超正门，收益）**、末段98 **+0.012318**
     （门内）。
   - 没有发现超负门的结构退化；也不把门内波动写成质量突破。
5. **规模逐 seed 均在 120,000–180,000**：seed0 **167,521**
   （`terminal_003051.pth`）；seed1 **150,234**（`terminal_003035.pth`）。
   未扫参、未追剪点、未改预算、未挑其他终点。
6. **旧 B10 严格四指标参考**：本轮两 seed 也都在旧规则下通过（无指标超负门）；
   这是 B11 的实际结果，不回溯改写 B10 历史“未晋级”裁定。B10 在新速度/PSNR
   规则下仍是候选。
7. **增量 B11−B10（回放开/关）**：速度几乎不变（+0.494%/+0.450%）；
   fixed40 PSNR/SSIM **+0.344150/+0.012253**、**+1.260833/+0.049320**；
   末段98 PSNR/SSIM **−0.702137/−0.012479**、**−0.047615/+0.007903**。
   末段98 四项均在 2s 门内；**fixed40 有 3 个单元超过正门**（seed0 SSIM
   +0.012253、seed1 PSNR +1.260833、seed1 SSIM +0.049320），其余 fixed40
   单元门内。即：fixed40 有 3 个正门单元，其中 **seed1 的 PSNR 与 SSIM 同时
   超门，seed0 的 SSIM 也超门**；末段98 未获益且 seed0 小幅下降但门内，
   **不是双集合质量突破**。
8. **回放实际行为**：573/607 次历史选择全部发生在 W 内，569/604 次产生有效更新
   （4/3 次零更新）；占全部 iter 的 18.78%/20.00%，低于名义 p=0.3（空池命中
   309/294 次）。全部回放来自 `[0,35)`（441/466）、`[35,70)`（118/123）、
   `[70,105)`（14/18），**末段 `[105,140)` 为 0 次**。池容量 32，全程唯一回放 UID
   39（>32 属正常替换）；无 test UID、无在窗/未来帧违规。
9. **每帧预算**：全部 82 帧总更新均值 37.000/36.817；W 内 79 帧 cohort 均值
   32.899/32.873；末段 19 帧均值 **14.316/13.947**（B10 为 19.526/19.526），
   全部含 0 分母且 0 更新帧为 0。总有效更新与 B10 基本持平（3034 vs 3017、
   3019 vs 3009），回放更新替换了原路径预算；末段未获得回放，因此每帧更新下降
   是实际计数，不是“回放已证明补早中且无末段争用”的理论闭环。
10. **最终选择**：Haiku 四项通过后，Planner 已选择 **B11** 为阶段 6 后端最终
    高速工作基线。依据是两 seed 速度均过 35%、PSNR 主门均过，且 fixed40 方向
    有正收益（对 B8 OFF：seed1 PSNR/SSIM 同时超门；B11−B10 另有 seed0 SSIM
    超门）；但末段98 未获益、seed0 末段小幅下降
    （门内），且回放使末段每帧更新减少。**B10 保留为同冻结源、回放关的独立
    新 run 备选/历史对照**；不宣称关闭回放能回滚已训练模型。生产默认不改，
    不把该选择写成双集合质量突破或 30 FPS 结论。

## 2. 复用关系：双参照，均为跨轮

| seed | B11 ON（本轮新增） | B8 OFF（晋级参照，未重跑） | B10 ON（增量参照，未重跑） |
|---|---|---|---|
| 0 | `output/s6/gs_host_b11/runs/seed0_on/attempts/attempt_20261104T060200Z_b11_s0_on` | `output/s6/gs_host_b8/runs/pair0_off/attempts/attempt_20261103T130143Z_p0_off` | `output/s6/gs_host_b10/runs/seed0_on/attempts/attempt_20261104T020000Z_b10_s0_on` |
| 1 | `output/s6/gs_host_b11/runs/seed1_on/attempts/attempt_20261104T060200Z_b11_s1_on` | `output/s6/gs_host_b8/runs/pair1_off/attempts/attempt_20261103T130143Z_p1_off` | `output/s6/gs_host_b10/runs/seed1_on/attempts/attempt_20261104T020000Z_b10_s1_on` |

- B8 OFF 的 W/端点/事件/配置/结构化 argv 直接来自 B8 原始 attempt 与
  `output/s6/gs_host_b8/analysis/b8_analysis.json`；B10 ON 来自
  `output/s6/gs_host_b10/analysis/b10_analysis.json` 与原始 attempt；两者均未重跑。
- 两 B11 ON、对应 B8 OFF、B10 ON 的 `runtime_source_sha.json` **11 个文件完全相同**
  （`source_hash_equal_vs_off=True`、`source_hash_equal_vs_b10=True`）。训练代码均为
  `output/s6/gs_host_b8/source/repo` 冻结副本，未新冻结/未重哈希。
- **跨轮限制**：B8 OFF（2026-11-03）、B10 ON（2026-11-04 02:53Z 起）与
  B11 ON（2026-11-04 06:02Z 起）不是同轮四跑；主机热状态/后台负载未完全受控。
  速度超额与质量差不能全部归因于配置，也不能把跨轮环境差当作已排除。
- B11 相对 B8 OFF 的全部非路径配置差异：`b8_unlock_lockfree_r4` False→True、
  `b8_light_r4_audit` False→True、`lockfree_dedup` False→True、
  `densification_interval` 100→160、`opacity_reset_interval` 3000→4800、
  `size_prune_from_iter` 3000→4800、`history_replay_enabled` False→True
  （另含回放 log 路径）。相对 B10 ON 只差 `history_replay_enabled` False→True
  与 log 路径；probability/capacity 在两端 cfg 中均为 0.3/32，故不出现在 diff。
- 其余 B1 控制一致：rate 1.4285714286、window32、首更 n=1、exact=True、
  vectorized=False、WAL、loss/SH/LR/深度日程、reset 上限 0.10、
  densify_from=500/until=15000/grad=0.0002、B7 profile/defer 关。

## 3. 参数接线与有效配置（既有键，未新增训练开关）

- 只追加 B5/B6 已有四键：
  - `--history_replay_enabled`：`action='store_true', default=False`；
  - `--history_replay_probability`：`type=float, default=0.3`；
  - `--history_replay_capacity`：`type=int, default=32`；
  - `--history_replay_log`：既有字符串键，写入
    `<run_dir>/history_replay_log.csv`。
- 预运行离线检查（`prepare.json.replay_check`，未启动在线试探）：
  - 四键在冻结 `train_slam.py` 的 argparse 声明均存在，类型/默认值如上报；
  - `slam_cfg.json` 由 `utils.calib_utils.build_slam_cfg_payload` 的
    `dict(vars(slam_args))` 写入，四键原样持久化，无别名/孤儿值；
  - `history_replay_enabled` 在 `train_slam.py` 中要求构造
    `RepresentativeReplayPool(capacity=32)`，未启用时不分配池。
- 运行后生效 cfg（两 ON）：
  `history_replay_enabled=True`、`probability=0.3`、`capacity=32`、
  `history_replay_every=0`、log 路径与本 run 一致；
  `densification_interval=160`、`opacity_reset_interval=4800`、
  `size_prune_from_iter=4800`、`opacity_reset_value=0.1`、
  `densify_from_iter=500`、`densify_until_iter=15000`、`densify_grad_threshold=0.0002`、
  `slam_densify_defaults=False`、lockfree/B8 双开关 True、exact=True、vectorized=False。
- 回放子流：seed0 `p_stream=0/u_stream=1`；seed1 `p_stream=1/u_stream=2`
  （`_replay_seed=global_seed`、`Random(global_seed+1)`），与 B5/B6 语义一致。
- 结构化 argv 由 `scripts/gs_b11_runner.py` 在 B10 薄入口上仅追加上述四键生成；
  未手抄展示串，旧 B8/B9/B10 入口默认不变。

## 4. 预算、运行与失败账

| 臂 | 预算 | 结果 |
|---|---|---|
| seed0 ON | 140 s 输入；ready+160 s；hard 170 s；margin 0.5 s | ok，handshake 11190/11190，终点 iter 3051 |
| seed1 ON | 同上 | ok，handshake 11190/11190，终点 iter 3035 |

- 两次 ON 均从 B1 原起点独立启动；无 checkpoint 继承、无 OFF 重跑。
- 失败账（如实分列）：
  - **官方 ON 预优化失败 0**；已优化失败 0；无已优化臂重跑；无额外在线 probe；
    无新剖析/扫参。
  - 表外自测：B11 runner 首次在 `/tmp/opencode` 做 prepare 冒烟时，
    arg 声明 `action` 的 AST 引号解析有 1 次脚本报错，未生成官方 attempt、
    未执行任何优化步；修正解析后正式 prepare 成功，不计为 ON 运行失败。
  - 分析脚本首次运行有 1 次离线 `KeyError`（B10 参考字段取值），未触发训练；
    修正后重算成功，不计为 ON 运行失败。
- 两臂 `window_complete=false`：`finish=measurement_stop`，W 真实结束约
  154.62–154.64 s（stop margin）；分子分母为同一 W，率仍可比，**不外推成 160 s**。
- 只清理本轮自启的 ROS/训练进程；未碰无关进程。

## 5. 速度：真实 W 分子/分母

W=ready+5 s 至 min(deadline, run_end, measurement_stop)；分子为 W 内唯一
`step_token`，且有限 loss、有效梯度、真实 optimizer 调用、GPU
`cuda_event_synchronize` 实际完成。light 不证明逐步参数 byte 改变。

| seed | B11 W 分子 / W 秒 | B11 iter/s | B8 OFF W 分子 / W 秒 | OFF iter/s | 相对 OFF | 门 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---|
| 0 | 2943 / 154.638007 | 19.0315 | 1954 / 154.551930 | 12.6430 | **+50.53%** | 35% | 通过 |
| 1 | 2930 / 154.616868 | 18.9501 | 1948 / 154.643823 | 12.5967 | **+50.44%** | 35% | 通过 |

增量（B11 vs B10 ON，回放关）：

| seed | B10 W 分子 / W 秒 | B10 iter/s | B11−B10 速度差 | B11 全程唯一完成 | B10 全程唯一完成 |
|---|---:|---:|---:|---:|---:|
| 0 | 2928 / 154.609905 | 18.9380 | **+0.494%** | 3034 | 3017 |
| 1 | 2917 / 154.623801 | 18.8651 | **+0.450%** | 3019 | 3009 |

- B8 OFF 原 byte 计数另列（不重算）：changed=True 的 byte-verified 总数/W 内 =
  2033/1954、2028/1948。B11/B10 为 light 模式，无严格 byte 计数，
  **不能与 OFF 严格计数混算**。全程数只作事件总数，不除以 W 秒冒充吞吐。
- **共同完成计数的对称排除**：W 分子只计 `optimizer_completed` 的唯一完成步。
  在 densify 边界，另有 submitted 且 GPU-synced、但没有 `optimizer_completed`
  的步：B11 **16/15**、B10 **15/15**、B8 OFF **15/15**（均 seed0/seed1）。
  这些步在所有臂一律排除，**不把 submitted/verified 混为 common**；light 模式
  也不证明逐步参数 byte 变化，故不能拿 submitted 或 verified 数替换共同完成数。

## 6. 规模、终点、峰值与显存

| seed | 终点 n_gaussians | checkpoint | B8 OFF 终点 | B10 终点 | 允许范围 | 判定 |
|---|---:|---|---:|---:|---:|---|
| 0 | **167,521** | `terminal_003051.pth` | 146,643 | 160,460 | 120,000–180,000 | 通过 |
| 1 | **150,234** | `terminal_003035.pth` | 145,375 | 161,930 | 120,000–180,000 | 通过 |

峰值单列（不以峰值替代终点门）：

| seed | `prune_log n_after` 峰值 | `fps_log points` 峰值 | 终点 iter | GPU 显存峰值 MiB | 进程峰值 MiB |
|---|---:|---:|---:|---:|---:|
| 0 | 187,962 @2880 | 167,534 @2874 | 3051 | 2791 | 1728 |
| 1 | 184,260 @2880 | 165,153 @2855 | 3035 | 2717 | 1730 |

- B11 显存相对 B10（2696/2683 MiB）增加约 95/34 MiB；两 seed 均远低于 6 GB 卡上限。
- 峰值出现在 2880 densify 后瞬时，随后其他清理回落；终点 checkpoint 才是规模门。
- 规模收益/代价：B11 相对 B10 seed0 +7,061 点、seed1 −11,696 点；均仍在工程目标内。

## 7. 质量：B11−B8 OFF（晋级参照，终点，全精度 2s 门）

身份：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；门：
`output/s6/gs_budget_b4/noise/b4_noise_gate.json`（fixed40 0.446203/0.010494，
末段98 1.358365/0.041235，全精度参与判定）。逐图 clamp[0,1]、RGB 全元素 MSE→PSNR，
再集合均值；SSIM 沿既有实现；40/98 均完整（缺失 0）。

| seed | 集合 | B11 | B8 OFF | B11−OFF | 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.562678 | 16.245966 | **+0.316712** | 0.446203 | 门内 |
| 0 | fixed40 SSIM | 0.567837 | 0.563871 | +0.003966 | 0.010494 | 门内 |
| 0 | 末段98 PSNR | 15.583496 | 15.891261 | **−0.307766** | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.529122 | 0.537960 | −0.008839 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 17.402811 | 16.427115 | **+0.975696** | 0.446203 | **超正门（收益）** |
| 1 | fixed40 SSIM | 0.598354 | 0.565490 | **+0.032864** | 0.010494 | **超正门（收益）** |
| 1 | 末段98 PSNR | 16.123561 | 15.825338 | +0.298224 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.548842 | 0.536523 | +0.012318 | 0.041235 | 门内 |

- 新 B11 晋级硬条件只用速度与两项 PSNR：两 seed 均通过。
- SSIM 全值/Δ/原门如上完整披露；seed1 fixed40 SSIM 超正门是实际收益，
  seed0 两项 SSIM 门内；没有超负门结构退化。
- 末段98 是固定 train 参考集，不是泛化集；尾43（98 的 [125,140) 子集，仅诊断）
  B11−OFF：seed0 PSNR +0.012212 / SSIM −0.002890；seed1 PSNR +0.092115 /
  SSIM +0.010612，均在诊断门 0.698864/0.033281 内。
- 结论边界：**只有 seed1 fixed40 的 PSNR/SSIM 超正门**；不能据此宣称双集合
  质量突破，也不能把 seed0 门内正差写成显著收益。

## 8. 质量：B11−B10（增量参照，回放关；不是晋级门）

| seed | 集合 | B11 | B10 | B11−B10 | 2s 门 | 参考判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.562678 | 16.218528 | **+0.344150** | 0.446203 | 门内 |
| 0 | fixed40 SSIM | 0.567837 | 0.555584 | **+0.012253** | 0.010494 | 超正门（参考收益） |
| 0 | 末段98 PSNR | 15.583496 | 16.285633 | **−0.702137** | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.529122 | 0.541600 | −0.012479 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 17.402811 | 16.141977 | **+1.260833** | 0.446203 | 超正门（参考收益） |
| 1 | fixed40 SSIM | 0.598354 | 0.549034 | **+0.049320** | 0.010494 | 超正门（参考收益） |
| 1 | 末段98 PSNR | 16.123561 | 16.171176 | −0.047615 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.548842 | 0.540939 | +0.007903 | 0.041235 | 门内 |

- B11−B10 是同冻结源、仅回放开关不同的**跨轮增量参照**；两臂先后运行、
  非交错配对，主机热/负载未完全受控。该差值只支持“本配置下 fixed40 方向改善、
  末段98 未改善”的描述，不作为独立因果或新验收门。
- **B10 在 B11 新规则下也是候选**（由已归档 B10−B8 OFF 表直接重读，未重跑）：

  | seed | 速度增益 | fixed40 PSNR | 末段98 PSNR | 规模 | 新规则 |
  |---|---:|---:|---:|---:|---|
  | 0 | +49.7903% | −0.027438 | +0.394371 | 160,460 | 通过 |
  | 1 | +49.7627% | −0.285138 | +0.345839 | 161,930 | 通过 |

  B10 的 SSIM 继续披露：seed0 fixed40 −0.008286、末段98 +0.003640，均门内；
  seed1 fixed40 −0.016456 超负门、末段98 +0.004415 门内。该 SSIM 事实保持 B10
  历史严格规则“未晋级”的原裁定，不被 B11 新政策改写。
- B10 历史严格结果保留：seed0 四项门内；seed1 fixed40 SSIM −0.016456 超负门，
  旧规则“未晋级”。本轮不重写该历史；B11 的旧规则参考通过也不改变 B10 的
  历史裁定。

## 9. 历史回放：选择、样本与身份

| 指标 | seed0 | seed1 |
|---|---:|---:|
| 名义 p / K | 0.3 / 32 | 0.3 / 32 |
| 全局 seed / p_stream / u_stream | 0 / 0 / 1 | 1 / 1 / 2 |
| 选择 draws（全程） | 3051 | 3035 |
| 命中 hits（全程） | 882 | 901 |
| 空池命中 | 309 | 294 |
| 实际历史选择（replay） | **573** | **607** |
| 其中 W 内 | 573 | 607 |
| 有效更新（全程 / W） | **569 / 569** | **604 / 604** |
| 零更新回放 | 4 | 3 |
| 历史选择占全部 iter | **18.78%** | **20.00%** |
| 历史有效更新 / 全部有效更新（全程） | **18.75%** | **20.01%** |
| 历史有效更新 / 全部有效更新（W） | **19.33%** | **20.61%** |
| P(hit) 全程 | 0.289086 | 0.296870 |
| P(hit \| pool 非空) | 0.286930 | 0.304566 |
| 非空命中采样成功 | 1.000000 | 1.000000 |
| 回放来源 `[0,35)` | 441 | 466 |
| 回放来源 `[35,70)` | 118 | 123 |
| 回放来源 `[70,105)` | 14 | 18 |
| 回放来源 `[105,140)` | **0** | **0** |
| 池容量 / 终点池大小 | 32 / 32 | 32 / 32 |
| 全程唯一回放 UID | **39** | **39** |
| 池 offers / added / evictions / replaced | 50 / 32 / 18 / 7 | 50 / 32 / 18 / 7 |
| 回放 UID ⊆ accepted train | True | True |
| 回放 ∩ accepted test | **0** | **0** |
| 在窗 / 未来 / 容量 / 采样索引违规 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |

- 名义 p=0.3 不等于实际历史选择占比：空池命中与零更新使实际选择约
  18.78%/20.00%，且这两个比例的分母是**全部 iter**，不是“命中数/池非空 draws”。
- “全程唯一 UID 39 > 池容量 32”是整轮替换后的并集，**不是同时驻留 39 个**；
  池同时容量始终 ≤32（`capacity_violations=0`）。
- 回放样本集中在早期 `[0,35)`，末段 `[105,140)` 为 0；这直接说明本轮回放
  **没有给末段补充历史视角**，末段每帧更新下降与之一致（见 §10）。
- 回放的池/采样/姿态维护全部复用冻结 B5/B6 模块；本轮只接线与校验，未重写策略。

## 10. 每帧更新预算、源覆盖与接纳

分母为实际接纳 train（含 0 更新），W 与全程分列；不使用固定 98 代替实际 train。
**cohort 说明**：W 内 cohort 是按接纳事件发生在 W 内筛出的 **79 帧**；每帧数值是
该帧 occurrence 在**全程**累计的 common 有效更新数。对 B11，回放更新按被回放的
历史 occurrence 归属，因此该列包含该帧后来被回放产生的更新；B10 没有回放，
其同列是原路径更新。两列都不是“只在 W 时间窗内的更新秒均”。

| 指标 | seed0 B11 | seed1 B11 | seed0 B10 | seed1 B10 |
|---|---:|---:|---:|---:|
| 全程实际接纳 train（分母） | 82 | 82 | 82 | 82 |
| 其中 W 内新接纳（本行 cohort） | 79 | 79 | 79 | 79 |
| 全程 82 帧每帧更新 min/median/mean/max | 9 / 26.5 / **37.000** / 179 | 9 / 25.5 / **36.817** / 181 | 11 / 35 / 36.793 / 127 | 11 / 34 / 36.695 / 129 |
| W 内 79 帧每帧更新 min/median/mean/max | 9 / 26 / 32.899 / 106 | 9 / 25 / 32.873 / 108 | 11 / 34 / 34.253 / 75 | 11 / 34 / 34.114 / 75 |
| 末段[105,140) 实际 train 帧数 | 19 | 19 | 19 | 19 |
| 末段 19 帧每帧更新 min/median/mean/max | 9 / 14 / **14.316** / 21 | 9 / 13 / **13.947** / 20 | 11 / 19 / **19.526** / 28 | 11 / 19 / 19.526 / 28 |
| 0 更新帧（全程 / 末段） | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 源进度覆盖 | 0.704–138.831 s | 0.704–138.831 s | 0.704–138.831 s | 0.704–138.831 s |
| 接纳 train 总数 | 82 | 82 | 82 | 82 |

- **全体约 37 不代表末段每帧 37**：末段 19 帧均值 14.316/13.947，明显低于全体
  37.000/36.817；分母相同的 82 帧全体、79 帧 W cohort、19 帧末段必须分开看。
- B11 与 B10 的总有效更新接近（3034 vs 3017、3019 vs 3009），但 B11 的 569/604 次
  有效更新发生在历史回放；末段没有回放，故末段原路径更新被替换、均值下降约
  5.2/5.6 次。这是实际计数与归属结果，不写成“回放已证明补早中且末段无争用”。
- 输入覆盖/接纳与 B10、B8 OFF 一致：实际接纳 82 帧、源进度 0.704–138.831 s；
  没有因回放改变准入。回放不改变 publisher 输入覆盖。

## 11. 维护阶段、densify 与摄云（已有日志派生）

| 项 | seed0 B11 | seed1 B11 | B10 参考 |
|---|---:|---:|---:|
| densify 触发次数 | **16** | 15 | 15 |
| densify iteration | 640…3040（间隔160） | 640…2880 | 640…2880 |
| clone / split | 105,407 / 228,884 | 91,516 / 201,584 | 109,285 / 213,296（seed0）；110,003 / 214,930（seed1） |
| prune union | 117,694 | 107,459 | 108,817 / 109,361 |
| opacity reset | **未触发** | **未触发** | 未触发 |
| size prune（`size_threshold=20`） | **未触发** | **未触发** | 未触发 |
| 距配置 4800 剩余步数 | 1749 | 1765 | 1767 / 1775 |
| merge rows / removed / appended | 3 / 91,749 / 38,730 | 3 / 88,100 / 37,576 | 3 / 106,891 / 44,072；104,928 / 43,591 |
| `[EXTEND]` 次数 / 新增点 | 2095 / 117,817 | 2094 / 115,345 | 2084 / 115,618；2074 / 114,640 |

- seed0 在 **3040 触发了一次 densify**，但该行 `size_threshold` 为空、
  `n_prune_world=0`，即 **size/world 剪枝未触发**；这是“densify 节拍到 3040”
  与“size-prune 阈值 4800”两件事，不能混写。
- 两 seed 终点 raw iter 3051/3035，均未到 4800；没有 reset/size-prune 事件，
  不能外推该节点可永久移除。
- 常规 opacity 低值剪枝与 3 次 merge 照常发生；延后定时节点不等于禁用所有剪枝。

## 12. 身份：fixed40/末段98 与 training 参与

事件级 join（`image_md5 + source_time`，非按布尔字段推断），B11、B10、B8 OFF 一致：

- fixed40 ∩ `accept_train` = **0**；fixed40 ∩ `accept_test` = **25/40**；
- 末段98 ∩ `accept_train` = **3/98**；∩ `accept_test` = 0；
- `run_accepted` 只表示准入，**不等于 train**；25 是 accept_test，98 内 3 帧是固定
  train 参考设计，不是训练泄漏。
- 未按接纳结果重选 40/98，身份与度量公式未改。

## 13. 文件、复算与限定

- 训练源：`output/s6/gs_host_b8/source/repo`（B8 冻结副本；本轮未新冻结/未重哈希）。
  两 ON attempt 的 `commands.json`、`actual_commands.txt`、`prepare.json`、
  `runtime_source_sha.json`、`environment.json`、`run_result.json`、`train.log`、
  `publisher.log`、`resources.csv`、`history_replay_log.csv`、
  `model/history_replay_summary.json`、终点 checkpoint 均保留。
- 外围入口：`scripts/gs_b11_runner.py`（B10 薄入口上只加既有回放键/校验）、
  `scripts/gs_b11_analyze.py`（复用 B5/B8/B9/B10 分析函数）；旧入口默认不变。
- 复算：`output/s6/gs_host_b11/commands/reproduce.sh`（prepare/run/eval/analyze；
  OFF/B10 不重跑，已优化臂不重跑）。
- 分析：`output/s6/gs_host_b11/analysis/b11_analysis.json`（含
  `policy_version=B11`、新 `eligibility`、旧 `old_reference_flags`、
  `b10_historical_reference`）、`b11_speed_scale_quality.csv`、
  `b11_paired_rows.csv`。
- 终点评测：每 seed `endpoint_eval/per_image.csv`、`summary.json`、`worst5/`
  （同一组 5 个 fixed40 ordinal 06/18/21/32/33）。
- 路由/会话（事实记录）：本轮实际模型路由为 `opencode/deepseek-v4.1-flash-free`，
  session `ses_e5b8965dbffePc6NoDRdBofqka`（与本 checkpoint 一致）。仅记录当次事实，
  不推断免费额度长期状态。
- 限定：light 共同完成口径不证明逐步 byte 参数变化；W 约 154.62–154.64 s
  （`finish=measurement_stop`，`window_complete=false`，分子分母同一 W，仍可比，
  不外推 160 s）；跨轮主机热/负载差未受控；B11−B10 是先后运行、非交错配对；
  B11−B8 的 fixed40 收益只支持该集合，不预称末段98/泛化突破。
- 未新增模块 `__file__`/hash 设施、未重复全包 hash、未新增启动记录开关；
  light 不证明 byte 参数变化，OFF 严格计数未混入 B11 率。

## 14. 审查状态、最终选择与未完成

- **已完成**：2 次 ON、2 次终点评测、双参照分析、report/progress/reproduce。
- **独立审查已完成**：Haiku 四项（数值复算、OFF 同源复用、数据泄漏、分母/预算）
  全部通过，无硬阻断；两处文档错误已按 `b11_review_verdict.json` 勘误，未重跑。
- **最终选择已完成**：Planner 选择 **B11** 为阶段 6 后端最终高速工作基线；
  `config/stage6_backend_final.json` 与 `final_baseline.md` 已登记该选择。
  B10 历史“未晋级”裁定不改，仍为同冻结源、回放关的备选/对照。
- 未定位 fixed40 收益/末段98 差值的机制根因；未把“回放补早中”“末段争用”
  写成已证闭环；只按实际选择/更新计数与质量读数报告。
- 适用边界：仅 Dynamic01 前 140 s、RTX 3060 6 GB、两 seed；跨轮非交错主机热/负载
  未受控；light 无逐步 byte 证明；H6 30 FPS 仍未通过，阶段 7/8 未解锁，
  SVC/B2 不因本轮复活；K32 只限候选池，不代表整个系统内存有界。
- Planner 已查看两 seed 的 worst5（同一组 fixed40 ordinal 06/18/21/32/33）：
  细节/边缘仍模糊、失真，未据图确认漂浮物；本报告不称高质量重建或绝对突破，
  也没有伪造盲评。
- 不因本轮结果扫 p/K/间隔/选帧，不补跑，不开 B12，不启动宏观新阶段。
- 真实阻断：无；两 ON 与全部评测/分析文件均已完成；Planner 负责更新 `plan.md`。
