# GS-B9：B8 双开 + densify 间隔 160，两 seed ON 报告

- 计划：`plan.md` §12.8.58（已批准；本次新审批覆盖旧 light_only 方案）。
- 范围：只新增 seed0/seed1 两次 ON；OFF 直接复用 B8 已审四跑中的同 seed OFF。
- 产物根：`output/s6/gs_host_b9/`；进度：`output/s6/gs_host_b9/progress.md`。
- 未改：`plan.md`、`review.md`、`docs/paper_evidence.md`、B8 冻结树/旧分析、生产默认；
  未 Git 操作、未更新依赖/安装包、未新增剖析/probe/扫参。
- 路由：B9 沿既有 Go 会话执行；本轮未重新验证免费额度。历史记录为免费路由曾返回
  `provider.free-limit 429`；实际执行为 `opencode-go/deepseek-v4.1-flash`。

## 1. 实际结论

0. **Haiku 四项独立审查已完成且无阻断**：数值复算、OFF 等价/复用、数据泄漏、分母检查
   均通过；3 处表述澄清（W 全程数分列、W 右端、OFF 三计数语义）不改变裁定。审查见
   `docs/stage6/gs_host_b9_review.md`，复算见
   `output/s6/gs_host_b9/review/b9_recompute.json`。三类验收仍为：速度通过、规模通过、
   质量失败。
1. **两次 ON 正式在线均成功**（status=ok、train_rc=0、publisher_rc=0、handshake
   11190/11190）；优化前失败 0、已优化失败 0、无重跑。
2. **速度逐 seed 均过 ≥35% 门（通过）**：
   - seed0：19.2849 / 12.6430 = **+52.53%**（2982 / 154.629033 s vs 1954 / 154.551930 s）
   - seed1：19.0930 / 12.5967 = **+51.57%**（2952 / 154.611375 s vs 1948 / 154.643823 s）
3. **终点规模逐 seed 均在 120,000–170,000（通过）**：
   - seed0 135,519；seed1 124,358。seed1 低于 13 万目标但在允许范围内；
     未扫 160 之外档位、未挑其他时点。
4. **质量逐 seed 未全过（失败）**：
   - seed0 fixed40 SSIM −0.016129 < −0.010494（退化）；fixed40 PSNR、
     末段98 PSNR/SSIM 在门内。
   - seed1 fixed40 PSNR −0.948294 < −0.446203、SSIM −0.045332 < −0.010494（退化）；
     末段98 PSNR/SSIM 在门内。
   - 无指标超正门，**不能登记质量收益**。
5. **三类逐 seed 全满足不成立**：速度、规模通过，质量未过；因此
   **不登记可用高速候选**，不宣称全目标通过，不自动改 B1 基线或启动下一轮。
6. 参数 160 已实测生效（cfg 与 merge_log 均为 160），不是在 argv 里“写了但被覆盖”。
7. 机制边界：ON 为 **B8 双开 + lockfree + 间隔 160** 的联合配置；速度增益不能拆分归因于
   锁等待、摘要移除或 densify 间隔中的任一项。间隔 160 不保证点数线性缩放；点数/
   拓扑与质量退化的关系未证因果，D2/B8 只作拓扑风险证据。

## 2. 复用关系：跨轮，不是同轮四跑

| seed | ON（本轮） | OFF（B8 已审，未重跑） |
|---|---|---|
| 0 | `output/s6/gs_host_b9/runs/seed0_on/attempts/attempt_20261104T012116Z_b9_s0_on` | `output/s6/gs_host_b8/runs/pair0_off/attempts/attempt_20261103T130143Z_p0_off` |
| 1 | `output/s6/gs_host_b9/runs/seed1_on/attempts/attempt_20261104T012116Z_b9_s1_on` | `output/s6/gs_host_b8/runs/pair1_off/attempts/attempt_20261103T130143Z_p1_off` |

- OFF 的 W/端点/事件/配置/结构化 argv 直接来自上述 B8 原始 attempt 与
  `output/s6/gs_host_b8/analysis/b8_analysis.json`；完整精度以 B8 analysis 与
  `output/s6/gs_host_b8/review/b8_recompute.json` 为准。**没有重跑 OFF，也没有把
  B8 四跑冒充本轮四跑。**
- 两 ON 与对应 OFF 的 `runtime_source_sha.json` 11 个文件完全相同
  （`source_hash_equal=True`）；训练代码均为 `output/s6/gs_host_b8/source/repo`
  的冻结副本，未使用不同代码。
- 控制项差异（非路径）只有：`b8_unlock_lockfree_r4`、`b8_light_r4_audit`、
  `lockfree_dedup`、`densification_interval 100→160`。其余 B1 控制项一致；
  `model_path`/`tmr_*_dir`/`*_run_id` 等差异为运行/输出路径，可解释。
- 同 seed 不自动等于可比：上述同源哈希、同控制项和唯一差异表是复用依据；
  OFF 路径未被本轮修改。由于 160 在离线检查中确认生效、OFF 路径未受影响，
  按 plan 优先路线只新增 2 次 ON；**未先跑 2 次再追加整轮，也未切换 4 跑**。
  若 160 当时被后置归一化覆盖，则应改用同轮 4 跑；本轮未发生该分支。
- **跨轮限制（Haiku 复核口径）**：两臂相隔约 20 小时（B8 OFF 2026-11-03，
  B9 ON 2026-11-04），主机热状态/后台负载未完全受控；因此本轮**不是同轮四跑**，
  速度超额不能全部分配给开关或间隔，也不能把跨轮环境差当作已排除。复用条件
  （同源哈希、唯一控制差异、OFF 未被写入）成立，但只有 2 次 ON 的代价是环境差
  与配置差同时存在。
- seed0 ON 的 `accept_test` 比 OFF 少 1 帧（source_time
  `1732437279.449985`，非 fixed40/98 身份）；属准入节拍抖动，不是训练参与差异，
  也不改变 40/98 身份与质量配对。

## 3. 参数接线与有效配置

- 真实键：`--densification_interval 160`（`arguments.OptimizationParams` 已有键），
  没有新增训练开关。
- 预运行离线检查（`prepare.json.interval_check`）：
  - `parser_effective=true`（真实 `OptimizationParams` 解析得到 160）；
  - `--slam_densify_defaults` 不在 argv；
  - 源码中唯一 post-parse 覆盖 `args.densification_interval = 20` 位于
    `if args.slam_densify_defaults:` 分支内，`only_override_guarded=true`。
  - 未用在线试跑查参数。
- 运行后生效 cfg：`densification_interval=160`、`slam_densify_defaults=False`、
  `densify_from_iter=500`、`densify_until_iter=15000`、
  `densify_grad_threshold=0.0002`、`opacity_reset_interval=3000`、
  `size_prune_from_iter=3000`；`merge_log.csv` 也记录 160。
- 其余：rate 1.4285714286、window32、首更 n=1、exact=True、vectorized=False、WAL、
  reset 0.10、B7 profile/defer 与 K32 回放全关；B8 双开关 ON + lockfree ON。

## 4. 预算、运行与失败账

| 臂 | 预算 | 结果 |
|---|---|---|
| seed0 ON | 140 s 输入；ready+160 s；hard 170 s；margin 0.5 s | ok，handshake 11190/11190 |
| seed1 ON | 同上 | ok，handshake 11190/11190 |

- 两次 ON 均从 B1 原起点独立启动；无 checkpoint 继承。
- 失败账：正式运行前失败 0；已优化失败臂 0；无临时重冻源码；无额外在线 probe。
- 只清理本轮自启的 ROS/训练进程；未碰无关进程。
- 本轮无新冻结、无新模块 hash 设施；沿用 B8 冻结证据与各 attempt 既有
  `runtime_source_sha.json`/`commands.json`。

## 5. 速度：真实 W 分子/分母

W=ready+5 s 至 min(deadline, run_end, measurement_stop)；计数为 W 内唯一
`step_token`，且有限 loss、有效梯度、真实 optimizer 调用、GPU
`cuda_event_synchronize` 实际完成。light 不证明逐步参数变化；未把自报循环数当完成。

| seed | ON W 分子 / W 秒 | ON iter/s | ON 全程唯一完成 | OFF W 分子 / W 秒 | OFF iter/s | OFF 全程唯一完成 | 相对增益 | 门 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 2982 / 154.629033 | 19.2849 | 3072 | 1954 / 154.551930 | 12.6430 | 2033 | **+52.53%** | 35% | 通过 |
| 1 | 2952 / 154.611375 | 19.0930 | 3041 | 1948 / 154.643823 | 12.5967 | 2028 | **+51.57%** | 35% | 通过 |

- 四臂 `window_complete=false`：`finish` 由 `measurement_stop` 早于
  `common_deadline_ns`（W 真实约 154.55–154.64 s），与 margin 0.5 s 和 W 定义一致；
  **W 不外推成 160 s**。全程 3072/3041/2033/2028 只作事件总数，不能除以 W 秒冒充吞吐。
- ON 全程 3072/3041 与 W 内 2982/2952 分列；OFF 全程 changed 2033/2028 与 W 内
  credited 1954/1948 分列。

OFF 原 byte 计数（B8，不重算；三个数语义不同）：

- **credited（唯一 rate 分子，W 内 changed=True 且完成）：1954 / 1948**；
- changed 总（全程，仅 receipt 计数，不是 W 完成数）：2033 / 2028；
- B8 review 的严格 receipt 总（含 15 次 nochange 验证，仅 receipt 计数）：
  2048 / 2043。15 次 nochange 全部 `effective_gradient=false`，不进入共同口径。
- ON light 无严格 byte 计数，不能与 OFF 严格计数混算；20+ iter/s 只是预期，不是门槛。

## 6. 规模：终点 checkpoint 高斯数

| seed | n_gaussians | checkpoint | 允许范围 | 目标 13–16 万 | 判定 |
|---|---:|---|---:|---|---|
| 0 | 135,519 | `terminal_003089.pth` | 120,000–170,000 | 在目标内 | 通过 |
| 1 | 124,358 | `terminal_003058.pth` | 120,000–170,000 | 低于 13 万但在范围内 | 通过 |

未为规模目标禁用/修改 reset 或 size prune 日程，未扫其他间隔，未选其他时点。
观测峰值点数 185,508 / 176,998；OFF 终点 146,643 / 145,375。**160 不保证点数
线性缩放**；B8 ON（间隔100）为 314,739 / 292,181，B9（间隔160）为 135,519 / 124,358。

## 7. 质量：固定 40 / 末段 98（终点，全精度 2s 门）

身份：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；门：
`output/s6/gs_budget_b4/noise/b4_noise_gate.json`（fixed40 0.446203/0.010494，
末段98 1.358365/0.041235，全精度参与判定）。逐图 clamp[0,1]、RGB 全元素 MSE→PSNR，
再集合均值；SSIM 沿既有实现；40/98 均完整。

| seed | 集合 | ON | OFF | ON−OFF | 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.064089 | 16.245966 | −0.181877 | 0.446203 | 门内 |
| 0 | fixed40 SSIM | 0.547741 | 0.563871 | **−0.016129** | 0.010494 | **退化** |
| 0 | 末段98 PSNR | 15.386497 | 15.891261 | −0.504764 | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.521660 | 0.537960 | −0.016300 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 15.478821 | 16.427115 | **−0.948294** | 0.446203 | **退化** |
| 1 | fixed40 SSIM | 0.520158 | 0.565490 | **−0.045332** | 0.010494 | **退化** |
| 1 | 末段98 PSNR | 14.949854 | 15.825338 | −0.875483 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.499243 | 0.536523 | −0.037280 | 0.041235 | 门内 |

- 无指标超正门：**不登记质量收益**。
- seed0 仅 fixed40 SSIM 超负门；seed1 fixed40 PSNR/SSIM 均超负门。质量类失败。
- 末段98 是固定 train 参考集，不是泛化集；尾43 诊断未作主判据。
  尾43（98 的 [125,140) 子集，诊断）ON−OFF：seed0 PSNR −0.086720/SSIM −0.010737，
  seed1 PSNR −0.369233/SSIM −0.023162；均在诊断门（0.698864/0.033281）内。
- 身份（事件级 join，非按布尔字段推断）：
  - fixed40 ∩ `accept_train` = **0**（两 ON 与 B8 OFF 一致）；
  - fixed40 ∩ `accept_test` = **25/40**；
  - 末段98 ∩ `accept_train` = **3/98**，∩ `accept_test` = 0；
  - `run_accepted=28`（25 test + 3 个固定 train 参考帧），**不是训练泄漏**；
    不能据此说 fixed40 绝对读数偏高。
  - seed0 ON 的 `accept_test` 为 235、OFF 为 236；少 1 帧
    `1732437279.449985` 不属于 fixed40/98 身份，属准入节拍抖动，不是训练参与差异，
    不影响质量配对。seed1 两臂均 236。
- 训练/评测时间流重叠不等于身份泄漏；未按接纳结果重选 40/98。

## 8. 每帧更新、源覆盖、点数、显存

| 指标 | seed0 ON | seed0 OFF | seed1 ON | seed1 OFF |
|---|---:|---:|---:|---:|
| 接纳 train（含 0 更新分母） | 82 | 82 | 82 | 82 |
| W 内接纳 | 79 | 79 | 79 | 79 |
| 每帧更新均值 | 37.463 | 24.793 | 37.085 | 24.732 |
| 中位 / 最小 / 最大 | 35 / 11 / 128 | 21 / 5 / 110 | 34 / 12 / 128 | 20.5 / 5 / 111 |
| 0 更新帧 | 0 | 0 | 0 | 0 |
| 源进度覆盖 | 0.704–138.831 s | 同 | 同 | 同 |
| 终点 checkpoint 点数 | 135,519 | 146,643 | 124,358 | 145,375 |
| 观测点数峰值 | 185,508 | 163,505 | 176,998 | 163,279 |
| 峰值显存 MiB | 2717 | 2373 | 2709 | 2303 |
| 进程峰值 MiB | 1730 | 1532 | 1730 | 1462 |

ON 更新数按 light 完成口径，OFF 按 B8 strict 口径；两者都满足第 5 节共同完成定义。

## 9. Densify / 拓扑 / 摄云（已有日志派生）

| 项 | seed0 ON | seed0 OFF | seed1 ON | seed1 OFF |
|---|---:|---:|---:|---:|
| densify 触发次数 | 16 | 15 | 16 | 15 |
| densify iteration | 640…3040（160） | 600…2000（100） | 640…3040 | 600…2000 |
| clone / split | 125,780 / 253,024 | 97,248 / 192,054 | 120,344 / 240,992 | 97,645 / 192,440 |
| prune union | 176,543 | 86,665 | 178,240 | 92,754 |
| opacity reset | 3000（0.10） | 未到 3000 | 3000 | 未到 3000 |
| size prune | 3040（size_threshold=20） | 未到 | 3040 | 未到 |
| merge rows / removed / appended | 3 / 108,424 / 45,113 | 3 / 99,034 / 41,907 | 3 / 102,592 / 42,699 | 3 / 96,906 / 40,720 |
| [EXTEND] 次数 / 新增点 | 2084 / 122,534 | 1466 / 96,594 | 2119 / 121,123 | 1461 / 99,908 |

ON 终点 iteration 3089/3058，**跨过 3000 并按原日程执行 opacity reset 与 3040
size prune**；没有为点数范围禁用日程。B8 ON（间隔100）densify 24/23 次；
B9 16 次，说明触发次数减少但点数不是线性映射。

原始 prune 日志的关键事实（两 ON）：

- iteration 3000 opacity reset：中位 opacity **0.826613 / 0.837555 → 0.100000**；
- iteration 3040 size/densify prune：`n_prune_opacity=46294 / 46524`、
  `n_prune_world=30936 / 31039`、`n_prune_union=67847 / 68456`；
  screen=0。**opacity/world 是重叠类别，不能相加得到 union**；
- 终点仅位于 reset 后 **89 / 58 步**、prune 后 **49 / 18 步**。因此终点质量是在
  “reset+size-prune 的新阶段”末端读数，与 OFF（未到 3000）不是同一拓扑阶段。
  这是混杂与可检验猜想，**不能直接定为质量退化根因**；本轮不新增剖析去补证。

## 10. R4 完整性、cloud 账与限定

- 两 ON `flow_integrity` errors=0、conservation_residual=0；status=partial 与 B8 同源
  （上游 source publication unknown 11207 项），只作自洽性检查，不作行为正确性证明。
- `cloud_outcome` duplicate_occurrences=0；ON extended 2084/2119 与训练日志
  `[EXTEND]` 行数一致；`recheck_n` 全 0。
- 终止类 `stop_gate_*` 未被写成 `extended`；OFF 账直接引用 B8 原账，未改写。
- B8 审查两项限定继续适用：在线精确复核未被触发（`recheck_n=0`，只有 CPU 定点单测）；
  `_dedup_basis_keys` 截断只对 exact/loop 有证据，旧 vectorized floor 分支未覆盖
  （本轮关闭，不改训练代码）。

## 11. 源码、argv、复算与审查

- 训练源：`output/s6/gs_host_b8/source/repo`（B8 冻结副本；本轮未新冻结/未重哈希）。
  两 ON attempt 的 `commands.json`、`actual_commands.txt`、`prepare.json`、
  `runtime_source_sha.json`、`environment.json` 均保留。
- 结构化 argv：由 B8/B6 OFF `commands.json` 派生；本轮 `scripts/gs_b9_runner.py`
  只增加 `--densification_interval 160` 与 B8 双开/lockfree，未手抄展示串。
- 复算：`output/s6/gs_host_b9/commands/reproduce.sh`（prepare/run/eval/analyze；
  OFF 不重跑）。
- 分析：`output/s6/gs_host_b9/analysis/b9_analysis.json`；
  速览：`b9_speed_scale_quality.csv`。
- Haiku 四项独立审查已完成且无阻断：数值复算、OFF 等价/复用、数据泄漏、分母检查
  均通过；3 处表述澄清不改变结论。证据：`docs/stage6/gs_host_b9_review.md`、
  `output/s6/gs_host_b9/review/b9_recompute.json`。
- 未自动换 B1、未启下一轮、未复测 P1、未修 defer、未改 ArmD/R4。

## 12. 未完成与恢复条件

- **未完成**：质量类未过（seed0 fixed40 SSIM；seed1 fixed40 PSNR/SSIM）；可用高速候选
  不成立。未定位质量退化根因；未把点数/拓扑、reset/size-prune 新阶段或某一机制写成
  已证根因。
- **审查状态**：Haiku 四项已审且无阻断；速度/规模通过、质量失败的裁定维持。
- 限制：W 真实结束于约 154.55–154.64 s（stop margin），`window_complete=false`，
  不是 160 s 外推；light 不证明逐步参数变化；跨轮复用的主机热/负载差未受控，
  不能称为同轮四跑。
- 恢复条件：若未来经用户批准，才在新的有界任务中处理质量退化；质量修复后仍需两 seed
  ON/OFF 与同一冻结门重判，不能沿用本轮读数。本轮不新增恢复性实验，下一轮等待批准。

## 13. 证据路径

- 两 ON attempt：`output/s6/gs_host_b9/runs/seed0_on/attempts/attempt_20261104T012116Z_b9_s0_on/`
  、`output/s6/gs_host_b9/runs/seed1_on/attempts/attempt_20261104T012116Z_b9_s1_on/`
  （`commands.json`、`actual_commands.txt`、`prepare.json`、`runtime_source_sha.json`、
  `environment.json`、`run_result.json`、`train.log`、`publisher.log`、`resources.csv`、
  `<run_id>/r4/{events.jsonl,integrity_service.json}`、`model/{slam_cfg.json,prune_log.csv,merge_log.csv}`）
- 端点评测：`output/s6/gs_host_b9/runs/seed{0,1}_on/endpoint_eval/{per_image.csv,summary.json}`
- B8 OFF 复用：`output/s6/gs_host_b8/runs/pair{0,1}_off/...`、
  `output/s6/gs_host_b8/analysis/b8_analysis.json`、
  `output/s6/gs_host_b8/review/b8_recompute.json`
- 分析/速览/复算：`output/s6/gs_host_b9/analysis/{b9_analysis.json,b9_speed_scale_quality.csv}`、
  `output/s6/gs_host_b9/commands/reproduce.sh`
- Haiku 审查：`docs/stage6/gs_host_b9_review.md`；
  复算：`output/s6/gs_host_b9/review/b9_recompute.json`
- 进度：`output/s6/gs_host_b9/progress.md`
